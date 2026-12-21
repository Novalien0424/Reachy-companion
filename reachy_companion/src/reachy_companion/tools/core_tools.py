import abc
import sys
import json
import time
import asyncio
import inspect
import logging
import importlib
import threading
import importlib.util
from types import ModuleType
from typing import TYPE_CHECKING, Any, Dict, List, Literal, Callable, ClassVar, Sequence, TypedDict
from pathlib import Path
from collections import deque
from dataclasses import field, dataclass
from collections.abc import Awaitable

from reachy_mini import ReachyMini
from reachy_companion.config import config, list_tool_module_names
from reachy_companion.mcp_client import McpToolTimeoutError, McpToolInvocationError
from reachy_companion.tool_spaces import build_remote_client, read_installed_tool_spaces
from reachy_companion.profile_toolsets import read_profile_tool_names
from reachy_companion.tools.tool_constants import SystemTool


if TYPE_CHECKING:
    from reachy_companion.mcp_client import RemoteMcpToolClient
    from reachy_companion.tools.background_tool_manager import BackgroundToolManager


logger = logging.getLogger(__name__)


class MissingToolFileError(FileNotFoundError):
    """Raised when a requested tool file is absent on disk."""


@dataclass
class ToolDependencies:
    """External dependencies injected into tools."""

    reachy_mini: ReachyMini
    movement_manager: Any  # MovementManager from moves.py
    # Optional deps
    instance_path: str | Path | None = None
    camera_enabled: bool = False
    motion_duration_s: float = 1.0
    go_to_sleep: Callable[[], dict[str, Any]] | None = None
    # Silences the mic and disarms the barge machine before anything waits or
    # poses (Codex round 2, 2a-6). Optional for the same reason as
    # `go_to_sleep` itself: every other construction site keeps working with it
    # simply absent.
    begin_sleep: Callable[[], None] | None = None
    # Lets `go_to_sleep` wait for the goodbye's response to finish generating
    # before the body is put to sleep (Codex round 1, P2-10). Same optionality.
    wait_for_reply_finished: Callable[[], Awaitable[bool]] | None = None
    # FaceRecognizer from face_id.py (D-013). Optional and untyped for the same
    # reason as go_to_sleep: the runtime injects it in main.py, and every other
    # construction site — tests, the settings UI, older deployments — must keep
    # working with face memory simply absent.
    face_recognizer: Any = None
    # Conversation modes (2026-08-31): switches the handler's turn policy
    # between 一對一 / 多人 / 紀錄模式. Injected per handler build, same seam and
    # same optionality rationale as go_to_sleep. Takes the mode's string value
    # (`conversation_mode.MODE_VALUES`) rather than the enum, so a tool module
    # never has to import the handler. Async, unlike the older seams here,
    # because the session update must be applied before the tool result reaches
    # the model (Codex round 1, P1-1).
    set_conversation_mode: Callable[[str], Awaitable[dict[str, Any]]] | None = None
    # Person-scoped memory (spec §3.3): the name of the last face-recognized
    # person this app run, set by the wake checks and who_is_this. A label for
    # memory scoping only — never used to gate behavior. Optional for the same
    # reason as face_recognizer: every other construction site keeps working.
    current_person: str | None = None
    # Whole-app-run engagement memory (sleep_summary.py): every name ever
    # recognized this run, when each was last seen, and a bounded tail of final
    # user/assistant text stamped the same way.
    # Deliberately NOT cleared on session reconnect — the unit is the visit.
    # The maxlen literal must stay equal to sleep_summary.TRANSCRIPT_MAX_ITEMS;
    # importing it here would be a cycle (Tool classes import core_tools).
    #
    # The two spans differ, and that is the whole reason for the stamps: the set
    # is unbounded and spans the entire app run, the transcript is only its last
    # 40 lines. Without a clock on both, a person recognized this morning would
    # be summarized against tonight's conversation. Stamps are `time.monotonic()`
    # — comparable within one run, which is all this needs, and immune to the
    # wall clock moving. `write_sleep_summaries` keeps only the people whose last
    # sighting is at-or-after the oldest retained transcript line.
    recognized_people: set[str] = field(default_factory=set)
    recognized_at: dict[str, float] = field(default_factory=dict)
    session_transcript: deque[tuple[str, str, float]] = field(default_factory=lambda: deque(maxlen=40))
    # 紀錄模式's room log (record_mode.py): EVERY final transcript, user and
    # assistant, answered and unanswered, for one visit. Unlike
    # `session_transcript` above it is not the sleep summary's input and it does
    # not filter by the answer gate — a meeting record wants the lines the robot
    # decided not to answer most of all. The maxlen literal must stay equal to
    # record_mode.RECORD_LOG_MAX_ITEMS; importing it here would be a cycle.
    record_log: deque[tuple[str, str, float]] = field(default_factory=lambda: deque(maxlen=2000))
    # Set only by main.py's sleep path — `begin_sleep` first, then
    # `go_to_sleep_and_stop_app` again for the timeout/inactivity routes that
    # skip the tool. Gates the sleep summary so settings/backend restarts
    # (console.py:307/:697 also reach shutdown()) don't write mid-visit.
    sleep_requested: bool = False
    # The operator's rule (D-047): after the 影片庫 finds nothing, YouTube waits
    # for the user's yes. Set by every 影片庫 miss, cleared by the handler when
    # the user speaks (speech stopped, or an operator `say`); `youtube` refuses
    # to search while it is set. Live on 1.37.0 mini played YouTube unasked 1/3.
    youtube_needs_consent: bool = False

    # The same visit survives Live reconnects and settings-driven handler rebuilds.
    live_started: bool = False

    def record_recognition(self, name: str) -> None:
        """Note that `name` is in front of the robot right now.

        The single sanctioned way onto the visit's guest list: the set and its
        clock are written together, so they cannot drift. Every recognition site
        calls it (the boot wake check, the extended wake window, `who_is_this`),
        and a re-sighting moves the stamp forward — the LAST sighting is what the
        sleep summary's window is measured against, never the first.
        """
        self.recognized_people.add(name)
        self.recognized_at[name] = time.monotonic()


