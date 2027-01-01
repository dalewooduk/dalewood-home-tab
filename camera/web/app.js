"use strict";

(function blockBrowserFullscreen() {
  const deny = function () {
    return Promise.reject(new DOMException("Fullscreen is turned off on this screen.", "NotAllowedError"));
  };
  if (Element.prototype.requestFullscreen) Element.prototype.requestFullscreen = deny;
  if (Element.prototype.webkitRequestFullscreen) Element.prototype.webkitRequestFullscreen = function () {};
  if (window.HTMLVideoElement && HTMLVideoElement.prototype.webkitEnterFullscreen) {
    HTMLVideoElement.prototype.webkitEnterFullscreen = function () {};
  }
})();

const PORT_HELP = "ISAPI uses the camera web port, usually 80 — the same one you open in a browser. Port 8000 is the Hikvision SDK port for iVMS-4200 and Hik-Connect, and this app does not use it. RTSP is usually 554.";

const state = {
  view: "grid",
  cameras: [],
  session: null,
  status: null,
  currentId: null,
  speed: Number(localStorage.getItem("dalewood.speed") || 40),
  profile: "main",
  players: [],
  presets: [],
  discovery: null,
  busyFind: false,
  draft: null,
  testMsg: "",
  testBad: false,
  recordingId: null,
  fsCam: null,
};

const axis = { x: 0, y: 0, zoom: 0, focus: 0, iris: 0 };
const keys = new Set();
let holdTimer = null;
let holdLimit = null;
const PTZ_HOLD_MS = 6000;
const PTZ_KEEPALIVE_MS = 400;
let sendChain = Promise.resolve();
let lastSent = { pan: 0, tilt: 0, zoom: 0, focus: 0, iris: 0 };
let pointerJoy = false;

const app = document.getElementById("app");

function esc(s) {
  return String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
}

async function api(path, opts = {}) {
  const res = await fetch(path, {
    method: opts.method || "GET",
    headers: opts.body ? { "Content-Type": "application/json" } : undefined,
    body: opts.body !== undefined ? JSON.stringify(opts.body) : undefined,
  });
  if (res.status === 401 && !path.endsWith("/login")) {
    state.session = { required: true, authenticated: false, demo: state.session && state.session.demo };
    render();
    throw new Error("Enter the app password to continue.");
  }
  const text = await res.text();
  let data = null;
  if (text) {
    try { data = JSON.parse(text); } catch { data = { error: text }; }
  }
  if (!res.ok) {
    const err = new Error((data && data.error) || "Something went wrong.");
    if (data && data.retryAfter) err.retryAfter = Number(data.retryAfter);
    throw err;
  }
  return data;
}

function toast(msg) {
  const el = document.createElement("div");
  el.className = "toast";
  el.textContent = msg;
  document.getElementById("toasts").appendChild(el);
  setTimeout(() => el.remove(), 4200);
}

function logo(size) {
  return `<img src="/favicon.svg" width="${size}" height="${size}" alt="">`;
}

function speed() {
  const n = Number(state.speed) || 40;
  return Math.max(1, Math.min(100, n));
}

function currentCam() {
  return state.cameras.find((c) => c.id === state.currentId) || null;
}

function boolish(v) {
  return v === true;
}
function knownFalse(v) {
  return v === false;
}

async function boot() {
  try {
    state.session = await api("/api/session");
  } catch (e) {
    app.innerHTML = `<div class="boot"><p>${esc(e.message)}</p></div>`;
    return;
  }
  render();
  if (!state.session.required || state.session.authenticated) await enter();
  if ("serviceWorker" in navigator) {
    navigator.serviceWorker.register("/sw.js").catch(() => {});
  }
}

async function enter() {
  state.status = await api("/api/status");
  state.cameras = await api("/api/cameras");
  render();
}

function stopPlayers() {
  state.players.forEach((p) => p.stop());
  state.players = [];
}

function releaseProfile(id, profile) {
  if (!id) return;
  api(`/api/cameras/${encodeURIComponent(id)}/stream?profile=${profile}`, { method: "DELETE" }).catch(() => {});
}

let fsHandle = null;

async function go(view, id) {
  if (document.getElementById("fs-root")) closeFullscreen(true);
  const prev = state.view;
  const prevId = state.currentId;
  stopPlayers();
  zeroAxes();
  if (prev === "single" && prevId) releaseProfile(prevId, state.profile === "sub" ? "sub" : "main");
  if (prev === "grid" && view !== "grid") {
    state.cameras.forEach((c) => releaseProfile(c.id, "sub"));
  }
  state.view = view;
  state.currentId = id || null;
  state.presets = [];
  if (view !== "settings") state.draft = null;
  render();
}

function shell() {
  const cur = state.view;
  return `<header class="top">
    <div class="brand">${logo(44)}
      <div>
        <h1>Dalewood Farm Cameras</h1>
        <div class="sub">Dalewood Simmentals · Pickering</div>
      </div>
    </div>
    <nav class="nav">
      <button type="button" data-go="grid" aria-current="${cur === "grid" || cur === "single" ? "page" : "false"}">Cameras</button>
      <button type="button" data-go="settings" aria-current="${cur === "settings" ? "page" : "false"}">Settings</button>
    </nav>
  </header>`;
}

function demoBanner() {
  if (!state.status || !state.status.demo) return "";
  return `<div class="banner">Demo mode. These are simulated cameras on this PC, including a DS-2DE4A225IW-DE yard dome. The simulator login is admin / farm-demo. Your real cameras are added in Settings.</div>`;
}

function render() {
  stopPlayers();
  if (!state.session) {
    app.innerHTML = `<div class="boot">Opening Dalewood Farm Cameras…</div>`;
    return;
  }
  if (state.session.required && !state.session.authenticated) {
    app.innerHTML = `<div class="login-wrap"><section class="login">${logo(84)}
      <p class="eyebrow">Dalewood Simmentals · Pickering</p>
      <h1>Dalewood Farm Cameras</h1>
      <p class="hint">Enter the password for this PC. The cameras stay on your own WiFi.</p>
      <form id="login">
        <label class="field"><span>Password</span><input type="password" name="password" autocomplete="current-password" required></label>
        <button class="btn" type="submit">Unlock</button>
      </form>
    </section></div>`;
    app.querySelector("#login").addEventListener("submit", async (e) => {
      e.preventDefault();
      const password = new FormData(e.target).get("password");
      try {
        await api("/api/login", { method: "POST", body: { password } });
        state.session.authenticated = true;
        await enter();
      } catch (err) {
        toast(err.message);
      }
    });
    return;
  }
  let body = "";
  if (state.view === "settings") body = settingsHTML();
  else if (state.view === "single") body = singleHTML();
  else body = gridHTML();
  app.innerHTML = shell() + `<main class="wrap">${demoBanner()}${body}</main>`;
  app.querySelectorAll("[data-go]").forEach((b) => b.addEventListener("click", () => go(b.dataset.go)));
  if (state.view === "grid") bindGrid();
  if (state.view === "single") bindSingle();
  if (state.view === "settings") bindSettings();
}

function gridHTML() {
  if (!state.cameras.length) {
    return `<h2>Cameras</h2><p class="lede">The grid uses each camera's lighter sub stream, so several pictures can share the wireless link to the barn.</p>
      <div class="empty"><p>No cameras yet.</p><button class="btn" data-go="settings" type="button">Add a camera</button></div>`;
  }
  const tiles = state.cameras.map((c) => `<article class="tile" data-open="${esc(c.id)}">
      <div class="video-wrap">
        <span class="badge"><i class="dot wait"></i> <span class="badge-text">Sub stream</span></span>
        <div class="tile-actions">
          <button type="button" data-fs="${esc(c.id)}" title="Full screen">Full screen</button>
          <button type="button" data-send="${esc(c.id)}" title="Send to TV">Send to TV</button>
        </div>
        <video muted playsinline autoplay disablepictureinpicture controlslist="nofullscreen" data-cam="${esc(c.id)}"></video>
        <div class="state-label">Starting…</div>
        <div class="scrim"><div><div class="cam-name">${esc(c.name)}</div><div class="cam-meta">${esc(c.model || c.host)}</div></div></div>
      </div>
    </article>`).join("");
  return `<h2>Cameras</h2>
    <p class="lede">The grid uses the lighter sub stream, which matters on the wireless link to the lower barn. Click a camera for the sharper picture. Double-click, or Full screen, for the main stream filling the screen. <button class="btn-ghost" type="button" id="fs-grid">Full screen grid</button></p>
    <div class="grid" id="camera-grid">${tiles}</div>`;
}

