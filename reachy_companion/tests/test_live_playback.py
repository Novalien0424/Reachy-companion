"""Offline Live PCM playback with real DSP and fake speaker hooks."""

import asyncio
from types import SimpleNamespace
from unittest.mock import Mock

import numpy as np
import pytest

from reachy_companion.hanova import audio_drain, music_hooks
from reachy_companion.live.playback import LivePlayback


class Clock:
    """Deterministic monotonic clock."""

    now = 100.0

    def __call__(self) -> float:
        """Return the current value."""
        return self.now


@pytest.fixture
def rig(monkeypatch: pytest.MonkeyPatch):
    """Use real filter and drain bookkeeping with synthetic PCM and mock hooks."""
    audio_drain.reset()
    started = Mock(side_effect=audio_drain.begin_response)
    generation = 0

    def on_response_created() -> None:
        nonlocal generation
        generation = started()

    def on_response_audio(samples: int, rate: int) -> None:
        audio_drain.note_enqueued(generation, samples, rate)

    def on_turn_ended(_deps) -> None:
        audio_drain.close_response(generation)

    ended = Mock(side_effect=on_turn_ended)
    monkeypatch.setattr(music_hooks, "on_response_created", on_response_created)
    monkeypatch.setattr(music_hooks, "on_response_audio", on_response_audio)
    monkeypatch.setattr(music_hooks, "on_assistant_turn_ended", ended)
    monkeypatch.setattr(music_hooks, "on_user_speech_candidate", Mock())
    monkeypatch.setenv("VOICEFX_PITCH_SEMITONES", "5")
    clock = Clock()
    played = Mock()
    audio = SimpleNamespace(clear_player=Mock())
    deps = SimpleNamespace(movement_manager=Mock(), reachy_mini=SimpleNamespace(media=SimpleNamespace(audio=audio)))
    queue = asyncio.Queue()
    yield SimpleNamespace(clock=clock, played=played, deps=deps, audio=audio, queue=queue, started=started, ended=ended)
    audio_drain.reset()


def _tone(milliseconds: int, freq: float = 440.0, amplitude: float = 7000.0) -> bytes:
    count = milliseconds * 24
    return (amplitude * np.sin(2 * np.pi * freq * np.arange(count) / 24000)).astype("<i2").tobytes()


def _silence(milliseconds: int) -> bytes:
    return bytes(milliseconds * 48)


def _read_pcm(queue: asyncio.Queue) -> np.ndarray:
    chunks = []
    while not queue.empty():
        rate, signal = queue.get_nowait()
        assert rate == 16000
        assert signal.dtype == np.int16
        chunks.append(signal)
    return np.concatenate(chunks) if chunks else np.empty(0, dtype=np.int16)


@pytest.mark.parametrize("enabled", [False, True])
def test_short_voice_drains_filter_tail(monkeypatch: pytest.MonkeyPatch, rig, enabled: bool) -> None:
    """A short utterance survives real WSOLA/resampler priming and tail flush."""
    monkeypatch.setenv("VOICEFX_ENABLED", "1" if enabled else "0")
    playback = LivePlayback(rig.deps, rig.queue, clock=rig.clock, on_played=rig.played)
    playback.feed(_silence(20))
    playback.feed(_tone(40))
    rig.clock.now += 0.2
    playback.tick()
    pcm = _read_pcm(rig.queue)
    assert pcm.size >= 400
    assert np.max(np.abs(pcm.astype(np.int32))) > 1000
    assert playback.played_count > 0
    assert playback.last_voiced >= 100.0
    rig.played.assert_not_called()
    audio_drain.note_chunk(pcm.size, 16000)
    audio_drain.note_queue_empty()
    playback.tick()
    assert rig.played.called
    rig.started.assert_called_once()
    rig.ended.assert_called_once()
    # After the real console's drain accounting catches up, motion ends.
    audio_drain.note_cleared()
    playback.tick()
    assert not playback.speaking
    rig.deps.movement_manager.set_speaking.assert_called_with(False)


@pytest.mark.parametrize("idle", [_silence(20), np.tile(np.array([-1, 0, 1], dtype="<i2"), 160).tobytes()])
def test_silent_packets_do_not_start_speaking(monkeypatch: pytest.MonkeyPatch, rig, idle: bytes) -> None:
    """Continuous transport silence cannot produce speech or activity hooks."""
    monkeypatch.setenv("VOICEFX_ENABLED", "1")
    playback = LivePlayback(rig.deps, rig.queue, clock=rig.clock, on_played=rig.played)
    for _ in range(100):
        playback.feed(idle)
        rig.clock.now += 0.02
        playback.tick()
    assert rig.queue.empty()
    assert not playback.speaking
    assert playback.played_count == 0
    assert playback.last_voiced == 0.0
    rig.started.assert_not_called()
    rig.ended.assert_not_called()
    rig.played.assert_not_called()


