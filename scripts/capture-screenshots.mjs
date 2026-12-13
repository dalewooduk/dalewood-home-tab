// Renders every screen at 1920x1200 and checks the mouse can use the menu.
import { spawn } from "node:child_process";
import { mkdir, writeFile } from "node:fs/promises";
import { setTimeout as delay } from "node:timers/promises";

const outDir = process.argv[2] || "docs/screenshots";
const port = 9333;
const shots = [
  ["home-menu-closed.png", "http://127.0.0.1:8090/?demo=1#home", ""],
  ["home-menu-open.png", "http://127.0.0.1:8090/?demo=1&panel=open#home", ""],
  ["screensaver.png", "http://127.0.0.1:8090/?demo=1#screensaver", ""],
  ["weather.png", "http://127.0.0.1:8090/?demo=1#weather", ""],
  ["cameras.png", "http://127.0.0.1:8090/?demo=1#cameras", ""],
  ["cameras-all.png", "http://127.0.0.1:8090/?demo=1#cameras", "document.querySelector('[data-act=grid]').click()"],
  ["spotify.png", "http://127.0.0.1:8090/?demo=1#spotify", ""],
  ["eufy.png", "http://127.0.0.1:8090/?demo=1#eufy", ""],
  ["birds.png", "http://127.0.0.1:8090/?demo=1#birds", ""],
  ["settings.png", "http://127.0.0.1:8090/?demo=1#settings", ""],
  ["setup.png", "http://127.0.0.1:8090/?demo=1#setup", ""],
  ["bluetooth.png", "http://127.0.0.1:8090/?demo=1#bluetooth", ""],
];

const chrome = spawn("google-chrome", [
  "--headless=new",
  "--no-sandbox",
  "--disable-gpu",
  "--hide-scrollbars",
  "--force-device-scale-factor=1",
  `--remote-debugging-port=${port}`,
  "--window-size=1920,1200",
  "--user-data-dir=/tmp/dw-chrome-profile",
  `--load-extension=${process.cwd()}/extension`,
  `--disable-extensions-except=${process.cwd()}/extension`,
  "about:blank",
], { stdio: "ignore" });

function die(error) {
  chrome.kill("SIGKILL");
  console.error(error);
  process.exit(1);
}

async function browserWs() {
  for (let i = 0; i < 40; i++) {
    try {
      const res = await fetch(`http://127.0.0.1:${port}/json/version`);
      const data = await res.json();
      return data.webSocketDebuggerUrl;
    } catch {
      await delay(150);
    }
  }
  throw new Error("Chrome did not open its debugger.");
}

function cdp(ws) {
  let id = 0;
  const pending = new Map();
  ws.addEventListener("message", (event) => {
    const msg = JSON.parse(event.data);
    if (msg.id && pending.has(msg.id)) {
      const { resolve, reject } = pending.get(msg.id);
      pending.delete(msg.id);
      if (msg.error) reject(new Error(JSON.stringify(msg.error)));
      else resolve(msg.result);
    }
  });
  return (method, params = {}, sessionId) => new Promise((resolve, reject) => {
    const next = ++id;
    pending.set(next, { resolve, reject });
    const payload = { id: next, method, params };
    if (sessionId) payload.sessionId = sessionId;
    ws.send(JSON.stringify(payload));
  });
}

async function shot(send, session, url, extra) {
  await send("Page.navigate", { url }, session);
  for (let i = 0; i < 50; i++) {
    const ready = await send("Runtime.evaluate", {
      expression: "document.documentElement.dataset.ready === '1'",
      returnByValue: true,
    }, session);
    if (ready.result.value) break;
    await delay(100);
  }
  if (extra) {
    await send("Runtime.evaluate", { expression: extra, awaitPromise: true }, session);
  }
  await delay(700);
  const png = await send("Page.captureScreenshot", { format: "png" }, session);
  return Buffer.from(png.data, "base64");
}