function bindGrid() {
  document.getElementById("fs-grid")?.addEventListener("click", () => {
    const grid = document.getElementById("camera-grid");
    if (!grid) return;
    grid.classList.toggle("fill");
    ensurePageExit(grid.classList.contains("fill") ? grid : null);
  });
  app.querySelectorAll("[data-fs]").forEach((b) => b.addEventListener("click", (e) => {
    e.stopPropagation();
    const cam = state.cameras.find((c) => c.id === b.dataset.fs);
    if (cam) openFullscreen(cam);
  }));
  app.querySelectorAll("[data-send]").forEach((b) => b.addEventListener("click", (e) => {
    e.stopPropagation();
    const cam = state.cameras.find((c) => c.id === b.dataset.send);
    if (cam) openSendMenu(b, cam);
  }));
  app.querySelectorAll("[data-open]").forEach((b) => {
    let timer = null;
    b.addEventListener("click", (e) => {
      if (e.target.closest("button")) return;
      clearTimeout(timer);
      timer = setTimeout(() => {
        state.profile = "main";
        go("single", b.dataset.open);
      }, 450);
    });
    b.addEventListener("dblclick", (e) => {
      if (e.target.closest("button")) return;
      clearTimeout(timer);
      const cam = state.cameras.find((c) => c.id === b.dataset.open);
      if (cam) openFullscreen(cam);
    });
  });
  state.cameras.forEach((c) => {
    const video = app.querySelector(`video[data-cam="${CSS.escape(c.id)}"]`);
    if (!video) return;
    state.players.push(startPlayer(video, c, "sub", false));
  });
}

function singleHTML() {
  const c = currentCam();
  if (!c) return `<p>That camera is not in the list.</p>`;
  const fixed = knownFalse(c.ptz);
  const zoom = c.opticalZoom ? `<span class="cam-meta">${esc(c.opticalZoom)}× optical zoom</span>` : "";
  const model = c.model ? `<div class="cam-meta">${esc(c.model)}</div>` : "";
  return `<section class="single">
    <div class="stage">
      <div class="stage-bar">
        <div><h2>${esc(c.name)}</h2>${model}${zoom}</div>
        <div class="controls">
          <button class="btn-ghost" type="button" data-go="grid">All cameras</button>
          <button class="btn-ghost" type="button" id="fs-one">Full screen</button>
          <button class="btn-ghost" type="button" id="send-one">Send to TV</button>
          <button class="btn-ghost" type="button" id="cast-one">Cast</button>
          <button class="btn-ghost" type="button" id="shot">Snapshot</button>
          <button class="btn-ghost ${state.recordingId === c.id ? "rec" : ""}" type="button" id="rec">${state.recordingId === c.id ? "Stop recording" : "Record"}</button>
        </div>
      </div>
      <div class="video-wrap">
        <span class="badge"><i class="dot wait"></i> <span class="badge-text">${state.profile === "sub" ? "Sub stream" : "Main stream"}</span></span>
        <video id="stage-video" muted playsinline autoplay disablepictureinpicture controlslist="nofullscreen"></video>
        <div class="state-label">Starting…</div>
      </div>
      <div class="stage-bar">
        <label class="row"><input type="checkbox" id="use-sub" ${state.profile === "sub" ? "checked" : ""}> Use the lighter sub stream</label>
        <span class="help" style="margin:0">If the picture keeps stalling over the barn link, tick this.</span>
      </div>
    </div>
    <aside class="panel">
      ${fixed ? `<p class="help">This camera is fixed. It does not pan or tilt. You can still take a snapshot.</p>` : ptzHTML(c)}
    </aside>
  </section>`;
}

function ptzHTML(c) {
  const focus = !knownFalse(c.focus);
  const iris = !knownFalse(c.iris);
  return `<div class="panel-head"><h2>Move</h2><button class="stop" type="button" id="stop-move">Stop</button></div>
    <p class="help">Press and hold. Let go, and the camera stops. Speed is ${speed()}.</p>
    <div class="joy-wrap">
      <div class="joy" id="joy" role="application" aria-label="Pan and tilt"><div class="knob" id="knob"></div></div>
      <div class="dpad" aria-label="Direction pad">
        <span></span><button type="button" data-dir="up" aria-label="Tilt up">↑</button><span></span>
        <button type="button" data-dir="left" aria-label="Pan left">←</button>
        <button type="button" data-dir="down" aria-label="Tilt down">↓</button>
        <button type="button" data-dir="right" aria-label="Pan right">→</button>
      </div>
    </div>
    <div class="rocker">
      <button type="button" data-zoom="-1" aria-label="Zoom out">Zoom −</button>
      <button type="button" data-zoom="1" aria-label="Zoom in">Zoom +</button>
    </div>
    <label class="speed">Speed <strong id="speed-read">${speed()}</strong>
      <input id="speed" type="range" min="1" max="100" value="${speed()}">
    </label>
    ${focus ? `<div class="pair"><button type="button" data-focus="-1">Focus near</button><button type="button" data-focus="1">Focus far</button></div>` : ""}
    ${iris ? `<div class="pair"><button type="button" data-iris="-1">Iris close</button><button type="button" data-iris="1">Iris open</button></div>` : ""}
    <h2 style="padding:14px 14px 0">Day or night</h2>
    <div class="daynight" id="daynight">
      <button type="button" data-dn="day">Day</button>
      <button type="button" data-dn="night">Night</button>
      <button type="button" data-dn="auto">Auto</button>
    </div>
    <p class="help" id="daynight-msg"></p>
    <h2 style="padding:14px 14px 0">Presets</h2>
    <div class="presets" id="presets"><span class="help">Loading saved views…</span></div>
    <form id="save-preset" class="row" style="padding:10px 12px">
      <input type="number" name="slot" min="1" max="300" value="1" style="width:84px" aria-label="Preset number">
      <input type="text" name="name" placeholder="Name, e.g. Gate" aria-label="Preset name">
      <button class="btn" type="submit">Save view</button>
    </form>
    <details class="shortcuts"><summary>Keyboard</summary>
      <p>Arrows move. + and − zoom. [ and ] focus. , and . iris. 1–8 go to a preset. S snapshot. F full screen. Esc leaves full screen, then goes back. Win+K mirrors this PC to a Miracast TV.</p>
    </details>`;
}

function bindDayNight(cam) {
  if (!cam) return;
  const paint = (mode) => document.querySelectorAll("[data-dn]").forEach((btn) => btn.classList.toggle("on", btn.dataset.dn === mode));
  api(`/api/cameras/${cam.id}/daynight`).then((data) => paint(data.mode)).catch((err) => {
    const msg = document.getElementById("daynight-msg");
    if (msg) msg.textContent = err.message;
  });
  document.querySelectorAll("[data-dn]").forEach((btn) => btn.addEventListener("click", () => {
    api(`/api/cameras/${cam.id}/daynight`, { method: "PUT", body: { mode: btn.dataset.dn } }).then((data) => paint(data.mode || btn.dataset.dn)).catch((err) => toast(err.message));
  }));
}

