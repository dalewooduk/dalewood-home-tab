/* Menu, pointer and idle behaviour on pages that are not the dashboard itself.
   A page inside a frame only reports mouse and touch activity. The top window draws the menu. */
(function () {
  const HOME = "http://127.0.0.1:8090/";
  let nav = {
    home: HOME + "#home",
    weather: HOME + "#weather",
    cameras: HOME + "#cameras",
    spotify: HOME + "#spotify",
    birds: HOME + "#birds",
    settings: HOME + "#settings",
    bluetooth: HOME + "#bluetooth",
    screensaver: HOME + "#screensaver",
    eufy: "https://mysecurity.eufylife.com",
    screensaverMinutes: 2,
    screenOffMinutes: 30,
    screenOffDayMinutes: 30,
    screenOffNightMinutes: 5,
    keepAwake: { cameras: true, eufy: true },
    cursorHideSeconds: 4,
  };

  function go(url) { window.location.href = url; }

  let cursorTimer = 0;
  function armCursor() {
    clearTimeout(cursorTimer);
    document.documentElement.classList.remove("dw-nocursor");
    cursorTimer = setTimeout(() => document.documentElement.classList.add("dw-nocursor"), (nav.cursorHideSeconds || 4) * 1000);
  }

  function report(event) {
    if (event && event.pointerType === "touch" && event.type === "pointermove") return;
    if (event && event.type === "pointermove" && !event.movementX && !event.movementY) return;
    armCursor();
    if (window.top !== window) {
      try { window.top.postMessage({ type: "dalewood-activity" }, "*"); } catch (err) { /* ignore */ }
    } else if (blanked) {
      wakeHere(event);
    } else {
      armIdle();
    }
  }

  let idleTimer = 0;
  let offTimer = 0;
  let blanked = false;
  let swallowUntil = 0;
  const cover = document.createElement("div");
  cover.style.cssText = "position:fixed;inset:0;background:#000;z-index:2147483646;display:none";
  function eufyStaysOn() {
    const map = nav.keepAwake || {};
    if (Object.prototype.hasOwnProperty.call(map, "eufy")) return !!map.eufy;
    return true;
  }
  function blankHere() {
    if (eufyStaysOn()) return;
    blanked = true;
    cover.style.display = "block";
    if (!cover.parentNode) document.documentElement.appendChild(cover);
    fetch(HOME + "api/system/blank", { method: "POST" }).catch(() => {});
  }
  function wakeHere(event) {
    if (Date.now() < swallowUntil) {
      if (event) { event.preventDefault(); event.stopPropagation(); }
    }
    if (!blanked) return;
    if (event) { event.preventDefault(); event.stopPropagation(); }
    swallowUntil = Date.now() + 700;
    blanked = false;
    cover.style.display = "none";
    fetch(HOME + "api/system/wake", { method: "POST" }).catch(() => {});
    armIdle();
  }
  cover.addEventListener("pointerdown", wakeHere, true);
  cover.addEventListener("pointermove", (event) => {
    if (event.pointerType === "touch") return;
    if (!event.movementX && !event.movementY) return;
    wakeHere(event);
  }, true);
  cover.addEventListener("click", wakeHere, true);
  let dragSuppressClick = false;
  document.addEventListener("click", (event) => {
    if (dragSuppressClick) {
      dragSuppressClick = false;
      event.preventDefault();
      event.stopPropagation();
      return;
    }
    if (Date.now() < swallowUntil) {
      event.preventDefault();
      event.stopPropagation();
    }
  }, true);
  function armIdle() {
    clearTimeout(idleTimer);
    clearTimeout(offTimer);
    if (eufyStaysOn() || blanked) return;
    const saver = Number(nav.screensaverMinutes);
    const hour = new Date().getHours();
    const minute = new Date().getMinutes();
    const daytime = (hour > 10 || (hour === 10 && minute >= 0)) && hour < 21;
    const dayOff = Number(nav.screenOffDayMinutes);
    const nightOff = Number(nav.screenOffNightMinutes);
    const fallback = Number(nav.screenOffMinutes);
    const scheduled = daytime
      ? (Number.isFinite(dayOff) ? dayOff : fallback)
      : (Number.isFinite(nightOff) ? nightOff : fallback);
    const saverMin = Number.isFinite(saver) ? saver : 2;
    const offMin = Number.isFinite(scheduled) ? scheduled : (daytime ? 30 : 5);
    const offAt = offMin > 0 ? Date.now() + offMin * 60 * 1000 : 0;
    if (saverMin > 0) {
      idleTimer = setTimeout(() => {
        const back = encodeURIComponent(location.href);
        const extra = offAt ? "&offat=" + offAt : "";
        window.location.href = HOME + "?back=" + back + extra + "#screensaver";
      }, saverMin * 60 * 1000);
    }
    if (offMin > 0) offTimer = setTimeout(blankHere, offMin * 60 * 1000);
  }

  document.addEventListener("pointermove", report, true);
  document.addEventListener("pointerdown", report, true);
  document.addEventListener("keydown", report, true);
  armCursor();

  if (window.DalewoodKeyboard) window.DalewoodKeyboard.attach(document.body);

  function installFingerScroll() {
    let dragGesture = null;
    let dragGlide = 0;

    function dragEl(node) {
      if (!node) return null;
      return node.nodeType === 1 ? node : node.parentElement;
    }

    function dragBlocked(event) {
      if (blanked) return true;
      if (event.button && event.button !== 0) return true;
      if (event.isPrimary === false) return true;
      const el = dragEl(event.target);
      if (!el || !el.closest) return true;
      if (el === cover) return true;
      if (el.closest("#dw-root, .dw-keyboard")) return true;
      return !!el.closest("input, textarea, select, button, a, audio, video, label, summary, [contenteditable], [role='slider'], [role='button'], [role='link']");
    }

    function dragZoom(el) {
      let scale = 1;
      let node = el;
      while (node && node.nodeType === 1) {
        const value = parseFloat(getComputedStyle(node).zoom);
        if (value && !Number.isNaN(value)) scale *= value;
        node = node.parentElement;
      }
      return scale || 1;
    }

    function dragScroller(node) {
      let el = dragEl(node);
      while (el && el !== document.body && el !== document.documentElement) {
        const oy = getComputedStyle(el).overflowY;
        if ((oy === "auto" || oy === "scroll" || oy === "overlay") && el.scrollHeight > el.clientHeight + 8) {
          return { scroller: el, windowScroll: false };
        }
        el = el.parentElement;
      }
      return { scroller: document.scrollingElement || document.documentElement, windowScroll: true };
    }

    function dragTop(gesture) {
      if (gesture.windowScroll) return window.scrollY || gesture.scroller.scrollTop || 0;
      return gesture.scroller.scrollTop;
    }

    function dragBy(gesture, delta) {
      if (!delta) return;
      gesture.writing = true;
      if (gesture.windowScroll) window.scrollBy(0, delta);
      else gesture.scroller.scrollTop += delta;
      gesture.expected = dragTop(gesture);
      gesture.writing = false;
    }

    function dragOnScroll() {
      const gesture = dragGesture;
      if (!gesture || gesture.writing) return;
      if (Math.abs(dragTop(gesture) - gesture.expected) <= 1) return;
      gesture.native = true;
    }

    function onFingerDown(event) {
      if (dragBlocked(event)) return;
      const found = dragScroller(event.target);
      if (!found || !found.scroller) return;
      cancelAnimationFrame(dragGlide);
      const listen = found.windowScroll ? window : found.scroller;
      listen.addEventListener("scroll", dragOnScroll, { passive: true });
      const gesture = {
        id: event.pointerId,
        scroller: found.scroller,
        windowScroll: found.windowScroll,
        listen,
        startY: event.clientY,
        lastY: event.clientY,
        expected: 0,
        lastT: performance.now(),
        velocity: 0,
        dragged: false,
        native: false,
        writing: false,
        zoom: dragZoom(found.scroller),
      };
      gesture.expected = dragTop(gesture);
      dragGesture = gesture;
    }

    function onFingerMove(event) {
      const gesture = dragGesture;
      if (!gesture || event.pointerId !== gesture.id || gesture.native) return;
      if (Math.abs(dragTop(gesture) - gesture.expected) > 2) {
        gesture.native = true;
        return;
      }
      const dy = event.clientY - gesture.startY;
      if (!gesture.dragged) {
        if (Math.abs(dy) < 8) return;
        gesture.dragged = true;
        const cap = dragEl(event.target) || gesture.scroller;
        try { cap.setPointerCapture(event.pointerId); } catch (err) { /* the pointer may already be gone */ }
      }
      const now = performance.now();
      const delta = (gesture.lastY - event.clientY) / (gesture.zoom || 1);
      const dt = Math.max(1, now - gesture.lastT);
      gesture.velocity = delta / dt;
      dragBy(gesture, delta);
      gesture.lastY = event.clientY;
      gesture.lastT = now;
      event.preventDefault();
    }

    function onFingerEnd(event) {
      const gesture = dragGesture;
      if (!gesture || (event && event.pointerId !== gesture.id)) return;
      gesture.listen.removeEventListener("scroll", dragOnScroll);
      try {
        const cap = dragEl(event && event.target) || gesture.scroller;
        cap.releasePointerCapture(gesture.id);
      } catch (err) { /* not captured */ }
      if (gesture.dragged) {
        dragSuppressClick = true;
        setTimeout(() => { dragSuppressClick = false; }, 500);
      }
      if (gesture.dragged && !gesture.native) {
        const useWindow = gesture.windowScroll;
        const scroller = gesture.scroller;
        let velocity = gesture.velocity;
        let last = performance.now();
        const step = (now) => {
          const dt = Math.min(34, now - last);
          last = now;
          const delta = velocity * dt;
          if (useWindow) window.scrollBy(0, delta);
          else scroller.scrollTop += delta;
          velocity *= Math.pow(0.92, dt / 16);
          if (Math.abs(velocity) > 0.04 && dragGesture === null) dragGlide = requestAnimationFrame(step);
        };
        dragGlide = requestAnimationFrame(step);
      }
      dragGesture = null;
    }

    document.addEventListener("selectstart", (event) => {
      const el = dragEl(event.target);
      if (el && el.closest && el.closest("input, textarea, [contenteditable]")) return;
      event.preventDefault();
    }, true);
    document.addEventListener("pointerdown", onFingerDown, true);
    document.addEventListener("pointermove", onFingerMove, { capture: true, passive: false });
    document.addEventListener("pointerup", onFingerEnd, true);
    document.addEventListener("pointercancel", onFingerEnd, true);
  }

  installFingerScroll();

  if (window.top !== window) {
    armIdle = function () {};
    return;
  }

  const root = document.createElement("div");
  root.id = "dw-root";
  root.innerHTML = `
    <button class="handle" type="button" aria-label="Open the Dalewood menu"><i></i></button>
    <button class="scrim" type="button" aria-label="Close the menu" hidden></button>
    <nav class="panel" aria-label="Dalewood Farm">
      <div class="brand"><div class="badge">⌂</div><div><div class="t1">Dalewood Farm</div><div class="t2">Menu</div></div></div>
      <button class="item" type="button" data-url="home">Home</button>
      <button class="item" type="button" data-url="weather">Weather</button>
      <button class="item" type="button" data-url="cameras">Cameras</button>
      <button class="item" type="button" data-url="eufy" hidden>Eufy cameras</button>
      <button class="item" type="button" data-url="spotify" hidden>Spotify</button>
      <button class="item" type="button" data-url="birds">BirdNET</button>
      <div class="sep"></div>
      <button class="item" type="button" data-url="settings">Settings</button>
      <button class="item" type="button" data-act="keyboard">Keyboard</button>
      <div class="foot">Move the mouse and the pointer comes back.</div>
    </nav>`;
  document.documentElement.appendChild(root);
  const panel = root.querySelector(".panel");
  const scrim = root.querySelector(".scrim");
  const handle = root.querySelector(".handle");
  let pinned = false;
  let closeTimer = 0;
  function open(pin) { panel.classList.add("open"); scrim.hidden = false; if (pin) pinned = true; }
  function close() { panel.classList.remove("open"); scrim.hidden = true; pinned = false; }
  handle.addEventListener("click", () => {
    if (panel.classList.contains("open") && pinned) close();
    else open(true);
  });
  handle.addEventListener("pointerenter", (event) => { if (event.pointerType === "mouse") { clearTimeout(closeTimer); open(false); } });
  handle.addEventListener("pointerleave", (event) => { if (event.pointerType === "mouse") closeTimer = setTimeout(() => { if (!pinned) close(); }, 350); });
  panel.addEventListener("pointerenter", (event) => { if (event.pointerType === "mouse") clearTimeout(closeTimer); });
  panel.addEventListener("pointerleave", (event) => { if (event.pointerType === "mouse") closeTimer = setTimeout(() => { if (!pinned) close(); }, 350); });
  scrim.addEventListener("click", close);
  root.addEventListener("click", (event) => {
    if (event.target.closest("[data-act=keyboard]") && window.DalewoodKeyboard) window.DalewoodKeyboard.toggle();
    const item = event.target.closest("[data-url]");
    if (!item) return;
    const key = item.dataset.url;
    const features = nav.features || {};
    if (key === "spotify" && !features.spotify) return;
    if (key === "eufy" && !features.eufy) return;
    if (key === "eufy") go(nav.eufy);
    else go(nav[key] || nav.home);
  });

  fetch(HOME + "api/nav").then((res) => res.json()).then((data) => {
    nav = Object.assign(nav, data);
    const features = nav.features || {};
    const spot = root.querySelector('[data-url="spotify"]');
    const eufy = root.querySelector('[data-url="eufy"]');
    if (spot) spot.hidden = !features.spotify;
    if (eufy) eufy.hidden = !features.eufy;
    armIdle();
  }).catch(() => armIdle());
  document.addEventListener("keydown", (event) => { if (event.key === "Escape") close(); });
})();
