"""Offline Live PCM playback with real DSP and fake speaker hooks."""

import asyncio
from types import SimpleNamespace
from unittest.mock import Mock

import soxr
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
    for name in (
        "LIVE_SPEECH_GAIN_DB",
        "LIVE_SPEECH_LEVELING",
        "VOICEFX_GAIN_DB",
        "VOICEFX_COMB_MS",
        "VOICEFX_COMB_MIX",
        "VOICEFX_COMB_FEEDBACK",
        "VOICEFX_RINGMOD_HZ",
        "VOICEFX_RINGMOD_MIX",
        "VOICEFX_CEILING_DBFS",
        "VOICEFX_KNEE",
    ):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("VOICEFX_PITCH_SEMITONES", "5")
    clock = Clock()
    played = Mock()
    audio = SimpleNamespace(clear_player=Mock())
    deps = SimpleNamespace(movement_manager=Mock(), reachy_mini=SimpleNamespace(media=SimpleNamespace(audio=audio)))
    queue = asyncio.Queue()
    yield SimpleNamespace(
        clock=clock, played=played, deps=deps, audio=audio, queue=queue, started=started, ended=ended
    )
    audio_drain.reset()


def _tone(milliseconds: int, freq: float = 440.0, amplitude: float = 7000.0) -> bytes:
    count = milliseconds * 24
    return (amplitude * np.sin(2 * np.pi * freq * np.arange(count) / 24000)).astype("<i2").tobytes()


def _silence(milliseconds: int) -> bytes:
    return bytes(milliseconds * 48)


@pytest.mark.parametrize("gap", ["packets", "clock", "reset"])
def test_skip_early_greeting_as_a_whole_then_play_answer(rig, gap):
    """The arrival of a question must not expose a fragment of a skipped greeting."""
    player = LivePlayback(rig.deps, rig.queue, clock=rig.clock)
    player.feed(_tone(80), wait_for_pause=True)
    player.feed(_silence(40))
    player.feed(_tone(120))
    assert rig.queue.empty() and not player.speaking
    rig.started.assert_not_called()
    if gap == "packets":
        player.feed(_silence(200))
    elif gap == "clock":
        rig.clock.now += 0.22
    else:
        player.reset()
    player.feed(_tone(200))
    assert player.speaking
    count = rig.queue.qsize()
    player.feed(_tone(80), wait_for_pause=True)
    assert rig.queue.qsize() > count
    rig.started.assert_called_once()
    rig.audio.clear_player.assert_not_called()


def _read_pcm(queue: asyncio.Queue) -> np.ndarray:
    chunks = []
    while not queue.empty():
        rate, signal = queue.get_nowait()
        assert rate == 16000
        assert signal.dtype == np.int16
        chunks.append(signal)
    return np.concatenate(chunks) if chunks else np.empty(0, dtype=np.int16)


def _render(rig, data: bytes) -> tuple[np.ndarray, list[int]]:
    playback = LivePlayback(rig.deps, rig.queue, clock=rig.clock, on_played=rig.played)
    chunks = []
    for offset in range(0, len(data), 960):
        playback.feed(data[offset : offset + 960])
        chunks.append(_read_pcm(rig.queue))
        rig.clock.now += 0.02
    rig.clock.now += 0.2
    playback.tick()
    chunks.append(_read_pcm(rig.queue))
    playback.reset()
    return np.concatenate(chunks), [len(chunk) for chunk in chunks]


def _rms(pcm: np.ndarray) -> float:
    return float(np.sqrt(np.mean(pcm.astype(np.float64) ** 2)))


@pytest.mark.parametrize("enabled", [False, True])
def test_live_speech_gain_soft_voice_and_bypass(monkeypatch: pytest.MonkeyPatch, rig, enabled: bool) -> None:
    """Default +3 dB preserves packet timing, with the disabled path unaffected."""
    monkeypatch.setenv("VOICEFX_ENABLED", "1" if enabled else "0")
    monkeypatch.setenv("VOICEFX_GAIN_DB", "5")
    monkeypatch.setenv("LIVE_SPEECH_LEVELING", "false")
    data = _tone(300, amplitude=1000)
    monkeypatch.setenv("LIVE_SPEECH_GAIN_DB", "0")
    reference, timing = _render(rig, data)
    monkeypatch.delenv("LIVE_SPEECH_GAIN_DB")
    pcm, boosted_timing = _render(rig, data)
    assert timing == boosted_timing
    gain_db = 20 * np.log10(_rms(pcm) / _rms(reference))
    assert gain_db == pytest.approx(3.0 if enabled else 0.0, abs=0.03)