function bindSingle() {
  const c = currentCam();
  bindDayNight(c);
  const video = document.getElementById("stage-video");
  if (c && video) state.players.push(startPlayer(video, c, state.profile, state.profile !== "sub"));
  const sub = document.getElementById("use-sub");
  if (sub) sub.addEventListener("change", () => {
    const prev = state.profile;
    state.profile = sub.checked ? "sub" : "main";
    releaseProfile(c.id, prev);
    stopPlayers();
    const badge = video.parentElement.querySelector(".badge-text");
    if (badge) badge.textContent = state.profile === "sub" ? "Sub stream" : "Main stream";
    state.players.push(startPlayer(video, c, state.profile, state.profile !== "sub"));
  });
  document.getElementById("fs-one")?.addEventListener("click", () => c && openFullscreen(c));
  document.getElementById("send-one")?.addEventListener("click", (e) => c && openSendMenu(e.currentTarget, c));
  document.getElementById("cast-one")?.addEventListener("click", () => c && castCamera(c));
  video?.addEventListener("dblclick", () => c && openFullscreen(c));
  document.getElementById("shot")?.addEventListener("click", () => takeSnapshot(c));
  document.getElementById("rec")?.addEventListener("click", () => toggleRec(c));
  if (!c || knownFalse(c.ptz)) return;
  const joy = document.getElementById("joy");
  const knob = document.getElementById("knob");
  joy.addEventListener("pointerdown", (e) => {
    pointerJoy = true;
    joy.setPointerCapture(e.pointerId);
    moveJoy(e);
  });
  joy.addEventListener("pointermove", (e) => { if (pointerJoy) moveJoy(e); });
  const endJoy = () => {
    if (!pointerJoy) return;
    pointerJoy = false;
    axis.x = 0; axis.y = 0;
    knob.style.transform = "translate(-50%, -50%)";
    poke();
  };
  joy.addEventListener("pointerup", endJoy);
  joy.addEventListener("pointercancel", endJoy);
  function moveJoy(e) {
    const r = joy.getBoundingClientRect();
    const cx = r.left + r.width / 2;
    const cy = r.top + r.height / 2;
    const dx = e.clientX - cx;
    const dy = e.clientY - cy;
    const radius = r.width / 2 - 28;
    const dist = Math.hypot(dx, dy) || 1;
    const mag = Math.min(1, dist / radius);
    axis.x = (dx / dist) * mag;
    axis.y = (-dy / dist) * mag;
    const k = Math.min(dist, radius);
    knob.style.transform = `translate(calc(-50% + ${(dx / dist) * k}px), calc(-50% + ${(dy / dist) * k}px))`;
    poke();
  }
  app.querySelectorAll("[data-dir]").forEach((b) => holdButton(b, () => {
    const d = b.dataset.dir;
    axis.x = d === "left" ? -1 : d === "right" ? 1 : 0;
    axis.y = d === "up" ? 1 : d === "down" ? -1 : 0;
  }, () => { axis.x = 0; axis.y = 0; }));
  app.querySelectorAll("[data-zoom]").forEach((b) => holdButton(b, () => { axis.zoom = Number(b.dataset.zoom); }, () => { axis.zoom = 0; }));
  app.querySelectorAll("[data-focus]").forEach((b) => holdButton(b, () => { axis.focus = Number(b.dataset.focus); }, () => { axis.focus = 0; }));
  app.querySelectorAll("[data-iris]").forEach((b) => holdButton(b, () => { axis.iris = Number(b.dataset.iris); }, () => { axis.iris = 0; }));
  document.getElementById("stop-move").addEventListener("click", () => { zeroAxes(); poke(); });
  const range = document.getElementById("speed");
  range.addEventListener("input", () => {
    state.speed = Number(range.value);
    localStorage.setItem("dalewood.speed", String(state.speed));
    const lab = document.getElementById("speed-read");
    if (lab) lab.textContent = String(speed());
  });
  document.getElementById("save-preset").addEventListener("submit", async (e) => {
    e.preventDefault();
    const fd = new FormData(e.target);
    const slot = Number(fd.get("slot") || 1);
    const name = String(fd.get("name") || "").trim() || `Preset ${slot}`;
    try {
      await api(`/api/cameras/${c.id}/presets/${slot}`, { method: "PUT", body: { name } });
      toast(`Saved “${name}” in slot ${slot}.`);
      loadPresets(c);
    } catch (err) { toast(err.message); }
  });
  loadPresets(c);
}

function holdButton(btn, down, up) {
  const start = (e) => { e.preventDefault(); down(); poke(); };
  const stop = (e) => { e.preventDefault(); up(); poke(); };
  btn.addEventListener("pointerdown", start);
  btn.addEventListener("pointerup", stop);
  btn.addEventListener("pointercancel", stop);
  btn.addEventListener("pointerleave", (e) => { if (e.buttons) stop(e); });
}

function zeroAxes() {
  axis.x = axis.y = axis.zoom = axis.focus = axis.iris = 0;
  pointerJoy = false;
  keys.clear();
}

function poke() {
  queueSend();
  const moving = axis.x || axis.y || axis.zoom || axis.focus || axis.iris;
  if (moving && !holdTimer) holdTimer = setInterval(queueSend, PTZ_KEEPALIVE_MS);
  if (moving && !holdLimit) {
    holdLimit = setTimeout(() => {
      holdLimit = null;
      zeroAxes();
      poke();
    }, PTZ_HOLD_MS);
  }
  if (!moving && holdTimer) { clearInterval(holdTimer); holdTimer = null; }
  if (!moving && holdLimit) { clearTimeout(holdLimit); holdLimit = null; }
}

function queueSend() {
  const cam = state.fsCam || currentCam();
  if (!cam || (state.view !== "single" && !state.fsCam)) return;
  const sp = speed();
  const cur = {
    pan: Math.round(axis.x * sp),
    tilt: Math.round(axis.y * sp),
    zoom: Math.round(axis.zoom * sp),
    focus: Math.round(axis.focus * sp),
    iris: Math.round(axis.iris * sp),
  };
  const prev = lastSent;
  lastSent = cur;
  sendChain = sendChain.then(async () => {
    try {
      if (cur.pan || cur.tilt || cur.zoom || prev.pan || prev.tilt || prev.zoom) {
        await api(`/api/cameras/${cam.id}/ptz`, { method: "POST", body: { pan: cur.pan, tilt: cur.tilt, zoom: cur.zoom } });
      }
      if ((cur.focus || prev.focus) && !knownFalse(cam.focus)) {
        await api(`/api/cameras/${cam.id}/focus`, { method: "POST", body: { value: cur.focus } });
      }
      if ((cur.iris || prev.iris) && !knownFalse(cam.iris)) {
        await api(`/api/cameras/${cam.id}/iris`, { method: "POST", body: { value: cur.iris } });
      }
    } catch (e) {
      if (e.message && !/not support/i.test(e.message)) toast(e.message);
    }
  }).catch(() => {});
}

async function loadPresets(c) {
  const box = document.getElementById("presets");
  if (!box) return;
  try {
    const list = await api(`/api/cameras/${c.id}/presets`);
    state.presets = list || [];
    if (!state.presets.length) {
      box.innerHTML = `<span class="help">No presets stored yet. Aim the camera, then save a view.</span>`;
      return;
    }
    box.innerHTML = state.presets.map((p) => `<button type="button" data-goto="${p.id}">${p.id}. ${esc(p.name)}</button>`).join("");
    box.querySelectorAll("[data-goto]").forEach((b) => b.addEventListener("click", async () => {
      try {
        await api(`/api/cameras/${c.id}/presets/${b.dataset.goto}/goto`, { method: "POST", body: {} });
        toast(`Going to preset ${b.dataset.goto}.`);
      } catch (e) { toast(e.message); }
    }));
  } catch (e) {
    box.innerHTML = `<span class="help">${esc(e.message)}</span>`;
  }
}

async function takeSnapshot(c) {
  try {
    const res = await fetch(`/api/cameras/${c.id}/snapshot?profile=${state.profile === "sub" ? "sub" : "main"}`);
    if (!res.ok) {
      let msg = "Could not take a snapshot.";
      try { msg = (await res.json()).error || msg; } catch { /* ignore */ }
      throw new Error(msg);
    }
    const blob = await res.blob();
    const a = document.createElement("a");
    a.href = URL.createObjectURL(blob);
    a.download = `${c.name}.jpg`;
    a.click();
    setTimeout(() => URL.revokeObjectURL(a.href), 2000);
    toast("Snapshot saved on this PC (snapshots folder) and downloaded.");
  } catch (e) { toast(e.message); }
}

