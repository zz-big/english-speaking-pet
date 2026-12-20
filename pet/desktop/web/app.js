"use strict";

// Draws the views the Python side shows and sends back what the learner does. Every word on screen comes from
// Python; this page only lays it out.
const app = (() => {
  let api = null;
  let framed = null;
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
    if ("view" in message) draw(message.view);
    if ("pinned" in message) document.getElementById("pin").classList.toggle("on", message.pinned);
    if ("event" in message) take(message.event);
    if ("note" in message) note(message.note);
    if ("busy" in message) document.body.classList.toggle("busy", message.busy);
  }

  function drawFrame(frame) {
    framed = frame;
    document.title = frame.title;
    const back = document.getElementById("back");
    back.textContent = "\u2190";
    back.title = frame.back || "";
    back.onclick = () => send("back");
    const pin = document.getElementById("pin");
    pin.textContent = "\u{1F4CC}";
    pin.title = frame.pin;
    pin.onclick = () => send("pin");
    if (shown) showBack(shown);
  }

  function showBack(view) {
    document.getElementById("back").hidden = !(framed && framed.back) || view.kind === "home";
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
    const field = document.querySelector("#view [autofocus]");
    if (field) field.focus();
  }

  function take(event) {
    if (event.kind === "listening") {
      listening = event.on;
      for (const mic of document.querySelectorAll(".mic")) {
        mic.classList.toggle("on", listening);
        mic.textContent = listening ? mic.dataset.on : mic.dataset.label;
      }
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

  function down() {
    const main = document.getElementById("main");
    main.scrollTop = main.scrollHeight;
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

  // A button marked "field" sends what was typed in the view's field.
  function press(b) {
    const field = document.querySelector("#view input, #view textarea");
    send(b.action, b.field && field ? field.value : b.value ?? null);
  }

  function keyName(key) {
    return { enter: "\u21b5", esc: "Esc", tab: "Tab", up: "\u2191", down: "\u2193" }[key] ?? key.toUpperCase();
  }

  // The microphone: hold it to talk, or press it once to start and again to stop.
  function mic({ label, on }) {
    let pressedAt = 0;
    let stopOnRelease = false;
    const button = el("button", { class: `mic${listening ? " on" : ""}`, text: listening ? on : label });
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
      const card = el("div", { class: `panel card${v.back ? "" : " turnable"}` }, front, back);
      if (!v.back) card.addEventListener("click", (e) => { if (!e.target.closest("button")) send("turn"); });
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
        v.play ? el("button", { class: "play", text: "\u{1F50A}", onclick: () => send("again") }) : null)];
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
      const talk = [];
      if (v.mic) {
        talk.push(mic(v.mic));
        keyHandler = (key) => {
          if (key !== "enter" || listening) return false;
          send("talk");
          return true;
        };
      }
      if (v.field) {
        const field = el("input", { type: "text", placeholder: v.field, autofocus: !v.mic, spellcheck: "false" });
        field.addEventListener("keydown", (e) => {
          if (e.key === "Enter" && !e.isComposing && field.value.trim()) {
            send("answer", field.value);
            e.preventDefault();
          }
        });
        talk.push(field);
      }
      if (talk.length) parts.push(el("div", { class: "talk" }, talk));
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
        if (l.who === "you") {
          return el("div", { class: "said you" }, el("span", { class: "who", text: v.you }), el("p", { text: l.text }));
        }
        if (l.who === "pet") {
          return el("div", { class: "said pet" }, el("span", { class: "who", text: v.pet }), el("p", { text: l.text }),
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
      const field = el("input", { type: "text", placeholder: v.field, spellcheck: "false", autofocus: !v.mic });
      field.addEventListener("keydown", (e) => {
        if (e.key === "Enter" && !e.isComposing && field.value.trim()) {
          send("answer", field.value);
          e.preventDefault();
        }
      });
      if (v.mic) {
        keyHandler = (key) => {
          if (key !== "enter" || listening) return false;
          send("talk");
          return true;
        };
      }
      setTimeout(down);
      return el("div", { class: "body chat" },
        v.about.length || v.targets ? el("div", { class: "about soft" }, v.about.map((a) => el("p", { text: a })),
          v.targets ? el("p", {}, v.targets.heading, v.targets.words.map((w) =>
            el("span", { class: `chip${w.used ? " used-good" : ""}`, text: w.text }))) : null) : null,
        log, el("div", { class: "talk" }, v.mic ? mic(v.mic) : null, field));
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
      return el("div", { class: "body" }, el("p", { class: "soft", text: v.how }), box, preview);
    },

    article(v) {
      const paragraphs = v.paragraphs.map((p) => el("div", { class: "paragraph" },
        p.english ? el("button", { class: "play", text: "\u{1F50A}", onclick: () => send("read", p.n) }) : null,
        el("div", {}, p.parts.map((part, n) => el("p", {
          class: `${part.missing ? "faint" : ""}${n ? " second" : ""}`, text: part.text })))));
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

  window.addEventListener("pywebviewready", () => {
    api = window.pywebview.api;
    send("ready");
  });

  return { receive };
})();