def test_live_speech_gain_respects_operator_settings(monkeypatch: pytest.MonkeyPatch, rig) -> None:
    """Explicit gain remains independent of VoiceFX's configured makeup gain."""
    monkeypatch.setenv("VOICEFX_ENABLED", "1")
    monkeypatch.setenv("VOICEFX_GAIN_DB", "-4")
    monkeypatch.setenv("LIVE_SPEECH_LEVELING", "false")
    monkeypatch.setenv("LIVE_SPEECH_GAIN_DB", "0")
    data = _tone(300, amplitude=1000)
    reference, _ = _render(rig, data)
    monkeypatch.setenv("LIVE_SPEECH_GAIN_DB", "-2")
    pcm, _ = _render(rig, data)
    assert 20 * np.log10(_rms(pcm) / _rms(reference)) == pytest.approx(-2.0, abs=0.03)
    monkeypatch.setenv("VOICEFX_GAIN_DB", "2")
    louder, _ = _render(rig, data)
    assert 20 * np.log10(_rms(louder) / _rms(pcm)) == pytest.approx(6.0, abs=0.03)


def test_live_speech_leveling_reduces_reply_volume_difference(monkeypatch: pytest.MonkeyPatch, rig) -> None:
    """A soft reply comes forward while a louder reply retains headroom."""
    monkeypatch.setenv("VOICEFX_ENABLED", "1")
    levels = []
    for amplitude in (1000.0, 12000.0):
        data = _tone(800, amplitude=amplitude)
        monkeypatch.setenv("LIVE_SPEECH_LEVELING", "false")
        reference, timing = _render(rig, data)
        monkeypatch.delenv("LIVE_SPEECH_LEVELING")
        pcm, leveled_timing = _render(rig, data)
        # The DSP emits on the same packet schedule and adds no buffering.
        assert timing[:-1] == leveled_timing[:-1]
        levels.append((20 * np.log10(_rms(reference)), 20 * np.log10(_rms(pcm))))
    soft, loud = levels
    assert soft[1] > soft[0] + 2
    assert loud[1] < loud[0] - 1
    assert loud[1] - soft[1] < loud[0] - soft[0] - 4


@pytest.mark.parametrize("enabled,gain", [(False, "3"), (True, "0")])
def test_live_speech_leveling_respects_bypass(monkeypatch: pytest.MonkeyPatch, rig, enabled: bool, gain: str) -> None:
    """VoiceFX bypass and explicit zero Live gain use the original path."""
    monkeypatch.setenv("VOICEFX_ENABLED", "1" if enabled else "0")
    monkeypatch.setenv("LIVE_SPEECH_GAIN_DB", gain)
    data = _tone(500, amplitude=1000)
    monkeypatch.setenv("LIVE_SPEECH_LEVELING", "false")
    reference, timing = _render(rig, data)
    monkeypatch.setenv("LIVE_SPEECH_LEVELING", "true")
    pcm, leveled_timing = _render(rig, data)
    assert timing == leveled_timing
    assert 20 * np.log10(_rms(pcm) / _rms(reference)) == pytest.approx(0, abs=0.03)


def test_live_speech_leveling_preserves_explicit_output_gain(monkeypatch: pytest.MonkeyPatch, rig) -> None:
    """The active leveler does not compensate for the operator's output gain."""
    monkeypatch.setenv("VOICEFX_ENABLED", "1")
    data = _tone(500, amplitude=1000)
    monkeypatch.setenv("LIVE_SPEECH_GAIN_DB", "-2")
    quiet, _ = _render(rig, data)
    monkeypatch.setenv("LIVE_SPEECH_GAIN_DB", "3")
    loud, _ = _render(rig, data)
    assert 20 * np.log10(_rms(loud) / _rms(quiet)) == pytest.approx(5, abs=0.03)