class ToolSpec(TypedDict):
    """Function-calling spec for a tool, in the OpenAI-compatible shape."""

    type: Literal["function"]
    name: str
    description: str
    parameters: dict[str, Any]  # arbitrary JSON Schema


class Tool(abc.ABC):
    """Base abstraction for tools used in function-calling.

    Each tool must define:
      - name: str
      - description: str
      - parameters_schema: Dict[str, Any]  # JSON Schema

    Tools may override:
      - needs_response: bool = True  # set False to skip the spoken follow-up after this tool runs
      - ends_session: bool = False   # set True when the visit ends after ONE spoken goodbye
    """

    _auto_register: ClassVar[bool] = True
    needs_response: ClassVar[bool] = True
    # A session-ending tool does not get the generic follow-up response. The
    # realtime handler issues one targeted response with `tool_choice: "none"`
    # for the goodbye, waits for THAT response to finish, and only then poses.
    # Declared on the class so an alias tool inherits the behaviour for free
    # (the rename A/B is an alias, never a raw rename).
    ends_session: ClassVar[bool] = False

    name: str
    description: str
    parameters_schema: Dict[str, Any]

    def spec(self) -> ToolSpec:
        """Return the function spec for LLM consumption."""
        return {
            "type": "function",
            "name": self.name,
            "description": self.description,
            "parameters": self.parameters_schema,
        }

    @abc.abstractmethod
    async def __call__(self, deps: ToolDependencies, **kwargs: Any) -> Dict[str, Any]:
        """Async tool execution entrypoint."""
        raise NotImplementedError


