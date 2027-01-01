"""A single GPT-Live peer. SDK media stays in LocalStream, never in a second device reader."""

from __future__ import annotations
import re
import json
import time
import asyncio
import logging
import contextlib
from typing import Any, Callable

import httpx


logger = logging.getLogger(__name__)
MODEL = "gpt-live-1.2"
URL = "https://api.openai.com/v1/live/sessions"
WIDTH, HEIGHT, FPS = 640, 360, 5
RATE = 16000
OUTPUT_RATE = 24000
# Decoded 20 ms packets allowed to wait for a busy conversation loop: 1.5 s.
# At 20 a 0.6 s stall cost 0.2 s of speech outright.
_MAX_PENDING_AUDIO = 75
# The most one data-channel event may carry. It is the RFC 8841 default, and
# it is also all the robot's GStreamer sends whatever the answer allows:
# measured on 1.26.2, an answer naming 1 GiB and a 70 KB event refused (D-069).
_MAX_MESSAGE_BYTES = 65536

# No live sources here. Camera is idle until the app explicitly feeds a frame.
_PIPELINE = """
webrtcbin name=peer bundle-policy=max-bundle latency=60
appsrc name=mic is-live=true format=time do-timestamp=true block=false max-buffers=10 leaky-type=downstream
 caps=audio/x-raw,format=S16LE,layout=interleaved,channels=1,rate=16000 !
 audioresample ! audio/x-raw,rate=48000 ! opusenc frame-size=20 bitrate=32000 !
 rtpopuspay pt=111 ! application/x-rtp,media=audio,encoding-name=OPUS,clock-rate=48000,payload=111 ! peer.
appsrc name=camera is-live=true format=time do-timestamp=true block=false max-buffers=1 leaky-type=downstream
 caps=video/x-raw,format=BGR,width=640,height=360,framerate=5/1 !
 videoconvert ! video/x-raw,format=I420 ! openh264enc bitrate=450000 gop-size=5 complexity=low !
 video/x-h264,level=(string)3.1,profile=constrained-baseline ! h264parse ! rtph264pay config-interval=-1 pt=96 !
 application/x-rtp,media=video,encoding-name=H264,clock-rate=90000,payload=96,packetization-mode=(string)1 !
 valve name=privacy drop=true drop-mode=forward-sticky-events ! peer.
"""
_RX = """
queue max-size-time=250000000 max-size-buffers=0 max-size-bytes=0 leaky=downstream !
 rtpopusdepay ! opusdec plc=true ! audioconvert ! audioresample !
 audio/x-raw,format=S16LE,layout=interleaved,channels=1,rate=24000 !
 appsink name=speaker emit-signals=true sync=false async=false max-buffers=12 drop=true
"""


def _gst() -> tuple[Any, Any, Any]:
    import gi

    for lib in ("Gst", "GstWebRTC", "GstSdp"):
        gi.require_version(lib, "1.0")
    from gi.repository import Gst, GstSdp, GstWebRTC

    Gst.init(None)
    return Gst, GstWebRTC, GstSdp


