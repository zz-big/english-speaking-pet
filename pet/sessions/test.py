from ..core.agenda import Agenda
from ..core.model import Item
from ..core.rules import DONE, Step, next_step, test_steps
from .exercises import EXERCISES, reviews
from .desk import Desk
from .rounds import Round, RoundKind


class Testing:
    def __init__(self, desk: Desk, agenda: Agenda, models, silent):
        self.desk, self.agenda, self.models, self.silent = desk, agenda, models, silent

    def anything(self):
        todo = self.agenda.today()
        return bool(todo.untested or todo.recall_en or (not self.silent and todo.say))

    def rounds(self):
        """Each worked out when it is reached: earlier rounds move items on."""
        for step in test_steps():
            if step not in EXERCISES:
                continue
            items = [i for i in self.desk.progress.untested() if i.step == step]
            if self.voiceless(step):
                for item in items:  # left for when there is a voice: it waits among the items to say
                    self.desk.progress.set_step(item.id, self.step_after(item))
                continue
            yield Round(self.desk, EXERCISES[step], items, RoundKind.LEARN, self.step_after, self.models)
        for exercise in reviews(self.silent):
            yield Round(self.desk, exercise, self.agenda.today().due(exercise.skill), RoundKind.REVIEW,
                        models=self.models)

    def one(self, item: Item):
        return Round(self.desk, EXERCISES[Step.FILL], [item], RoundKind.ONE, models=self.models)

    def voiceless(self, step):
        return self.silent and step in EXERCISES and EXERCISES[step].needs_voice

    def step_after(self, item: Item):
        step = next_step(item.kind, item.step)
        while step != DONE and self.voiceless(step):
            step = next_step(item.kind, step)
        return step
