from ..core.rules import ERROR_KINDS, ErrorKind, Task
from ..core.text import same
from .runtime import Runner

CHECK_PROMPT = """You check one sentence spoken by an adult learner of English.
Only look for definite errors in: verb tense, subject-verb agreement, singular/plural, articles, verb form, prepositions.
Casual speech, fragments, fillers, contractions and style are fine: do not change them.
Ignore punctuation and capitalisation.
If there is no definite error, return the sentence unchanged with has_error false.
If there is one, fix it with the smallest possible change."""
CHECK_SCHEMA = {"type": "object", "additionalProperties": False, "required": ["has_error", "corrected"],
                "properties": {"has_error": {"type": "boolean"}, "corrected": {"type": "string"}}}

EXPLAIN_PROMPT = """A Chinese learner's English sentence was corrected.
reason_zh: in Simplified Chinese, at most 25 characters, say which grammar rule the change follows.
translation_zh: natural Simplified Chinese translation of the corrected sentence.
kind: the kind of mistake: tense, agreement (subject and verb), plural, article, verb_form (to, -ing or the base
form after a verb), preposition, word_choice, word_order, or other."""
EXPLAIN_INPUT = "Original: {original}\nCorrected: {corrected}"
EXPLAIN_SCHEMA = {"type": "object", "additionalProperties": False, "required": ["reason_zh", "translation_zh", "kind"],
                  "properties": {"reason_zh": {"type": "string"}, "translation_zh": {"type": "string"},
                                 "kind": {"enum": list(ERROR_KINDS)}}}


def check(run: Runner, sentence):
    a = run.ask(Task.CHECK, CHECK_PROMPT, sentence, CHECK_SCHEMA)
    return a["corrected"] if a["has_error"] and not same(a["corrected"], sentence) else None


def explain(run: Runner, original, corrected):
    a = run.ask(Task.EXPLAIN, EXPLAIN_PROMPT, EXPLAIN_INPUT.format(original=original, corrected=corrected), EXPLAIN_SCHEMA)
    return a["reason_zh"].strip(), a["translation_zh"].strip(), ErrorKind(a["kind"])  # the schema holds it to these
