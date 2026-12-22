"use strict";

// The cat and its ball: which pose it is in, how it moves and how it spends its time. It knows nothing of the pages;
// `now()` tells it what goes on around it:
//   free: put away with nothing beside it, so its time is its own; folded; listening: the microphone is on;
//   quizzing: it asks something; done: the day's plan is; liveliness: as chosen in the settings.
// The page calls `mood` when any of these may have changed, `perform` for its answer to the learner's, and `showAll`
// when the learner puts it away.
const makeCat = (now) => {
  const pet = document.getElementById("pet");
  const cat = document.getElementById("cat");
  const ball = document.getElementById("cat-ball");
  const reducedMotion = window.matchMedia("(prefers-reduced-motion: reduce)");
  // Where the ball lies, in px from the pet's left edge: clear of the face and paws, or it looks held in a jaw; the
  // same when the cat is turned round; and as far as the folded window reaches (FOLDED in window.py).
  const NEAR = -8;
  const BEHIND = 52;
  const AWAY = -44;
  const THERE = AWAY - NEAR; // where the cat stands by a ball that is away
  const BACK = -6; // as far right as it brings the ball, turned round, inside the window

  // How the body moves as it takes a pose: [transform, offset] pairs, and how long it takes.
  const MOVES = {
    hop: [460, ["none", 0], ["scale(1.1, .86)", 0.2], ["translateY(-9px) scale(.95, 1.07)", 0.5],
      ["scale(1.09, .88)", 0.78], ["none", 1]],
    step: [140, ["none", 0], ["translateY(-1px)", 0.5], ["none", 1]],
    wiggle: [520, ["none", 0], ["translateX(1.5px) rotate(1.5deg)", 0.15], ["translateX(-1px) rotate(-1.5deg)", 0.32],
      ["translateX(1.5px) rotate(1.5deg)", 0.5], ["translateX(-1px) rotate(-1.5deg)", 0.67], ["scale(1.06, .9)", 1]],
    lunge: [240, ["none", 0], ["translateX(-9px)", 0.45], ["none", 1]],
    reach: [1400, ["none", 0], ["scale(1.04, .98)", 0.4], ["scale(1.04, .98)", 0.7], ["none", 1]],
  };

  const STEP = 140; // ms, and how long the page takes over it (app.css), for the cat and the ball it pushes alike
  const TOUCH = { lunge: 108, hop: 350 }; // ms into a move when the paw meets the ball

  // Steps from one place to another, `turned` to go right.
  function trot(from, to, how = {}) {
    const steps = Math.ceil(Math.abs(to - from) / 6);
    return Array.from({ length: steps }, (_, n) => [n % 2 ? "walk-b" : "walk-a", STEP,
      { ...how, x: from + ((to - from) * (n + 1)) / steps, move: "step" }]);
  }

  const tap = (at, toss, how = {}) => ["strike", 240, { ...how, move: "lunge", hit: { at, toss } }];
  const BAT = [["thinking", 560, { move: "wiggle" }], tap(AWAY, 12), ["recover", 420]];
  // From `x`, by the ball, back to where it was: a paw on it, a step back with it, and again.
  const GRIP = 10; // px nearer the ball for the paw to reach it
  const BACK_STEP = 240;
  function pullBack(x) {
    const pulls = Math.ceil(-x / 9);
    return Array.from({ length: pulls }, (_, n) => {
      const [from, to] = [n, n + 1].map((done) => x * (1 - done / pulls));
      return [["strike", 160, { x: from - GRIP }],
        ["back-step", BACK_STEP, { x: to - GRIP, push: GRIP, travel: BACK_STEP }],
        ["back-release", 210, { x: to }]];
    }).flat();
  }

  // Each pose, how long it holds in ms, and what else happens: how far the cat has walked (`x`), whether it is
  // `turned` round, and how it moves. The ball lies still unless the cat touches it: a `hit` sends it to a place,
  // thrown so high, and a `push` keeps it before the walking cat, that many px nearer than it
  // lies. A pose without a time holds until the cat does something else. The head stays up wherever it can: held low
  // over the front paws, the two read as open jaws.
  const ASLEEP = 90000; // drawn afresh each time, see asleep()
  const POSES = {
    idle: [["alert"]],
    watch: [["wake-half-rise", 180], ["seated"]],
    listening: [["recover", 90], ["half-lift", 110], ["listening"]],
    curious: [["thinking"]],
    correct: [tap(NEAR, 14), ["pleased", 1200, { move: "hop" }], ["recover", 250]],
    retry: [["retry", 1400]],
    greet: [["half-lift", 260, { move: "hop" }], ["pleased", 1300], ["recover", 300]],
    blink: [["rest-blink", 145, { move: null }]],
    twitch: [["recover", 170], ["alert", 120], ["recover", 260]],
    nudge: [tap(NEAR, 5), ["alert", 600]],
    look: [["half-lift", 900], ["recover", 900], ["alert", 600]],
    ponder: [["thinking", 3400], ["recover", 500]],
    peer: [tap(-28, 0), ["recover", 500], ["thinking", 900], ...trot(0, -20), ["alert", 600, { x: -20 }],
      ...pullBack(-20), ["alert", 500]],
    pounce: [["thinking", 1000, { move: "wiggle" }],
      ["strike", 520, { x: -8, move: "hop", hit: { at: AWAY, toss: 10 } }], ["recover", 450, { x: -8 }],
      ...trot(-8, THERE), ...pullBack(THERE), ["pleased", 900, { move: "hop" }]],
    dribble: [tap(NEAR, 8), ["alert", 380], tap(NEAR, 8), ["alert", 380], tap(NEAR, 8), ["alert", 800]],
    juggle: [["thinking", 400, { move: "wiggle" }], tap(NEAR, 24), ["alert", 540], tap(NEAR, 24),
      ["alert", 540], tap(NEAR, 28), ["half-lift", 580], ["pleased", 1000, { move: "hop" }]],
    // Over its head, after it the other way, and over again to where it was.
    fetch: [...BAT, ...trot(0, THERE), tap(BEHIND + THERE, 36, { x: THERE }), ["half-lift", 660, { x: THERE }],
      ["pivot", 180, { x: THERE }],
      ...trot(THERE, BACK, { turned: true, push: 0 }), tap(NEAR, 36, { x: BACK, turned: true }),
      ["half-lift", 660, { x: BACK, turned: true }], ["pivot", 180, { x: BACK, turned: true }],
      ["pleased", 1000, { move: "hop" }], ["alert", 600]],
    sit: [["wake-half-rise", 180], ["seated", 6500], ["wake-half-rise", 180]],
    nap: [["sleepy", 650], ["wake-push-up", 350], ["tuck", 300], ["settle", 450],
      ["sleeping", ASLEEP], ["settle", 1200], ["sleeping", ASLEEP]],
    doze: [["peek", 1300, { move: null }], ["settle", 500, { move: null }], ["sleeping", ASLEEP]],
    rise: [["peek", 700], ["wake-push-up", 700], ["wake-half-rise", 400], ["stretch", 1500, { move: "reach" }],
      ["recover", 600]],
  };
  // Woken, it is up at once; left to wake by itself, it takes its time (`rise`).
  const WAKING = [["peek", 180], ["wake-push-up", 260], ["wake-half-rise", 180]];
  const LYING = ["tuck", "settle", "sleeping", "peek"];
  const PLAY = ["pounce", "fetch", "peer", "juggle", "dribble"];
  const CALM = ["look", "sit", "ponder"];
  const FIDGETS = ["blink", "blink", "blink", "twitch", "nudge"];
  const posePath = (pose) => `cat/poses/cat-${pose}.png`;
  for (const [pose] of [...Object.values(POSES).flat(), ...WAKING]) new Image().src = posePath(pose);

  let catMode = null;
  let poseTimer = null;
  let hitTimer = null;
  let catMotion = null;
  let act = null; // what the cat is doing of its own accord, or its answer to a question's
  let greetAfterPlay = false;
  let greeted = 0;
  let ahead = []; // the pastimes still to come before the cat has slept, the first one off once it is done
  let toys = [...PLAY]; // start with the two ways of bringing back the ball
  let showing = false; // just put away: all it can do, one thing after another
  let nextPastime = Date.now() + 4000;

  const between = (low, high) => low + Math.random() * (high - low);
  const pick = (list) => list[Math.floor(Math.random() * list.length)];
  // How it spends its time: games in a round, the wait between two pastimes in ms, and how long it sleeps.
  const RHYTHMS = {
    calm: { games: [0, 0], wait: [12000, 24000], sleep: 1.6 },
    normal: { games: [2, 3], wait: [6000, 12000], sleep: 1 },
    lively: { games: [4, 5], wait: [2500, 6000], sleep: 0.4 },
  };
  const rhythm = () => RHYTHMS[now().liveliness];
  const dayDone = () => now().done;
  const asleep = () => ASLEEP * rhythm().sleep * (dayDone() ? between(1.7, 2.7) : between(0.7, 1.3)); // half a nap

  function moveCat(name) {
    const [duration, ...frames] = MOVES[name];
    catMotion?.cancel();
    catMotion = cat.animate(frames.map(([transform, offset]) => ({ transform, offset })),
      { duration, easing: name === "lunge" ? "linear" : "ease-out" });
  }

  // To where it lands, up and down and then two smaller bounces, all in the one time.
  function hitBall({ at, toss }) {
    const timing = { duration: 380 + toss * 9 };
    const from = parseFloat(ball.style.left) - at;
    placeBall(at, true);
    ball.animate([{ translate: `${from}px` }, { translate: "0px" }],
      { ...timing, easing: "cubic-bezier(.3, .6, .5, 1)" });
    const up = (part, offset) => ({ transform: `translateY(${-toss * part}px)`, offset, easing: "ease-in" });
    const down = (offset) => ({ transform: "none", offset, easing: "ease-out" });
    if (!toss) return;
    ball.animate([down(0), up(1, 0.3), down(0.6), up(0.28, 0.73), down(0.86), up(0.08, 0.93), down(1)], timing);
  }

  function placeBall(at, atOnce = false) {
    ball.style.transition = atOnce ? "none" : "";
    ball.style.left = `${at}px`;
  }

  // A breath moves the drawing by just a couple of pixels. Avoid repainting at the monitor's refresh rate.
  let breathTimer;
  function breathe() {
    clearTimeout(breathTimer);
    const pose = cat.dataset.pose;
    const { folded, putAway } = now();
    if (!folded || putAway || reducedMotion.matches || document.body.classList.contains("mac")
        || !["alert", "rest-blink", "sleeping"].includes(pose)) {
      cat.style.transform = "";
      return;
    }
    const period = pose === "sleeping" ? 4200 : 3200;
    const rise = (1 - Math.cos(performance.now() * 2 * Math.PI / period)) / 2;
    cat.style.transform = `scale(${1 + rise * 0.015}, ${1 + rise * 0.065})`;
    breathTimer = setTimeout(breathe, 125);
  }
  reducedMotion.addEventListener("change", breathe);

  function idleCat() {
    return now().free && !document.hidden;
  }

  // Beside the strip or the panel the cat sits looking at it and keeps still, so it never draws the eye from the work;
  // it only pricks its ears while the microphone is on.
  function mood() {
    const { folded, putAway, listening, quizzing } = now();
    if (greetAfterPlay && !idleCat()) greetAfterPlay = false;
    if (act && !(act === "correct" || act === "retry" ? folded && quizzing : idleCat())) act = null;
    const still = reducedMotion.matches || putAway;
    const mode = listening ? "listening" : !folded ? "watch"
      : act || (quizzing ? "curious" : still && folded && dayDone() ? "nap" : "idle");
    if (mode === catMode && !putAway) return;
    const waking = !still && !["nap", "doze", "rise"].includes(mode) && LYING.includes(cat.dataset.pose);
    const frames = !waking ? POSES[mode]
      : mode === "watch" ? [WAKING[0], POSES.watch.at(-1)] : [...WAKING, ...POSES[mode]]; // up only as far as sitting
    catMode = mode;
    clearTimeout(poseTimer);
    clearTimeout(hitTimer);
    catMotion?.cancel();
    if (!act) ball.getAnimations().forEach((animation) => animation.cancel());

    function show(index) {
      const [pose, delay, how = {}] = frames[index];
      const { x = 0, turned = false, move, push, hit, travel = STEP } = how;
      pet.style.setProperty("--pet-travel", `${travel}ms`);
      cat.dataset.pose = pose;
      breathe();
      cat.src = posePath(pose);
      cat.style.translate = `${x}px`;
      cat.style.scale = turned ? "-1 1" : "1 1";
      if (push !== undefined || !act) placeBall((turned ? BEHIND : NEAR) + x + (push ?? 0));
      if (!still && move) moveCat(move);
      if (!still && hit) hitTimer = setTimeout(() => hitBall(hit), TOUCH[move]);
      if (delay) {
        poseTimer = setTimeout(() => (index + 1 < frames.length ? show(index + 1) : rest()),
          pose === "sleeping" ? asleep() : delay);
      }
    }

    if (!still) show(0);
    else {
      show(mode === "correct" ? 1 : frames.length - 1);
      if (mode === "nap") clearTimeout(poseTimer);
    }
  }

  function rest() {
    if (act === "nap" || act === "doze") {
      ahead = [];
      showing = false;
      perform("rise");
      return;
    }
    if (act === ahead[0]) ahead.shift();
    if (!FIDGETS.includes(act)) nextPastime = Date.now() + (showing ? 0 : between(...rhythm().wait));
    if (greetAfterPlay && idleCat()) {
      greetAfterPlay = false;
      greet();
      return;
    }
    act = null;
    mood();
  }

  function perform(name) {
    act = name;
    mood();
  }

  function game() {
    if (!toys.length) toys = [...PLAY].sort(() => Math.random() - 0.5);
    return toys.shift();
  }

  // Left alone, the cat lives in rounds: a few games, a quiet moment, then a nap that takes most of
  // the round, and up with a stretch. With the day done it plays once and sleeps longer. One broken off, by the
  // learner or a question, is done again.
  function pastime() {
    if (!ahead.length) {
      const [fewest, most] = rhythm().games;
      const games = dayDone() ? Math.min(1, most) : fewest + Math.round(Math.random() * (most - fewest));
      ahead = [...Array.from({ length: games }, game), pick(CALM), "nap"];
    }
    return ahead[0];
  }

  // Put away by the learner, it goes through everything it can do before it sleeps; a calm one just settles down.
  function showAll() {
    showing = rhythm().games[1] > 0;
    ahead = showing ? [...PLAY, ...CALM, "nap"] : [pick(CALM), "nap"];
    toys = [];
    nextPastime = Date.now() + 1000;
  }

  let idleTimer;
  function schedulePlay() {
    clearTimeout(idleTimer);
    idleTimer = setTimeout(() => {
      if (idleCat() && catMode === "idle" && !LYING.includes(cat.dataset.pose) && !reducedMotion.matches) {
        perform(Date.now() >= nextPastime ? pastime() : pick(FIDGETS));
      }
      schedulePlay();
    }, showing ? between(900, 1600) : between(2500, 5000));
  }
  function visibilityChanged() {
    if (now().putAway) clearTimeout(idleTimer);
    else schedulePlay();
    breathe();
  }
  schedulePlay();

  // Glad of the mouse over it, though not each time it passes; asleep, it only opens an eye.
  function greet() {
    greeted = Date.now();
    perform(LYING.includes(cat.dataset.pose) ? "doze" : "greet");
  }

  pet.addEventListener("mouseenter", () => {
    if (!idleCat() || act === "rise" || reducedMotion.matches || Date.now() - greeted < 8000) return;
    if (PLAY.includes(act) || act === "nudge") greetAfterPlay = true;
    else greet();
  });
  pet.addEventListener("mouseleave", () => {
    greetAfterPlay = false;
  });

  return { mood, perform, showAll, visibilityChanged };
};
