"""Bidirectional local audio stream with optional web settings UI.

If the selected backend is missing its required API key, a settings page is
served via the Reachy Mini Apps settings server so users can configure it.
"""

import os
import hmac
import json
import time
import asyncio
import logging
import ipaddress
import threading
from typing import TYPE_CHECKING, Any, List, Optional, Coroutine
from pathlib import Path
from collections.abc import Callable

import numpy as np

from reachy_mini import ReachyMini
from reachy_mini.io.jsonrpc import JsonRpcError
from reachy_mini.apps.jsonrpc_server import JsonRpcServer
from reachy_mini.media.media_manager import MediaBackend
from reachy_companion.config import (
    HF_BACKEND,
    LOCKED_PROFILE,
    HF_REALTIME_WS_URL_ENV,
    HF_LOCAL_CONNECTION_MODE,
    HF_DEPLOYED_CONNECTION_MODE,
    HF_REALTIME_CONNECTION_MODE_ENV,
    config,
    get_default_voice,
    get_hf_session_url,
    set_custom_profile,
    get_available_voices,
    get_hf_direct_ws_url,
    build_hf_direct_ws_url,
    has_hf_realtime_target,
    parse_hf_direct_target,
    get_hf_connection_selection,
    refresh_runtime_config_from_env,
)
from reachy_companion.hanova import audio_drain
from reachy_companion.prompts import get_session_voice, get_session_instructions
from reachy_companion.streaming import AdditionalOutputs, audio_to_float32
from reachy_companion.safe_write import write_text_whole
from reachy_companion.audio.envparse import env_bool
from reachy_companion.startup_settings import read_startup_settings, write_startup_settings
from reachy_companion.tools.core_tools import initialize_tools, dispatch_tool_call
from reachy_companion.tool_space_routes import register_tool_space_methods
from reachy_companion.personality_routes import (
    build_personality_ops,
    register_personality_methods,
)
from reachy_companion.profile_tool_routes import register_profile_tool_methods
from reachy_companion.audio.startup_config import apply_audio_startup_config
from reachy_companion.conversation_handler import AudioFrame, ConversationHandler


if TYPE_CHECKING:
    from reachy_companion.audio.local_vad import LocalSpeechFeed


try:
    # FastAPI is provided by the Reachy Mini Apps runtime
    from fastapi import FastAPI, Request, Response, HTTPException
    from pydantic import BaseModel
    from fastapi.responses import FileResponse
    from starlette.staticfiles import StaticFiles
except Exception:  # pragma: no cover - only loaded when settings_app is used
    FastAPI = object  # type: ignore
    FileResponse = object  # type: ignore
    StaticFiles = object  # type: ignore
    BaseModel = object  # type: ignore

logger = logging.getLogger(__name__)

# The operator's QA flag (2026-10-31): while it exists, /rpc carries the test-only
# `qa.tool`. In /tmp on purpose, so nothing persistent can leave it on.
QA_FLAG_PATH = "/tmp/reachy_qa"
_QA_TOOL_TIMEOUT_S = 90.0
_LIVE_CAMERA_PIN_ENV = "LIVE_CAMERA_CONTROL_PIN"


def _is_loopback(host: str | None) -> bool:
    if host == "localhost":
        return True
    try:
        return ipaddress.ip_address(host or "").is_loopback
    except ValueError:
        return False


def _local_camera_request(request: Request) -> bool:
    """Require both the socket peer and browser's URL host to be loopback."""
    return _is_loopback(request.client.host if request.client else None) and _is_loopback(request.url.hostname)


def _camera_pin() -> str:
    """Read the optional LAN access code without exposing it to the client."""
    pin = os.getenv(_LIVE_CAMERA_PIN_ENV, "").strip()
    return pin if len(pin) >= 16 else ""


def _detach_framework_root_routes(app: "FastAPI") -> None:
    """Strip framework routes that would shadow the settings UI."""
    routes = getattr(app, "router", None)
    routes = getattr(routes, "routes", None) if routes else getattr(app, "routes", None)
    if routes is None:
        return
    survivors = []
    for route in routes:
        path = getattr(route, "path", None)
        is_catch_all = isinstance(path, str) and path.startswith("/{") and path.endswith(":path}")
        if path in ("/", "/static") or is_catch_all:
            logger.debug("detaching framework-provided route %r (%s)", path, type(route).__name__)
            continue
        survivors.append(route)
    routes[:] = survivors


LOCAL_PLAYER_BACKEND = (
    getattr(MediaBackend, "LOCAL", None)
    or getattr(MediaBackend, "GSTREAMER", None)
    or getattr(MediaBackend, "DEFAULT", None)
)

HandlerFactory = Callable[[Optional[str]], ConversationHandler]

LEGACY_STARTUP_ENV_NAMES = (
    "REACHY_MINI_CUSTOM_PROFILE",
    "REACHY_MINI_VOICE_OVERRIDE",
)
# Backend start retry (wifi-recovery plan W1): the wait doubles from the base
# delay up to the cap while starts keep failing, and drops back to the base
# after a start that worked. An identical error is warned about at most once
# per interval; the repeats in between go to DEBUG, so a week offline costs the
# journal ~1000 lines instead of one every 5 s.
BACKEND_RETRY_DELAY_SECONDS = 5.0
BACKEND_RETRY_MAX_DELAY_SECONDS = 60.0
BACKEND_FAILURE_REPEAT_LOG_INTERVAL_SECONDS = 600.0
# How long the mic reader waits after a read that returned no frame.
_MIC_IDLE_BACKOFF_S = 0.005
# Local voice detection for the listening reaction (2026-10-28 local-VAD plan).
# On by default; 0/false leaves the antennas to the server's speech events alone.
LOCAL_VAD_ENV = "LOCAL_VAD_LISTENING"


def _load_local_speech_feed(sample_rate: int) -> "LocalSpeechFeed":
    """Import and load the local voice detector; blocking (a cold cache downloads the model).

    Imported here rather than at module level: onnxruntime is reachy-mini's
    dependency, not ours, and any failure to import or load it must only turn
    the feature off.
    """
    from reachy_companion.audio.local_vad import SileroVAD, LocalSpeechFeed

    if sample_rate != SileroVAD.SAMPLE_RATE:
        raise ValueError(f"it needs {SileroVAD.SAMPLE_RATE} Hz microphone audio, the robot reports {sample_rate} Hz")
    return LocalSpeechFeed(SileroVAD())


def _backoff_delay(base: float, consecutive_failures: int, cap: float) -> float:
    """Return the wait after ``consecutive_failures`` failed backend starts in a row."""
    doublings = min(max(consecutive_failures - 1, 0), 32)  # 2**32 * base is far past any cap
    return float(min(cap, base * 2**doublings))


