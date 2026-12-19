"""The memory model: FSRS through the fsrs package. Implements ports.Scheduler."""
from fsrs import Card, Rating, Scheduler

GRADES = {"good": Rating.Good, "hard": Rating.Hard, "again": Rating.Again}


class FsrsScheduler:
    def __init__(self):
        # No same-day learning steps: one graded answer a day per skill (core.memory.review).
        self._fsrs = Scheduler(learning_steps=(), relearning_steps=())

    def review(self, card, grade, at):
        new, _ = self._fsrs.review_card(Card.from_json(card) if card else Card(), GRADES[grade], at)
        return new.to_json(), new.due

    def last_review(self, card):
        return Card.from_json(card).last_review if card else None

    def recall(self, card, at):
        return self._fsrs.get_card_retrievability(Card.from_json(card), at) if card else 0

    def stability(self, card):
        return Card.from_json(card).stability or 0
