import dataclasses
import statistics
from typing import TYPE_CHECKING

from ..core.model import CallOutcome, CallStat, CardState, EarlierLine, ExerciseStat, Forgotten, Overruled, Tech
from ..core.profile import Decision, Observation
from ..core.rules import (
    ERROR_KINDS, KNOWN, SLOTS, DecisionKind, ErrorKind, FactStatus, Grade, Result, Slot, TurnKind)
from . import sql
from .rows import as_time, stamp, timed, values_of

if TYPE_CHECKING:
    from .store import Database

SAID = "said"  # chat_topic.slot of an opening on an earlier line


class SqlTurnLog:
    def __init__(self, db: "Database"):
        self.db = db

    def log_turn(self, kind, heard, voice, asr_ms=None, reply="", first_sound_ms=None):
        with self.db.transaction():
            turn_id = self.db.run(sql.ADD_TURN, self.db.now(), kind, heard, int(voice), asr_ms, reply,
                                  first_sound_ms).lastrowid
            if kind == TurnKind.CHAT:
                self.db.run(sql.ADD_UNREMEMBERED, turn_id)
        return turn_id

    def unremembered(self, since, most):
        rows = self.db.all(sql.UNREMEMBERED, stamp(since), most)
        return [EarlierLine(r["turn_id"], as_time(r["at"]), r["text"]) for r in reversed(rows)]

    def remembered(self, turn_ids):
        with self.db.transaction():
            for turn_id in turn_ids:
                self.db.run(sql.REMEMBERED, turn_id)

    def mark_misheard(self, turn_id):
        self.db.run(sql.MISHEARD, turn_id)

    def done_since(self, since):
        return {r["kind"]: r["n"] for r in self.db.all(sql.DONE_SINCE, since=stamp(since))}

    def spoken_since(self, since):
        return [r["heard"] for r in self.db.all(sql.SPOKEN_SINCE, stamp(since))]

    def log_correction(self, heard, corrected, vote, kind=None, keep=None):
        with self.db.transaction():
            at = self.db.now()
            correction_id = self.db.run(sql.ADD_CORRECTION, at, heard, corrected, vote).lastrowid
            if kind:
                self.db.run(sql.ADD_CORRECTION_TAG, correction_id, kind)
            return bool(keep) and self.db.run(sql.ADD_ITEM, keep.en, keep.zh, keep.gap, keep.note, keep.origin,
                                              at).rowcount == 1


class SqlStatistics:
    def __init__(self, db: "Database"):
        self.db = db

    def pace(self, since):
        return {r["exercise"]: r["ms"] for r in self.db.all(sql.PACE, stamp(since))}

    def practice_times(self):
        return [as_time(r["at"]) for r in self.db.all(sql.PRACTICE_TIMES)]

    def spaced_grades(self, since):
        return [Grade(r["grade"]) for r in self.db.all(sql.SPACED_GRADES, stamp(since))]

    def minutes_spent(self, since):
        return self.db.one(sql.MS_SPENT, stamp(since))[0] / 60000

    def card_states(self):
        return [CardState(**dict(r) | {"due": as_time(r["due"])}) for r in self.db.all(sql.MEMORY, known=KNOWN)]

    def forgotten(self, n):
        return [Forgotten(**r) for r in map(values_of, self.db.all(sql.FORGOTTEN, n=n, known=KNOWN))]

    def exercise_stats(self):
        return [ExerciseStat(**r) for r in map(values_of, self.db.all(sql.EXERCISE_STATS, answered=Result.ANSWERED))]

    def tech(self):
        return Tech(turns={(r["kind"], r["misheard"]): r["n"] for r in self.db.all(sql.TURNS)},
                    first_sound=tuple(r[0] for r in self.db.all(sql.FIRST_SOUND)),
                    votes={r["vote"]: r["n"] for r in self.db.all(sql.VOTES)},
                    overruled=tuple(Overruled(r["exercise"], r["n"], r["overruled"], int(r["misheard"]))
                                    for r in self.db.all(sql.OVERRULED)),
                    calls=self.calls())

    def calls(self):
        by_task = {}
        for r in self.db.all(sql.MODEL_CALLS):
            by_task.setdefault(r["task"], []).append(r)
        return tuple(CallStat(task, len(rows), sum(r["outcome"] != CallOutcome.OK for r in rows),
                              statistics.median_low([r["ms"] for r in rows])) for task, rows in by_task.items())


class SqlCallLog:
    def __init__(self, db: "Database"):
        self.db = db

    def log_call(self, call):
        self.db.run(sql.ADD_MODEL_CALL, at=self.db.now(), **dataclasses.asdict(call))


class SqlProfile:
    def __init__(self, db: "Database"):
        self.db = db

    def observe(self, observations):
        with self.db.transaction():
            for o in observations:
                self.db.run(sql.ADD_OBSERVATION, at=stamp(o.at), turn_id=o.turn_id, slot=o.slot, value=o.value,
                            status=o.status, date=o.date, quote=o.quote)

    def observations(self):
        rows = [timed(r, "at") for r in self.db.all(sql.OBSERVATIONS)]
        # A slot or status no longer known is left out, as if never said.
        return [Observation(**r | {"slot": Slot(r["slot"]), "status": FactStatus(r["status"])}) for r in rows
                if r["slot"] in SLOTS and r["status"] in tuple(FactStatus)]

    def decide(self, decision):
        self.db.run(sql.ADD_DECISION, self.db.now(), decision.kind, decision.observation_id, decision.slot,
                    decision.value)

    def decisions(self):
        return [Decision(**r | {"kind": DecisionKind(r["kind"])}) for r in map(dict, self.db.all(sql.DECISIONS))]

    def opened_with(self, fact, line=None):
        slot, value = (fact.slot, fact.value) if fact else (SAID, str(line.turn_id)) if line else ("", "")
        self.db.run(sql.ADD_TOPIC, self.db.now(), slot, value)

    def earlier_lines(self, since):
        return [EarlierLine(**timed(r, "at")) for r in self.db.all(sql.EARLIER_LINES, stamp(since))]

    def lines_opened_with(self):
        return [int(r["value"]) if r["slot"] == SAID else None for r in self.db.all(sql.TOPICS, -1)]

    def topics(self, n):
        return [(Slot(r["slot"]), r["value"]) for r in self.db.all(sql.TOPICS, n) if r["slot"] in SLOTS]

    def general_openings(self):
        return self.db.one(sql.GENERAL_OPENINGS)[0]

    def error_kinds(self, since):
        return [(ErrorKind(r["kind"]), r["n"]) for r in self.db.all(sql.ERROR_KINDS, stamp(since))
                if r["kind"] in ERROR_KINDS]  # a kind no longer known is left out
