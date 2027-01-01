/* Dalewood Home Tab. Every control is a button, a link, or a slider, so a mouse works as well as the touch screen. */
(function () {
  const denyFullscreen = function () {
    return Promise.reject(new DOMException("Fullscreen is turned off on this screen.", "NotAllowedError"));
  };
  if (Element.prototype.requestFullscreen) Element.prototype.requestFullscreen = denyFullscreen;
  if (Element.prototype.webkitRequestFullscreen) Element.prototype.webkitRequestFullscreen = function () {};
  if (window.HTMLVideoElement && HTMLVideoElement.prototype.webkitEnterFullscreen) {
    HTMLVideoElement.prototype.webkitEnterFullscreen = function () {};
  }

  const ROUTES = ["home", "weather", "cameras", "spotify", "eufy", "birds", "settings", "setup", "bluetooth", "screensaver"];
  const STABLE = new Set(["home", "settings", "setup", "bluetooth", "cameras", "spotify", "eufy", "birds"]);
  const CAM_IMG = ["/assets/yard.jpg", "/assets/barn.jpg", "/assets/cattle.jpg"];

  const ICONS = {
    home: '<path d="M4 11.5 12 5l8 6.5"/><path d="M7 10.5V19h10v-8.5"/>',
    cloud: '<path d="M7 16h10a3.5 3.5 0 0 0 .4-7A5 5 0 0 0 8 8.2 3.8 3.8 0 0 0 7 16z"/>',
    rain: '<path d="M7 15h10a3.5 3.5 0 0 0 .3-7A5 5 0 0 0 7.7 7 4 4 0 0 0 7 15z"/><path d="M8 19l-.7 2M12 19l-.7 2M16 19l-.7 2"/>',
    sun: '<circle cx="12" cy="12" r="4"/><path d="M12 2.5v2.2M12 19.3v2.2M2.5 12h2.2M19.3 12h2.2M5.1 5.1l1.6 1.6M17.3 17.3l1.6 1.6M5.1 18.9l1.6-1.6M17.3 6.7l1.6-1.6"/>',
    snow: '<path d="M12 3v18M5 7.5l14 9M19 7.5 5 16.5"/>',
    bird: '<path d="M4 16c3.2 1.4 7.4 1 10-1.6 1.5-1.6 1.7-3.8 1.2-5.6l3.3-1.2-2.8-1.1C14.8 5 13.4 4.3 12 4.5"/><path d="M4 16c1.4-4 4.2-6.8 7.4-7.8"/>',
    bell: '<path d="M6 16V11a6 6 0 0 1 12 0v5l1.4 2H4.6z"/><path d="M10 20a2 2 0 0 0 4 0"/>',
    camera: '<rect x="3" y="7" width="12" height="10" rx="2"/><path d="m15 11 6-3v8l-6-3z"/>',
    shield: '<path d="M12 3 5 6v6c0 4 3 6.8 7 8 4-1.2 7-4 7-8V6z"/>',
    spotify: '<circle cx="12" cy="12" r="9"/><path d="M7.2 9.6c3.2-.9 6.6-.6 9.2.9M7.6 12.6c2.6-.7 5.4-.5 7.6.8M8.2 15.4c2-.5 4.2-.3 6 .6"/>',
    settings: '<circle cx="12" cy="12" r="3"/><path d="M12 3v2.2M12 18.8V21M3 12h2.2M18.8 12H21M5.4 5.4l1.6 1.6M17 17l1.6 1.6M18.6 5.4 17 7M7 17l-1.6 1.6"/>',
    drop: '<path d="M12 3s6 6.4 6 10.5a6 6 0 0 1-12 0C6 9.4 12 3 12 3z"/>',
    gauge: '<path d="M5 16a7 7 0 1 1 14 0"/><path d="m12 16 3.5-4"/>',
    thermo: '<path d="M10 14V5a2 2 0 1 1 4 0v9a3.5 3.5 0 1 1-4 0z"/>',
    chev: '<path d="m14 6-6 6 6 6"/>',
    up: '<path d="m6 14 6-6 6 6"/>',
    down: '<path d="m6 10 6 6 6-6"/>',
    left: '<path d="m14 6-6 6 6 6"/>',
    right: '<path d="m10 6 6 6-6 6"/>',
    prev: '<path d="M18 6v12L9 12z" fill="currentColor" stroke="none"/><path d="M7 6v12" />',
    next: '<path d="M6 6v12l9-6z" fill="currentColor" stroke="none"/><path d="M17 6v12"/>',
    pause: '<path d="M7 5h3.2v14H7zM13.8 5H17v14h-3.2z" fill="currentColor" stroke="none"/>',
    play: '<path d="M8 5v14l11-7z" fill="currentColor" stroke="none"/>',
    speaker: '<path d="M4 10h3.2L11 6.5v11L7.2 14H4z"/><path d="M15 9.5a3.5 3.5 0 0 1 0 5"/>',
    keyboard: '<rect x="3" y="6" width="18" height="12" rx="2"/><path d="M7 10h.01M11 10h.01M15 10h.01M7 14h10"/>',
  };

  const state = {
    demo: false,
    route: "home",
    built: "",
    config: null,
    weather: null,
    birds: null,
    radar: null,
    graph: null,
    graphRange: "24h",
    graphMetric: "",
    radarOpen: false,
    radarPick: "",
    radarRange: 5,
    radarZoom: 0,
    radarMapOffline: false,
    birdyFrame: false,
    birdQuery: "",
    birdSearch: null,
    birdPhoto: null,
    spotify: null,
    photos: [],
    photoIndex: 0,
    cameras: [],
    camIndex: 0,
    grid: false,
    camQuality: "hd",
    camQualityReady: false,
    health: null,
    system: null,
    frame: null,
    pointerDown: false,
    players: [],
    setupStep: 0,
    screenOff: false,
    returnRoute: "",
    externalReturn: "",
    swallowUntil: 0,
    msPerMinute: 60000,
  };
  window.Dalewood = state;

  const view = document.getElementById("view");
  const saver = document.getElementById("saver");
  const panel = document.getElementById("panel");
  const scrim = document.getElementById("scrim");
  const handle = document.getElementById("handle");
  const stage = document.getElementById("stage");

  function esc(value) {
    return String(value ?? "").replace(/[&<>"']/g, (ch) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[ch]));
  }
  function nice(value, digits) {
    if (value == null || value === "" || Number.isNaN(Number(value))) return "—";
    const num = Number(value);
    if (digits == null) return Number.isInteger(num) ? String(num) : String(Math.round(num * 10) / 10);
    return num.toFixed(digits);
  }
  function icon(name, size) {
    return `<svg class="ic" width="${size || 28}" height="${size || 28}" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round">${ICONS[name] || ""}</svg>`;
  }
  function qs() {
    return state.demo ? "?demo=1" : "";
  }

  function featureOn(name) {
    const features = state.config && state.config.features;
    return !!(features && features[name]);
  }

  async function api(path, options) {
    const opts = options || {};
    const res = await fetch(path, {
      method: opts.method || "GET",
      headers: opts.body ? { "Content-Type": "application/json" } : undefined,
      body: opts.body ? JSON.stringify(opts.body) : undefined,
    });
    const data = await res.json().catch(() => ({}));
    if (!res.ok) throw new Error(data.error || "That did not work.");
    return data;
  }

  function toast(message) {
    const el = document.getElementById("toast");
    el.hidden = false;
    el.textContent = message;
    clearTimeout(toast._t);
    toast._t = setTimeout(() => { el.hidden = true; }, 3200);
  }

  function nowParts() {
    if (state.demo) return { time: "15:04", weekday: "Saturday", day: "12 December", long: "Saturday 12 December" };
    const zone = (state.config && state.config.timezone) || "Europe/London";
    const date = new Date();
    const time = new Intl.DateTimeFormat("en-GB", { hour: "2-digit", minute: "2-digit", hourCycle: "h23", timeZone: zone }).format(date);
    const weekday = new Intl.DateTimeFormat("en-GB", { weekday: "long", timeZone: zone }).format(date);
    const day = new Intl.DateTimeFormat("en-GB", { day: "numeric", month: "long", timeZone: zone }).format(date);
    return { time, weekday, day, long: weekday + " " + day };
  }

  function currentRoute() {
    const hash = (location.hash || "#home").slice(1).split("?")[0];
    let route = ROUTES.includes(hash) ? hash : "home";
    if ((route === "spotify" && !featureOn("spotify")) || (route === "eufy" && !featureOn("eufy"))) {
      route = "home";
      if (location.hash !== "#home") history.replaceState(null, "", location.pathname + location.search + "#home");
    }
    return route;
  }

  const PREVIEW_MS = 30000;
  const PREVIEW_STALE_MS = 25000;
  const PREVIEW_STAGGER_MS = 400;
  const BIRD_MS = 50000;
  const REFRESH_MS = 60000;
  const RADAR_MS = 20000;
  const SAVER_MS = 180000;
  const TILE_SIZE = 256;
  const MAP_MIN_ZOOM = 7;
  const MAP_MAX_ZOOM = 12;
  let previewTimers = [];
  let slideTimer = 0;
  let idleSince = Date.now();
  let timeoutPeriod = "";
  const radarTileImages = {};

  function viewportSize() {
    // Android tablets often report a layout viewport that is taller than the
    // visible area once the browser chrome is showing. visualViewport matches
    // what is actually on screen. The 1920x1200 Pi keeps innerWidth/innerHeight.
    if (window.innerWidth >= 1920 && window.innerHeight >= 1200) {
      return { width: window.innerWidth, height: window.innerHeight };
    }
    const view = window.visualViewport;
    if (view && view.width && view.height) {
      // visualViewport can lag behind a rotation or Playwright resize. Never
      // trust a visual size that is larger than the layout viewport.
      return {
        width: Math.round(Math.min(window.innerWidth, view.width)),
        height: Math.round(Math.min(window.innerHeight, view.height)),
      };
    }
    return { width: window.innerWidth, height: window.innerHeight };
  }

  function usePiStage() {
    // The Pi panel is 1920x1200 and must stay on that canvas at zoom 1.
    // Laptops that already used the canvas keep it. Landscape tablets smaller
    // than the Pi scale the same 1920x1200 layout so Home still shows Weather,
    // all three cameras and Flight Radar. Phones keep the compact layout.
    const size = viewportSize();
    if (size.width >= 1920 && size.height >= 1200) return true;
    if (size.width >= 1366 && size.height >= 768) return true;
    if (size.width > size.height && size.width >= 800 && size.height >= 480) return true;
    return false;
  }

  function fit() {
    const root = document.documentElement;
    const size = viewportSize();
    if (!usePiStage()) {
      root.classList.add("compact");
      root.classList.toggle("phone", size.width < 700 || (size.height < 520 && size.width < 960));
      root.classList.toggle("tablet", !root.classList.contains("phone"));
      stage.style.zoom = "1";
      stage.style.transform = "none";
      stage.style.width = "100%";
      stage.style.height = "100%";
      stage.style.left = "0px";
      stage.style.top = "0px";
      refreshScrollHelp();
      return;
    }
    root.classList.remove("compact", "phone", "tablet");
    stage.style.width = "1920px";
    stage.style.height = "1200px";
    // zoom, not transform: a scaled stage blocks touch scrolling in Chromium.
    const scale = Math.min(size.width / 1920, size.height / 1200);
    stage.style.zoom = String(scale);
    stage.style.transform = "none";
    refreshScrollHelp();
    const width = 1920 * scale;
    const height = 1200 * scale;
    stage.style.left = Math.max(0, (size.width - width) / 2) + "px";
    stage.style.top = Math.max(0, (size.height - height) / 2) + "px";
  }

  let hideTimer = 0;
  function armCursor() {
    const seconds = (state.config && state.config.display && state.config.display.cursorHideSeconds) || 4;
    clearTimeout(hideTimer);
    document.documentElement.classList.remove("cursor-hidden");
    hideTimer = setTimeout(() => document.documentElement.classList.add("cursor-hidden"), seconds * 1000);
  }

  const AWAKE_SECTIONS = ["home", "weather", "cameras", "spotify", "eufy", "birds", "settings"];
  let saverTimer = 0;
  let offTimer = 0;
  let enteringSaver = false;

  function minutesOf(value, fallback) {
    if (value === undefined || value === null || value === "") return fallback;
    const number = Number(value);
    return Number.isFinite(number) ? Math.max(0, number) : fallback;
  }

  function localClock() {
    const zone = (state.config && state.config.timezone) || "Europe/London";
    const parts = new Intl.DateTimeFormat("en-GB", { hour: "2-digit", minute: "2-digit", hourCycle: "h23", timeZone: zone }).formatToParts(new Date());
    const hour = Number((parts.find((part) => part.type === "hour") || {}).value || 0);
    const minute = Number((parts.find((part) => part.type === "minute") || {}).value || 0);
    return { hour, minute };
  }

  function clockMinutes(text, fallback) {
    const raw = String(text || fallback || "00:00");
    const bits = raw.split(":");
    const hour = Number(bits[0]);
    const minute = Number(bits[1] || 0);
    if (!Number.isFinite(hour) || !Number.isFinite(minute)) return 0;
    return hour * 60 + minute;
  }

  function isDayTimeoutWindow(hour, minute) {
    const display = (state.config && state.config.display) || {};
    const current = Number(hour) * 60 + Number(minute || 0);
    const begin = clockMinutes(display.dayTimeoutFrom, "10:00");
    const finish = clockMinutes(display.dayTimeoutUntil, "21:00");
    if (begin === finish) return true;
    if (begin < finish) return current >= begin && current < finish;
    return current >= begin || current < finish;
  }

  function currentTimeoutPeriod() {
    const clock = localClock();
    return isDayTimeoutWindow(clock.hour, clock.minute) ? "day" : "night";
  }

  function currentScreenOffMinutes() {
    const display = (state.config && state.config.display) || {};
    if (display.screenOffDayMinutes == null && display.screenOffNightMinutes == null) {
      return minutesOf(display.screenOffMinutes, 10);
    }
    const day = minutesOf(display.screenOffDayMinutes, 30);
    const night = minutesOf(display.screenOffNightMinutes, 5);
    return currentTimeoutPeriod() === "day" ? day : night;
  }

  function slideSeconds() {
    const display = (state.config && state.config.display) || {};
    const value = Number(display.slideSeconds);
    if (!Number.isFinite(value) || value <= 0) return 180;
    return Math.max(15, Math.min(900, value));
  }

  function slideMs() {
    if (state.msPerSlide) return state.msPerSlide;
    return slideSeconds() * 1000;
  }

  function keepsScreenOn(route) {
    if (route === "setup") return true;
    if (route === "screensaver") return false;
    const map = (state.config && state.config.display && state.config.display.keepAwake) || {};
    if (Object.prototype.hasOwnProperty.call(map, route)) return !!map[route];
    return route === "cameras" || route === "eufy";
  }

  function asleep() {
    return state.screenOff || state.route === "screensaver";
  }

  function showBlank() {
    const blank = document.getElementById("powerblank");
    if (blank) blank.classList.add("on");
  }

  function hideBlank() {
    const blank = document.getElementById("powerblank");
    if (blank) blank.classList.remove("on");
  }

  function showSaver() {
    if (state.screenOff || keepsScreenOn(state.route) || state.route === "setup" || state.route === "screensaver") return;
    state.returnRoute = state.route || "home";
    if (location.hash !== "#screensaver") {
      enteringSaver = true;
      location.hash = "screensaver";
    }
  }

  let blankSyncTimer = 0;

  function blankScreen() {
    if (keepsScreenOn(state.route) || state.route === "setup") return;
    if (!state.returnRoute) state.returnRoute = state.route === "screensaver" ? "home" : (state.route || "home");
    state.screenOff = true;
    showBlank();
    if (!state.demo) fetch("/api/system/blank", { method: "POST" }).catch(() => {});
    armBlankSync();
  }

  function armBlankSync() {
    clearInterval(blankSyncTimer);
    blankSyncTimer = 0;
    if (!state.screenOff || state.demo) return;
    blankSyncTimer = setInterval(syncBlankFromServer, 1000);
  }

  function syncBlankFromServer() {
    if (!state.screenOff || state.demo) return;
    fetch("/api/health").then((res) => res.json()).then((data) => {
      if (state.screenOff && data && data.screenOff === false) wakeFromIdle();
    }).catch(() => {});
  }

  function resumeAfterWake() {
    refresh().then(() => {
      paintPanel();
      if (state.route === "home") {
        patchHome();
        if (!state.previewAt || Date.now() - state.previewAt >= PREVIEW_STALE_MS) refreshHomeStills();
      }
      if (state.route === "screensaver") patchSaver();
    }).catch(() => {});
  }

  function wakeFromIdle() {
    const wasOff = state.screenOff;
    const wasSaver = state.route === "screensaver";
    if (!wasOff && !wasSaver) return;
    state.screenOff = false;
    hideBlank();
    clearInterval(blankSyncTimer);
    blankSyncTimer = 0;
    clearTimeout(saverTimer);
    clearTimeout(offTimer);
    stopSlide();
    const external = state.externalReturn;
    state.externalReturn = "";
    if (!state.demo) fetch("/api/system/wake", { method: "POST" }).catch(() => {});
    if (external) {
      location.href = external;
      return;
    }
    const back = state.returnRoute || "home";
    state.returnRoute = "";
    if (wasSaver || location.hash === "#screensaver") {
      if (location.hash === "#" + back) applyRoute();
      else location.hash = back;
    }
    armIdle(true);
    if (wasOff) resumeAfterWake();
  }

  function armIdle(fromActivity) {
    clearTimeout(saverTimer);
    saverTimer = 0;
    if (fromActivity) idleSince = Date.now();
    if (fromActivity || state.screenOff || keepsScreenOn(state.route) || state.route === "setup") {
      clearTimeout(offTimer);
      offTimer = 0;
    }
    if (state.screenOff) return;
    if (keepsScreenOn(state.route) || state.route === "setup") return;
    const display = (state.config && state.config.display) || {};
    const saverMin = minutesOf(display.screensaverMinutes, 2);
    const offMin = currentScreenOffMinutes();
    const scale = state.msPerMinute || 60000;
    timeoutPeriod = currentTimeoutPeriod();
    if (state.route !== "screensaver" && saverMin > 0) saverTimer = setTimeout(showSaver, saverMin * scale);
    if (offMin > 0) {
      const elapsed = Date.now() - idleSince;
      const wait = Math.max(0, offMin * scale - elapsed);
      clearTimeout(offTimer);
      offTimer = setTimeout(blankScreen, wait);
    }
  }

  function watchTimeoutPeriod() {
    if (state.screenOff || keepsScreenOn(state.route) || state.route === "setup") return;
    const period = currentTimeoutPeriod();
    if (period !== timeoutPeriod) armIdle(false);
  }

  function noteActivity(event) {
    if (event && event.pointerType === "touch" && event.type === "pointermove") return;
    if (asleep()) {
      if (event && event.type === "pointermove" && event.pointerType === "mouse" && (event.movementX || event.movementY)) {
        wakeFromIdle();
      }
      return;
    }
    if (event && event.type === "pointermove") {
      if (!event.movementX && !event.movementY && event.pointerType === "mouse") return;
      armCursor();
    }
    armIdle(true);
    if (event && event.type === "pointerdown" && !state.demo) {
      fetch("/api/system/wake", { method: "POST" }).catch(() => {});
    }
  }

  function wakeFromBlankEvent(event) {
    if (!asleep()) return;
    event.preventDefault();
    event.stopPropagation();
    state.swallowUntil = Date.now() + 700;
    wakeFromIdle();
  }
  ["pointerdown", "touchstart", "mousedown"].forEach((type) => {
    window.addEventListener(type, wakeFromBlankEvent, true);
    const blank = document.getElementById("powerblank");
    if (blank) blank.addEventListener(type, wakeFromBlankEvent, true);
  });
  document.addEventListener("visibilitychange", () => {
    if (!document.hidden) syncBlankFromServer();
  });
  window.addEventListener("focus", () => { syncBlankFromServer(); });
  let dragSuppressClick = false;
  window.addEventListener("click", (event) => {
    if (dragSuppressClick) {
      dragSuppressClick = false;
      event.preventDefault();
      event.stopPropagation();
      return;
    }
    if (Date.now() < state.swallowUntil || asleep()) {
      event.preventDefault();
      event.stopPropagation();
      state.swallowUntil = Date.now() + 400;
      if (asleep()) wakeFromIdle();
    }
  }, true);

  let dragGesture = null;
  let dragGlide = 0;

  function dragZoom(el) {
    let scale = 1;
    let node = el;
    while (node && node !== document.documentElement) {
      const value = parseFloat(getComputedStyle(node).zoom);
      if (value && !Number.isNaN(value)) scale *= value;
      node = node.parentElement;
    }
    return scale || 1;
  }

  function dragScroller(node) {
    let el = node && node.nodeType === 1 ? node : node && node.parentElement;
    while (el && el !== document.documentElement) {
      if (el.id === "scrollhelp" || el.id === "handle" || el.id === "panel") return null;
      const oy = getComputedStyle(el).overflowY;
      if ((oy === "auto" || oy === "scroll") && el.scrollHeight > el.clientHeight + 8) return el;
      el = el.parentElement;
    }
    return null;
  }

  function dragOnScroll() {
    const gesture = dragGesture;
    if (!gesture || gesture.writing) return;
    if (Math.abs(gesture.scroller.scrollTop - gesture.expected) <= 1) return;
    gesture.native = true;
  }

  function onDragDown(event) {
    if (asleep() || (event.button && event.button !== 0)) return;
    const target = event.target;
    if (!target || !target.closest) return;
    if (target.closest("input, textarea, select, [contenteditable='true'], [data-ptz], #scrollhelp")) return;
    const scroller = dragScroller(target);
    if (!scroller) return;
    cancelAnimationFrame(dragGlide);
    scroller.addEventListener("scroll", dragOnScroll, { passive: true });
    dragGesture = {
      id: event.pointerId,
      scroller,
      startY: event.clientY,
      lastY: event.clientY,
      startTop: scroller.scrollTop,
      expected: scroller.scrollTop,
      lastT: performance.now(),
      velocity: 0,
      dragged: false,
      native: false,
      writing: false,
      zoom: dragZoom(scroller),
    };
  }

  function onDragMove(event) {
    const gesture = dragGesture;
    if (!gesture || event.pointerId !== gesture.id || gesture.native) return;
    if (Math.abs(gesture.scroller.scrollTop - gesture.expected) > 2) {
      gesture.native = true;
      return;
    }
    const dy = event.clientY - gesture.startY;
    if (!gesture.dragged) {
      if (Math.abs(dy) < 8) return;
      gesture.dragged = true;
      try { gesture.scroller.setPointerCapture(event.pointerId); } catch (err) { /* the pointer may already be gone */ }
    }
    const now = performance.now();
    const delta = (gesture.lastY - event.clientY) / (gesture.zoom || 1);
    const dt = Math.max(1, now - gesture.lastT);
    gesture.velocity = delta / dt;
    gesture.expected = gesture.scroller.scrollTop + delta;
    gesture.writing = true;
    gesture.scroller.scrollTop = gesture.expected;
    gesture.writing = false;
    gesture.lastY = event.clientY;
    gesture.lastT = now;
    if (event.pointerType !== "touch") event.preventDefault();
  }

  function onDragEnd(event) {
    const gesture = dragGesture;
    if (!gesture || (event && event.pointerId !== gesture.id)) return;
    gesture.scroller.removeEventListener("scroll", dragOnScroll);
    try { gesture.scroller.releasePointerCapture(gesture.id); } catch (err) { /* not captured */ }
    if (gesture.dragged && !gesture.native) {
      dragSuppressClick = true;
      setTimeout(() => { dragSuppressClick = false; }, 500);
      const scroller = gesture.scroller;
      let velocity = gesture.velocity;
      let last = performance.now();
      const step = (now) => {
        const dt = Math.min(34, now - last);
        last = now;
        scroller.scrollTop += velocity * dt;
        velocity *= Math.pow(0.92, dt / 16);
        if (Math.abs(velocity) > 0.04 && dragGesture === null) dragGlide = requestAnimationFrame(step);
      };
      dragGlide = requestAnimationFrame(step);
    }
    dragGesture = null;
    refreshScrollHelp();
  }

  window.addEventListener("pointerdown", onDragDown, true);
  window.addEventListener("pointermove", onDragMove, true);
  window.addEventListener("pointerup", onDragEnd, true);
  window.addEventListener("pointercancel", onDragEnd, true);
  const scrollUp = document.getElementById("scroll-up");
  const scrollDown = document.getElementById("scroll-down");
  if (scrollUp) scrollUp.addEventListener("click", () => nudgePage(-1));
  if (scrollDown) scrollDown.addEventListener("click", () => nudgePage(1));

  function pageScroller() {
    const list = document.querySelector("#view .birdlist");
    if (list && list.scrollHeight > list.clientHeight + 8) return list;
    if (view.classList.contains("scroll") && view.scrollHeight > view.clientHeight + 8) return view;
    return null;
  }

  function refreshScrollHelp() {
    const help = document.getElementById("scrollhelp");
    if (!help) return;
    const scroller = pageScroller();
    help.classList.toggle("on", !!scroller && !asleep() && state.route !== "screensaver");
  }

  function nudgePage(direction) {
    const scroller = pageScroller();
    if (!scroller) return;
    cancelAnimationFrame(dragGlide);
    scroller.scrollTop += direction * Math.round(scroller.clientHeight * 0.7);
    refreshScrollHelp();
  }

  let closeTimer = 0;
  let pinned = false;
  let skipHandleClick = false;
  function openPanel(pin) {
    panel.classList.add("open");
    scrim.hidden = false;
    if (pin) pinned = true;
  }
  function closePanel() {
    panel.classList.remove("open");
    scrim.hidden = true;
    pinned = false;
  }
  function scheduleClose() {
    clearTimeout(closeTimer);
    closeTimer = setTimeout(() => { if (!pinned) closePanel(); }, 350);
  }

  function paintPanel() {
    const map = {
      home: "home", weather: "cloud", cameras: "camera", eufy: "shield", spotify: "spotify", birds: "bird", settings: "settings",
    };
    document.querySelectorAll("#panel [data-go]").forEach((button) => {
      const go = button.dataset.go;
      button.hidden = (go === "spotify" && !featureOn("spotify")) || (go === "eufy" && !featureOn("eufy"));
      button.classList.toggle("active", go === (state.route === "bluetooth" ? "settings" : state.route));
      const slot = button.querySelector(".ico");
      if (slot && !slot.dataset.ready) {
        slot.innerHTML = icon(map[button.dataset.go] || "home", 30);
        slot.dataset.ready = "1";
      }
    });
    const kb = document.querySelector("#panel [data-act=keyboard] .ico");
    if (kb && !kb.dataset.ready) { kb.innerHTML = icon("keyboard", 28); kb.dataset.ready = "1"; }
    const w = state.weather;
    const sub = (name, text) => { const el = document.querySelector('[data-sub="' + name + '"]'); if (el) el.textContent = text; };
    sub("weather", w && w.temp != null ? nice(Math.round(w.temp), 0) + "°" : "");
    sub("cameras", (state.cameras.length || 3) + " online");
    sub("eufy", state.demo ? "4 online" : "");
    sub("spotify", featureOn("spotify") && state.spotify && state.spotify.playing ? "Playing" : "");
    sub("birds", state.birds && state.birds.today ? state.birds.today + " today" : "");
    const foot = document.querySelector('[data-sub="foot"]');
    if (foot) {
      if (state.config && !state.config.setupComplete && !state.demo) foot.textContent = "Finish setup when you can";
      else if (state.health && state.health.cameras === false && !state.demo) foot.textContent = "Cameras are still starting";
      else foot.textContent = "All devices connected";
    }
    const brand = document.querySelector(".t2");
    if (brand && state.config) brand.textContent = (state.config.placeDetail || "Cropton") + " · Home hub";
  }

  function pageHead(title, who) {
    const clock = nowParts();
    return `<header class="pagehead"><button class="back" type="button" data-go="home" aria-label="Back to home">${icon("chev", 34)}</button>
      <div><h1>${esc(title)}</h1><div class="who">${esc(who || "")}</div></div>
      <div class="when">${esc(clock.long)}<b data-clock>${esc(clock.time)}</b></div></header>`;
  }

  function conditionIcon(code) {
    if (code === "sun") return "sun";
    if (code === "snow") return "snow";
    if (code === "rain" || code === "drizzle" || code === "storm") return "rain";
    return "cloud";
  }

  function compass(deg) {
    const angle = Number(deg || 0) * Math.PI / 180;
    const x = 60 + Math.sin(angle) * 36;
    const y = 60 - Math.cos(angle) * 36;
    const bx = 60 - Math.sin(angle) * 16;
    const by = 60 + Math.cos(angle) * 16;
    return `<svg class="compass" width="132" height="132" viewBox="0 0 120 120" aria-hidden="true">
      <circle cx="60" cy="60" r="52" fill="none" stroke="rgba(255,255,255,.2)" stroke-width="3"/>
      <text x="60" y="18" text-anchor="middle" fill="#dbe2ef" font-size="13" font-family="Inter">N</text>
      <text x="104" y="64" text-anchor="middle" fill="#dbe2ef" font-size="12" font-family="Inter">E</text>
      <text x="60" y="110" text-anchor="middle" fill="#dbe2ef" font-size="12" font-family="Inter">S</text>
      <text x="16" y="64" text-anchor="middle" fill="#dbe2ef" font-size="12" font-family="Inter">W</text>
      <line x1="${bx.toFixed(1)}" y1="${by.toFixed(1)}" x2="${x.toFixed(1)}" y2="${y.toFixed(1)}" stroke="#5aa2ff" stroke-width="5" stroke-linecap="round"/>
      <circle cx="${x.toFixed(1)}" cy="${y.toFixed(1)}" r="6" fill="#5aa2ff"/>
      <circle cx="60" cy="60" r="4" fill="#dbe2ef"/>
    </svg>`;
  }

  function spark(points) {
    if (!points || points.length < 2) return '<div class="empty">Temperature through the day shows here once the station has been running.</div>';
    const temps = points.map((p) => Number(p.temp));
    const min = Math.min.apply(null, temps) - 0.3;
    const max = Math.max.apply(null, temps) + 0.3;
    const w = 680;
    const h = 540;
    const padL = 46;
    const padR = 16;
    const padT = 36;
    const padB = 40;
    const coords = points.map((p, i) => {
      const x = padL + (i / (points.length - 1)) * (w - padL - padR);
      const y = padT + (1 - (Number(p.temp) - min) / (max - min || 1)) * (h - padT - padB);
      return { x, y };
    });
    const line = coords.map((c) => c.x.toFixed(1) + "," + c.y.toFixed(1)).join(" ");
    const area = `${padL},${h - padB} ${line} ${coords[coords.length - 1].x.toFixed(1)},${h - padB}`;
    const mid = coords[Math.floor((coords.length - 1) / 2)];
    const grid = [0, 0.5, 1].map((frac) => {
      const y = padT + (1 - frac) * (h - padT - padB);
      const val = min + frac * (max - min);
      return `<line x1="${padL}" y1="${y.toFixed(1)}" x2="${w - padR}" y2="${y.toFixed(1)}" stroke="rgba(255,255,255,.08)"/><text x="4" y="${(y + 6).toFixed(1)}" fill="#97a2b8" font-size="18" font-family="Inter">${esc(nice(val, 0))}°</text>`;
    }).join("");
    const labels = [
      [coords[0], points[0].t || ""],
      [mid, points[Math.floor((points.length - 1) / 2)].t || ""],
      [coords[coords.length - 1], points[points.length - 1].t || ""],
    ].map(([c, label]) => `<text x="${c.x.toFixed(1)}" y="${h - 10}" text-anchor="middle" fill="#97a2b8" font-size="17" font-family="Inter">${esc(label)}</text>`).join("");
    return `<svg viewBox="0 0 ${w} ${h}" preserveAspectRatio="xMidYMid meet" aria-label="Temperature today"><text x="${padL}" y="24" fill="#97a2b8" font-size="18" font-family="Inter">Temperature today</text>${grid}<polygon points="${area}" fill="rgba(143,193,255,.16)"/><polyline points="${line}" fill="none" stroke="#8fc1ff" stroke-width="5" stroke-linejoin="round" stroke-linecap="round"/>${labels}</svg>`;
  }

  function img(src, fallback, alt) {
    return `<img src="${esc(src)}" alt="${esc(alt || "")}" data-fallback="${esc(fallback)}" onerror="if(!this.dataset.fell){this.dataset.fell='1';this.src=this.dataset.fallback}">`;
  }

  function selectedCamera() {
    return state.cameras[state.camIndex] || state.cameras[0] || null;
  }

  function clockStamp() {
    if (state.demo) return "15:04";
    const zone = (state.config && state.config.timezone) || "Europe/London";
    return new Intl.DateTimeFormat("en-GB", { hour: "2-digit", minute: "2-digit", hourCycle: "h23", timeZone: zone }).format(new Date());
  }

  function previewUrl(camId, fresh) {
    const gen = state.previewGen || 0;
    return "/api/cameras/preview/" + encodeURIComponent(camId) + "?v=" + gen + (fresh ? "&fresh=1" : "");
  }

  function camStill(cam, index) {
    if (state.demo || !cam || !cam.id) return state.demo ? CAM_IMG[index % CAM_IMG.length] : "";
    return previewUrl(cam.id, !!state.previewFresh);
  }

  const CAM_QUALITY_KEY = "dalewood.camQuality";

  function knownCamQuality(value) {
    return value === "light" || value === "med" || value === "hd" ? value : "";
  }

  function defaultCamQuality() {
    if (state.system && state.system.docker) return "med";
    return "hd";
  }

  function loadCamQuality() {
    try {
      const saved = knownCamQuality(localStorage.getItem(CAM_QUALITY_KEY) || "");
      if (saved) return saved;
    } catch (err) { /* private mode still gets the default */ }
    return defaultCamQuality();
  }

  function saveCamQuality(value) {
    try { localStorage.setItem(CAM_QUALITY_KEY, value); } catch (err) { /* ignore */ }
  }

  function applyCamQualityPreference() {
    if (state.camQualityReady) return;
    state.camQuality = loadCamQuality();
    state.camQualityReady = true;
  }

  function liveProfile() {
    if (state.camQuality === "hd") return "main";
    if (state.camQuality === "med") return "med";
    return "sub";
  }

  function watchingLive() {
    return !state.demo && state.route === "cameras";
  }

  function camPicture(cam, index, profile) {
    if (state.demo || !cam || !cam.id) return state.demo ? CAM_IMG[index % CAM_IMG.length] : "";
    // Placeholders are shrunk stills. A full main-stream JPEG decoded beside
    // live video is what fills a 1 GB Pi.
    return previewUrl(cam.id, false) + (profile === "main" ? "&profile=main" : "");
  }

  function birdLetter(name) {
    return `<span class="birdmark">${esc((name || "?").slice(0, 1))}</span>`;
  }

  function birdPhoto(bird) {
    const name = (bird && bird.name) || "";
    const src = String((bird && bird.image) || "");
    if (state.demo && src) return img(src, "/assets/robin.jpg", name);
    if (!/^https?:\/\//i.test(src) && !src.startsWith("/assets/") && !src.startsWith("/api/birdy/")) return birdLetter(name);
    return `<img src="${esc(src)}" alt="${esc(name)}" onerror="var s=document.createElement('span');s.className='birdmark';s.textContent=(this.alt||'?').slice(0,1);this.replaceWith(s)">`;
  }

  function homeCameras() {
    if (state.cameras.length) return state.cameras.slice(0, 3);
    return [{ name: "Yard" }, { name: "Lower Barn" }, { name: "Cattle Shed" }];
  }

  function homeCameraName(cam, index) {
    return (cam && cam.name) || (index === 0 ? "Yard" : index === 1 ? "Lower Barn" : "Cattle Shed");
  }

  function homeStill(cam, index, big) {
    const item = cam || { name: homeCameraName(null, index) };
    const src = camStill(item, index);
    const real = !state.demo && item.id;
    const delayed = !!(real && src && index > 0);
    const picture = src
      ? `<img ${delayed ? `data-src="${esc(src)}"` : `src="${esc(src)}"`} alt="${esc(item.name || "")}" data-preview="${esc(item.id || "")}" data-home-cam="${index}" onerror="this.closest('.feed').classList.add('offline')">`
      : "";
    return `<div class="feed still ${big ? "big" : ""} ${real && !src ? "offline" : ""}">${picture}
      <div class="shade"></div>
      <div class="off">Camera offline</div>
      <div class="when">updated <span class="stamp">${esc(clockStamp())}</span></div>
      <div class="lbl" data-home="cam-label-${index}">${esc(homeCameraName(item, index))}</div>
      <button class="hit" type="button" data-go="cameras" data-cam="${index}" aria-label="Open ${esc(homeCameraName(item, index))}"></button>
    </div>`;
  }

  function homeGrid(cams) {
    const count = Math.min(3, Math.max(1, cams.length));
    return `<div class="home-still"><div class="cg n${count}">
      ${cams.slice(0, 3).map((cam, index) => homeStill(cam, index, index === 0)).join("")}
    </div></div>`;
  }

  function clearPreviewTimers() {
    previewTimers.forEach((timer) => clearTimeout(timer));
    previewTimers = [];
  }

  function armHomeStillLoads() {
    clearPreviewTimers();
    const pending = [...document.querySelectorAll(".home-still img[data-src]")];
    pending.forEach((image, index) => {
      const timer = setTimeout(() => {
        if (!image.isConnected || state.route !== "home") return;
        const next = image.dataset.src;
        if (!next) return;
        image.src = next;
        image.removeAttribute("data-src");
      }, (index + 1) * PREVIEW_STAGGER_MS);
      previewTimers.push(timer);
    });
  }

  function stopPlayers() {
    state.players.forEach((stop) => { try { stop(); } catch (err) { /* already gone */ } });
    state.players = [];
    document.querySelectorAll("#view video").forEach((video) => {
      try { video.pause(); } catch (err) { /* already gone */ }
      video.srcObject = null;
      video.removeAttribute("src");
    });
  }

  function weatherSource(w) {
    const src = w.source === "demo" ? "Ecowitt" : (w.source === "ecowitt-gateway" ? "Gateway" : "Ecowitt");
    return src + " · " + (w.updated || "");
  }

  function forecastHtml(days) {
    return (days || []).map((day) => `<div><div class="d">${esc(day.label)}</div><div style="margin:6px 0;color:#bcd3f5">${icon(conditionIcon(day.code), 36)}</div><div class="hl">${nice(day.high, 0)}°<span>${nice(day.low, 0)}°</span></div></div>`).join("");
  }

  function forecastSig(days) {
    return (days || []).map((day) => [day.label, day.high, day.low, day.code].join("~")).join("|");
  }

  function birdSig() {
    const birds = (state.birds && state.birds.birds) || [];
    const today = state.birds && state.birds.today;
    return String(today) + "|" + birds.slice(0, 4).map((bird) => [bird.name, bird.time, bird.confidence, bird.image].join("~")).join("|");
  }

  function birdHomeBody() {
    const birds = (state.birds && state.birds.birds) || [];
    const latest = birds[0];
    const hero = latest
      ? `<button class="hero" type="button" data-go="birds">${birdPhoto(latest)}<div class="shade"></div>${latest.confidence != null ? `<div class="c">${latest.confidence}%</div>` : ""}<div class="t"><div class="n">${esc(latest.name)}</div><div class="s">${esc([latest.time, latest.confidence != null ? latest.confidence + "%" : ""].filter(Boolean).join(" · "))}</div></div></button>`
      : `<p class="empty">${esc((state.birds && state.birds.error) || "Waiting for the latest bird from Birdy.")}</p>`;
    const rows = birds.slice(1, 4).map((bird) => `<button class="r" type="button" data-go="birds">${birdPhoto(bird)} ${esc(bird.name)}<span class="tm">${esc(bird.time)}${bird.confidence != null ? " · " + bird.confidence + "%" : ""}</span></button>`).join("");
    return hero + `<div class="bl">${rows}</div>`;
  }

  const SILHOUETTE = {
    widebody: `<svg viewBox="0 0 320 120" aria-hidden="true"><defs><linearGradient id="acw" x1="0" x2="1"><stop offset="0" stop-color="#d7e6ff"/><stop offset="1" stop-color="#8fb4e8"/></linearGradient></defs><ellipse cx="168" cy="86" rx="118" ry="7" fill="rgba(0,0,0,.28)"/><path fill="url(#acw)" d="M28 70c8-3 22-6 40-7l18-18h18l8 18h78c18 1 34 6 46 14 4 3 4 8-1 10H42c-10 0-16-8-14-17z"/><path fill="#9ec0ee" d="M118 63 86 28h22l38 35z"/><path fill="#c5daf8" d="M168 63l52-28h18l-28 28z"/><path fill="#7ea4dc" d="M78 70h18v16H78zM214 70h18v16h-18z"/><circle cx="86" cy="78" r="3" fill="#1b2740"/><circle cx="102" cy="78" r="3" fill="#1b2740"/><circle cx="198" cy="78" r="3" fill="#1b2740"/><circle cx="214" cy="78" r="3" fill="#1b2740"/><path fill="#6f93cc" d="M292 62l18-16h8l-10 22z"/></svg>`,
    narrowbody: `<svg viewBox="0 0 320 120" aria-hidden="true"><defs><linearGradient id="acn" x1="0" x2="1"><stop offset="0" stop-color="#e4eeff"/><stop offset="1" stop-color="#93b6ea"/></linearGradient></defs><ellipse cx="164" cy="88" rx="112" ry="6" fill="rgba(0,0,0,.28)"/><path fill="url(#acn)" d="M30 72c10-3 24-6 42-7l16-16h16l8 16h86c16 1 30 6 40 13 4 3 3 8-2 10H44c-10 0-16-8-14-16z"/><path fill="#9ec0ee" d="M122 65 92 32h20l34 33z"/><path fill="#c5daf8" d="M176 65l46-24h16l-24 24z"/><path fill="#7ea4dc" d="M86 72h14v14H86zM206 72h14v14h-14z"/><circle cx="92" cy="79" r="2.6" fill="#1b2740"/><circle cx="108" cy="79" r="2.6" fill="#1b2740"/><circle cx="188" cy="79" r="2.6" fill="#1b2740"/><circle cx="204" cy="79" r="2.6" fill="#1b2740"/><path fill="#6f93cc" d="M286 64l16-14h8l-8 20z"/></svg>`,
    regional: `<svg viewBox="0 0 320 120" aria-hidden="true"><ellipse cx="160" cy="88" rx="100" ry="6" fill="rgba(0,0,0,.28)"/><path fill="#d5e4fb" d="M42 74c8-3 20-5 36-6l14-14h14l7 14h70c14 1 26 5 34 12 3 3 2 7-2 8H54c-9 0-14-7-12-14z"/><path fill="#9bbbe8" d="M118 68 96 40h16l26 28z"/><path fill="#b7d0f2" d="M168 68l36-20h14l-20 20z"/><circle cx="96" cy="80" r="2.4" fill="#1b2740"/><circle cx="176" cy="80" r="2.4" fill="#1b2740"/><path fill="#6f93cc" d="M268 66l14-12h7l-7 16z"/></svg>`,
    turboprop: `<svg viewBox="0 0 320 120" aria-hidden="true"><ellipse cx="160" cy="90" rx="104" ry="6" fill="rgba(0,0,0,.28)"/><path fill="#d7e6ff" d="M40 74c10-3 22-6 38-7l12-12h18l6 12h78c14 1 26 6 34 12 3 3 2 7-2 9H52c-9 0-14-7-12-14z"/><path fill="#9bbbe8" d="M108 42h10v28h-10zM196 42h10v28h-10z"/><path fill="#c5daf8" d="M96 48h34v6H96zM184 48h34v6h-34z"/><path fill="#8fb0e0" d="M128 67 104 40h16l28 27z"/><circle cx="92" cy="80" r="2.4" fill="#1b2740"/><circle cx="188" cy="80" r="2.4" fill="#1b2740"/><path fill="#6f93cc" d="M270 66l14-12h7l-7 16z"/></svg>`,
    bizjet: `<svg viewBox="0 0 320 120" aria-hidden="true"><ellipse cx="162" cy="88" rx="96" ry="6" fill="rgba(0,0,0,.28)"/><path fill="#e4eeff" d="M48 74c8-2 20-5 34-6l18-16h14l6 16h72c12 1 24 5 32 11 3 3 2 7-2 8H60c-9 0-14-7-12-13z"/><path fill="#9bbbe8" d="M124 68 104 40h14l24 28z"/><path fill="#c5daf8" d="M176 68l34-22h12l-18 22z"/><circle cx="98" cy="80" r="2.2" fill="#1b2740"/><circle cx="168" cy="80" r="2.2" fill="#1b2740"/><path fill="#6f93cc" d="M262 66l16-14h7l-8 18z"/></svg>`,
    fighter: `<svg viewBox="0 0 320 120" aria-hidden="true"><ellipse cx="164" cy="90" rx="108" ry="6" fill="rgba(0,0,0,.28)"/><path fill="#d5e4fb" d="M36 76c18-8 40-14 70-16l28-22h18l-6 20 78 4c16 1 30 6 40 12-8 6-22 10-40 11H78c-22 0-38-4-42-9z"/><path fill="#8fb0e0" d="M118 60 78 34h20l42 26z"/><path fill="#b7d0f2" d="M176 62l48-24h16l-28 26z"/><path fill="#6f93cc" d="M268 58l28-20h10l-16 28z"/><circle cx="92" cy="74" r="2.2" fill="#1b2740"/></svg>`,
    military: `<svg viewBox="0 0 320 120" aria-hidden="true"><ellipse cx="168" cy="88" rx="120" ry="7" fill="rgba(0,0,0,.28)"/><path fill="#d7e6ff" d="M26 70c10-3 24-6 44-7l16-16h20l8 16h92c16 1 32 6 44 14 4 3 3 8-2 10H40c-10 0-16-8-14-17z"/><path fill="#9ec0ee" d="M120 63 84 26h24l40 37z"/><path fill="#c5daf8" d="M176 63l54-28h18l-30 28z"/><path fill="#7ea4dc" d="M80 70h18v16H80zM220 70h18v16h-18z"/><circle cx="88" cy="78" r="3" fill="#1b2740"/><circle cx="206" cy="78" r="3" fill="#1b2740"/><path fill="#6f93cc" d="M296 62l16-14h8l-10 20z"/></svg>`,
    helicopter: `<svg viewBox="0 0 320 120" aria-hidden="true"><ellipse cx="160" cy="92" rx="90" ry="6" fill="rgba(0,0,0,.28)"/><path fill="#c5daf8" d="M46 48h168v6H46z"/><path fill="#d7e6ff" d="M78 62h92c16 0 28 8 34 18H92c-12 0-18-8-14-18z"/><path fill="#9bbbe8" d="M198 70h46l18 8H214z"/><path fill="#8fb0e0" d="M250 62h8v22h-8z"/><path fill="#b7d0f2" d="M118 80h18v14h-8l-4-8h-6zM156 80h18v14h-8l-4-8h-6z"/><circle cx="112" cy="72" r="3" fill="#1b2740"/></svg>`,
  };

  function silhouette(kind) {
    return SILHOUETTE[kind] || SILHOUETTE.narrowbody;
  }

  function aircraftPhotoUrl(flight) {
    if (!flight) return "";
    const params = new URLSearchParams();
    if (flight.hex) params.set("hex", flight.hex);
    if (flight.registration) params.set("reg", flight.registration);
    if (flight.type) params.set("type", flight.type);
    if (flight.military) params.set("mil", "1");
    return "/media/aircraft?" + params.toString();
  }

  function aircraftPhotoMetaUrl(flight) {
    if (!flight) return "";
    const params = new URLSearchParams();
    if (flight.hex) params.set("hex", flight.hex);
    if (flight.registration) params.set("reg", flight.registration);
    if (flight.type) params.set("type", flight.type);
    if (flight.military) params.set("mil", "1");
    return "/api/radar/photo-meta?" + params.toString();
  }

  function aircraftShot(flight, compact, caption) {
    const kind = (flight && flight.category) || "narrowbody";
    const src = aircraftPhotoUrl(flight);
    const label = [flight && (flight.callsign || flight.hex), flight && flight.type].filter(Boolean).join(" ");
    return `<div class="shot${compact ? " compact" : ""}" data-home="${compact ? "radar-map-photo" : "radar-photo"}" data-kind="${esc(kind)}">
      <img src="${esc(src)}" alt="${esc(label || "Aircraft")}" data-photo="1">
      <div class="art" hidden>${silhouette(kind)}</div>
      <div class="shade"></div>
      ${caption ? `<div class="caption" data-home="radar-airline">${esc(caption)}</div>` : ""}
      <div class="credit" data-home="${compact ? "radar-map-credit" : "radar-credit"}"></div>
      ${compact ? "" : '<div class="taphint">Tap for live map</div>'}
    </div>`;
  }

  function showAircraftFallback(shot) {
    if (!shot) return;
    const img = shot.querySelector("img");
    const art = shot.querySelector(".art");
    if (img) img.hidden = true;
    if (art) art.hidden = false;
    shot.classList.add("fallback");
  }

  function armAircraftShot(shot, flight) {
    if (!shot || !flight) return;
    const img = shot.querySelector("img");
    const credit = shot.querySelector(".credit");
    if (img) {
      img.addEventListener("error", () => showAircraftFallback(shot));
      if (img.complete && img.naturalWidth === 0) showAircraftFallback(shot);
    }
    api(aircraftPhotoMetaUrl(flight)).then((meta) => {
      if (!credit) return;
      credit.textContent = (meta && meta.credit) || "";
      if (meta && meta.source === "svg") showAircraftFallback(shot);
    }).catch(() => {});
  }

  function armRadarPhotos() {
    const flight = featuredFlight();
    armAircraftShot(document.querySelector('[data-home="radar-photo"]'), flight);
  }

  function featuredFlight() {
    return (state.radar && state.radar.featured) || null;
  }

  function radarHomeCard() {
    const flight = featuredFlight();
    const nearby = state.radar && state.radar.nearby != null ? state.radar.nearby : "—";
    if (!flight) {
      return `<section class="glass radar" data-act="radar-open" data-home="radar-card">
        <div class="ch">Flight Radar <span class="src" data-home="radar-near">${esc(nearby)} nearby</span></div>
        <p class="empty" data-home="radar-empty">${esc((state.radar && state.radar.error) || "Listening for aircraft near Cropton.")}</p>
        <div class="hint">Tap for live map</div>
      </section>`;
    }
    const route = flight.route || {};
    const origin = route.origin || (flight.military ? "MIL" : "—");
    const dest = route.destination || (flight.military ? "—" : "—");
    return `<section class="glass radar" data-act="radar-open" data-home="radar-card">
      <div class="ch">Flight Radar <span class="src" data-home="radar-near">${esc(nearby)} nearby</span></div>
      <div class="idrow">
        <div class="flap">
          <div><div class="ap" data-home="radar-from">${esc(origin)}</div><div class="city" data-home="radar-from-city">${esc(route.originCity || "")}</div></div>
          <div class="arrow">→</div>
          <div><div class="ap" data-home="radar-to">${esc(dest)}</div><div class="city" data-home="radar-to-city">${esc(route.destinationCity || "")}</div></div>
        </div>
        <div class="who"><span class="badge" data-home="radar-call">${esc(flight.callsign || flight.hex || "")}</span>${flight.military ? '<span class="badge mil">MIL</span>' : ""}<span class="badge" data-home="radar-type">${esc(flight.type || "")}</span></div>
      </div>
      ${aircraftShot(flight, false, (route.airlineName || route.airline || (flight.military ? "Military" : "Aircraft")) + (flight.registration ? " · " + flight.registration : ""))}
      <div class="telem">
        <div><div class="k">ALT · <span data-home="radar-phase">${esc(flight.phase || "")}</span></div><div class="v" data-home="radar-alt">${flight.altitudeFt == null ? "—" : flight.altitudeFt.toLocaleString("en-GB") + " FT"}</div></div>
        <div><div class="k">SPD</div><div class="v" data-home="radar-spd">${flight.speedMph == null ? "—" : flight.speedMph + " MPH"}</div></div>
        <div><div class="k">DIST</div><div class="v" data-home="radar-dist">${flight.distanceMi == null ? "—" : nice(flight.distanceMi) + " MI"}</div></div>
        <div><div class="k">HDG</div><div class="v" data-home="radar-hdg">${flight.heading == null ? "—" : flight.heading + "°"}</div></div>
      </div>
    </section>`;
  }

  function patchRadarHome() {
    const card = document.querySelector('[data-home="radar-card"]');
    if (!card) return;
    const html = radarHomeCard();
    const wrap = document.createElement("div");
    wrap.innerHTML = html;
    const next = wrap.firstElementChild;
    if (next && card.outerHTML !== next.outerHTML) {
      card.replaceWith(next);
      armRadarPhotos();
    }
  }

  function graphTitle(metric) {
    return metric === "rain" ? "Rain" : metric === "wind" ? "Wind" : "Temperature";
  }

  function drawGraph(points, unit) {
    if (!points || points.length < 2) return '<p class="empty">The graph fills in as readings arrive.</p>';
    const values = points.map((p) => Number(p.value));
    const min = Math.min.apply(null, values);
    const max = Math.max.apply(null, values);
    const w = 1400;
    const h = 620;
    const padL = 70;
    const padB = 48;
    const padT = 24;
    const padR = 24;
    const span = max - min || 1;
    const coords = points.map((p, i) => {
      const x = padL + (i / (points.length - 1)) * (w - padL - padR);
      const y = padT + (1 - (Number(p.value) - min) / span) * (h - padT - padB);
      return { x, y, p };
    });
    const line = coords.map((c) => c.x.toFixed(1) + "," + c.y.toFixed(1)).join(" ");
    const ticks = [0, 0.25, 0.5, 0.75, 1].map((frac) => {
      const y = padT + (1 - frac) * (h - padT - padB);
      const val = min + frac * span;
      return `<line x1="${padL}" y1="${y.toFixed(1)}" x2="${w - padR}" y2="${y.toFixed(1)}" stroke="rgba(255,255,255,.08)"/><text x="8" y="${(y + 5).toFixed(1)}" fill="#97a2b8" font-size="18" font-family="Inter">${esc(nice(val))}</text>`;
    }).join("");
    const xlabels = [0, Math.floor((points.length - 1) / 2), points.length - 1].map((i) => {
      const c = coords[i];
      return `<text x="${c.x.toFixed(1)}" y="${h - 12}" text-anchor="middle" fill="#97a2b8" font-size="18" font-family="Inter">${esc(points[i].t || "")}</text>`;
    }).join("");
    return `<svg viewBox="0 0 ${w} ${h}" id="wxgraph" role="img" aria-label="History graph">${ticks}<polyline points="${line}" fill="none" stroke="#8fc1ff" stroke-width="4" stroke-linejoin="round"/>${xlabels}<text x="${w - padR}" y="20" text-anchor="end" fill="#dbe2ef" font-size="18" font-family="Inter">${esc(unit || "")}</text></svg>`;
  }

  async function openGraph(metric) {
    state.graphMetric = metric;
    const modal = document.getElementById("wxmodal");
    modal.hidden = false;
    modal.innerHTML = `<section class="glass sheet"><div class="head"><h2>${esc(graphTitle(metric))}</h2><button class="close" type="button" data-act="wx-close">Close</button></div>
      <div class="ranges"><button type="button" data-act="wx-range" data-range="24h" class="${state.graphRange === "24h" ? "on" : ""}">Last 24 hours</button><button type="button" data-act="wx-range" data-range="7d" class="${state.graphRange === "7d" ? "on" : ""}">Last 7 days</button></div>
      <div class="graphread" id="graphread">Loading…</div>
      <div class="graphwrap" id="graphwrap"><p class="empty">Loading history…</p></div></section>`;
    try {
      const data = await api("/api/weather/history?metric=" + encodeURIComponent(metric) + "&range=" + encodeURIComponent(state.graphRange) + (state.demo ? "&demo=1" : ""));
      state.graph = data;
      const wrap = document.getElementById("graphwrap");
      const read = document.getElementById("graphread");
      if (wrap) wrap.innerHTML = drawGraph(data.points || [], data.unit || "");
      if (read) read.textContent = data.points && data.points.length ? (data.source || "") + " · " + (data.unit || "") : (data.error || "No history yet.");
      bindGraphHover(data);
    } catch (err) {
      const wrap = document.getElementById("graphwrap");
      if (wrap) wrap.innerHTML = `<p class="empty">${esc(err.message)}</p>`;
    }
  }

  function bindGraphHover(data) {
    const svg = document.getElementById("wxgraph");
    const read = document.getElementById("graphread");
    if (!svg || !data || !data.points || !data.points.length) return;
    const showAt = (event) => {
      const rect = svg.getBoundingClientRect();
      const x = (event.clientX - rect.left) / rect.width;
      const index = Math.max(0, Math.min(data.points.length - 1, Math.round(x * (data.points.length - 1))));
      const point = data.points[index];
      if (read && point) read.textContent = (point.t || "") + " · " + nice(point.value) + " " + (data.unit || "");
    };
    svg.addEventListener("pointermove", showAt);
    svg.addEventListener("pointerdown", showAt);
  }

  function closeGraph() {
    const modal = document.getElementById("wxmodal");
    if (modal) { modal.hidden = true; modal.innerHTML = ""; }
    state.graphMetric = "";
  }

  function radarHomeLatLon() {
    const cfg = state.config || {};
    const lat = Number(cfg.latitude);
    const lon = Number(cfg.longitude);
    return {
      lat: Number.isFinite(lat) ? lat : ((state.radar && state.radar.lat) || 54.294),
      lon: Number.isFinite(lon) ? lon : ((state.radar && state.radar.lon) || -0.840),
    };
  }

  function lonlatToWorld(lon, lat, zoom) {
    const clamped = Math.max(-85.05112878, Math.min(85.05112878, Number(lat)));
    const scale = TILE_SIZE * (2 ** zoom);
    const x = (Number(lon) + 180) / 360 * scale;
    const sinLat = Math.sin(clamped * Math.PI / 180);
    const y = (0.5 - Math.log((1 + sinLat) / (1 - sinLat)) / (4 * Math.PI)) * scale;
    return { x, y };
  }

  function milesPerPixel(lat, zoom) {
    const metres = 156543.03392 * Math.cos(Number(lat) * Math.PI / 180) / (2 ** zoom);
    return metres / 1609.344;
  }

  function zoomForRange(lat, rangeMi, width, height) {
    const radiusPx = Math.max(80, Math.min(width, height) * 0.42);
    const wanted = Math.max(1, Number(rangeMi) || 5) / radiusPx;
    for (let zoom = MAP_MAX_ZOOM; zoom >= MAP_MIN_ZOOM; zoom -= 1) {
      if (milesPerPixel(lat, zoom) >= wanted) return zoom;
    }
    return MAP_MIN_ZOOM;
  }

  function radarZoomLevel(width, height) {
    const home = radarHomeLatLon();
    if (state.radarZoom) return Math.max(MAP_MIN_ZOOM, Math.min(MAP_MAX_ZOOM, state.radarZoom));
    return zoomForRange(home.lat, state.radarRange || 5, width, height);
  }

  function projectRadar(lat, lon, width, height, zoom) {
    const home = radarHomeLatLon();
    const origin = lonlatToWorld(home.lon, home.lat, zoom);
    const point = lonlatToWorld(lon, lat, zoom);
    return { x: width / 2 + (point.x - origin.x), y: height / 2 + (point.y - origin.y) };
  }

  function radarTileLayout(width, height, zoom) {
    const home = radarHomeLatLon();
    const origin = lonlatToWorld(home.lon, home.lat, zoom);
    const left = origin.x - width / 2;
    const top = origin.y - height / 2;
    const n = 2 ** zoom;
    const x0 = Math.floor(left / TILE_SIZE);
    const y0 = Math.floor(top / TILE_SIZE);
    const x1 = Math.floor((left + width - 1) / TILE_SIZE);
    const y1 = Math.floor((top + height - 1) / TILE_SIZE);
    const tiles = [];
    for (let ty = y0; ty <= y1; ty += 1) {
      if (ty < 0 || ty >= n) continue;
      for (let tx = x0; tx <= x1; tx += 1) {
        tiles.push({
          z: zoom,
          x: ((tx % n) + n) % n,
          y: ty,
          left: Math.round(tx * TILE_SIZE - left),
          top: Math.round(ty * TILE_SIZE - top),
        });
      }
    }
    return tiles;
  }

  function radarTileKey(tile) {
    return tile.z + "/" + tile.x + "/" + tile.y;
  }

  function trimRadarTiles(tiles) {
    const keep = {};
    (tiles || []).forEach((tile) => { keep[radarTileKey(tile)] = true; });
    const keys = Object.keys(radarTileImages);
    // A 5 mi view can need about 35 tiles. Keep the current view, and do not
    // drop tiles that are still on screen or the map reloads them forever.
    if (keys.length <= 96) return;
    keys.forEach((key) => {
      if (!keep[key]) delete radarTileImages[key];
    });
  }

  function requestRadarTiles(tiles) {
    tiles.forEach((tile) => {
      const key = radarTileKey(tile);
      if (Object.prototype.hasOwnProperty.call(radarTileImages, key)) return;
      const img = new Image();
      radarTileImages[key] = img;
      img.onload = () => { if (state.radarOpen) paintRadarMap(); };
      img.onerror = () => {
        radarTileImages[key] = null;
        const failed = tiles.filter((item) => radarTileImages[radarTileKey(item)] === null).length;
        if (failed >= Math.max(1, Math.ceil(tiles.length / 2))) state.radarMapOffline = true;
        if (state.radarOpen) paintRadarMap();
      };
      img.src = "/media/map-tile?z=" + tile.z + "&x=" + tile.x + "&y=" + tile.y;
    });
    trimRadarTiles(tiles);
  }

  function radarRangeButtons() {
    return [5, 10, 25, 50, 100].map((miles) => `<button type="button" data-act="radar-range" data-range="${miles}" class="${Number(state.radarRange) === miles ? "on" : ""}">${miles} mi</button>`).join("");
  }

  function radarRingLabel(miles) {
    const value = Number(miles);
    const text = Math.abs(value - Math.round(value)) < 0.05 ? String(Math.round(value)) : value.toFixed(1);
    return text + " mi";
  }

  function drawRangeRings(ctx, cx, cy, ringPx, rangeMi) {
    ctx.strokeStyle = "rgba(143,193,255,.45)";
    ctx.lineWidth = 2;
    [0.33, 0.66, 1].forEach((frac) => {
      const radius = ringPx * frac;
      ctx.beginPath();
      ctx.arc(cx, cy, radius, 0, Math.PI * 2);
      ctx.stroke();
      const label = radarRingLabel(Number(rangeMi) * frac);
      const lx = cx + 8;
      const ly = cy - radius + 18;
      ctx.font = "18px Inter, sans-serif";
      ctx.lineWidth = 4;
      ctx.strokeStyle = "rgba(8,16,24,.88)";
      ctx.strokeText(label, lx, ly);
      ctx.fillStyle = "#d7e6ff";
      ctx.fillText(label, lx, ly);
      ctx.strokeStyle = "rgba(143,193,255,.45)";
      ctx.lineWidth = 2;
    });
  }

  function openRadarMap() {
    state.radarOpen = true;
    state.radarMapOffline = false;
    if (!state.radarRange) state.radarRange = 5;
    const modal = document.getElementById("radarmap");
    modal.hidden = false;
    const place = (state.config && state.config.placeDetail) || "Cropton";
    modal.innerHTML = `<section class="glass sheet"><div class="head"><h2>Live radar · ${esc(place)}</h2><button class="close" type="button" data-act="radar-close">Close</button></div>
      <div class="ranges radar-ranges">${radarRangeButtons()}<button type="button" data-act="radar-zoom" data-dir="in" aria-label="Zoom in">+</button><button type="button" data-act="radar-zoom" data-dir="out" aria-label="Zoom out">−</button></div>
      <div class="graphwrap radarwrap"><canvas id="radar-canvas" width="1600" height="860"></canvas><div class="mapcredit">© OpenStreetMap</div></div>
      <div class="radarinfo" id="radarinfo"><div class="radarcopy">Tap an aircraft for details. Military traffic is shown in amber.</div></div></section>`;
    paintRadarMap();
    const canvas = document.getElementById("radar-canvas");
    if (canvas) canvas.addEventListener("pointerdown", onRadarTap);
    refreshRadarAircraft();
  }

  function closeRadarMap() {
    state.radarOpen = false;
    state.radarPick = "";
    Object.keys(radarTileImages).forEach((key) => { delete radarTileImages[key]; });
    const modal = document.getElementById("radarmap");
    if (modal) { modal.hidden = true; modal.innerHTML = ""; }
  }

  function refreshRadarAircraft() {
    const range = state.radarRange || 5;
    const q = qs();
    const extra = (q ? "&" : "?") + "range=" + encodeURIComponent(range);
    api("/api/radar" + q + extra).then((data) => {
      state.radar = data;
      if (state.radarOpen) paintRadarMap();
    }).catch(() => {});
  }

  function paintRadarFallback(ctx, w, h) {
    ctx.fillStyle = "#081018";
    ctx.fillRect(0, 0, w, h);
    const cx = w / 2;
    const cy = h / 2;
    const maxR = Math.min(w, h) * 0.42;
    drawRangeRings(ctx, cx, cy, maxR, Number(state.radarRange || 5));
    ctx.fillStyle = "#dbe2ef";
    ctx.font = "22px Inter, sans-serif";
    ctx.fillText((state.config && state.config.placeDetail) || "Cropton", cx + 10, cy - 10);
    ctx.fillStyle = "#8fc1ff";
    ctx.beginPath();
    ctx.arc(cx, cy, 6, 0, Math.PI * 2);
    ctx.fill();
    const aircraft = (state.radar && state.radar.aircraft) || [];
    const range = Number(state.radarRange || 5);
    aircraft.forEach((item) => {
      const dist = Number(item.distanceMi || 0);
      const bearing = Number(item.bearing || 0) * Math.PI / 180;
      const r = Math.min(maxR, (dist / range) * maxR);
      const x = cx + Math.sin(bearing) * r;
      const y = cy - Math.cos(bearing) * r;
      item._x = x;
      item._y = y;
      drawAircraftMark(ctx, item, x, y);
    });
  }

  function drawAircraftMark(ctx, item, x, y) {
    ctx.fillStyle = item.military ? "#f0b24a" : "#8fc1ff";
    ctx.beginPath();
    ctx.arc(x, y, item.military ? 9 : 7, 0, Math.PI * 2);
    ctx.fill();
    ctx.fillStyle = "#eef2f8";
    ctx.font = "16px Inter, sans-serif";
    ctx.fillText((item.military ? "MIL " : "") + (item.callsign || item.hex || ""), x + 12, y + 4);
  }

  function paintRadarMap() {
    const canvas = document.getElementById("radar-canvas");
    if (!canvas) return;
    const ctx = canvas.getContext("2d");
    const w = canvas.width;
    const h = canvas.height;
    if (state.radarMapOffline) {
      paintRadarFallback(ctx, w, h);
      return;
    }
    const zoom = radarZoomLevel(w, h);
    const tiles = radarTileLayout(w, h, zoom);
    requestRadarTiles(tiles);
    ctx.fillStyle = "#081018";
    ctx.fillRect(0, 0, w, h);
    let drawn = 0;
    ctx.filter = "invert(1) hue-rotate(180deg) brightness(0.72) contrast(1.05) saturate(0.55)";
    tiles.forEach((tile) => {
      const img = radarTileImages[radarTileKey(tile)];
      if (img && img.complete && img.naturalWidth) {
        ctx.drawImage(img, tile.left, tile.top, TILE_SIZE, TILE_SIZE);
        drawn += 1;
      }
    });
    ctx.filter = "none";
    if (!drawn && tiles.length && tiles.every((tile) => radarTileImages[radarTileKey(tile)] === null)) {
      state.radarMapOffline = true;
      paintRadarFallback(ctx, w, h);
      return;
    }
    const home = radarHomeLatLon();
    const origin = projectRadar(home.lat, home.lon, w, h, zoom);
    const ring = (state.radarRange || 5) / Math.max(1e-9, milesPerPixel(home.lat, zoom));
    drawRangeRings(ctx, origin.x, origin.y, ring, state.radarRange || 5);
    ctx.fillStyle = "#f4f7ff";
    ctx.beginPath();
    ctx.arc(origin.x, origin.y, 7, 0, Math.PI * 2);
    ctx.fill();
    ctx.strokeStyle = "#1b2740";
    ctx.lineWidth = 2;
    ctx.stroke();
    ctx.fillStyle = "#f4f7ff";
    ctx.font = "22px Inter, sans-serif";
    ctx.fillText((state.config && state.config.placeDetail) || "Cropton", origin.x + 12, origin.y - 10);
    const aircraft = (state.radar && state.radar.aircraft) || [];
    aircraft.forEach((item) => {
      if (item.lat == null || item.lon == null) return;
      const point = projectRadar(item.lat, item.lon, w, h, zoom);
      item._x = point.x;
      item._y = point.y;
      drawAircraftMark(ctx, item, point.x, point.y);
    });
  }

  function onRadarTap(event) {
    const canvas = event.currentTarget;
    const rect = canvas.getBoundingClientRect();
    const x = (event.clientX - rect.left) * (canvas.width / rect.width);
    const y = (event.clientY - rect.top) * (canvas.height / rect.height);
    const aircraft = (state.radar && state.radar.aircraft) || [];
    let best = null;
    let bestD = 42;
    aircraft.forEach((item) => {
      const d = Math.hypot((item._x || 0) - x, (item._y || 0) - y);
      if (d < bestD) { bestD = d; best = item; }
    });
    const info = document.getElementById("radarinfo");
    if (!info) return;
    if (!best) {
      info.innerHTML = `<div class="radarcopy">Tap an aircraft for details. Military traffic is shown in amber.</div>`;
      return;
    }
    const line = [best.military ? "MIL" : "", best.callsign, best.type, best.registration, best.altitudeFt != null ? best.altitudeFt + " ft" : "", best.speedMph != null ? best.speedMph + " mph" : "", best.distanceMi != null ? best.distanceMi + " mi " + (best.bearingLabel || "") : ""].filter(Boolean).join(" · ");
    info.innerHTML = `${aircraftShot(best, true)}<div class="radarcopy">${esc(line)}</div>`;
    armAircraftShot(info.querySelector('[data-home="radar-map-photo"]'), best);
  }

  function spotifyHomeCard(spot) {
    return `<section class="glass spot">
      <div class="ch">${icon("spotify", 28)} Spotify <span class="src" data-home="spot-device">${esc(spot.device || "This Pi")}</span></div>
      <div class="art" data-home="spot-art">${spot.art ? img(spot.art, "", "") : '<div class="album-title">Dales<br>Mornings</div>'}</div>
      <div class="sp"><div class="ti" data-home="spot-title">${esc(spot.title || "Nothing playing")}</div><div class="ar" data-home="spot-artist">${esc(spot.artist || spot.error || "Choose Dalewood Farm in the Spotify app")}</div></div>
      ${progressBar(spot)}
      <div class="ctrls">
        <button class="sbtn" type="button" data-act="spot" data-cmd="previous" aria-label="Previous">${icon("prev", 28)}</button>
        <button class="cbtn" type="button" data-act="spot" data-cmd="${spot.playing ? "pause" : "play"}" aria-label="${spot.playing ? "Pause" : "Play"}">${icon(spot.playing ? "pause" : "play", 34)}</button>
        <button class="sbtn" type="button" data-act="spot" data-cmd="next" aria-label="Next">${icon("next", 28)}</button>
      </div>
      <div class="vol">${icon("speaker", 24)}<input type="range" min="0" max="100" value="${Number(spot.volume || 0)}" data-act="volume" aria-label="Volume"><span data-home="spot-volume">${nice(spot.volume, 0)}%</span></div>
    </section>`;
  }

  function renderHome() {
    const w = state.weather || {};
    const clock = nowParts();
    const showSpot = featureOn("spotify");
    const showEufy = featureOn("eufy");
    const spot = showSpot ? (state.spotify || {}) : {};
    const cams = homeCameras();
    const events = showEufy ? eufyEvents() : [];
    const days = (w.daily || []).slice(0, 5);
    const place = (state.config && state.config.placeDetail) || "Cropton";
    view.className = "";
    view.innerHTML = `<div class="main${showSpot ? "" : " no-spotify"}${showEufy ? "" : " no-eufy"}">
      <div class="top"><div class="row"><div class="clock" data-clock>${esc(clock.time)}</div><div class="date"><span data-home="weekday">${esc(clock.weekday)}</span><br><span data-home="day">${esc(clock.day)}</span></div></div>
        <div class="chips">
          <button class="chip glass" type="button" data-go="weather">${icon("rain", 36)} <span data-home="chip-temp">${nice(w.temp, 0)}°</span> <small data-home="chip-cond">${esc(w.condition || "Weather")} · ${esc(place)}</small></button>
          <button class="chip glass" type="button" data-go="birds">${icon("bird", 34)} <span data-home="chip-birds">${esc(state.birds && state.birds.today != null ? state.birds.today : "—")}</span> <small>birds today</small></button>
          ${showEufy ? `<button class="chip glass" type="button" data-go="eufy">${icon("bell", 32)} <span data-home="chip-eufy">${events.length || ""}</span> <small>Eufy</small></button>` : ""}
        </div></div>
      <div class="grid">
        <section class="glass wx">
          <div class="ch">${icon("cloud", 28)} Weather <span class="src" data-home="wx-src">${esc(weatherSource(w))}</span></div>
          <p class="empty" data-home="wx-error"${w.error && !w.ok ? "" : " hidden"}>${esc(w.error && !w.ok ? w.error : "")}</p>
          <div class="wtop"><div class="tmp" data-home="wx-temp">${nice(w.temp)}°</div>
            <div style="margin-left:auto;text-align:right"><div class="cond" data-home="wx-cond">${icon(conditionIcon(w.icon), 36)} ${esc(w.condition || "Live")}</div>
            <div class="sub" data-home="wx-feels">Feels like ${nice(w.feels)}°</div><div class="sub" data-home="wx-hl">H ${nice(w.high, 0)}° · L ${nice(w.low, 0)}°</div></div></div>
          <div class="windrow"><div data-home="compass">${compass(w.windDeg)}</div>
            <div><div class="k">Wind · <span data-home="wind-dir">${esc(w.windDir || "")}</span></div><div class="v"><span data-home="wind-speed">${nice(w.windSpeed, 0)}</span> <small>km/h</small></div><div class="k">Gusts</div><div class="v"><span data-home="wind-gust">${nice(w.windGust, 0)}</span> <small>km/h</small></div></div>
            <div style="margin-left:auto;text-align:right"><div class="k">Rain rate</div><div class="v"><span data-home="rain-rate">${nice(w.rainRate)}</span> <small>mm/h</small></div><div class="k">Solar</div><div class="v"><span data-home="solar">${nice(w.solar, 0)}</span> <small>W/m²</small></div></div>
          </div>
          <div class="wgrid">
            ${statMini("rain", "Rain today", nice(w.rainToday) + " mm", "rain-today")}
            ${statMini("thermo", "Indoor", nice(w.indoorTemp) + "°", "indoor")}
          </div>
          <div class="fc" data-home="forecast">${forecastHtml(days)}</div>
        </section>
        ${radarHomeCard()}
        <section class="glass cams">
          <div class="ch">${icon("camera", 28)} Cameras <span class="src" data-home="cam-src">${cams.length === 1 ? "1 still" : cams.length + " stills"}</span></div>
          ${homeGrid(cams)}
        </section>
        <div class="side">
          ${showSpot ? spotifyHomeCard(spot) : ""}
          <section class="glass bird">
            <div class="ch">${icon("bird", 28)} Birdy <span class="src">Latest</span></div>
            <div data-home="bird-body">${birdHomeBody()}</div>
          </section>
        </div>
        ${showEufy ? `<section class="glass bottom">
          <div class="ch">${icon("shield", 28)} Eufy · recent motion <span class="src">SoloCam S340 · HomeBase</span></div>
          <div class="evs">${events.map((ev) => `<button class="ev" type="button" data-go="eufy">${ev.image ? img(ev.image, "", ev.name) : ""}<div><div class="n">${esc(ev.name)}</div><div class="s">${esc(ev.detail)}</div></div></button>`).join("") || '<p class="empty">Open Eufy to see the latest picture. Eufy does not share those pictures without signing in.</p>'}</div>
        </section>` : ""}
      </div></div>`;
    if (state.previewFresh) state.previewAt = Date.now();
    state.previewFresh = false;
    if (!state.previewAt) state.previewAt = Date.now();
    state.homeLayout = (showSpot ? "s" : "") + (showEufy ? "e" : "");
    state.homeCamCount = cams.length;
    armHomeStillLoads();
    const birdBody = document.querySelector('[data-home="bird-body"]');
    if (birdBody) birdBody.dataset.sig = birdSig();
    const forecast = document.querySelector('[data-home="forecast"]');
    if (forecast) forecast.dataset.sig = forecastSig(days);
    const cond = document.querySelector('[data-home="wx-cond"]');
    if (cond) cond.dataset.sig = (w.icon || "") + "|" + (w.condition || "");
    const rose = document.querySelector('[data-home="compass"]');
    if (rose) rose.dataset.deg = String(w.windDeg || 0);
    armRadarPhotos();
  }

  function setText(key, text) {
    const el = document.querySelector('[data-home="' + key + '"]');
    if (!el || el.textContent === text) return;
    el.textContent = text;
  }

  function patchHome() {
    if (state.route !== "home") return;
    const root = document.querySelector("#view .main");
    if (!root) return;
    const layout = (featureOn("spotify") ? "s" : "") + (featureOn("eufy") ? "e" : "");
    if (layout !== state.homeLayout) {
      state.force = true;
      applyRoute();
      return;
    }
    const w = state.weather || {};
    const clock = nowParts();
    const place = (state.config && state.config.placeDetail) || "Cropton";
    const days = (w.daily || []).slice(0, 5);
    setText("weekday", clock.weekday);
    setText("day", clock.day);
    setText("chip-temp", nice(w.temp, 0) + "°");
    setText("chip-cond", (w.condition || "Weather") + " · " + place);
    setText("chip-birds", state.birds && state.birds.today != null ? String(state.birds.today) : "—");
    if (featureOn("eufy")) setText("chip-eufy", String(eufyEvents().length || ""));
    setText("wx-src", weatherSource(w));
    const err = document.querySelector('[data-home="wx-error"]');
    if (err) {
      const show = !!(w.error && !w.ok);
      err.hidden = !show;
      if (show && err.textContent !== w.error) err.textContent = w.error;
    }
    setText("wx-temp", nice(w.temp) + "°");
    setText("wx-feels", "Feels like " + nice(w.feels) + "°");
    setText("wx-hl", "H " + nice(w.high, 0) + "° · L " + nice(w.low, 0) + "°");
    const cond = document.querySelector('[data-home="wx-cond"]');
    const condSig = (w.icon || "") + "|" + (w.condition || "");
    if (cond && cond.dataset.sig !== condSig) {
      cond.dataset.sig = condSig;
      cond.innerHTML = icon(conditionIcon(w.icon), 36) + " " + esc(w.condition || "Live");
    }
    const rose = document.querySelector('[data-home="compass"]');
    const deg = String(w.windDeg || 0);
    if (rose && rose.dataset.deg !== deg) {
      rose.dataset.deg = deg;
      rose.innerHTML = compass(w.windDeg);
    }
    setText("wind-dir", w.windDir || "");
    setText("wind-speed", nice(w.windSpeed, 0));
    setText("wind-gust", nice(w.windGust, 0));
    setText("rain-rate", nice(w.rainRate));
    setText("solar", nice(w.solar, 0));
    setText("rain-today", nice(w.rainToday) + " mm");
    setText("indoor", nice(w.indoorTemp) + "°");
    patchRadarHome();
    const forecast = document.querySelector('[data-home="forecast"]');
    const fcSig = forecastSig(days);
    if (forecast && forecast.dataset.sig !== fcSig) {
      forecast.dataset.sig = fcSig;
      forecast.innerHTML = forecastHtml(days);
    }
    const birdBody = document.querySelector('[data-home="bird-body"]');
    const birdsNow = birdSig();
    if (birdBody && birdBody.dataset.sig !== birdsNow) {
      birdBody.dataset.sig = birdsNow;
      birdBody.innerHTML = birdHomeBody();
    }
    const cams = homeCameras();
    if (cams.length !== state.homeCamCount || document.querySelectorAll(".home-still .feed").length !== cams.length) {
      state.force = true;
      applyRoute();
      return;
    }
    setText("cam-src", cams.length === 1 ? "1 still" : cams.length + " stills");
    cams.forEach((cam, index) => {
      setText("cam-label-" + index, homeCameraName(cam, index));
      const image = document.querySelector('.home-still img[data-home-cam="' + index + '"]');
      if (!image || !cam || !cam.id || image.dataset.preview === cam.id) return;
      image.dataset.preview = cam.id;
      image.alt = cam.name || "";
      if (!state.demo) image.src = previewUrl(cam.id, false);
    });
    patchSpotify();
  }

  function patchSpotify() {
    if (!featureOn("spotify")) return;
    const card = document.querySelector("#view .spot");
    if (!card) return;
    const spot = state.spotify || {};
    const sig = [spot.title, spot.artist, spot.playing, spot.volume, Math.round((spot.progress || 0) * 100), spot.device, spot.art, spot.error].join("|");
    if (card.dataset.sig === sig) return;
    card.dataset.sig = sig;
    setText("spot-device", spot.device || "This Pi");
    setText("spot-title", spot.title || "Nothing playing");
    setText("spot-artist", spot.artist || spot.error || "Choose Dalewood Farm in the Spotify app");
    setText("spot-volume", nice(spot.volume, 0) + "%");
    const art = card.querySelector("[data-home=spot-art]");
    if (art) art.innerHTML = spot.art ? img(spot.art, "", "") : '<div class="album-title">Dales<br>Mornings</div>';
    const bar = card.querySelector(".prog i");
    if (bar) bar.style.width = Math.max(0, Math.min(100, (spot.progress || 0) * 100)) + "%";
    const play = card.querySelector(".cbtn");
    if (play && document.activeElement !== play) {
      play.dataset.cmd = spot.playing ? "pause" : "play";
      play.setAttribute("aria-label", spot.playing ? "Pause" : "Play");
      play.innerHTML = icon(spot.playing ? "pause" : "play", 34);
    }
    const vol = card.querySelector("[data-act=volume]");
    if (vol && document.activeElement !== vol) vol.value = String(Number(spot.volume || 0));
  }

  function statMini(name, label, value, key) {
    const attr = key ? ` data-home="${key}"` : "";
    return `<div class="ws">${icon(name, 28)}<div><div class="k">${esc(label)}</div><div class="v"${attr}>${value}</div></div></div>`;
  }
  function progressBar(spot) {
    const width = Math.max(0, Math.min(100, (spot.progress || 0) * 100));
    return `<div class="prog"><i style="width:${width}%"></i><input type="range" min="0" max="1000" value="${Math.round((spot.progress || 0) * 1000)}" data-act="seek" aria-label="Position in the song"></div>`;
  }

  function eufyEvents() {
    if (state.demo) {
      return [
        { name: "Driveway", detail: "Person · 14:41", image: "/assets/drive.jpg" },
        { name: "Field Gate", detail: "Vehicle · 13:22", image: "/assets/gate.jpg" },
        { name: "Barn Side", detail: "Motion · 06:58", image: "/assets/barnside.jpg" },
      ];
    }
    const names = String((state.config && state.config.eufy && state.config.eufy.names) || "").split(/\n+/).map((s) => s.trim()).filter(Boolean);
    return (names.length ? names : ["Eufy"]).slice(0, 3).map((name) => ({ name, detail: "Open Eufy for the latest picture", image: "" }));
  }

  function renderWeather() {
    const w = state.weather || {};
    view.className = "";
    const hours = w.hourly || [];
    const days = w.daily || [];
    view.innerHTML = `<div class="page">${pageHead("Weather", ((state.config && state.config.placeDetail) || "Cropton") + " · your Ecowitt station")}
      <div class="wxpage">
        <section class="glass outsidecard">
          <div class="ch">Outside now <span class="src">${esc(w.updated ? "Updated " + w.updated : "")}</span></div>
          ${w.error && !w.ok ? `<p class="empty">${esc(w.error)}</p>` : ""}
          <div class="row" style="gap:28px;margin-top:8px"><div class="bigtemp">${nice(w.temp)}°</div>
            <div><div class="condline">${icon(conditionIcon(w.icon), 42)} ${esc(w.condition || "")}</div>
            <div class="sub">Feels like ${nice(w.feels)}°</div><div class="sub">Dew point ${nice(w.dew)}°</div></div></div>
          <div class="pills">
            <div class="pill"><div class="k">High</div><div class="v">${nice(w.highExact != null ? w.highExact : w.high)}°</div></div>
            <div class="pill"><div class="k">Low</div><div class="v">${nice(w.lowExact != null ? w.lowExact : w.low)}°</div></div>
            <div class="pill"><div class="k">Sunrise</div><div class="v">${esc(w.sunrise || "—")}</div></div>
            <div class="pill"><div class="k">Sunset</div><div class="v">${esc(w.sunset || "—")}</div></div>
            <div class="pill"><div class="k">Indoor</div><div class="v">${nice(w.indoorTemp)}°</div></div>
          </div>
          <div class="spark">${spark(w.history)}</div>
        </section>
        <div class="wxmid">
          <section class="glass windcard tapstat" data-act="wx-graph" data-metric="wind"><div class="ch">Wind <span class="src">Tap for graph</span></div>
            <div class="windbody">${compass(w.windDeg)}
              <div class="windfacts"><div><span class="k">Direction</span><b>${esc(w.windDir || "—")}</b></div><div><span class="k">Speed</span><b>${nice(w.windSpeed, 0)}</b><small> km/h</small></div><div><span class="k">Gust</span><b>${nice(w.windGust, 0)}</b><small> km/h</small></div></div>
            </div>
          </section>
          <div class="stattiles">
            ${statTile("Temperature", nice(w.temp) + "°", "temp")}
            ${statTile("Rain today", nice(w.rainToday) + " mm", "rain")}
            ${statTile("Humidity", nice(w.humidity, 0) + "%")}
            ${statTile("Rain rate", nice(w.rainRate) + " mm/h")}
            ${statTile("Pressure", nice(w.pressure, 0) + " hPa")}
            ${statTile("UV index", (w.uv == null ? "—" : nice(w.uv, 0)) + (w.uvLabel ? " · " + w.uvLabel : ""))}
            ${statTile("Solar", nice(w.solar, 0) + " W/m²")}
            ${statTile("Indoor humidity", nice(w.indoorHumidity, 0) + "%")}
          </div>
        </div>
        <section class="glass hours"><div class="ch">Next hours <span class="src">Forecast</span></div>
          <div class="hourrow">${hours.map((hour) => `<div><div class="hlab">${esc(hour.label)}</div><div class="hico">${icon(conditionIcon(hour.code), 42)}</div><div class="t">${nice(hour.temp, 0)}°</div><div class="mm">${hour.rain ? nice(hour.rain) + " mm" : ""}</div></div>`).join("")}</div>
        </section>
        <section class="glass fiveday"><div class="ch">5-day forecast <span class="src">${esc((w.forecastSource || "Met Office") === "metoffice" ? "Met Office" : "Met Office UK")}</span></div>
          <div class="daylist">${days.map((day) => `<div class="dayline"><div class="daymain"><span class="nm">${esc(day.label)}</span>${icon(conditionIcon(day.code), 40)}<span class="tx">${esc(day.text || "")}</span><span class="hl"><b>${nice(day.high, 0)}°</b><span>${nice(day.low, 0)}°</span></span></div><div class="meta">${day.rainChance != null ? esc(day.rainChance) + "% rain" : ""}${day.rain != null ? " · " + nice(day.rain) + " mm" : ""}${day.wind != null ? " · " + esc(day.windDir || "") + " " + nice(day.wind, 0) + " km/h" : ""}</div></div>`).join("")}</div>
        </section>
      </div></div>`;
  }
  function statTile(label, value, metric) {
    const tap = metric ? ` tap" data-act="wx-graph" data-metric="${esc(metric)}` : "";
    return `<section class="glass stat${tap}"><div class="k">${esc(label)}${metric ? " · graph" : ""}</div><div class="v">${value}</div></section>`;
  }

  function renderCameras() {
    const cams = state.cameras.length ? state.cameras : [{ name: "Yard" }, { name: "Lower Barn" }, { name: "Cattle Shed" }];
    const cam = cams[state.camIndex] || cams[0];
    view.className = "";
    const main = state.grid
      ? `<div class="thumbs cam-picture" style="display:grid;grid-template-columns:1fr 1fr;height:100%">${cams.map((item, i) => thumb(item, i)).join("")}${dayNightBar("float")}${qualityBar("float")}</div>`
      : `<div class="stagecam cam-picture" id="main-stage">${img(camPicture(cam, state.camIndex, "sub"), CAM_IMG[state.camIndex % 3], cam.name)}<video id="main-video" autoplay playsinline muted disablepictureinpicture controlslist="nofullscreen" style="display:none"></video><div class="cap">${esc(cam.name || "Camera")}${cam.model ? " · " + esc(cam.model) : ""}</div>${dayNightBar("float")}${qualityBar("float")}${fsPad()}</div>`;
    view.innerHTML = `<div class="page">${pageHead("Cameras", "Hikvision PTZ · " + cams.length + " on the network")}
      <div class="campage">
        ${main}
        <section class="glass ptzcard">
          <div class="ch">Pan, tilt and zoom <span class="src">${esc(cam.name || "")}</span></div>
          <div class="pad">
            <span></span><button type="button" data-ptz="0,1,0" aria-label="Tilt up">${icon("up", 32)}</button><span></span>
            <button type="button" data-ptz="-1,0,0" aria-label="Pan left">${icon("left", 32)}</button>
            <button class="home" type="button" data-act="preset" data-preset="1">HOME</button>
            <button type="button" data-ptz="1,0,0" aria-label="Pan right">${icon("right", 32)}</button>
            <span></span><button type="button" data-ptz="0,-1,0" aria-label="Tilt down">${icon("down", 32)}</button><span></span>
          </div>
          <div class="zoomrow">
            <button class="zbtn" type="button" data-ptz="0,0,-1">Zoom out</button>
            <button class="zbtn" type="button" data-ptz="0,0,1">Zoom in</button>
          </div>
          <div class="speed"><span>Speed</span><input id="ptz-speed" type="range" min="10" max="80" value="40" aria-label="Move speed"></div>
          <div class="tools">
            <button class="tool" type="button" data-act="snapshot">Snapshot</button>
            <button class="tool" type="button" data-act="fullscreen">${document.body.classList.contains("cam-expanded") ? "Exit" : "Fill the screen"}</button>
            <button class="tool" type="button" data-act="grid">${state.grid ? "One camera" : "All cameras"}</button>
          </div>
          <div class="ch">Picture quality</div>
          ${qualityBar("panel")}
          <div class="ch">Day or night</div>
          ${dayNightBar("panel")}
          <p class="hint" id="daynight-msg"></p>
          <p class="hint">Hold an arrow to move the camera. Let go and it stops. Arrow keys do the same.</p>
        </section>
        <div class="thumbs">${cams.map((item, i) => thumb(item, i)).join("")}</div>
      </div></div>`;
    if (!state.demo && !state.grid && cam && cam.id) startPlayer(cam, liveProfile());
    loadDayNight(cam && cam.id);
    paintQuality();
  }

  function qualityBar(where) {
    const lightOn = state.camQuality === "light" ? " on" : "";
    const medOn = state.camQuality === "med" ? " on" : "";
    const hdOn = state.camQuality === "hd" ? " on" : "";
    return `<div class="quality ${where === "float" ? "quality-float" : ""}"><button type="button" data-act="quality" data-quality="light" class="${lightOn.trim()}">Light</button><button type="button" data-act="quality" data-quality="med" class="${medOn.trim()}">Med</button><button type="button" data-act="quality" data-quality="hd" class="${hdOn.trim()}">HD</button></div>`;
  }

  function paintQuality() {
    document.querySelectorAll("[data-act=quality]").forEach((btn) => {
      btn.classList.toggle("on", btn.dataset.quality === state.camQuality);
    });
  }

  function fsPad() {
    return `<div class="fs-controls">
      <div class="fs-pad" aria-label="Move the camera">
        <span></span><button type="button" data-ptz="0,1,0" aria-label="Tilt up">${icon("up", 34)}</button><span></span>
        <button type="button" data-ptz="-1,0,0" aria-label="Pan left">${icon("left", 34)}</button>
        <span></span>
        <button type="button" data-ptz="1,0,0" aria-label="Pan right">${icon("right", 34)}</button>
        <span></span><button type="button" data-ptz="0,-1,0" aria-label="Tilt down">${icon("down", 34)}</button><span></span>
      </div>
      <div class="fs-zoom" aria-label="Zoom the camera">
        <button type="button" data-ptz="0,0,1" aria-label="Zoom in">+</button>
        <button type="button" data-ptz="0,0,-1" aria-label="Zoom out">−</button>
      </div>
    </div>`;
  }

  function dayNightBar(where) {
    const buttons = [["day", "Day"], ["night", "Night"], ["auto", "Auto"]].map(([mode, label]) => `<button type="button" data-act="daynight" data-mode="${mode}">${label}</button>`).join("");
    return `<div class="daynight ${where === "float" ? "daynight-float" : ""}">${buttons}</div>`;
  }

  function paintDayNight(mode) {
    document.querySelectorAll("[data-act=daynight]").forEach((btn) => btn.classList.toggle("on", btn.dataset.mode === mode));
  }

  function loadDayNight(id) {
    if (state.demo || !id) {
      paintDayNight(state.dayNight || "");
      return;
    }
    api("/cam/api/cameras/" + encodeURIComponent(id) + "/daynight").then((data) => {
      state.dayNight = data.mode || "";
      if (state.route === "cameras") paintDayNight(state.dayNight);
    }).catch((err) => {
      const msg = document.getElementById("daynight-msg");
      if (msg) msg.textContent = err.message;
    });
  }

  function thumb(cam, index) {
    return `<button class="feed ${index === state.camIndex ? "on" : ""}" type="button" data-act="pick-cam" data-cam="${index}">${img(camStill(cam, index), CAM_IMG[index % 3], cam.name)}<div class="shade"></div><div class="live"><b></b>LIVE</div><div class="lbl">${esc(cam.name || "Camera")}</div></button>`;
  }

  function renderSpotify() {
    if (!featureOn("spotify")) return;
    const spot = state.spotify || {};
    view.className = "";
    const devices = spot.devices || [];
    view.innerHTML = `<div class="page">${pageHead("Spotify", spot.device ? "Playing on " + spot.device : "Dalewood Farm speaker")}
      <div class="spotpage"><section class="glass card spot">
        <div class="art" style="width:280px;height:280px">${spot.art ? img(spot.art, "", spot.album) : '<div class="album-title">Dales<br>Mornings</div>'}</div>
        <div class="sp"><div class="ti">${esc(spot.title || "Nothing playing")}</div><div class="ar">${esc(spot.artist || "")}</div><div class="ar">${esc(spot.album || "")}</div></div>
        ${spot.error ? `<p class="empty">${esc(spot.error)}</p>` : ""}
        ${progressBar(spot)}
        <div class="ctrls">
          <button class="sbtn" type="button" data-act="spot" data-cmd="previous" aria-label="Previous">${icon("prev", 32)}</button>
          <button class="cbtn" type="button" data-act="spot" data-cmd="${spot.playing ? "pause" : "play"}" aria-label="${spot.playing ? "Pause" : "Play"}">${icon(spot.playing ? "pause" : "play", 40)}</button>
          <button class="sbtn" type="button" data-act="spot" data-cmd="next" aria-label="Next">${icon("next", 32)}</button>
        </div>
        <div class="vol">${icon("speaker", 26)}<input type="range" min="0" max="100" value="${Number(spot.volume || 0)}" data-act="volume" aria-label="Volume"><span>${nice(spot.volume, 0)}%</span></div>
        <div class="devices">${devices.map((d) => `<button type="button" class="${d.isActive ? "on" : ""}" data-act="transfer" data-device="${esc(d.id)}">${esc(d.name)}</button>`).join("")}</div>
        <div class="actions" style="justify-content:center"><button class="primary" type="button" data-act="play-here">Play on this Pi</button></div>
      </section></div></div>`;
  }

  function unloadHeavy() {
    document.querySelectorAll("#view iframe").forEach((frame) => {
      frame.src = "about:blank";
      frame.remove();
    });
  }

  function renderEufy() {
    if (!featureOn("eufy")) return;
    view.className = "";
    const url = (state.config && state.config.eufy && state.config.eufy.url) || "https://mysecurity.eufylife.com";
    if (state.demo) {
      view.innerHTML = `<div class="framewrap"><iframe title="Eufy Security" src="/demo/eufy.html"></iframe></div>`;
      return;
    }
    // The real Eufy site is only created while this page is open, and only after
    // Open is tapped. Leaving the page removes it. It is not loaded on the home screen.
    view.innerHTML = `<div class="page"><div class="frame-fallback glass"><h2>Eufy Security</h2><p>Eufy stays closed until you open it, so this Pi has memory left for the rest of the farm screen.</p><button class="go" type="button" id="open-eufy">Open Eufy Security</button></div><div class="framewrap" id="eufy-slot" hidden></div>`;
    document.getElementById("open-eufy").onclick = () => {
      const slot = document.getElementById("eufy-slot");
      if (!slot) return;
      document.querySelector("#view .page").hidden = true;
      slot.hidden = false;
      slot.innerHTML = `<iframe title="Eufy Security" src="${esc(url)}"></iframe>`;
    };
  }

  function birdNotes() {
    const notes = (state.birds && state.birds.notifications) || [];
    if (notes.length) return notes;
    return ((state.birds && state.birds.birds) || []).map((bird) => ({
      name: bird.name,
      scientificName: bird.scientificName,
      confidence: bird.confidence,
      time: bird.time,
      title: (bird.name || "Bird") + " heard",
      body: bird.place || "",
      image: bird.image,
    }));
  }

  function hideKeyboard() {
    if (window.DalewoodKeyboard && window.DalewoodKeyboard.hide) window.DalewoodKeyboard.hide();
  }

  function birdySearchHeld() {
    const input = document.getElementById("birdy-q");
    return !!(input && (document.activeElement === input || (state.birdQuery || "").trim() || state.birdPhoto));
  }

  function birdFeedHtml() {
    const notes = birdNotes();
    if (!notes.length) return `<p class="empty">${esc((state.birds && state.birds.error) || "Waiting for Birdy notifications.")}</p>`;
    return notes.map((note) => `<div class="note">${birdPhoto(note)}<div><div class="nm">${esc(note.name)}</div><div class="bd">${esc(note.title || note.body || "")}</div></div><div class="tm">${esc(note.time || "")}${note.confidence != null ? "<br>" + note.confidence + "%" : ""}</div></div>`).join("");
  }

  function birdWhen(row) {
    return [row.date, row.time].filter(Boolean).join(" · ");
  }

  function birdResultHtml(row) {
    const sci = row.scientificName ? `<div class="sci">${esc(row.scientificName)}</div>` : "";
    const conf = row.confidence == null ? "" : row.confidence + "%";
    const heard = row.lastHeard ? "Last heard " + row.lastHeard : "";
    const count = row.count == null ? "" : row.count + (row.count === 1 ? " detection" : " detections");
    const meta = [heard, count].filter(Boolean).join(" · ");
    const photo = birdPhoto(row);
    const viewBtn = row.image ? `<button class="ghost birdyview" type="button" data-act="view-bird" data-image="${esc(row.image)}" data-name="${esc(row.name || "Bird")}">View</button>` : "";
    const playBtn = row.audio ? `<button class="ghost birdyplay" type="button" data-act="play-bird" data-audio="${esc(row.audio)}">Play clip</button>` : "";
    return `<div class="note birdyhit">${photo}<div class="who"><div class="nm">${esc(row.name || "Bird")}</div>${sci}<div class="bd">${esc(meta || row.title || row.body || row.place || "")}</div></div><div class="tm">${esc(birdWhen(row))}${conf ? "<br>" + esc(conf) : ""}</div><div class="acts">${viewBtn}${playBtn}</div></div>`;
  }

  function birdSearchHtml() {
    const payload = state.birdSearch;
    const rows = (payload && payload.results) || [];
    if (!payload) return `<p class="empty">Looking up birds…</p>`;
    if (!rows.length) return `<p class="empty">${esc(payload.error || ((state.birdQuery || "").trim() ? "No birds match that search." : ((state.birds && state.birds.error) || "Waiting for Birdy notifications.")))}</p>`;
    return rows.map(birdResultHtml).join("");
  }

  function paintBirdSearch() {
    const box = document.querySelector("#view .birdy-results");
    if (!box) return;
    const title = box.querySelector(".ch");
    const label = (state.birdQuery || "").trim() ? "Search results" : "Recent detections";
    if (title) title.textContent = label;
    const body = box.querySelector(".birdyhits");
    if (body) body.innerHTML = birdSearchHtml();
    refreshScrollHelp();
  }

  function loadBirdySearch(query) {
    const q = String(query || "");
    state.birdQuery = q;
    const extra = (qs() ? "&" : "?") + "q=" + encodeURIComponent(q);
    api("/api/birdy/search" + qs() + extra).then((data) => {
      if (state.route !== "birds" || state.birdyFrame) return;
      if ((state.birdQuery || "") !== q) return;
      state.birdSearch = data;
      paintBirdSearch();
    }).catch((err) => {
      if (state.route !== "birds" || state.birdyFrame) return;
      state.birdSearch = { ok: false, results: [], error: err.message || "Birdy search did not answer." };
      paintBirdSearch();
    });
  }

  let birdSearchTimer = 0;
  function queueBirdySearch(query) {
    state.birdQuery = query;
    clearTimeout(birdSearchTimer);
    birdSearchTimer = setTimeout(() => loadBirdySearch(query), 220);
  }

  function renderBirds() {
    const url = (state.config && state.config.birdnet && state.config.birdnet.url) || "";
    view.className = "";
    if (state.birdyFrame && (state.demo || url)) {
      const frame = state.demo
        ? `<div class="frame-fallback glass"><h2>Birdy</h2><p>This preview stands in for the Birdy app. On the farm screen this opens the Birdy page.</p></div>`
        : `<iframe title="Birdy" src="${esc(url)}" allow="autoplay"></iframe>`;
      view.innerHTML = `<div class="framewrap">${frame}<button class="birdy-back primary" type="button" data-act="close-birdy">Back to Birdy Search</button></div>`;
      return;
    }
    const today = state.birds && state.birds.today;
    view.innerHTML = `<div class="page birdyland">${pageHead("Birdy", state.demo ? "Search birds · preview" : "Search detections")}
      <div class="birdybar glass">
        <label class="birdysearch">Search birds
          <input id="birdy-q" name="q" type="search" value="${esc(state.birdQuery || "")}" placeholder="Robin, Barn Owl, Tyto alba" autocomplete="off" enterkeyhint="search">
        </label>
        <button class="ghost birdyclear" type="button" data-act="clear-birdy">Clear</button>
        <button class="primary openbirdy" type="button" data-act="open-birdy">Open Birdy App</button>
      </div>
      <p class="hint birdyhint">${today != null ? today + " detections today. Search by common name or scientific name." : "Search by common name or scientific name. Recent detections show while the box is empty."}</p>
      <section class="glass birdlist birdfeed birdy-results"><div class="ch">${(state.birdQuery || "").trim() ? "Search results" : "Recent detections"}</div>
        <div class="birdyhits">${birdSearchHtml()}</div>
      </section>
      <audio id="birdy-audio" preload="none"></audio>
      ${state.birdPhoto ? `<div class="birdy-photo glass"><img src="${esc(state.birdPhoto.image)}" alt="${esc(state.birdPhoto.name)}"><button class="primary" type="button" data-act="close-bird-photo">Close</button></div>` : ""}
    </div>`;
    loadBirdySearch(state.birdQuery || "");
  }

  function field(label, name, value, type, wide) {
    const inputType = type || "text";
    return `<label class="field ${wide ? "wide" : ""}">${esc(label)}<input name="${esc(name)}" type="${esc(inputType)}" value="${esc(value ?? "")}" autocomplete="off"></label>`;
  }

  function hostCaps() {
    return state.system || {};
  }

  function piControls() {
    const caps = hostCaps();
    if (state.demo) return true;
    if (caps.docker) return false;
    if (caps.piHardware === false) return false;
    return true;
  }

  function renderSettings() {
    const cfg = state.config || {};
    const eco = cfg.ecowitt || {};
    const spot = cfg.spotify || {};
    const drive = cfg.drive || {};
    const display = cfg.display || {};
    const cams = cfg.cameras || [];
    view.className = "scroll";
    const onPi = piControls();
    view.innerHTML = `<div class="page">${pageHead("Settings", onPi ? "Saved on this Pi only" : "Saved on this NAS only")}
      <form class="settings" id="settings-form">
        ${card("Weather station", "The API key and the station MAC are the two things to type. The Ecowitt cloud also asks for an Application Key: on ecowitt.net open your profile, then Private Center, and copy it. If the gateway box is on this Wi-Fi, the dashboard finds it and uses it with no keys.", `
          <div class="fields">
            ${field("API key", "apiKey", eco.apiKey, "text", true)}
            ${field("Station MAC address", "mac", eco.mac)}
            ${field("Application key (ecowitt.net → profile → Private Center)", "applicationKey", eco.applicationKey, "text", true)}
            ${field("Gateway IP, only if it was not found on its own", "gatewayIp", eco.gatewayIp)}
            ${field("Met Office DataHub key, only if you have one (optional)", "metofficeKey", (cfg.metoffice || {}).apiKey, "password", true)}
          </div>`)}
        ${card("Spotify and Eufy", "Both are hidden until you tick a box and tap Save. Sign-in details stay on this Pi, and the terminal command for a Spotify Client ID still works.", `
          <label class="check"><input type="checkbox" name="feature-spotify" ${featureOn("spotify") ? "checked" : ""}> Show Spotify</label>
          <label class="check"><input type="checkbox" name="feature-eufy" ${featureOn("eufy") ? "checked" : ""}> Show Eufy</label>`)}
        ${featureOn("spotify") ? card("Spotify", "Create a free app at developer.spotify.com. Set the redirect address to http://127.0.0.1:8090/api/spotify/callback . The Pi also shows up in the Spotify app as a speaker called Dalewood Farm. That part needs Spotify Premium, which you have.", `
          <div class="fields">
            ${field("Client ID", "clientId", spot.clientId)}
            ${field("Client secret, if Spotify gave you one", "clientSecret", spot.clientSecret, "password")}
          </div>
          <div class="actions"><button class="primary" type="button" data-act="spotify-login">Sign in to Spotify</button><button class="ghost" type="button" data-act="spotify-logout">Sign out</button></div>`) : ""}
        ${card("Cameras", "The three dome cameras are filled in. Type each camera’s password. The username is usually admin. Leave the ports as they are (web 80, picture 554).", camFields(cams))}
        ${card("Screensaver photos", "In Google Drive, share a folder as anyone with the link can view, then paste the link here. Or put pictures in a folder on the Pi.", `
          <div class="fields">
            ${field("Google Drive folder link", "driveFolder", drive.folder, "text", true)}
            ${field("Google API key, only if the link on its own does not work", "driveKey", drive.apiKey, "text", true)}
            ${field("Folder on this Pi", "localDir", drive.localDir || "")}
            ${field("Seconds each photo stays on screen", "slideSeconds", slideSeconds(), "number")}
          </div>`)}
        ${card("Birdy", "Birdy opens a search screen for recent detections. Open Birdy App from that page if you want the full Birdy dashboard.", `
          <div class="fields">
            ${field("BirdNET address", "birdUrl", (cfg.birdnet || {}).url, "text", true)}
          </div>`)}
        ${featureOn("eufy") ? card("Eufy", "Eufy opens Eufy’s own website. You sign in once on this screen and it remembers.", `
          <div class="fields">
            ${field("Eufy website", "eufyUrl", (cfg.eufy || {}).url, "text", true)}
            <label class="field wide">Names for the Eufy cameras on the home screen<textarea name="eufyNames">${esc((cfg.eufy || {}).names || "")}</textarea></label>
          </div>`) : ""}
        ${card("Screen", onPi ? "The pointer hides itself after a few seconds and comes back when you move the mouse. After nobody has touched the screen, the slideshow starts, and later the display switches off. From 10:00 to 21:00 the screen waits 30 minutes. From 21:00 to 10:00 it waits 5 minutes. Type 0 to leave that step off. A touch, a key, or moving the mouse wakes it and brings you back to the same page. The waking touch does not press a button." : "After nobody has touched the screen, the slideshow starts. Brightness and switching the display off belong to the Pi touch screen.", `
          <div class="fields">
            ${onPi ? field("Brightness (percent)", "brightness", display.brightness, "number") : ""}
            ${field("Slideshow after this many minutes (0 means never)", "screensaverMinutes", minutesOf(display.screensaverMinutes, 2), "number")}
            ${onPi ? field("Daytime screen off after this many minutes, 10:00 to 21:00 (0 means never)", "screenOffDayMinutes", minutesOf(display.screenOffDayMinutes, 30), "number") : ""}
            ${onPi ? field("Night screen off after this many minutes, 21:00 to 10:00 (0 means never)", "screenOffNightMinutes", minutesOf(display.screenOffNightMinutes, 5), "number") : ""}
            ${field("Hide the pointer after this many seconds", "cursorHideSeconds", display.cursorHideSeconds, "number")}
            ${onPi ? field("Screen off from", "screenOffFrom", display.screenOffFrom) : ""}
            ${onPi ? field("Screen back on at", "screenOffUntil", display.screenOffUntil) : ""}
          </div>
          ${onPi ? `<label class="check"><input type="checkbox" name="screenOffEnabled" ${display.screenOffEnabled ? "checked" : ""}> Turn the screen off overnight</label>` : ""}
          <p class="hint">Keep the screen on for these pages. Live cameras stay on unless you untick them.</p>
          ${AWAKE_SECTIONS.filter((name) => (name !== "spotify" || featureOn("spotify")) && (name !== "eufy" || featureOn("eufy"))).map((name) => `<label class="check"><input type="checkbox" name="keep-${name}" ${keepsScreenOn(name) ? "checked" : ""}> ${name === "eufy" ? "Eufy" : name.charAt(0).toUpperCase() + name.slice(1)}</label>`).join("")}`)}
        ${card("About", onPi ? "The version on this Pi. Update now fetches the latest dashboard. Your settings and logins stay put." : "The version in this container. To update, pull a new Docker image. Settings in the config folder are kept.", `
          <p class="hint" id="about-line">Checking this ${onPi ? "Pi" : "NAS"}’s version…</p>
          ${onPi ? `<div class="actions"><button class="primary" type="button" id="update-now" data-act="update">Update now</button></div>` : ""}
          <p class="hint" id="update-msg"></p>`)}
        ${onPi ? card("Wi-Fi and sound", "Wi-Fi details, and a Bluetooth speaker.", `
          <p class="hint" id="wifi-line">Loading this Pi’s network…</p>
          <div class="actions">
            <button class="ghost" type="button" data-go="bluetooth">Bluetooth speaker</button>
          </div>
          <div class="fields" style="margin-top:12px">
            ${field("Wi-Fi name to join", "ssid", "")}
            ${field("Wi-Fi password", "wifiPassword", "", "password")}
          </div>
          <div class="actions"><button class="ghost" type="button" data-act="wifi-join">Join this Wi-Fi</button></div>`) : card("Network", "This copy uses the NAS network. Open it from a tablet or phone at the NAS address, port 8090.", `
          <p class="hint" id="wifi-line">Loading this computer’s address…</p>`)}
        <div class="actions"><button class="primary" type="submit">Save</button></div>
      </form></div>`;
    loadWifiLine();
    loadAbout();
  }

  async function loadAbout() {
    const line = document.getElementById("about-line");
    if (!line) return;
    try {
      const info = await api("/api/system/version" + qs());
      const current = info.current || "unknown";
      const where = piControls() ? "This Pi" : "This NAS";
      if (info.state === "update-available") line.textContent = where + " is running " + current + ". An update is available (" + info.latest + ").";
      else if (info.state === "up-to-date") line.textContent = where + " is running " + current + ". It is up to date.";
      else line.textContent = where + " is running " + current + ". " + (info.error || "Could not check for a newer one.");
    } catch (err) {
      line.textContent = err.message;
    }
  }

  function card(title, hint, body) {
    return `<section class="glass card"><h2>${esc(title)}</h2><p class="hint">${hint}</p>${body}</section>`;
  }
  function camFields(cams) {
    const rows = [0, 1, 2].map((i) => {
      const cam = cams[i] || {};
      return `<div class="fields" style="margin-bottom:10px">
        ${field("Name", "cam" + i + "name", cam.name)}
        ${field("IP address", "cam" + i + "host", cam.host)}
        ${field("Model", "cam" + i + "model", cam.model)}
        ${field("Username", "cam" + i + "user", cam.username || "admin")}
        ${field("Password", "cam" + i + "password", cam.password || "", "password")}
        ${field("Web port", "cam" + i + "http", cam.httpPort || 80, "number")}
        ${field("RTSP port", "cam" + i + "rtsp", cam.rtspPort || 554, "number")}
      </div>`;
    });
    return rows.join("");
  }

  function setupSteps() {
    const steps = [
      { id: "welcome", label: "Welcome" },
      { id: "weather", label: "Weather" },
    ];
    if (featureOn("spotify")) steps.push({ id: "spotify", label: "Spotify" });
    steps.push({ id: "cameras", label: "Cameras" });
    steps.push({ id: "photos", label: "Photos" });
    steps.push({ id: "birds", label: featureOn("eufy") ? "Birds and Eufy" : "BirdNET" });
    steps.push({ id: "screen", label: "Screen" });
    steps.push({ id: "done", label: "Done" });
    return steps;
  }

  function renderSetup() {
    const steps = setupSteps();
    if (state.setupStep >= steps.length) state.setupStep = steps.length - 1;
    if (state.setupStep < 0) state.setupStep = 0;
    const step = state.setupStep;
    const current = steps[step];
    view.className = "scroll";
    let body = "";
    if (current.id === "welcome") body = `<h2>Welcome to Dalewood Home Tab</h2><p class="hint">This screen is the home hub for the farm. You can skip anything you do not have yet and come back to Settings later. A mouse works anywhere a finger does. Tap the white bar on the left, or move the pointer to it, to open the menu.</p>`;
    if (current.id === "weather") body = `<h2>Weather station</h2><p class="hint">Type the API key and the station MAC. The Ecowitt cloud also needs an Application Key. On ecowitt.net open your profile, then Private Center, and copy that key. Leave it blank if the gateway box is on this Wi-Fi: it is found on its own.</p>
      ${field("API key", "apiKey", (state.config.ecowitt || {}).apiKey || "", "text", true)}
      ${field("MAC address", "mac", (state.config.ecowitt || {}).mac || "")}
      ${field("Application key (Private Center)", "applicationKey", (state.config.ecowitt || {}).applicationKey || "", "text", true)}
      ${field("Gateway IP, if you already know it", "gatewayIp", (state.config.ecowitt || {}).gatewayIp || "")}`;
    if (current.id === "spotify") body = `<h2>Spotify</h2><p class="hint">Open developer.spotify.com/dashboard and create an app. Copy the Client ID. In the app’s settings, add this redirect address exactly: http://127.0.0.1:8090/api/spotify/callback . Then come back here and sign in. The speaker named Dalewood Farm appears in the Spotify phone app on its own.</p>
      ${field("Client ID", "clientId", (state.config.spotify || {}).clientId)}<div class="actions"><button class="primary" type="button" data-act="spotify-login">Sign in to Spotify</button></div>`;
    if (current.id === "cameras") body = `<h2>Cameras</h2><p class="hint">The yard, lower barn and cattle shed are already listed. Type the password you use on each camera’s own web page.</p>${camFields(state.config.cameras || [])}`;
    if (current.id === "photos") body = `<h2>Photos for the slideshow</h2><p class="hint">Share a Google Drive folder so anyone with the link can view it, and paste the link. The slideshow starts when the screen has been quiet.</p>${field("Drive folder link", "driveFolder", "", "text", true)}`;
    if (current.id === "birds") body = featureOn("eufy")
      ? `<h2>Birdy and Eufy</h2><p class="hint">Birdy opens a search screen first. Open Birdy App from that page for the full Birdy dashboard. Eufy opens Eufy’s website. The menu stays on the left of both.</p>
      ${field("BirdNET address", "birdUrl", (state.config.birdnet || {}).url, "text", true)}
      ${field("Eufy website", "eufyUrl", (state.config.eufy || {}).url, "text", true)}`
      : `<h2>Birdy</h2><p class="hint">Birdy opens a search screen first. Open Birdy App from that page for the full Birdy dashboard. The menu stays on the left.</p>
      ${field("BirdNET address", "birdUrl", (state.config.birdnet || {}).url, "text", true)}`;
    if (current.id === "screen") body = `<h2>Screen</h2><p class="hint">The slideshow starts after 2 minutes with nobody touching the screen. Each photo stays for 3 minutes. From 10:00 to 21:00 the display switches off after 30 minutes. From 21:00 to 10:00 it switches off after 5 minutes. Type 0 to leave a step on. ${featureOn("eufy") ? "Cameras and Eufy stay lit." : "Cameras stay lit."}</p>
      ${field("Brightness", "brightness", (state.config.display || {}).brightness, "number")}
      ${field("Minutes before the slideshow (0 means never)", "screensaverMinutes", minutesOf((state.config.display || {}).screensaverMinutes, 2), "number")}
      ${field("Seconds each photo stays on screen", "slideSeconds", slideSeconds(), "number")}
      ${field("Daytime minutes before the screen switches off, 10:00 to 21:00 (0 means never)", "screenOffDayMinutes", minutesOf((state.config.display || {}).screenOffDayMinutes, 30), "number")}
      ${field("Night minutes before the screen switches off, 21:00 to 10:00 (0 means never)", "screenOffNightMinutes", minutesOf((state.config.display || {}).screenOffNightMinutes, 5), "number")}`;
    if (current.id === "done") body = `<h2>You’re ready</h2><p class="hint">The home screen is one tap away. You can change any of this later in Settings. Nothing you typed is sent anywhere except the services you signed in to, such as Ecowitt${featureOn("spotify") ? " and Spotify" : ""}.</p>`;
    const last = step >= steps.length - 1;
    view.innerHTML = `<div class="page">${pageHead("Set up", "Step " + (step + 1) + " of " + steps.length)}
      <form class="settings" id="setup-form"><section class="glass card">
        <div class="steps">${steps.map((_, i) => `<i class="${i === step ? "on" : ""}"></i>`).join("")}</div>
        ${body}
        <div class="actions">
          ${step > 0 ? '<button class="ghost" type="button" data-act="setup-back">Back</button>' : ""}
          ${last ? '<button class="primary" type="submit">Go to the home screen</button>' : '<button class="ghost" type="button" data-act="setup-skip">Skip</button><button class="primary" type="submit">Next</button>'}
        </div>
      </section></form></div>`;
  }

  function renderBluetooth() {
    view.className = "scroll";
    if (!piControls()) {
      view.innerHTML = `<div class="page">${pageHead("Bluetooth speaker", "Set up on the Pi")}
        <section class="glass card"><p class="hint">Bluetooth speakers are paired on the Raspberry Pi. This NAS copy does not control Bluetooth.</p></section></div>`;
      return;
    }
    const rows = (state.system && state.system.bluetooth) || [];
    const error = state.system && state.system.bluetoothError;
    view.innerHTML = `<div class="page">${pageHead("Bluetooth speaker", "Sound from Spotify on this Pi")}
      <section class="glass card">
        <p class="hint">Put the speaker in pairing mode, then tap Look for speakers. Tap Use on the one you want. The Pi will send Spotify’s sound there. A USB speaker can be used instead, with nothing to pair.</p>
        ${error ? `<p class="warn">${esc(error)}</p>` : ""}
        <div id="bt-list">${rows.map(btRow).join("") || '<p class="empty">No speakers found yet.</p>'}</div>
        <div class="actions"><button class="primary" type="button" data-act="bt-scan">Look for speakers</button></div>
        <p class="hint">If a speaker will not stay connected, a USB keyboard and the Bluetooth icon on the Raspberry Pi desktop can pair it too. Then come back here and tap Use.</p>
      </section></div>`;
  }
  function btRow(device) {
    return `<div class="bt-row"><div class="nm">${esc(device.name)}</div><div class="st">${device.connected ? "Connected" : device.paired ? "Paired" : "New"}</div>
      <button class="primary" type="button" data-act="bt-use" data-mac="${esc(device.mac)}">Use</button></div>`;
  }

  function saverPhotos() {
    return state.photos.length ? state.photos : [{ url: "/assets/moor.jpg" }, { url: "/assets/moor2.jpg" }, { url: "/assets/yard.jpg" }];
  }

  function renderSaver() {
    const photos = saverPhotos();
    const photo = photos[state.photoIndex % photos.length];
    const w = state.weather || {};
    const clock = nowParts();
    const spot = featureOn("spotify") ? (state.spotify || {}) : null;
    const bird = state.birds && state.birds.birds && state.birds.birds[0];
    saver.innerHTML = `<div class="photo photo-a on"><img src="${esc(photo.url)}" alt=""></div><div class="photo photo-b"><img alt=""></div><div class="veil"></div>
      <div class="clockwrap"><div class="clock" data-clock>${esc(clock.time)}</div><div class="date">${esc(clock.long)}</div><div class="place">${esc((state.config && state.config.placeName) || "Dalewood Farm")} · ${esc((state.config && state.config.placeDetail) || "Cropton")}</div></div>
      <div class="wx"><div>${icon(conditionIcon(w.icon), 72)}</div><div><div class="t">${nice(w.temp, 0)}°</div><div class="d">${esc(w.condition || "")}</div><div class="d">Feels like ${nice(w.feels, 0)}° · ${esc(w.windDir || "")} ${nice(w.windSpeed, 0)} km/h</div></div></div>
      <div class="bottom">
        ${spot ? `<div class="pillx"><div class="miniart" style="background:linear-gradient(140deg,#f6b26b,#5b2a4a)"></div><div><div class="k">${spot.playing ? "SPOTIFY · PLAYING" : "SPOTIFY"}</div><div class="ti">${esc(spot.title || "Nothing playing")}</div><div class="ar">${esc(spot.artist || "")}</div></div></div>` : ""}
        <div class="pillx">${bird ? img(bird.image || "/assets/robin.jpg", "/assets/robin.jpg", bird.name) : ""}<div><div class="ti">${bird ? esc(bird.name) + " heard at " + esc(bird.time) : "No birds yet"}</div><div class="ar">${state.birds && state.birds.today != null ? state.birds.today + " bird detections today" : ""}</div></div></div>
      </div>
      <div class="dots">${photos.map((_, i) => `<i class="${i === state.photoIndex % photos.length ? "on" : ""}"></i>`).join("")}</div>`;
    saver.dataset.photo = photo.url;
    armSlide();
  }

  function patchSaver() {
    if (state.route !== "screensaver" || saver.hidden) return;
    if (!saver.querySelector(".photo")) {
      renderSaver();
      return;
    }
    const w = state.weather || {};
    const clock = nowParts();
    const clockEl = saver.querySelector("[data-clock]");
    if (clockEl) clockEl.textContent = clock.time;
    const dateEl = saver.querySelector(".clockwrap .date");
    if (dateEl) dateEl.textContent = clock.long;
    const tempEl = saver.querySelector(".wx .t");
    if (tempEl) tempEl.textContent = nice(w.temp, 0) + "°";
  }

  function stopSlide() {
    clearTimeout(slideTimer);
    slideTimer = 0;
  }

  function armSlide() {
    stopSlide();
    if (state.screenOff || state.route !== "screensaver") return;
    slideTimer = setTimeout(() => {
      advanceSaverPhoto();
      armSlide();
    }, slideMs());
  }

  function advanceSaverPhoto() {
    if (state.screenOff || state.route !== "screensaver") return;
    const photos = saverPhotos();
    if (!photos.length) return;
    state.photoIndex = (state.photoIndex + 1) % photos.length;
    const photo = photos[state.photoIndex];
    const showing = saver.querySelector(".photo.on") || saver.querySelector(".photo");
    const hidden = saver.querySelector(".photo:not(.on)") || saver.querySelector(".photo-b");
    if (!showing || !hidden) {
      renderSaver();
      return;
    }
    const img = hidden.querySelector("img");
    const swap = () => {
      hidden.classList.add("on");
      showing.classList.remove("on");
      saver.dataset.photo = photo.url;
      saver.querySelectorAll(".dots i").forEach((dot, index) => dot.classList.toggle("on", index === state.photoIndex));
    };
    if (img) {
      img.onload = swap;
      img.onerror = swap;
      img.src = photo.url;
      if (img.complete) swap();
    } else {
      swap();
    }
  }

  function applyRoute() {
    const next = currentRoute();
    if (state.route === "cameras" && next !== "cameras") {
      stopPlayers();
      toggleCamExpand(false);
    }
    if (state.route === "home" && next !== "home") {
      clearPreviewTimers();
      state.previewBusy = false;
    }
    if (state.route === "birds" && next !== "birds") {
      state.birdyFrame = false;
      state.birdPhoto = null;
      const clip = document.getElementById("birdy-audio");
      if (clip) clip.pause();
    }
    if (state.route && state.route !== next && (state.route === "eufy" || state.route === "birds")) unloadHeavy();
    if (next !== "weather") closeGraph();
    if (next !== "home") closeRadarMap();
    state.route = next;
    const showSaver = state.route === "screensaver";
    saver.hidden = !showSaver;
    view.hidden = showSaver;
    if (showSaver) {
      stopPlayers();
      renderSaver();
    } else {
      stopSlide();
    }
    if (showSaver) {
      paintPanel();
      document.documentElement.dataset.route = state.route;
      refreshScrollHelp();
      return;
    }
    if (STABLE.has(state.route) && state.built === state.route && !state.force) {
      paintPanel();
      return;
    } else {
      stopPlayers();
      const renderers = {
        home: renderHome, weather: renderWeather, cameras: renderCameras, spotify: renderSpotify,
        eufy: renderEufy, birds: renderBirds, settings: renderSettings, setup: renderSetup, bluetooth: renderBluetooth,
      };
      (renderers[state.route] || renderHome)();
      state.built = state.route;
      state.force = false;
    }
    paintPanel();
    document.documentElement.dataset.route = state.route;
    refreshScrollHelp();
  }

  function show(route) {
    state.force = true;
    state.built = "";
    if (location.hash === "#" + route) applyRoute();
    else location.hash = route;
  }

  async function refresh() {
    const q = qs();
    try {
      state.config = await api("/api/config");
    } catch (err) { /* keep the settings already on screen */ }
    const spotifyOn = featureOn("spotify");
    const jobs = await Promise.allSettled([
      api("/api/weather" + q),
      api("/api/birds" + q),
      api("/api/radar" + q),
      spotifyOn ? api("/api/spotify/now" + q) : Promise.resolve(null),
      api("/api/photos" + q),
      api("/api/health"),
      api("/api/system" + (state.demo ? "?demo=1" : "")).catch(() => null),
      state.demo ? Promise.resolve([]) : api("/cam/api/cameras").catch(() => []),
    ]);
    const val = (i, fallback) => jobs[i].status === "fulfilled" ? jobs[i].value : fallback;
    state.weather = val(0, state.weather);
    state.birds = val(1, state.birds);
    state.radar = val(2, state.radar);
    if (spotifyOn) {
      state.spotify = val(3, state.spotify);
      if (state.spotify) state.spotify._at = Date.now();
    } else {
      state.spotify = null;
    }
    const photoPayload = val(4, { photos: [] });
    state.photos = photoPayload.photos || [];
    state.health = val(5, null);
    state.system = val(6, state.system);
    const cams = val(7, []);
    if (Array.isArray(cams) && cams.length) state.cameras = cams;
    else if (state.config && state.config.cameras) state.cameras = state.config.cameras;
  }

  async function loadWifiLine() {
    const el = document.getElementById("wifi-line");
    if (!el) return;
    try {
      const info = state.demo ? state.system : await api("/api/system");
      if (!state.demo) state.system = info;
      const wifi = info.wifi || {};
      if (!piControls()) {
        el.textContent = "Open this dashboard at http://" + (wifi.ip || location.hostname) + ":8090 from a tablet or phone.";
        return;
      }
      el.textContent = wifi.ssid
        ? "Connected to " + wifi.ssid + (wifi.ip ? " · " + wifi.ip : "")
        : "Wi-Fi name not available. IP address " + (wifi.ip || "unknown") + ".";
    } catch (err) {
      el.textContent = err.message;
    }
  }

  function formConfig(form) {
    const data = new FormData(form);
    const cfg = JSON.parse(JSON.stringify(state.config));
    const get = (name) => data.get(name);
    if (get("applicationKey") != null) cfg.ecowitt.applicationKey = get("applicationKey");
    if (get("apiKey") != null) cfg.ecowitt.apiKey = get("apiKey");
    if (get("mac") != null) cfg.ecowitt.mac = get("mac");
    if (get("gatewayIp") != null) cfg.ecowitt.gatewayIp = get("gatewayIp");
    if (get("metofficeKey") != null) {
      cfg.metoffice = Object.assign({ apiKey: "" }, cfg.metoffice || {});
      cfg.metoffice.apiKey = get("metofficeKey");
    }
    if (get("clientId") != null) cfg.spotify.clientId = get("clientId");
    if (get("clientSecret") != null) cfg.spotify.clientSecret = get("clientSecret");
    const spotBox = form.querySelector("[name=feature-spotify]");
    const eufyBox = form.querySelector("[name=feature-eufy]");
    if (spotBox || eufyBox) {
      cfg.features = Object.assign({ spotify: false, eufy: false }, cfg.features || {});
      if (spotBox) cfg.features.spotify = !!spotBox.checked;
      if (eufyBox) cfg.features.eufy = !!eufyBox.checked;
    }
    if (get("driveFolder") != null) cfg.drive.folder = get("driveFolder");
    if (get("driveKey") != null) cfg.drive.apiKey = get("driveKey");
    if (get("localDir") != null) cfg.drive.localDir = get("localDir");
    if (get("slideSeconds") != null && get("slideSeconds") !== "") cfg.display.slideSeconds = Number(get("slideSeconds"));
    if (get("birdUrl") != null) cfg.birdnet.url = get("birdUrl");
    if (get("eufyUrl") != null) cfg.eufy.url = get("eufyUrl");
    if (get("eufyNames") != null) cfg.eufy.names = get("eufyNames");
    ["brightness", "screensaverMinutes", "screenOffDayMinutes", "screenOffNightMinutes", "cursorHideSeconds", "screenOffFrom", "screenOffUntil"].forEach((key) => {
      if (get(key) != null && get(key) !== "") cfg.display[key] = key.endsWith("From") || key.endsWith("Until") ? get(key) : Number(get(key));
    });
    if (cfg.display.screenOffDayMinutes != null) cfg.display.screenOffMinutes = cfg.display.screenOffDayMinutes;
    if (form.querySelector("[name=keep-cameras]")) {
      cfg.display.keepAwake = Object.assign({}, cfg.display.keepAwake || {});
      AWAKE_SECTIONS.forEach((name) => {
        const box = form.querySelector("[name=keep-" + name + "]");
        if (!box) return;
        cfg.display.keepAwake[name] = !!box.checked;
      });
    }
    if (form.querySelector("[name=screenOffEnabled]")) cfg.display.screenOffEnabled = form.querySelector("[name=screenOffEnabled]").checked;
    if (form.querySelector("[name=cam0name]")) {
      cfg.cameras = [0, 1, 2].map((i) => ({
        name: get("cam" + i + "name") || "",
        host: get("cam" + i + "host") || "",
        model: get("cam" + i + "model") || "",
        username: get("cam" + i + "user") || "admin",
        password: get("cam" + i + "password") || "",
        httpPort: Number(get("cam" + i + "http") || 80),
        rtspPort: Number(get("cam" + i + "rtsp") || 554),
        channel: 1,
      })).filter((cam) => cam.host);
    }
    return cfg;
  }

  async function saveConfig(cfg, message) {
    const before = (featureOn("spotify") ? "s" : "") + (featureOn("eufy") ? "e" : "");
    state.config = await api("/api/config", { method: "PUT", body: cfg });
    toast(message || "Saved.");
    if (cfg.display && cfg.display.brightness && !state.demo && !(state.system && state.system.docker)) {
      api("/api/system/brightness", { method: "POST", body: { value: cfg.display.brightness } }).catch(() => {});
    }
    const after = (featureOn("spotify") ? "s" : "") + (featureOn("eufy") ? "e" : "");
    paintPanel();
    if (before !== after && (state.route === "settings" || state.route === "home" || state.route === "setup")) {
      state.force = true;
      applyRoute();
    }
  }

  async function spotifyCommand(action, value, deviceId) {
    if (state.demo) { toast("This is a preview. On the Pi it controls Spotify."); return; }
    try {
      await api("/api/spotify/command", { method: "POST", body: { action, value, deviceId: deviceId || "" } });
      state.spotify = await api("/api/spotify/now");
      state.force = true;
      applyRoute();
    } catch (err) { toast(err.message); }
  }

  function ptzSpeed() {
    const el = document.getElementById("ptz-speed");
    return el ? Number(el.value) : 40;
  }
  async function sendPtz(pan, tilt, zoom) {
    const cam = selectedCamera();
    if (state.demo || !cam || !cam.id) {
      if (pan || tilt || zoom) toast("Hold to move. The camera program connects when this is on the Pi.");
      return;
    }
    try {
      await api("/cam/api/cameras/" + encodeURIComponent(cam.id) + "/ptz", { method: "POST", body: { pan, tilt, zoom } });
    } catch (err) { toast(err.message); }
  }

  const PTZ_HOLD_MS = 6000;
  const PTZ_KEEPALIVE_MS = 400;
  let ptzHold = null;

  function endPtzHold() {
    if (!ptzHold) return;
    const hold = ptzHold;
    ptzHold = null;
    clearInterval(hold.keep);
    clearTimeout(hold.limit);
    if (hold.pad) hold.pad.classList.remove("held");
    state.pointerDown = false;
    sendPtz(0, 0, 0);
  }

  function beginPtzHold(pad, pan, tilt, zoom) {
    endPtzHold();
    if (pad) pad.classList.add("held");
    state.pointerDown = true;
    sendPtz(pan, tilt, zoom);
    const hold = { pad, pan, tilt, zoom, keep: 0, limit: 0 };
    hold.keep = setInterval(() => {
      if (ptzHold !== hold) return;
      sendPtz(hold.pan, hold.tilt, hold.zoom);
    }, PTZ_KEEPALIVE_MS);
    hold.limit = setTimeout(() => {
      if (ptzHold !== hold) return;
      endPtzHold();
    }, PTZ_HOLD_MS);
    ptzHold = hold;
  }

  const PLAYER_BACKOFF_MS = [2000, 4000, 8000, 15000];
  const PLAYER_STALL_MS = 10000;
  const PLAYER_POLL_MS = 4000;
  const PLAYER_DISCONNECT_GRACE_MS = 4000;
  const PLAYER_START_MS = 12000;
  const PLAYER_START_HD_MS = 20000;

  function releaseStream(cam, profile) {
    if (!cam || !cam.id || state.demo) return;
    fetch("/cam/api/cameras/" + encodeURIComponent(cam.id) + "/stream?profile=" + encodeURIComponent(profile || "sub"), { method: "DELETE" }).catch(() => {});
  }

  function startPlayer(cam, profile) {
    const video = document.getElementById("main-video");
    if (!video) return;
    const session = {
      stopped: false,
      gen: 0,
      cam,
      profile,
      pc: null,
      ws: null,
      mse: false,
      mjpeg: false,
      timers: [],
      stallTimer: 0,
      reconnectTimer: 0,
      disconnectTimer: 0,
      backoff: 0,
      lastTime: 0,
      lastFrames: 0,
      lastBytes: 0,
      lastAdvance: Date.now(),
      warned: false,
    };

    function later(fn, ms) {
      const id = setTimeout(fn, ms);
      session.timers.push(id);
      return id;
    }
    function clearPending() {
      session.timers.forEach((id) => { clearTimeout(id); });
      session.timers = [];
      session.reconnectTimer = 0;
      session.disconnectTimer = 0;
    }
    function closePeer() {
      const pc = session.pc;
      session.pc = null;
      if (pc) {
        pc.oniceconnectionstatechange = null;
        pc.onconnectionstatechange = null;
        pc.ontrack = null;
        try { pc.close(); } catch (err) { /* already closed */ }
      }
      if (session.ws) {
        try { session.ws.close(); } catch (err) { /* already closed */ }
        session.ws = null;
      }
      session.mse = false;
      session.mjpeg = false;
      try { video.pause(); } catch (err) { /* already gone */ }
      const src = video.srcObject;
      if (src && src.getTracks) src.getTracks().forEach((track) => { try { track.stop(); } catch (err) { /* ignore */ } });
      video.srcObject = null;
      video.playbackRate = 1;
      video.autoplay = true;
      if (video.dataset.blob) {
        URL.revokeObjectURL(video.dataset.blob);
        delete video.dataset.blob;
      }
      video.removeAttribute("src");
      video.style.display = "none";
      keepStillVisible(video);
    }
    function stop() {
      session.stopped = true;
      session.gen += 1;
      clearPending();
      if (session.stallTimer) {
        clearInterval(session.stallTimer);
        session.stallTimer = 0;
      }
      closePeer();
      releaseStream(cam, profile);
    }
    state.players.push(stop);

    function nextBackoff() {
      const wait = PLAYER_BACKOFF_MS[Math.min(session.backoff, PLAYER_BACKOFF_MS.length - 1)];
      session.backoff += 1;
      return wait;
    }
    function scheduleReconnect() {
      if (session.stopped || session.reconnectTimer) return;
      session.gen += 1;
      clearPending();
      closePeer();
      session.reconnectTimer = later(() => {
        session.reconnectTimer = 0;
        connect();
      }, nextBackoff());
    }
    function connectionLost(pc) {
      const ice = pc.iceConnectionState;
      const conn = pc.connectionState;
      return ice === "disconnected" || ice === "failed" || ice === "closed"
        || conn === "disconnected" || conn === "failed" || conn === "closed";
    }
    function watchConnection(pc) {
      const onState = () => {
        if (session.stopped || session.pc !== pc) return;
        const ice = pc.iceConnectionState;
        const conn = pc.connectionState;
        if (ice === "failed" || ice === "closed" || conn === "failed" || conn === "closed") {
          scheduleReconnect();
          return;
        }
        if (ice === "disconnected" || conn === "disconnected") {
          if (session.disconnectTimer) return;
          session.disconnectTimer = later(() => {
            session.disconnectTimer = 0;
            if (session.stopped || session.pc !== pc) return;
            if (connectionLost(pc)) scheduleReconnect();
          }, PLAYER_DISCONNECT_GRACE_MS);
          return;
        }
        if (session.disconnectTimer) {
          clearTimeout(session.disconnectTimer);
          session.disconnectTimer = 0;
        }
      };
      pc.oniceconnectionstatechange = onState;
      pc.onconnectionstatechange = onState;
    }
    async function checkStall() {
      if (session.stopped || session.reconnectTimer) return;
      if (!session.pc && !session.mse && !session.mjpeg) return;
      const pc = session.pc;
      const now = Date.now();
      const current = Number(video.currentTime) || 0;
      let frames = session.lastFrames;
      let bytes = session.lastBytes;
      if (pc) {
        try {
          const stats = await pc.getStats();
          stats.forEach((row) => {
            if (row.type === "inbound-rtp" && (row.kind === "video" || row.mediaType === "video" || !row.kind)) {
              if (typeof row.framesDecoded === "number") frames = row.framesDecoded;
              if (typeof row.bytesReceived === "number") bytes = row.bytesReceived;
            }
          });
        } catch (err) { /* stats are optional */ }
      }
      if (session.stopped || session.pc !== pc) return;
      if (session.mjpeg) {
        const imgEl = video.parentElement && video.parentElement.querySelector("img");
        if (imgEl && imgEl.naturalWidth) {
          session.lastAdvance = now;
          session.backoff = 0;
        } else if (now - session.lastAdvance >= PLAYER_STALL_MS) {
          session.lastAdvance = now;
          scheduleReconnect();
        }
        return;
      }
      const advanced = current > session.lastTime + 0.05 || frames > session.lastFrames || bytes > session.lastBytes;
      if (advanced) {
        session.lastTime = current;
        session.lastFrames = frames;
        session.lastBytes = bytes;
        session.lastAdvance = now;
        session.backoff = 0;
        return;
      }
      if (now - session.lastAdvance >= PLAYER_STALL_MS) {
        session.lastAdvance = now;
        scheduleReconnect();
      }
    }
    async function connect() {
      if (session.stopped) return;
      const gen = session.gen;
      closePeer();
      try {
        const info = await api("/cam/api/cameras/" + encodeURIComponent(cam.id) + "/stream", { method: "POST", body: { profile } });
        if (session.stopped || gen !== session.gen) return;
        const stopped = () => session.stopped || gen !== session.gen;
        const remote = !/^(localhost|127\.0\.0\.1|\[::1\])$/i.test(location.hostname);
        if (remote) {
          try {
            await playMSE(video, info.name, session, stopped);
          } catch (mseErr) {
            if (stopped()) return;
            try {
              await playHttpStream(video, info.name, session, stopped, "mp4");
            } catch (mp4Err) {
              if (stopped()) return;
              try {
                await playHttpStream(video, info.name, session, stopped, "mjpeg");
              } catch (mjpegErr) {
                if (stopped()) return;
                await playWebRTC(video, info.name, session, watchConnection, stopped);
              }
            }
          }
        } else {
          try {
            await playWebRTC(video, info.name, session, watchConnection, stopped);
          } catch (webErr) {
            if (stopped()) return;
            try {
              await playMSE(video, info.name, session, stopped);
            } catch (mseErr) {
              if (stopped()) return;
              await playHttpStream(video, info.name, session, stopped, "mp4");
            }
          }
        }
        if (session.stopped || gen !== session.gen) {
          closePeer();
          return;
        }
        if (session.mjpeg) {
          video.style.display = "none";
          keepStillVisible(video);
        } else if (videoHasPicture(video)) {
          revealLiveVideo(video);
        } else {
          keepStillVisible(video);
        }
        session.lastAdvance = Date.now();
        session.lastTime = Number(video.currentTime) || 0;
        session.lastFrames = 0;
        session.lastBytes = 0;
      } catch (err) {
        if (session.stopped || gen !== session.gen) return;
        if (!session.warned) {
          session.warned = true;
          toast("The live picture is not up yet. The still photo stays until it is.");
        }
        scheduleReconnect();
      }
    }

    session.stallTimer = setInterval(() => { checkStall(); }, PLAYER_POLL_MS);
    connect();
  }

  function camWsURL(name) {
    const proto = location.protocol === "https:" ? "wss" : "ws";
    return proto + "://" + location.host + "/cam/rtc/api/ws?src=" + encodeURIComponent(name);
  }

  function playerStartMs(profile) {
    return profile === "main" || profile === "med" ? PLAYER_START_HD_MS : PLAYER_START_MS;
  }

  function remoteLiveView() {
    return !/^(localhost|127\.0\.0\.1|\[::1\])$/i.test(location.hostname);
  }

  function videoHasPicture(video) {
    return !!(video && video.videoWidth > 0 && video.readyState >= 2);
  }

  function keepStillVisible(video) {
    const imgEl = video && video.parentElement && video.parentElement.querySelector("img");
    if (!imgEl) return;
    imgEl.style.display = "";
    if (!imgEl.getAttribute("src") && state.cameras[state.camIndex]) {
      imgEl.src = camStill(state.cameras[state.camIndex], state.camIndex);
    }
  }

  function revealLiveVideo(video) {
    if (!videoHasPicture(video)) {
      keepStillVisible(video);
      return false;
    }
    video.style.display = "block";
    const imgEl = video.parentElement && video.parentElement.querySelector("img");
    if (imgEl) imgEl.style.display = "none";
    return true;
  }

  function waitForVideoPicture(video, isStopped, timeoutMs) {
    return new Promise((resolve, reject) => {
      const started = Date.now();
      let timer = 0;
      let finished = false;
      const done = (err) => {
        if (finished) return;
        finished = true;
        if (timer) clearInterval(timer);
        video.removeEventListener("loadeddata", check);
        video.removeEventListener("playing", check);
        video.removeEventListener("resize", check);
        if (err) reject(err);
        else resolve();
      };
      const check = () => {
        if (isStopped()) {
          done(new Error("stopped"));
          return;
        }
        if (videoHasPicture(video)) {
          done();
          return;
        }
        if (Date.now() - started > timeoutMs) done(new Error("no picture"));
      };
      video.addEventListener("loadeddata", check);
      video.addEventListener("playing", check);
      video.addEventListener("resize", check);
      timer = setInterval(check, 120);
      check();
    });
  }

  function browserSupportsHevc() {
    try {
      if (typeof MediaSource !== "undefined") {
        if (MediaSource.isTypeSupported('video/mp4; codecs="hvc1.1.6.L93.B0"')
          || MediaSource.isTypeSupported('video/mp4; codecs="hev1.1.6.L93.B0"')
          || MediaSource.isTypeSupported('video/mp4; codecs="hvc1.1.6.L153.B0"')
          || MediaSource.isTypeSupported('video/mp4; codecs="hev1.1.6.L153.B0"')) {
          return true;
        }
      }
      const probe = document.createElement("video");
      return [
        'video/mp4; codecs="hvc1.1.6.L93.B0"',
        'video/mp4; codecs="hev1.1.6.L93.B0"',
        'video/mp4; codecs="hvc1.1.6.L153.B0"',
      ].some((type) => {
        const answer = probe.canPlayType(type);
        return answer === "probably";
      });
    } catch (err) {
      return false;
    }
  }

  function mseCodecs() {
    // go2rtc 1.10.0 only treats the exact token avc1.640029 as H.264. Other
    // avc1 strings are ignored, and the helper then falls back to HEVC. Android
    // Chrome can hide avc1.640029 from isTypeSupported, which left HD as a
    // slow still. Always ask for that H.264 token on tablets and phones.
    const h264 = "avc1.640029";
    if (!remoteLiveView() && browserSupportsHevc()) {
      return "hvc1.1.6.L153.B0,hev1.1.6.L153.B0," + h264;
    }
    return h264;
  }

  function mseSourceBufferType(reported) {
    if (typeof MediaSource === "undefined") return reported;
    if (reported && MediaSource.isTypeSupported(reported)) return reported;
    const fallbacks = [
      'video/mp4; codecs="avc1.420029"',
      'video/mp4; codecs="avc1.42001F"',
      'video/mp4; codecs="avc1.42E01E"',
      'video/mp4; codecs="avc1.640029"',
    ];
    for (const item of fallbacks) {
      if (MediaSource.isTypeSupported(item)) return item;
    }
    return reported;
  }

  function liveMp4Url(name) {
    const video = (!remoteLiveView() && browserSupportsHevc()) ? "h264,h265" : "h264";
    return "/cam/rtc/api/stream.mp4?src=" + encodeURIComponent(name) + "&video=" + encodeURIComponent(video);
  }

  const LIVE_BUFFER_MIN_S = 0.8;
  const LIVE_BUFFER_TARGET_S = 1.0;
  const LIVE_CATCHUP_S = 1.6;
  const LIVE_SEEK_S = 4.5;
  const LIVE_KEEP_BEHIND_S = 12;
  const LIVE_CATCHUP_RATE = 1.08;

  function mseBufferedEnd(sb) {
    if (!sb || !sb.buffered || !sb.buffered.length) return 0;
    return sb.buffered.end(sb.buffered.length - 1);
  }

  function mseLiveGap(video, sb) {
    if (!video || !sb || !sb.buffered || !sb.buffered.length) return 0;
    return mseBufferedEnd(sb) - (Number(video.currentTime) || 0);
  }

  function mseReadyToPlay(video, sb) {
    return mseLiveGap(video, sb) >= LIVE_BUFFER_MIN_S;
  }

  function mseTrimLiveBuffer(sb, video) {
    if (!sb || sb.updating || !sb.buffered || !sb.buffered.length) return false;
    const start = sb.buffered.start(0);
    const end = mseBufferedEnd(sb);
    const playhead = Math.min(end, Number(video && video.currentTime) || 0);
    // Keep about 12 seconds behind the playhead. Remove from 0 so a rounded
    // start time cannot leave a one-frame range that blocks later appends.
    const cutoff = Math.max(0, Math.min(end - 30, playhead - LIVE_KEEP_BEHIND_S));
    if (cutoff > start + 4) {
      try {
        sb.remove(0, cutoff);
        return true;
      } catch (err) {
        return false;
      }
    }
    return false;
  }

  function mseCatchUpLive(video, sb) {
    if (!video || !sb || !sb.buffered || !sb.buffered.length || video.seeking) return;
    const start = sb.buffered.start(0);
    const end = mseBufferedEnd(sb);
    const current = Number(video.currentTime) || 0;
    if (current < start) {
      try { video.currentTime = start; } catch (err) { /* ignore */ }
      video.playbackRate = 1;
      return;
    }
    const gap = end - current;
    // Stay about a second behind live. A hard seek is only for a large drift,
    // and it still leaves a full second of picture in front of the playhead.
    if (gap > LIVE_SEEK_S) {
      try { video.currentTime = Math.max(start, end - LIVE_BUFFER_TARGET_S); } catch (err) { /* ignore */ }
      video.playbackRate = 1;
      return;
    }
    if (gap > LIVE_CATCHUP_S) video.playbackRate = LIVE_CATCHUP_RATE;
    else video.playbackRate = 1;
  }

  function playMSE(video, name, session, isStopped) {
    return new Promise((resolve, reject) => {
      if (typeof MediaSource === "undefined") {
        reject(new Error("mse"));
        return;
      }
      let settled = false;
      const ws = new WebSocket(camWsURL(name));
      session.ws = ws;
      ws.binaryType = "arraybuffer";
      let sb = null;
      const queue = [];
      let catchTimer = 0;
      const finish = (err) => {
        if (settled) return;
        settled = true;
        if (err) {
          if (catchTimer) {
            clearInterval(catchTimer);
            catchTimer = 0;
          }
          try { ws.close(); } catch (closeErr) { /* ignore */ }
          if (session.ws === ws) session.ws = null;
          reject(err);
        } else {
          session.mse = true;
          resolve();
        }
      };
      const maybeStart = () => {
        if (!video.paused) return;
        if (!mseReadyToPlay(video, sb)) return;
        video.play().catch(() => {});
      };
      ws.onopen = () => ws.send(JSON.stringify({ type: "mse", value: mseCodecs() }));
      ws.onerror = () => finish(new Error("mse"));
      ws.onclose = () => { if (!settled) finish(new Error("mse closed")); };
      ws.onmessage = (ev) => {
        if (isStopped()) {
          finish(new Error("stopped"));
          return;
        }
        if (typeof ev.data === "string") {
          let msg = {};
          try { msg = JSON.parse(ev.data); } catch (err) { return; }
          if (msg.type === "error") { finish(new Error(msg.value || "mse")); return; }
          if (msg.type !== "mse") return;
          const ms = new MediaSource();
          const url = URL.createObjectURL(ms);
          video.dataset.blob = url;
          video.autoplay = false;
          try { video.pause(); } catch (pauseErr) { /* ignore */ }
          video.src = url;
          ms.addEventListener("sourceopen", () => {
            try {
              sb = ms.addSourceBuffer(mseSourceBufferType(msg.value));
              sb.mode = "segments";
              sb.addEventListener("updateend", pump);
              video.style.display = "block";
              keepStillVisible(video);
              pump();
              catchTimer = setInterval(() => {
                if (isStopped()) return;
                mseCatchUpLive(video, sb);
                maybeStart();
              }, 250);
              session.timers.push(catchTimer);
              waitForVideoPicture(video, isStopped, playerStartMs(session.profile)).then(() => finish()).catch((err) => finish(err));
            } catch (err) { finish(err); }
          }, { once: true });
          return;
        }
        queue.push(ev.data);
        pump();
      };
      function pump() {
        if (!sb || sb.updating) return;
        if (mseTrimLiveBuffer(sb, video)) return;
        if (!queue.length) {
          mseCatchUpLive(video, sb);
          maybeStart();
          return;
        }
        const chunk = queue.shift();
        try { sb.appendBuffer(chunk); }
        catch (err) {
          if (String(err).includes("Quota") && sb.buffered.length) {
            try { sb.remove(0, Math.max(0, (Number(video.currentTime) || 0) - 8)); } catch (trimErr) { /* ignore */ }
            queue.unshift(chunk);
          }
        }
      }
      setTimeout(() => { if (!settled && !isStopped()) finish(new Error("mse timeout")); }, playerStartMs(session.profile));
    });
  }

  function playHttpStream(video, name, session, isStopped, kind) {
    return new Promise((resolve, reject) => {
      const url = kind === "mjpeg"
        ? "/cam/rtc/api/stream.mjpeg?src=" + encodeURIComponent(name)
        : liveMp4Url(name);
      let settled = false;
      const imgEl = video.parentElement && video.parentElement.querySelector("img");
      const finish = (err) => {
        if (settled) return;
        settled = true;
        video.removeEventListener("playing", onPlay);
        video.removeEventListener("loadeddata", onPlay);
        video.removeEventListener("error", onError);
        if (imgEl) imgEl.removeEventListener("load", onImg);
        if (err) reject(err);
        else {
          if (kind === "mjpeg") session.mjpeg = true;
          else session.mse = true;
          resolve();
        }
      };
      const onPlay = () => { if (videoHasPicture(video)) finish(); };
      const onError = () => finish(new Error(kind));
      const onImg = () => { if (imgEl && imgEl.naturalWidth) finish(); };
      if (kind === "mjpeg") {
        if (!imgEl) {
          reject(new Error("mjpeg"));
          return;
        }
        imgEl.addEventListener("load", onImg);
        imgEl.style.display = "";
        imgEl.src = url;
      } else {
        video.addEventListener("playing", onPlay);
        video.addEventListener("loadeddata", onPlay);
        video.addEventListener("error", onError);
        video.srcObject = null;
        video.src = url;
        video.style.display = "block";
        keepStillVisible(video);
        video.play().catch(() => {});
      }
      const started = Date.now();
      const timer = setInterval(() => {
        if (isStopped()) {
          clearInterval(timer);
          finish(new Error("stopped"));
          return;
        }
        if (kind === "mjpeg") {
          if (imgEl && imgEl.naturalWidth) {
            clearInterval(timer);
            finish();
            return;
          }
        } else if (video.readyState >= 2 && video.videoWidth) {
          clearInterval(timer);
          finish();
          return;
        }
        if (Date.now() - started > playerStartMs(session.profile)) {
          clearInterval(timer);
          finish(new Error(kind + " timeout"));
        }
      }, 200);
    });
  }

  function playWebRTC(video, name, session, watchConnection, isStopped) {
    return new Promise((resolve, reject) => {
      const pc = new RTCPeerConnection({ iceServers: [] });
      session.pc = pc;
      let settled = false;
      let trackWait = 0;
      const finish = (err) => {
        if (settled) return;
        settled = true;
        clearTimeout(trackWait);
        if (err) reject(err);
        else resolve();
      };
      pc.addTransceiver("video", { direction: "recvonly" });
      pc.ontrack = (ev) => {
        video.srcObject = ev.streams[0];
        video.style.display = "block";
        keepStillVisible(video);
        video.play().catch(() => {});
        waitForVideoPicture(video, isStopped, playerStartMs(session.profile)).then(() => finish()).catch((err) => finish(err));
      };
      watchConnection(pc);
      trackWait = setTimeout(() => {
        if (!settled && !isStopped()) finish(new Error("no track"));
      }, 8000);
      session.timers.push(trackWait);
      pc.createOffer().then((offer) => pc.setLocalDescription(offer)).then(() => new Promise((r) => setTimeout(r, 400))).then(() => {
        if (isStopped()) {
          try { pc.close(); } catch (err) { /* ignore */ }
          finish(new Error("stopped"));
          return null;
        }
        return fetch("/cam/rtc/api/webrtc?src=" + encodeURIComponent(name), {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ type: "offer", sdp: pc.localDescription.sdp }),
        });
      }).then((res) => {
        if (!res) return null;
        return res.ok ? res.json() : Promise.reject(new Error("video"));
      }).then((answer) => {
        if (!answer || isStopped()) return null;
        return pc.setRemoteDescription({ type: "answer", sdp: answer.sdp || "" });
      }).catch((err) => {
        try { pc.close(); } catch (closeErr) { /* ignore */ }
        if (session.pc === pc) session.pc = null;
        finish(err);
      });
    });
  }

  function toggleCamExpand(force) {
    const next = typeof force === "boolean" ? force : !document.body.classList.contains("cam-expanded");
    document.body.classList.toggle("cam-expanded", next);
    const exit = document.getElementById("fs-exit");
    if (exit) {
      exit.classList.toggle("on", next);
      exit.setAttribute("aria-hidden", next ? "false" : "true");
    }
    document.querySelectorAll("[data-act=fullscreen]").forEach((btn) => { btn.textContent = next ? "Exit" : "Fill the screen"; });
  }

  function exitCamLayers() {
    toggleCamExpand(false);
    if (document.fullscreenElement && document.exitFullscreen) document.exitFullscreen().catch(() => {});
  }

  function mountRealExit(host) {
    if (!host || host.querySelector("[data-real-exit]")) return;
    const btn = document.createElement("button");
    btn.type = "button";
    btn.dataset.realExit = "1";
    btn.textContent = "Exit";
    btn.style.cssText = "position:fixed;top:22px;right:22px;z-index:2147483647;min-width:168px;min-height:88px;border-radius:28px;background:rgba(0,0,0,.55);color:#fff;font:750 32px sans-serif;border:2px solid rgba(255,255,255,.55)";
    btn.addEventListener("click", (event) => { event.preventDefault(); event.stopPropagation(); exitCamLayers(); });
    host.appendChild(btn);
  }

  document.getElementById("fs-exit").addEventListener("click", exitCamLayers);
  document.addEventListener("fullscreenchange", () => {
    if (document.fullscreenElement) mountRealExit(document.fullscreenElement);
  });

  let lastCamTap = 0;
  view.addEventListener("pointerup", (event) => {
    if (state.route !== "cameras") return;
    if (event.target.closest("button, input, a, #fs-exit, #handle")) return;
    const now = Date.now();
    if (now - lastCamTap < 400) { lastCamTap = 0; toggleCamExpand(); }
    else lastCamTap = now;
  });

  let edgeSwipe = null;
  let holdExit = 0;
  window.addEventListener("pointerdown", (event) => {
    if (event.clientX <= 64) edgeSwipe = { x: event.clientX, y: event.clientY };
    if (!document.body.classList.contains("cam-expanded") && !document.fullscreenElement) return;
    if (event.target.closest && event.target.closest("button, input, textarea, #handle, #panel")) return;
    const origin = { x: event.clientX, y: event.clientY };
    clearTimeout(holdExit);
    holdExit = setTimeout(() => exitCamLayers(), 700);
    const cancelHold = (ev) => {
      if (ev && Math.hypot(ev.clientX - origin.x, ev.clientY - origin.y) > 14) clearTimeout(holdExit);
    };
    window.addEventListener("pointermove", cancelHold, true);
    window.addEventListener("pointerup", () => {
      clearTimeout(holdExit);
      window.removeEventListener("pointermove", cancelHold, true);
    }, { once: true, capture: true });
  }, true);
  window.addEventListener("pointerup", () => { edgeSwipe = null; }, true);
  window.addEventListener("pointermove", (event) => {
    if (!edgeSwipe) return;
    if (event.clientX - edgeSwipe.x > 56 && Math.abs(event.clientY - edgeSwipe.y) < 80) {
      edgeSwipe = null;
      skipHandleClick = true;
      exitCamLayers();
    }
  }, true);

  function onClick(event) {
    const go = event.target.closest("[data-go]");
    const act = event.target.closest("[data-act]");
    if (go && !event.target.closest("[data-ptz]")) {
      if (go.dataset.cam != null) state.camIndex = Number(go.dataset.cam);
      state.grid = false;
      show(go.dataset.go);
      closePanel();
      return;
    }
    if (!act) return;
    const name = act.dataset.act;
    if (name === "wx-graph") { openGraph(act.dataset.metric || "temp"); return; }
    if (name === "wx-close") { closeGraph(); return; }
    if (name === "wx-range") { state.graphRange = act.dataset.range === "7d" ? "7d" : "24h"; openGraph(state.graphMetric || "temp"); return; }
    if (name === "radar-open") { openRadarMap(); return; }
    if (name === "radar-close") { closeRadarMap(); return; }
    if (name === "radar-range") {
      state.radarRange = Number(act.dataset.range) || 5;
      state.radarZoom = 0;
      state.radarMapOffline = false;
      const row = document.querySelector(".radar-ranges");
      if (row) row.innerHTML = radarRangeButtons() + '<button type="button" data-act="radar-zoom" data-dir="in" aria-label="Zoom in">+</button><button type="button" data-act="radar-zoom" data-dir="out" aria-label="Zoom out">−</button>';
      refreshRadarAircraft();
      paintRadarMap();
      return;
    }
    if (name === "radar-zoom") {
      const canvas = document.getElementById("radar-canvas");
      const width = canvas ? canvas.width : 1600;
      const height = canvas ? canvas.height : 860;
      const current = radarZoomLevel(width, height);
      state.radarZoom = act.dataset.dir === "in" ? current + 1 : current - 1;
      state.radarZoom = Math.max(MAP_MIN_ZOOM, Math.min(MAP_MAX_ZOOM, state.radarZoom));
      state.radarMapOffline = false;
      paintRadarMap();
      return;
    }
    if (name === "open-birdy") { hideKeyboard(); state.birdyFrame = true; state.birdPhoto = null; state.force = true; applyRoute(); return; }
    if (name === "close-birdy") { hideKeyboard(); state.birdyFrame = false; state.force = true; applyRoute(); return; }
    if (name === "clear-birdy") {
      hideKeyboard();
      state.birdQuery = "";
      const input = document.getElementById("birdy-q");
      if (input) {
        input.value = "";
        input.blur();
      }
      loadBirdySearch("");
      return;
    }
    if (name === "play-bird") {
      hideKeyboard();
      const clip = document.getElementById("birdy-audio");
      const src = act.dataset.audio || "";
      if (!clip || !src) return;
      if (clip.getAttribute("src") !== src) clip.setAttribute("src", src);
      clip.play().catch(() => toast("That clip could not be played."));
      return;
    }
    if (name === "view-bird") {
      hideKeyboard();
      state.birdPhoto = { image: act.dataset.image || "", name: act.dataset.name || "Bird" };
      state.force = true;
      applyRoute();
      return;
    }
    if (name === "close-bird-photo") { hideKeyboard(); state.birdPhoto = null; state.force = true; applyRoute(); return; }
    if (name === "spot") spotifyCommand(act.dataset.cmd);
    if (name === "preset") {
      const cam = selectedCamera();
      const id = act.dataset.preset;
      if (state.demo || !cam || !cam.id) { toast("Preset " + id + " will be sent to the camera on the Pi."); return; }
      api("/cam/api/cameras/" + encodeURIComponent(cam.id) + "/presets/" + id + "/goto", { method: "POST", body: {} }).catch((err) => toast(err.message));
    }
    if (name === "snapshot") {
      const cam = selectedCamera();
      if (!cam || !cam.id || state.demo) { toast("Snapshot saves a still from the camera once it is connected."); return; }
      window.open("/cam/api/cameras/" + encodeURIComponent(cam.id) + "/snapshot?profile=main&full=1", "_blank");
    }
    if (name === "fullscreen") toggleCamExpand();
    if (name === "quality") {
      const next = knownCamQuality(act.dataset.quality) || "light";
      if (state.camQuality !== next) {
        state.camQuality = next;
        saveCamQuality(next);
        state.force = true;
        applyRoute();
      } else {
        paintQuality();
      }
    }
    if (name === "daynight") {
      const mode = act.dataset.mode;
      const cam = selectedCamera();
      if (state.demo || !cam || !cam.id) {
        state.dayNight = mode;
        paintDayNight(mode);
        toast("On the Pi this sets the camera to " + mode + ".");
        return;
      }
      api("/cam/api/cameras/" + encodeURIComponent(cam.id) + "/daynight", { method: "PUT", body: { mode } }).then((data) => {
        state.dayNight = data.mode || mode;
        paintDayNight(state.dayNight);
        const msg = document.getElementById("daynight-msg");
        if (msg) msg.textContent = "";
      }).catch((err) => {
        toast(err.message);
        const msg = document.getElementById("daynight-msg");
        if (msg) msg.textContent = err.message;
      });
    }
    if (name === "grid") { state.grid = !state.grid; state.force = true; applyRoute(); }
    if (name === "pick-cam") { state.camIndex = Number(act.dataset.cam); state.grid = false; state.force = true; applyRoute(); }
    if (name === "transfer") spotifyCommand("transfer", null, act.dataset.device);
    if (name === "play-here") {
      const devices = (state.spotify && state.spotify.devices) || [];
      const wanted = (state.config && state.config.spotify && state.config.spotify.deviceName) || "Dalewood Farm";
      const match = devices.find((d) => (d.name || "").toLowerCase() === wanted.toLowerCase()) || devices[0];
      if (!match) { toast("Open Spotify on your phone and look for a speaker called Dalewood Farm."); return; }
      spotifyCommand("transfer", null, match.id);
    }
    if (name === "spotify-login") {
      const form = document.getElementById("settings-form") || document.getElementById("setup-form");
      const goLogin = () => { location.href = "/api/spotify/login"; };
      if (form && state.config) saveConfig(formConfig(form), "Saved. Opening Spotify…").then(goLogin).catch((err) => toast(err.message));
      else goLogin();
    }
    if (name === "spotify-logout") api("/api/spotify/logout", { method: "POST", body: {} }).then(() => toast("Signed out of Spotify.")).catch((err) => toast(err.message));
    if (name === "update") {
      if (state.demo) { toast("This is a preview. On the Pi, Update now downloads the latest dashboard."); return; }
      const msg = document.getElementById("update-msg");
      const btn = document.getElementById("update-now");
      if (msg) msg.textContent = "Updating. The screen will reload.";
      if (btn) btn.disabled = true;
      api("/api/system/update", { method: "POST", body: {} }).then(() => {
        const timer = setInterval(() => {
          api("/api/system/update").then((st) => {
            if (st.state === "error") {
              clearInterval(timer);
              if (btn) btn.disabled = false;
              if (msg) msg.textContent = st.error || "The update did not finish. This Pi is still on the old version.";
            } else if (st.state === "ok") {
              clearInterval(timer);
              location.reload();
            }
          }).catch(() => { setTimeout(() => location.reload(), 1500); });
        }, 2000);
      }).catch((err) => {
        if (btn) btn.disabled = false;
        if (msg) msg.textContent = err.message;
      });
    }
    if (name === "wifi-join") {
      const form = document.getElementById("settings-form");
      const data = new FormData(form);
      api("/api/system/wifi", { method: "POST", body: { ssid: data.get("ssid"), password: data.get("wifiPassword") } })
        .then((res) => toast(res.message)).catch((err) => toast(err.message));
    }
    if (name === "bt-scan") {
      toast("Looking for speakers…");
      api("/api/bluetooth/scan" + qs(), { method: "POST", body: {} }).then((res) => {
        if (!state.system) state.system = {};
        state.system.bluetooth = res.devices;
        state.system.bluetoothError = res.error;
        state.force = true;
        applyRoute();
      }).catch((err) => toast(err.message));
    }
    if (name === "bt-use") {
      api("/api/bluetooth/use", { method: "POST", body: { mac: act.dataset.mac, demo: state.demo } })
        .then((res) => toast(res.message)).catch((err) => toast(err.message));
    }
    if (name === "setup-back") { state.setupStep = Math.max(0, state.setupStep - 1); state.force = true; applyRoute(); }
    if (name === "setup-skip") { state.setupStep = Math.min(setupSteps().length - 1, state.setupStep + 1); state.force = true; applyRoute(); }
  }

  function onPointerDown(event) {
    const pad = event.target.closest("[data-ptz]");
    if (!pad) return;
    event.preventDefault();
    try { pad.setPointerCapture(event.pointerId); } catch (err) { /* capture is optional */ }
    const parts = pad.dataset.ptz.split(",").map(Number);
    const speed = ptzSpeed();
    const pointerId = event.pointerId;
    beginPtzHold(pad, parts[0] * speed, parts[1] * speed, parts[2] * speed);
    const stop = (ev) => {
      if (ev && ev.pointerId !== pointerId) {
        window.addEventListener(ev.type, stop, { once: true });
        return;
      }
      endPtzHold();
    };
    window.addEventListener("pointerup", stop, { once: true });
    window.addEventListener("pointercancel", stop, { once: true });
  }

  let volumeTimer = 0;
  function onInput(event) {
    const act = event.target.dataset.act;
    if (act === "volume") {
      clearTimeout(volumeTimer);
      const value = Number(event.target.value);
      const label = event.target.parentElement.querySelector("span");
      if (label) label.textContent = value + "%";
      volumeTimer = setTimeout(() => spotifyCommand("volume", value), 250);
    }
    if (act === "seek" && state.spotify && state.spotify.durationMs) {
      const ms = Math.round((Number(event.target.value) / 1000) * state.spotify.durationMs);
      clearTimeout(volumeTimer);
      volumeTimer = setTimeout(() => spotifyCommand("seek", ms), 300);
    }
    if (event.target.id === "birdy-q") queueBirdySearch(event.target.value);
  }

  document.addEventListener("pointermove", noteActivity, true);
  document.addEventListener("pointerdown", (event) => { state.pointerDown = true; noteActivity(event); }, true);
  document.addEventListener("pointerup", () => { state.pointerDown = false; }, true);
  document.addEventListener("keydown", (event) => {
    if (asleep()) {
      event.preventDefault();
      event.stopPropagation();
      state.swallowUntil = Date.now() + 700;
      wakeFromIdle();
      return;
    }
    noteActivity(event);
    const tag = (event.target && event.target.tagName) || "";
    if (tag === "INPUT" || tag === "TEXTAREA") return;
    if (event.key === "Escape") { closePanel(); if (document.fullscreenElement) document.exitFullscreen(); }
    if (state.route === "cameras") {
      const speed = ptzSpeed();
      const map = { ArrowUp: [0, 1, 0], ArrowDown: [0, -1, 0], ArrowLeft: [-1, 0, 0], ArrowRight: [1, 0, 0] };
      if (map[event.key] && !event.repeat) {
        event.preventDefault();
        const m = map[event.key];
        beginPtzHold(null, m[0] * speed, m[1] * speed, m[2] * speed);
      }
    }
  });
  document.addEventListener("keyup", (event) => {
    if (Date.now() < state.swallowUntil) return;
    if (state.route !== "cameras") return;
    if (["ArrowUp", "ArrowDown", "ArrowLeft", "ArrowRight"].includes(event.key)) endPtzHold();
  });

  handle.addEventListener("click", () => {
    if (skipHandleClick) { skipHandleClick = false; return; }
    if (panel.classList.contains("open") && pinned) closePanel();
    else openPanel(true);
  });
  handle.addEventListener("pointerenter", (event) => { if (event.pointerType === "mouse") { clearTimeout(closeTimer); openPanel(false); } });
  handle.addEventListener("pointerleave", (event) => { if (event.pointerType === "mouse") scheduleClose(); });
  panel.addEventListener("pointerenter", (event) => { if (event.pointerType === "mouse") clearTimeout(closeTimer); });
  panel.addEventListener("pointerleave", (event) => { if (event.pointerType === "mouse") scheduleClose(); });
  scrim.addEventListener("click", closePanel);
  panel.addEventListener("click", (event) => {
    if (event.target.closest("[data-act=close-panel]")) closePanel();
    if (event.target.closest("[data-act=keyboard]") && window.DalewoodKeyboard) window.DalewoodKeyboard.toggle();
    const go = event.target.closest("[data-go]");
    if (go) { show(go.dataset.go); closePanel(); }
  });
  view.addEventListener("click", onClick);
  document.getElementById("wxmodal").addEventListener("click", onClick);
  document.getElementById("radarmap").addEventListener("click", onClick);
  view.addEventListener("pointerdown", onPointerDown);
  view.addEventListener("contextmenu", (event) => {
    if (event.target.closest("[data-ptz]")) event.preventDefault();
  });
  view.addEventListener("input", onInput);
  view.addEventListener("submit", (event) => {
    event.preventDefault();
    if (event.target.id === "settings-form") {
      saveConfig(formConfig(event.target)).catch((err) => toast(err.message));
    }
    if (event.target.id === "setup-form") {
      const cfg = formConfig(event.target);
      const last = state.setupStep >= setupSteps().length - 1;
      if (last) cfg.setupComplete = true;
      saveConfig(cfg, last ? "Setup saved." : "Saved.").then(() => {
        if (last) show("home");
        else { state.setupStep += 1; state.force = true; applyRoute(); }
      }).catch((err) => toast(err.message));
    }
  });

  function refreshHomeStills() {
    if (state.demo || state.previewBusy) return;
    const images = [...document.querySelectorAll(".home-still [data-preview]")];
    if (!images.length) return;
    state.previewBusy = true;
    state.previewAt = Date.now();
    state.previewGen = state.previewAt;
    clearPreviewTimers();
    images.forEach((image, index) => {
      const timer = setTimeout(() => {
        if (!image.isConnected || state.route !== "home") {
          if (index === images.length - 1) state.previewBusy = false;
          return;
        }
        const id = image.dataset.preview;
        if (id) {
          const feed = image.closest(".feed");
          if (feed) feed.classList.remove("offline");
          image.removeAttribute("data-src");
          image.src = previewUrl(id, true);
        }
        if (index === images.length - 1) state.previewBusy = false;
      }, index * PREVIEW_STAGGER_MS);
      previewTimers.push(timer);
    });
    document.querySelectorAll(".home-still .stamp").forEach((el) => { el.textContent = clockStamp(); });
  }

  window.addEventListener("hashchange", () => {
    fit();
    const previous = state.route;
    state.force = true;
    if (currentRoute() === "home" && previous !== "home") {
      const age = state.previewAt ? Date.now() - state.previewAt : PREVIEW_STALE_MS;
      if (age >= PREVIEW_STALE_MS) {
        state.previewGen = Date.now();
        state.previewFresh = true;
      }
    }
    applyRoute();
    if (enteringSaver) {
      enteringSaver = false;
      return;
    }
    if (!state.screenOff) armIdle(true);
  });
  window.addEventListener("resize", fit);
  if (window.visualViewport) window.visualViewport.addEventListener("resize", fit);
  window.addEventListener("message", (event) => {
    if (event.data && event.data.type === "dalewood-activity") noteActivity({ type: "pointermove", pointerType: "mouse", movementX: 1, movementY: 1 });
  });

  setInterval(() => {
    const parts = nowParts();
    document.querySelectorAll("[data-clock]").forEach((el) => { el.textContent = parts.time; });
    document.querySelectorAll("[data-home=weekday]").forEach((el) => { el.textContent = parts.weekday; });
    document.querySelectorAll("[data-home=day]").forEach((el) => { el.textContent = parts.day; });
  }, 1000);
  setInterval(() => { watchTimeoutPeriod(); }, 15000);
  setInterval(() => {
    if (state.screenOff || state.pointerDown || watchingLive()) return;
    refresh().then(() => {
      paintPanel();
      if (state.route === "home") patchHome();
      else if (state.route === "screensaver") patchSaver();
      else if (!STABLE.has(state.route)) { state.force = true; applyRoute(); }
      else if (state.route === "birds" && !document.querySelector("#view iframe") && !birdySearchHeld()) { state.force = true; applyRoute(); }
      else if (state.route === "weather" && state.graphMetric) openGraph(state.graphMetric);
    }).catch(() => {});
  }, REFRESH_MS);
  setInterval(() => {
    if (state.screenOff || state.demo || state.route !== "home") return;
    refreshHomeStills();
  }, PREVIEW_MS);
  setInterval(() => {
    if (state.screenOff || state.demo || watchingLive()) return;
    api("/api/birds").then((data) => {
      state.birds = data;
      paintPanel();
      if (state.route === "home") patchHome();
      else if (state.route === "birds" && !document.querySelector("#view iframe") && !birdySearchHeld()) {
        if ((state.birdQuery || "").trim()) loadBirdySearch(state.birdQuery);
        else { state.force = true; applyRoute(); }
      }
    }).catch(() => {});
  }, BIRD_MS);
  setInterval(() => {
    if (state.screenOff) return;
    if (state.route !== "home" && !state.radarOpen) return;
    const q = qs();
    const extra = state.radarOpen ? ((q ? "&" : "?") + "range=" + encodeURIComponent(state.radarRange || 5)) : "";
    api("/api/radar" + q + extra).then((data) => {
      state.radar = data;
      if (state.route === "home") patchRadarHome();
      if (state.radarOpen) paintRadarMap();
    }).catch(() => {});
  }, RADAR_MS);

  async function boot() {
    const params = new URLSearchParams(location.search);
    state.demo = params.get("demo") === "1";
    fit();
    if (window.DalewoodKeyboard) window.DalewoodKeyboard.attach(stage);
    try { await refresh(); } catch (err) { toast("The dashboard is still starting."); }
    applyCamQualityPreference();
    if (!state.demo && state.config && !state.config.setupComplete && !location.hash) location.hash = "setup";
    state.route = currentRoute();
    state.force = true;
    applyRoute();
    if (params.get("panel") === "open") openPanel(true);
    armCursor();
    const back = params.get("back") || "";
    if (allowedReturn(back)) state.externalReturn = back;
    const offAt = Number(params.get("offat") || 0);
    armIdle(true);
    if (offAt > Date.now()) {
      clearTimeout(offTimer);
      offTimer = setTimeout(blankScreen, offAt - Date.now());
    } else if (offAt > 0) {
      blankScreen();
    }
    window.DalewoodLive = {
      minBuffer: LIVE_BUFFER_MIN_S,
      targetBuffer: LIVE_BUFFER_TARGET_S,
      catchUpAfter: LIVE_CATCHUP_S,
      seekAfter: LIVE_SEEK_S,
      catchUpRate: LIVE_CATCHUP_RATE,
      gap: mseLiveGap,
      ready: mseReadyToPlay,
      trim: mseTrimLiveBuffer,
      catchUp: mseCatchUpLive,
    };
    window.DalewoodScreen = {
      keeps: keepsScreenOn,
      arm() { armIdle(true); },
      setMinute(ms) { state.msPerMinute = ms; },
      setSlide(ms) { state.msPerSlide = ms; armSlide(); },
      slideMs,
      timeoutMinutes: currentScreenOffMinutes,
      dayWindow: isDayTimeoutWindow,
      dark() { return state.screenOff; },
      blank() { blankScreen(); },
      wake() { wakeFromIdle(); },
      sync() { syncBlankFromServer(); },
      patchHome,
      refreshHomeStills,
    };
    document.documentElement.dataset.ready = "1";
  }

  function allowedReturn(url) {
    if (!url) return false;
    try {
      const parsed = new URL(url);
      const display = state.config || {};
      const eufy = new URL((display.eufy && display.eufy.url) || "https://mysecurity.eufylife.com");
      const bird = new URL((display.birdnet && display.birdnet.url) || "http://birdnetpi1.local:3001/");
      return parsed.origin === eufy.origin || parsed.origin === bird.origin;
    } catch (err) {
      return false;
    }
  }
  boot();
})();
