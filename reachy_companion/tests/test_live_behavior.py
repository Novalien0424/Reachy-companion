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
    """Offer expression and relevant recall without loading saved facts into either prompt."""
    add_memory_fact(tmp_path, "Synthetic private memory sentinel")
    prompt = build_instructions(tmp_path, mode, False)
    backend = backend_instructions()
    assert "開口就講重點，省略無資訊的前導語和確認句" in prompt
    assert "改口以新說法為準，自然接下去" in prompt
    assert "語調、節奏、笑聲自然隨情緒變化" in prompt
    assert "play_emotion 做肢體反應" in prompt
    assert "需要時才委派 recall 查相關記憶" in prompt
    assert "工具提供的近況自然接續，不猜身分或舊事" in prompt
    assert "recall 只查相關的非個人舊話題" in backend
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
        assert "不必叫名字" in mode_rules and "跟別人說話" in mode_rules
        assert "瑞奇開頭" in mode_rules and "把名字和剛才的請求連著說完" in mode_rules
        assert "影片庫有哪些只查不播" in prompt and "確認即將入睡才自然道別一句" in prompt
        assert "每個新請求及追問都須直接叫你" not in prompt
        assert "叫名後依新畫面" not in prompt
    elif mode is ConversationMode.GROUP:
        assert "每個新請求及追問都須直接叫你" in mode_rules


@pytest.mark.parametrize("mode", [ConversationMode.ONE_ON_ONE, ConversationMode.GROUP])
@pytest.mark.parametrize("name", ["瑞奇，", "Hey Richie, ", "Hello Richie, "])
@pytest.mark.parametrize("request_text", ["進入睡眠模式", "幫我查一下家裡的影片庫有哪些影片"])
def test_sleep_and_library_require_a_complete_fresh_address(mode, name, request_text) -> None:
    """Neither a request alone nor a name supplied afterwards can authorize a tool."""
    gate = LiveActionGuard(mode, clock=Clock())
    gate.input_delta(request_text, 0, 950)
    assert not gate.claim()
    gate.finish_input()
    gate.input_delta(name, 1800, 2500)
    assert not gate.claim()
    gate.finish_input()
    gate.input_delta(request_text, 5000, 6100)
    assert not gate.claim()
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
def test_named_turn_never_grants_the_next_speaker(mode, name):
    """One address grants one delegation, even when a friend speaks right away."""
    gate = LiveActionGuard(mode, clock=Clock())
    gate.input_delta(name + "，請畫一隻貓", 0, 800)
    assert gate.claim()
    assert not gate.claim()
    gate.input_delta("再畫一隻狗", 1000, 1800)
    assert not gate.caller_authorized()
    assert not gate.claim()


@pytest.mark.parametrize("phrase", ["停", "別播了", "睡覺", "下一段", "小明叫瑞奇停一下", "richies please stop", "我在說瑞奇"])
def test_room_speech_cannot_interrupt_or_act(phrase):
    """Mentioning the name to someone else is not an address."""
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


def test_solo_backchannel_and_mode_revocation() -> None:
    """Backchannels alone cannot authorize tools, and switching modes revokes prior grants."""
    clock = Clock()
    gate = LiveActionGuard(ConversationMode.ONE_ON_ONE, clock=clock)
    gate.input_delta("嗯嗯", 0, 1000)
    assert not gate.caller_authorized()
    gate.finish_input()
    gate.input_delta("瑞奇，想問另一個問題", 1000, 2000)
    assert gate.caller_authorized()
    gate.set_mode(ConversationMode.GROUP)
    assert not gate.caller_authorized()


@pytest.mark.parametrize("mode", [ConversationMode.ONE_ON_ONE, ConversationMode.GROUP])
def test_tv_cancels_open_followup_and_requires_address(mode: ConversationMode) -> None:
    """Enforce the TV address gate in both conversational modes."""
    gate = LiveActionGuard(mode, clock=Clock())
    gate.input_delta("瑞奇你好", 0, 1000)
    assert gate.caller_authorized()
    gate.set_tv(True)
    assert not gate.caller_authorized()
    gate.input_delta("我們去停車場吧", 1000, 2000)
    assert not gate.caller_authorized()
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
    gate.input_delta("好", 0, 200)
    assert not gate.caller_authorized()
    gate.finish_input()
    gate.input_delta("瑞奇，好", 2300, 2700, awaiting_youtube=True)
    assert gate.caller_authorized() and gate.youtube_consent()
    gate.finish_input()
    gate.input_delta("不要找 YouTube", 4000, 5000, awaiting_youtube=True)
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
