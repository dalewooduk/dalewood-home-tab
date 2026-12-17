"""Drag inside a framed page the way Birdy is framed.

The extension is injected into every frame. A finger drag should scroll that
frame, and it should not highlight the words under the finger.
"""

from __future__ import annotations

import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OVERLAY_JS = ROOT / "extension" / "overlay.js"
OVERLAY_CSS = ROOT / "extension" / "overlay.css"

STORY = "".join(
    f"<p id='p{i}'>Line {i}. The robin sang from the hedge at Dalewood and these words stay put while a finger drags.</p>"
    for i in range(40)
)


def _page(extra: str) -> str:
    return f"""<!doctype html>
<html><head><meta charset="utf-8"><style>
  body {{ margin: 0; font: 22px/1.45 Georgia, serif; }}
  p {{ user-select: text; -webkit-user-select: text; margin: 0 0 18px; }}
  a, button {{ font: inherit; }}
  #box {{ height: 280px; overflow-y: auto; border-top: 1px solid #ccc; }}
  #box p {{ margin: 0; padding: 18px; }}
</style></head>
<body>
  <a id="bird" href="#sang">Robin sang</a>
  <button id="play" type="button">Play</button>
  <input id="note" value="a note to keep">
  <div id="editable" contenteditable="true">Type here</div>
  <input id="volume" type="range" min="0" max="100" value="40">
  {extra}
  <script>
    window.__clicks = 0;
    document.addEventListener("click", () => {{ window.__clicks++; }});
  </script>
</body></html>"""


class OverlayDragTests(unittest.TestCase):
    def _frame(self, page, html):
        page.set_content(
            "<iframe id='birdy' style='position:absolute;inset:0;width:900px;height:700px;border:0'></iframe>",
            wait_until="domcontentloaded",
        )
        handle = page.query_selector("#birdy")
        frame = handle.content_frame()
        self.assertIsNotNone(frame)
        frame.set_content(html, wait_until="domcontentloaded")
        frame.add_style_tag(path=str(OVERLAY_CSS))
        frame.add_script_tag(path=str(OVERLAY_JS))
        frame.wait_for_timeout(30)
        self.assertTrue(frame.evaluate("() => window.top !== window"))
        return frame

    def test_a_drag_scrolls_the_frame_and_does_not_select_text(self):
        from playwright.sync_api import sync_playwright

        with sync_playwright() as playwright:
            browser = playwright.chromium.launch(headless=True)
            page = browser.new_page(viewport={"width": 900, "height": 700})
            try:
                frame = self._frame(page, _page(STORY))
                style = frame.evaluate(
                    """() => ({
                        p: getComputedStyle(document.querySelector('p')).userSelect,
                        webkit: getComputedStyle(document.querySelector('p')).webkitUserSelect,
                        input: getComputedStyle(document.querySelector('#note')).userSelect,
                        edit: getComputedStyle(document.querySelector('#editable')).userSelect,
                    })"""
                )
                self.assertEqual(style["p"], "none")
                self.assertEqual(style["webkit"], "none")
                self.assertEqual(style["input"], "text")
                self.assertEqual(style["edit"], "text")

                link = frame.locator("#bird")
                link.click()
                self.assertEqual(frame.evaluate("() => window.__clicks"), 1)
                self.assertEqual(frame.evaluate("() => location.hash"), "#sang")

                note = frame.locator("#note").bounding_box()
                self.assertIsNotNone(note)
                page.mouse.move(note["x"] + 16, note["y"] + 8)
                page.mouse.down()
                page.mouse.move(note["x"] + 16, note["y"] - 140, steps=10)
                page.mouse.up()
                self.assertEqual(frame.evaluate("() => document.scrollingElement.scrollTop"), 0)

                slider = frame.locator("#volume").bounding_box()
                self.assertIsNotNone(slider)
                page.mouse.move(slider["x"] + 24, slider["y"] + 8)
                page.mouse.down()
                page.mouse.move(slider["x"] + 24, slider["y"] - 120, steps=8)
                page.mouse.up()
                self.assertEqual(frame.evaluate("() => document.scrollingElement.scrollTop"), 0)

                spot = frame.evaluate(
                    """() => {
                        for (let y = window.innerHeight - 50; y > 120; y -= 24) {
                            const el = document.elementFromPoint(160, y);
                            if (el && el.tagName === "P") return { x: 160, y };
                        }
                        return null;
                    }"""
                )
                self.assertIsNotNone(spot, "no paragraph in the lower half of the frame")
                before = frame.evaluate("() => document.scrollingElement.scrollTop")
                page.mouse.move(spot["x"], spot["y"])
                page.mouse.down()
                page.mouse.move(spot["x"], spot["y"] - 4, steps=2)
                page.mouse.up()
                nudged = frame.evaluate("() => document.scrollingElement.scrollTop")
                self.assertLess(abs(nudged - before), 8)

                clicks_before = frame.evaluate("() => window.__clicks")
                page.mouse.move(spot["x"], spot["y"])
                page.mouse.down()
                page.mouse.move(spot["x"], max(20, spot["y"] - 200), steps=14)
                page.mouse.up()
                page.wait_for_timeout(80)
                scrolled = frame.evaluate("() => document.scrollingElement.scrollTop")
                selected = frame.evaluate("() => String(window.getSelection())")
                clicks = frame.evaluate("() => window.__clicks")
                self.assertGreater(scrolled, before + 40, (before, scrolled, spot))
                self.assertEqual(selected, "")
                self.assertEqual(clicks, clicks_before)
            finally:
                browser.close()

    def test_a_drag_scrolls_the_nearest_scrollable_ancestor(self):
        from playwright.sync_api import sync_playwright

        inner = "<div id='box'>" + "".join(f"<p id='in{i}'>Nested line {i} at Dalewood.</p>" for i in range(30)) + "</div>"
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch(headless=True)
            page = browser.new_page(viewport={"width": 900, "height": 700})
            try:
                frame = self._frame(page, _page(inner))
                box = frame.evaluate(
                    """() => {
                        const el = document.querySelector('#box');
                        const rect = el.getBoundingClientRect();
                        return { x: rect.left + 40, y: rect.bottom - 24 };
                    }"""
                )
                page.mouse.move(box["x"], box["y"])
                page.mouse.down()
                page.mouse.move(box["x"], max(8, box["y"] - 150), steps=12)
                page.mouse.up()
                page.wait_for_timeout(60)
                moved = frame.evaluate(
                    """() => ({
                        box: document.querySelector('#box').scrollTop,
                        page: document.scrollingElement.scrollTop,
                        selected: String(window.getSelection()),
                    })"""
                )
                self.assertGreater(moved["box"], 40, moved)
                self.assertEqual(moved["page"], 0)
                self.assertEqual(moved["selected"], "")
            finally:
                browser.close()