async function toggleRec(c) {
  try {
    if (state.recordingId !== c.id) {
      await api(`/api/cameras/${c.id}/recording/start`, { method: "POST", body: { profile: state.profile === "sub" ? "sub" : "main" } });
      state.recordingId = c.id;
      toast("Recording. It stops by itself after 3 minutes, or press Stop recording.");
    } else {
      const info = await api(`/api/cameras/${c.id}/recording/stop`, { method: "POST", body: {} });
      state.recordingId = null;
      toast(`Recording saved (${info.seconds || 0}s) in the recordings folder.`);
    }
    const btn = document.getElementById("rec");
    if (btn) {
      const on = state.recordingId === c.id;
      btn.textContent = on ? "Stop recording" : "Record";
      btn.classList.toggle("rec", on);
    }
  } catch (e) { toast(e.message); }
}

function settingsHTML() {
  const cams = state.cameras.map((c) => `<article class="card">
      <div><h3>${esc(c.name)}</h3><p>${esc(c.host)} · web ${c.httpPort} · RTSP ${c.rtspPort}${c.model ? " · " + esc(c.model) : ""}</p></div>
      <div class="controls"><button class="btn-ghost" type="button" data-edit="${esc(c.id)}">Edit</button>
      <button class="btn-danger" type="button" data-del="${esc(c.id)}">Remove</button></div>
    </article>`).join("");
  const urls = (state.status && state.status.urls || []).map((u) => `<input readonly value="${esc(u)}" aria-label="Address for your phone">`).join("");
  const d = state.draft;
  const form = d ? cameraForm(d) : `<button class="btn" type="button" id="add">Add a camera</button>`;
  const found = state.discovery ? discoveryHTML() : "";
  return `<h2>Settings</h2>
    <p class="lede">Cameras are stored in a file on this PC. Passwords are not kept in the app itself.</p>
    <div class="cards">${cams || `<p class="empty">No cameras yet. Add one, or search the WiFi.</p>`}</div>
    <div class="controls" style="margin-bottom:14px">
      <button class="btn" type="button" id="find">${state.busyFind ? "Searching…" : "Find cameras"}</button>
    </div>
    ${found}
    ${form}
    <h2>On your phone</h2>
    <p class="note">${esc((state.status && state.status.phoneHelp) || "Join the same Wi-Fi and open the address below. If Windows calls the network Public, set it to Private, or allow this app through the firewall for Public networks.")}</p>
    <div class="urls">${urls || "<p>No network address found.</p>"}</div>
    <h2>Fire TV</h2>
    <p class="note">On the Fire TV Stick, open Dalewood Farm Cameras and choose Import from the house PC. Enter this code with the remote. Leave the app running on the stick, then use Send to TV on a camera. Cast (Chrome or Edge) sends one picture to a Chromecast or Google TV. Win+K mirrors this whole screen to a Miracast TV.</p>
    <p id="pair-code" style="font-size:2.4rem;letter-spacing:.3em;margin:8px 0;font-weight:700">------</p>
    <img id="pair-qr" alt="" width="180" height="180" style="background:#f3efe4;border-radius:12px;padding:8px">
    <p class="note" id="pair-apk"></p>
    <h2>App password</h2>
    <p class="note">Optional. Without it, anyone on your WiFi can open this page. Do not forward this port on the router.</p>
    <form id="pw">
      <label class="field"><span>Current password</span><input type="password" name="current" autocomplete="current-password"></label>
      <label class="field"><span>New password</span><input type="password" name="new" autocomplete="new-password" placeholder="Leave blank to remove it"></label>
      <button class="btn" type="submit">Save password</button>
    </form>`;
}

function cameraForm(d) {
  const title = d.id ? `Edit ${esc(d.name || "camera")}` : "New camera";
  return `<form id="cam-form">
    <h2>${title}</h2>
    <label class="field"><span>Name</span><input name="name" required value="${esc(d.name)}" placeholder="Yard Dome"></label>
    <label class="field"><span>IP address</span><input name="host" required value="${esc(d.host)}" placeholder="192.168.1.100" inputmode="decimal"></label>
    <label class="field"><span>Web port (ISAPI)</span><input name="httpPort" type="number" min="1" max="65535" value="${esc(d.httpPort || 80)}"></label>
    <label class="field"><span>RTSP port</span><input name="rtspPort" type="number" min="1" max="65535" value="${esc(d.rtspPort || 554)}"></label>
    <p class="note">${esc(PORT_HELP)}</p>
    <label class="field"><span>Username</span><input name="username" value="${esc(d.username || "admin")}"></label>
    <label class="field"><span>Password</span><input name="password" type="password" value="${esc(d.password || "")}" placeholder="${d.passwordSet ? "Saved on this PC — type only to change" : "Camera password"}" autocomplete="new-password"></label>
    <label class="field"><span>Channel</span><input name="channel" type="number" min="1" max="32" value="${esc(d.channel || 1)}"></label>
    <p class="note">Channel is 1 for a normal camera. Use 2, 3… only for a recorder.</p>
    <label class="field"><span>Note</span><input name="note" value="${esc(d.note || "")}" placeholder="Lower barn, over the wireless bridge"></label>
    <input type="hidden" name="rtspMainPath" value="${esc(d.rtspMainPath || "")}">
    <input type="hidden" name="rtspSubPath" value="${esc(d.rtspSubPath || "")}">
    <div class="controls">
      <button class="btn" type="submit">Save</button>
      <button class="btn-ghost" type="button" id="test">Test connection</button>
      <button class="btn-ghost" type="button" id="cancel-form">Cancel</button>
    </div>
    ${state.testMsg ? `<div class="result ${state.testBad ? "bad" : ""}">${esc(state.testMsg)}</div>` : ""}
  </form>`;
}

function discoveryHTML() {
  if (!state.discovery.length) {
    return `<div class="result">No cameras answered. Check they are on this WiFi. You can still type an IP, for example 192.168.1.100.</div>`;
  }
  return `<div class="found">${state.discovery.map((d, i) => `<article class="card">
      <div>
        <h3>${esc(d.model || "Hikvision camera")}</h3>
        <p>${esc(d.ip)} · web port ${d.httpPort || 80}${d.serial ? " · serial " + esc(d.serial) : ""}${d.name ? " · " + esc(d.name) : ""}</p>
        <p>${d.sdkPort ? `SDK port ${d.sdkPort} is for iVMS-4200, not this app. ` : ""}${d.source === "simulator" ? "Simulated on this PC." : "Found on the network."}</p>
      </div>
      <button class="btn" type="button" data-add="${i}">Add</button>
    </article>`).join("")}</div>`;
}

