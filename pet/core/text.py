"""Text normalisation used to compare spoken answers."""
import re
import unicodedata

NUMBERS = dict(zip("0 1 2 3 4 5 6 7 8 9 10".split(),
                   "zero one two three four five six seven eight nine ten".split(), strict=True))
SAME = {"ok": "okay", "mr": "mister", "mrs": "missus", "dr": "doctor", "gonna": "going to", "wanna": "want to"}


def words(text):
    """Normalise case, punctuation, small digits, and contractions ("it's" = "it is")."""
    t = unicodedata.normalize("NFKD", text.lower()).replace("’", "'")
    t = "".join(c for c in t if not unicodedata.combining(c))  # café = cafe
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
    """Whether the words of `part` occur in `text`, together and in order."""
    t, p = words(text), words(part)
    return bool(p) and any(t[i:i + len(p)] == p for i in range(len(t) - len(p) + 1))


CHINESE = re.compile(r"[\u3400-\u4dbf\u4e00-\u9fff]")
LATIN = re.compile(r"[A-Za-z]")
LETTERS_PER_CHARACTER = 3  # a Chinese character says about as much as this many English letters
TITLE_MOST = 60  # characters of a title taken from the text


def language(text):
    """zh when the text is mostly Chinese, else en."""
    chinese = len(CHINESE.findall(text))
    return "zh" if chinese and chinese * LETTERS_PER_CHARACTER >= len(LATIN.findall(text)) else "en"


def split_article(text):
    """Pasted text as (title, lang, paragraphs), or None when there is no text.

    Paragraphs are split at blank lines; the lines of one are joined (by a space in English). A first paragraph of
    one short line, with more after it, is the title; otherwise the title is the start of the first paragraph."""
    text = printable(text.replace("\r\n", "\n").replace("\r", "\n")).strip()
    lang = language(text)
    joiner = "" if lang == "zh" else " "
    blocks = [[line.strip() for line in block.splitlines() if line.strip()] for block in re.split(r"\n\s*\n", text)]
    blocks = [b for b in blocks if b]
    if not blocks:
        return None
    paragraphs = [joiner.join(b) for b in blocks]
    if len(blocks) > 1 and len(blocks[0]) == 1 and len(paragraphs[0]) <= TITLE_MOST:
        return paragraphs[0], lang, paragraphs[1:]
    title = paragraphs[0] if len(paragraphs[0]) <= TITLE_MOST else paragraphs[0][:TITLE_MOST].rstrip() + "…"
    return title, lang, paragraphs


# Control characters (C0 but newline and tab, DEL, C1). Without ESC and CSI no terminal sequence can start.
CONTROL = re.compile(r"[\x00-\x08\x0b-\x1f\x7f-\x9f]")


def printable(text):
    """Text from outside (a model, the word library, the keyboard) made safe to print: control characters go,
    so it cannot move the cursor, restyle the terminal or retitle its window."""
    return CONTROL.sub("", text)
