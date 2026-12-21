"""Bounded Live PCM playback on the conversation event loop."""

from __future__ import annotations
import math
import time
import asyncio
import logging
from typing import Any, Callable

import soxr
import numpy as np
from numpy.typing import NDArray

from reachy_companion.hanova import audio_drain, music_hooks
from reachy_companion.live.leveler import SpeechLeveler
from reachy_companion.audio.voicefx import MAX_GAIN_DB, MIN_GAIN_DB, VoiceFX
from reachy_companion.audio.envparse import env_bool, env_float
from reachy_companion.openai_realtime import _StreamingResampler


logger = logging.getLogger(__name__)

_SOURCE_RATE = 24000
_OUTPUT_RATE = 16000
_MAX_QUEUE = 50
_CHUNK_SAMPLES = 320
_END_SILENCE_S = 0.18
_IDLE_PEAK = 3  # PCM16 decoder residue below -80 dBFS on Wireless
_PREROLL = 960  # Keep 40 ms of idle silence before the signal begins
_TAIL_PADDING = 6000  # 250 ms to drain the WSOLA and resampling lookahead
_SPEECH_GAIN_DB = 3.0
_OUTPUT_CEILING_DBFS = -3.0  # Leave reconstruction headroom even on sharp edges
_PCM_SCALE = 32768.0


class _SpeechResampler:
    """Resample voiced PCM in float so peaks are safe before integer conversion."""

    def __init__(self, gain_db: float, fx: VoiceFX) -> None:
        self._stream = soxr.ResampleStream(_SOURCE_RATE, _OUTPUT_RATE, 1, dtype="float32", quality="HQ")
        self._leveler = SpeechLeveler(_OUTPUT_RATE) if env_bool("LIVE_SPEECH_LEVELING", True) else None
        self._gain = np.float32(10.0 ** (gain_db / 20.0))
        ceiling_dbfs = min(_OUTPUT_CEILING_DBFS, fx.ceiling_dbfs)
        self._ceiling = np.float32(10.0 ** (ceiling_dbfs / 20.0))
        self._knee = self._ceiling * np.float32(fx.knee)
        self._span = self._ceiling - self._knee
        logger.info(
            "Live speech output gain %+.1f dB with %+.1f dBFS ceiling, speech leveling %s",
            gain_db,
            ceiling_dbfs,
            "on" if self._leveler is not None else "off",
        )

    @property
    def delay(self) -> float:
        """Return the output samples still held by the resampling filter."""
        return float(self._stream.delay())

    def reset(self) -> None:
        """Drop the resampler's pending output."""
        self._stream.clear()
        if self._leveler is not None:
            self._leveler.reset()

    def process(self, pcm: NDArray[np.int16]) -> NDArray[np.int16]:
        """Apply gain and the VoiceFX soft-knee curve after downsampling."""
        signal = self._stream.resample_chunk(pcm.astype(np.float32) / _PCM_SCALE)
        if self._leveler is not None:
            signal = self._leveler.process(signal)
        signal = signal * self._gain
        # A resampler can overshoot the 24 kHz VoiceFX ceiling. Keep that
        # overshoot in float until the final soft limiter, with no lookahead.
        magnitude = np.abs(signal)
        over = magnitude > self._knee
        excess = (magnitude[over] - self._knee) / self._span
        signal[over] = np.copysign(self._knee + self._span * np.tanh(excess), signal[over])
        result: NDArray[np.int16] = np.rint(signal * _PCM_SCALE).astype(np.int16)
        return result


