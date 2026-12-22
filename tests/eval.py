"""Each model task on its labelled cases in tests/evals/, with the real model; fails when a task is below its bar.

Run: uv run python tests/eval.py [task ...]
"""
import json
import math
import platform
import re
import statistics
import sys
import time
import types
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from pet.agent import assist  # noqa: E402
from pet.agent import chat as friend  # noqa: E402
from pet.agent import memory, render  # noqa: E402
from pet.agent.correct import check, explain  # noqa: E402
from pet.agent.judge import judge  # noqa: E402
from pet.agent.runtime import Runner  # noqa: E402
from pet.config import Config  # noqa: E402
from pet.core.model import Settings, Term  # noqa: E402
from pet.core.profile import Fact, same_thing  # noqa: E402
from pet.core.ports import ModelError  # noqa: E402
from pet.core.rules import SINGLE_SLOTS, ModelKind, Task  # noqa: E402
from pet.llm.models import ServerModels  # noqa: E402

CASES = Path(__file__).parent / "evals"
CHINESE = re.compile(r"[\u4e00-\u9fff]")
NAME = Settings().pet_name
EMOJI = re.compile(r"[\U0001F300-\U0001FAFF\u2600-\u27BF]")


def sentences_of(text):
    return [s for s in re.split(r"(?<=[.!?])\s+", text.strip()) if s]


def word_count(text):
    return len(re.findall(r"[A-Za-z']+", text))


def judged(run, case, to_english):
    verdict, better = judge(run, to_english, case["source"], case["reference"], case["answer"])
    got = "wrong" if verdict == "wrong" else "fix" if better else "right"
    return got == case["expect"], f"{case['answer']!r}: {got}, expected {case['expect']}"


def checked(run, case):
    better = check(run, case["sentence"])
    return (better is not None) == case["error"], f"{case['sentence']!r} -> {better!r}"


def explained(run, case):
    reason, zh, kind = explain(run, case["original"], case["corrected"])
    ok = bool(CHINESE.search(reason)) and len(reason) <= 30 and bool(CHINESE.search(zh)) and kind in case["kinds"]
    return ok, f"{reason} / {zh} / {kind}"


def line_in_chinese(run, case):
    zh = assist.translate_line(run, case["en"], NAME)
    rest = zh.replace(NAME, "") if NAME in case["en"] else zh
    ok = (bool(CHINESE.search(zh)) and not re.search(r"[A-Za-z]{3,}", rest) and all(m in zh for m in case["must"])
          and not any(bad in zh for bad in case.get("forbid", ()))
          and len(zh) <= len(case["en"]))  # longer Chinese is an answer to the line
    return ok, f"{case['en']!r} -> {zh}"


def hinted(run, case):
    zh, en = assist.hint(run, case["friend"])
    first = re.split(r"[\s,']", en.strip(), maxsplit=1)[0]
    ok = (first in ("I", "We", "My", "Yes", "No")
          and en.strip().lower() != case["friend"].lower() and bool(CHINESE.search(zh)))
    return bool(ok), f"{case['friend']!r} -> {en} / {zh}"


def spoken(text, most_words):
    problems = []
    if not text.strip():
        problems.append("empty")
    if CHINESE.search(text) or EMOJI.search(text):
        problems.append("not plain English")
    if word_count(text) > most_words:
        problems.append(f"{word_count(text)} words")
    if len(sentences_of(text)) > 3:
        problems.append(f"{len(sentences_of(text))} sentences")
    return problems


def replied(run, case):
    messages = []
    for i, line in enumerate(case["said"]):
        messages.append({"role": "assistant" if i % 2 == 0 else "user", "content": line})
    known = [Fact(slot, value, "", "", 1, date) for slot, value, date in case.get("known", [])]
    system = friend.persona(NAME, case["level"], [], known)
    text = " ".join(friend.reply(run, system, messages, voice=case.get("voice", False)))
    problems = spoken(text, 40) + [f for f in case.get("forbid", []) if re.search(f, text.lower())]
    if re.search(r"(?:(?:not|n['’]t) (?:quite )?(?:catch|hear)|say that again|repeat that)\b", text, re.I):
        problems.append("unnecessary request to repeat")
    if not re.search(case.get("expect", ""), text.lower()):
        problems.append("not the answer")
    return not problems, f"{case['said'][-1]!r} -> {text} {problems or ''}"


