"use strict";

// The pet, and the bubble it opens into: draws the views the Python side shows and sends back what the learner does.
// Every word on screen comes from Python; this page only lays it out.
const app = (() => {
  let api = null;
  let framed = null;
  let shown = null;
  let folded = true;
  let petState = null;
  let lastActive = Date.now(); // the learner's last touch, for reminders
  let keyHandler = null;   // a view's own keys, tried before its buttons
  let eventHandler = null; // a view's own events
  let listening = false;
  let away = false; // folded by the window losing focus, to open again when it comes back
  let backAt = 0;

  const KEYS = {
    " ": "enter", Enter: "enter", Escape: "esc", Tab: "tab",
    ArrowUp: "up", ArrowDown: "down", ArrowLeft: "left", ArrowRight: "right",
  };

  // Line icons, drawn in the text's colour.
  const ICONS = {
    back: ["M19 12H5", "M11 6l-6 6 6 6"],
    home: ["M4 11l8-7 8 7", "M6 9.5V20h12V9.5"],
    fold: ["M6 9l6 6 6-6"],
    speaker: ["M4 9h4l5-4v14l-5-4H4z", "M16.5 9a4 4 0 0 1 0 6", "M19 6.5a8 8 0 0 1 0 11"],
    mic: ["M12 3a3 3 0 0 0-3 3v6a3 3 0 0 0 6 0V6a3 3 0 0 0-3-3z", "M5 11a7 7 0 0 0 14 0", "M12 18v3"],
    keyboard: ["M3 6.5h18v11H3z", "M7 10.5h.01", "M11 10.5h.01", "M15 10.5h.01", "M8 14h8"],
  };

  function icon(name) {
    const ns = "http://www.w3.org/2000/svg";
    const svg = document.createElementNS(ns, "svg");
    svg.setAttribute("viewBox", "0 0 24 24");
    svg.setAttribute("class", "glyph");
    svg.setAttribute("aria-hidden", "true");
    for (const d of ICONS[name]) {
      const path = document.createElementNS(ns, "path");
      path.setAttribute("d", d);
      svg.append(path);
    }
    return svg;
  }

  function el(tag, props = {}, ...children) {
    const node = document.createElement(tag);
    for (const [name, value] of Object.entries(props)) {
      if (value === undefined || value === null || value === false) continue;
      if (name === "class") node.className = value;
      else if (name === "text") node.textContent = value;
      else if (name.startsWith("on")) node.addEventListener(name.slice(2), value);
      else node.setAttribute(name, value);
    }
    node.append(...children.flat(Infinity).filter((c) => c !== null && c !== undefined && c !== false && c !== ""));
    return node;
  }

  function send(name, value = null) {
    lastActive = Date.now();
    if (api) api.act(name, value);
  }

  // Messages from Python

  function receive(message) {
    if ("frame" in message) drawFrame(message.frame);
    if ("pet" in message) takePet(message.pet);
    if ("view" in message) draw(message.view);
    if ("open" in message) open();
    if ("event" in message) take(message.event);
    if ("note" in message) note(message.note);
    if ("quiz" in message) showQuiz(message.quiz);
    if ("quiet" in message) {
      quiet = message.quiet;
      if (quiet) dropQuiz();
    }
    if ("busy" in message) document.body.classList.toggle("busy", message.busy);
  }

  function drawFrame(frame) {
    framed = frame;
    document.title = frame.title;
    const back = document.getElementById("back");
    back.replaceChildren(icon("back"), el("kbd", { text: keyName("esc") }));
    back.title = frame.back || "";
    back.onclick = goBack;
    const fold = document.getElementById("fold");
    fold.replaceChildren(icon("fold"));
    fold.title = frame.fold;
    fold.onclick = foldUp;
    document.getElementById("menu").replaceChildren(...frame.menu.map((b) => el("button", { text: b.label,
      onclick: () => {
        hideMenu();
        if (b.action === "go") open();
        else hideMenu();
        send(b.action, b.value ?? null);
      } })));
    if (shown) showBack(shown);
  }

  function showBack(view) {
    const back = document.getElementById("back");
    back.hidden = !(framed && framed.back);
    back.classList.toggle("bare", view.buttons.some((b) => b.key === "esc")); // a button already shows Esc
  }

  // Back a level, by the arrow or Esc alike: a button the view gives Esc, else up to the home page, and from there
  // down to the cat.
  function goBack() {
    const own = shown && shown.buttons.find((b) => b.key === "esc");
    if (own) press(own);
    else if (shown && shown.kind === "home") foldUp();
    else send("back");
  }

  function draw(view) {
    const main = document.getElementById("main");
    const stay = shown && view.place && view.place === shown.place ? main.scrollTop : 0; // the same thing again
    shown = view;
    keyHandler = eventHandler = null;
    listening = false;
    document.body.classList.remove("busy");
    const body = VIEWS[view.kind](view);
    document.getElementById("where").replaceChildren(...head(view));
    showBack(view);
    document.getElementById("view").replaceChildren(body, buttons(view.buttons));
    main.scrollTop = stay;
    shape(view);
    makeRing();
    refocus();
  }

  // The view's field takes the keys back whenever it could have lost them: drawn while folded, after a button was
  // pressed, when the bubble opens or the window comes back to the front.
  function refocus() {
    const field = document.querySelector("#view [autofocus]");
    if (field && !folded && document.activeElement !== field) field.focus();
  }

  function take(event) {
    if (event.kind === "listening") {
      listening = event.on;
      mood();
      for (const mic of document.querySelectorAll(".mic")) {
        mic.classList.toggle("on", listening);
        mic.querySelector(".say").textContent = listening ? mic.dataset.on : mic.dataset.label;
      }
      return;
    }
    if (eventHandler) eventHandler(event);
  }

  function note({ text, tone }) {
    if (tone === "good") cheer();
    if (folded) {
      say(text, tone === "bad" ? 7000 : 3500);
      return;
    }
    const item = el("div", { class: `note ${tone}`, text });
    document.getElementById("notes").append(item);
    setTimeout(() => item.classList.add("gone"), tone === "bad" ? 7000 : 3500);
    setTimeout(() => item.remove(), tone === "bad" ? 7400 : 3900);
  }

  function down() {
    const box = document.querySelector("#view .log") || document.getElementById("main");
    box.scrollTop = box.scrollHeight;
  }

  function share(part, whole) {
    return whole ? (100 * part) / whole : 0;
  }

  // Parts every view has

  function head(view) {
    const parts = [el("h1", { text: view.title })];
    if (view.progress) {
      const [done, total] = view.progress;
      parts.push(el("div", { class: "bar" }, el("i", { style: `width: ${share(done, total)}%` })),
        el("span", { class: "count", text: `${done} / ${total}` }));
    }
    if (view.aside) parts.push(el("span", { class: "aside", text: view.aside }));
    return parts;
  }

  function action(b) {
    return el("button", { class: `act${b.primary ? " primary" : ""}`, onclick: () => press(b) },
      b.label, b.key ? el("kbd", { text: keyName(b.key) }) : null);
  }

  function minor(b) {
    return el("button", { class: "minor", onclick: () => press(b) },
      b.label, b.key ? el("kbd", { text: keyName(b.key) }) : null);
  }

  // The main buttons in a row, the small ones in a line under them.
  function buttons(list) {
    const main = list.filter((b) => !b.minor);
    const small = list.filter((b) => b.minor);
    return el("div", { class: "buttons" },
      main.length ? el("div", { class: "main" }, main.map(action)) : null,
      small.length ? el("div", { class: "small" }, small.map(minor)) : null);
  }

  // Every button of a view in a ring the arrow keys move a highlight around, starting on the main one, so a learner
  // without a mouse reaches the small ones too; Enter presses the highlighted one once it has moved.
  let ring = [];
  let ringAt = -1;
  let ringMoved = false;

  function makeRing() {
    ring = [];
    ringAt = -1;
    ringMoved = false;
  }

  function lightRing() {
    ring.forEach((b, n) => b.classList.toggle("ring", ringMoved && n === ringAt));
    document.body.classList.toggle("ringing", ringMoved);
  }

  // Gathered when an arrow is pressed: drawn while folded, the buttons are not laid out yet. `to` picks a button.
  function moveRing(step, to = null) {
    ring = [...document.getElementById("view").querySelectorAll("button")]
      .filter((b) => !b.classList.contains("play") && b.offsetParent);
    const n = ring.length;
    if (!n) return false;
    if (to) {
      ringAt = Math.max(0, ring.findIndex(to));
    } else if (ringAt < 0) {
      const main = ring.findIndex((b) => b.matches(".primary, .today"));
      ringAt = main < 0 ? (step > 0 ? 0 : n - 1) : (main + step + n) % n;
    } else {
      ringAt = (ringAt + step + n) % n;
    }
    ringMoved = true;
    lightRing();
    ring[ringAt].scrollIntoView({ block: "nearest" });
    return true;
  }

  // A button marked "field" sends what was typed in the view's field.
  function press(b) {
    const field = document.querySelector("#view input, #view textarea");
    send(b.action, b.field && field ? field.value : b.value ?? null);
    setTimeout(refocus);
  }

  function keyName(key) {
    const mod = /Mac/.test(navigator.platform) ? "\u2318" : "Ctrl ";
    return { enter: "\u21b5", esc: "Esc", tab: "Tab", up: "\u2191", down: "\u2193", "mod+enter": `${mod}\u21b5` }[key]
      ?? key.toUpperCase();
  }

  // The microphone: hold it to talk, or press it once to start and again to stop.
  // Hold it, or press it once (or Enter) to start and again to stop.
  function mic({ label, on }) {
    let pressedAt = 0;
    let stopOnRelease = false;
    const button = el("button", { class: `mic${listening ? " on" : ""}` },
      el("span", { class: "say", text: listening ? on : label }), el("kbd", { text: keyName("enter") }));
    button.dataset.label = label;
    button.dataset.on = on;
    button.addEventListener("pointerdown", () => {
      if (listening) {
        send("stop");
        stopOnRelease = false;
      } else {
        send("talk");
        pressedAt = Date.now();
        stopOnRelease = true;
      }
    });
    button.addEventListener("pointerup", () => {
      if (stopOnRelease && Date.now() - pressedAt > 400) send("stop");
      stopOnRelease = false;
    });
    return button;
  }

  // Where the learner answers in their own words: by voice first, the way a messaging app does it, with a switch to a
  // field. Talking, Enter starts and stops and E switches, as in the terminal; typing, the field keeps the keys: Enter sends, Up on an
  // empty field switches back. Tab hears it again; Down goes to the buttons. The choice is kept for next time.
  function talkRow(v) {
    const field = el("input", { type: "text", placeholder: v.field, spellcheck: "false", autofocus: !v.mic });
    const row = el("div", { class: "talk" });
    const box = el("label", { class: "field" }, field, el("kbd", { text: keyName("enter") })); // Enter sends
    let typing = !v.mic || localStorage.getItem("typing") === "1";
    const toggle = v.mic ? el("button", { class: "switch" }) : null;
    const mode = (toTyping) => {
      typing = toTyping;
      localStorage.setItem("typing", typing ? "1" : "0");
      toggle.replaceChildren(icon(typing ? "mic" : "keyboard"), el("kbd", { text: keyName(typing ? "up" : "e") }));
      toggle.title = typing ? v.mic.voice : v.mic.typing;
      field.autofocus = typing;
      row.replaceChildren(toggle, typing ? box : mic(v.mic));
      ringAt = -1;
      ringMoved = false;
      if (typing) field.focus();
      else if (document.activeElement) document.activeElement.blur();
    };
    if (v.mic) {
      toggle.onclick = () => mode(!typing);
      mode(typing);
    } else {
      row.append(box);
    }
    field.addEventListener("keydown", (e) => {
      if (e.isComposing) return;
      if (e.key === "Enter") {
        if (field.value.trim()) send("answer", field.value);
        e.preventDefault();
      } else if (e.key === "Tab") {
        const again = v.buttons.find((b) => b.key === "tab");
        if (again) press(again);
        e.preventDefault();
      } else if (e.key === "ArrowDown") {
        field.blur();
        moveRing(0, (b) => !b.matches(".mic, .switch"));
        e.preventDefault();
      } else if (e.key === "ArrowUp" && v.mic && !field.value) {
        mode(false);
        e.preventDefault();
      }
    });
    keyHandler = (key) => {
      if (typing) {
        if (key !== "up") return false;
        ringMoved = false;
        lightRing();
        field.focus();
        return true;
      }
      if (key === "enter" && !ringMoved) {
        send(listening ? "stop" : "talk");
        return true;
      }
      if (key === "e") {
        mode(true);
        return true;
      }
      return false;
    };
    return row;
  }

  // The cat: click it to open where the learner left off, click again to fold it away; drag it anywhere. What it opens
  // is a strip beside it for study and practice, one item at a time, and a small panel for every other page.

  const pet = document.getElementById("pet");
  // Steps of a study flow go in the strip; a question from a panel page stays in the panel, only as tall as it needs.
  const STRIP = (view) => view.kind === "card" || view.kind === "exercise"
    || (view.kind === "message" && Boolean(view.soon || view.progress));
  let pressedAt = null; // where a press began, so a drag is not taken for a click
  let cheering = null;

  // The cat in pixels, 12 by 10, a frame for each mood; the colours are its own, the same in light and dark.
  const CAT = {
    body: [".X........X.", ".XX......XX.", ".XCX....XCX.", ".XXXXXXXXXX.", ".XEXXXXXXEX.", ".XXXXNNXXXX.",
      ".XCXWWWWXCX.", "..XWWWWWWX..", "..XXXXXXXX..", "..DD.DD.DD.."],
    eyes: {
      open: [[4, ".XEXXXXXXEX."]],
      shut: [[4, ".XDDXXXXDDX."]],
      happy: [[3, ".XXEXXXXEXX."], [4, ".XEXEXXEXEX."]],
      sleepy: [[4, ".XDDXXXXDDX."], [0, ".X........XZ"], [1, ".XX......XXZ"]],
      listening: [[0, "XX........XX"], [1, ".XX......XX."]],
    },
    paint: { X: "#D97757", D: "#A8502F", C: "#F5C4B3", W: "#F5E6D3", E: "#2C1A12", N: "#2C1A12", Z: "#8a8580" },
  };

  function drawCat(face) {
    const rows = CAT.body.slice();
    for (const [n, row] of CAT.eyes[face]) rows[n] = row;
    const svg = document.getElementById("cat");
    const k = 3;
    svg.setAttribute("viewBox", `0 0 ${12 * k} ${rows.length * k}`);
    svg.setAttribute("width", 12 * k);
    svg.setAttribute("height", rows.length * k);
    svg.setAttribute("shape-rendering", "crispEdges");
    const ns = "http://www.w3.org/2000/svg";
    svg.replaceChildren(...rows.flatMap((row, y) => [...row].map((c, x) => {
      if (!CAT.paint[c]) return null;
      const r = document.createElementNS(ns, "rect");
      for (const [name, value] of Object.entries({ x: x * k, y: y * k, width: k, height: k, fill: CAT.paint[c] })) {
        r.setAttribute(name, value);
      }
      return r;
    }).filter(Boolean)));
  }

  function mood() {
    const face = listening ? "listening" : cheering !== null ? "happy" : petState && petState.done ? "sleepy" : "open";
    drawCat(face);
  }

  // A blink now and then, only while the cat is on its own.
  setInterval(() => {
    if (!folded || listening || cheering !== null || (petState && petState.done)) return;
    drawCat("shut");
    setTimeout(mood, 160);
  }, 4200);

  // The window is as large as what shows, grown from its bottom right corner where the cat sits.
  let fitted = null;
  function fit() {
    requestAnimationFrame(() => {
      let w = 0;
      let h = 0;
      for (const id of ["pet", "bubble", "say", "quiz", "menu"]) {
        const node = document.getElementById(id);
        if (node.hidden || getComputedStyle(node).display === "none") continue;
        const r = node.getBoundingClientRect();
        w = Math.max(w, window.innerWidth - r.left);
        h = Math.max(h, window.innerHeight - r.top);
      }
      const size = [Math.ceil(w) + 4, Math.ceil(h) + 4];
      if (fitted && fitted[0] === size[0] && fitted[1] === size[1]) return;
      fitted = size;
      if (api) api.act("fit", size); // not a touch of the learner's: no `send`
    });
  }
  new ResizeObserver(fit).observe(document.getElementById("bubble"));

  function shape(view) {
    document.body.classList.toggle("strip", STRIP(view));
    document.body.classList.toggle("short", view.kind === "message" && !STRIP(view));
    fit();
  }

  function open() {
    hideSay();
    dropQuiz();
    hideMenu();
    if (!folded) return;
    folded = false;
    document.body.classList.remove("folded");
    fit();
    refocus();
  }

  function foldUp() {
    away = false;
    if (folded) return;
    // A step's end counts down into the next one: folded away, the learner is not going on.
    const home = shown && shown.soon && shown.buttons.find((b) => b.action === "back");
    if (home) press(home);
    folded = true;
    document.body.classList.add("folded");
    fit();
  }

  function takePet(state) {
    const greet = petState === null && state && state.say;
    petState = state;
    const badge = document.getElementById("badge");
    badge.hidden = !(state && state.left);
    if (state) badge.textContent = state.left > 99 ? "99+" : String(state.left);
    mood();
    if (greet && folded) setTimeout(() => folded && say(state.say, 6000), 1500);
  }

  function cheer() {
    clearTimeout(cheering);
    cheering = setTimeout(() => {
      cheering = null;
      mood();
    }, 1400);
    mood();
  }

  let saying = null;
  function say(text, ms) {
    const bubble = document.getElementById("say");
    bubble.textContent = text;
    bubble.hidden = false;
    clearTimeout(saying);
    saying = setTimeout(hideSay, ms);
    fit();
  }

  function hideSay() {
    document.getElementById("say").hidden = true;
    fit();
  }

  function hideMenu() {
    document.getElementById("menu").hidden = true;
    fit();
  }

  // A double click on the strip, away from its buttons and fields, folds it away.
  const DOUBLE = 250;
  let turning = null;
  document.getElementById("bubble").addEventListener("dblclick", (e) => {
    if (!document.body.classList.contains("strip") || e.target.closest("button, input, textarea, .option")) return;
    clearTimeout(turning);
    getSelection().removeAllRanges();
    foldUp();
  });

  pet.addEventListener("mousedown", (e) => {
    pressedAt = [e.screenX, e.screenY];
  });
  pet.addEventListener("click", (e) => {
    const moved = pressedAt && Math.hypot(e.screenX - pressedAt[0], e.screenY - pressedAt[1]) > 4;
    pressedAt = null;
    hideMenu();
    if (moved || Date.now() - backAt < 500) return; // the click that brought the window back has opened it
    if (folded) open();
    else foldUp();
  });
  pet.addEventListener("contextmenu", (e) => {
    e.preventDefault();
    hideSay();
    document.getElementById("menu").hidden = false;
    fit();
  });
  document.addEventListener("click", (e) => {
    if (!e.target.closest("#menu, #pet")) hideMenu();
  });

  // Questions: while folded and left alone, now and then the cat asks one, beside it; left unanswered twice, it
  // asks half as often until the learner answers again.
  let quizzing = null;
  let quizTimer = null;
  let quiet = false; // put away in the menu bar, or paused from there
  let ignored = 0;
  setInterval(() => {
    const minutes = framed && framed.remind.minutes;
    const gap = minutes * 60000 * (ignored >= 2 ? 2 : 1);
    if (!folded || !minutes || quiet || quizzing || Date.now() - lastActive < gap) return;
    lastActive = Date.now();
    if (api) api.act("quiz");
  }, 30000);

  function showQuiz(q) {
    if (!folded) return;
    hideSay();
    hideMenu();
    quizzing = q;
    const answered = q.picked !== undefined;
    const choices = q.word && el("div", { class: "choices" }, q.options.map((text, n) => el("button", {
      class: "choice" + (answered && n === q.right ? " right" : answered && n === q.picked ? " wrong" : ""),
      disabled: answered, onclick: () => pickQuiz(n) }, el("kbd", { text: String(n + 1) }), el("span", { text }))));
    document.getElementById("quiz").replaceChildren(...[
      el("div", { class: "greet" }, el("b", { text: q.en }), el("span", { text: q.zh })),
      q.word && el("div", { class: "word", text: q.word }),
      choices,
      q.note && el("div", { class: "said " + (q.picked === q.right ? "good" : "bad"), text: q.note }),
      q.buttons.map((b) => el("button", { class: "act primary", onclick: () => quizPress(b) },
        el("span", { text: b.label }), el("kbd", { text: keyName(b.key) }))),
      el("button", { class: "close", title: keyName("esc"), onclick: () => dropQuiz(), text: "×" })].flat().filter(Boolean));
    document.getElementById("quiz").hidden = false;
    if (answered) {
      ignored = 0;
      drawCat(q.picked === q.right ? "happy" : "shut");
      setTimeout(mood, 1500);
    }
    clearTimeout(quizTimer);
    quizTimer = setTimeout(() => dropQuiz(!answered), answered ? 12000 : 30000);
    fit();
  }

  function pickQuiz(n) {
    if (quizzing && quizzing.word && quizzing.picked === undefined) send("quiz_pick", n);
  }

  function quizPress(b) {
    dropQuiz();
    ignored = 0;
    if (b.action === "go") open();
    send(b.action, b.value ?? null);
  }

  // Put away, by the learner or by the time running out: only the latter counts as left unanswered.
  function dropQuiz(unanswered = false) {
    if (!quizzing) return;
    if (unanswered) ignored += 1;
    quizzing = null;
    clearTimeout(quizTimer);
    document.getElementById("quiz").hidden = true;
    fit();
  }

  function quizKey(key) {
    if (key === "esc") dropQuiz();
    else if (key === "enter" && quizzing.buttons.length) quizPress(quizzing.buttons[0]);
    else if (/^[1-9]$/.test(key)) pickQuiz(Number(key) - 1);
    else return false;
    return true;
  }

  drawCat("open");

  // Keys: a view's own first, then its buttons; Esc goes up a level, the strip's to the home page, and from there folds.

  // The keys in use until the mouse really moves: hover marks nothing meanwhile (see app.css), and then the keys'
  // ring goes.
  let pointerAt = null;
  document.addEventListener("mousemove", (e) => {
    const moved = pointerAt && (e.screenX !== pointerAt[0] || e.screenY !== pointerAt[1]);
    pointerAt = [e.screenX, e.screenY];
    if (!moved || !document.body.classList.contains("keys")) return;
    document.body.classList.remove("keys");
    if (ringMoved) { // the mouse takes over: its hover is the one highlight
      ringMoved = false;
      lightRing();
    }
  });

  document.addEventListener("keydown", (e) => {
    if (!["Shift", "Meta", "Control", "Alt"].includes(e.key)) document.body.classList.add("keys");
    if ((e.metaKey || e.ctrlKey) && ["q", "h"].includes(e.key.toLowerCase())) {
      const action = e.key.toLowerCase() === "q" ? "quit" : "hide";
      const b = framed && framed.menu.find((m) => m.action === action);
      if (b) send(b.action);
      e.preventDefault();
      return;
    }
    if (e.isComposing || e.metaKey || e.ctrlKey || e.altKey) return;
    const inField = e.target.matches("input, textarea");
    let key = KEYS[e.key] ?? (e.key.length === 1 ? e.key.toLowerCase() : null);
    if (folded) {
      if (quizzing && quizKey(key)) {
        e.preventDefault();
        return;
      }
      if (key === "enter") {
        open();
        e.preventDefault();
      }
      return;
    }
    if (key === null || (inField && key !== "esc")) return;
    if (key === "enter" && ringMoved && ring[ringAt]) {
      ring[ringAt].click();
      e.preventDefault();
      return;
    }
    if ((key === "left" || key === "right") && moveRing(key === "right" ? 1 : -1)) {
      e.preventDefault();
      return;
    }
    if (keyHandler && keyHandler(key)) {
      e.preventDefault();
      return;
    }
    if (key === "enter" && listening) {
      send("stop");
      e.preventDefault();
      return;
    }
    const b = shown && (shown.buttons.find((x) => x.key === key)
      || (key === "enter" && shown.buttons.find((x) => x.primary)));
    if (b) {
      press(b);
      e.preventDefault();
    } else if (key === "esc") {
      goBack();
      e.preventDefault();
    } else if ((key === "up" || key === "down") && moveRing(key === "down" ? 1 : -1)) {
      e.preventDefault();
    } else if (key === "tab") {
      const speaker = document.querySelector("#view button.play"); // a view with only the speaker still hears again
      if (speaker) speaker.click();
      e.preventDefault();
    }
  });

  // Lists moved through with the arrow keys and picked with Enter.
  // One highlight only: the mouse moves it too, and the arrow keys' ring hides it while that is showing.
  function lit(items, onPick, start = 0) {
    let at = Math.max(0, Math.min(start, items.length - 1));
    const light = () => {
      items.forEach((item, n) => item.classList.toggle("lit", n === at));
      ringMoved = false;
      lightRing();
    };
    items.forEach((item, n) => item.addEventListener("mouseenter", () => {
      if (document.body.classList.contains("keys")) return; // a page drawn under a mouse that stays still
      at = n;
      light();
    }));
    if (items.length) light();
    return (key) => {
      if (!items.length) return false;
      if (key === "up" || key === "down") {
        at = (at + (key === "down" ? 1 : items.length - 1)) % items.length;
        light();
        items[at].scrollIntoView({ block: "nearest" });
        return true;
      }
      if (key === "enter") {
        onPick(at);
        return true;
      }
      return false;
    };
  }

  // The views, one function each

  const VIEWS = {
    home(v) {
      const today = v.today
        ? el("button", { class: "today", onclick: () => press(v.today) },
          el("span", { class: "go", text: v.today.label }), el("span", { class: "next", text: v.next }))
        : el("div", { class: "today done", text: v.next });
      keyHandler = (key) => {
        if (key !== "enter" || !v.today) return false;
        press(v.today);
        return true;
      };
      return el("div", { class: "body home" }, today,
        el("div", { class: "pages" }, v.pages.map((p) => el("button", { class: "page", text: p.label,
          onclick: () => press(p) }))),
        el("div", { class: "facts-small" },
          el("div", { class: "deck" }, el("span", { text: v.deck.title }),
            el("div", { class: "bar" }, el("i", { style: `width: ${share(v.deck.learned, v.deck.total)}%` }))),
          el("div", { class: "soft", text: v.deck.line }),
          el("div", { class: "soft", text: v.memory })),
        el("div", { class: "voice soft" }, el("span", { text: v.voice.label }), minor(v.voice.button)));
    },

    pick(v) {
      const items = [];
      const values = [];
      const row = (o) => {
        const parts = [el("span", { class: "label" }, el("span", { text: o.label }),
          o.detail ? el("span", { class: "detail", text: o.detail }) : null),
        o.text ? el("span", { class: "text", text: o.text }) : null,
        o.value === v.current ? el("span", { class: "tag", text: v.current_label }) : null];
        if (o.off) return el("div", { class: "option off" }, parts);
        const item = el("button", { class: "option", onclick: () => send("pick", o.value) }, parts);
        items.push(item);
        values.push(o.value);
        return item;
      };
      const groups = v.groups.map((g) => el("div", { class: "group" },
        g.heading ? el("h3", { text: g.heading }) : null, el("div", { class: "options" }, g.options.map(row))));
      keyHandler = lit(items, (at) => send("pick", values[at]), Math.max(0, values.indexOf(v.current)));
      const facts = v.facts.length ? el("div", { class: "panel facts" },
        v.facts.map((f) => [el("span", { class: "label", text: f.label }), el("span", { text: f.text })])) : null;
      return el("div", { class: "body" }, facts,
        v.note ? el("p", { class: "soft lines", text: v.note }) : null, groups,
        v.foot ? el("p", { class: "faint", text: v.foot }) : null);
    },

    ask(v) {
      const field = el("input", { type: "text", value: v.value, autofocus: true, spellcheck: "false" });
      field.addEventListener("keydown", (e) => {
        if (e.key === "Enter" && !e.isComposing) {
          press(v.buttons.find((b) => b.field));
          e.preventDefault();
        }
      });
      return el("div", { class: "body" }, el("label", { class: "ask" }, el("span", { text: v.prompt }), field));
    },

    card(v) {
      const front = [el("div", { class: "en" }, v.front.en, " ",
        el("button", { class: "play", onclick: () => send("again") }, icon("speaker"))),
      v.front.ipa ? el("div", { class: "ipa", text: v.front.ipa }) : null];
      let back = [];
      if (v.back) {
        const ex = v.back.example;
        back = [el("hr"), el("div", { class: "meanings" }, v.back.meanings.map((m) => el("p", { text: m }))),
          ex ? el("div", { class: "example" },
            el("div", {}, ex.before, el("span", { class: "mark", text: ex.gap }), ex.after),
            el("div", { class: "zh", text: ex.zh })) : null,
          v.back.note ? el("div", { class: "note", text: v.back.note }) : null];
      }
      const card = el("div", { class: `panel card${v.back ? "" : " turnable"}` }, front, back);
      // A click turns the card, a moment late: a double click folds the strip away instead.
      if (!v.back) {
        card.addEventListener("click", (e) => {
          if (e.target.closest("button") || e.detail > 1) return;
          clearTimeout(turning);
          turning = setTimeout(() => send("turn"), DOUBLE);
        });
      }
      return el("div", { class: "body center" }, card);
    },

    detail(v) {
      const skills = v.skills.map((s) => el("div", { class: "panel skill" },
        el("h3", { text: s.title }),
        el("div", { class: "curve" }, s.points.map((p) => el("div", { class: "point" },
          el("div", { class: "column" }, el("i", { style: `height: ${Math.round(100 * p.chance)}%` })),
          el("span", { text: p.label })))),
        el("div", { class: "grades" }, s.grades.map((g) => el("span", { class: `grade ${g.tone}` },
          g.day, " ", el("b", { text: g.mark }))))));
      return el("div", { class: "body" },
        el("div", { class: "word" }, el("span", { class: "en", text: v.word.en }), el("span", { text: v.word.zh })),
        v.lines.map((line) => el("p", { class: "soft", text: line })),
        skills, el("p", { class: "faint", text: v.foot }));
    },

    exercise(v) {
      const parts = [el("div", { class: "prompt" }, v.prompt,
        v.play ? el("button", { class: "play", onclick: () => send("again") }, icon("speaker")) : null)];
      if (v.sub) parts.push(el("div", { class: "ipa", text: v.sub }));
      if (v.choices) {
        const open = v.choices.every((c) => !c.mark);
        const items = v.choices.map((c, n) => el(open ? "button" : "div",
          { class: `option ${c.mark}`, onclick: open ? () => send("pick", n) : null },
          el("span", { class: "num", text: String(n + 1) }), el("span", { text: c.label }),
          c.mark ? el("b", { class: "sign", text: c.mark === "good" ? "\u2713" : "\u2717" }) : null));
        parts.push(el("div", { class: "options choices" }, items));
        if (open) {
          const arrows = lit(items, (at) => send("pick", at));
          keyHandler = (key) => {
            const n = Number(key) - 1;
            if (Number.isInteger(n) && n >= 0 && n < items.length) {
              send("pick", n);
              return true;
            }
            return arrows(key);
          };
        }
      }
      if (v.order) {
        const o = v.order;
        const initial = (word) => (word.match(/[a-z0-9]/i) || [""])[0].toLowerCase();
        parts.push(el("div", { class: "pool" }, o.pool.map((w) => (w.used
          ? el("span", { class: "chip used", text: w.text })
          : el("button", { class: "chip", onclick: () => send("letter", initial(w.text)) },
            el("b", { text: w.text[0] }), w.text.slice(1))))),
        el("div", { class: "typed-line" }, el("span", { class: "good", text: o.built }), " ",
          el("span", { class: o.missed ? "cursor bad" : "cursor", text: o.missed ? "\u2717" : "_" })),
        el("p", { class: "faint", text: o.how }));
      }
      if (v.gap) {
        const g = v.gap;
        parts.push(el("div", { class: "typed-line" }, g.before, el("span", { class: "good", text: g.typed }),
          el("span", { class: g.missed ? "cursor bad" : "cursor", text: g.missed ? "\u2717" : "_" }), g.rest, g.after),
        el("p", { class: "faint", text: g.how }));
      }
      if (v.order || v.gap) {
        keyHandler = (key) => {
          if (/^[a-z0-9']$/.test(key)) {
            send("letter", key);
            return true;
          }
          return false;
        };
      }
      if (v.field) {
        parts.push(talkRow(v));
      } else if (v.mic) {
        parts.push(el("div", { class: "talk" }, mic(v.mic)));
        keyHandler = (key) => {
          if (key !== "enter" || listening) return false;
          send("talk");
          return true;
        };
      }
      if (v.feedback.length) {
        parts.push(el("div", { class: "feedback" }, v.feedback.map((f) => el("p", { class: f.tone }, f.text,
          (f.words || []).map((w, n) => [n ? " " : "",
            el("span", { class: w.changed ? "changed" : "", text: w.text })])))));
      }
      if (v.answer) {
        parts.push(el("div", { class: "panel answer" }, el("div", { class: "en", text: v.answer.en }),
          el("div", { text: v.answer.zh }), v.answer.lines.map((line) => el("div", { class: "soft", text: line }))));
      }
      return el("div", { class: "body exercise" }, parts);
    },

    chat(v) {
      const bubble = (l) => {
        if (l.who === "you") return el("div", { class: "said you" }, el("p", { text: l.text }));
        if (l.who === "pet") {
          return el("div", { class: "said pet" }, el("p", { text: l.text }),
            l.zh ? el("p", { class: "zh", text: l.zh }) : null);
        }
        return el("p", { class: `aside-line ${l.who}`, text: l.text });
      };
      const log = el("div", { class: "log" }, v.lines.map(bubble));
      let replying = null; // the friend's line coming in
      eventHandler = (e) => {
        if (e.kind === "reply") {
          replying = bubble({ who: "pet", text: "" });
          log.append(replying);
        } else if (e.kind === "sentence" && replying) {
          const said = replying.querySelector("p");
          said.textContent = `${said.textContent} ${e.text}`.trim();
        }
        down();
      };
      setTimeout(down);
      const about = v.about.length ? el("p", { class: "about", text: v.about.join(" · ") }) : null;
      const targets = v.targets ? el("div", { class: "targets" }, el("span", { text: v.targets.heading }),
        v.targets.words.map((w) => el("span", { class: `chip${w.used ? " used-good" : ""}`, text: w.text }))) : null;
      return el("div", { class: "body chat" }, about, targets, log, talkRow(v));
    },

    paste(v) {
      const preview = el("p", { class: "soft" });
      const box = el("textarea", { rows: 14, autofocus: true, spellcheck: "false" });
      let waiting = null;
      box.addEventListener("input", () => {
        clearTimeout(waiting);
        waiting = setTimeout(() => send("preview", box.value), 300);
      });
      eventHandler = (e) => {
        if (e.kind === "preview") preview.textContent = e.text;
      };
      box.addEventListener("keydown", (e) => {
        if (e.key !== "Enter" || !(e.metaKey || e.ctrlKey)) return;
        press(v.buttons.find((b) => b.key === "mod+enter"));
        e.preventDefault();
      });
      return el("div", { class: "body" }, el("p", { class: "soft", text: v.how }), box, preview);
    },

    article(v) {
      const paragraphs = v.paragraphs.map((p) => el("div", { class: "paragraph" },
        p.english ? el("button", { class: "play", onclick: () => send("read", p.n) }, icon("speaker")) : null,
        el("div", {}, p.parts.map((part, n) => el("p", {
          class: `${part.missing ? "faint" : ""}${n ? " second" : ""}`, text: part.text })))));
      // Like the terminal's pages: Up and Down turn a screenful, Space reads on, Tab reads the paragraph on top.
      keyHandler = (key) => {
        const main = document.getElementById("main");
        if (key === "up" || key === "down" || key === "enter") {
          main.scrollBy({ top: (key === "up" ? -0.85 : 0.85) * main.clientHeight });
          return true;
        }
        if (key === "tab") {
          const top = main.getBoundingClientRect().top;
          const shown = [...main.querySelectorAll(".paragraph")].find((n) => n.getBoundingClientRect().bottom > top + 8);
          const speaker = shown && shown.querySelector("button.play");
          if (speaker) speaker.click();
          return Boolean(speaker);
        }
        return false;
      };
      return el("div", { class: "body reading" }, el("p", { class: "faint", text: v.under }), paragraphs);
    },

    message(v) {
      const soon = v.soon ? el("div", { class: "soon" }, el("div", { class: "bar" },
        el("i", { style: `animation-duration: ${v.soon.seconds}s` })),
      el("span", { class: "faint", text: v.soon.text })) : null;
      return el("div", { class: "body center" },
        el("div", { class: "lines" }, v.lines.map((line) => el("p", { text: line }))), soon);
    },
  };

  // Out of the way while the learner works elsewhere: folded when the window loses focus, opened again where it was
  // when it comes back, unless the cat is asking something then. Not while the microphone is on.
  window.addEventListener("blur", () => {
    if (folded || listening) return;
    foldUp();
    away = true;
  });
  window.addEventListener("focus", () => {
    if (away && !quizzing) {
      away = false;
      backAt = Date.now();
      open();
    }
    refocus();
  });
  document.getElementById("view").addEventListener("click", (e) => {
    if (e.target.closest("button")) setTimeout(refocus);
  });

  window.addEventListener("pywebviewready", () => {
    api = window.pywebview.api;
    send("ready");
  });

  return { receive };
})();