ALL_TOOLS: Dict[str, Tool] = {}
_TOOLS_SIGNATURE: tuple[str, str, str | None, bool, str | None] | None = None
_TOOLS_INSTANCE_PATH: str | Path | None = None
_LOADED_TOOL_CLASS_CACHE: Dict[tuple[str, str], List[type[Tool]]] = {}
_REMOTE_TOOL_RETRY_DELAY_S = 0.25
_TOOLS_LOCK = threading.RLock()
_EXTERNAL_TOOL_MODULE_NAMESPACE = "reachy_companion._external_tools"

# reachy_companion: persistent extra tools (D-004)
#
# initialize_tools() rebuilds ALL_TOOLS from the active profile's toolset, so a
# tool registered ad hoc at runtime (a remote MCP tool discovered at startup)
# would be silently dropped by the next rebuild. Tools registered here are kept
# out of band and re-applied on every rebuild, so they are active regardless of
# the profile's tool list and survive initialize_tools(force=True).
EXTRA_TOOLS: Dict[str, Tool] = {}


def register_extra_tool(tool: Tool) -> None:
    """Register a tool that survives every tool-registry rebuild (D-004)."""
    global _TOOLS_SIGNATURE

    with _TOOLS_LOCK:
        if tool.name in EXTRA_TOOLS:
            raise ValueError(f"Duplicate extra tool name '{tool.name}'. Tool.name must be unique.")
        EXTRA_TOOLS[tool.name] = tool
        # Invalidate an already-built registry so the next read rebuilds through
        # _build_tool_registry() and its duplicate-name guard picks the tool up.
        _TOOLS_SIGNATURE = None


# The client's envelope restates the tool the model just called; the model needs none of it.
_REMOTE_RESULT_IDENTITY_KEYS = frozenset({"server_alias", "remote_tool_name", "namespaced_tool_name"})


def _is_json_of(text: str, value: Any) -> bool:
    try:
        return bool(json.loads(text) == value)
    except ValueError:
        return False


def model_facing_remote_result(result: Dict[str, Any]) -> Dict[str, Any]:
    """Return a remote MCP result with each piece of content once (ours, plan 2026-10-29 M2).

    The client's envelope carries every text block twice (`content_blocks` and the joined
    `text`), and a server that returns structured content usually repeats it as a JSON
    text block (MCP back-compat). Text blocks are dropped from `content_blocks` because
    `text` holds them; non-text blocks stay. `text` is dropped when it is exactly the JSON
    of `structured_content`, or when it repeats `error`. Other keys pass through.
    """
    payload = {key: value for key, value in result.items() if key not in _REMOTE_RESULT_IDENTITY_KEYS}
    text = payload.get("text")
    if isinstance(text, str):
        if "structured_content" in payload and _is_json_of(text, payload["structured_content"]):
            del payload["text"]
        elif text == payload.get("error"):
            del payload["text"]
    blocks = payload.pop("content_blocks", None)
    if isinstance(blocks, list):
        kept = [
            block
            for block in blocks
            if not (isinstance(block, dict) and block.get("type") == "text" and isinstance(block.get("text"), str))
        ]
        if kept:
            payload["content_blocks"] = kept
    return payload


class RemoteMcpTool(Tool):
    """Adapter exposing one remote MCP tool through the local Tool interface."""

    _auto_register: ClassVar[bool] = False

    def __init__(
        self,
        *,
        slug: str,
        name: str,
        description: str,
        parameters_schema: Dict[str, Any],
        client_tool_name: str,
        client: "RemoteMcpToolClient",
    ) -> None:
        """Store the resolved local/remote names and the shared MCP client."""
        self.name = name
        self.description = description
        self.parameters_schema = parameters_schema
        self._space_slug = slug
        self._client_tool_name = client_tool_name
        self._client = client
        self._registry_source = f"space:{slug}:{client_tool_name}"

    async def __call__(self, deps: ToolDependencies, **kwargs: Any) -> Dict[str, Any]:
        """Invoke the underlying remote MCP tool."""
        try:
            result = await self._client.call_tool(self._client_tool_name, kwargs)
        except McpToolTimeoutError:
            # Timeout subclasses the retryable error, but retrying it would just double the wait.
            raise
        except McpToolInvocationError as exc:
            logger.warning("Remote MCP tool failed once; retrying %s from %s: %s", self.name, self._space_slug, exc)
            await asyncio.sleep(_REMOTE_TOOL_RETRY_DELAY_S)
            result = await self._client.call_tool(self._client_tool_name, kwargs)
        return model_facing_remote_result(result)


