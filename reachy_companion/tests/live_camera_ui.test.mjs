// Run with node --test tests/live_camera_ui.test.mjs (no browser dependencies).
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";
import { runInNewContext } from "node:vm";

const source = readFileSync(new URL("../src/reachy_companion/static/live-camera.js", import.meta.url), "utf8")
  .replace(/^import .+;$/m, ""); // Voice API functions are stubbed below.

class Element {
  classes = new Set();
  classList = {
    toggle: (name, enabled) => enabled ? this.classes.add(name) : this.classes.delete(name),
    add: name => this.classes.add(name),
    remove: name => this.classes.delete(name),
  };
  events = {};
  checked = false;
  value = "";
  textContent = "";
  disabled = false;

  addEventListener(name, callback) { this.events[name] = callback; }
  replaceChildren() {}
  append() {}
}

const baseStatus = {
  model: "gpt-live-1.2", mode: "record", available: true, connected: true,
  continuous: true, paused: false, muted: false, sharing: true,
  remaining_s: null, frames: 0, video_packets: 0,
  start_allowed_here: true, pin_required: false,
};

const settle = () => new Promise(resolve => setImmediate(resolve));

async function openSettings(initial) {
  let status = initial;
  let poll;
  const requests = [];
  const elements = new Map();
  const get = id => {
    if (!elements.has(id)) elements.set(id, new Element());
    return elements.get(id);
  };
  const window = { addEventListener: (_, callback) => callback() };
  window.top = window.self = window;
  runInNewContext(source, {
    window,
    document: { body: get("body"), getElementById: get, querySelector: get, createElement: () => new Element() },
    setTimeout: callback => { poll = callback; },
    fetchWithTimeout: async (url, options) => {
      if (options.method === "POST") {
        const body = JSON.parse(options.body);
        requests.push({ url, body });
        if (url === "/live/video") {
          status = { ...status, paused: !body.enabled, sharing: body.enabled };
        } else {
          status = { ...status, mode: body.mode };
        }
      }
      return { ok: true, json: async () => status };
    },
    listVoices: async () => ["bailin"],
    getCurrentVoice: async () => ({ voice: "bailin" }),
  });
  await settle();
  return {
    get, requests,
    update: async next => {
      status = { ...status, ...next };
      await poll();
    },
    click: async id => {
      get(id).events.click();
      await settle();
    },
  };
}

test("continuous camera distinguishes starting, streaming, suspended, and reconnecting", async () => {
  const { get, update, click, requests } = await openSettings(baseStatus);
  const state = get("live-camera-state");
  assert.equal(state.textContent, "Camera starting");
  assert.ok(get("live-camera-countdown").classes.has("hidden"));
  assert.equal(get("live-camera-countdown").textContent, "");
  assert.match(get("live-camera-disclosure").textContent, /OpenAI continuously/);
  assert.doesNotMatch(get("live-camera-disclosure").textContent, /120 seconds|solo/);
  assert.ok(get("live-camera-consent").classes.has("hidden"));
  await update({ frames: 2, video_packets: 0 });
  assert.equal(state.textContent, "Camera starting");
  await update({ video_packets: 25 });
  assert.equal(state.textContent, "CAMERA STREAMING");
  await update({ muted: true, sharing: false });
  assert.equal(state.textContent, "Camera suspended");
  assert.equal(get("live-camera-stop").disabled, false);
  await update({ muted: false, sharing: true });
  assert.equal(state.textContent, "Camera starting");
  await update({ frames: 3, video_packets: 30 });
  assert.equal(state.textContent, "CAMERA STREAMING");
  await update({ connected: false, sharing: false });
  assert.equal(state.textContent, "Waiting for Live");
  assert.equal(get("live-camera-stop").disabled, false);
  await click("live-camera-stop");
  assert.deepEqual(requests.at(-1), { url: "/live/video", body: { enabled: false } });
  assert.equal(state.textContent, "Camera paused");
});

test("paused continuous camera resumes with consent and PIN in record mode", async () => {
  const { get, click, requests } = await openSettings({ ...baseStatus, paused: true, sharing: false, pin_required: true });
  const start = get("live-camera-start");
  assert.equal(start.textContent, "Resume camera sharing");
  assert.equal(start.disabled, true);
  get("live-camera-agree").checked = true;
  get("live-camera-agree").events.change();
  assert.equal(start.disabled, true);
  get("live-camera-pin").value = "example-pin";
  get("live-camera-pin").events.input();
  assert.equal(start.disabled, false);
  await click("live-camera-start");
  assert.deepEqual(requests.at(-1), {
    url: "/live/video", body: { enabled: true, consent: true, pin: "example-pin" },
  });
  assert.equal(get("live-camera-state").textContent, "Camera starting");
  assert.ok(get("live-camera-consent").classes.has("hidden"));
  assert.equal(get("live-camera-pin").value, "");
});

test("manual camera retains solo-only consent, 120-second timer and mode controls", async () => {
  const { get, update } = await openSettings({ ...baseStatus, continuous: false, mode: "group", sharing: false });
  get("live-camera-agree").checked = true;
  get("live-camera-agree").events.change();
  assert.equal(get("live-camera-start").disabled, true);
  assert.equal(get("live-mode").textContent, "Switch to solo");
  await update({ mode: "solo" });
  assert.equal(get("live-camera-start").disabled, false);
  await update({ sharing: true, remaining_s: 99 });
  assert.equal(get("live-camera-countdown").textContent, "99s remaining");
  assert.equal(get("live-mode").textContent, "Stop sharing and return to group");
  await update({ continuous: true, remaining_s: null });
  assert.equal(get("live-mode").textContent, "Return to group");
  assert.ok(get("live-camera-countdown").classes.has("hidden"));
});
