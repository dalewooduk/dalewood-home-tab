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
    screensaverMinutes: 5,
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
    } else {
      armIdle();
    }
  }

  let idleTimer = 0;
  function armIdle() {
    clearTimeout(idleTimer);
    const minutes = Number(nav.screensaverMinutes || 5);
    if (!minutes) return;
    idleTimer = setTimeout(() => { window.location.href = nav.screensaver; }, minutes * 60 * 1000);
  }

  document.addEventListener("pointermove", report, true);
  document.addEventListener("pointerdown", report, true);
  document.addEventListener("keydown", report, true);
  armCursor();

  if (window.DalewoodKeyboard) window.DalewoodKeyboard.attach(document.body);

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
      <button class="item" type="button" data-url="eufy">Eufy cameras</button>
      <button class="item" type="button" data-url="spotify">Spotify</button>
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
    if (key === "eufy") go(nav.eufy);
    else go(nav[key] || nav.home);
  });

  fetch(HOME + "api/nav").then((res) => res.json()).then((data) => { nav = Object.assign(nav, data); armIdle(); }).catch(() => armIdle());
  document.addEventListener("keydown", (event) => { if (event.key === "Escape") close(); });
})();