function bindSettings() {
  document.getElementById("find")?.addEventListener("click", async () => {
    state.busyFind = true;
    render();
    try {
      state.discovery = await api("/api/discover", { method: "POST", body: {} });
    } catch (e) {
      toast(e.message);
      state.discovery = [];
    }
    state.busyFind = false;
    render();
  });
  app.querySelectorAll("[data-edit]").forEach((b) => b.addEventListener("click", () => {
    const c = state.cameras.find((x) => x.id === b.dataset.edit);
    state.draft = { ...c, password: "" };
    state.testMsg = "";
    render();
  }));
  app.querySelectorAll("[data-del]").forEach((b) => b.addEventListener("click", async () => {
    const c = state.cameras.find((x) => x.id === b.dataset.del);
    if (!c || !confirm(`Remove ${c.name} from Dalewood Farm Cameras? The camera itself is not changed.`)) return;
    try {
      await api(`/api/cameras/${c.id}`, { method: "DELETE" });
      state.cameras = state.cameras.filter((x) => x.id !== c.id);
      toast(`${c.name} removed.`);
      render();
    } catch (e) { toast(e.message); }
  }));
  document.getElementById("add")?.addEventListener("click", () => {
    state.draft = { name: "", host: "", httpPort: 80, rtspPort: 554, username: "admin", password: "", channel: 1, note: "" };
    state.testMsg = "";
    render();
    app.querySelector("[name=name]")?.focus();
  });
  app.querySelectorAll("[data-add]").forEach((b) => b.addEventListener("click", () => addFound(Number(b.dataset.add))));
  const form = document.getElementById("cam-form");
  if (form) {
    form.addEventListener("submit", (e) => saveForm(e, false));
    document.getElementById("test").addEventListener("click", () => saveForm({ target: form, preventDefault() {} }, true));
    document.getElementById("cancel-form").addEventListener("click", () => { state.draft = null; state.testMsg = ""; render(); });
  }
  api("/api/tv/code").then((info) => {
    const el = document.getElementById("pair-code");
    if (el && info.code) el.textContent = info.code;
    const img = document.getElementById("pair-qr");
    if (img) img.src = "/api/tv/qr.png?t=" + Date.now();
    const apk = document.getElementById("pair-apk");
    const urls = (state.status && state.status.urls) || [];
    if (apk && urls[0]) apk.textContent = "To install the Fire TV app with the Downloader app, enter " + urls[0] + "/Dalewood-Farm-Cameras.apk";
  }).catch(() => {});
  document.getElementById("pw")?.addEventListener("submit", async (e) => {
    e.preventDefault();
    const fd = new FormData(e.target);
    try {
      await api("/api/password", { method: "PUT", body: { current: fd.get("current") || "", new: fd.get("new") || "" } });
      toast(fd.get("new") ? "Password saved." : "Password removed. Anyone on the WiFi can open the page.");
      e.target.reset();
    } catch (err) { toast(err.message); }
  });
}

function formPayload(form) {
  const fd = new FormData(form);
  const body = {
    name: String(fd.get("name") || "").trim(),
    host: String(fd.get("host") || "").trim(),
    httpPort: Number(fd.get("httpPort") || 80),
    rtspPort: Number(fd.get("rtspPort") || 554),
    username: String(fd.get("username") || "admin").trim(),
    channel: Number(fd.get("channel") || 1),
    note: String(fd.get("note") || "").trim(),
    rtspMainPath: String(fd.get("rtspMainPath") || ""),
    rtspSubPath: String(fd.get("rtspSubPath") || ""),
    model: state.draft && state.draft.model || "",
    serial: state.draft && state.draft.serial || "",
  };
  const password = String(fd.get("password") || "");
  if (password) body.password = password;
  if (state.draft && state.draft.id) body.id = state.draft.id;
  return body;
}

async function saveForm(e, testOnly) {
  e.preventDefault();
  const body = formPayload(e.target);
  state.draft = { ...(state.draft || {}), ...body, password: body.password || "" };
  try {
    if (testOnly) {
      const res = await api("/api/test-camera", { method: "POST", body });
      state.testMsg = res.message || "Connected.";
      state.testBad = false;
      if (state.draft) {
        state.draft.model = res.model || state.draft.model;
        state.draft.serial = res.serial || state.draft.serial;
        state.draft.ptz = res.ptz;
        state.draft.focus = res.focus;
        state.draft.iris = res.iris;
        state.draft.opticalZoom = res.opticalZoom;
        state.draft.maxPresets = res.maxPresets;
        if (res.suggestedName) state.draft.name = res.suggestedName;
      }
      render();
      return;
    }
    if (body.id) {
      const saved = await api(`/api/cameras/${body.id}`, { method: "PUT", body });
      state.cameras = state.cameras.map((c) => c.id === saved.id ? saved : c);
      toast(`${saved.name} saved.`);
    } else {
      const saved = await api("/api/cameras", { method: "POST", body });
      state.cameras.push(saved);
      toast(`${saved.name} added.`);
    }
    state.draft = null;
    state.testMsg = "";
    render();
  } catch (err) {
    state.testMsg = err.message;
    state.testBad = true;
    if (testOnly) render();
    else toast(err.message);
  }
}

async function addFound(i) {
  const d = state.discovery[i];
  if (!d) return;
  if (state.cameras.some((c) => c.host === d.ip && Number(c.httpPort) === Number(d.httpPort || 80))) {
    toast("That camera is already in the list.");
    return;
  }
  const body = {
    name: d.name || d.model || "Camera",
    host: d.ip,
    httpPort: d.httpPort || 80,
    rtspPort: 554,
    username: d.username || "admin",
    channel: 1,
    note: d.note || "",
    model: d.model || "",
    serial: d.serial || "",
  };
  if (d.password) body.password = d.password;
  try {
    const saved = await api("/api/cameras", { method: "POST", body });
    state.cameras.push(saved);
    if (!d.password) {
      state.draft = { ...saved, password: "" };
      toast(`${saved.name} added. Type its password, then Save.`);
    } else {
      toast(`${saved.name} added.`);
    }
    render();
  } catch (e) { toast(e.message); }
}

function startPlayer(video, cam, profile, preferWebRTC) {
  let stopped = false;
  let mseUntil = 0;
  const label = video.parentElement.querySelector(".state-label");
  const dot = video.parentElement.querySelector(".dot");
  const badge = video.parentElement.querySelector(".badge-text");
  const set = (text, kind) => {
    if (label) label.textContent = kind === "live" ? "" : text;
    if (dot) dot.className = "dot " + (kind || "wait");
    const liveName = profile === "sub" ? "Sub stream" : "Main stream";
    if (badge) badge.textContent = kind === "live" ? liveName : text;
  };
  const backoffMs = [2000, 4000, 8000, 15000];
  const loop = async () => {
    let attempt = 0;
    let played = false;
    while (!stopped) {
      attempt++;
      set(attempt === 1 && !played ? "Starting…" : "Reconnecting…", "wait");
      try {
        const info = await api(`/api/cameras/${cam.id}/stream`, { method: "POST", body: { profile } });
        if (stopped) return;
        const tryWeb = preferWebRTC && Date.now() > mseUntil;
        if (tryWeb) {
          try { await playWebRTC(video, info.name, () => stopped); }
          catch (e) {
            if (stopped) return;
            mseUntil = Date.now() + 60000;
            await playMSE(video, info.name, () => stopped);
          }
        } else {
          try { await playMSE(video, info.name, () => stopped); }
          catch (e) {
            if (stopped) return;
            await playWebRTC(video, info.name, () => stopped);
          }
        }
        if (stopped) return;
        played = true;
        attempt = 0;
        set("Reconnecting…", "wait");
        await sleep(backoffMs[0]);
      } catch (e) {
        if (stopped) return;
        const pause = e.retryAfter
          ? Math.min(Math.max(e.retryAfter, 15), 1800)
          : backoffMs[Math.min(Math.max(attempt - 1, 0), backoffMs.length - 1)] / 1000;
        set(e.retryAfter ? e.message : "Reconnecting…", "bad");
        await sleep(pause * 1000);
      }
    }
  };
  loop();
  const markLive = () => { if (video.videoWidth) set(profile === "sub" ? "Sub stream" : "Main stream", "live"); };
  video.addEventListener("playing", markLive);
  video.addEventListener("resize", markLive);
  return { stop() { stopped = true; cleanupVideo(video); } };
}

function cleanupVideo(video) {
  try { video.pause(); } catch { /* ignore */ }
  const src = video.srcObject;
  if (src && src.getTracks) src.getTracks().forEach((t) => t.stop());
  video.srcObject = null;
  if (video.dataset.blob) {
    URL.revokeObjectURL(video.dataset.blob);
    delete video.dataset.blob;
  }
  video.removeAttribute("src");
  video.load();
}

function wsURL(name) {
  const proto = location.protocol === "https:" ? "wss" : "ws";
  return `${proto}://${location.host}/rtc/api/ws?src=${encodeURIComponent(name)}`;
}