@pytest.mark.parametrize("enabled", [False, True])
def test_quiet_short_voice_is_played(monkeypatch: pytest.MonkeyPatch, rig, enabled: bool) -> None:
    """A quiet 40 ms backchannel counts as PCM even below the old voice threshold."""
    monkeypatch.setenv("VOICEFX_ENABLED", "1" if enabled else "0")
    playback = LivePlayback(rig.deps, rig.queue, clock=rig.clock, on_played=rig.played)
    playback.feed(_silence(20))
    playback.feed(_tone(40, amplitude=20))
    rig.clock.now += 0.2
    playback.tick()
    pcm = _read_pcm(rig.queue)
    assert pcm.size >= 400
    assert np.max(np.abs(pcm.astype(np.int32))) >= 10
    assert playback.played_count > 0
    rig.started.assert_called_once()
    rig.ended.assert_called_once()
    audio_drain.note_chunk(pcm.size, 16000)
    playback.tick()
    rig.played.assert_called()


def test_operator_reset_clears_old_audio_and_accepts_next_packet(monkeypatch: pytest.MonkeyPatch, rig) -> None:
    """Explicit clear resets the DSP and speaker, without a speech holdoff."""
    monkeypatch.setenv("VOICEFX_ENABLED", "1")
    playback = LivePlayback(rig.deps, rig.queue, clock=rig.clock, on_played=rig.played)
    playback.feed(_tone(140))
    assert playback.speaking
    playback.reset()
    assert not playback.speaking
    assert rig.queue.empty()
    rig.audio.clear_player.assert_called_once()
    assert audio_drain.outstanding_s() == 0
    rig.ended.assert_called_once()
    playback.tick()
    rig.played.assert_not_called()
    count = playback.played_count
    # The very next packets are owned by Live, even with no intervening silence.
    playback.feed(_tone(100, 660))
    rig.clock.now += 0.2
    playback.tick()
    pcm = _read_pcm(rig.queue)
    assert pcm.size > 0
    assert playback.played_count > count


def test_prior_buffer_does_not_report_new_playback(monkeypatch: pytest.MonkeyPatch, rig) -> None:
    """An earlier SDK sample cannot arm the callback for a freshly queued reply."""
    monkeypatch.setenv("VOICEFX_ENABLED", "0")
    audio_drain.note_chunk(16000, 16000)
    playback = LivePlayback(rig.deps, rig.queue, clock=rig.clock, on_played=rig.played)
    playback.feed(_tone(100))
    playback.tick()
    rig.played.assert_not_called()
    pcm = _read_pcm(rig.queue)
    audio_drain.note_chunk(pcm.size, 16000)
    playback.tick()
    rig.played.assert_called_once()


def test_long_output_is_bounded(monkeypatch: pytest.MonkeyPatch, rig) -> None:
    """A blocked consumer cannot accumulate arbitrarily many PCM chunks."""
    monkeypatch.setenv("VOICEFX_ENABLED", "0")
    playback = LivePlayback(rig.deps, rig.queue, clock=rig.clock, on_played=rig.played)
    for _ in range(100):
        playback.feed(_tone(20))
    assert rig.queue.qsize() <= 50
    assert rig.audio.clear_player.called


def test_voice_effect_changes_waveform(monkeypatch: pytest.MonkeyPatch, rig) -> None:
    """Use the same 24 kHz VoiceFX configuration as the deployed backend."""
    results = []
    for enabled in ("0", "1"):
        monkeypatch.setenv("VOICEFX_ENABLED", enabled)
        playback = LivePlayback(rig.deps, rig.queue, clock=rig.clock, on_played=rig.played)
        signal = _tone(300)
        for offset in range(0, len(signal), 960):
            playback.feed(signal[offset : offset + 960])
            rig.clock.now += 0.02
        rig.clock.now += 0.2
        playback.tick()
        results.append(_read_pcm(rig.queue))
        playback.reset()
    # Apart from the short bounded DSP tail, pitch must preserve duration.
    assert all(4800 <= len(pcm) <= 5440 for pcm in results)
    # Default +5 semitones should shift a clean 440 Hz tone upward.
    frequencies = []
    for pcm in results:
        center = pcm[1000:4000].astype(np.float64)
        spectrum = np.abs(np.fft.rfft(center * np.hanning(len(center))))
        frequencies.append(np.argmax(spectrum) * 16000 / len(center))
    assert frequencies[0] == pytest.approx(440, abs=8)
    assert frequencies[1] > frequencies[0] * 1.2


@pytest.mark.parametrize("enabled", [False, True])
def test_decoded_idle_after_speech_retires_music_and_motion(monkeypatch: pytest.MonkeyPatch, rig, enabled: bool) -> None:
    """Simulate the persistent one-bit residue measured on the Wireless peer."""
    monkeypatch.setenv("VOICEFX_ENABLED", "1" if enabled else "0")
    playback = LivePlayback(rig.deps, rig.queue, clock=rig.clock, on_played=rig.played)
    playback.feed(_tone(40, amplitude=20))
    residue = np.tile(np.array([-1, 0, 1], dtype="<i2"), 160).tobytes()
    for _ in range(60):
        playback.feed(residue)
        rig.clock.now += 0.02
        pcm = _read_pcm(rig.queue)
        if pcm.size:
            audio_drain.note_chunk(pcm.size, 16000)
        playback.tick()
    rig.started.assert_called_once()
    rig.ended.assert_called_once()
    audio_drain.note_cleared()
    playback.tick()
    assert not playback.speaking
    assert 0 < playback.played_count < 30
    playback.feed(_tone(100, amplitude=20))
    assert playback.speaking