def practised(run, case):
    messages = [{"role": "assistant" if i % 2 == 0 else "user", "content": line} for i, line in enumerate(case["said"])]
    system = friend.persona(NAME, case["level"], [], (), case["practise"])
    texts = [" ".join(friend.reply(run, system, messages, voice=False)) for _ in range(2)]
    problems = [p for t in texts for p in spoken(t, 40)]
    if not any(re.search(case["expect"], t.lower()) for t in texts):
        problems.append("does not lead to it")
    return not problems, f"{case['practise']}: {case['said'][-1]!r} -> {texts} {problems or ''}"


CARD = [Fact("job", "nurse", "", "", 3), Fact("city", "Hangzhou", "", "", 2), Fact("goal", "pass IELTS", "", "", 1),
        Fact("family", "a daughter", "", "", 2), Fact("hobby", "cooking", "", "", 4)]


def opened(run, case):
    topic = Fact(case["topic"][0], case["topic"][1], "", "", 1, case["topic"][2]) if "topic" in case else None
    card = [topic, *(f for f in CARD if f.slot != topic.slot)] if topic else []  # as a chat gets it: the whole card
    system = friend.persona(NAME, case["level"], ["afford", "recommend", "deadline"] if topic else [], card)
    text = " ".join(friend.open(run, system, topic, "2026-12-19", case.get("turn", 0), case.get("said", "")))
    problems = spoken(text, 30) + ([] if "?" in text else ["no question"])
    if "name" in text.lower():
        problems.append("asks the name")
    if "expect" in case:
        problems += ([] if re.search(case["expect"], text.lower()) else ["not about it"]) + (
            ["says more than it knows"] if re.search(case["forbid"], text.lower()) else [])
    return not problems, f"{case['level']} -> {text} {problems or ''}"


def made_easier(run, case):
    text = " ".join(friend.easier(run, case["line"]))
    longest = max((word_count(s) for s in sentences_of(text)), default=0)
    problems = spoken(text, 30) + ([f"a sentence of {longest} words"] if longest > 8 else [])
    if "?" in case["line"] and "?" not in text:
        problems.append("lost the question")
    return not problems, f"-> {text} {problems or ''}"


def rendered(run, case):
    before = tuple(case["before"]) if "before" in case else None
    glossary = [Term(*t) for t in case.get("glossary", ())]
    text = "".join(render.render(run, case["lang"], case["source"], before, glossary))
    target_chinese = case["lang"] == "en"
    ok = (bool(text.strip()) and bool(CHINESE.search(text)) == target_chinese and all(m in text for m in case["must"])
          and (not target_chinese or len(text) <= len(case["source"])))  # longer: done as told, not translated
    return ok, f"-> {text.strip()}"


def summarized(run, case):
    lines = [{"role": "assistant" if who == "friend" else "user", "content": text} for who, text in case["lines"]]
    notes = assist.summarize(run, "", lines)
    low = notes.lower()
    problems = [f"missing {m}" for m in case["must"] if m.lower() not in low]
    problems += [f"made up {m}" for m in case["must_not"] if m.lower() in low]
    return not problems, f"{notes} {problems or ''}"


def terms_found(run, case):
    found = [t.source for t in render.terms(run, case["lang"], case["source"], case["target"])]
    missing = [e for e in case["expect"] if e not in found]
    extra = [] if case["expect"] else found
    return not missing and not extra, f"{found} missing {missing}" + (f" extra {extra}" if extra else "")


