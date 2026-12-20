from ..core import agenda
from ..core.model import Item
from ..core.ports import Records
from ..core.rules import DONE, Step, next_step, test_steps
from .exercises import EXERCISES, reviews
from .rounds import Round, RoundKind


class Testing:
    def __init__(self, records: Records, models, silent):
        self.records, self.models, self.silent = records, models, silent

    def anything(self):
        todo = agenda.today(self.records)
        return bool(todo.untested or todo.recall_en or (not self.silent and todo.say))

    def rounds(self):
        """Each worked out when it is reached: earlier rounds move items on."""
        for step in test_steps():
            if step not in EXERCISES:
                continue
            items = [i for i in self.records.progress.untested() if i.step == step]
            if self.voiceless(step):
                for item in items:  # left for when there is a voice: it waits among the items to say
                    self.advance(item)
                continue
            yield Round(self.records, EXERCISES[step], items, RoundKind.LEARN, self.advance, self.models)
        for exercise in reviews(self.silent):
            yield Round(self.records, exercise, agenda.today(self.records).due(exercise.skill), RoundKind.REVIEW,
                        models=self.models)

    def one(self, item: Item):
        return Round(self.records, EXERCISES[Step.FILL], [item], RoundKind.ONE, models=self.models)

    def voiceless(self, step):
        return self.silent and step in EXERCISES and EXERCISES[step].needs_voice

    def advance(self, item: Item):
        step = next_step(item.kind, item.step)
        while step != DONE and self.voiceless(step):
            step = next_step(item.kind, step)
        self.records.progress.set_step(item.id, step)
