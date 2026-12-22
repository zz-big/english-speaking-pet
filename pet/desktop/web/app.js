"use strict";

// The pet, and the bubble it opens into: draws the views the Python side shows and sends back what the learner does.
// Every word on screen comes from Python; this page only lays it out.
const app = (() => {
  let api = null;
  let framed = null;
  let shown = null;
  let folded = true;
  let putAway = false; // in the menu bar or the tray
  let petState = null;
  let lastActive = Date.now(); // the learner's last touch, for reminders
  let keyHandler = null;   // a view's own keys, tried before its buttons
  let here = {};           // what a view does itself when one of its buttons is pressed, by action
  let eventHandler = null; // a view's own events
  let listening = false;
  let recognizing = false;
  let submitted = false;
  let preparingTimer, loadingTimer;
  let recordingRequest = null;
  let asked = false; // to listen, and it has not begun: the system may be asking for the microphone
  let away = false; // folded by the window losing focus, to open again when it comes back
  let backAt = 0;
  let types = false; // rather than talks, where either will do

  const KEYS = {
    " ": "enter", Enter: "enter", Escape: "esc", Tab: "tab",
    ArrowUp: "up", ArrowDown: "down", ArrowLeft: "left", ArrowRight: "right",
  };

  // Line icons, drawn in the text's colour.
  const ICONS = {
    back: ["M19 12H5", "M11 6l-6 6 6 6"],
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

  let demandChange = 0;
  let demand = "";
  let voiceMode = false;
  function updateDemand() {
    const visible = !folded && !putAway;
    const language = Boolean(visible && shown && (shown.kind === "chat" ||
      (shown.kind === "exercise" && (shown.field || shown.mic || shown.keepModels))));
    if (!shown?.keepModels) {
      voiceMode = Boolean(shown?.mic && (!shown.field || !types));
    }
    const speech = language && voiceMode;
    const state = [visible, language, speech, visible && shown?.kind === "home"];
    if (!api || demand === state.join()) return;
    demand = state.join();
    api.act("demand", [++demandChange, ...state]);
  }

  function preparing(mic) {
    mic.classList.add("starting");
    clearTimeout(preparingTimer);
    preparingTimer = setTimeout(() => {
      if (asked && mic.isConnected) mic.querySelector(".say").textContent = mic.dataset.start;
    }, 450);
  }

  function send(name, value = null) {
    lastActive = Date.now();
    // Taken, though a model may still be at work before the page changes.
    if ((name === "back" || name === "go") && framed?.back) document.body.classList.add("busy");
    if (name === "stop" || name === "cancel_recording") {
      if (recognizing || !recordingRequest) return;
      const start = recordingRequest;
      recordingRequest = null;
      // Nothing spoken after the user stopped during startup should be submitted.
      if (asked) name = "cancel_recording";
      if (name === "stop") recognize();
      else {
        clearTimeout(preparingTimer);
        document.querySelector("#view .mic")?.classList.remove("starting");
      }
      // WebView dispatches each action on its own thread. Queue the end after the start was accepted.
      start.then(() => api.act(name));
      return;
    }
    if (name === "talk") {
      if (submitted || asked || recognizing || folded || putAway) return;
      asked = true;
      const mic = document.querySelector("#view .mic");
      if (mic) preparing(mic);
      document.querySelector("#view .speech-note")?.remove();
      recordingRequest = api.act(name, value);
      return;
    }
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
    if ("tuning" in message) showTuning(message.tuning);
    if ("quiz" in message) showQuiz(message.quiz);
    if ("putAway" in message && message.putAway !== putAway) {
      putAway = message.putAway;
      document.body.classList.toggle("put-away", putAway);
      visibilityChanged();
    }
    if (message.putAway) {
      hideMenu();
      hideSay();
      foldUp();
    }
    if ("quiet" in message) {
      quiet = message.quiet;
      if (quiet) dropQuiz();
      mood();
    }
    if ("over" in message) document.body.classList.toggle("over", message.over);
    if ("front" in message) (message.front ? comeBack : leave)();
    if ("loading" in message) {
      const loading = document.getElementById("loading");
      clearTimeout(loadingTimer);
      if (!message.loading) loading.hidden = true;
      else loadingTimer = setTimeout(() => {
        loading.textContent = message.loading;
        loading.hidden = false;
      }, 400);
    }
    if ("busy" in message) document.body.classList.toggle("busy", message.busy);
  }

  const systemDark = window.matchMedia("(prefers-color-scheme: dark)");
  systemDark.addEventListener("change", dress);

  // The pages and the cat in the colours chosen; "auto" goes by the system, for the cat whatever the pages are.
  function dress() {
    const { coat, theme, size } = framed.look;
    const auto = (choice, whenDark) => (choice === "auto" ? systemDark.matches : choice === whenDark);
    const root = document.documentElement;
    root.classList.toggle("dark", auto(theme, "dark"));
    root.classList.toggle("white-cat", auto(coat, "white"));
    root.dataset.size = size;
    fit();
  }

  function drawFrame(frame) {
    framed = frame;
    dress();
    document.title = frame.title;
    const back = document.getElementById("back");
    back.replaceChildren(icon("back"), el("kbd", { text: keyName("esc") }));
    back.title = frame.back || "";
    back.onclick = goBack;
    const fold = document.getElementById("fold");
    fold.replaceChildren(icon("fold"));
    fold.title = frame.fold;
    fold.onclick = foldUp;
    document.getElementById("menu").replaceChildren(...frame.menu.map((b) => el("button", {
      onclick: () => {
        hideMenu();
        if (b.action === "go") open();
        send(b.action, b.value ?? null);
      } }, b.label, b.key ? el("kbd", { text: keyName(b.key) }) : null)));
    const hide = frame.menu.find((b) => b.action === "hide");
    const away = document.getElementById("away");
    away.hidden = !hide;
    away.title = hide ? hide.label : "";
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

  // Where each page was left, for going back to it from a page of its own; forgotten at home.
  const places = new Map();

  function draw(view) {
    const main = document.getElementById("main");
    const typing = shown && (view.order || view.gap) && view.prompt === shown.prompt; // the same question, a letter on
    if (shown?.place && !folded) {
      places.set(shown.place, { top: main.scrollTop, ring: ringMoved ? ringAt : -1, lit: litAt });
    }
    if (view.place === "home") {
      for (const place of [...places.keys()]) if (place !== "home" || shown?.place !== "home") places.delete(place);
    }
    const left = places.get(view.place);
    const stay = left ? left.top : typing ? main.scrollTop : 0;
    const reached = left ? left.ring : -1;
    litAt = left ? left.lit : null;
    const sameChat = shown?.kind === "chat" && view.kind === "chat";
    const draft = sameChat && document.querySelector("#view .field input")?.value;
    shown = view;
    keyHandler = eventHandler = null;
    here = {};
    // The previous reply can finish drawing after the learner has started the next recording.
    if (!sameChat) {
      listening = asked = recognizing = false;
      recordingRequest = null;
      clearTimeout(preparingTimer);
    }
    submitted = false;
    document.body.classList.remove("busy");
    document.body.classList.toggle("listening", listening);
    mood();
    const body = VIEWS[view.kind](view);
    updateDemand();
    document.getElementById("where").replaceChildren(...head(view));
    showBack(view);
    document.getElementById("view").replaceChildren(body, buttons(view.buttons));
    if (view.kind === "article" && view.word) document.querySelector("#view .buttons").prepend(wordCard(view.word));
    shape(view);
    makeRing();
    if (reached >= 0) moveRing(0, (b, n) => n === reached);
    const field = draft && document.querySelector("#view .field input"); // none while it is the microphone's turn
    if (field) field.value = draft;
    main.scrollTop = stay;
    held = false;
    reveal();
    refocus();
    if (folded && view.soon) stayBehind(); // drawn after it was folded
  }

  // In the strip what does not fit scrolls behind the buttons: the line being typed is brought into sight, and a
  // fade over the buttons says there is more below.
  let held = false;
  const main = document.getElementById("main");
  function reveal() {
    const foot = document.querySelector("body.strip .buttons");
    if (!foot) return;
    if (document.querySelector("#view .typed-line")) {
      const under = document.querySelector("#view .body").lastElementChild.getBoundingClientRect().bottom
        - foot.getBoundingClientRect().top;
      if (under > 0) main.scrollTop += under;
    }
    fade();
  }

  function fade() {
    const foot = document.querySelector("body.strip .buttons");
    if (foot) foot.classList.toggle("more", main.scrollHeight - main.clientHeight - main.scrollTop > 2);
  }

  // The learner reads on: an answer that would go by itself stays until Enter.
  function hold() {
    if (held || !shown || shown.kind !== "exercise" || !shown.buttons.some((b) => b.action === "next")) return;
    held = true;
    send("hold");
  }

  function readOn(down) {
    const reads = document.body.classList.contains("strip") || shown.kind === "detail"; // elsewhere they move the ring
    const box = document.querySelector(".translation-text") || main;
    if (!reads || box.scrollHeight - box.clientHeight <= 2) return false;
    box.scrollBy({ top: down ? 60 : -60 });
    hold();
    return true;
  }

  main.addEventListener("scroll", fade);
  main.addEventListener("wheel", () => main.scrollHeight - main.clientHeight > 2 && hold(), { passive: true });

  // The view's field takes the keys back whenever it could have lost them: drawn while folded, after a button was
  // pressed, when the bubble opens or the window comes back to the front.
  function refocus() {
    const field = document.querySelector("#view [autofocus]");
    if (field && !folded && document.activeElement !== field) field.focus();
  }

  function recognize() {
    clearTimeout(preparingTimer);
    recognizing = true;
    listening = asked = false;
    document.body.classList.remove("listening");
    for (const mic of document.querySelectorAll(".mic")) {
      mic.classList.remove("on", "starting");
      mic.querySelector(".say").textContent = mic.dataset.recognizing;
    }
    mood();
  }

  function take(event) {
    if (event.kind === "recognizing") return recognize();
    if (event.kind === "listening") {
      if (event.on && (recognizing || (asked && !recordingRequest))) return;
      clearTimeout(preparingTimer);
      recognizing = false;
      listening = event.on;
      asked = false;
      document.body.classList.toggle("listening", listening); // see `press`
      if (!listening) recordingRequest = null;
      if (listening && (putAway || folded)) send("cancel_recording");
      mood();
      for (const mic of document.querySelectorAll(".mic")) {
        mic.classList.remove("starting");
        mic.classList.toggle("on", listening);
        mic.querySelector(".say").textContent = listening ? mic.dataset.on : mic.dataset.label;
      }
      return;
    }
    if (eventHandler) eventHandler(event);
  }

  const FADE = 400; // ms, a note's

  function note({ text, tone }) {
    const stay = tone === "bad" ? 7000 : 3500;
    if (folded) {
      say(text, stay);
      return;
    }
    const input = document.querySelector("#view .exercise .talk:has(.switch)");
    if (input) {
      input.parentElement.querySelector(".speech-note")?.remove();
      const box = input.parentElement.querySelector(".translation-text");
      box.append(el("p", { class: `speech-note ${tone || "soft"}`, role: "status", text }));
      box.scrollTop = box.scrollHeight;
      return;
    }
    const item = el("div", { class: `note ${tone}`, text });
    document.getElementById("notes").append(item);
    setTimeout(() => item.classList.add("gone"), stay);
    setTimeout(() => item.remove(), stay + FADE);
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

  // While the learner types, a letter's key works with Option or Alt held, and says so (see app.css).
  function keyCap(key) {
    return el("kbd", { class: key === "tab" ? "tab" : key.length === 1 ? "letter" : "", text: keyName(key) });
  }

  function action(b) {
    return el("button", { class: `act${b.primary ? " primary" : ""}`, disabled: !!b.disabled,
      onclick: () => press(b) }, b.label, b.key ? keyCap(b.key) : null);
  }

  function minor(b) {
    return el("button", { class: "minor", onclick: () => press(b) },
      b.label, b.key ? keyCap(b.key) : null);
  }

  function toggle(s, onclick) {
    return el("button", { class: `toggle${s.on ? " on" : ""}`, role: "switch", "aria-checked": String(s.on),
      "aria-label": s.label, onclick }, el("i"));
  }

  // The main buttons in a row, the small ones in a line under them.
  function buttons(list) {
    const main = list.filter((b) => !b.minor);
    const small = list.filter((b) => b.minor);
    return el("div", { class: "buttons" },
      main.length ? el("div", { class: "main" }, main.map(action)) : null,
      small.length ? el("div", { class: "small" }, small.map(minor)) : null);
  }

  // The word looked up in an article, on top of its buttons, so it stays in sight and covers none of them.
  function wordCard(w) {
    return el("div", { class: "found" },
      el("div", { class: "found-head" }, el("span", { class: "en", text: w.en }),
        w.ipa ? el("span", { class: "ipa", text: w.ipa }) : null,
        el("button", { class: "icon close", title: w.close.label, text: "\u00d7", onclick: () => press(w.close) })),
      w.lines.map((line) => el("p", { text: line })),
      w.note ? el("p", { class: "soft", text: w.note }) : null, w.button ? action(w.button) : null);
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
      const main = ring.findIndex((b) => b.matches(".primary, .go-on"));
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
    if (b.disabled || ((listening || asked || recognizing || submitted) && b.action !== "back")) return; // the answer first
    if (here[b.action]) {
      here[b.action]();
      setTimeout(refocus);
      return;
    }
    const field = document.querySelector("#view input, #view textarea");
    send(b.action, b.field && field ? field.value : b.value ?? null);
    setTimeout(refocus);
  }

  const MAC = /Mac/.test(navigator.platform);
  document.body.classList.toggle("mac", MAC);

  function keyName(key) {
    if (key.startsWith("mod+")) return (MAC ? "\u2318" : "Ctrl ") + keyName(key.slice(4));
    return { enter: "\u21b5", esc: "Esc", tab: "Tab", up: "\u2191", down: "\u2193" }[key] ?? key.toUpperCase();
  }

  // WebKit ends a composition before the key that ended it: that Enter only took what the input method offered.
  function composing(e) {
    return e.isComposing || e.keyCode === 229;
  }

  const ENDS = ["pointerup", "pointercancel"]; // of a press

  // The microphone: hold it, or press it once (or Enter) to start and again to stop.
  function mic({ label, on, start, recognizing: pending }) {
    const button = el("button", { class: `mic${listening ? " on" : ""}` },
      el("span", { class: "say", text: listening ? on : label }), el("kbd", { text: keyName("enter") }));
    button.dataset.recognizing = pending;
    if (recognizing) button.querySelector(".say").textContent = pending;
    button.dataset.start = start;
    button.dataset.label = label;
    button.dataset.on = on;
    if (asked && recordingRequest) preparing(button);
    button.addEventListener("pointerdown", () => {
      if (submitted || recognizing) return;
      if (asked || listening) {
        send("stop");
        return;
      }
      send("talk");
      const request = recordingRequest;
      const pressedAt = Date.now();
      const release = (event) => {
        for (const end of ENDS) document.removeEventListener(end, release);
        if (request !== recordingRequest) return;
        if (event.type === "pointercancel") send("cancel_recording");
        else if (Date.now() - pressedAt > 400) send("stop");
      };
      for (const end of ENDS) document.addEventListener(end, release);
    });
    return button;
  }

  // Where the learner answers in their own words: by voice first, the way a messaging app does it, with a switch to a
  // field. Talking, Enter starts and stops and E switches, as in the terminal; typing, the field keeps the keys:
  // Enter sends, Up on an empty field switches back. Tab hears it again; Down goes to the buttons. The choice is kept
  // while the app is open.
  function talkRow(v) {
    const field = el("input", { type: "text", placeholder: v.field, spellcheck: "false", autofocus: !v.mic });
    const row = el("div", { class: "talk" });
    const box = el("label", { class: "field" }, field, el("kbd", { text: keyName("enter") })); // Enter sends
    let typing = !v.mic || types;
    const toggle = v.mic ? el("button", { class: "switch" }) : null;
    const mode = (toTyping) => {
      if (v.kind === "exercise" && (submitted || listening || asked || recognizing)) return;
      typing = toTyping;
      if (toTyping && (listening || asked)) send("cancel_recording");
      if (toTyping) document.querySelector("#view .speech-note")?.remove();
      if (v.mic) types = typing;
      updateDemand();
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
      if (composing(e)) return;
      if (e.key === "Enter") {
        if (field.value.trim() && !field.readOnly) { // once: the next page has a field of its own
          send("answer", field.value);
          field.readOnly = true;
          if (toggle) toggle.disabled = true;
          if (v.kind === "chat") field.value = ""; // it shows in the talk
        }
        e.preventDefault();
      } else if (e.key === "Tab") {
        const again = v.buttons.find((b) => b.key === "tab");
        if (again) press(again);
        e.preventDefault();
      } else if (e.key === "ArrowDown") {
        field.blur();
        moveRing(0, (b) => !b.matches(".mic, .switch"));
        e.preventDefault();
      } else if (e.key === "ArrowUp" && v.mic && !field.value && !field.readOnly) {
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
  const { mood, perform, showAll, visibilityChanged } = makeCat(() => ({
    folded, putAway, listening, quizzing: Boolean(quizzing), done: Boolean(petState && petState.done),
    free: folded && !putAway && !quiet && !quizzing && !listening
      && document.getElementById("say").hidden && document.getElementById("menu").hidden,
    liveliness: framed ? framed.look.liveliness : "normal",
  }));

  // The quick way to put it away: neither a drag of the cat nor a click on it.
  const cross = document.getElementById("away");
  cross.addEventListener("mousedown", (e) => e.stopPropagation());
  cross.addEventListener("click", (e) => {
    e.stopPropagation();
    send("hide");
  });

  // The window is as large as what shows, grown from its bottom right corner where the cat sits.
  const ROOM = [104, 56]; // with the 4 px added below, FOLDED in window.py
  let fitted = null;
  const tuningPanel = document.getElementById("tuning");
  let tuningTimer;
  function placeTuning() {
    if (folded) document.body.append(tuningPanel);
    else document.getElementById("bubble").insertBefore(tuningPanel, main);
    fit();
  }

  function showTuning(state) {
    clearInterval(tuningTimer);
    tuningPanel.hidden = !state;
    if (state) {
      tuningPanel.querySelector(".tuning-label").textContent = state.label;
      const bar = tuningPanel.querySelector(".bar");
      bar.setAttribute("aria-label", state.label);
      bar.setAttribute("aria-valuemax", state.total);
      bar.setAttribute("aria-valuenow", state.done);
      bar.firstElementChild.style.width = `${100 * state.done / state.total}%`;
      const deadline = performance.now() + state.remaining * 1000;
      const tick = () => {
        const remaining = Math.ceil((deadline - performance.now()) / 1000);
        tuningPanel.querySelector(".tuning-eta").textContent = remaining > 0
          ? state.eta.replace("{seconds}", remaining) : state.wait;
      };
      tick();
      tuningTimer = setInterval(tick, 1000);
    }
    placeTuning();
  }

  let fitting = false;
  function fit() {
    if (fitting) return;
    fitting = true;
    requestAnimationFrame(() => {
      fitting = false;
      const scale = pet.getBoundingClientRect().width / pet.offsetWidth || 1; // as large as was chosen
      let w = ROOM[0] * scale; // for the ball to roll and the cat to hop, however little else shows
      let h = ROOM[1] * scale;
      if (folded && !tuningPanel.hidden) {
        let bottom = 12 + 52 * scale;
        for (const id of ["say", "quiz", "menu"]) {
          const node = document.getElementById(id);
          if (!node.hidden) bottom = Math.max(bottom, window.innerHeight - node.getBoundingClientRect().top + 6);
        }
        tuningPanel.style.bottom = `${bottom}px`;
      } else tuningPanel.style.bottom = "";
      for (const id of ["pet", "bubble", "say", "quiz", "menu", "tuning"]) {
        const node = document.getElementById(id);
        if (node.hidden || getComputedStyle(node).display === "none") continue;
        const r = node.getBoundingClientRect();
        w = Math.max(w, window.innerWidth - r.left);
        h = Math.max(h, window.innerHeight - r.top);
      }
      const size = [Math.ceil(w) + 4, Math.ceil(h) + 4, window.devicePixelRatio];
      if (!api || (fitted && size.every((value, i) => value === fitted[i]))) return;
      fitted = size;
      api.act("fit", size); // not a touch of the learner's: no `send`
    });
  }
  new ResizeObserver(fit).observe(document.getElementById("bubble"));
  window.addEventListener("resize", () => { // on a screen, or with text, of another scale
    if (fitted?.[2] !== window.devicePixelRatio) fit();
  });

  function shape(view) {
    document.body.classList.toggle("strip", STRIP(view));
    document.body.classList.toggle("tall", Boolean(view.tall));
    document.body.classList.toggle("short", ["message", "ask"].includes(view.kind) && !STRIP(view));
    fit();
  }

  function open() {
    hideSay();
    dropQuiz();
    hideMenu();
    if (!folded) return;
    folded = false;
    updateDemand();
    document.body.classList.remove("folded");
    placeTuning();
    mood();
    fit();
    reveal();
    refocus();
  }

  function foldUp() {
    away = false;
    if (folded) return;
    if (listening || asked) send("cancel_recording");
    if (shown?.soon) stayBehind();
    folded = true;
    updateDemand();
    document.body.classList.add("folded");
    placeTuning();
    showAll();
    mood();
    fit();
  }

  // A step's end counts down into the next one: folded away, the learner is not going on.
  function stayBehind() {
    press(shown.buttons.find((b) => b.action === "back"));
  }

  function takePet(state) {
    const greet = petState === null && state && state.say;
    petState = state;
    const badge = document.getElementById("badge");
    badge.hidden = !(state && state.left);
    if (state) badge.textContent = state.left > 99 ? "99+" : String(state.left);
    mood();
    if (greet && folded) setTimeout(() => folded && !putAway && !quiet && say(state.say, 6000), 1500);
  }

  let saying = null;
  function say(text, ms) {
    const bubble = document.getElementById("say");
    bubble.textContent = text;
    bubble.hidden = false;
    mood();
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

  // The strip, the panel and a question drag the window too, by any part that is not to press, type in, select or
  // scroll with; the toolkit listens on the body.
  const HELD = "button, input, textarea, label, .option, .said p, .paragraph p";
  const DRAGGED = 4; // as far as a click may slip
  const drags = (e) => !e.button && !e.target.closest(HELD)
    && !(e.target === main && e.offsetX >= main.clientWidth); // its scroll bar
  for (const card of [document.getElementById("bubble"), document.getElementById("quiz")]) {
    let from = null;
    card.addEventListener("mousedown", (e) => {
      from = drags(e) ? [e.screenX, e.screenY] : null;
      if (!from) e.stopPropagation();
    });
    card.addEventListener("click", (e) => { // the end of a drag is no click, which would turn the card
      if (from && Math.hypot(e.screenX - from[0], e.screenY - from[1]) > DRAGGED) e.stopPropagation();
      from = null;
    }, true);
  }

  // On Windows the toolkit's drag goes wrong on a scaled screen, so the app has the window follow the mouse.
  let grip = null;
  document.addEventListener("pointerdown", (e) => {
    if (window.pywebview?.platform !== "edgechromium" || !e.target.closest(".pywebview-drag-region") || !drags(e)) return;
    grip = e;
    e.target.setPointerCapture(e.pointerId);
  });
  document.addEventListener("pointermove", (e) => {
    if (!grip || Math.hypot(e.screenX - grip.screenX, e.screenY - grip.screenY) <= DRAGGED) return;
    if (api) api.act("drag", [grip.clientX, grip.clientY].map((n) => n * window.devicePixelRatio));
    grip = null; // once: it follows until the button is let go
  });
  for (const end of ENDS) document.addEventListener(end, () => { grip = null; });

  pet.addEventListener("mousedown", (e) => {
    pressedAt = [e.screenX, e.screenY];
  });
  pet.addEventListener("click", (e) => {
    const moved = pressedAt && Math.hypot(e.screenX - pressedAt[0], e.screenY - pressedAt[1]) > DRAGGED;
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
    mood();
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
    if (!folded || putAway || quiet) return;
    hideSay();
    hideMenu();
    quizzing = q;
    mood();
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
      el("button", { class: "close", title: framed.fold, onclick: () => dropQuiz(), text: "×" })].flat().filter(Boolean));
    document.getElementById("quiz").hidden = false;
    if (answered) {
      ignored = 0;
      perform(q.picked === q.right ? "correct" : "retry");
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
    mood();
    fit();
  }

  function quizKey(key) {
    if (key === "esc") dropQuiz();
    else if (key === "enter" && quizzing.buttons.length) quizPress(quizzing.buttons[0]);
    else if (/^[1-9]$/.test(key)) pickQuiz(Number(key) - 1);
    else return false;
    return true;
  }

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
      const b = framed && framed.menu.find((m) => m.key === `mod+${e.key.toLowerCase()}`);
      if (b) send(b.action);
      e.preventDefault();
      return;
    }
    if (e.altKey && !composing(e) && !e.metaKey && !e.ctrlKey && !folded && e.target.matches(".talk input")) {
      const letter = /^Key([A-Z])$/.exec(e.code)?.[1].toLowerCase(); // e.key is what Option makes of it, such as ®
      const b = letter && shown.buttons.find((x) => x.key === letter);
      if (b) {
        if (!e.repeat) press(b);
        e.preventDefault();
      }
      return;
    }
    if (composing(e) || e.metaKey || e.ctrlKey || e.altKey) return;
    const inField = e.target.matches("input, textarea");
    let key = KEYS[e.key] ?? (e.key.length === 1 ? e.key.toLowerCase() : null);
    if (e.repeat && !inField && !e.key.startsWith("Arrow")) { // held: it would answer the next question too
      e.preventDefault();
      return;
    }
    if (key === "esc" && !document.getElementById("menu").hidden) {
      hideMenu();
      e.preventDefault();
      return;
    }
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
    if (key === "enter" && (asked || listening)) {
      send("stop");
      e.preventDefault();
      return;
    }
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
    const b = shown && (shown.buttons.find((x) => x.key === key)
      || (key === "enter" && shown.buttons.find((x) => x.primary)));
    if (b) {
      press(b);
      e.preventDefault();
    } else if (key === "esc") {
      goBack();
      e.preventDefault();
    } else if ((key === "up" || key === "down") && readOn(key === "down")) {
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
  let litAt = null; // the row lit, to come back to
  function lit(items, onPick, start = 0) {
    let at = Math.max(0, Math.min(litAt ?? start, items.length - 1));
    const light = () => {
      litAt = at;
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

  // English text whose words can each be clicked to look them up; dragging over it still selects it.
  function words(text) {
    return text.split(/([A-Za-z]+(?:['\u2019-][A-Za-z]+)*)/).map((part, n) => (n % 2
      ? el("span", { class: "look", text: part, onclick: () => {
        if (getSelection().isCollapsed) send("word", part);
      } }) : part));
  }

  // The views, one function each

  const VIEWS = {
    home(v) {
      const today = v.today
        ? el("button", { class: "go-on", onclick: () => press(v.today) },
          el("span", { class: "go", text: v.today.label }), el("span", { class: "left", text: v.today.left }),
          el("kbd", { text: keyName(v.today.key) }))
        : el("div", { class: "day-done", text: v.done });
      keyHandler = (key) => {
        if (key !== "enter" || !v.today) return false;
        press(v.today);
        return true;
      };
      const steps = v.steps.map((s) => el("button", { class: `step${s.now ? " now" : ""}${s.left ? "" : " done"}`,
        onclick: () => press(s) },
      el("span", { class: "ring-count", text: s.left ? (s.left > 99 ? "99+" : String(s.left)) : "\u2713" }),
      el("span", { text: s.label })));
      return el("div", { class: "body home" }, today,
        el("div", { class: "steps" }, steps),
        el("div", { class: "deck" },
          el("div", { class: "deck-name" }, el("span", { text: v.deck.title }),
            el("span", { class: "soft", text: v.deck.line })),
          el("div", { class: "bar" }, el("i", { style: `width: ${share(v.deck.learned, v.deck.total)}%` }))),
        el("div", { class: "row" }, el("span", { class: "label", text: v.voice.label }),
          toggle(v.voice, () => send("voice"))),
        el("div", { class: "pages" }, v.pages.map((p) => el("button", { class: "page", text: p.label,
          onclick: () => press(p) }))));
    },

    settings(v) {
      const rows = [];
      const row = (r) => {
        let node;
        if (r.options) {
          node = el("div", { class: "row" }, el("span", { class: "label", text: r.label }),
            el("span", { class: "segments" }, r.options.map((o) => el("button", {
              class: o.value === r.value ? "on" : "", text: o.label, "aria-pressed": String(o.value === r.value),
              onclick: () => send("change", [r.name, o.value]) }))));
        } else if ("on" in r) {
          node = el("div", { class: "row" }, el("span", { class: "label", text: r.label }),
            r.off ? el("span", { class: "text", text: r.off })
              : toggle(r, () => send("change", [r.name, !r.on])));
        } else {
          node = el("button", { class: "row link", onclick: () => send("pick", r.name) },
            el("span", { class: "label", text: r.label }), el("span", { class: "text", text: r.text }),
            el("span", { class: "more", text: "\u203a" }));
        }
        rows.push(node);
        return node;
      };
      const groups = v.groups.map((g) => el("div", { class: "group" }, el("h3", { text: g.heading }),
        el("div", { class: "options" }, g.rows.map(row))));
      // Up and Down go from row to row, landing on what is chosen there; Left and Right within one.
      keyHandler = (key) => {
        if (key !== "up" && key !== "down") return false;
        const usable = rows.filter((r) => r.matches("button") || r.querySelector("button"));
        const at = ringMoved ? usable.findIndex((r) => r === ring[ringAt] || r.contains(ring[ringAt])) : -1;
        const to = usable[at < 0 ? (key === "down" ? 0 : usable.length - 1)
          : (at + (key === "down" ? 1 : usable.length - 1)) % usable.length];
        const target = to.matches("button") ? to : to.querySelector("button.on") || to.querySelector("button");
        return moveRing(0, (b) => b === target);
      };
      return el("div", { class: "body settings" }, groups);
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
      return el("div", { class: "body" }, v.lead ? el("p", { class: "lead", text: v.lead }) : null, facts,
        v.note ? el("p", { class: "soft lines", text: v.note }) : null, groups,
        v.foot ? el("p", { class: "faint", text: v.foot }) : null);
    },

    ask(v) {
      const field = el("input", { type: "text", value: v.value, autofocus: true, spellcheck: "false" });
      field.addEventListener("keydown", (e) => {
        if (e.key === "Enter" && !composing(e)) {
          press(v.buttons.find((b) => b.field));
          e.preventDefault();
        }
      });
      return el("div", { class: "body" }, el("label", { class: "ask" }, el("span", { text: v.prompt }), field));
    },

    card(v) {
      const front = [el("div", { class: `en${v.front.en.length > 18 ? " long" : ""}` }, v.front.en, " ",
        el("button", { class: "play", title: framed.play, onclick: () => send("again") }, icon("speaker"))),
      v.front.ipa ? el("div", { class: "ipa", text: v.front.ipa }) : null];
      // Laid out unseen until the card is turned, so nothing moves when it is.
      const ex = v.back.example;
      const back = el("div", { class: `back${v.turned ? "" : " unseen"}` }, el("hr"),
        el("div", { class: "meanings" }, v.back.meanings.map((m) => el("p", { text: m }))),
        ex ? el("div", { class: "example" },
          el("div", {}, ex.before, el("span", { class: "mark", text: ex.gap }), ex.after),
          el("div", { class: "zh", text: ex.zh })) : null,
        v.back.note ? el("div", { class: "note", text: v.back.note }) : null);
      const card = el("div", { class: `panel card${v.turned ? "" : " turnable"}` }, front, back);
      // A click turns the card, a moment late: a double click folds the strip away instead.
      if (!v.turned) {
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
        v.sub ? el("span", { class: "ipa", text: v.sub }) : null,
        v.play ? el("button", { class: "play", title: framed.play, onclick: () => send("again") }, icon("speaker")) : null)];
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
      const cursor = (t) => (t.done ? el("span", { class: "good", text: " \u2713" })
        : el("span", { class: t.missed ? "bad" : "", text: t.missed ? "\u2717" : "_" }));
      const how = (t) => (t.how ? el("p", { class: "faint", text: t.how }) : null);
      if (v.order) {
        const o = v.order;
        const initial = (word) => (word.match(/[a-z0-9]/i) || [""])[0].toLowerCase();
        parts.push(el("div", { class: "pool" }, o.pool.map((w) => el(w.used ? "span" : "button", {
          class: `chip${w.used ? " used" : ""}`, onclick: w.used ? null : () => send("letter", initial(w.text)) },
        el("b", { text: w.text[0] }), w.text.slice(1)))),
        el("div", { class: "typed-line" }, el("span", { class: "good", text: o.built }), " ", cursor(o)), how(o));
      }
      if (v.gap) {
        const g = v.gap;
        parts.push(el("div", { class: "typed-line" }, g.before, el("span", { class: "good", text: g.typed }),
          g.done ? null : cursor(g), g.rest, g.after, g.done ? cursor(g) : null), how(g));
      }
      if ((v.order || v.gap) && !(v.order || v.gap).done) {
        keyHandler = (key) => {
          if (/^[a-z0-9']$/.test(key)) {
            send("letter", key);
            return true;
          }
          return false;
        };
      }
      if (v.field) {
        const row = talkRow(v);
        const feedback = el("div", { class: "feedback", role: "status", hidden: true });
        const text = el("div", { class: "translation-text" }, parts.pop(), feedback);
        parts.push(text, row);
        eventHandler = (e) => {
          if (e.kind !== "translation") return;
          recognizing = false;
          submitted = true;
          keyHandler = null;
          for (const control of document.querySelectorAll("#view button, #view input")) control.disabled = true;
          const mic = row.querySelector(".mic");
          feedback.hidden = false;
          if (mic) {
            feedback.replaceChildren(el("p", { text: e.answer.text }));
            mic.querySelector(".say").textContent = e.status;
            mic.classList.toggle("correct", e.correct);
          } else {
            feedback.replaceChildren(el("p", { class: e.correct ? "good" : "soft", text: e.status }));
          }
          if (!e.correct) text.scrollTop = text.scrollHeight;
          fade();
        };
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
          v.answer.zh ? el("div", { text: v.answer.zh }) : null, v.answer.lines.map((line) => el("div", { class: "soft", text: line }))));
      }
      return el("div", { class: "body exercise" }, parts.filter(Boolean));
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
      const thinking = el("p", { class: "aside-line pet", role: "status", text: v.thinking });
      let replying = null; // the friend's line coming in
      eventHandler = (e) => {
        if (e.kind === "said") {
          log.append(bubble({ who: "you", text: e.text }), thinking);
          document.body.classList.add("busy");
        } else if (e.kind === "reply") {
          replying = bubble({ who: "pet", text: "" });
        } else if (e.kind === "sentence" && replying && e.text.trim()) {
          document.body.classList.remove("busy");
          const said = replying.querySelector("p");
          said.textContent = `${said.textContent} ${e.text}`.trim();
          if (!replying.isConnected) {
            if (thinking.isConnected) thinking.replaceWith(replying);
            else log.append(replying);
          }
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
      const box = el("textarea", { autofocus: true, spellcheck: "false" });
      const title = el("button", { class: "check", role: "checkbox", "aria-checked": "false", text: v.titleOnly });
      const value = () => ({ text: box.value, titleOnly: title.getAttribute("aria-checked") === "true" });
      let waiting = null;
      title.onclick = () => {
        title.setAttribute("aria-checked", String(!value().titleOnly));
        clearTimeout(waiting);
        send("preview", value());
        box.focus();
      };
      box.addEventListener("input", () => {
        clearTimeout(waiting);
        waiting = setTimeout(() => { if (box.isConnected) send("preview", value()); }, 300);
      });
      here.paste = () => {
        clearTimeout(waiting);
        send("paste", value());
      };
      eventHandler = (e) => {
        if (e.kind === "preview") preview.textContent = e.text;
      };
      box.addEventListener("keydown", (e) => {
        if (e.key !== "Enter" || !(e.metaKey || e.ctrlKey)) return;
        press(v.buttons.find((b) => b.key === "mod+enter"));
        e.preventDefault();
      });
      return el("div", { class: "body" }, el("p", { class: "soft", text: v.how }), box, title, preview);
    },

    article(v) {
      const paragraphs = v.paragraphs.map((p) => el("div", { class: "paragraph" },
        p.english ? el("button", { class: "play", title: framed.play, onclick: () => send("read", p.n) }, icon("speaker")) : null,
        el("div", {}, p.parts.map((part, n) => el("p", {
          class: `${part.missing ? "faint" : ""}${n ? " second" : ""}` },
        part.words ? words(part.text) : part.text)))));
      // Like the terminal's pages: Up and Down turn a screenful, Space reads on, Tab reads the paragraph on top.
      const main = document.getElementById("main");
      const turn = (way) => { // a screenful is what shows above the buttons
        const foot = document.querySelector("#view .buttons").offsetHeight;
        main.scrollBy({ top: way * 0.85 * (main.clientHeight - foot) });
      };
      here = {
        page_down: () => turn(1),
        read_top: () => {
          const top = main.getBoundingClientRect().top;
          const shown = [...main.querySelectorAll(".paragraph")].find((n) => n.getBoundingClientRect().bottom > top + 8);
          const speaker = shown && shown.querySelector("button.play");
          if (speaker) speaker.click();
        },
      };
      keyHandler = (key) => {
        if (key !== "up" && key !== "enter") return false; // the rest are its buttons'
        turn(key === "up" ? -1 : 1);
        return true;
      };
      return el("div", { class: "body reading" }, el("p", { class: "faint", text: v.under }), paragraphs);
    },

    message(v) {
      const soon = v.soon ? el("div", { class: "soon" }, el("div", { class: "bar" },
        el("i", { style: `animation-duration: ${v.soon.seconds}s` })),
      el("span", { class: "faint", text: v.soon.text })) : null;
      return el("div", { class: "body center" },
        el("div", { class: "lines" }, v.lines.map((line) => el("p", { text: line }))),
        v.share === undefined ? null
          : el("div", { class: "fetched bar" }, el("i", { style: `width: ${share(v.share, 1)}%` })),
        v.check ? el("button", { class: "check", role: "checkbox", "aria-checked": String(v.check.on),
          onclick: () => press(v.check), text: v.check.label }) : null,
        v.after ? el("p", { class: "faint", text: v.after }) : null, soon);
    },
  };

  // Out of the way while the learner works elsewhere: folded when the window loses focus, opened again where it was
  // when it comes back, unless the cat is asking something then. Not while the microphone is on, or
  // about to be: the system's question about it takes the focus.
  // On macOS the page is not always told, so the window says so itself (`front`).
  function leave() {
    hideMenu();
    if (folded || listening || asked || recognizing) return;
    foldUp();
    away = true;
  }

  function comeBack() {
    if (away && !quizzing) {
      away = false;
      backAt = Date.now();
      open();
    }
    refocus();
  }

  window.addEventListener("blur", leave);
  window.addEventListener("focus", comeBack);
  const viewed = document.getElementById("view");
  viewed.addEventListener("click", (e) => {
    if (e.target.closest("button")) setTimeout(refocus);
  });
  // The second click of a double click may land on the next question's button.
  let clickedAt = 0;
  for (const asks of [viewed, document.getElementById("quiz")]) {
    asks.addEventListener("click", (e) => {
      if (e.detail > 1 && Date.now() - clickedAt < DOUBLE) e.stopPropagation();
      clickedAt = Date.now();
    }, true);
  }

  window.addEventListener("pywebviewready", () => {
    api = window.pywebview.api;
    send("ready");
  });

  return { receive };
})();
