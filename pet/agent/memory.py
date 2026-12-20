import datetime as dt
import json

from ..core.rules import SLOTS, FactStatus, Slot, Task
from ..core.text import words
from .runtime import Runner

EXTRACT_PROMPT = """You note facts an adult learner of English says about their own life in a chat, so that a friend
can remember them. You get today's date, what is remembered already and the learner's lines.
Each fact has a slot:
- job: their work or job title. city: where they live now. family: a family member they have, such as "sister".
- hobby: something they themselves like doing. goal: something they are working towards. event: something that will happen
  or just happened to them, such as "job interview".
value: a few correct English words, the same words as the remembered value when it is the same thing.
status: "now" if it is true now; "ended" only if the line says it is no longer true (left, stopped, moved away,
finished, already happened).
date: for an event the line dates, as YYYY-MM-DD from today's date; else "".
quote: the exact words of the line that say it.
Only the learner's own job, city, hobby, goal and events count: a line about a friend or a family member ("my son
plays football", "he likes cooking") gives at most a family fact. Leave out: wishes, maybes and "if" sentences,
health, money, politics, religion and relationships. Lines with nothing about the learner give no facts."""
EXTRACT_SCHEMA = {"type": "object", "additionalProperties": False, "required": ["facts"], "properties": {"facts": {
    "type": "array", "maxItems": 8, "items": {
        "type": "object", "additionalProperties": False, "required": ["slot", "value", "status", "date", "quote"],
        "properties": {"slot": {"enum": list(SLOTS)}, "value": {"type": "string"}, "status": {"enum": list(FactStatus)},
                       "date": {"type": "string"}, "quote": {"type": "string"}}}}}}


def extract(run: Runner, today, remembered, lines):
    """Facts whose quote is not in what the learner said are dropped: the model may not put words in their mouth."""
    said = {i: " ".join(words(line)) for i, line in enumerate(lines)}
    day = dt.date.fromisoformat(today)
    user = json.dumps({"today": f"{day:%A} {today}", "remembered": [{"slot": s, "value": v} for s, v in remembered],
                       "lines": lines}, ensure_ascii=False)
    found = []
    for f in run.ask(Task.EXTRACT, EXTRACT_PROMPT, user, EXTRACT_SCHEMA, max_tokens=700)["facts"]:
        quote = " ".join(words(f["quote"]))
        line = next((i for i, text in said.items() if quote and f" {quote} " in f" {text} "), None)  # whole words
        if line is not None and f["value"].strip():
            slot, status = Slot(f["slot"]), FactStatus(f["status"])  # the schema holds them to these
            date = on_weekday(day, lines[line]) if slot == Slot.EVENT and status == FactStatus.NOW else None
            found.append((slot, f["value"].strip(), status, date or iso_date(f["date"]), line))
    return found


WEEKDAYS = ("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday")


def on_weekday(today, line):
    """The model miscounts weekdays ("next Friday" came out as a Thursday): a coming event on a named weekday is
    on the first such day after today."""
    named = [WEEKDAYS.index(w) for w in words(line) if w in WEEKDAYS]
    if len(named) != 1:
        return None
    return (today + dt.timedelta(days=(named[0] - today.weekday() - 1) % 7 + 1)).isoformat()


def iso_date(text):
    try:
        return dt.date.fromisoformat(text.strip()).isoformat()
    except ValueError:
        return ""