class _BackendFailureLog:
    """Decide the log level for a failed backend start, so retries do not flood the journal."""

    def __init__(
        self,
        clock: Callable[[], float] = time.monotonic,
        interval: float = BACKEND_FAILURE_REPEAT_LOG_INTERVAL_SECONDS,
    ) -> None:
        """Track the last error text warned about and how often it has repeated since."""
        self._clock = clock
        self._interval = interval
        self._last_error: str | None = None
        self._last_warning_at = 0.0
        self._repeats = 0

    def record(self, error_text: str) -> tuple[int, int]:
        """Return ``(level, repeats)`` for this failure; ``repeats`` > 0 only on a periodic warning."""
        now = self._clock()
        if error_text != self._last_error:
            self._last_error = error_text
            self._last_warning_at = now
            self._repeats = 0
            return logging.WARNING, 0
        self._repeats += 1
        if now - self._last_warning_at >= self._interval:
            repeats, self._repeats = self._repeats, 0
            self._last_warning_at = now
            return logging.WARNING, repeats
        return logging.DEBUG, 0

    def reset(self) -> None:
        """Forget the last error, so the next failure is warned about again."""
        self._last_error = None
        self._repeats = 0


def _repeat_note(repeats: int) -> str:
    """Return the suffix a periodic warning carries about the repeats it stands for."""
    return f" (repeated {repeats} times since the last warning)" if repeats else ""


