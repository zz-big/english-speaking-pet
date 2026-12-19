"""Testing: studied items through their remaining steps (choose, order, fill, say), then due reviews of writing
and saying. The learner starts it when they want to. Only the first answer of a day grades a skill."""
from ..core import agenda
from ..core.model import Item
from ..core.ports import Records
from ..core.rules import DONE, next_step, test_steps
from .exercises import EXERCISES, reviews
from .rounds import Round


class Testing:
    def __init__(self, records: Records, models, silent):
        self.records, self.models, self.silent = records, models, silent

    def anything(self):
        todo = agenda.today(self.records)
        return bool(todo.untested or todo.recall_en or (not self.silent and todo.say))

    def rounds(self):
        """The rounds in order, each worked out when it is reached (earlier rounds move items on)."""
        for step in test_steps():
            if step not in EXERCISES:
                continue
            items = [i for i in self.records.progress.untested() if i.step == step]
            if self.voiceless(step):
                for item in items:  # left for when there is a voice: it waits among the items to say
                    self.advance(item)
                continue
            yield Round(self.records, EXERCISES[step], items, "learn", self.advance, self.models)
        for exercise in reviews(self.silent):
            yield Round(self.records, exercise, agenda.today(self.records).due(exercise.skill), "review",
                        models=self.models)

    def one(self, item: Item):
        """From the statistics page: work on one weak item now."""
        return Round(self.records, EXERCISES["fill"], [item], "one", models=self.models)

    def voiceless(self, step):
        """A step that needs a voice, in a silent sitting."""
        return self.silent and step in EXERCISES and EXERCISES[step].needs_voice

    def advance(self, item: Item):
        """On to the item's next learning step, past any this sitting cannot do."""
        step = next_step(item.kind, item.step)
        while step != DONE and self.voiceless(step):
            step = next_step(item.kind, step)
        self.records.progress.set_step(item.id, step)
