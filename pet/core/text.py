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


# Control characters (C0 but newline and tab, DEL, C1). Without ESC and CSI no terminal sequence can start.
CONTROL = re.compile(r"[\x00-\x08\x0b-\x1f\x7f-\x9f]")


def printable(text):
    """Text from outside (a model, the word library, the keyboard) made safe to print: control characters go,
    so it cannot move the cursor, restyle the terminal or retitle its window."""
    return CONTROL.sub("", text)