class LocalStream:
    """LocalStream using Reachy Mini's recorder/player."""

    def __init__(
        self,
        handler: ConversationHandler,
        robot: ReachyMini,
        *,
        settings_app: Optional[FastAPI] = None,
        instance_path: Optional[str] = None,
        handler_factory: HandlerFactory | None = None,
        startup_voice: Optional[str] = None,
    ):
        """Initialize the stream with a realtime handler and pipelines.

        - ``settings_app``: the Reachy Mini Apps FastAPI to attach settings endpoints.
        - ``instance_path``: directory where per-instance ``.env`` should be stored.
        - ``handler_factory``: builds a fresh handler for the currently selected backend.
        """
        self._robot = robot
        self._stop_event = asyncio.Event()
        self._restart_requested = asyncio.Event()
        self._tasks: List[asyncio.Task[None]] = []
        self._handler_factory = handler_factory
        self._voice_override = startup_voice
        self._settings_app: Optional[FastAPI] = settings_app
        self._instance_path: Optional[str] = instance_path
        self._settings_initialized = False
        self._asyncio_loop = None
        self._mic_muted = False  # mic starts live; the UI toggles it via the settings API
        self._live_control_lock = asyncio.Lock()
        self._audio_warming_up = False
        # Set once the local voice detector has loaded; read (and dropped on a
        # failure) by the microphone reader thread.
        self._local_speech: LocalSpeechFeed | None = None
        self._backend_connection_state = "not_started"
        self._backend_error: str | None = None
        self._backend_retry_delay = BACKEND_RETRY_DELAY_SECONDS
        self._backend_retry_max_delay = BACKEND_RETRY_MAX_DELAY_SECONDS
        self._backend_start_failures = 0
        self._backend_failure_log = _BackendFailureLog()
        # JSON-RPC control surface (mounted at /rpc in _init_settings_ui_if_needed).
        # Notifications (conversation.turn/phase/transcript/activity) are pushed
        # here from activity + transcripts. Survives handler rebuilds (mounted once).
        self._rpc: Optional[JsonRpcServer] = None
        self._last_turn_state: Optional[str] = None
        # Per-role throttle timestamps for conversation.level (orb audio meter).
        self._last_level_emit: dict[str, float] = {}
        self._install_handler(handler)

    def _install_handler(self, handler: ConversationHandler) -> None:
        """Set the active handler and wire LocalStream-owned helpers into it."""
        previous = getattr(self, "handler", None)
        if callable(getattr(type(handler), "set_mic_muted", None)):
            handler.set_mic_muted(self._mic_muted)  # type: ignore[attr-defined]
            if getattr(previous, "video_paused", False) is True:
                handler.video_paused = True  # type: ignore[attr-defined]
        self.handler = handler
        self.handler._clear_queue = self.clear_audio_queue
        self._attach_observers_to_handler()

    @property
    def settings_app(self) -> Optional[FastAPI]:
        """The settings FastAPI this stream mounts onto, or None.

        D-018: the media-route integration tests drive the *real* console object
        and need the app it actually mounted onto, not a stand-in
        (review round 1 finding 11, round 2 finding 13).
        """
        return self._settings_app

    def _attach_observers_to_handler(self) -> None:
        """Wire the handler's activity + transcript observers to JSON-RPC pushes."""
        setter = getattr(self.handler, "set_activity_observer", None)
        if callable(setter):
            setter(self._dispatch_activity)
        transcript_setter = getattr(self.handler, "set_transcript_observer", None)
        if callable(transcript_setter):
            transcript_setter(self._dispatch_transcript)

    def _dispatch_transcript(self, role: str, text: str, final: bool) -> None:
        """Push a conversation.transcript notification to JSON-RPC clients."""
        if self._rpc is not None:
            self._rpc.broadcast_threadsafe(
                "conversation.transcript",
                {"role": role, "text": text, "final": final},
            )

    # Audio level meter for the client orb. RMS is scaled into a visible 0..1
    # range and capped to ~15 Hz so it stays light on the DataChannel.
    _LEVEL_INTERVAL_S = 1.0 / 15.0
    _LEVEL_GAIN = 6.0

    def _emit_level(self, role: str, frame: Any) -> None:
        """Emit a throttled conversation.level (RMS) for ``role`` (user/assistant)."""
        if self._rpc is None:
            return
        now = time.monotonic()
        if now - self._last_level_emit.get(role, 0.0) < self._LEVEL_INTERVAL_S:
            return
        self._last_level_emit[role] = now
        try:
            samples = audio_to_float32(frame)
            rms = float(np.sqrt(np.mean(np.square(samples)))) if samples.size else 0.0
        except Exception:
            return
        level = max(0.0, min(1.0, rms * self._LEVEL_GAIN))
        self._rpc.broadcast_threadsafe("conversation.level", {"role": role, "rms": round(level, 3)})

    # Map backend activity reasons to the orb's turn states (mirrors the old
    # browser orb's mapActivityToState so the orb reliably reaches listening/
    # thinking/speaking across the reasons the HF handler actually emits).
    # Transcript text is delivered separately via the transcript observer.
    _REASON_TO_TURN = {
        "user_speech_started": "listening",
        "user_transcription_delta": "listening",
        "user_speech_stopped": "thinking",
        "user_transcription_completed": "thinking",
        "response_created": "thinking",
        "tool_call_received": "thinking",
        "tool_result_ready": "thinking",
        "assistant_audio_delta": "speaking",
        "assistant_transcript_done": "ready",
    }

    def _dispatch_activity(self, reason: str) -> None:
        """Fan one activity reason out to JSON-RPC clients."""
        if self._rpc is not None:
            # Raw reason (the browser orb maps it exactly like the old SSE feed)...
            self._rpc.broadcast_threadsafe("conversation.activity", {"reason": reason})
            # ...plus a semantic turn state for clients without that mapping (mobile).
            state = self._REASON_TO_TURN.get(reason)
            if state and state != self._last_turn_state:
                self._last_turn_state = state
                self._rpc.broadcast_threadsafe("conversation.turn", {"state": state})

    def _emit_phase(self, phase: str, reason: Optional[str] = None) -> None:
        """Push a conversation.phase notification to JSON-RPC clients."""
        if self._rpc is not None:
            self._rpc.broadcast_threadsafe("conversation.phase", {"phase": phase, "reason": reason})

    def seconds_since_activity(self) -> float:
        """Seconds since the live handler last saw conversation activity."""
        return time.monotonic() - self.handler.last_activity_time

    def _read_env_lines(self, env_path: Path) -> list[str]:
        """Load env file contents or a template as a list of lines."""
        inst = env_path.parent
        try:
            if env_path.exists():
                try:
                    return env_path.read_text(encoding="utf-8").splitlines()
                except Exception:
                    return []
            template_text = None
            ex = inst / ".env.example"
            if ex.exists():
                try:
                    template_text = ex.read_text(encoding="utf-8")
                except Exception:
                    template_text = None
            if template_text is None:
                try:
                    cwd_example = Path.cwd() / ".env.example"
                    if cwd_example.exists():
                        template_text = cwd_example.read_text(encoding="utf-8")
                except Exception:
                    template_text = None
            if template_text is None:
                packaged = Path(__file__).parent / ".env.example"
                if packaged.exists():
                    try:
                        template_text = packaged.read_text(encoding="utf-8")
                    except Exception:
                        template_text = None
            return template_text.splitlines() if template_text else []
        except Exception:
            return []

    def _backend_connected(self) -> bool:
        """Return whether the active handler currently has a realtime connection."""
        live = self._live_status()
        if live["model"]:
            return bool(live["connected"])
        try:
            handler_state = vars(self.handler)
        except TypeError:
            handler_state = {}
        return handler_state.get("connection") is not None

    def _live_status(self) -> dict[str, Any]:
        """Read the optional Live-specific status from the current handler."""
        handler = self.handler
        if callable(getattr(type(handler), "live_status", None)):
            status = handler.live_status()  # type: ignore[attr-defined]
            return {
                "available": bool(status["available"]),
                "connected": bool(status["connected"]),
                "sharing": bool(status["sharing"]),
                "continuous": bool(status.get("continuous")),
                "paused": bool(status.get("paused")),
                "frames": int(status.get("frames", 0)),
                "video_packets": int(status.get("video_packets", 0)),
                "remaining_s": None if status.get("continuous") else min(120, max(0, int(status["remaining_s"]))),
                "mode": status["mode"],
                "model": status["model"],
            }
        return {"available": False, "connected": False, "sharing": False, "remaining_s": 0, "mode": "", "model": ""}

    async def _set_live_video(self, enabled: bool) -> dict[str, Any]:
        """Serialize consent changes on the handler's own conversation loop."""
        async with self._live_control_lock:
            handler = self.handler
            status = self._live_status()
            if not status["model"]:
                raise ValueError("Live is not selected.")
            if enabled:
                if self._mic_muted or self._restart_requested.is_set() or self._stop_event.is_set():
                    raise ValueError("Camera sharing requires an active, unmuted session.")
                if (
                    not status["available"]
                    or not status["connected"]
                    or (status["mode"] != "solo" and not status["continuous"])
                    or status["sharing"]
                ):
                    raise ValueError("Camera sharing is unavailable or already active.")
            await handler.set_video_sharing(enabled)  # type: ignore[attr-defined]
            # Mute/restart can be requested by another thread while enabling.
            if enabled and (self._mic_muted or self._restart_requested.is_set() or self._stop_event.is_set()):
                await handler.set_video_sharing(False)  # type: ignore[attr-defined]
            return self._live_status()

    async def _change_live_video_on_loop(self, enabled: bool) -> dict[str, Any]:
        loop = self._asyncio_loop
        if loop is None or not loop.is_running():
            raise ValueError("No active conversation session.")
        future = asyncio.run_coroutine_threadsafe(self._set_live_video(enabled), loop)
        return await asyncio.shield(asyncio.wrap_future(future))

    def _can_rebuild_handler(self) -> bool:
        """Return whether LocalStream can construct handlers for backend changes."""
        return self._handler_factory is not None

    def _build_handler_for_current_backend(self) -> ConversationHandler:
        """Create and install a fresh handler for the current runtime backend config."""
        if self._handler_factory is None:
            return self.handler
        handler = self._handler_factory(self._voice_override)
        self._install_handler(handler)
        return handler

    async def _shutdown_active_handler(self) -> None:
        """Best-effort shutdown for the currently active handler."""
        try:
            await self.handler.shutdown()
        except asyncio.CancelledError:
            raise
        except Exception as e:
            logger.debug("Active handler shutdown ignored during restart: %s", e)

    def _mark_restart_requested(self, reason: str) -> None:
        """Request a backend restart from a synchronous route handler."""
        logger.info("Backend restart requested: %s", reason)
        self._set_backend_connection_state("connecting")
        loop = self._asyncio_loop
        if loop is not None and loop.is_running():
            asyncio.run_coroutine_threadsafe(self.request_backend_restart(reason), loop)
            return
        self._restart_requested.set()

    async def request_backend_restart(self, reason: str) -> None:
        """Ask the startup loop to rebuild the backend and stop the current handler."""
        self._set_backend_connection_state("connecting")
        self._restart_requested.set()
        await self._shutdown_active_handler()

    async def _sleep_or_restart_requested(self, delay: float) -> None:
        """Sleep for a retry interval, waking early if a restart is requested."""
        if self._restart_requested.is_set():
            return
        try:
            await asyncio.wait_for(self._restart_requested.wait(), timeout=delay)
        except asyncio.TimeoutError:
            pass

    @staticmethod
    def _format_backend_error(error: BaseException | str) -> str:
        """Return a compact user-facing backend error string."""
        if isinstance(error, str):
            return error
        message = str(error).strip()
        if message:
            return f"{type(error).__name__}: {message}"
        return type(error).__name__

    def _set_backend_connection_state(self, state: str, error: BaseException | str | None = None) -> None:
        """Update backend connection status exposed through the settings UI."""
        self._backend_connection_state = state
        if error is not None:
            self._backend_error = self._format_backend_error(error)
        elif state != "disconnected":
            self._backend_error = None

    def _backend_connection_status(self) -> dict[str, object]:
        """Return the backend connection state exposed in the settings API."""
        connected = self._backend_connected()
        state = "connected" if connected else self._backend_connection_state
        return {
            "backend_connected": connected,
            "backend_connection_state": state,
            "backend_error": None if connected else self._backend_error,
        }

    def _persist_env_values(self, updates: dict[str, str]) -> None:
        """Persist non-empty environment values in memory and in the instance `.env`."""
        normalized_updates = {name: (value or "").strip() for name, value in updates.items()}
        normalized_updates = {name: value for name, value in normalized_updates.items() if value}
        if not normalized_updates:
            return

        for env_name, value in normalized_updates.items():
            try:
                os.environ[env_name] = value
            except Exception:
                pass
        refresh_runtime_config_from_env()

        if not self._instance_path:
            return
        try:
            inst = Path(self._instance_path)
            env_path = inst / ".env"
            lines = self._read_env_lines(env_path)
            for env_name, value in normalized_updates.items():
                replaced = False
                for i, ln in enumerate(lines):
                    if ln.strip().startswith(f"{env_name}="):
                        lines[i] = f"{env_name}={value}"
                        replaced = True
                        break
                if not replaced:
                    lines.append(f"{env_name}={value}")
            final_text = "\n".join(lines) + "\n"
            write_text_whole(env_path, final_text)
            logger.info("Persisted %s to %s", ", ".join(sorted(normalized_updates)), env_path)

            try:
                from dotenv import load_dotenv

                load_dotenv(dotenv_path=str(env_path))
            except Exception:
                pass
            refresh_runtime_config_from_env()
        except Exception as e:
            logger.warning("Failed to persist %s: %s", ", ".join(sorted(normalized_updates)), e)

    def _remove_persisted_env_values(self, env_names: tuple[str, ...]) -> None:
        """Remove keys from the instance `.env` without mutating the current runtime."""
        normalized_names = tuple(sorted({name.strip() for name in env_names if name and name.strip()}))
        if not normalized_names or not self._instance_path:
            return

        env_path = Path(self._instance_path) / ".env"
        if not env_path.exists():
            return

        try:
            lines = env_path.read_text(encoding="utf-8").splitlines()
            filtered_lines = [
                line
                for line in lines
                if not any(line.strip().startswith(f"{env_name}=") for env_name in normalized_names)
            ]
            if filtered_lines == lines:
                return

            final_text = "\n".join(filtered_lines)
            if final_text:
                final_text += "\n"
            write_text_whole(env_path, final_text)
            logger.info("Removed %s from %s", ", ".join(normalized_names), env_path)
        except Exception as e:
            logger.warning("Failed to remove %s: %s", ", ".join(normalized_names), e)

    def _persist_hf_direct_connection(self, host: str, port: int) -> None:
        """Persist a direct Hugging Face websocket target."""
        self._persist_env_values(
            {
                HF_REALTIME_CONNECTION_MODE_ENV: HF_LOCAL_CONNECTION_MODE,
                HF_REALTIME_WS_URL_ENV: build_hf_direct_ws_url(host, port),
            }
        )

    def _persist_hf_allocator_connection(self) -> None:
        """Persist the deployed Hugging Face allocator mode."""
        self._persist_env_values({HF_REALTIME_CONNECTION_MODE_ENV: HF_DEPLOYED_CONNECTION_MODE})
        self._remove_persisted_env_values(("HF_REALTIME_SESSION_URL",))

    def _persist_personality(self, profile: Optional[str], voice_override: Optional[str] = None) -> None:
        """Persist startup profile and voice in instance-local UI settings."""
        if LOCKED_PROFILE is not None:
            return
        selection = (profile or "").strip() or None
        normalized_voice_override = (voice_override or "").strip() or None
        set_custom_profile(selection)

        if not self._instance_path:
            return
        try:
            write_startup_settings(
                self._instance_path,
                profile=selection,
                voice=normalized_voice_override,
            )
            self._remove_persisted_env_values(LEGACY_STARTUP_ENV_NAMES)
            logger.info("Persisted startup personality settings to %s", Path(self._instance_path))
        except Exception as e:
            logger.warning("Failed to persist startup personality settings: %s", e)

    def _read_persisted_personality(self) -> Optional[str]:
        """Read the saved startup personality from instance-local UI settings."""
        return read_startup_settings(self._instance_path).profile

    async def apply_personality(self, profile: Optional[str]) -> str:
        """Apply a personality by updating config and restarting the active backend."""
        previous_profile = config.REACHY_MINI_CUSTOM_PROFILE
        set_custom_profile(profile)
        try:
            get_session_instructions()
            get_session_voice(default=get_default_voice())
            initialize_tools(force=True)
        except Exception:
            set_custom_profile(previous_profile)
            raise

        await self.request_backend_restart("personality_changed")
        return "Applied personality and restarting backend."

    async def get_available_voices(self) -> list[str]:
        """Return the voices available for the selected backend."""
        if self._live_status()["model"]:
            return await self.handler.get_available_voices()
        return get_available_voices()

    def get_current_voice(self) -> str:
        """Return the currently selected voice override or profile voice."""
        if self._live_status()["model"]:
            return self.handler.get_current_voice()
        if self._voice_override:
            return self._voice_override
        try:
            return get_session_voice(default=get_default_voice())
        except Exception as exc:
            logger.warning("Failed to resolve the current profile voice: %s", exc)
            return get_default_voice()

    async def change_voice(self, voice: str) -> str:
        """Change the voice through the active handler."""
        handler = self.handler
        is_live = bool(self._live_status()["model"])
        try:
            status = await handler.change_voice(voice)
        except asyncio.CancelledError:
            raise
        except Exception as e:
            logger.error("Error changing voice to %r: %s", voice, e)
            return f"Failed to change voice: {e}"

        try:
            current_voice = handler.get_current_voice()
            if is_live:
                if isinstance(current_voice, str) and current_voice == voice.strip().lower():
                    self._persist_env_values({"LIVE_VOICE": current_voice})
                return status
            if isinstance(current_voice, str) and current_voice.strip():
                self._voice_override = current_voice
        except Exception as e:
            logger.debug("Could not sync LocalStream voice override after voice change: %s", e)
        if self._voice_override and not is_live:
            self._persist_voice_override(self._voice_override)
        return status

    def _persist_voice_override(self, voice: str) -> None:
        """Persist the chosen voice as the startup voice, keeping the startup profile."""
        if not self._instance_path:
            return
        try:
            existing = read_startup_settings(self._instance_path)
            write_startup_settings(self._instance_path, profile=existing.profile, voice=voice)
        except Exception as e:
            logger.warning("Failed to persist startup voice: %s", e)

    def _init_settings_ui_if_needed(self) -> None:
        """Attach minimal settings UI to the settings app.

        Always mounts the UI when a settings_app is provided so that users
        see a confirmation message even if the API key is already configured.
        """
        if self._settings_initialized:
            return
        if self._settings_app is None:
            return
        settings_app = self._settings_app

        static_dir = Path(__file__).parent / "static"
        index_file = static_dir / "index.html"
        logger.info("Serving settings UI from %s", static_dir)

        # Framework pre-registers GET / and /static; strip them so our routes aren't shadowed.
        _detach_framework_root_routes(settings_app)

        if hasattr(settings_app, "mount"):
            try:
                settings_app.mount("/static", StaticFiles(directory=str(static_dir)), name="static")
            except Exception:
                logger.exception("Failed to mount settings UI static assets")
                raise

        # D-018 / R6: serve the ported media cache from this same uvicorn, which
        # already binds 0.0.0.0:7860 (main.py:358). A Chromecast on the LAN then
        # fetches HANOVA_MEDIA_HTTP_BASE + /hanova-media/<kind>/<file>. Failure
        # to mount degrades casting to unavailable; it must not abort startup.
        from reachy_companion.hanova.media_store import mount_media_routes

        mount_media_routes(settings_app, self._instance_path)

        def _status_payload() -> dict[str, object]:
            hf_session_url = get_hf_session_url()
            hf_ws_url = get_hf_direct_ws_url()
            hf_direct_host, hf_direct_port = parse_hf_direct_target(hf_ws_url)
            hf_connection_selection = get_hf_connection_selection()
            has_hf_connection = hf_connection_selection.has_target
            backend_connection = self._backend_connection_status()
            live = self._live_status()
            if live["model"]:
                return {
                    "backend": "live",
                    "has_key": bool(os.getenv("OPENAI_API_KEY")),
                    "can_proceed": live["connected"],
                    "requires_restart": not self._can_rebuild_handler(),
                    "live": live,
                    **backend_connection,
                }
            return {
                "backend": HF_BACKEND,
                "has_key": has_hf_connection,
                "has_hf_session_url": bool(hf_session_url),
                "has_hf_ws_url": bool(hf_ws_url),
                "has_hf_connection": has_hf_connection,
                "hf_connection_mode": hf_connection_selection.mode,
                "hf_direct_host": hf_direct_host,
                "hf_direct_port": hf_direct_port,
                "can_proceed": has_hf_connection,
                "can_proceed_with_hf": has_hf_connection,
                "requires_restart": not self._can_rebuild_handler(),
                **backend_connection,
            }

        # GET / -> index.html
        @settings_app.get("/")
        def _root() -> FileResponse:
            return FileResponse(str(index_file))

        # GET /favicon.ico -> optional, avoid noisy 404s on some browsers
        @settings_app.get("/favicon.ico")
        def _favicon() -> Response:
            return Response(status_code=204)

        # Camera consent belongs only to the local settings HTTP service.
        # /rpc also reaches remote WebRTC clients and cannot check browser origin
        # or the peer address.
        @settings_app.get("/live/status")
        def _live_camera_status(request: Request, response: Response) -> dict[str, Any]:
            response.headers["Cache-Control"] = "no-store"
            local = _local_camera_request(request)
            return {
                **self._live_status(),
                "muted": self._mic_muted,
                "start_allowed_here": local or bool(_camera_pin()),
                "pin_required": not local,
            }

        async def _live_request(request: Request, response: Response) -> dict[str, Any]:
            response.headers["Cache-Control"] = "no-store"
            expected_origin = f"{request.url.scheme}://{request.url.netloc}"
            if request.headers.get("origin") != expected_origin:
                raise HTTPException(status_code=403, detail="Same-origin request required.")
            if request.headers.get("sec-fetch-site", "same-origin") != "same-origin":
                raise HTTPException(status_code=403, detail="Same-origin request required.")
            if request.headers.get("content-type", "").split(";")[0].strip() != "application/json":
                raise HTTPException(status_code=415, detail="JSON request required.")
            try:
                body = await request.json()
            except ValueError:
                raise HTTPException(status_code=400, detail="Invalid request.") from None
            if not isinstance(body, dict):
                raise HTTPException(status_code=400, detail="Object required.")
            return body

        @settings_app.post("/live/mode")
        async def _live_mode(request: Request, response: Response) -> dict[str, Any]:
            body = await _live_request(request, response)
            mode = body.get("mode")
            if not _local_camera_request(request):
                raise HTTPException(status_code=403, detail="Local settings required.")
            if mode not in ("solo", "group"):
                raise HTTPException(status_code=400, detail="Choose solo or group.")

            async def switch() -> None:
                async with self._live_control_lock:
                    state = self._live_status()
                    if not state["connected"] or state["mode"] not in ("solo", "group"):
                        raise ValueError("Live conversation unavailable")
                    await self.handler.set_conversation_mode(mode)  # type: ignore[attr-defined]

            try:
                await _on_conversation_loop(switch())
            except (ValueError, RuntimeError, JsonRpcError, TimeoutError):
                raise HTTPException(status_code=409, detail="Unable to change mode.") from None
            return self._live_status()

        @settings_app.post("/live/video")
        async def _live_camera_control(request: Request, response: Response) -> dict[str, Any]:
            body = await _live_request(request, response)
            if type(body.get("enabled")) is not bool:
                raise HTTPException(status_code=400, detail="Explicit camera state required.")
            enabled = body["enabled"]
            if enabled:
                if body.get("consent") is not True:
                    raise HTTPException(status_code=400, detail="Explicit camera consent required.")
                if not _local_camera_request(request):
                    pin = _camera_pin()
                    supplied = body.get("pin")
                    if (
                        not pin
                        or not isinstance(supplied, str)
                        or not hmac.compare_digest(pin.encode(), supplied.encode(errors="surrogatepass"))
                    ):
                        raise HTTPException(status_code=403, detail="Camera access code required.")
            if not self._live_status()["model"]:
                raise HTTPException(status_code=409, detail="Live is not selected.")
            try:
                return await self._change_live_video_on_loop(enabled)
            except ValueError:
                raise HTTPException(status_code=409, detail="Camera sharing request unavailable.") from None

        # ── JSON-RPC control surface (/rpc) ──────────────────────────────
        # The single wire format both the local browser UI and remote WebRTC
        # clients use (the daemon relays it over the DataChannel). Notifications
        # (conversation.turn/phase/transcript/activity) are pushed from activity.
        rpc = JsonRpcServer()

        # SDK isn't marked py.typed, so mypy sees rpc.method as untyped; safe here.
        @rpc.method("conversation.status")  # type: ignore[untyped-decorator]
        def _rpc_status(_params: dict[str, object]) -> dict[str, object]:
            return _status_payload()

        async def _on_conversation_loop(coroutine: Coroutine[Any, Any, None]) -> None:
            # Ours (2026-10-29): /rpc runs on the settings app's own thread and loop
            # (SDK `apps/app.py`), while the realtime websocket, the handler's queues
            # and the player flush belong to the conversation loop. A say sent from
            # here raced the audio sends on the same socket and corrupted frames on
            # the wire (150 `invalid_json` errors in 6 s), so hop loops first, the
            # way personality and tool settings already do.
            loop = self._asyncio_loop
            if loop is None:
                coroutine.close()
                raise JsonRpcError("no active session", reason="not_running")
            future = asyncio.run_coroutine_threadsafe(coroutine, loop)
            await asyncio.wait_for(asyncio.wrap_future(future), timeout=10.0)

        async def _flush(text: str | None = None) -> None:
            self.clear_audio_queue()  # barge in if mid-utterance
            if text is not None:
                await self.handler.say(text)

        @rpc.method("conversation.say")  # type: ignore[untyped-decorator]
        async def _rpc_say(params: dict[str, object]) -> dict[str, object]:
            text = str(params.get("text", "")).strip()
            if not text:
                raise JsonRpcError("say requires 'text'", reason="invalid_params", code=-32602)
            if not self.handler._is_connected():
                raise JsonRpcError("no active session", reason="not_running")
            await _on_conversation_loop(_flush(text))
            return {"ok": True}

        @rpc.method("conversation.interrupt")  # type: ignore[untyped-decorator]
        async def _rpc_interrupt(_params: dict[str, object]) -> dict[str, object]:
            if not self.handler._is_connected():
                raise JsonRpcError("no active session", reason="not_running")
            await _on_conversation_loop(_flush())
            self._last_turn_state = "listening"
            rpc.broadcast_threadsafe("conversation.turn", {"state": "listening", "reason": "interrupted"})
            return {"ok": True}

        @rpc.method("conversation.mic")  # type: ignore[untyped-decorator]
        async def _rpc_mic(params: dict[str, object]) -> dict[str, object]:
            if "muted" in params:
                self._mic_muted = bool(params["muted"])
                mute_hook = getattr(self.handler, "set_mic_muted", None)
                if callable(mute_hook):
                    mute_hook(self._mic_muted)
                logger.info("Microphone %s via /rpc", "muted" if self._mic_muted else "unmuted")
                if self._mic_muted and not self._live_status().get("continuous") and self._live_status()["sharing"]:
                    try:
                        await self._change_live_video_on_loop(False)
                    except ValueError:
                        raise JsonRpcError("camera stop unavailable", reason="not_running") from None
            return {"muted": self._mic_muted}

        # Test-only (2026-10-31 QA plan, tier 1): call a tool exactly as the model
        # would, to check what the TV, the NAS and the speaker really do without
        # spending model tokens. Registered only while the QA flag file exists and
        # re-checked on every call; the flag lives in /tmp, so a reboot removes it.
        if os.path.exists(QA_FLAG_PATH):
            logger.warning("QA flag %s present: qa.tool is registered on /rpc", QA_FLAG_PATH)

            @rpc.method("qa.tool")  # type: ignore[untyped-decorator]
            async def _rpc_qa_tool(params: dict[str, object]) -> dict[str, object]:
                if not os.path.exists(QA_FLAG_PATH):
                    raise JsonRpcError("qa hooks are off", reason="qa_off")
                name = str(params.get("name") or "").strip()
                args = params.get("args") or {}
                if not name or not isinstance(args, dict):
                    raise JsonRpcError("qa.tool requires 'name' and an 'args' object", reason="invalid_params", code=-32602)
                loop = self._asyncio_loop
                if loop is None:
                    raise JsonRpcError("no active session", reason="not_running")
                future = asyncio.run_coroutine_threadsafe(
                    dispatch_tool_call(name, json.dumps(args), self.handler.deps), loop
                )
                result = await asyncio.wait_for(asyncio.wrap_future(future), timeout=_QA_TOOL_TIMEOUT_S)
                logger.info("qa.tool %s %s", name, sorted(args))
                return {"result": result}

        @rpc.method("backend.config")  # type: ignore[untyped-decorator]
        def _rpc_backend_config(params: dict[str, object]) -> dict[str, object]:
            hf_selection = get_hf_connection_selection()
            hf_mode = str(params.get("hf_mode") or hf_selection.mode).strip().lower()
            if hf_mode == HF_LOCAL_CONNECTION_MODE:
                existing_host, existing_port = parse_hf_direct_target(hf_selection.direct_ws_url)
                host = str(params.get("hf_host") or "").strip() or existing_host or ""
                if not host:
                    raise JsonRpcError("Hugging Face host required", reason="empty_hf_host", code=-32602)
                if "://" in host or "/" in host or "?" in host or "#" in host:
                    raise JsonRpcError("invalid Hugging Face host", reason="invalid_hf_host", code=-32602)
                raw_port = params.get("hf_port")
                port = int(raw_port) if isinstance(raw_port, (int, float, str)) else (existing_port or 8765)
                if port < 1 or port > 65535:
                    raise JsonRpcError("invalid Hugging Face port", reason="invalid_hf_port", code=-32602)
                self._persist_hf_direct_connection(host, port)
            elif hf_mode == HF_DEPLOYED_CONNECTION_MODE:
                if not bool(get_hf_session_url()):
                    raise JsonRpcError(
                        "missing Hugging Face session url", reason="missing_hf_session_url", code=-32602
                    )
                self._persist_hf_allocator_connection()
            else:
                raise JsonRpcError("invalid Hugging Face mode", reason="invalid_hf_mode", code=-32602)

            if self._can_rebuild_handler():
                self._mark_restart_requested("backend_config_changed")
                message = "Connection saved. Reconnecting backend."
            else:
                message = "Connection saved. Restart Reachy Mini Conversation from the desktop app to apply it."
            return {"ok": True, "message": message, **_status_payload()}

        rpc.mount(settings_app)
        self._rpc = rpc

        try:
            personality_ops = build_personality_ops(
                self.handler,
                lambda: self._asyncio_loop,
                persist_personality=self._persist_personality,
                get_persisted_personality=self._read_persisted_personality,
                apply_personality=self.apply_personality,
                get_voices=self.get_available_voices,
                get_current_voice=self.get_current_voice,
                change_voice=self.change_voice,
            )
            # personalities.* / voices.* over JSON-RPC — the local UI and remote
            # clients drive personalities the same way, one control surface.
            register_personality_methods(rpc, personality_ops)
        except Exception:
            logger.exception("Failed to register personality methods; the personality UI will be unavailable")

        try:
            register_tool_space_methods(
                rpc,
                lambda: self._asyncio_loop,
                self.request_backend_restart,
                instance_path=self._instance_path,
            )
        except Exception:
            logger.exception("Failed to register Tool Space methods; remote tool settings will be unavailable")

        try:
            register_profile_tool_methods(
                rpc,
                lambda: self._asyncio_loop,
                self.request_backend_restart,
                instance_path=self._instance_path,
            )
        except Exception:
            logger.exception("Failed to register profile tool methods; personality tool settings will be unavailable")

        self._settings_initialized = True

    def _reset_backend_retry(self) -> None:
        """Start the backoff and the failure log over: after a start that worked, or a settings change."""
        self._backend_start_failures = 0
        self._backend_failure_log.reset()

    def _note_backend_start_failure(self, kind: str, error: BaseException) -> tuple[float, int, str]:
        """Count one more failed start; return ``(delay, log level, repeat note)`` for its retry."""
        self._backend_start_failures += 1
        delay = _backoff_delay(self._backend_retry_delay, self._backend_start_failures, self._backend_retry_max_delay)
        level, repeats = self._backend_failure_log.record(f"{kind}: {self._format_backend_error(error)}")
        return delay, level, _repeat_note(repeats)

    async def _run_handler_startup_loop(self) -> None:
        """Start the realtime handler and keep settings UI alive after backend failures."""
        while not self._stop_event.is_set():
            if self._restart_requested.is_set():
                self._reset_backend_retry()
                await self._shutdown_active_handler()
                if not self._can_rebuild_handler():
                    self._restart_requested.clear()
                    self._set_backend_connection_state("restart_required")
                    await self._sleep_or_restart_requested(0.5)
                    continue
                self._restart_requested.clear()
                try:
                    self._build_handler_for_current_backend()
                except Exception as e:
                    self._set_backend_connection_state("disconnected", e)
                    delay, level, repeat_note = self._note_backend_start_failure("initialize", e)
                    logger.log(
                        level,
                        "Backend handler failed to initialize: %s%s. Retrying in %.1f seconds.",
                        e,
                        repeat_note,
                        delay,
                        exc_info=logger.isEnabledFor(logging.DEBUG),
                    )
                    await self._sleep_or_restart_requested(delay)
                    continue

            if not self._live_status()["model"] and not has_hf_realtime_target():
                self._set_backend_connection_state(
                    "waiting_for_config", f"{HF_REALTIME_WS_URL_ENV} is not configured."
                )
                await self._sleep_or_restart_requested(0.5)
                continue

            self._set_backend_connection_state("connecting")
            try:
                await self.handler.start_up()
            except asyncio.CancelledError:
                raise
            except Exception as e:
                self._set_backend_connection_state("disconnected", e)
                delay, level, repeat_note = self._note_backend_start_failure("start", e)
                logger.log(
                    level,
                    "Backend failed to start: %s%s. Settings UI remains available; retrying in %.1f seconds.",
                    e,
                    repeat_note,
                    delay,
                    exc_info=logger.isEnabledFor(logging.DEBUG),
                )
            else:
                self._reset_backend_retry()
                delay = self._backend_retry_delay
                if self._stop_event.is_set():
                    return
                self._set_backend_connection_state("disconnected")
                if self._restart_requested.is_set():
                    logger.info("Backend stopped for requested restart.")
                    continue
                logger.info(
                    "Backend session ended. Settings UI remains available; retrying in %.1f seconds.",
                    delay,
                )

            await self._sleep_or_restart_requested(delay)

    def launch(self) -> None:
        """Start the recorder/player and run the async processing loops.

        If the selected backend is missing its required key, expose a tiny
        settings UI via the Reachy Mini settings server to collect it before
        starting streams.
        """
        self._stop_event.clear()

        # Try to load an existing instance .env first (covers subsequent runs)
        if self._instance_path:
            try:
                from dotenv import load_dotenv

                env_path = Path(self._instance_path) / ".env"
                if env_path.exists():
                    load_dotenv(dotenv_path=str(env_path), override=True)
                    refresh_runtime_config_from_env()
            except Exception:
                pass  # Instance .env loading is optional; continue with defaults

        # Always expose settings UI if a settings app is available
        # (do this AFTER loading the instance .env so status endpoint sees the right value)
        self._init_settings_ui_if_needed()

        # If the Hugging Face target is still missing -> wait until provided via the settings UI
        if not self._live_status()["model"] and not has_hf_realtime_target():
            self._set_backend_connection_state("waiting_for_config", f"{HF_REALTIME_WS_URL_ENV} is not configured.")
            if self._settings_app is None:
                logger.error(
                    "%s not found. Set it in the app .env before starting the Hugging Face backend.",
                    HF_REALTIME_WS_URL_ENV,
                )
                return
            logger.warning("%s not found. Open the app settings page to configure it.", HF_REALTIME_WS_URL_ENV)
            # Poll until a target becomes available (set via the settings UI)
            try:
                while not self._stop_event.is_set() and not has_hf_realtime_target():
                    time.sleep(0.2)
            except KeyboardInterrupt:
                logger.info("Interrupted while waiting for Hugging Face configuration.")
                return
            if self._stop_event.is_set():
                return
            self._set_backend_connection_state("not_started")

        # Start media after key is set/available
        self._audio_warming_up = True
        self._robot.media.start_recording()
        self._robot.media.start_playing()

        async def runner() -> None:
            # Capture loop for cross-thread personality actions
            loop = asyncio.get_running_loop()
            self._asyncio_loop = loop  # type: ignore[assignment]
            # Connect the backend first so it overlaps the warmup and audio config below.
            handler_task = asyncio.create_task(self._run_handler_startup_loop(), name="realtime-handler")
            # The mic is read (and its warmup audio discarded) from the start, so no
            # backlog captured during the audio config below reaches the handler.
            self._tasks = [
                handler_task,
                asyncio.create_task(self.record_loop(), name="stream-record-loop"),
            ]
            try:
                await asyncio.gather(
                    asyncio.sleep(1),  # give the pipelines time to start
                    asyncio.to_thread(apply_audio_startup_config, self._robot, logger=logger),
                )
                if self._stop_event.is_set():
                    return
                self._audio_warming_up = False
                self._tasks.append(asyncio.create_task(self.play_loop(), name="stream-play-loop"))
                await asyncio.gather(*self._tasks)
            except asyncio.CancelledError:
                logger.info("Tasks cancelled during shutdown")
            finally:
                # A cancelled audio task wakes gather before the handler has
                # received session.closed. Drain teardown before asyncio.run
                # cancels tasks again and closes the GStreamer callback loop.
                for task in self._tasks:
                    if not task.done() and not task.cancelling():
                        task.cancel()
                await asyncio.gather(*self._tasks, return_exceptions=True)
                await self.handler.shutdown()

        asyncio.run(runner())

    def close(self) -> None:
        """Stop the stream and underlying media pipelines.

        This method:
        - Stops audio recording and playback first
        - Sets the stop event to signal async loops to terminate
        - Cancels all pending async tasks (openai-handler, record-loop, play-loop)
        """
        logger.info("Stopping LocalStream...")

        # Stop media pipelines FIRST before cancelling async tasks
        # This ensures clean shutdown before PortAudio cleanup
        try:
            self._robot.media.stop_recording()
        except Exception as e:
            logger.debug(f"Error stopping recording (may already be stopped): {e}")

        try:
            self._robot.media.stop_playing()
        except Exception as e:
            logger.debug(f"Error stopping playback (may already be stopped): {e}")

        # close() runs on watcher threads, loop-owned state must change on the loop.
        loop = self._asyncio_loop
        if loop is None or not loop.is_running():
            self._stop_event.set()
            return
        loop.call_soon_threadsafe(self._stop_event.set)
        for task in self._tasks:
            if not task.done():
                loop.call_soon_threadsafe(task.cancel)

    def clear_audio_queue(self) -> None:
        """Flush queued playback audio immediately on user barge-in.

        Calls the SDK's ``clear_player()`` — now a first-class flush on both
        the local GStreamer and WebRTC backends (the WebRTC one also tells the
        daemon to drop audio already queued for the speaker). Falls back to the
        deprecated ``clear_output_buffer()`` only for older SDKs.
        """
        logger.info("User intervention: flushing player queue")
        # Task 8: tell the handler BEFORE anything is flushed. A solo barge-in
        # pause holds part of the reply outside the queues this flushes, and an
        # operator RPC (`conversation.interrupt` / `conversation.say`) landing
        # mid-pause would otherwise leave that audio for a later rollback to
        # resurrect on top of whatever the interrupt started.
        on_external_interrupt = getattr(self.handler, "on_external_interrupt", None)
        if callable(on_external_interrupt):
            on_external_interrupt()
        audio = getattr(self._robot.media, "audio", None)
        if audio is not None:
            if hasattr(audio, "clear_player") and callable(audio.clear_player):
                audio.clear_player()
            elif hasattr(audio, "clear_output_buffer") and callable(audio.clear_output_buffer):
                # Older SDK without clear_player(); best-effort.
                audio.clear_output_buffer()
        # Drain the handler's pending output in place — do NOT replace the
        # queue object, since emit() may be awaiting it (wait_for_item).
        self._drain_output_queue()
        # D-018 / R7: the audio just flushed will never reach the speaker, so a
        # resume waiting on it must stop waiting rather than time the phantom
        # device buffer out.
        audio_drain.note_cleared()

    def _drain_output_queue(self) -> None:
        """Empty the handler's output queue in place without replacing it."""
        queue = getattr(self.handler, "output_queue", None)
        if queue is None:
            return
        while not queue.empty():
            try:
                queue.get_nowait()
            except asyncio.QueueEmpty:
                break

    async def record_loop(self) -> None:
        """Read mic frames from the recorder and forward them to the handler.

        The SDK read blocks up to 20 ms, and this loop also runs realtime
        receive, playback and the barge timers, so the read lives on its own
        thread and hands frames over through an asyncio queue (upstream
        8b37f31). A read that raises ends this loop with that error, as it did
        when the read ran here, rather than leaving the microphone silently dead.

        The same thread runs the local voice detector on every frame it reads
        (2026-10-28 local-VAD plan), so inference never runs on the loop; only
        speech edges are handed over, to `_on_local_speech`. Muted, warming-up
        and missing audio feed it nothing, and a detector that fails is dropped
        with one warning while the microphone keeps flowing to the handler.
        """
        input_sample_rate = self._robot.media.get_input_audio_samplerate()
        logger.debug(f"Audio recording started at {input_sample_rate} Hz")

        loop = asyncio.get_running_loop()
        frames: asyncio.Queue[AudioFrame | Exception] = asyncio.Queue()
        stop_reading = threading.Event()
        vad_loader = self._start_local_vad_loader(input_sample_rate)

        def hand_over(item: AudioFrame | Exception) -> bool:
            try:
                loop.call_soon_threadsafe(frames.put_nowait, item)
            except RuntimeError:  # the loop closed under a reader that outlived it
                return False
            return True

        def detect_speech(audio_frame: Any, audible: bool) -> None:
            feed = self._local_speech
            if feed is None:
                return
            try:
                if audio_frame is None:
                    edge = feed.idle()
                elif audible:
                    edge = feed.feed(audio_frame, input_sample_rate)
                else:
                    edge = feed.silence()
            except Exception as e:
                self._local_speech = None
                logger.warning("Local VAD failed; antennas follow the server's speech events only: %s", e)
                edge = False if feed.speaking else None  # never leave a stale vote behind
            if edge is not None:
                try:
                    loop.call_soon_threadsafe(self._on_local_speech, edge)
                except RuntimeError:  # the loop closed under a reader that outlived it
                    pass

        def read_microphone() -> None:
            # One reader thread costs less than a thread hop per frame.
            while not stop_reading.is_set() and not self._stop_event.is_set():
                warming_up = self._audio_warming_up  # a read spanning the end of warmup still holds warmup audio
                try:
                    audio_frame = self._robot.media.get_audio_sample()
                except Exception as e:
                    hand_over(e)
                    return
                if audio_frame is None:
                    detect_speech(None, audible=False)
                    # Normally after the SDK's own 20 ms wait; but a read that returns
                    # None at once (no pipeline) must not spin this thread on the GIL.
                    stop_reading.wait(_MIC_IDLE_BACKOFF_S)
                elif warming_up:
                    detect_speech(audio_frame, audible=False)
                elif not hand_over((input_sample_rate, audio_frame)):
                    return
                else:
                    detect_speech(audio_frame, audible=not self._mic_muted)

        reader = threading.Thread(target=read_microphone, name="microphone-reader", daemon=True)
        reader.start()
        try:
            while not self._stop_event.is_set():
                try:
                    item = await asyncio.wait_for(frames.get(), timeout=0.5)
                except asyncio.TimeoutError:
                    continue
                if isinstance(item, Exception):
                    raise item
                if not self._mic_muted:
                    await self.handler.receive(item)
                    self._emit_level("user", item[1])
        finally:
            stop_reading.set()
            if vad_loader is not None:
                vad_loader.cancel()
            # Bounded: a wedged SDK read must not hang shutdown (the thread is a daemon).
            await asyncio.to_thread(reader.join, 1.0)

    def _start_local_vad_loader(self, sample_rate: int) -> "asyncio.Task[None] | None":
        """Load the local voice detector in the background, unless `LOCAL_VAD_LISTENING` is off.

        Off the loop and off the reader thread: a cold cache downloads the model,
        and neither the conversation nor the microphone waits for it.
        """
        if not env_bool(LOCAL_VAD_ENV, True):
            logger.info("Local VAD off (%s): antennas follow the server's speech events only", LOCAL_VAD_ENV)
            return None
        return asyncio.create_task(self._load_local_vad(sample_rate), name="local-vad-load")

    async def _load_local_vad(self, sample_rate: int) -> None:
        """Build the detector; any failure leaves the feature off with one warning."""
        try:
            feed = await asyncio.to_thread(_load_local_speech_feed, sample_rate)
        except Exception as e:
            logger.warning("Local VAD unavailable; antennas follow the server's speech events only: %s", e)
            return
        self._local_speech = feed
        logger.info("Local VAD ready: the listening pose follows the robot's own microphone")

    def _on_local_speech(self, speaking: bool) -> None:
        """Hand a local speech edge to the handler, which decides whether it may move the antennas."""
        on_local_speech = getattr(self.handler, "on_local_speech", None)
        if callable(on_local_speech):
            on_local_speech(speaking)

    async def play_loop(self) -> None:
        """Fetch outputs from the handler: log text and play audio frames."""
        speaker_frames = 0
        while not self._stop_event.is_set():
            handler = self.handler
            try:
                handler_output = await asyncio.wait_for(handler.emit(), timeout=0.5)
            except asyncio.TimeoutError:
                # D-018 / R7: nothing arrived to play, so the local playback
                # queue is empty. One of the four conditions a music resume
                # waits on (hanova/audio_drain.py).
                audio_drain.note_queue_empty()
                continue

            if isinstance(handler_output, AdditionalOutputs):
                for msg in handler_output.args:
                    content = msg.get("content", "")
                    if isinstance(content, str):
                        logger.info(
                            "role=%s content=%s",
                            msg.get("role"),
                            content if len(content) < 500 else content[:500] + "…",
                        )

            elif isinstance(handler_output, tuple):
                output_sample_rate, audio_data = handler_output

                # Skip empty audio frames
                if audio_data.size == 0:
                    continue

                # Reshape if needed
                if audio_data.ndim == 2:
                    # channels-last convention
                    if audio_data.shape[1] > audio_data.shape[0]:
                        audio_data = audio_data.T
                    # Multiple channels -> Mono channel
                    if audio_data.shape[1] > 1:
                        audio_data = audio_data[:, 0]

                # Cast if needed
                audio_frame = audio_to_float32(audio_data)

                self._robot.media.push_audio_sample(audio_frame)
                speaker_frames += 1
                if speaker_frames == 10:
                    logger.info("SDK speaker received playback rate=%d", output_sample_rate)
                # D-018 / R7: retire that much outstanding audio and push out
                # the device-buffer estimate. Pure bookkeeping — a lock, some
                # arithmetic, no await: nothing in the audio path may block.
                audio_drain.note_chunk(
                    sample_count=int(audio_frame.shape[0]),
                    sample_rate=int(output_sample_rate),
                )
                self._emit_level("assistant", audio_frame)

            elif handler_output is None:
                # 2026-08-24, root cause of the permanently parked music
                # resume: `wait_for_item` answers an empty output queue with
                # None after 0.1 s, so the 0.5 s timeout branch above -- the
                # only place that used to mark the queue empty -- could never
                # fire once a session was emitting. A None IS the queue-empty
                # verdict; record it as one.
                audio_drain.note_queue_empty()

            else:
                logger.debug("Ignoring output type=%s", type(handler_output).__name__)

            await asyncio.sleep(0)  # yield to event loop