_LOADED_REMOTE_TOOL_CACHE: Dict[tuple[str, str], RemoteMcpTool] = {}


def _load_module_from_file(module_name: str, file_path: Path) -> ModuleType:
    """Load a Python module from a file path."""
    if not file_path.is_file():
        raise MissingToolFileError(f"tool file not found at {file_path}")

    spec = importlib.util.spec_from_file_location(module_name, file_path)
    if not (spec and spec.loader):
        raise ModuleNotFoundError(f"Cannot create spec for {file_path}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    try:
        spec.loader.exec_module(module)
    except Exception:
        # Avoid leaving a partially initialised module registered on failure
        sys.modules.pop(module_name, None)
        raise
    return module


def _format_error(error: Exception) -> str:
    """Format an exception for logging."""
    if isinstance(error, FileNotFoundError):
        return f"Tool file not found: {error}"
    if isinstance(error, ModuleNotFoundError):
        return f"Missing dependency: {error}"
    if isinstance(error, ImportError):
        return f"Import error: {error}"
    return f"{type(error).__name__}: {error}"


def _normalize_signature_path(value: str | Path | None) -> str | None:
    """Normalize a path-like value for registry invalidation and cache keys."""
    if value is None:
        return None
    try:
        return str(Path(value).expanduser().resolve())
    except Exception:
        return str(value)


def _tool_classes_from_module(module: ModuleType) -> List[type[Tool]]:
    """Return auto-registerable Tool classes defined directly in module."""
    tool_classes: List[type[Tool]] = []
    seen_class_ids: set[int] = set()
    for value in vars(module).values():
        if not inspect.isclass(value) or value.__module__ != module.__name__:
            continue
        try:
            is_tool_class = issubclass(value, Tool)
        except TypeError:
            continue
        if value is Tool or not is_tool_class or inspect.isabstract(value) or not value._auto_register:
            continue
        cls_id = id(value)
        if cls_id in seen_class_ids:
            continue
        seen_class_ids.add(cls_id)
        tool_classes.append(value)
    return tool_classes


def _load_cached_tool_classes(
    cache_key: tuple[str, str],
    load_module: Callable[[], ModuleType],
) -> tuple[List[type[Tool]], bool]:
    """Load tool classes once per source and return whether the cache was reused."""
    cached_classes = _LOADED_TOOL_CLASS_CACHE.get(cache_key)
    if cached_classes is not None:
        return cached_classes, True

    module = load_module()
    tool_classes = _tool_classes_from_module(module)
    _LOADED_TOOL_CLASS_CACHE[cache_key] = tool_classes
    return tool_classes, False


def _try_load_tool_classes(
    tool_name: str,
    module_path: str,
    fallback_directory: Path | None,
    file_subpath: str,
) -> tuple[str, List[type[Tool]], bool]:
    """Try to load tool classes: first via importlib, then from a configured external file."""
    try:
        return (
            "module",
            *_load_cached_tool_classes(
                ("module", module_path),
                lambda: importlib.import_module(module_path),
            ),
        )
    except ModuleNotFoundError:
        if fallback_directory is None:
            raise
        tool_file = fallback_directory / file_subpath
        return (
            "file",
            *_load_cached_tool_classes(
                ("file", _normalize_signature_path(tool_file) or str(tool_file)),
                lambda: _load_module_from_file(f"{_EXTERNAL_TOOL_MODULE_NAMESPACE}.{tool_name}", tool_file),
            ),
        )


def _build_tool_registry(
    tool_classes: List[type[Tool]],
    extra_tools: Sequence[Tool] | None = None,
) -> Dict[str, Tool]:
    """Instantiate tools and fail if duplicate Tool.name values are detected."""
    unique_classes: List[type[Tool]] = []
    seen_class_ids: set[int] = set()
    for cls in tool_classes:
        cls_id = id(cls)
        if cls_id in seen_class_ids:
            continue
        seen_class_ids.add(cls_id)
        unique_classes.append(cls)

    tool_instances: list[Tool] = []
    tool_instances.extend(cls() for cls in unique_classes)
    if extra_tools:
        tool_instances.extend(extra_tools)

    name_to_sources: Dict[str, List[str]] = {}
    for tool in tool_instances:
        source = getattr(tool, "_registry_source", f"{tool.__class__.__module__}.{tool.__class__.__name__}")
        name_to_sources.setdefault(tool.name, []).append(source)

    collisions = {tool_name: sources for tool_name, sources in name_to_sources.items() if len(sources) > 1}
    if collisions:
        details = "; ".join(f"{tool_name}: {sources}" for tool_name, sources in sorted(collisions.items()))
        raise RuntimeError(
            f"Duplicate Tool.name values detected while loading tools. Tool.name must be unique. Conflicts: {details}"
        )

    return {tool.name: tool for tool in tool_instances}


def _tool_registry_signature(instance_path: str | Path | None) -> tuple[str, str, str | None, bool, str | None]:
    """Return the runtime inputs that determine the active tool registry."""
    return (
        config.REACHY_MINI_CUSTOM_PROFILE or "default",
        _normalize_signature_path(config.PROFILES_DIRECTORY) or "",
        _normalize_signature_path(config.TOOLS_DIRECTORY),
        bool(config.AUTOLOAD_EXTERNAL_TOOLS),
        _normalize_signature_path(instance_path),
    )


# Registry & specs (dynamic)
def _read_profile_tool_names(instance_path: str | Path | None) -> list[str]:
    """Read enabled tool names from the active profile's effective toolset."""
    profile = config.REACHY_MINI_CUSTOM_PROFILE or "default"
    logger.info("Loading tools for profile: %s", profile)
    try:
        tool_names = read_profile_tool_names(profile, instance_path)
    except (OSError, RuntimeError, ValueError) as exc:
        logger.error("Failed to read tools for profile %r: %s", profile, exc)
        raise RuntimeError(f"Failed to read tools for profile {profile!r}") from exc

    tool_names.extend(tool.value for tool in SystemTool if tool.value not in tool_names)

    if config.AUTOLOAD_EXTERNAL_TOOLS:
        discovered_external_tools = list_tool_module_names(config.TOOLS_DIRECTORY)
        extra_tools = [name for name in discovered_external_tools if name not in tool_names]
        if extra_tools:
            tool_names.extend(extra_tools)
            logger.info(
                "AUTOLOAD_EXTERNAL_TOOLS enabled: added %d external tool(s): %s",
                len(extra_tools),
                extra_tools,
            )

    logger.info("Found %d tools to load: %s", len(tool_names), tool_names)
    return tool_names


def _resolve_remote_tools(tool_names: list[str], instance_path: str | Path | None) -> list[RemoteMcpTool]:
    """Build Space tools enabled by the active profile from the cached install manifest, without any network calls."""
    try:
        manifest = read_installed_tool_spaces(instance_path)
    except (RuntimeError, ValueError) as exc:
        # Skip the installed Spaces rather than take the whole registry down.
        # ValueError too: validate_space_slug and validate_space_mcp_url raise it.
        logger.error("Skipping installed tool Spaces: %s", exc)
        return []

    remote_tools: list[RemoteMcpTool] = []
    for installed_space in manifest.spaces:
        enabled_tool_names = {name for name in tool_names if name.startswith(f"{installed_space.alias}__")}
        if not enabled_tool_names:
            continue

        discovered_tool_names = {tool.local_name for tool in installed_space.tools}
        missing_tool_names = sorted(enabled_tool_names - discovered_tool_names)
        if missing_tool_names:
            logger.warning(
                "Tools enabled from '%s' are missing from the install manifest and will be skipped: %s. "
                "Re-run 'tool-spaces add %s' to refresh.",
                installed_space.slug,
                ", ".join(missing_tool_names),
                installed_space.slug,
            )

        client = build_remote_client(
            installed_space.alias,
            installed_space.mcp_url,
            private=installed_space.private,
            cached_tools=installed_space.tools,
        )
        for remote_tool in installed_space.tools:
            if remote_tool.local_name not in enabled_tool_names:
                continue
            cache_key = ("remote", f"{installed_space.slug}:{remote_tool.local_name}:{remote_tool.client_tool_name}")
            cached_tool = _LOADED_REMOTE_TOOL_CACHE.get(cache_key)
            if cached_tool is None:
                cached_tool = RemoteMcpTool(
                    slug=installed_space.slug,
                    name=remote_tool.local_name,
                    description=remote_tool.description,
                    parameters_schema=remote_tool.parameters_schema,
                    client_tool_name=remote_tool.client_tool_name,
                    client=client,
                )
                _LOADED_REMOTE_TOOL_CACHE[cache_key] = cached_tool
            remote_tools.append(cached_tool)

    return remote_tools


def _load_enabled_tools(tool_names: list[str], remote_tool_names: set[str]) -> List[type[Tool]]:
    """Load shared and external tools while skipping resolved remote tool IDs."""
    loaded_tool_classes: List[type[Tool]] = []

    for tool_name in tool_names:
        if tool_name in remote_tool_names:
            logger.info("✓ Registered remote tool: %s", tool_name)
            continue

        shared_module_path = f"reachy_companion.tools.{tool_name}"
        try:
            source, tool_classes, reused_cache = _try_load_tool_classes(
                tool_name,
                module_path=shared_module_path,
                fallback_directory=config.TOOLS_DIRECTORY,
                file_subpath=f"{tool_name}.py",
            )
            loaded_tool_classes.extend(tool_classes)
            action = "Reused" if reused_cache else "Loaded"
            if source == "file":
                logger.info("✓ %s external tool: %s", action, tool_name)
            else:
                logger.info("✓ %s core tool: %s", action, tool_name)
        except (ModuleNotFoundError, FileNotFoundError):
            logger.warning("⚠️ Tool '%s' not found in shared or external tools", tool_name)
        except Exception as e:
            logger.error("❌ Failed to load tool '%s': %s", tool_name, _format_error(e))
            logger.error("  Module path: %s", shared_module_path)

    return loaded_tool_classes


def initialize_tools(instance_path: str | Path | None = None, *, force: bool = False) -> None:
    """Populate or refresh the active-profile tool registry.

    When ``force`` is true, file-backed tools are re-executed, while importable
    tool modules still follow normal ``importlib``/``sys.modules`` caching.
    """
    global ALL_TOOLS, _TOOLS_SIGNATURE, _TOOLS_INSTANCE_PATH

    with _TOOLS_LOCK:
        if force:
            _LOADED_TOOL_CLASS_CACHE.clear()
            _LOADED_REMOTE_TOOL_CACHE.clear()

        if instance_path is not None:
            _TOOLS_INSTANCE_PATH = instance_path
        effective_instance_path = _TOOLS_INSTANCE_PATH
        signature = _tool_registry_signature(effective_instance_path)

        if _TOOLS_SIGNATURE is not None and not force and signature == _TOOLS_SIGNATURE:
            logger.debug("Tools already initialized for active profile; skipping reinitialization.")
            return
        if _TOOLS_SIGNATURE is not None:
            logger.info("Reloading tool registry for active profile/configuration change.")

        tool_names = _read_profile_tool_names(effective_instance_path)
        remote_tools = _resolve_remote_tools(tool_names, effective_instance_path)
        remote_tool_names = {tool.name for tool in remote_tools}
        loaded_tool_classes = _load_enabled_tools(tool_names, remote_tool_names)
        tools = _build_tool_registry(
            loaded_tool_classes,
            extra_tools=remote_tools,
        )
        # reachy_companion: persistent extra tools (D-004) — merged after the
        # rebuild so initialize_tools(force=True) can never wipe them. A name that
        # collides with a profile/Space tool is dropped with a warning instead of
        # escalating to _build_tool_registry's RuntimeError: these tools come from
        # an env var, and a bad MCP alias must not brick startup. The hard
        # duplicate guard still covers every locally loaded tool.
        for extra_name, extra_tool in EXTRA_TOOLS.items():
            if extra_name in tools:
                logger.warning(
                    "Extra tool '%s' collides with an already-registered tool and is ignored. "
                    "Rename the MCP server alias to expose it.",
                    extra_name,
                )
                continue
            tools[extra_name] = extra_tool

        ALL_TOOLS = tools
        _TOOLS_SIGNATURE = signature

        for tool_name, tool in tools.items():
            logger.info("tool registered: %s - %s", tool_name, tool.description)


def get_tool_specs(exclusion_list: list[str] | None = None) -> list[ToolSpec]:
    """Get tool specs, optionally excluding some tools."""
    initialize_tools()
    exclusion_list = exclusion_list or []
    with _TOOLS_LOCK:
        return [tool.spec() for tool in ALL_TOOLS.values() if tool.name not in exclusion_list]


def get_tools() -> dict[str, Tool]:
    """Return a shallow snapshot of the active tool registry."""
    initialize_tools()
    with _TOOLS_LOCK:
        return dict(ALL_TOOLS)


# Dispatcher
def _safe_load_obj(args_json: str) -> Dict[str, Any]:
    try:
        parsed_args = json.loads(args_json or "{}")
        return parsed_args if isinstance(parsed_args, dict) else {}
    except Exception:
        logger.warning("bad args_json=%r", args_json)
        return {}


async def _dispatch_tool_call(tool_name: str, args: Dict[str, Any], deps: ToolDependencies) -> Dict[str, Any]:
    try:
        # The registry lookup is inside the guard on purpose: a failure here
        # (registry rebuild, lazy import) must come back as an error result like
        # any other, or the caller's call_id is never answered.
        tool = get_tools().get(tool_name)
        if not tool:
            return {"error": f"unknown tool: {tool_name}"}
        return await tool(deps, **args)
    except asyncio.CancelledError:
        logger.info("Tool cancelled: %s", tool_name)
        return {"error": "Tool cancelled"}
    except Exception as e:
        msg = f"{type(e).__name__}: {e}"
        logger.exception("Tool error in %s: %s", tool_name, msg)
        return {"error": msg}


async def dispatch_tool_call(tool_name: str, args_json: str, deps: ToolDependencies) -> Dict[str, Any]:
    """Dispatch a tool call by name with JSON args and dependencies."""
    return await _dispatch_tool_call(tool_name, _safe_load_obj(args_json), deps)


async def dispatch_tool_call_with_manager(
    tool_name: str, args_json: str, deps: ToolDependencies, tool_manager: "BackgroundToolManager"
) -> Dict[str, Any]:
    """Dispatch a tool call, injecting a BackgroundToolManager into the args."""
    args = _safe_load_obj(args_json)
    args["tool_manager"] = tool_manager
    return await _dispatch_tool_call(tool_name, args, deps)