class LivePeer:
    """Confine GStreamer signal handlers to short, thread-safe transfers."""

    def __init__(self, on_audio: Callable[[bytes], None]) -> None:
        """Bind this peer to the conversation loop."""
        self.loop = asyncio.get_running_loop()
        self.on_audio = on_audio
        self.events: asyncio.Queue[dict[str, Any]] = asyncio.Queue(maxsize=512)
        self.pipe: Any = None
        self.channel: Any = None
        self.video_active = False
        self.closed = False
        self.frames = 0
        self.packets = 0
        self.audio_packets = 0
        self.audio_dropped = 0
        self._audio_pending = 0
        self._rx: Any = None
        # Largest event the other end takes on the data channel. 0 until the answer is read.
        self.max_message_bytes = 0

    def _post(self, event: dict[str, Any]) -> None:
        if not self.closed and not self.loop.is_closed():
            with contextlib.suppress(RuntimeError):
                self.loop.call_soon_threadsafe(self._deliver, event)

    def _deliver(self, event: dict[str, Any]) -> None:
        if self.events.full():
            self.events.get_nowait()
            event = {"type": "transport.error", "code": "overload"}
        self.events.put_nowait(event)

    def _message(self, channel: Any, raw: str) -> None:
        try:
            obj = json.loads(raw)
            if isinstance(obj, dict):
                self._post(obj)
        except (ValueError, TypeError):
            self._post({"type": "transport.error", "code": "bad_event"})

    def _incoming(self, peer: Any, pad: Any) -> None:
        if self.closed or pad.direction != self.g.PadDirection.SRC:
            return
        try:
            caps = pad.get_current_caps() or pad.query_caps(None)
            if not caps or caps.get_structure(0).get_string("media") != "audio":
                return
            rx = self.g.parse_bin_from_description(_RX, True)
            rx.get_by_name("speaker").connect("new-sample", self._sample)
            self._rx = rx
            self.pipe.add(rx)
            if pad.link(rx.get_static_pad("sink")) != self.g.PadLinkReturn.OK:
                raise RuntimeError("audio link")
            rx.sync_state_with_parent()
        except Exception:
            self._post({"type": "transport.error", "code": "audio_link"})

    def _sample(self, sink: Any) -> Any:
        sample = sink.emit("pull-sample")
        if sample is None or self.closed or self.loop.is_closed():
            return self.g.FlowReturn.OK
        if self._audio_pending >= _MAX_PENDING_AUDIO:
            # The conversation loop has not run for that long. Speech this
            # old is dropped and counted; anything younger is played late.
            self.audio_dropped += 1
            return self.g.FlowReturn.OK
        buf = sample.get_buffer()
        data = buf.extract_dup(0, buf.get_size())
        self._audio_pending += 1
        with contextlib.suppress(RuntimeError):
            self.loop.call_soon_threadsafe(self._play, data)
        return self.g.FlowReturn.OK

    def _play(self, data: bytes) -> None:
        self._audio_pending -= 1
        if not self.closed:
            self.on_audio(data)

    def _bus(self, bus: Any, message: Any, *args: Any) -> Any:
        if message.type == self.g.MessageType.ERROR:
            self._post({"type": "transport.error", "code": "pipeline"})
        return self.g.BusSyncReply.DROP

    def _state(self, peer: Any, pspec: Any) -> None:
        if peer.get_property("connection-state").value_nick in ("failed", "closed"):
            self._post({"type": "transport.error", "code": "ice"})

    def _rtp(self, pad: Any, info: Any, video: bool) -> Any:
        if video:
            self.packets += 1
        else:
            self.audio_packets += 1
        return self.g.PadProbeReturn.OK

    def _command(self, name: str, value: Any) -> Any:
        p = self.g.Promise.new()
        self.peer.emit(name, value, p)
        if p.wait() != self.g.PromiseResult.REPLIED:
            raise RuntimeError("WebRTC signaling failed")
        reply = p.get_reply()
        if reply is not None and reply.has_field("error"):
            raise RuntimeError("WebRTC rejected " + name)
        return reply

    def offer(self) -> str:
        """Build a complete SDP offer without reading the microphone or camera."""
        self.g, self.rtc, self.sdp = _gst()
        g = self.g
        pipe = self.pipe = g.parse_launch(_PIPELINE)
        pipe.get_bus().set_sync_handler(self._bus)
        self.peer = peer = pipe.get_by_name("peer")
        self.mic = pipe.get_by_name("mic")
        self.camera = pipe.get_by_name("camera")
        self.valve = pipe.get_by_name("privacy")
        peer.connect("pad-added", self._incoming)
        peer.connect("notify::connection-state", self._state)
        for i, fmt in enumerate(
            (
                "media=audio,encoding-name=OPUS,clock-rate=(int)48000,payload=(int)111,encoding-params=(string)2",
                "media=video,encoding-name=H264,clock-rate=(int)90000,payload=(int)96,"
                "packetization-mode=(string)1,profile-level-id=(string)42c01f",
            )
        ):
            pad = peer.get_static_pad(f"sink_{i}")
            pad.add_probe(g.PadProbeType.BUFFER | g.PadProbeType.BUFFER_LIST, self._rtp, bool(i))
            trans = pad.get_property("transceiver")
            trans.set_property("codec-preferences", g.Caps.from_string("application/x-rtp," + fmt))
            if i == 1:
                trans.set_property("direction", self.rtc.WebRTCRTPTransceiverDirection.SENDONLY)
        pipe.set_state(g.State.READY)
        channel = self.channel = peer.emit("create-data-channel", "oai-events", None)
        channel.connect("on-message-string", self._message)
        channel.connect("on-close", lambda *_: self._post({"type": "transport.error", "code": "channel_closed"}))
        channel.connect("on-error", lambda *_: self._post({"type": "transport.error", "code": "channel_failed"}))
        if pipe.set_state(g.State.PLAYING) == g.StateChangeReturn.FAILURE:
            raise RuntimeError("Unable to start the Live media pipeline")
        reply = self._command("create-offer", None)
        offer = reply.get_value("offer")
        self._command("set-local-description", offer)
        deadline = time.monotonic() + 4
        while peer.get_property("ice-gathering-state").value_nick != "complete":
            if time.monotonic() > deadline:
                raise TimeoutError("ICE gathering")
            time.sleep(0.02)
        desc = peer.get_property("local-description")
        sdp = str(desc.sdp.as_text())
        if not all(x in sdp.lower() for x in ("opus/48000", "h264/90000", "webrtc-datachannel", "a=candidate:")):
            raise RuntimeError("Incomplete Live offer")
        return sdp

    def answer(self, sdp: str) -> None:
        """Apply the server's remote description."""
        result, msg = self.sdp.SDPMessage.new_from_text(sdp)
        if result != self.sdp.SDPResult.OK:
            raise RuntimeError("Invalid Live SDP")
        answer = self.rtc.WebRTCSessionDescription.new(self.rtc.WebRTCSDPType.ANSWER, msg)
        self._command("set-remote-description", answer)
        self.max_message_bytes, source = self._message_limit(sdp)
        logger.info("Live data channel limit bytes=%d source=%s", self.max_message_bytes, source)

    @staticmethod
    def _message_limit(sdp: str) -> tuple[int, str]:
        """Return the largest event that can be sent, and which side set it.

        From the answer's text alone. Asking webrtcbin for its SCTP transport
        here kept the data channel from ever opening on the robot (D-069).
        """
        named = re.search(r"^a=max-message-size:(\d+)\s*$", sdp, re.M)
        if named is None:
            return _MAX_MESSAGE_BYTES, "default"
        asked = int(named.group(1))  # zero means any size
        if asked == 0 or asked > _MAX_MESSAGE_BYTES:
            return _MAX_MESSAGE_BYTES, "local"
        return asked, "answer"

    async def connect(self, key: str, session: dict[str, Any]) -> None:
        """Exchange SDP exactly once. Never include the offer or backend payload in logs."""
        offer = await asyncio.to_thread(self.offer)
        async with httpx.AsyncClient(trust_env=False, timeout=12) as client:
            response = await client.post(
                URL,
                headers={"Authorization": "Bearer " + key},
                json={"session": session, "transport": {"type": "webrtc", "sdp": offer}},
            )
        if response.status_code != 201:
            raise RuntimeError(f"Live session HTTP {response.status_code}")
        await asyncio.to_thread(self.answer, response.json()["transport"]["sdp"])

    async def send(self, event: dict[str, Any]) -> None:
        """Send an ordered event. Fail visibly on data-channel rejection."""
        if self.closed or not self.channel:
            raise RuntimeError("Live data channel unavailable")
        text = json.dumps(event, ensure_ascii=False)
        try:
            sent = self.channel.send_string_full(text)
        except Exception as exc:
            # The size and the limit are the whole story when a still is refused.
            raise RuntimeError(
                f"Live data channel refused an event of {len(text.encode())} bytes, "
                f"limit {self.max_message_bytes} ({type(exc).__name__})"
            ) from None
        if not sent:
            raise RuntimeError("Live data channel unavailable")

    def _push(self, src: Any, data: bytes, duration: int) -> None:
        buf = self.g.Buffer.new_wrapped(data)
        buf.duration = duration
        if src.emit("push-buffer", buf) != self.g.FlowReturn.OK:
            raise RuntimeError("Live input stopped")

    def audio(self, data: bytes) -> None:
        """Send mono 16 kHz PCM."""
        if not self.closed:
            self._push(self.mic, data, len(data) * self.g.SECOND // (2 * RATE))

    def set_video(self, enabled: bool) -> None:
        """Close the RTP valve immediately, including for frames still being encoded."""
        self.video_active = enabled and not self.closed
        if self.pipe is not None:
            self.valve.set_property("drop", not self.video_active)

    def video(self, data: bytes) -> None:
        """Send a single packed BGR frame during explicit sharing only."""
        if self.video_active and not self.closed:
            if len(data) != WIDTH * HEIGHT * 3:
                raise ValueError("Unexpected Live frame size")
            self._push(self.camera, data, self.g.SECOND // FPS)
            self.frames += 1

    def close(self) -> None:
        """Release the peer on every exit path."""
        self.closed = True
        self.video_active = False
        if self.pipe is not None:
            self.pipe.set_state(self.g.State.NULL)
            self.pipe.get_bus().set_sync_handler(None)
            self.pipe = None
