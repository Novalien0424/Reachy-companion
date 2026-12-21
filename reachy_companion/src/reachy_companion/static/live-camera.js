/** Explicit, time-limited Live camera consent on the app's local settings origin. */
import { applyVoice, getCurrentVoice, listVoices } from "./js/api.js";

window.addEventListener("DOMContentLoaded", () => {
  const panel = document.getElementById("live-camera-panel");
  const model = document.getElementById("live-camera-model");
  const indicator = document.getElementById("live-camera-state");
  const countdown = document.getElementById("live-camera-countdown");
  const context = document.getElementById("live-camera-context");
  const mode = document.getElementById("live-mode");
  const consent = document.getElementById("live-camera-consent");
  const agree = document.getElementById("live-camera-agree");
  const pinLabel = document.getElementById("live-camera-pin-label");
  const pin = document.getElementById("live-camera-pin");
  const start = document.getElementById("live-camera-start");
  const stop = document.getElementById("live-camera-stop");
  const message = document.getElementById("live-camera-message");
  const voicePanel = document.getElementById("live-voice-panel");
  const voiceSelect = document.getElementById("live-voice-select");
  const voiceApply = document.getElementById("live-voice-apply");
  const voiceMessage = document.getElementById("live-voice-message");
  const subtitle = document.querySelector(".hero .subtitle");
  const originalSubtitle = subtitle.textContent;
  let state = null;
  let statusUnknown = false;
  let busy = false;
  let generation = 0;
  let voicesLoaded = false;
  let voicesLoading = false;

  async function loadVoices() {
    voicesLoading = true;
    try {
      const [voices, current] = await Promise.all([listVoices(), getCurrentVoice()]);
      voiceSelect.replaceChildren();
      for (const voice of voices) {
        const option = document.createElement("option");
        option.value = voice;
        option.textContent = voice;
        option.selected = voice === current.voice;
        voiceSelect.append(option);
      }
      voicesLoaded = voices.length > 0;
    } catch {
      voiceMessage.textContent = "Live voices unavailable.";
    } finally {
      voicesLoading = false;
      voiceSelect.disabled = !voicesLoaded;
      voiceApply.disabled = !voicesLoaded;
    }
  }

  function updateControls() {
    const sharing = state?.sharing === true;
    const standalone = window.top === window.self;
    const canStart = standalone && state?.start_allowed_here && state?.available &&
      state?.connected && state?.mode === "solo" && !state?.muted && !sharing &&
      !busy && !statusUnknown;
    mode.classList.toggle("hidden", !standalone || state?.pin_required !== false || !["group", "solo"].includes(state?.mode));
    mode.disabled = busy || statusUnknown || !state?.connected;
    mode.textContent = state?.mode === "group" ? "Switch to solo" :
      (sharing ? "Stop sharing and return to group" : "Return to group");
    start.disabled = !canStart || !agree.checked || (state?.pin_required && !pin.value);
    consent.classList.toggle("hidden", sharing || statusUnknown);
    const showPin = state?.pin_required && state?.start_allowed_here;
    pin.classList.toggle("hidden", !showPin);
    pinLabel.classList.toggle("hidden", !showPin);
    stop.disabled = busy || (!sharing && !statusUnknown);
  }

  function render(next) {
    state = next;
    statusUnknown = false;
    const active = Boolean(state.model);
    document.body.classList.toggle("live-backend", active);
    subtitle.textContent = active ? "Manage Live camera sharing for Reachy Mini." : originalSubtitle;
    panel.classList.toggle("hidden", !active);
    voicePanel.classList.toggle("hidden", !active);
    if (!active) {
      voicesLoaded = false;
      return;
    }
    if (state.connected && !voicesLoaded && !voicesLoading) loadVoices();

    model.textContent = state.model;
    panel.classList.toggle("is-sharing", state.sharing);
    panel.classList.remove("is-unknown");
    indicator.textContent = state.sharing ? "CAMERA SHARING ON" : "Camera sharing off";
    countdown.classList.toggle("hidden", !state.sharing);
    countdown.textContent = state.sharing ? `${Math.min(120, state.remaining_s)}s remaining` : "";

    if (!state.connected) context.textContent = "Live is disconnected.";
    else if (state.muted) context.textContent = "Unmute the microphone before sharing.";
    else if (state.mode !== "solo") context.textContent = "Camera sharing is available in solo mode.";
    else if (!state.available) context.textContent = "Live video is unavailable.";
    else if (window.top !== window.self) context.textContent = "Open settings in its own browser tab to start sharing.";
    else if (!state.start_allowed_here) context.textContent = "Use a local connection or configure a camera access code on Reachy.";
    else context.textContent = "Live is connected in solo mode.";
    if (state.sharing) {
      agree.checked = false;
      pin.value = "";
    }
    updateControls();
  }

  function renderUnknown() {
    if (!state?.model) return;
    statusUnknown = true;
    agree.checked = false;
    pin.value = "";
    panel.classList.add("is-unknown");
    indicator.textContent = "CAMERA STATUS UNKNOWN";
    countdown.classList.add("hidden");
    context.textContent = "Cannot confirm the camera state. Try stopping sharing.";
    updateControls();
  }

  async function fetchStatus() {
    const current = generation;
    try {
      const response = await fetchWithTimeout("/live/status", { cache: "no-store", credentials: "same-origin" }, 4000);
      if (!response.ok) throw new Error("Camera status unavailable");
      const payload = await response.json();
      if (current === generation && !busy) render(payload);
    } catch {
      if (current === generation && !busy) renderUnknown();
    }
  }

  async function changeSharing(enabled, nextMode) {
    if (busy) return;
    busy = true;
    generation++;
    const body = nextMode ? { mode: nextMode } : { enabled };
    if (enabled) {
      body.consent = agree.checked;
      if (state.pin_required) body.pin = pin.value;
    }
    agree.checked = false;
    pin.value = "";
    updateControls();
    message.textContent = nextMode ? "Changing mode…" : enabled ? "Starting camera sharing…" : "Stopping camera sharing…";
    try {
      const response = await fetchWithTimeout(nextMode ? "/live/mode" : "/live/video", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        credentials: "same-origin",
        cache: "no-store",
        body: JSON.stringify(body),
      }, 10000);
      const result = await response.json();
      if (!response.ok) throw new Error(result.detail || "Camera control failed.");
      render({ ...state, ...result });
      message.textContent = "";
    } catch (error) {
      renderUnknown();
      message.textContent = error.message || "Camera state could not be confirmed.";
    } finally {
      busy = false;
      generation++;
      updateControls();
      await fetchStatus();
    }
  }

  mode.addEventListener("click", () => {
    if (!mode.disabled) changeSharing(false, state.mode === "group" ? "solo" : "group");
  });
  agree.addEventListener("change", updateControls);
  pin.addEventListener("input", updateControls);
  start.addEventListener("click", () => {
    if (!start.disabled) changeSharing(true);
  });
  stop.addEventListener("click", () => {
    if (!stop.disabled) changeSharing(false);
  });
  voiceApply.addEventListener("click", async () => {
    if (voiceApply.disabled || !voiceSelect.value) return;
    voiceSelect.disabled = true;
    voiceApply.disabled = true;
    voiceMessage.textContent = "Applying voice…";
    try {
      const result = await applyVoice(voiceSelect.value);
      voiceMessage.textContent = result.status;
    } catch {
      voiceMessage.textContent = "Unable to apply voice.";
    } finally {
      await fetchStatus();
      await loadVoices();
    }
  });

  async function poll() {
    if (!busy) await fetchStatus();
    setTimeout(poll, state?.model ? 1000 : 5000);
  }
  poll();
});