@pytest.mark.parametrize("ceiling_dbfs", [-1.0, -4.0, 0.0])
def test_live_speech_gain_limits_resampling_overshoot(
    monkeypatch: pytest.MonkeyPatch, rig, ceiling_dbfs: float
) -> None:
    """Full-scale peaky PCM cannot hit either int16 rail via the resampler."""
    monkeypatch.setenv("VOICEFX_ENABLED", "1")
    monkeypatch.setenv("VOICEFX_CEILING_DBFS", str(ceiling_dbfs))
    # Include sharp broadband edges with and without the pitch/comb processing.
    samples = np.frombuffer(_tone(300, freq=440.0, amplitude=32000), dtype="<i2")
    square = np.where(samples >= 0, 32767, -32768).astype("<i2")
    time = np.arange(samples.size) / 24000
    # A harmonic signal with speech-like syllable envelopes and high crest factor.
    speech = sum(weight * np.sin(2 * np.pi * freq * time) for freq, weight in ((220, 0.44), (660, 0.25), (1430, 0.2)))
    speech *= np.sin(np.pi * (time % 0.1) / 0.1) ** 2
    speech_pcm = (speech * (32700 / np.max(np.abs(speech)))).astype("<i2")
    limit = round(32768 * 10 ** (min(-3.0, ceiling_dbfs) / 20))
    for gain in ("3", "12"):
        monkeypatch.setenv("LIVE_SPEECH_GAIN_DB", gain)
        for signal in (samples, speech_pcm, square):
            pcm, _ = _render(rig, signal.tobytes())
            assert 2000 < np.max(np.abs(pcm.astype(np.int32))) <= limit
            assert not np.any((pcm == 32767) | (pcm == -32768))
            reconstructed = soxr.resample(pcm.astype(np.float32) / 32768, 16000, 64000, quality="HQ")
            assert np.max(np.abs(reconstructed)) < 1.0
        monkeypatch.setenv("VOICEFX_PITCH_SEMITONES", "0")
        monkeypatch.setenv("VOICEFX_COMB_MIX", "0")
        monkeypatch.setenv("VOICEFX_GAIN_DB", "0")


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
    playback.feed(_tone(300))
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
    for _ in range(400):
        playback.feed(_tone(20))
    assert rig.queue.qsize() <= 150
    assert rig.audio.clear_player.called
    assert playback.health.overflows >= 1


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
def test_decoded_idle_after_speech_retires_music_and_motion(
    monkeypatch: pytest.MonkeyPatch, rig, enabled: bool
) -> None:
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


def _chunks(queue: asyncio.Queue) -> int:
    return queue.qsize()


def test_the_start_of_speech_is_held_and_handed_over_at_once(monkeypatch: pytest.MonkeyPatch, rig) -> None:
    """The speaker gets a head start, so a short stall of the loop does not open a hole in a word."""
    monkeypatch.setenv("VOICEFX_ENABLED", "0")
    playback = LivePlayback(rig.deps, rig.queue, clock=rig.clock, on_played=rig.played)
    for _ in range(7):  # 140 ms: not yet the 160 ms cushion
        playback.feed(_tone(20))
        rig.clock.now += 0.02
    assert playback.speaking and rig.queue.empty()
    fed = 7
    while rig.queue.empty():  # the resampler keeps a few samples back
        playback.feed(_tone(20))
        rig.clock.now += 0.02
        fed += 1
    ahead = _read_pcm(rig.queue).size / 16000
    assert fed <= 10 and 0.16 <= ahead < 0.2
    # From here on packets pass straight through: the speaker is already ahead.
    playback.feed(_tone(40))
    assert _chunks(rig.queue) >= 1
    assert playback.health.bursts == 1 and playback.health.starved == 0