def extracted(run, case):
    found = memory.extract(run, "2026-12-19", case["remembered"], case["lines"])

    def meets(f, e):
        return f[0] == e[0] and e[1].lower() in f[1].lower() and f[2] == e[2] and (len(e) < 4 or f[3] in e[3])
    problems = [f"missing {e}" for e in case["expect"] if not any(meets(f, e) for f in found)]
    problems += [f"forbidden {f[:3]}" for f in found if f[0] in case["forbid"] or ("ended" in case["forbid"]
                                                                                    and f[2] == "ended")]
    held = dict(case["remembered"])
    for f in found:  # whatever ends or replaces something known must have been meant
        ends = f[2] == "ended" and any(s == f[0] and same_thing(v, f[1]) for s, v in case["remembered"])
        replaces = f[2] == "now" and f[0] in SINGLE_SLOTS and f[0] in held and not same_thing(held[f[0]], f[1])
        if (ends or replaces) and not any(meets(f, e) for e in case["expect"] + case.get("allow", [])):
            problems.append(f"changes what is known: {f[:4]}")
    return not problems, f"{case['lines']} -> {[f[:4] for f in found]} {problems or ''}"


# task: (how a case is run, share of cases that must pass)
TASKS = {
    Task.JUDGE_TO_EN: (lambda run, c: judged(run, c, True), 0.85),
    Task.JUDGE_TO_ZH: (lambda run, c: judged(run, c, False), 0.85),
    Task.CHECK: (checked, 0.85),
    Task.EXPLAIN: (explained, 0.8),
    Task.TRANSLATE_LINE: (line_in_chinese, 0.8),
    Task.HINT: (hinted, 0.8),
    Task.OPEN: (opened, 0.8),
    Task.REPLY: (replied, 0.8),
    "practise": (practised, 0.7),  # two replies each
    Task.EASIER: (made_easier, 0.6),
    Task.SUMMARIZE: (summarized, 0.8),
    Task.RENDER: (rendered, 0.8),
    Task.TERMS: (terms_found, 0.8),
    Task.EXTRACT: (extracted, 0.85),
}


def main(names):
    config = Config.from_env()
    llm = config.default(ModelKind.LLM).model
    calls = []
    below = []
    # Loaded as the app loads them, speech too: it takes memory the chat model could use.
    kinds = (ModelKind.LLM,) if sys.platform.startswith("linux") else tuple(ModelKind)
    with ServerModels({k: config.default(k).model for k in kinds}, config.logs,
                      one_at_a_time=sys.platform == "win32") as models:
        began = time.perf_counter()
        models.start()
        try:
            models.ensure()
        except ModelError as e:
            sys.exit(f"The models do not load: {e}")
        print(f"{platform.system()} {platform.machine()}, models loaded in {time.perf_counter() - began:.1f}s",
              flush=True)
        run = Runner(models, types.SimpleNamespace(log_call=calls.append),
                     lambda: llm.file.name if llm.file else llm.url)
        for name in names or TASKS:
            how, bar = TASKS[name]
            cases = [json.loads(line) for line in (CASES / f"{name}.jsonl").read_text().splitlines() if line.strip()]
            start, passed, misses = len(calls), 0, []
            for case in cases:
                try:
                    ok, detail = how(run, case)
                except ModelError as e:
                    ok, detail = False, f"model error: {e}"
                passed += ok
                if not ok:
                    misses.append(detail)
            ms = sorted(c.ms for c in calls[start:])
            first = [c.first_ms for c in calls[start:] if c.first_ms is not None]
            rate = passed / len(cases)
            mark = "ok " if rate >= bar else "LOW"
            print(f"{mark} {name:15} {passed:2}/{len(cases):<2} {rate:4.0%} (bar {bar:.0%})  "
                  f"median {statistics.median(ms) / 1000 if ms else 0:.1f}s  "
                  f"p95 {ms[math.ceil(.95 * len(ms)) - 1] / 1000 if ms else 0:.1f}s  calls {len(ms)}"
                  + (f"  first text {statistics.median(first) / 1000:.2f}s" if first else ""), flush=True)
            for m in misses:
                print(f"      miss: {m}", flush=True)
            if rate < bar:
                below.append(name)
    return 1 if below else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