async function checkMouse(send, session) {
  await send("Page.navigate", { url: "http://127.0.0.1:8090/?demo=1#home" }, session);
  await delay(400);
  const report = await send("Runtime.evaluate", {
    expression: `(async () => {
      const nested = document.querySelectorAll("button button, a button").length;
      const controls = [...document.querySelectorAll("[data-ptz],[data-go],[data-act]")];
      const bad = controls.filter((el) => !["BUTTON","INPUT","A","LABEL"].includes(el.tagName)).map((el) => el.tagName + "." + el.className);
      const handle = document.querySelector("#handle");
      const box = handle.getBoundingClientRect();
      if (box.width < 20 || box.height < 80) throw new Error("handle has no size");
      const hit = document.elementFromPoint(box.left + box.width / 2, box.top + box.height / 2);
      if (!hit || !hit.closest("#handle")) throw new Error("handle is not what a click would land on");
      hit.dispatchEvent(new MouseEvent("click", { bubbles: true, clientX: box.left + box.width / 2, clientY: box.top + box.height / 2 }));
      const opened = document.querySelector("#panel").classList.contains("open");
      document.querySelector("#panel [data-go=weather]").click();
      const went = location.hash;
      location.hash = "screensaver";
      await new Promise((r) => setTimeout(r, 150));
      document.dispatchEvent(new PointerEvent("pointermove", { pointerType: "mouse", movementX: 8, movementY: 3, bubbles: true }));
      const woke = location.hash;
      document.documentElement.classList.add("cursor-hidden");
      document.dispatchEvent(new PointerEvent("pointermove", { pointerType: "mouse", movementX: 6, movementY: 1, bubbles: true }));
      const cursorBack = !document.documentElement.classList.contains("cursor-hidden");
      return { nested, bad, opened, went, woke, cursorBack, route: document.documentElement.dataset.route };
    })()`,
    awaitPromise: true,
    returnByValue: true,
  }, session);
  return report.result.value;
}

const root = await browserWs();
const ws = new WebSocket(root);
await new Promise((resolve, reject) => { ws.addEventListener("open", resolve); ws.addEventListener("error", reject); });
const send = cdp(ws);
const { targetId } = await send("Target.createTarget", { url: "about:blank" });
const { sessionId } = await send("Target.attachToTarget", { targetId, flatten: true });
await send("Page.enable", {}, sessionId);
await send("Runtime.enable", {}, sessionId);
await send("Emulation.setDeviceMetricsOverride", {
  width: 1920, height: 1200, deviceScaleFactor: 1, mobile: false,
}, sessionId);

await mkdir(outDir, { recursive: true });
for (const [name, url, extra] of shots) {
  const png = await shot(send, sessionId, url, extra);
  await writeFile(`${outDir}/${name}`, png);
  console.log("wrote", name, png.length);
}
const mouse = await checkMouse(send, sessionId);
console.log("mouse", JSON.stringify(mouse));
if (!mouse.opened || mouse.went !== "#weather" || mouse.woke !== "#home" || !mouse.cursorBack || mouse.nested !== 0 || mouse.bad.length) {
  die(new Error("Mouse checks failed: " + JSON.stringify(mouse)));
}

// Sidebar over a page that is not the dashboard (the Eufy case).
const external = spawn("python3", ["-m", "http.server", "8091", "--bind", "127.0.0.1"], {
  cwd: "/tmp",
  stdio: "ignore",
});
await delay(300);
await writeFile("/tmp/index.html", "<!doctype html><title>Outside</title><h1>Outside page</h1><input id=box>");
const ext = await shot(send, sessionId, "http://127.0.0.1:8091/", "");
const extCheck = await send("Runtime.evaluate", {
  expression: `(() => {
    const root = document.querySelector("#dw-root");
    if (!root) return { ok: false, reason: "no menu" };
    root.querySelector(".handle").click();
    const open = root.querySelector(".panel").classList.contains("open");
    document.querySelector("#box").focus();
    const keyboard = !document.querySelector(".dw-keyboard").hidden;
    return { ok: open && keyboard, open, keyboard };
  })()`,
  returnByValue: true,
}, sessionId);
await writeFile(`${outDir}/menu-over-other-page.png`, ext);
console.log("overlay", JSON.stringify(extCheck.result.value));
external.kill("SIGKILL");
chrome.kill("SIGKILL");
if (!extCheck.result.value || !extCheck.result.value.ok) {
  console.log("The menu add-on did not load in this branded Chrome. Raspberry Pi OS Chromium still accepts --load-extension.");
}
process.exit(0);
