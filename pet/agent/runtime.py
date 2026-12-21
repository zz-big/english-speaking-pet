import json
import time
from collections.abc import Callable, Iterator

from ..core.model import ModelCall, CallOutcome
from ..core.ports import CallLog, MalformedAnswer, ModelError, Models, Truncated
from ..core.rules import Task

ATTEMPTS = 2  # a malformed or invalid answer is asked once more; an unreachable model is not
# The first answer is the model's most likely one; asked again the same way, it gives that answer again.
RETRY_TEMPERATURE = 0.5
# At most, for a task that asks for no other length
ANSWER_TOKENS = 200
REPLY_TOKENS = 90


class Runner:
    def __init__(self, models: Models, log: CallLog | None = None, model: Callable[[], str] = lambda: "",
                 clock=time.monotonic):
        self.models, self.calls, self.model, self.clock = models, log, model, clock

    def ensure(self):
        self.models.ensure()

    def ask(self, task: Task, system, user, schema, max_tokens=ANSWER_TOKENS,
            valid: Callable[[dict], bool] | None = None) -> dict:
        start, sent = self.clock(), len(system) + len(user)
        for attempt in range(1, ATTEMPTS + 1):
            try:
                answer = self.models.ask(system, user, schema, max_tokens, 0.0 if attempt == 1 else RETRY_TEMPERATURE)
            except MalformedAnswer:
                if attempt < ATTEMPTS:
                    continue
                self._log(task, CallOutcome.MALFORMED, start, attempt, sent=sent)
                raise
            except Truncated:
                self._log(task, CallOutcome.TRUNCATED, start, attempt, sent=sent)
                raise
            except ModelError:
                self._log(task, CallOutcome.FAILED, start, attempt, sent=sent)
                raise
            received = len(json.dumps(answer, ensure_ascii=False))
            if valid is None or valid(answer):
                self._log(task, CallOutcome.OK, start, attempt, sent=sent, received=received)
                return answer
            if attempt == ATTEMPTS:
                self._log(task, CallOutcome.INVALID, start, attempt, sent=sent, received=received)
                raise MalformedAnswer(f"{task}: the answer failed its check")

    def chat(self, task: Task, messages, max_tokens=REPLY_TOKENS) -> Iterator[str]:
        start, sent = self.clock(), sum(len(m["content"]) for m in messages)
        first, received = None, 0
        outcome = CallOutcome.STOPPED
        try:
            for piece in self.models.chat(messages, max_tokens):
                first = first if first is not None else self.clock()
                received += len(piece)
                yield piece
            outcome = CallOutcome.OK
        except Truncated:
            outcome = CallOutcome.TRUNCATED
            raise
        except ModelError:
            outcome = CallOutcome.FAILED
            raise
        finally:
            self._log(task, outcome, start, 1, first, sent, received)

    def _log(self, task, outcome, start, attempts, first=None, sent=0, received=0):
        if self.calls is None:
            return
        def ms(at):
            return round((at - start) * 1000)
        self.calls.log_call(ModelCall(task, self.model(), outcome, ms(self.clock()), attempts,
                                      None if first is None else ms(first), sent, received))