class LivePlayback:
    """Play model PCM through the voice effects and track speaker activity.

    The existing LocalStream owns the SDK player. Queue accounting uses its
    existing audio_drain hooks, and the DSP stays in the same single-threaded
    streaming pipeline as the Realtime backend. No timer is driven by silent
    transport packets.
    """

    def __init__(
        self,
        deps: Any,
        queue: asyncio.Queue[Any],
        *,
        clock: Callable[[], float] = time.monotonic,
        on_played: Callable[[], None] | None = None,
    ) -> None:
        """Create a fresh speech pipeline for the active session."""
        self._deps = deps
        self._queue = queue
        self._on_played = on_played
        self._clock = clock
        self._fx = VoiceFX.from_env(24000)
        gain_db = env_float("LIVE_SPEECH_GAIN_DB", _SPEECH_GAIN_DB, lo=MIN_GAIN_DB, hi=MAX_GAIN_DB)
        self._resampler: _StreamingResampler | _SpeechResampler
        if self._fx.enabled and gain_db != 0.0:
            self._resampler = _SpeechResampler(gain_db, self._fx)
        else:
            self._resampler = _StreamingResampler(_SOURCE_RATE, _OUTPUT_RATE)
        self._active = False
        self._speaking = False
        self._response_open = False
        self._pre = np.empty(0, dtype=np.int16)
        self._silent_samples = 0
        self._last_input_voice = 0.0
        self._waiting_for_gap = False
        self._observed_spoke_until = audio_drain.spoke_until()
        self._sink_active = False
        self.last_voiced = 0.0
        self.played_count = 0

    @property
    def speaking(self) -> bool:
        """Whether speech still needs to reach the speaker."""
        return self._speaking

    def _reset_dsp(self) -> None:
        self._fx.reset()
        self._resampler.reset()
        self._pre = np.empty(0, dtype=np.int16)
        self._silent_samples = 0
        self._active = False
        self._waiting_for_gap = False

    def _set_speaking(self, value: bool) -> None:
        if self._speaking != value:
            self._speaking = value
            self._sink_active = False
            self._observed_spoke_until = audio_drain.spoke_until()
            self._deps.movement_manager.set_speaking(value)

    def _enqueue(self, pcm: NDArray[np.int16]) -> None:
        for start in range(0, pcm.size, _CHUNK_SAMPLES):
            chunk = pcm[start : start + _CHUNK_SAMPLES].copy()
            if not self._response_open:
                music_hooks.on_user_speech_candidate(self._deps)
                music_hooks.on_response_created()
                self._response_open = True
                self._set_speaking(True)
            if self._queue.qsize() >= _MAX_QUEUE or self._queue.full():
                logger.warning("Live speaker queue full; clearing stale buffered audio")
                self.reset()
                return
            music_hooks.on_response_audio(int(chunk.size), _OUTPUT_RATE)
            self._queue.put_nowait((_OUTPUT_RATE, chunk))
            if np.any(chunk):
                self.played_count += 1
                self.last_voiced = self._clock()

    def _process(self, pcm: NDArray[np.int16]) -> None:
        self._enqueue(self._resampler.process(self._fx.process(pcm)))

    def _finish(self) -> None:
        if self._active:
            # The filters hold samples internally. Drain them with zero padding,
            # always keeping the pending audio plus 40 ms for WSOLA overlap.
            # Retain longer effect decay (e.g. a high-feedback comb); the level
            # check only trims excess padding beyond the pending audio.
            pending = math.ceil(self._fx.pending_delay * _OUTPUT_RATE / _SOURCE_RATE + self._resampler.delay)
            tail = self._resampler.process(self._fx.process(np.zeros(_TAIL_PADDING, dtype=np.int16)))
            end = pending + 2 * _CHUNK_SAMPLES
            decay = np.flatnonzero(np.abs(tail.astype(np.int32)) >= 40)
            if decay.size:
                end = max(end, int(decay[-1]) + 1 + _CHUNK_SAMPLES)
            self._enqueue(tail[:end])
            self._reset_dsp()
        if self._response_open:
            self._response_open = False
            music_hooks.on_assistant_turn_ended(self._deps)

    def feed(self, data: bytes, *, wait_for_pause: bool = False) -> None:
        """Accept one little-endian 24 kHz mono PCM16 packet from the model."""
        if not data or len(data) % 2:
            return
        now = self._clock()
        pcm = np.frombuffer(data, dtype="<i2")
        voiced = pcm.max() > _IDLE_PEAK or pcm.min() < -_IDLE_PEAK
        # If an idle greeting would start over the caller's next words, skip
        # that entire burst. Never join it mid-word or cut an open response.
        if self._waiting_for_gap and now - self._last_input_voice >= _END_SILENCE_S:
            self._waiting_for_gap = False
        if not self._active and (self._waiting_for_gap or (wait_for_pause and voiced)):
            if voiced:
                self._waiting_for_gap = True
                self._last_input_voice = now
                self._silent_samples = 0
            else:
                self._silent_samples += pcm.size
                if self._silent_samples >= _SOURCE_RATE * _END_SILENCE_S:
                    self._waiting_for_gap = False
            return
        # After speech, decoded silence can hover at +/-1 indefinitely. Let
        # motion and music settle. Keep the quiet lead-in and process full
        # packets during speech, including the filter tail.
        if voiced:
            if not self._active:
                self._active = True
                if self._pre.size:
                    pcm = np.concatenate((self._pre, pcm))
                    self._pre = np.empty(0, dtype=np.int16)
            self._last_input_voice = now
            self._silent_samples = 0
            self._process(pcm)
        elif self._active:
            self._silent_samples += pcm.size
            if self._silent_samples >= _SOURCE_RATE * _END_SILENCE_S:
                self._finish()
            else:
                self._process(pcm)
        else:
            self._pre = np.concatenate((self._pre, pcm))[-_PREROLL:].copy()

    def tick(self) -> None:
        """Detect packet gaps, finish filter tails, and update audible state."""
        if self._active and self._clock() - self._last_input_voice >= _END_SILENCE_S:
            self._finish()
        if self._speaking:
            # LocalStream reports samples at the SDK sink. Queue admission
            # alone cannot report playback; queued audio may be cleared.
            # Retain the last drain stamp even if a short chunk has finished
            # between ticks.
            spoke_until = audio_drain.spoke_until()
            advanced = spoke_until > self._observed_spoke_until
            if advanced:
                self._sink_active = True
            if advanced or (self._sink_active and audio_drain.device_buffered_s() > 0):
                self.last_voiced = self._clock()
                if self._on_played is not None:
                    self._on_played()
            self._observed_spoke_until = spoke_until
            if not audio_drain.is_audible() and not self._response_open:
                self._set_speaking(False)

    def reset(self) -> None:
        """Discard the current speech, including queued and hardware-buffered PCM."""
        was_active = self._active or self._response_open or self._speaking
        self._reset_dsp()
        while not self._queue.empty():
            try:
                self._queue.get_nowait()
            except asyncio.QueueEmpty:
                break
        # Calling LocalStream.clear_audio_queue() here would invoke this
        # handler's external interrupt callback again. Use its same SDK seam.
        if was_active:
            audio = getattr(getattr(getattr(self._deps, "reachy_mini", None), "media", None), "audio", None)
            clear = getattr(audio, "clear_player", None) or getattr(audio, "clear_output_buffer", None)
            if callable(clear):
                try:
                    clear()
                except Exception:
                    logger.warning("Could not clear Live speaker buffer", exc_info=True)
        audio_drain.note_cleared()
        self._observed_spoke_until = audio_drain.spoke_until()
        if self._response_open:
            self._response_open = False
            music_hooks.on_assistant_turn_ended(self._deps)
        self._set_speaking(False)