def test_a_burst_shorter_than_the_cushion_is_still_played(monkeypatch: pytest.MonkeyPatch, rig) -> None:
    """A one-syllable reply does not wait for audio that is not coming."""
    monkeypatch.setenv("VOICEFX_ENABLED", "0")
    playback = LivePlayback(rig.deps, rig.queue, clock=rig.clock, on_played=rig.played)
    playback.feed(_tone(60))
    assert rig.queue.empty()
    # Packets simply stop, as when the network drops them: released on time.
    rig.clock.now += 0.17
    playback.tick()
    assert rig.queue.empty()
    rig.clock.now += 0.04
    playback.tick()
    assert _read_pcm(rig.queue).size >= 900


def test_a_pause_shorter_than_the_cushion_does_not_delay_the_next_words(monkeypatch: pytest.MonkeyPatch, rig) -> None:
    """Only a speaker that has run dry gets a new cushion."""
    monkeypatch.setenv("VOICEFX_ENABLED", "0")
    playback = LivePlayback(rig.deps, rig.queue, clock=rig.clock, on_played=rig.played)
    for _ in range(20):
        playback.feed(_tone(20))
        rig.clock.now += 0.02
    _read_pcm(rig.queue)
    # The loop is away for 110 ms; the speaker still had 160 ms in hand.
    rig.clock.now += 0.11
    playback.feed(_tone(40))
    assert _chunks(rig.queue) >= 1 and playback.health.bursts == 1
    assert playback.health.late == [1, 1, 0] and playback.health.worst_arrival_ms == 130
    # Away for longer than what was in hand: the speaker ran out, so the
    # margin is rebuilt once, and the hole is counted.
    _read_pcm(rig.queue)
    rig.clock.now += 0.4
    playback.feed(_tone(40))
    assert rig.queue.empty() and playback.health.bursts == 2
    assert playback.health.starved == 1 and playback.health.starved_ms > 300


def test_the_cushion_can_be_switched_off(monkeypatch: pytest.MonkeyPatch, rig) -> None:
    """`LIVE_PLAYOUT_CUSHION_MS=0` restores immediate playback."""
    monkeypatch.setenv("VOICEFX_ENABLED", "0")
    monkeypatch.setenv("LIVE_PLAYOUT_CUSHION_MS", "0")
    playback = LivePlayback(rig.deps, rig.queue, clock=rig.clock, on_played=rig.played)
    playback.feed(_tone(40))
    assert _chunks(rig.queue) >= 1 and playback.health.bursts == 0


def test_a_stop_also_drops_held_speech(monkeypatch: pytest.MonkeyPatch, rig) -> None:
    """Speech still waiting for its cushion must not be heard after an interruption."""
    monkeypatch.setenv("VOICEFX_ENABLED", "0")
    playback = LivePlayback(rig.deps, rig.queue, clock=rig.clock, on_played=rig.played)
    playback.feed(_tone(100))
    playback.reset()
    rig.clock.now += 1.0
    playback.tick()
    assert rig.queue.empty() and not playback.speaking


def test_the_health_line_holds_counts_only(monkeypatch: pytest.MonkeyPatch, rig) -> None:
    """What is logged per session is numbers, in a fixed order."""
    monkeypatch.setenv("VOICEFX_ENABLED", "0")
    playback = LivePlayback(rig.deps, rig.queue, clock=rig.clock, on_played=rig.played)
    for _ in range(10):
        playback.feed(_tone(20))
        rig.clock.now += 0.02
    line = playback.health.summary()
    assert line.startswith("packets=10 bursts=1 late60=0 late120=0 late250=0 worst_arrival_ms=20 starved=0 ")
    assert [part.split("=")[0] for part in line.split()[7:]] == ["starved_ms", "queue_peak", "overflows"]
    assert all(part.split("=")[1].isdigit() for part in line.split())


def test_the_quiet_between_two_replies_is_not_counted_as_a_hole(rig) -> None:
    """Only a speaker that ran out while packets were due counts as starved."""
    playback = LivePlayback(rig.deps, rig.queue, clock=rig.clock, on_played=rig.played)
    for _reply in range(3):
        for _ in range(30):
            playback.feed(_tone(20))
            rig.clock.now += 0.02
        for _ in range(150):  # three seconds with nothing to say
            rig.clock.now += 0.02
            playback.tick()
        _read_pcm(rig.queue)

    assert playback.health.packets == 90
    assert playback.health.starved == 0 and playback.health.starved_ms == 0
