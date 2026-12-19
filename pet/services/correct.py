"""Grammar checking."""
from ..core.text import same

SYSTEM = """You check one sentence spoken by an adult learner of English.
Only look for definite errors in: verb tense, subject-verb agreement, singular/plural, articles, verb form, prepositions.
Casual speech, fragments, fillers, contractions and style are fine: do not change them.
Ignore punctuation and capitalisation.
If there is no definite error, return the sentence unchanged with has_error false.
If there is one, fix it with the smallest possible change."""
SCHEMA = {"type": "object", "additionalProperties": False, "required": ["has_error", "corrected"],
          "properties": {"has_error": {"type": "boolean"}, "corrected": {"type": "string"}}}

EXPLAIN = """A Chinese learner's English sentence was corrected.
reason_zh: in Simplified Chinese, at most 25 characters, say which grammar rule the change follows.
translation_zh: natural Simplified Chinese translation of the corrected sentence."""
EXPLAIN_INPUT = "Original: {original}\nCorrected: {corrected}"
EXPLAIN_SCHEMA = {"type": "object", "additionalProperties": False, "required": ["reason_zh", "translation_zh"],
                  "properties": {"reason_zh": {"type": "string"}, "translation_zh": {"type": "string"}}}


def check(models, sentence):
    """Return the corrected sentence, or None if nothing needs changing."""
    a = models.ask(SYSTEM, sentence, SCHEMA)
    return a["corrected"] if a["has_error"] and not same(a["corrected"], sentence) else None


def explain(models, original, corrected):
    a = models.ask(EXPLAIN, EXPLAIN_INPUT.format(original=original, corrected=corrected), EXPLAIN_SCHEMA)
    return a["reason_zh"].strip(), a["translation_zh"].strip()
