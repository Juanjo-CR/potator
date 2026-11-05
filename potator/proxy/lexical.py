"""BM25 over the stored pieces (`search.method = "bm25"` and `"bm25_trigrams"`).

Terms: lowercase, accents stripped (NFKD), [a-z0-9]+ of length >= 2, minus a Spanish + English stopword list and
`search.extra_stopwords`; no stemming. Okapi BM25 with k1 = 1.5, b = 0.75, idf = ln(1 + (N - n + 0.5) / (n + 0.5)),
one document per piece, the query as the set of its unique terms. "bm25_trigrams" replaces every term by the
character trigrams of "#term#"."""

from __future__ import annotations

import math
import re
import unicodedata
from collections import Counter
from collections.abc import Callable

K1 = 1.5
B = 0.75

# Spanish + English
STOP_WORDS = """
a al algo algun alguna algunas alguno algunos ante antes como con contra cual cuando de del desde donde durante e el
ella ellas ello ellos en entre era eran es esa esas ese eso esos esta estaba estaban estan estar estas este esto
estos estoy fue fueron ha habia han has hasta hay he hace hacer la las le les lo los mas me mi mis mientras mismo
misma mucho muy nada ni no nos nosotros o os otra otras otro otros para pero poco por porque puede puedo que quien
se sea ser si sido sin sino sobre solo somos son soy su sus tambien tan tanto te ti tiene todo toda todos todas tu
tus un una uno unos unas va vamos vas ve ver vez voy y ya yo ahi aqui alli asi aun cada eres the an and or but if
then of to in on at by for with from as is are was were be been being it its this that these those he she they we
you i me my your his her their our not no do does did have has had will would can could should may might so than too
very just about into over out up down what which who whom when where why how all any each both few more most other
some such only own same
"""
STOP = frozenset(STOP_WORDS.split())  # Spanish + English


def char_trigrams(text: str, extra_stop: frozenset = frozenset()) -> list[str]:
    """Trigrams of every term padded as "#term#" ("ab" gives "#ab", "ab#"); repeats are kept for the term frequency."""
    out: list[str] = []
    for t in tokens(text, extra_stop):
        p = f"#{t}#"
        out.extend(p[i : i + 3] for i in range(len(p) - 2))
    return out


def fold(text: str) -> str:
    t = unicodedata.normalize("NFKD", text.lower())
    return "".join(c for c in t if not unicodedata.combining(c))


def tokens(text: str, extra_stop: frozenset = frozenset()) -> list[str]:
    return [w for w in re.findall(r"[a-z0-9]+", fold(text)) if len(w) >= 2 and w not in STOP and w not in extra_stop]


class BM25:
    def __init__(self, docs: list[str], terms: Callable[..., list[str]] | None = None, extra_stopwords=()):
        stop = frozenset(fold(w) for w in extra_stopwords)
        terms = terms or tokens
        self._terms = lambda text: terms(text, stop)
        self.docs = [Counter(self._terms(d)) for d in docs]
        self.len = [sum(c.values()) for c in self.docs]
        self.n = len(docs)
        self.avg = (sum(self.len) / self.n) if self.n else 1.0
        self.df = Counter(t for c in self.docs for t in c)

    def scores(self, query: str) -> tuple[list[float], list[str]]:
        """(score of every document, sorted unique query terms)."""
        q = set(self._terms(query))
        out = []
        for c, dl in zip(self.docs, self.len, strict=False):
            s = 0.0
            for t in q:
                tf = c.get(t, 0)
                if tf:
                    idf = math.log(1 + (self.n - self.df[t] + 0.5) / (self.df[t] + 0.5))
                    s += idf * tf * (K1 + 1) / (tf + K1 * (1 - B + B * dl / self.avg))
            out.append(s)
        return out, sorted(q)
