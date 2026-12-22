import re
import unicodedata

from .rules import Language

NUMBERS = dict(zip("0 1 2 3 4 5 6 7 8 9 10".split(),
                   "zero one two three four five six seven eight nine ten".split(), strict=True))
SAME = {"ok": "okay", "mr": "mister", "mrs": "missus", "dr": "doctor", "gonna": "going to", "wanna": "want to"}


def words(text):
    t = unicodedata.normalize("NFKD", text.lower()).replace("’", "'")
    t = "".join(c for c in t if not unicodedata.combining(c))
    t = t.replace("won't", "will not").replace("can't", "can not").replace("cannot", "can not")
    t = re.sub(r"n't\b", " not", t)
    t = re.sub(r"'re\b", " are", t)
    t = re.sub(r"'ll\b", " will", t)
    t = re.sub(r"'ve\b", " have", t)
    t = re.sub(r"\bi'm\b", "i am", t)
    t = re.sub(r"\b(it|that|he|she|there|what|where|who|here)'s\b", r"\1 is", t)
    out = []
    for w in re.findall(r"[^\W_]+(?:'[^\W_]+)?", t):
        out += SAME.get(w, NUMBERS.get(w, w)).split()
    return out


def same(a, b):
    return words(a) == words(b)


def contains(text, part):
    t, p = words(text), words(part)
    return bool(p) and any(t[i:i + len(p)] == p for i in range(len(t) - len(p) + 1))


CHINESE = re.compile(r"[\u3400-\u4dbf\u4e00-\u9fff]")
LATIN = re.compile(r"[A-Za-z]")
POSSESSIVE = re.compile(r"'s?$")
LETTERS_PER_CHARACTER = 3  # a Chinese character says about as much as this many English letters
TITLE_MOST = 60  # characters
# Text copied from web pages often breaks paragraphs with single newlines; a block this long is split at them,
# while a short one is joined, being lines wrapped at a fixed width.
LONG_BLOCK = 1500  # characters


def language(text):
    chinese = len(CHINESE.findall(text))
    return Language.CHINESE if chinese and chinese * LETTERS_PER_CHARACTER >= len(LATIN.findall(text)) \
        else Language.ENGLISH


def base_word(text):
    """A word as it stands in a text, ready to look up: lower case, without the marks around it or a possessive."""
    return POSSESSIVE.sub("", text.replace("\u2019", "'").strip().strip(".,;:!?\"()[]").lower())


def split_article(text, *, title_only: bool | None = None):
    text = printable(text.replace("\r\n", "\n").replace("\r", "\n")).strip()
    lang = language(text)
    joiner = "" if lang == Language.CHINESE else " "
    blocks = [[line.strip() for line in block.splitlines() if line.strip()] for block in re.split(r"\n\s*\n", text)]
    blocks = [b for block in blocks if block
              for b in ([[line] for line in block] if len(joiner.join(block)) > LONG_BLOCK else [block])]
    if not blocks:
        return None
    paragraphs = [joiner.join(b) for b in blocks]
    # A short opening sentence can supply the title without disappearing from the translated body.
    sentence = re.search(r"""[.!?\u3002\uff01\uff1f\u2026]["')\]\u2019\u201d\u300d\u300f\uff09]*$""", paragraphs[0])
    if title_only is None:
        title_only = len(blocks[0]) == 1 and len(paragraphs[0]) <= TITLE_MOST and not sentence
    if len(blocks) > 1 and title_only:
        return paragraphs[0], lang, paragraphs[1:]
    title = paragraphs[0] if len(paragraphs[0]) <= TITLE_MOST else paragraphs[0][:TITLE_MOST].rstrip() + "…"
    return title, lang, paragraphs


# Without ESC and CSI no terminal sequence can start, so outside text (a model, the library, the keyboard)
# cannot move the cursor, restyle the terminal or retitle its window.
CONTROL = re.compile(r"[\x00-\x08\x0b-\x1f\x7f-\x9f]")


def printable(text):
    return CONTROL.sub("", text)
