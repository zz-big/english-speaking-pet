"use strict";

// Draws the views the Python side shows and sends back what the learner does. Every word on screen comes from
// Python; this page only lays it out.
const app = (() => {
  let api = null;
  let shown = null;
  let keyHandler = null;   // a view's own keys, tried before its buttons
  let eventHandler = null; // a view's own events
  let listening = false;

  const KEYS = {
    " ": "enter", Enter: "enter", Escape: "esc", Tab: "tab",
    ArrowUp: "up", ArrowDown: "down", ArrowLeft: "left", ArrowRight: "right",
  };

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
    if (api) api.act(name, value);
  }

  // Messages from Python

  function receive(message) {
    if ("frame" in message) drawFrame(message.frame);
    if ("at" in message) markPlace(message.at);
    if ("view" in message) draw(message.view);
    if ("event" in message) take(message.event);
    if ("note" in message) note(message.note);
    if ("busy" in message) document.body.classList.toggle("busy", message.busy);
  }

  function drawFrame(frame) {
    document.title = frame.title;
    document.getElementById("brand").textContent = frame.title;
    document.getElementById("pages").replaceChildren(...frame.nav.map((p) =>
      el("li", {}, el("button", { "data-page": p.page, text: p.label, onclick: () => send("go", p.page) }))));
  }

  function markPlace(place) {
    for (const b of document.querySelectorAll("#pages button")) b.classList.toggle("here", b.dataset.page === place);
  }

  function draw(view) {
    shown = view;
    keyHandler = eventHandler = null;
    listening = false;
    document.body.classList.remove("busy");
    const body = VIEWS[view.kind](view);
    document.getElementById("view").replaceChildren(head(view), body, buttons(view.buttons));
    document.getElementById("main").scrollTop = 0;
    const field = document.querySelector("#view [autofocus]");
    if (field) field.focus();
  }

  function take(event) {
    if (event.kind === "listening") {
      listening = event.on;
      for (const mic of document.querySelectorAll(".mic")) mic.classList.toggle("on", listening);
      return;
    }
    if (eventHandler) eventHandler(event);
  }

  function note({ text, tone }) {
    const item = el("div", { class: `note ${tone}`, text });
    document.getElementById("notes").append(item);
    setTimeout(() => item.classList.add("gone"), tone === "bad" ? 7000 : 3500);
    setTimeout(() => item.remove(), tone === "bad" ? 7400 : 3900);
  }

  // Parts every view has

  function head(view) {
    const parts = [el("h1", { text: view.title })];
    if (view.progress) {
      const [done, total] = view.progress;
      parts.push(el("div", { class: "bar" }, el("i", { style: `width: ${total ? (100 * done) / total : 0}%` })),
        el("span", { class: "count", text: `${done} / ${total}` }));
    }
    if (view.aside) parts.push(el("span", { class: "aside", text: view.aside }));
    return el("header", { class: "view-head" }, parts);
  }

  function action(b) {
    return el("button", { class: `act${b.primary ? " primary" : ""}`, onclick: () => press(b) },
      b.label, b.key ? el("kbd", { text: keyName(b.key) }) : null);
  }

  function buttons(list) {
    return el("div", { class: "buttons" }, list.map(action));
  }

  function press(b) {
    send(b.action, b.value ?? null);
  }

  function keyName(key) {
    return { enter: "\u21b5", esc: "Esc", tab: "Tab", up: "\u2191", down: "\u2193" }[key] ?? key.toUpperCase();
  }

  // The microphone: hold it to talk, or press it once to start and again to stop.
  function mic(label) {
    let pressedAt = 0;
    let stopOnRelease = false;
    const button = el("button", { class: `mic${listening ? " on" : ""}`, text: label });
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

  // Keys: a view's own first, then its buttons; Esc always goes back.

  document.addEventListener("keydown", (e) => {
    if (e.isComposing || e.metaKey || e.ctrlKey || e.altKey) return;
    const inField = e.target.matches("input, textarea");
    let key = KEYS[e.key] ?? (e.key.length === 1 ? e.key.toLowerCase() : null);
    if (key === null || (inField && key !== "esc")) return;
    if (keyHandler && keyHandler(key)) {
      e.preventDefault();
      return;
    }
    if (key === "enter" && listening) {
      send("stop");
      e.preventDefault();
      return;
    }
    const b = shown && shown.buttons.find((x) => x.key === key);
    if (b) {
      press(b);
      e.preventDefault();
    } else if (key === "esc") {
      send("back");
      e.preventDefault();
    } else if (key === "tab") {
      e.preventDefault();
    }
  });

  // Lists moved through with the arrow keys and picked with Enter.
  function lit(items, onPick, start = 0) {
    let at = Math.max(0, Math.min(start, items.length - 1));
    const light = () => items.forEach((item, n) => item.classList.toggle("lit", n === at));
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
      const steps = v.steps.map((s) => el("div", { class: `panel${s.next ? " next" : ""}` },
        el("h2", { text: s.label }), el("div", { class: "note", text: s.note }), action(s.button)));
      const facts = [
        el("span", { class: "label", text: v.deck.title }),
        el("div", { class: "voice" },
          el("div", { class: "bar" }, el("i", { style: `width: ${v.deck.total ? (100 * v.deck.learned) / v.deck.total : 0}%` })),
          el("span", { class: "soft", text: v.deck.line })),
        el("span", { class: "label", text: v.memory.label }),
        el("span", { text: v.memory.parts.join(" \u00b7 ") }),
      ];
      if (v.article) facts.push(el("span", { class: "label", text: v.article.label }), el("span", { text: v.article.title }));
      const next = v.steps.find((s) => s.next);
      keyHandler = (key) => {
        if (key === "enter" && next) {
          press(next.button);
          return true;
        }
        return false;
      };
      return el("div", { class: "body" },
        el("div", { class: "today" }, steps),
        v.day_done ? el("p", { class: "good", text: v.day_done }) : null,
        el("div", { class: "panel facts" }, facts),
        el("div", { class: "voice soft" }, el("span", { text: v.voice.label }), action(v.voice.button)));
    },

    pick(v) {
      const items = [];
      const groups = v.groups.map((g) => el("div", { class: "group" },
        g.heading ? el("h3", { text: g.heading }) : null,
        el("div", { class: "options" }, g.options.map((o) => {
          const item = el("button", { class: "option", onclick: () => send("pick", o.value) },
            el("span", { text: o.label }), el("span", { class: "detail", text: o.detail }),
            o.value === v.current ? el("span", { class: "tag", text: v.current_label }) : null);
          item.dataset.n = items.length;
          items.push(item);
          return item;
        }))));
      const values = v.groups.flatMap((g) => g.options.map((o) => o.value));
      keyHandler = lit(items, (at) => send("pick", values[at]), Math.max(0, values.indexOf(v.current)));
      return el("div", { class: "body" }, v.note ? el("p", { class: "soft", text: v.note }) : null, groups);
    },

    card(v) {
      const front = [el("div", { class: "en" }, v.front.en, " ",
        el("button", { class: "play", text: "\u{1F50A}", onclick: () => send("again") })),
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
      return el("div", { class: "body center" }, el("div", { class: "panel card" }, front, back));
    },

    message(v) {
      return el("div", { class: "body center" },
        el("div", { class: "lines" }, v.lines.map((line) => el("p", { text: line }))));
    },
  };

  window.addEventListener("pywebviewready", () => {
    api = window.pywebview.api;
    send("ready");
  });

  return { receive };
})();
