"""Click, hover and touch the menu tab in a real browser.

The old screenshot check called element.click(), which fires even when the
tab has no size. These tests move the mouse and a touch point onto the tab.
"""

from __future__ import annotations

import os
import socket
import subprocess
import sys
import tempfile
import time
import unittest
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def _free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


class SidebarBrowserTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.port = _free_port()
        env = os.environ.copy()
        env["DALEWOOD_CONFIG"] = str(Path(cls.tmp.name) / "config.json")
        env["DALEWOOD_PORT"] = str(cls.port)
        env["DALEWOOD_NO_DISCOVER"] = "1"
        cls.proc = subprocess.Popen(
            [sys.executable, "-m", "dashboard"],
            cwd=str(ROOT),
            env=env,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
        )
        deadline = time.time() + 15
        last = ""
        while time.time() < deadline:
            if cls.proc.poll() is not None:
                last = cls.proc.stdout.read() if cls.proc.stdout else ""
                raise RuntimeError("dashboard exited\n" + last)
            try:
                urllib.request.urlopen(f"http://127.0.0.1:{cls.port}/api/health", timeout=0.5).read()
                return
            except Exception as exc:
                last = str(exc)
                time.sleep(0.15)
        raise RuntimeError("dashboard did not start: " + last)

    @classmethod
    def tearDownClass(cls):
        cls.proc.terminate()
        try:
            cls.proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            cls.proc.kill()
        if cls.proc.stdout:
            cls.proc.stdout.close()
        cls.tmp.cleanup()

    def test_menu_tab_with_mouse_hover_and_touch(self):
        from playwright.sync_api import sync_playwright

        url = f"http://127.0.0.1:{self.port}/?demo=1#home"
        viewports = [(1366, 768), (1920, 1080), (1920, 1200)]
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch(headless=True)
            context = browser.new_context(has_touch=True, viewport={"width": 1366, "height": 768})
            page = context.new_page()
            try:
                for width, height in viewports:
                    with self.subTest(width=width, height=height):
                        page.set_viewport_size({"width": width, "height": height})
                        page.goto(url, wait_until="domcontentloaded")
                        page.wait_for_function("() => document.documentElement.dataset.ready === '1'")
                        self._open_with_mouse(page)
                        self._open_with_hover(page)
                        self._open_with_touch(page)
            finally:
                browser.close()

    def test_touch_scrolls_settings_and_setup(self):
        from playwright.sync_api import sync_playwright

        with sync_playwright() as playwright:
            browser = playwright.chromium.launch(headless=True)
            context = browser.new_context(has_touch=True, viewport={"width": 1366, "height": 768})
            page = context.new_page()
            try:
                for route, skips in (("settings", 0), ("setup", 2)):
                    page.goto(f"http://127.0.0.1:{self.port}/?demo=1#{route}", wait_until="domcontentloaded")
                    page.wait_for_function("() => document.documentElement.dataset.ready === '1'")
                    for _ in range(skips):
                        page.locator("[data-act=setup-skip]").click()
                    info = page.evaluate(
                        """() => {
                            const view = document.querySelector('#view');
                            const stage = document.querySelector('#stage');
                            const cs = getComputedStyle(view);
                            return {
                                overflowY: cs.overflowY,
                                touchAction: cs.touchAction,
                                scroll: view.classList.contains('scroll'),
                                taller: view.scrollHeight > view.clientHeight + 40,
                                zoom: stage.style.zoom,
                                transform: stage.style.transform,
                            };
                        }"""
                    )
                    self.assertTrue(info["scroll"], info)
                    self.assertIn(info["overflowY"], ("auto", "scroll"))
                    self.assertNotEqual(info["touchAction"], "none")
                    self.assertTrue(info["zoom"])
                    self.assertEqual(info["transform"], "none")
                    self.assertTrue(info["taller"], info)
                    before = page.evaluate("() => document.querySelector('#view').scrollTop")
                    box = page.locator("#view").bounding_box()
                    x = box["x"] + min(180, box["width"] * 0.45)
                    y1 = box["y"] + box["height"] * 0.72
                    y2 = box["y"] + box["height"] * 0.22
                    cdp = page.context.new_cdp_session(page)
                    cdp.send("Input.dispatchTouchEvent", {"type": "touchStart", "touchPoints": [{"x": x, "y": y1, "id": 0}]})
                    for step in range(1, 8):
                        y = y1 + (y2 - y1) * step / 7
                        cdp.send("Input.dispatchTouchEvent", {"type": "touchMove", "touchPoints": [{"x": x, "y": y, "id": 0}]})
                    cdp.send("Input.dispatchTouchEvent", {"type": "touchEnd", "touchPoints": []})
                    page.wait_for_timeout(400)
                    after = page.evaluate("() => document.querySelector('#view').scrollTop")
                    self.assertGreater(after, before + 15, (route, before, after, info))
            finally:
                browser.close()

    def test_mouse_drag_scrolls_settings_and_a_drag_is_not_a_click(self):
        from playwright.sync_api import sync_playwright

        with sync_playwright() as playwright:
            browser = playwright.chromium.launch(headless=True)
            context = browser.new_context(has_touch=True, viewport={"width": 1366, "height": 768})
            page = context.new_page()
            try:
                page.goto(f"http://127.0.0.1:{self.port}/?demo=1#settings", wait_until="domcontentloaded")
                page.wait_for_function("() => document.documentElement.dataset.ready === '1'")
                page.wait_for_selector("#scrollhelp.on")
                self.assertEqual(page.evaluate("() => getComputedStyle(document.querySelector('#view')).touchAction"), "pan-y")
                before = page.evaluate("() => document.querySelector('#view').scrollTop")
                spot = page.evaluate(
                    """() => {
                        const view = document.querySelector('#view');
                        const rect = view.getBoundingClientRect();
                        for (let y = rect.bottom - 70; y > rect.top + 50; y -= 16) {
                            const x = rect.left + Math.min(220, rect.width * 0.3);
                            const el = document.elementFromPoint(x, y);
                            if (!el || el.closest('input, textarea, select, button, #scrollhelp')) continue;
                            return { x, y };
                        }
                        return null;
                    }"""
                )
                self.assertIsNotNone(spot, "no empty spot on Settings to drag")
                page.mouse.move(spot["x"], spot["y"])
                page.mouse.down()
                page.mouse.move(spot["x"], spot["y"] - 220, steps=12)
                page.mouse.up()
                page.wait_for_timeout(80)
                dragged = page.evaluate("() => document.querySelector('#view').scrollTop")
                self.assertGreater(dragged, before + 30, (before, dragged, spot))
                page.wait_for_timeout(900)

                page.evaluate("() => { document.querySelector('#view').scrollTop = 0; }")
                page.locator("#scroll-down").click()
                page.wait_for_timeout(50)
                self.assertGreater(page.evaluate("() => document.querySelector('#view').scrollTop"), 40)

                field = page.locator("#view input[name=brightness]")
                field.scroll_into_view_if_needed()
                held = page.evaluate("() => document.querySelector('#view').scrollTop")
                box = field.bounding_box()
                page.mouse.move(box["x"] + 20, box["y"] + 20)
                page.mouse.down()
                page.mouse.move(box["x"] + 20, box["y"] - 100, steps=8)
                page.mouse.up()
                page.wait_for_timeout(50)
                self.assertLess(abs(page.evaluate("() => document.querySelector('#view').scrollTop") - held), 8)

                button = page.locator("#view [data-go=bluetooth]")
                button.scroll_into_view_if_needed()
                button_box = button.bounding_box()
                page.mouse.move(button_box["x"] + 30, button_box["y"] + 20)
                page.mouse.down()
                page.mouse.move(button_box["x"] + 30, button_box["y"] - 160, steps=10)
                page.mouse.up()
                page.wait_for_timeout(200)
                self.assertIn("settings", page.evaluate("() => location.hash"))
            finally:
                browser.close()

    def test_section_timeout_blank_and_wake(self):
        from playwright.sync_api import sync_playwright

        url = f"http://127.0.0.1:{self.port}/?demo=1#home"
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch(headless=True)
            context = browser.new_context(has_touch=True, viewport={"width": 1366, "height": 768})
            page = context.new_page()
            try:
                page.goto(url, wait_until="domcontentloaded")
                page.wait_for_function("() => document.documentElement.dataset.ready === '1'")
                page.evaluate(
                    """() => {
                        const state = window.Dalewood;
                        state.config.display.screensaverMinutes = 4;
                        state.config.display.screenOffMinutes = 6;
                        state.config.display.screenOffDayMinutes = 6;
                        state.config.display.screenOffNightMinutes = 6;
                        state.config.display.keepAwake = { cameras: true, eufy: true };
                        window.__weather = 0;
                        window.__marks = { t0: Date.now(), saver: 0, off: 0 };
                        const orig = window.fetch;
                        window.fetch = (input, ...rest) => {
                            if (String(input).includes("/api/weather")) window.__weather += 1;
                            return orig(input, ...rest);
                        };
                        window.addEventListener("hashchange", () => {
                            if (location.hash === "#screensaver" && !window.__marks.saver) window.__marks.saver = Date.now();
                        });
                        const blank = document.getElementById("powerblank");
                        new MutationObserver(() => {
                            if (blank.classList.contains("on") && !window.__marks.off) window.__marks.off = Date.now();
                        }).observe(blank, { attributes: true });
                        window.DalewoodScreen.setMinute(100);
                        window.DalewoodScreen.arm();
                    }"""
                )
                page.wait_for_function("() => location.hash === '#screensaver'", timeout=4000)
                page.wait_for_function("() => document.getElementById('powerblank').classList.contains('on')", timeout=4000)
                marks = page.evaluate("() => window.__marks")
                self.assertGreater(marks["saver"], 0)
                self.assertGreater(marks["off"], marks["saver"])
                self.assertLess(marks["off"] - marks["saver"], 450, marks)
                self.assertLess(marks["off"] - marks["t0"], 1000, marks)
                self.assertTrue(page.evaluate("() => window.DalewoodScreen.dark()"))
                page.touchscreen.tap(680, 400)
                page.wait_for_function("() => location.hash === '#home'", timeout=3000)
                self.assertFalse(page.evaluate("() => document.getElementById('powerblank').classList.contains('on')"))
                page.evaluate("() => window.DalewoodScreen.blank()")
                page.wait_for_function("() => document.getElementById('powerblank').classList.contains('on')")
                page.locator("#powerblank").dispatch_event("mousedown")
                page.wait_for_function("() => !document.getElementById('powerblank').classList.contains('on')", timeout=2000)
                page.evaluate("() => window.DalewoodScreen.blank()")
                page.wait_for_function("() => document.getElementById('powerblank').classList.contains('on')")
                page.locator("#powerblank").dispatch_event("touchstart")
                page.wait_for_function("() => !document.getElementById('powerblank').classList.contains('on')", timeout=2000)
                self.assertFalse(page.evaluate("() => document.getElementById('panel').classList.contains('open')"))
                self.assertFalse(page.evaluate("() => window.DalewoodScreen.dark()"))
                page.wait_for_function("() => window.__weather > 0", timeout=3000)

                page.evaluate(
                    """() => {
                        window.Dalewood.config.display.screenOffMinutes = 30;
                        window.Dalewood.config.display.screenOffDayMinutes = 30;
                        window.Dalewood.config.display.screenOffNightMinutes = 30;
                        window.DalewoodScreen.setMinute(100);
                        window.DalewoodScreen.arm();
                    }"""
                )
                page.wait_for_function("() => location.hash === '#screensaver'", timeout=3000)
                page.mouse.move(20, 20)
                page.mouse.move(500, 300)
                page.wait_for_function("() => location.hash === '#home'", timeout=3000)
                self.assertFalse(page.evaluate("() => window.DalewoodScreen.dark()"))

                page.goto(f"http://127.0.0.1:{self.port}/?demo=1#cameras", wait_until="domcontentloaded")
                page.wait_for_function("() => document.documentElement.dataset.ready === '1'")
                page.evaluate(
                    """() => {
                        window.DalewoodScreen.setMinute(80);
                        window.DalewoodScreen.arm();
                    }"""
                )
                page.wait_for_timeout(700)
                self.assertIn("cameras", page.evaluate("() => location.hash"))
                self.assertFalse(page.evaluate("() => document.getElementById('powerblank').classList.contains('on')"))
                page.goto(f"http://127.0.0.1:{self.port}/?demo=1#eufy", wait_until="domcontentloaded")
                page.wait_for_function("() => document.documentElement.dataset.ready === '1'")
                self.assertEqual(page.evaluate("() => location.hash"), "#home")
                self.assertEqual(page.locator("#view iframe").count(), 0)

                page.goto(f"http://127.0.0.1:{self.port}/?demo=1&defaults=1#settings", wait_until="domcontentloaded")
                page.wait_for_function("() => document.documentElement.dataset.ready === '1'")
                page.wait_for_selector("[name=keep-cameras]")
                self.assertTrue(page.locator("[name=keep-cameras]").is_checked())
                self.assertEqual(page.locator("[name=keep-eufy]").count(), 0)
                self.assertFalse(page.locator("[name=feature-spotify]").is_checked())
                self.assertFalse(page.locator("[name=feature-eufy]").is_checked())
                self.assertTrue(page.locator("#panel [data-go=spotify]").evaluate("el => el.hidden"))
                self.assertTrue(page.locator("#panel [data-go=eufy]").evaluate("el => el.hidden"))
                self.assertFalse(page.locator("[name=keep-home]").is_checked())
                self.assertEqual(page.locator("[name=screensaverMinutes]").input_value(), "2")
                self.assertEqual(page.locator("[name=screenOffDayMinutes]").input_value(), "30")
                self.assertEqual(page.locator("[name=screenOffNightMinutes]").input_value(), "5")
                self.assertEqual(page.locator("[name=slideSeconds]").input_value(), "180")
                page.wait_for_function("() => (document.querySelector('#about-line') || {}).textContent.includes('1.0.10')")
                self.assertTrue(page.locator("#update-now").is_visible())
                self.assertTrue(page.evaluate("() => window.DalewoodScreen.keeps('cameras') && window.DalewoodScreen.keeps('eufy') && !window.DalewoodScreen.keeps('home')"))
            finally:
                browser.close()

    def test_camera_expand_keeps_the_menu_and_an_exit_button(self):
        from playwright.sync_api import sync_playwright

        with sync_playwright() as playwright:
            browser = playwright.chromium.launch(headless=True)
            context = browser.new_context(has_touch=True, viewport={"width": 1366, "height": 768})
            page = context.new_page()
            try:
                page.goto(f"http://127.0.0.1:{self.port}/?demo=1#cameras", wait_until="domcontentloaded")
                page.wait_for_function("() => document.documentElement.dataset.ready === '1'")
                page.locator(".ptzcard [data-mode=night]").click()
                self.assertTrue(page.locator(".ptzcard [data-mode=night]").evaluate("el => el.classList.contains('on')"))
                self.assertFalse(page.locator(".ptzcard [data-mode=day]").evaluate("el => el.classList.contains('on')"))
                page.locator("[data-act=fullscreen]").evaluate("el => el.click()")
                self.assertTrue(page.evaluate("() => document.body.classList.contains('cam-expanded')"))
                self.assertIsNone(page.evaluate("() => document.fullscreenElement"))
                self.assertTrue(page.locator("#fs-exit").is_visible())
                point = self._handle_point(page)
                self.assertTrue(point["x"] < 80)
                page.locator("#fs-exit").click()
                self.assertFalse(page.evaluate("() => document.body.classList.contains('cam-expanded')"))
                self.assertFalse(page.locator("#fs-exit").is_visible())

                page.evaluate(
                    """() => {
                        const stage = document.querySelector("#main-stage");
                        stage.dispatchEvent(new PointerEvent("pointerup", { bubbles: true }));
                        stage.dispatchEvent(new PointerEvent("pointerup", { bubbles: true }));
                    }"""
                )
                self.assertTrue(page.evaluate("() => document.body.classList.contains('cam-expanded')"))
                page.mouse.move(12, 400)
                page.mouse.down()
                page.mouse.move(140, 400, steps=6)
                page.mouse.up()
                page.wait_for_timeout(50)
                self.assertFalse(page.evaluate("() => document.body.classList.contains('cam-expanded')"))
                page.evaluate(
                    """() => {
                        document.querySelector('#panel').classList.remove('open');
                        document.querySelector('#scrim').hidden = true;
                    }"""
                )

                page.locator("[data-act=fullscreen]").evaluate("el => el.click()")
                box = page.locator("#main-stage").bounding_box()
                page.mouse.move(box["x"] + box["width"] * 0.5, box["y"] + box["height"] * 0.5)
                page.mouse.down()
                page.wait_for_timeout(850)
                self.assertFalse(page.evaluate("() => document.body.classList.contains('cam-expanded')"))
                page.mouse.up()

                self.assertEqual(page.locator(".fs-pad").count(), 1)
                self.assertFalse(page.locator(".fs-pad").is_visible())
                self.assertFalse(page.locator(".fs-zoom").is_visible())
                page.locator("[data-act=fullscreen]").evaluate("el => el.click()")
                self.assertTrue(page.evaluate("() => document.body.classList.contains('cam-expanded')"))
                pad = page.locator(".fs-pad")
                zoom = page.locator(".fs-zoom")
                self.assertTrue(pad.is_visible())
                self.assertTrue(zoom.is_visible())
                self.assertEqual(pad.locator("[data-ptz]").count(), 4)
                self.assertEqual(
                    pad.locator("[data-ptz]").evaluate_all("els => els.map(el => el.dataset.ptz)"),
                    ["0,1,0", "-1,0,0", "1,0,0", "0,-1,0"],
                )
                self.assertEqual(pad.locator(".home, .pset").count(), 0)
                self.assertEqual(
                    zoom.locator("[data-ptz]").evaluate_all("els => els.map(el => el.dataset.ptz)"),
                    ["0,0,1", "0,0,-1"],
                )
                style = pad.locator("[data-ptz='0,1,0']").evaluate(
                    """el => {
                        const css = getComputedStyle(el);
                        return { bg: css.backgroundColor, color: css.color };
                    }"""
                )
                zoom_style = zoom.locator("[data-ptz='0,0,1']").evaluate(
                    """el => {
                        const css = getComputedStyle(el);
                        return { bg: css.backgroundColor, color: css.color };
                    }"""
                )
                self.assertIn("rgba(0, 0, 0, 0.28)", style["bg"])
                self.assertTrue("0.7" in style["color"] or "0.70" in style["color"])
                self.assertIn("rgba(0, 0, 0, 0.28)", zoom_style["bg"])
                day_btn = page.locator(".daynight-float [data-mode=day]")
                self.assertTrue(day_btn.is_visible())
                day_box = day_btn.bounding_box()
                self.assertLess(day_box["height"], 64)
                box = pad.bounding_box()
                exit_box = page.locator("#fs-exit").bounding_box()
                handle = self._handle_point(page)
                self.assertGreater(box["x"], 80)
                self.assertGreater(box["y"], exit_box["y"] + exit_box["height"])
                self.assertGreater(box["x"], handle["x"] + 40)
                page.evaluate(
                    """() => {
                        window.Dalewood.demo = false;
                        window.Dalewood.cameras = [{ id: "yard", name: "Yard" }];
                        window.Dalewood.camIndex = 0;
                        window.__ptz = [];
                        const orig = window.fetch.bind(window);
                        window.fetch = (input, opts) => {
                            if (String(input).includes("/ptz")) {
                                window.__ptz.push(JSON.parse((opts && opts.body) || "{}"));
                                return Promise.resolve(new Response("{}", { status: 200, headers: { "Content-Type": "application/json" } }));
                            }
                            return orig(input, opts);
                        };
                    }"""
                )
                up = pad.locator("[data-ptz='0,1,0']")
                up_box = up.bounding_box()
                page.mouse.move(up_box["x"] + up_box["width"] / 2, up_box["y"] + up_box["height"] / 2)
                page.mouse.down()
                page.wait_for_timeout(850)
                self.assertTrue(page.evaluate("() => document.body.classList.contains('cam-expanded')"))
                page.mouse.up()
                page.wait_for_function("() => window.__ptz.length >= 2")
                moves = page.evaluate("() => window.__ptz")
                self.assertGreater(moves[0]["tilt"], 0)
                self.assertEqual(moves[-1], {"pan": 0, "tilt": 0, "zoom": 0})
                page.evaluate("() => { window.__ptz = []; }")
                zin = zoom.locator("[data-ptz='0,0,1']")
                zin_box = zin.bounding_box()
                page.mouse.move(zin_box["x"] + zin_box["width"] / 2, zin_box["y"] + zin_box["height"] / 2)
                page.mouse.down()
                page.wait_for_timeout(200)
                page.mouse.up()
                page.wait_for_function("() => window.__ptz.length >= 2")
                zooms = page.evaluate("() => window.__ptz")
                self.assertGreater(zooms[0]["zoom"], 0)
                self.assertEqual(zooms[-1], {"pan": 0, "tilt": 0, "zoom": 0})
                page.touchscreen.tap(up_box["x"] + up_box["width"] / 2, up_box["y"] + up_box["height"] / 2)
                page.touchscreen.tap(up_box["x"] + up_box["width"] / 2, up_box["y"] + up_box["height"] / 2)
                page.wait_for_timeout(80)
                self.assertTrue(page.evaluate("() => document.body.classList.contains('cam-expanded')"))
                page.locator("#fs-exit").click()
                self.assertFalse(page.evaluate("() => document.body.classList.contains('cam-expanded')"))
                self.assertFalse(page.locator(".fs-pad").is_visible())

                page.goto(f"http://127.0.0.1:{self.port}/?demo=1&reload=eufy#eufy", wait_until="domcontentloaded")
                page.wait_for_function("() => document.documentElement.dataset.ready === '1'")
                self.assertEqual(page.evaluate("() => location.hash"), "#home")
                self.assertEqual(page.locator("#view iframe").count(), 0)
                page.evaluate(
                    """() => {
                        window.Dalewood.config.features.eufy = true;
                        location.hash = "eufy";
                    }"""
                )
                page.wait_for_selector("#view iframe")
                allow = page.locator("#view iframe").get_attribute("allow") or ""
                self.assertNotIn("fullscreen", allow)
                self._handle_point(page)
            finally:
                browser.close()

    def test_home_shows_three_stills_and_stays_put(self):
        from playwright.sync_api import sync_playwright

        with sync_playwright() as playwright:
            browser = playwright.chromium.launch(headless=True)
            context = browser.new_context(has_touch=True, viewport={"width": 1920, "height": 1200})
            page = context.new_page()
            try:
                page.goto(f"http://127.0.0.1:{self.port}/?demo=1#home", wait_until="domcontentloaded")
                page.wait_for_function("() => document.documentElement.dataset.ready === '1'")
                info = page.evaluate(
                    """() => {
                        const main = document.querySelector('.main');
                        main.dataset.mark = 'stay';
                        window.Dalewood.weather = Object.assign({}, window.Dalewood.weather, { temp: 1.5, feels: 0.4 });
                        window.DalewoodScreen.patchHome();
                        const panel = getComputedStyle(document.querySelector('#panel'));
                        const bg = getComputedStyle(document.querySelector('.bgphoto'));
                        const hit = getComputedStyle(document.querySelector('.home-still .hit'));
                        return {
                            mark: document.querySelector('.main').dataset.mark,
                            stills: document.querySelectorAll('.home-still .feed').length,
                            labels: [...document.querySelectorAll('.home-still .lbl')].map((el) => el.textContent),
                            live: document.querySelectorAll('.home-still .live').length,
                            ptz: document.querySelectorAll('.ptzmini').length,
                            pills: document.querySelectorAll('.cam-pills button').length,
                            spot: document.querySelectorAll('.main .spot').length,
                            eufy: document.querySelectorAll('.main .bottom, .chip[data-go=eufy]').length,
                            noSpotify: main.classList.contains('no-spotify'),
                            noEufy: main.classList.contains('no-eufy'),
                            backdrop: panel.backdropFilter || '',
                            filter: bg.filter,
                            touch: hit.touchAction,
                            temp: document.querySelector('[data-home=wx-temp]').textContent,
                            videos: document.querySelectorAll('#view video').length,
                            src: document.querySelector('[data-home=cam-src]').textContent,
                        };
                    }"""
                )
                self.assertEqual(info["mark"], "stay")
                self.assertEqual(info["stills"], 3)
                self.assertEqual(info["labels"], ["Yard", "Lower Barn", "Cattle Shed"])
                self.assertEqual(info["live"], 0)
                self.assertEqual(info["ptz"], 0)
                self.assertEqual(info["pills"], 0)
                self.assertEqual(info["spot"], 0)
                self.assertEqual(info["eufy"], 0)
                self.assertTrue(info["noSpotify"])
                self.assertTrue(info["noEufy"])
                self.assertIn("none", info["backdrop"])
                self.assertEqual(info["filter"], "none")
                self.assertEqual(info["touch"], "manipulation")
                self.assertEqual(info["temp"], "1.5°")
                self.assertEqual(info["videos"], 0)
                self.assertEqual(info["src"], "3 stills")
                for index, name in enumerate(("Yard", "Lower Barn", "Cattle Shed")):
                    page.locator(".home-still .hit").nth(index).click()
                    page.wait_for_function("() => location.hash === '#cameras'")
                    self.assertEqual(page.evaluate("() => window.Dalewood.camIndex"), index)
                    self.assertIn(name, page.locator(".stagecam .cap").inner_text())
                    page.evaluate("() => { location.hash = 'home'; }")
                    page.wait_for_selector(".home-still .feed")
                    self.assertEqual(page.locator(".home-still .feed").count(), 3)
                    self.assertEqual(page.locator("#view video").count(), 0)
                    self.assertEqual(page.locator(".home-still .live").count(), 0)
            finally:
                browser.close()

    def test_home_stills_refresh_every_thirty_seconds(self):
        import io

        from PIL import Image
        from playwright.sync_api import sync_playwright

        buf = io.BytesIO()
        Image.new("RGB", (800, 450), (36, 92, 48)).save(buf, "JPEG", quality=84)
        jpeg = buf.getvalue()
        hits = []

        with sync_playwright() as playwright:
            browser = playwright.chromium.launch(headless=True)
            context = browser.new_context(has_touch=True, viewport={"width": 1920, "height": 1200})
            page = context.new_page()

            def cameras(route):
                route.fulfill(
                    status=200,
                    content_type="application/json",
                    body='[{"id":"yard","name":"Yard"},{"id":"barn","name":"Lower Barn"},{"id":"shed","name":"Cattle Shed"}]',
                )

            def preview(route):
                hits.append({"url": route.request.url, "at": time.time()})
                route.fulfill(status=200, content_type="image/jpeg", body=jpeg)

            try:
                page.route("**/cam/api/cameras", cameras)
                page.route("**/api/cameras/preview/**", preview)
                page.goto(f"http://127.0.0.1:{self.port}/#home", wait_until="domcontentloaded")
                page.wait_for_function("() => document.documentElement.dataset.ready === '1'")
                page.wait_for_function("() => document.querySelectorAll('.home-still img[src]').length === 3")
                self.assertEqual(page.locator(".home-still .feed").count(), 3)
                self.assertEqual(page.locator(".home-still .live").count(), 0)
                self.assertEqual(page.locator("#view video").count(), 0)
                first = [hit for hit in hits]
                self.assertGreaterEqual(len(first), 3)
                times = [hit["at"] for hit in first[:3]]
                self.assertGreaterEqual(times[1] - times[0], 0.25)
                self.assertGreaterEqual(times[2] - times[1], 0.25)
                page.wait_for_timeout(31000)
                refreshed = [hit for hit in hits if "fresh=1" in hit["url"]]
                self.assertGreaterEqual(len(refreshed), 3)
                refresh_times = [hit["at"] for hit in refreshed[:3]]
                self.assertGreaterEqual(refresh_times[1] - refresh_times[0], 0.25)
                self.assertGreaterEqual(refresh_times[2] - refresh_times[1], 0.25)
                self.assertEqual(page.locator("#view video").count(), 0)
                self.assertEqual(page.locator(".home-still .live").count(), 0)
                page.evaluate("() => { window.Dalewood.previewAt = Date.now() - 26000; location.hash = 'cameras'; }")
                page.wait_for_function("() => location.hash === '#cameras'")
                before = len(hits)
                page.evaluate("() => { location.hash = 'home'; }")
                page.wait_for_function("() => document.querySelectorAll('.home-still img[src]').length === 3")
                page.wait_for_timeout(1200)
                later = hits[before:]
                self.assertGreaterEqual(len(later), 3)
                self.assertTrue(all("fresh=1" in hit["url"] for hit in later[:3]))
            finally:
                browser.close()

    def test_bird_photo_uses_https_and_a_failed_picture_becomes_a_letter(self):
        from playwright.sync_api import sync_playwright

        with sync_playwright() as playwright:
            browser = playwright.chromium.launch(headless=True)
            context = browser.new_context(viewport={"width": 1366, "height": 768})
            page = context.new_page()
            try:
                page.goto(f"http://127.0.0.1:{self.port}/?demo=1#home", wait_until="domcontentloaded")
                page.wait_for_function("() => document.documentElement.dataset.ready === '1'")
                info = page.evaluate(
                    """() => {
                        const main = document.querySelector('.main');
                        main.dataset.mark = 'stay';
                        const demo = window.Dalewood.demo;
                        window.Dalewood.demo = false;
                        window.Dalewood.birds = {
                            today: 3,
                            birds: [
                                { name: 'Robin', time: '14:52', confidence: 96, image: 'https://upload.wikimedia.org/wikipedia/commons/robin.jpg' },
                                { name: 'Wren', time: '13:48', confidence: 80, image: '' },
                                { name: 'Dunnock', time: '13:10', confidence: 70, image: '/api/images/Prunella%20modularis' },
                            ],
                        };
                        window.DalewoodScreen.patchHome();
                        const root = document.querySelector('[data-home=bird-body]');
                        const hero = root.querySelector('.hero img');
                        const before = {
                            mark: main.dataset.mark,
                            hero: hero ? hero.getAttribute('src') : '',
                            marks: [...root.querySelectorAll('.birdmark')].map((el) => el.textContent),
                            api: [...root.querySelectorAll('img')].some((img) => (img.getAttribute('src') || '').indexOf('/api/images/') !== -1),
                        };
                        if (hero && hero.onerror) hero.onerror();
                        const after = {
                            imgs: root.querySelectorAll('.hero img').length,
                            letter: (root.querySelector('.hero .birdmark') || {}).textContent || '',
                            width: root.querySelector('.hero .birdmark') ? Math.round(parseFloat(getComputedStyle(root.querySelector('.hero .birdmark')).width)) : 0,
                        };
                        window.Dalewood.birds.birds[0].image = '';
                        window.DalewoodScreen.patchHome();
                        const cleared = (root.querySelector('.hero .birdmark') || {}).textContent || '';
                        window.Dalewood.birds.birds[0].image = 'https://upload.wikimedia.org/wikipedia/commons/robin.jpg';
                        window.DalewoodScreen.patchHome();
                        const restored = (root.querySelector('.hero img') || {}).getAttribute ? root.querySelector('.hero img').getAttribute('src') : '';
                        window.Dalewood.demo = demo;
                        return { before, after, cleared, restored, mark: main.dataset.mark };
                    }"""
                )
                self.assertEqual(info["mark"], "stay")
                self.assertEqual(info["before"]["mark"], "stay")
                self.assertEqual(info["before"]["hero"], "https://upload.wikimedia.org/wikipedia/commons/robin.jpg")
                self.assertEqual(info["before"]["marks"], ["W", "D"])
                self.assertFalse(info["before"]["api"])
                self.assertEqual(info["after"]["imgs"], 0)
                self.assertEqual(info["after"]["letter"], "R")
                self.assertEqual(info["after"]["width"], 72)
                self.assertEqual(info["cleared"], "R")
                self.assertEqual(info["restored"], "https://upload.wikimedia.org/wikipedia/commons/robin.jpg")
            finally:
                browser.close()

    def _handle_point(self, page):
        box = page.locator("#handle").bounding_box()
        self.assertIsNotNone(box, "the menu tab has no box")
        self.assertGreaterEqual(box["width"], 20, box)
        self.assertGreaterEqual(box["height"], 80, box)
        pill = page.locator("#handle i").bounding_box()
        self.assertIsNotNone(pill)
        self.assertGreater(pill["height"], 40)
        point = {"x": box["x"] + box["width"] / 2, "y": box["y"] + box["height"] / 2}
        hit = page.evaluate(
            """([x, y]) => {
                const el = document.elementFromPoint(x, y);
                return !!(el && el.closest && el.closest("#handle"));
            }""",
            [point["x"], point["y"]],
        )
        self.assertTrue(hit, "a click at the menu tab lands on the page behind it")
        return point

    def _open_with_mouse(self, page):
        self._close_panel(page)
        point = self._handle_point(page)
        page.mouse.click(point["x"], point["y"])
        self.assertTrue(self._panel_open(page))

    def _open_with_hover(self, page):
        self._close_panel(page)
        point = self._handle_point(page)
        page.mouse.move(page.viewport_size["width"] - 8, 12)
        page.mouse.move(point["x"], point["y"])
        page.wait_for_timeout(200)
        self.assertTrue(self._panel_open(page), "resting the mouse on the tab should open the menu")
        page.mouse.move(page.viewport_size["width"] - 8, 12)
        page.wait_for_timeout(700)
        self.assertFalse(self._panel_open(page), "moving the mouse away should close an unpinned menu")

    def _open_with_touch(self, page):
        self._close_panel(page)
        point = self._handle_point(page)
        page.touchscreen.tap(point["x"], point["y"])
        page.wait_for_timeout(150)
        self.assertTrue(self._panel_open(page), "a touch on the tab should open the menu")
        weather = page.locator('#panel [data-go="weather"]').bounding_box()
        self.assertIsNotNone(weather)
        page.touchscreen.tap(weather["x"] + weather["width"] / 2, weather["y"] + weather["height"] / 2)
        page.wait_for_timeout(250)
        self.assertIn("weather", page.evaluate("() => location.hash"))
        self.assertFalse(self._panel_open(page), "tapping Weather should open that page")

    def test_cameras_start_on_hd_and_use_shrunk_stills(self):
        import io

        from PIL import Image
        from playwright.sync_api import sync_playwright

        buf = io.BytesIO()
        Image.new("RGB", (800, 450), (36, 92, 48)).save(buf, "JPEG", quality=84)
        jpeg = buf.getvalue()
        snapshots = []
        previews = []
        streams = []

        with sync_playwright() as playwright:
            browser = playwright.chromium.launch(headless=True)
            context = browser.new_context(has_touch=True, viewport={"width": 1920, "height": 1200})
            page = context.new_page()

            def cameras(route):
                route.fulfill(
                    status=200,
                    content_type="application/json",
                    body='[{"id":"yard","name":"Yard"},{"id":"barn","name":"Lower Barn"},{"id":"shed","name":"Cattle Shed"}]',
                )

            def preview(route):
                previews.append(route.request.url)
                route.fulfill(status=200, content_type="image/jpeg", body=jpeg)

            def snapshot(route):
                snapshots.append(route.request.url)
                route.fulfill(status=200, content_type="image/jpeg", body=jpeg)

            def stream(route):
                body = route.request.post_data or "{}"
                streams.append(body)
                profile = "main" if '"main"' in body else "sub"
                route.fulfill(
                    status=200,
                    content_type="application/json",
                    body='{"name":"cam_yard_' + profile + '","profile":"' + profile + '"}',
                )

            def webrtc(route):
                route.fulfill(status=502, content_type="application/json", body='{"error":"no video"}')

            def daynight(route):
                route.fulfill(status=200, content_type="application/json", body='{"mode":"auto"}')

            try:
                page.route("**/cam/api/cameras", cameras)
                page.route("**/api/cameras/preview/**", preview)
                page.route("**/cam/api/cameras/*/snapshot**", snapshot)
                page.route("**/cam/api/cameras/*/stream**", stream)
                page.route("**/cam/rtc/api/webrtc**", webrtc)
                page.route("**/cam/api/cameras/*/daynight", daynight)
                page.goto(f"http://127.0.0.1:{self.port}/#cameras", wait_until="domcontentloaded")
                page.wait_for_function("() => document.documentElement.dataset.ready === '1'")
                page.wait_for_selector(".ptzcard [data-quality=hd]")
                self.assertTrue(page.locator('.ptzcard [data-quality=hd]').evaluate("el => el.classList.contains('on')"))
                self.assertFalse(page.locator('.ptzcard [data-quality=light]').evaluate("el => el.classList.contains('on')"))
                page.wait_for_timeout(800)
                self.assertGreaterEqual(len(previews), 3)
                self.assertEqual(snapshots, [])
                self.assertTrue(any('"main"' in item or '"profile": "main"' in item or '"profile":"main"' in item for item in streams))
                page.locator('.ptzcard [data-quality=light]').evaluate("el => el.click()")
                page.wait_for_function("() => window.Dalewood.camQuality === 'light'")
                page.wait_for_timeout(400)
                self.assertTrue(any('"sub"' in item for item in streams))
                page.locator("[data-act=fullscreen]").evaluate("el => el.click()")
                self.assertTrue(page.evaluate("() => document.body.classList.contains('cam-expanded')"))
                self.assertTrue(page.locator(".quality-float").is_visible())
                self.assertTrue(page.locator(".fs-pad").is_visible())
                self.assertTrue(page.locator(".fs-zoom").is_visible())
            finally:
                browser.close()

    def _close_panel(self, page):
        if not self._panel_open(page):
            return
        scrim = page.locator("#scrim").bounding_box()
        self.assertIsNotNone(scrim)
        page.mouse.click(scrim["x"] + scrim["width"] - 24, scrim["y"] + 30)
        page.wait_for_timeout(100)
        self.assertFalse(self._panel_open(page))

    def _panel_open(self, page) -> bool:
        return page.locator("#panel").evaluate("el => el.classList.contains('open')")