function codecList() {
  const all = ["avc1.640029", "avc1.64002A", "avc1.64001F", "avc1.4D401F", "avc1.4D0029", "avc1.42E01E", "hvc1.1.6.L153.B0", "hev1.1.6.L153.B0", "mp4a.40.2", "mp4a.40.5"];
  if (typeof MediaSource === "undefined") return all.join(",");
  return all.filter((c) => {
    const mime = c.startsWith("mp4a") || c === "flac" || c === "opus" ? `audio/mp4; codecs="${c}"` : `video/mp4; codecs="${c}"`;
    return MediaSource.isTypeSupported(mime);
  }).join(",") || all.join(",");
}

function playMSE(video, name, isStopped) {
  return new Promise((resolve, reject) => {
    let settled = false;
    const ws = new WebSocket(wsURL(name));
    ws.binaryType = "arraybuffer";
    let sb = null;
    let queue = [];
    let opened = false;
    const finish = (err) => {
      if (settled) return;
      settled = true;
      try { ws.close(); } catch { /* ignore */ }
      if (err && !opened) reject(err);
      else resolve();
    };
    ws.onopen = () => ws.send(JSON.stringify({ type: "mse", value: codecList() }));
    ws.onerror = () => finish(new Error("mse"));
    ws.onclose = () => finish(opened ? null : new Error("mse closed"));
    ws.onmessage = (ev) => {
      if (typeof ev.data === "string") {
        let msg = {};
        try { msg = JSON.parse(ev.data); } catch { return; }
        if (msg.type === "error") { finish(new Error(msg.value || "mse")); return; }
        if (msg.type !== "mse") return;
        const ms = new MediaSource();
        const url = URL.createObjectURL(ms);
        video.dataset.blob = url;
        video.src = url;
        ms.addEventListener("sourceopen", () => {
          try {
            sb = ms.addSourceBuffer(msg.value);
            sb.mode = "segments";
            sb.addEventListener("updateend", () => {
              trim(sb, video);
              pump();
              catchUp(video, sb);
              if (video.paused && bufferedAhead(video, sb) >= 0.8) video.play().catch(() => {});
            });
            opened = true;
            video.autoplay = false;
            try { video.pause(); } catch { /* ignore */ }
            pump();
          } catch (e) { finish(e); }
        }, { once: true });
        return;
      }
      queue.push(ev.data);
      pump();
    };
    function pump() {
      if (!sb || sb.updating || !queue.length) return;
      const chunk = queue.shift();
      try { sb.appendBuffer(chunk); }
      catch (e) {
        if (String(e).includes("Quota") && sb.buffered.length) {
          try { sb.remove(0, Math.max(0, (Number(video.currentTime) || 0) - 8)); } catch { /* ignore */ }
          queue.unshift(chunk);
          return;
        }
        finish(e);
      }
    }
    const timer = setInterval(() => { if (isStopped()) { clearInterval(timer); finish(null); } }, 250);
  });
}

function bufferedAhead(video, sb) {
  if (!sb || !sb.buffered.length) return 0;
  return sb.buffered.end(sb.buffered.length - 1) - (Number(video.currentTime) || 0);
}

function catchUp(video, sb) {
  if (!video || !sb || !sb.buffered.length || video.seeking) return;
  const start = sb.buffered.start(0);
  const end = sb.buffered.end(sb.buffered.length - 1);
  const gap = end - (Number(video.currentTime) || 0);
  if (gap > 4.5) {
    try { video.currentTime = Math.max(start, end - 1); } catch { /* ignore */ }
    video.playbackRate = 1;
    return;
  }
  video.playbackRate = gap > 1.6 ? 1.08 : 1;
}

function trim(sb, video) {
  if (!sb || sb.updating || !sb.buffered.length) return;
  const start = sb.buffered.start(0);
  const end = sb.buffered.end(sb.buffered.length - 1);
  const playhead = Math.min(end, Number(video && video.currentTime) || 0);
  const cutoff = Math.max(0, playhead - 12);
  if (cutoff > start + 4) {
    try { sb.remove(0, cutoff); } catch { /* ignore */ }
  }
}

function waitIce(pc, ms) {
  if (pc.iceGatheringState === "complete") return Promise.resolve();
  return new Promise((resolve) => {
    const t = setTimeout(resolve, ms);
    pc.addEventListener("icegatheringstatechange", () => {
      if (pc.iceGatheringState === "complete") { clearTimeout(t); resolve(); }
    });
  });
}

function playWebRTC(video, name, isStopped) {
  return new Promise((resolve, reject) => {
    const pc = new RTCPeerConnection({ iceServers: [] });
    let settled = false;
    let stopTimer = 0;
    let disconnectTimer = 0;
    let stallTimer = 0;
    let lastTime = 0;
    let lastFrames = 0;
    let lastBytes = 0;
    let lastAdvance = Date.now();
    const clearWatch = () => {
      if (stopTimer) { clearInterval(stopTimer); stopTimer = 0; }
      if (disconnectTimer) { clearTimeout(disconnectTimer); disconnectTimer = 0; }
      if (stallTimer) { clearInterval(stallTimer); stallTimer = 0; }
    };
    const dropPeer = () => {
      clearWatch();
      pc.oniceconnectionstatechange = null;
      pc.onconnectionstatechange = null;
      try { pc.close(); } catch { /* already closed */ }
      const src = video.srcObject;
      if (src && src.getTracks) src.getTracks().forEach((track) => { try { track.stop(); } catch { /* ignore */ } });
      if (video.srcObject === src) video.srcObject = null;
    };
    const fail = (e) => { if (settled) return; settled = true; dropPeer(); reject(e); };
    const end = () => { if (settled) return; settled = true; dropPeer(); resolve(); };
    const lost = () => {
      const ice = pc.iceConnectionState;
      const conn = pc.connectionState;
      return ice === "disconnected" || ice === "failed" || ice === "closed"
        || conn === "disconnected" || conn === "failed" || conn === "closed";
    };
    const onState = () => {
      if (settled) return;
      const ice = pc.iceConnectionState;
      const conn = pc.connectionState;
      if (ice === "failed" || ice === "closed" || conn === "failed" || conn === "closed") {
        end();
        return;
      }
      if (ice === "disconnected" || conn === "disconnected") {
        if (disconnectTimer) return;
        disconnectTimer = setTimeout(() => {
          disconnectTimer = 0;
          if (!settled && lost()) end();
        }, 4000);
        return;
      }
      if (disconnectTimer) { clearTimeout(disconnectTimer); disconnectTimer = 0; }
    };
    pc.addTransceiver("video", { direction: "recvonly" });
    pc.ontrack = (ev) => {
      video.srcObject = ev.streams[0];
      video.play().catch(() => {});
      lastAdvance = Date.now();
      lastTime = Number(video.currentTime) || 0;
    };
    pc.addEventListener("iceconnectionstatechange", onState);
    pc.addEventListener("connectionstatechange", onState);
    stallTimer = setInterval(async () => {
      if (settled || isStopped()) return;
      const current = Number(video.currentTime) || 0;
      let frames = lastFrames;
      let bytes = lastBytes;
      try {
        const stats = await pc.getStats();
        stats.forEach((row) => {
          if (row.type === "inbound-rtp" && (row.kind === "video" || row.mediaType === "video" || !row.kind)) {
            if (typeof row.framesDecoded === "number") frames = row.framesDecoded;
            if (typeof row.bytesReceived === "number") bytes = row.bytesReceived;
          }
        });
      } catch { /* stats are optional */ }
      if (settled) return;
      const advanced = current > lastTime + 0.05 || frames > lastFrames || bytes > lastBytes;
      if (advanced) {
        lastTime = current;
        lastFrames = frames;
        lastBytes = bytes;
        lastAdvance = Date.now();
        return;
      }
      if (Date.now() - lastAdvance >= 10000) end();
    }, 4000);
    (async () => {
      try {
        const offer = await pc.createOffer();
        await pc.setLocalDescription(offer);
        await waitIce(pc, 800);
        if (isStopped()) { end(); return; }
        const res = await fetch(`/rtc/api/webrtc?src=${encodeURIComponent(name)}`, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ type: "offer", sdp: pc.localDescription.sdp }),
        });
        if (!res.ok) { fail(new Error("webrtc " + res.status)); return; }
        const ct = res.headers.get("content-type") || "";
        let sdp = "";
        if (ct.includes("json")) {
          const ans = await res.json();
          sdp = ans.sdp || "";
        } else sdp = await res.text();
        if (!sdp) { fail(new Error("no answer")); return; }
        await pc.setRemoteDescription({ type: "answer", sdp });
        setTimeout(() => { if (!video.srcObject && !settled) fail(new Error("no track")); }, 4000);
      } catch (e) { fail(e); }
    })();
    stopTimer = setInterval(() => { if (isStopped()) end(); }, 250);
  });
}

