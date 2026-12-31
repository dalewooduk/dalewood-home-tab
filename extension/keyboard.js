/* On-screen keyboard for the Pi touch display. A real keyboard still types as usual.
   Tablets, phones, and other remote browsers already have their own keyboard, so
   this one stays off there and only the Pi kiosk keeps it. */
(function () {
  function deviceHasNativeKeyboard() {
    const host = String(location.hostname || "").toLowerCase();
    const local = host === "localhost" || host === "127.0.0.1" || host === "[::1]" || host === "::1";
    const ua = navigator.userAgent || "";
    if (/Android|iPhone|iPad|iPod/i.test(ua)) return true;
    if (navigator.platform === "MacIntel" && navigator.maxTouchPoints > 1) return true;
    return !local;
  }

  if (deviceHasNativeKeyboard()) {
    document.documentElement.classList.add("native-kb");
  }

  const LETTERS = [
    ["1", "2", "3", "4", "5", "6", "7", "8", "9", "0", "⌫"],
    ["q", "w", "e", "r", "t", "y", "u", "i", "o", "p"],
    ["a", "s", "d", "f", "g", "h", "j", "k", "l"],
    ["⇧", "z", "x", "c", "v", "b", "n", "m", ".", "-"],
    ["?123", "space", "@", "Enter"],
  ];
  const SYMBOLS = [
    ["[", "]", "{", "}", "#", "%", "^", "*", "+", "="],
    ["_", "\\", "|", "~", "<", ">", "$", "£", "\"", "'"],
    [":", ";", ",", "?", "!", "`", "/", "&"],
    ["⇧", ".", "-", "_", ":", "/"],
    ["abc", "space", "@", "Enter"],
  ];

  function keyboard(root) {
    const host = document.createElement("div");
    host.className = "dw-keyboard";
    host.hidden = true;
    host.innerHTML = '<div class="dw-kb-bar"><span>Keyboard</span><button type="button" data-kb="close">Done</button></div><div class="dw-kb-rows"></div>';
    root.appendChild(host);
    const rows = host.querySelector(".dw-kb-rows");
    let symbols = false;
    let shift = false;

    function draw() {
      const layout = symbols ? SYMBOLS : LETTERS;
      rows.innerHTML = layout.map((row) => {
        return '<div class="dw-kb-row">' + row.map((key) => {
          const label = key === "space" ? "space" : key === "⇧" && shift ? "⇧" : key.length === 1 && shift ? key.toUpperCase() : key;
          const wide = key === "space" ? " wide" : key === "Enter" || key === "?123" || key === "abc" ? " mid" : "";
          return `<button type="button" class="dw-key${wide}" data-key="${key}">${label}</button>`;
        }).join("") + "</div>";
      }).join("");
    }

    function target() {
      const el = document.activeElement;
      if (!el) return null;
      const tag = el.tagName;
      if (tag === "INPUT" || tag === "TEXTAREA") return el;
      if (el.isContentEditable) return el;
      return null;
    }

    function insert(text) {
      const el = target();
      if (!el) return;
      if (el.isContentEditable) {
        document.execCommand("insertText", false, text);
        return;
      }
      const start = el.selectionStart ?? el.value.length;
      const end = el.selectionEnd ?? el.value.length;
      const next = el.value.slice(0, start) + text + el.value.slice(end);
      const proto = el.tagName === "TEXTAREA" ? HTMLTextAreaElement : HTMLInputElement;
      const setter = Object.getOwnPropertyDescriptor(proto.prototype, "value");
      if (setter && setter.set) setter.set.call(el, next);
      else el.value = next;
      const caret = start + text.length;
      try { el.setSelectionRange(caret, caret); } catch (err) { /* number inputs */ }
      el.dispatchEvent(new Event("input", { bubbles: true }));
    }

    function backspace() {
      const el = target();
      if (!el || el.isContentEditable) {
        document.execCommand("delete");
        return;
      }
      const start = el.selectionStart ?? el.value.length;
      const end = el.selectionEnd ?? el.value.length;
      const from = start === end ? Math.max(0, start - 1) : start;
      const next = el.value.slice(0, from) + el.value.slice(end);
      const proto = el.tagName === "TEXTAREA" ? HTMLTextAreaElement : HTMLInputElement;
      const setter = Object.getOwnPropertyDescriptor(proto.prototype, "value");
      if (setter && setter.set) setter.set.call(el, next);
      else el.value = next;
      try { el.setSelectionRange(from, from); } catch (err) { /* ignore */ }
      el.dispatchEvent(new Event("input", { bubbles: true }));
    }

    host.addEventListener("mousedown", (event) => event.preventDefault());
    host.addEventListener("click", (event) => {
      const key = event.target.closest("[data-key], [data-kb]");
      if (!key) return;
      if (key.dataset.kb === "close") { hide(); return; }
      const name = key.dataset.key;
      if (name === "⇧") { shift = !shift; draw(); return; }
      if (name === "?123" || name === "abc") { symbols = name === "?123"; shift = false; draw(); return; }
      if (name === "⌫") { backspace(); return; }
      if (name === "Enter") {
        const el = target();
        if (el && el.tagName === "TEXTAREA") insert("\n");
        else if (el && el.form) el.form.requestSubmit ? el.form.requestSubmit() : el.form.dispatchEvent(new Event("submit", { cancelable: true, bubbles: true }));
        return;
      }
      if (name === "space") { insert(" "); return; }
      const text = name.length === 1 && shift ? name.toUpperCase() : name;
      insert(text);
      if (shift && name.length === 1) { shift = false; draw(); }
    });

    function show() { host.hidden = false; root.classList.add("kb-open"); }
    function hide() { host.hidden = true; root.classList.remove("kb-open"); }
    function toggle() { host.hidden ? show() : hide(); }

    root.addEventListener("focusin", (event) => {
      const tag = event.target.tagName;
      if (tag === "INPUT" || tag === "TEXTAREA" || event.target.isContentEditable) show();
    });

    draw();
    return { show, hide, toggle, element: host };
  }

  window.DalewoodKeyboard = {
    attach(root) {
      if (deviceHasNativeKeyboard()) {
        document.documentElement.classList.add("native-kb");
        return window.DalewoodKeyboard;
      }
      if (!root || root.querySelector(":scope > .dw-keyboard")) return window.DalewoodKeyboard;
      const api = keyboard(root);
      window.DalewoodKeyboard.show = api.show;
      window.DalewoodKeyboard.hide = api.hide;
      window.DalewoodKeyboard.toggle = api.toggle;
      return window.DalewoodKeyboard;
    },
    show() {},
    hide() {},
    toggle() {},
  };
})();
