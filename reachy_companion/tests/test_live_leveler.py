"""Offline tests for the causal Live speech level control."""

import numpy as np
import pytest

from reachy_companion.live.leveler import SpeechLeveler


_RATE = 16000


def _tone(db: float, seconds: float) -> np.ndarray:
    """Return a float PCM tone with the specified RMS level."""
    return (np.sqrt(2.0) * 10 ** (db / 20) * np.sin(2 * np.pi * 440 * np.arange(int(seconds * _RATE)) / _RATE)).astype(
        np.float32
    )


def _rms_db(signal: np.ndarray) -> float:
    return float(20 * np.log10(np.sqrt(np.mean(signal.astype(np.float64) ** 2))))


def test_leveler_smoothes_loudness_changes_without_sample_delay() -> None:
    """Compress a quiet-to-loud-to-quiet sentence without gain jumps."""
    soft = _tone(-31, 0.8)
    loud = _tone(-9, 0.8)
    signal = np.concatenate((soft, loud, soft))
    leveler = SpeechLeveler(_RATE)
    pcm = leveler.process(signal)
    assert len(pcm) == len(signal)
    # Measure settled portions well inside each syllable, where the correction
    # reflects its level and the start of the next syllable isn't anticipated.
    settled = [pcm[end - 3200 : end] for end in (len(soft), len(soft) + len(loud), len(signal))]
    output_db = [_rms_db(s) for s in settled]
    assert output_db[0] > -27
    assert output_db[1] < -13
    assert output_db[2] > -27
    assert output_db[1] - output_db[2] < 14
    # The gain changes continuously even at a sudden amplitude step.
    nonzero = np.abs(signal) > 1e-4
    gain_db = 20 * np.log10(np.abs(pcm[nonzero] / signal[nonzero]))
    assert np.max(np.abs(np.diff(gain_db))) < 0.05
    assert np.max(np.abs(gain_db)) <= 6.01


def test_leveler_is_chunk_invariant_and_resettable() -> None:
    """Transport packet boundaries cannot change the level control."""
    signal = np.concatenate((_tone(-28, 0.4), np.zeros(1600, dtype=np.float32), _tone(-12, 0.4)))
    leveler = SpeechLeveler(_RATE)
    reference = leveler.process(signal)
    leveler.reset()
    chunks = [leveler.process(signal[start : start + 317]) for start in range(0, len(signal), 317)]
    assert np.concatenate(chunks) == pytest.approx(reference, abs=1e-7)


def test_leveler_does_not_amplify_silence_or_decoder_residue() -> None:
    """Quiet noise alone never opens the upward leveling gate."""
    leveler = SpeechLeveler(_RATE)
    residue = _tone(-75, 0.4)
    assert np.array_equal(leveler.process(residue), residue)
    quiet = _tone(-30, 0.8)
    leveled = leveler.process(quiet)
    assert _rms_db(leveled[-3200:]) > _rms_db(quiet[-3200:]) + 3
    silence = np.zeros(1600, dtype=np.float32)
    assert np.array_equal(leveler.process(silence), silence)
    assert np.array_equal(leveler.process(residue), residue)