function sleep(ms) { return new Promise((r) => setTimeout(r, ms)); }

document.addEventListener("keydown", (e) => {
  if (state.view !== "single") return;
  const tag = (e.target && e.target.tagName) || "";
  if (tag === "INPUT" || tag === "TEXTAREA") return;
  if (e.key === "Escape") {
    if (document.fullscreenElement) {
      document.exitFullscreen().catch(() => {});
      return;
    }
    if (state.view === "single") go("grid");
    return;
  }
  if ((e.key === "f" || e.key === "F") && !e.repeat) {
    const cam = state.fsCam || (state.view === "single" ? currentCam() : null);
    if (cam) {
      if (document.getElementById("fs-root")) closeFullscreen(true);
      else openFullscreen(cam);
    } else {
      const grid = document.getElementById("camera-grid");
      if (grid) {
        grid.classList.toggle("fill");
        ensurePageExit(grid.classList.contains("fill") ? grid : null);
      }
    }
    return;
  }
  if (e.key === "s" || e.key === "S") {
    if (!e.repeat) { const c = currentCam(); if (c) takeSnapshot(c); }
    return;
  }
  if (e.key >= "1" && e.key <= "8" && !e.repeat) {
    const c = currentCam();
    if (c) api(`/api/cameras/${c.id}/presets/${e.key}/goto`, { method: "POST", body: {} }).then(() => toast(`Going to preset ${e.key}.`)).catch((err) => toast(err.message));
    return;
  }
  const map = {
    ArrowLeft: "x-", ArrowRight: "x+", ArrowUp: "y+", ArrowDown: "y-",
    "+": "z+", "=": "z+", "-": "z-", "_": "z-",
    "[": "f-", "]": "f+",
    ",": "i-", ".": "i+",
  };
  if (!map[e.key]) return;
  e.preventDefault();
  if (e.repeat || keys.has(e.key)) return;
  keys.add(e.key);
  applyKeys();
});

document.addEventListener("keyup", (e) => {
  if (!keys.has(e.key)) return;
  keys.delete(e.key);
  applyKeys();
});

window.addEventListener("blur", () => { zeroAxes(); poke(); });

function applyKeys() {
  if (pointerJoy) return;
  let x = 0, y = 0, z = 0, f = 0, i = 0;
  if (keys.has("ArrowLeft")) x -= 1;
  if (keys.has("ArrowRight")) x += 1;
  if (keys.has("ArrowUp")) y += 1;
  if (keys.has("ArrowDown")) y -= 1;
  if (keys.has("+") || keys.has("=")) z += 1;
  if (keys.has("-") || keys.has("_")) z -= 1;
  if (keys.has("[")) f -= 1;
  if (keys.has("]")) f += 1;
  if (keys.has(",")) i -= 1;
  if (keys.has(".")) i += 1;
  axis.x = x; axis.y = y; axis.zoom = z; axis.focus = f; axis.iris = i;
  poke();
}

window.__onGCastApiAvailable = function (loaded) {
  if (!loaded || !window.cast || !cast.framework) return;
  try {
    cast.framework.CastContext.getInstance().setOptions({
      receiverApplicationId: chrome.cast.media.DEFAULT_MEDIA_RECEIVER_APP_ID,
      autoJoinPolicy: chrome.cast.AutoJoinPolicy.ORIGIN_SCOPED,
    });
  } catch (e) { /* Cast is optional. */ }
};

async function openFullscreen(cam) {
  closeFullscreen(false);
  state.fsCam = cam;
  const root = document.createElement("div");
  root.id = "fs-root";
  root.innerHTML = `
    <video muted playsinline autoplay disablepictureinpicture controlslist="nofullscreen"></video>
    <button class="fs-stay" type="button" id="fs-exit">Exit</button>
    <div class="fs-daynight">
      <button type="button" data-fsdn="day">Day</button>
      <button type="button" data-fsdn="night">Night</button>
      <button type="button" data-fsdn="auto">Auto</button>
    </div>
    <button class="fs-edge" type="button" id="fs-edge" aria-label="Back"></button>
    <div id="fs-overlay">
      <div>
        <div class="fs-title">${esc(cam.name)} · main stream</div>
        <div class="controls">
          <button class="btn-ghost" type="button" id="fs-send">Send to TV</button>
        </div>
      </div>
      <div class="fs-mini">
        <div class="joy" id="fs-joy"><div class="knob" id="fs-knob"></div></div>
        <div class="rocker">
          <button type="button" data-zoom="-1">Zoom −</button>
          <button type="button" data-zoom="1">Zoom +</button>
        </div>
        <div class="presets" id="fs-presets"></div>
      </div>
    </div>`;
  document.body.appendChild(root);
  const video = root.querySelector("video");
  fsHandle = startPlayer(video, cam, "main", true);
  state.players.push(fsHandle);
  const show = () => {
    root.classList.remove("quiet");
    clearTimeout(root._t);
    root._t = setTimeout(() => root.classList.add("quiet"), 3500);
  };
  root.addEventListener("pointermove", show);
  root.addEventListener("pointerdown", show);
  show();
  root.querySelector("#fs-exit").addEventListener("click", () => closeFullscreen(true));
  root.querySelectorAll("[data-fsdn]").forEach((btn) => btn.addEventListener("click", () => {
    api(`/api/cameras/${cam.id}/daynight`, { method: "PUT", body: { mode: btn.dataset.fsdn } }).then((data) => {
      root.querySelectorAll("[data-fsdn]").forEach((b) => b.classList.toggle("on", b.dataset.fsdn === (data.mode || btn.dataset.fsdn)));
    }).catch((err) => toast(err.message));
  }));
  api(`/api/cameras/${cam.id}/daynight`).then((data) => {
    root.querySelectorAll("[data-fsdn]").forEach((b) => b.classList.toggle("on", b.dataset.fsdn === data.mode));
  }).catch(() => {});
  root.querySelector("#fs-edge").addEventListener("click", () => closeFullscreen(true));
  root.querySelector("#fs-send").addEventListener("click", (e) => openSendMenu(e.currentTarget, cam));
  const joy = root.querySelector("#fs-joy");
  const knob = root.querySelector("#fs-knob");
  const place = (e) => {
    const r = joy.getBoundingClientRect();
    const dx = e.clientX - (r.left + r.width / 2);
    const dy = e.clientY - (r.top + r.height / 2);
    const dist = Math.hypot(dx, dy) || 1;
    const radius = r.width / 2 - 24;
    const mag = Math.min(1, dist / radius);
    axis.x = (dx / dist) * mag;
    axis.y = (-dy / dist) * mag;
    const k = Math.min(dist, radius);
    knob.style.transform = `translate(calc(-50% + ${(dx / dist) * k}px), calc(-50% + ${(dy / dist) * k}px))`;
    poke();
  };
  joy.addEventListener("pointerdown", (e) => { pointerJoy = true; joy.setPointerCapture(e.pointerId); place(e); });
  joy.addEventListener("pointermove", (e) => { if (pointerJoy) place(e); });
  const end = () => { if (!pointerJoy) return; pointerJoy = false; axis.x = 0; axis.y = 0; knob.style.transform = "translate(-50%, -50%)"; poke(); };
  joy.addEventListener("pointerup", end);
  joy.addEventListener("pointercancel", end);
  root.querySelectorAll("[data-zoom]").forEach((b) => holdButton(b, () => { axis.zoom = Number(b.dataset.zoom); }, () => { axis.zoom = 0; }));
  video.addEventListener("dblclick", () => closeFullscreen(true));
  let lastFsTap = 0;
  video.addEventListener("pointerup", () => {
    const now = Date.now();
    if (now - lastFsTap < 400) { lastFsTap = 0; closeFullscreen(true); }
    else lastFsTap = now;
  });
  api(`/api/cameras/${cam.id}/presets`).then((list) => {
    const box = root.querySelector("#fs-presets");
    if (!box) return;
    box.innerHTML = (list || []).slice(0, 8).map((p) => `<button type="button" data-goto="${p.id}">${p.id}. ${esc(p.name)}</button>`).join("");
    box.querySelectorAll("[data-goto]").forEach((b) => b.addEventListener("click", () => {
      api(`/api/cameras/${cam.id}/presets/${b.dataset.goto}/goto`, { method: "POST", body: {} }).then(() => toast(`Going to preset ${b.dataset.goto}.`)).catch((err) => toast(err.message));
    }));
  }).catch(() => {});
}

