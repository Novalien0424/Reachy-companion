"""Offline tests for the Live voice prompt and tool authorization."""

from pathlib import Path

import pytest

from reachy_companion.memory import add_memory_fact
from reachy_companion.live.behavior import LiveActionGuard, build_instructions, backend_instructions
from reachy_companion.conversation_mode import ConversationMode


class Clock:
    """Provide a deterministic monotonic clock."""

    def __init__(self) -> None:
        """Set a nonzero starting time."""
        self.now = 100.0

    def __call__(self) -> float:
        """Read the current clock."""
        return self.now

    def advance(self, seconds: float) -> None:
        """Move the clock forward."""
        self.now += seconds


@pytest.fixture(autouse=True)
def isolate_env(monkeypatch: pytest.MonkeyPatch) -> None:
    """Keep tests independent of instance settings."""
    for name in ("PERSONA_FILE", "REALTIME_PARTY_ADDRESS_NAMES", "REALTIME_MIN_TURN_CHARS"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("REALTIME_PARTY_FOLLOWUP_S", "20")


def test_live_persona_and_policy_are_separate(tmp_path: Path) -> None:
    """Extract conversational traits without legacy tool procedures."""
    (tmp_path / "persona.md").write_text(
        "# Reachy\n\n## Personality\n- 愛講冷笑話。\n\n## Voice\n- 清楚自然。\n"
        "## Body\n- 呼叫 wait_for_user 和 `response.create`。\n",
        encoding="utf-8",
    )
    prompt = build_instructions(tmp_path, ConversationMode.GROUP, False)
    assert "愛講冷笑話" in prompt
    assert "清楚自然" in prompt
    assert "台灣國語" in prompt
    assert "多人聊天模式" in prompt
    assert "目前沒有分享畫面" in prompt
    for heading in ("Backchannel policy", "Interruption policy", "Delegation policy"):
        assert heading in prompt
    for legacy in ("wait_for_user", "response.create", "final_answer", "commentary"):
        assert legacy not in prompt
    assert "目前畫面分享中" in build_instructions(tmp_path, ConversationMode.ONE_ON_ONE, True)
    continuous = build_instructions(tmp_path, ConversationMode.RECORD, True)
    assert "紀錄模式保持安靜" in continuous and "禁止拍攝或分享畫面" not in continuous
    record = build_instructions(tmp_path, ConversationMode.RECORD, False)
    assert "紀錄模式禁止拍攝或分享畫面" in record
    assert "目前畫面分享中" not in record
    assert "已開始的操作先查狀態" in backend_instructions()


def test_plain_persona_and_default(tmp_path: Path) -> None:
    """Preserve plain-text custom traits and the packaged fallback."""
    assert "台灣繁體中文" in build_instructions(tmp_path, ConversationMode.ONE_ON_ONE, False)
    (tmp_path / "persona.md").write_text("用冷面笑匠的語氣聊天。", encoding="utf-8")
    assert "冷面笑匠" in build_instructions(tmp_path, ConversationMode.ONE_ON_ONE, False)


@pytest.mark.parametrize("mode", list(ConversationMode))
def test_live_prompt_restores_expression_and_memory_on_demand(tmp_path: Path, mode: ConversationMode) -> None:
    """Offer expression and memory lookup without loading saved facts into either prompt."""
    add_memory_fact(tmp_path, "Synthetic private memory sentinel")
    prompt = build_instructions(tmp_path, mode, False)
    backend = backend_instructions()
    assert "開口就講重點，省略無資訊的前導語和確認句" in prompt
    assert "改口以新說法為準，自然接下去" in prompt
    assert "語調、節奏、笑聲自然隨情緒變化" in prompt
    assert "play_emotion 做肢體反應" in prompt
    assert "開場給你的背景記憶可自然接續，不必背誦" in prompt
    assert "沒有的舊事委派查記憶，查不到就說不記得" in prompt
    assert "要你記住或忘記某事也委派" in prompt
    assert "工具提供的近況自然接續，不猜身分或舊事" in prompt
    assert "recall 查相關的舊話題，不列出所有記憶" in backend
    assert "長期記憶用台灣繁體中文，只存本人分享的非敏感資訊" in backend
    assert "Synthetic private memory sentinel" not in prompt + backend


@pytest.mark.parametrize("mode", list(ConversationMode))
def test_prompt_keeps_greeting_exception_inside_mode_policy(tmp_path: Path, mode: ConversationMode) -> None:
    """A trusted startup greeting never grants room speech or tool authority."""
    prompt = build_instructions(tmp_path, mode, True)
    mode_rules = prompt[prompt.index("目前模式：") : prompt.index("## Delegation policy")]
    if mode is ConversationMode.RECORD:
        assert "安靜記錄，不問候" in mode_rules
        assert "應一聲" not in mode_rules
    else:
        assert "僅可信的本機 developer 啟動指令明確要求時" in mode_rules
        assert "非紀錄模式可說一次簡短俏皮的通用問候" in mode_rules
        assert "不查資料、不認人、不呼叫工具、不授權後續" in mode_rules
        assert "讓他知道你在聽" in mode_rules and "還有下文就安靜聽完" in mode_rules
        assert "嗯，我在" not in prompt and "只聽到名字就等" not in prompt
    if mode is ConversationMode.ONE_ON_ONE:
        assert "使用任何工具都不必叫名字" in mode_rules and "旁人只說 STOP 也算" in mode_rules
        assert "叫名後" not in prompt and "瑞奇開頭" not in prompt
        assert "無須再檢查稱呼" in backend_instructions()
        assert "影片庫有哪些只查不播" in prompt and "確認即將入睡才自然道別一句" in prompt
        assert "每個新請求及追問都須直接叫你" not in prompt
        assert "叫名後依新畫面" not in prompt
    elif mode is ConversationMode.GROUP:
        assert "每個新請求及追問都須直接叫你" in mode_rules


@pytest.mark.parametrize("mode", [ConversationMode.ONE_ON_ONE, ConversationMode.GROUP])
@pytest.mark.parametrize("name", ["瑞奇，", "Hey Richie, ", "Hello Richie, "])
@pytest.mark.parametrize("request_text", ["進入睡眠模式", "幫我查一下家裡的影片庫有哪些影片"])
def test_sleep_and_library_accept_optional_name_in_solo(mode, name, request_text) -> None:
    """Solo accepts each fresh request. Group requires the address on that request."""
    gate = LiveActionGuard(mode, clock=Clock())
    gate.input_delta(request_text, 0, 950)
    assert gate.claim() is (mode is ConversationMode.ONE_ON_ONE)
    assert not gate.claim()
    gate.finish_input()
    gate.input_delta(name, 1800, 2500)
    assert not gate.claim()
    gate.finish_input()
    gate.input_delta(request_text, 5000, 6100)
    assert gate.claim() is (mode is ConversationMode.ONE_ON_ONE)
    gate.finish_input()
    gate.input_delta(name, 8000, 8550)
    gate.input_delta(request_text, 8600, 9600)
    assert gate.claim() and not gate.claim()


def test_group_requires_address_and_waits_through_name_pause() -> None:
    """Accumulate split names and wait a bounded time for the request."""
    clock = Clock()
    gate = LiveActionGuard(ConversationMode.GROUP, clock=clock)
    assert not gate.caller_authorized()
    gate.input_delta("等下去吃飯", 0, 1000)
    assert not gate.caller_authorized()
    gate.finish_input()
    gate.input_delta("瑞", 2000, 2300)
    gate.input_delta("奇", 2300, 2500)
    assert not gate.caller_authorized()
    gate.finish_input()
    clock.advance(1.4)
    gate.input_delta("現在幾點", 4000, 5000)
    assert gate.speech_only
    assert not gate.caller_authorized() and not gate.claim()


@pytest.mark.parametrize("mode", [ConversationMode.GROUP, ConversationMode.ONE_ON_ONE])
@pytest.mark.parametrize("name", ["Reachy", "Richie", "Ritchie", "瑞琪", "里奇", "瑞 奇", "嘿，瑞奇"])
def test_each_turn_has_its_own_permission(mode, name):
    """A second speaker can make a fresh request directly in Solo only."""
    gate = LiveActionGuard(mode, clock=Clock())
    gate.input_delta(name + "，請畫一隻貓", 0, 800)
    assert gate.claim()
    assert not gate.claim()
    gate.input_delta("再畫一隻狗", 1000, 1800)
    assert not gate.named
    assert gate.claim() is (mode is ConversationMode.ONE_ON_ONE)
    assert not gate.claim()


@pytest.mark.parametrize("phrase", ["停", "別播了", "睡覺", "下一段", "richies please stop", "unreachy stop", "Richie2 pause"])
def test_room_speech_cannot_interrupt_or_act(phrase):
    """Room speech without a complete name cannot authorize Group actions."""
    gate = LiveActionGuard(ConversationMode.GROUP, clock=Clock())
    gate.input_delta(phrase, 0, 800)
    assert not gate.take_stop()
    assert not gate.claim()


def test_short_pause_expires_and_split_stop_is_consumed_once():
    """Expire a lone name and consume an addressed stop once."""
    clock = Clock()
    gate = LiveActionGuard(ConversationMode.GROUP, clock=clock)
    gate.input_delta("瑞奇", 0, 500)
    gate.finish_input()
    clock.advance(3)
    gate.input_delta("請關燈", 3700, 4800)
    assert not gate.claim()
    gate.finish_input()
    gate.input_delta("Rich", 5000, 5400)
    gate.input_delta("ie, stop!", 5400, 6000)
    assert gate.take_stop()
    assert not gate.take_stop()


def test_unplayed_name_request_does_not_open_group_followup() -> None:
    """Withheld speech cannot authorize a new room conversation."""
    gate = LiveActionGuard(ConversationMode.GROUP, clock=Clock())
    gate.input_delta("瑞奇，你好", 0, 1000)
    assert gate.caller_authorized()
    gate.finish_input()
    gate.input_delta("今天吃什麼", 1000, 2000)
    assert not gate.caller_authorized()


def test_playback_cannot_extend_action_lease() -> None:
    """Continuous playback cannot sustain an indefinite lease."""
    clock = Clock()
    gate = LiveActionGuard(ConversationMode.GROUP, clock=clock)
    gate.input_delta("Reachy tell me a story", 0, 1000)
    assert gate.caller_authorized()
    clock.advance(16)
    assert not gate.caller_authorized()
    gate.input_delta("a long story", 1000, 2000)
    assert not gate.caller_authorized()


def test_solo_short_followup_and_mode_revocation() -> None:
    """Let Live interpret even short answers. Switching modes revokes prior grants."""
    clock = Clock()
    gate = LiveActionGuard(ConversationMode.ONE_ON_ONE, clock=clock)
    gate.input_delta("右", 0, 1000)
    assert gate.request == "右" and gate.claim()
    gate.finish_input()
    gate.input_delta("瑞奇，想問另一個問題", 1000, 2000)
    assert gate.caller_authorized()
    gate.set_mode(ConversationMode.GROUP)
    assert not gate.caller_authorized()


@pytest.mark.parametrize("mode", [ConversationMode.ONE_ON_ONE, ConversationMode.GROUP])
def test_tv_cancels_old_turn_and_keeps_mode_rules(mode: ConversationMode) -> None:
    """TV startup revokes stale permission but allows fresh Solo controls."""
    gate = LiveActionGuard(mode, clock=Clock())
    gate.input_delta("瑞奇你好", 0, 1000)
    assert gate.caller_authorized()
    gate.set_tv(True)
    assert not gate.caller_authorized()
    gate.input_delta("先暫停", 1000, 2000)
    assert gate.claim() is (mode is ConversationMode.ONE_ON_ONE)
    gate.finish_input()
    gate.input_delta("瑞奇，停一下", 2000, 3000)
    assert gate.caller_authorized()
    gate.set_tv(False)
    assert not gate.caller_authorized()


def test_record_only_accepts_controls_and_mode_changes_revoke() -> None:
    """Keep record mode quiet except for explicit allowed controls."""
    gate = LiveActionGuard(ConversationMode.RECORD, clock=Clock())
    gate.input_delta("今天的會議開始了", 0, 1000)
    assert not gate.caller_authorized()
    gate.finish_input()
    gate.input_delta("瑞奇你好", 1000, 2000)
    assert not gate.caller_authorized()
    gate.finish_input()
    gate.input_delta("瑞奇，總結一下", 2000, 3000)
    assert gate.caller_authorized()
    gate.set_mode(ConversationMode.ONE_ON_ONE)
    assert not gate.caller_authorized()
    # A delayed transcript from the previous mode cannot authorize output.
    gate.input_delta("瑞奇總結一下", 2000, 3000)
    assert not gate.caller_authorized()
    gate.input_delta("瑞奇，新的問題", 3000, 4000)
    assert gate.caller_authorized()


def test_explicit_privacy_revocation_without_address_and_split_fragments() -> None:
    """Consume a split spoken revocation once even while TV is active."""
    gate = LiveActionGuard(ConversationMode.GROUP, clock=Clock())
    gate.set_tv(True)
    gate.input_delta("不要再分享", 0, 1000)
    assert gate.should_stop_video()
    gate.input_delta("畫面", 1000, 1200)
    assert not gate.should_stop_video()
    gate.finish_input()
    gate.input_delta("turn off the camera", 2000, 3000)
    assert gate.should_stop_video()


def test_configured_name_and_late_transcripts(monkeypatch: pytest.MonkeyPatch) -> None:
    """Honor the configured address names and reject late mode transcripts."""
    monkeypatch.setenv("REALTIME_PARTY_ADDRESS_NAMES", "hello bot")
    gate = LiveActionGuard(ConversationMode.GROUP, clock=Clock())
    gate.input_delta("瑞奇你好", 0, 1000)
    assert not gate.caller_authorized()
    gate.finish_input()
    gate.input_delta("hello ", 2000, 2500)
    gate.input_delta("bot, how are you", 2500, 3000)
    assert gate.caller_authorized()
    gate.finish_input()
    gate.set_mode(ConversationMode.RECORD)
    gate.input_delta("hello bot summarize", 1000, 2500)
    assert not gate.caller_authorized()


def test_greeting_does_not_open_room_or_authorize_actions() -> None:
    """Speech from local prompts must never grant a tool or group follow-up."""
    gate = LiveActionGuard(ConversationMode.GROUP, clock=Clock())
    assert not gate.caller_authorized()
    gate.input_delta("我們去吃晚餐", 0, 1000)
    assert not gate.caller_authorized()
    gate.finish_input()
    gate.input_delta("瑞奇，現在幾點", 2000, 3000)
    assert gate.caller_authorized()


def test_tv_transition_keeps_confirmation_then_rejects_unaddressed_room_speech():
    """A TV acknowledgement cannot open an unrelated follow-up."""
    gate = LiveActionGuard(ConversationMode.GROUP, clock=Clock())
    gate.input_delta("瑞奇，請播放影片", 0, 1400)
    gate.set_tv(True, preserve_action=True)
    assert gate.caller_authorized()
    gate.input_delta("今", 1800, 2000)
    gate.input_delta("天吃什麼", 2000, 2450)
    assert not gate.caller_authorized()
    gate.finish_input()
    gate.input_delta("瑞奇，暫停", 3000, 3400)
    assert gate.caller_authorized()
    gate.finish_input()
    gate.input_delta("瑞奇，繼續播放", 5000, 5600)
    assert gate.caller_authorized()


def test_consent_to_youtube_needs_a_clear_answer():
    """A backchannel becomes meaningful only when an offer is pending."""
    gate = LiveActionGuard(ConversationMode.ONE_ON_ONE, clock=Clock())
    gate.input_delta("嗯", 0, 200)
    assert not gate.youtube_consent()
    gate.finish_input()
    gate.input_delta("好", 2300, 2700)
    assert gate.caller_authorized() and gate.youtube_consent()
    gate.finish_input()
    gate.input_delta("不要找 YouTube", 4000, 5000)
    assert not gate.youtube_consent()


@pytest.mark.parametrize("start,end", [("瑞奇，停", "車場在哪裡？"), ("Reachy stop", " sign 是什麼？")])
def test_fragment_is_not_a_stop(start, end):
    """A partial word must never terminate a request."""
    clock = Clock()
    guard = LiveActionGuard(ConversationMode.GROUP, clock=clock)
    guard.input_delta(start, 0, 600)
    assert not guard.take_stop()
    clock.advance(0.3)
    guard.input_delta(end, 600, 1200)
    clock.advance(1)
    assert not guard.take_stop() and guard.claim()


def test_named_stop_can_follow_without_silence():
    """Even with two people speaking continuously, a fresh name starts a new request."""
    clock = Clock()
    guard = LiveActionGuard(ConversationMode.GROUP, clock=clock)
    guard.input_delta("瑞奇，畫一隻貓", 0, 600)
    guard.input_delta("瑞奇，請先停止播放", 600, 1000)
    assert not guard.claim()
    clock.advance(0.51)
    assert guard.take_stop() and not guard.take_stop()


@pytest.mark.parametrize("phrase", ["STOP", "停", "停一下", "取消"])
def test_solo_standalone_stop_works_once_without_name(phrase):
    """A stop by any speaker is local and cannot dispatch a second action."""
    clock = Clock()
    gate = LiveActionGuard(ConversationMode.ONE_ON_ONE, clock=clock)
    gate.input_delta(phrase, 0, 600)
    assert not gate.claim() and not gate.take_stop()
    clock.advance(0.51)
    assert gate.take_stop() and not gate.take_stop() and not gate.claim()


def test_solo_stop_fragment_can_be_part_of_a_different_request():
    """Allow a later fragment to disambiguate a partial stop."""
    clock = Clock()
    gate = LiveActionGuard(ConversationMode.ONE_ON_ONE, clock=clock)
    gate.input_delta("stop", 0, 600)
    assert not gate.take_stop()
    gate.input_delta(" sign 是什麼？", 600, 1200)
    clock.advance(1)
    assert not gate.take_stop() and gate.claim()


def test_solo_uncaptioned_speech_expires_and_never_crosses_modes():
    """An early delegation requires recent speech in the current Solo visit."""
    clock = Clock()
    guard = LiveActionGuard(ConversationMode.ONE_ON_ONE, clock=clock)
    assert not guard.claim()
    guard.speech_started()
    clock.advance(16)
    assert not guard.claim()
    guard.speech_started()
    guard.set_mode(ConversationMode.GROUP)
    guard.set_mode(ConversationMode.ONE_ON_ONE)
    assert not guard.claim()
    guard.speech_started()
    assert guard.claim() and not guard.claim()
    assert not guard.request and not guard.youtube_consent()


@pytest.mark.parametrize("mode", [ConversationMode.ONE_ON_ONE, ConversationMode.GROUP])
@pytest.mark.parametrize(
    "parts,expected",
    [
        (["Can you, Rea", "chy, pause it?"], "Can you pause it?"),
        (["Pause it, ", "RICHIE!"], "Pause it!"),
        (["請幫我", "瑞奇", "查一下影片庫"], "請幫我 查一下影片庫"),
        (["播放下一段，瑞", "奇。"], "播放下一段。"),
        (["左，瑞奇"], "左"),
    ],
)
def test_name_anywhere_preserves_the_whole_request(mode, parts, expected):
    """A name at any position qualifies the current request exactly once."""
    gate = LiveActionGuard(mode, clock=Clock())
    for index, part in enumerate(parts):
        gate.input_delta(part, index * 400, (index + 1) * 400)
    assert gate.named and gate.request == expected
    assert gate.claim() and not gate.claim()


def test_name_at_end_preserves_negation_and_consent():
    """Keep the words before the address for transcript-based permissions."""
    gate = LiveActionGuard(ConversationMode.GROUP, clock=Clock())
    gate.input_delta("不要改找 YouTube，瑞奇。", 0, 1000)
    assert gate.named and not gate.youtube_consent()
    gate.finish_input()
    gate.input_delta("好，瑞奇。", 2000, 2600)
    assert gate.named and gate.youtube_consent()


def test_custom_name_in_the_middle_is_scoped_to_the_request(monkeypatch):
    """A configured alias works mid-sentence without granting another turn."""
    monkeypatch.setenv("REALTIME_PARTY_ADDRESS_NAMES", "hello bot")
    gate = LiveActionGuard(ConversationMode.GROUP, clock=Clock())
    gate.input_delta("Please, hello bot, look left", 0, 1000)
    assert gate.request == "Please look left" and gate.claim()
    gate.input_delta("Now right", 2000, 2600)
    assert not gate.named and not gate.claim()


@pytest.mark.parametrize("mode", [ConversationMode.ONE_ON_ONE, ConversationMode.GROUP])
def test_stop_with_trailing_name_and_caption_whitespace(mode):
    """The caption can begin with a blank and split before a trailing name."""
    gate = LiveActionGuard(mode, clock=Clock())
    gate.input_delta(" Stop,", 0, 240)
    gate.input_delta(" Richie!", 240, 620)
    assert gate.request == "Stop!"
    assert gate.take_stop() and not gate.take_stop()
    assert not gate.claim()
