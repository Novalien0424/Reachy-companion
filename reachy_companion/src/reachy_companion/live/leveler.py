"""Causal speech leveling for the Live speaker path."""

import math

import numpy as np
from numpy.typing import NDArray
from scipy.signal import lfilter


_TARGET_DBFS = -19.0  # Before the operator's Live output gain
_CORRECTION_RATIO = 0.75
_MAX_CORRECTION_DB = 6.0
_GATE_FLOOR_DBFS = -50.0
_GATE_FULL_DBFS = -38.0


class SpeechLeveler:
    """Reduce speech-level differences, with bounded, smoothly varying gain.

    The fast power envelope identifies audible speech. The slower RMS estimate
    advances only during speech, so gaps don't drive the gain upwards. A smooth
    gate prevents extra amplification of decoder residue while the slow gain
    estimate survives brief pauses. Every filter is causal and carries its
    state across packets, so there is no buffering or packet-size dependency.
    """

    def __init__(self, rate: int) -> None:
        """Initialize at unity gain, with the estimator at its target level."""
        self._fast = math.exp(-1.0 / (rate * 0.012))
        self._slow = math.exp(-1.0 / (rate * 0.120))
        self._gain = math.exp(-1.0 / (rate * 0.080))
        self.reset()

    def reset(self) -> None:
        """Start the next utterance from neutral gain and no carried audio."""
        self._fast_state = np.zeros(1)
        self._slow_state = np.array([self._slow * 10.0 ** (_TARGET_DBFS / 10.0)])
        self._gain_state = np.zeros(1)

    def process(self, signal: NDArray[np.float32]) -> NDArray[np.float32]:
        """Level one block of normalized PCM, emitting exactly as many samples."""
        if not signal.size:
            return signal
        power = np.square(signal, dtype=np.float64)
        fast, self._fast_state = lfilter([1 - self._fast], [1, -self._fast], power, zi=self._fast_state)
        fast_db = 10 * np.log10(np.maximum(fast, 1e-12))
        active = fast_db > _GATE_FLOOR_DBFS
        previous_power = self._slow_state[0] / self._slow
        if np.any(active):
            slow, self._slow_state = lfilter([1 - self._slow], [1, -self._slow], power[active], zi=self._slow_state)
            # Repeat the last estimate during pauses rather than measuring the
            # silence or letting the level control bounce back to unity.
            estimate = np.concatenate(([previous_power], slow))[np.cumsum(active)]
        else:
            estimate = np.full_like(power, previous_power)
        slow_db = 10 * np.log10(np.maximum(estimate, 1e-12))
        target = np.clip((_TARGET_DBFS - slow_db) * _CORRECTION_RATIO, -_MAX_CORRECTION_DB, _MAX_CORRECTION_DB)
        gain_db, self._gain_state = lfilter([1 - self._gain], [1, -self._gain], target, zi=self._gain_state)
        # Fade only the upward correction near silence. The smoothstep has zero
        # slope at both thresholds and the gate never removes original audio.
        gate = np.clip((fast_db - _GATE_FLOOR_DBFS) / (_GATE_FULL_DBFS - _GATE_FLOOR_DBFS), 0.0, 1.0)
        gate = gate * gate * (3.0 - 2.0 * gate)
        gain_db = np.minimum(gain_db, 0.0) + gate * np.maximum(gain_db, 0.0)
        result: NDArray[np.float32] = np.asarray(signal * np.power(10.0, gain_db / 20.0), dtype=np.float32)
        return result