function ensurePageExit(host) {
  document.querySelectorAll("[data-page-exit]").forEach((node) => node.remove());
  if (!host) return;
  const btn = document.createElement("button");
  btn.type = "button";
  btn.dataset.pageExit = "1";
  btn.textContent = "Exit";
  btn.className = "fs-stay";
  btn.addEventListener("click", () => {
    host.classList.remove("fill");
    btn.remove();
  });
  host.appendChild(btn);
}

function closeFullscreen(exitApi) {
  const root = document.getElementById("fs-root");
  const cam = state.fsCam;
  state.fsCam = null;
  zeroAxes();
  poke();
  if (fsHandle) {
    fsHandle.stop();
    state.players = state.players.filter((p) => p !== fsHandle);
    fsHandle = null;
  }
  if (root) root.remove();
  if (cam && !(state.view === "single" && state.currentId === cam.id && state.profile !== "sub")) {
    releaseProfile(cam.id, "main");
  }
  if (exitApi && document.fullscreenElement) document.exitFullscreen().catch(() => {});
}

document.addEventListener("fullscreenchange", () => {
  const host = document.fullscreenElement;
  if (host && !host.querySelector("[data-real-exit]")) {
    const btn = document.createElement("button");
    btn.type = "button";
    btn.dataset.realExit = "1";
    btn.textContent = "Exit";
    btn.className = "fs-stay";
    btn.addEventListener("click", (event) => {
      event.preventDefault();
      event.stopPropagation();
      document.exitFullscreen().catch(() => {});
      closeFullscreen(false);
    });
    host.appendChild(btn);
  }
  if (!host && document.getElementById("fs-root")) closeFullscreen(false);
});

let camEdge = null;
let camHold = 0;
window.addEventListener("pointerdown", (event) => {
  const expanded = document.getElementById("fs-root") || document.querySelector(".grid.fill") || document.fullscreenElement;
  if (event.clientX <= 72) camEdge = { x: event.clientX, y: event.clientY };
  if (!expanded) return;
  if (event.target.closest && event.target.closest("button, input, textarea")) return;
  const origin = { x: event.clientX, y: event.clientY };
  clearTimeout(camHold);
  camHold = setTimeout(() => {
    document.querySelectorAll(".grid.fill").forEach((node) => node.classList.remove("fill"));
    document.querySelectorAll("[data-page-exit]").forEach((node) => node.remove());
    if (document.getElementById("fs-root")) closeFullscreen(true);
    if (document.fullscreenElement) document.exitFullscreen().catch(() => {});
  }, 700);
  const cancel = (ev) => {
    if (Math.hypot(ev.clientX - origin.x, ev.clientY - origin.y) > 14) clearTimeout(camHold);
  };
  window.addEventListener("pointermove", cancel, true);
  window.addEventListener("pointerup", () => {
    clearTimeout(camHold);
    window.removeEventListener("pointermove", cancel, true);
  }, { once: true, capture: true });
}, true);
window.addEventListener("pointerup", () => { camEdge = null; }, true);
window.addEventListener("pointermove", (event) => {
  if (!camEdge) return;
  if (event.clientX - camEdge.x > 56 && Math.abs(event.clientY - camEdge.y) < 90) {
    camEdge = null;
    document.querySelectorAll(".grid.fill").forEach((node) => node.classList.remove("fill"));
    document.querySelectorAll("[data-page-exit]").forEach((node) => node.remove());
    if (document.getElementById("fs-root")) closeFullscreen(true);
    if (document.fullscreenElement) document.exitFullscreen().catch(() => {});
  }
}, true);

async function openSendMenu(anchor, cam) {
  document.querySelectorAll(".send-menu").forEach((el) => el.remove());
  const menu = document.createElement("div");
  menu.className = "send-menu";
  let tvs = [];
  try { tvs = await api("/api/tv/devices"); }
  catch (e) { toast(e.message); return; }
  const online = (tvs || []).filter((t) => t.online);
  if (!online.length) {
    menu.innerHTML = `<p class="help">No Fire TV is connected. Open Dalewood Farm Cameras on the stick and leave it running. It stays linked to this PC.</p>`;
  } else {
    online.forEach((tv) => {
      menu.insertAdjacentHTML("beforeend", `<button type="button" data-tv="${esc(tv.id)}" data-act="open">${esc(tv.name)} — this camera</button>`);
      menu.insertAdjacentHTML("beforeend", `<button type="button" data-tv="${esc(tv.id)}" data-act="grid">${esc(tv.name)} — all cameras</button>`);
    });
  }
  menu.insertAdjacentHTML("beforeend", `<p class="help">Chrome and Edge can Cast one picture. Win+K mirrors the whole screen.</p>`);
  document.body.appendChild(menu);
  const rect = anchor.getBoundingClientRect();
  menu.style.position = "fixed";
  menu.style.left = Math.max(8, Math.min(rect.left, window.innerWidth - 260)) + "px";
  menu.style.top = Math.min(rect.bottom + 6, window.innerHeight - 180) + "px";
  menu.querySelectorAll("button").forEach((btn) => btn.addEventListener("click", async () => {
    try {
      const res = await api("/api/tv/command", { method: "POST", body: { tvId: btn.dataset.tv, action: btn.dataset.act, cameraId: cam.id } });
      toast(btn.dataset.act === "grid" ? `Showing all cameras on ${res.name}.` : `Opening ${cam.name} on ${res.name}.`);
    } catch (err) { toast(err.message); }
    menu.remove();
  }));
  setTimeout(() => {
    const closer = (ev) => {
      if (!menu.contains(ev.target)) { menu.remove(); document.removeEventListener("pointerdown", closer); }
    };
    document.addEventListener("pointerdown", closer);
  }, 0);
}

async function castCamera(cam) {
  if (!window.chrome || !chrome.cast || !window.cast || !cast.framework) {
    toast("Cast works in Chrome and Edge. On other browsers, press Win+K to mirror this screen to a Miracast TV.");
    return;
  }
  try {
    const link = await api("/api/cast-link", { method: "POST", body: { cameraId: cam.id, profile: "main" } });
    const ctx = cast.framework.CastContext.getInstance();
    let session = ctx.getCurrentSession();
    if (!session) session = await ctx.requestSession();
    const media = new chrome.cast.media.MediaInfo(link.url, "application/vnd.apple.mpegurl");
    media.streamType = chrome.cast.media.StreamType.LIVE;
    media.metadata = new chrome.cast.media.GenericMediaMetadata();
    media.metadata.title = link.title || cam.name;
    session.loadMedia(new chrome.cast.media.LoadRequest(media)).then(
      () => toast(`Casting ${cam.name}.`),
      (err) => toast("Cast did not start. " + (err && err.description ? err.description : "Press Win+K to mirror the screen instead."))
    );
  } catch (e) {
    toast(e.message || "Cast did not start. Press Win+K to mirror this screen.");
  }
}

boot();
