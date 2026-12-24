"""Numbers as two people write them: 37% and "thirty-seven percent", 111,397 and 111.397, 18.1 billion and 18,119 in
a table of millions. `unbacked` answers one question: which numbers of a claim does the source not give?
"""
from __future__ import annotations

import re
from typing import NamedTuple

SCALES = {"k": 1e3, "tsd": 1e3, "thousand": 1e3, "tausend": 1e3, "mille": 1e3,
          "m": 1e6, "mn": 1e6, "mio": 1e6, "million": 1e6, "millions": 1e6, "millionen": 1e6,
          "b": 1e9, "bn": 1e9, "mrd": 1e9, "md": 1e9, "mds": 1e9, "billion": 1e9, "billions": 1e9, "milliard": 1e9, "milliards": 1e9,
          "milliarde": 1e9, "milliarden": 1e9, "tn": 1e12, "trillion": 1e12, "trillions": 1e12, "billionen": 1e12}
MONEY = {"$": "$", "us$": "$", "usd": "$", "€": "€", "eur": "€", "euro": "€", "euros": "€", "£": "£", "gbp": "£"}
_SCALE = "|".join(sorted(SCALES, key=len, reverse=True))
_MONEY = r"US\$|[$€£]|(?:USD|EUR|GBP|euros?)\b"
AMOUNT = re.compile(rf"(?<![\w/.,])(?:(?P<before>{_MONEY})\s?)?(?P<n>\d{{1,3}}(?:[ \u00a0\u202f'’]\d{{3}})+(?:[.,]\d+)?|\d+(?:[.,]\d+)*)(?:st|nd|rd|th)?"
                    rf"(?:[\s\u00a0\u202f-]?(?P<scale>{_SCALE})\b\.?)?(?:\s?(?P<after>{_MONEY}))?(?![\w/])", re.I)
UNIT = re.compile(rf"\bin\s+(?:US|USD|EUR|GBP|[$€£])?\s*(?P<a>{_SCALE})\b|[$€£(]\s?(?P<b>{_SCALE})\b", re.I)

_ONES = "zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen nineteen".split()
_TENS = "twenty thirty forty fifty sixty seventy eighty ninety".split()
_EINS = "null ein zwei drei vier fünf sechs sieben acht neun zehn elf zwölf dreizehn vierzehn fünfzehn sechzehn siebzehn achtzehn neunzehn".split()
_ZEHN = "zwanzig dreißig vierzig fünfzig sechzig siebzig achtzig neunzig".split()
_UN = "zéro un deux trois quatre cinq six sept huit neuf dix onze douze treize quatorze quinze seize dix-sept dix-huit dix-neuf".split()
_DIX = {2: "vingt", 3: "trente", 4: "quarante", 5: "cinquante", 6: "soixante", 7: "soixante", 8: "quatre-vingt", 9: "quatre-vingt"}
_WORDS = {*_ONES, *_TENS, *_ZEHN, *_UN, *_DIX.values(), *SCALES, "hundred", "hundert", "cent"}


class Amount(NamedTuple):
    said: str
    values: tuple[float, ...]  # "1.234" may be one thousand or one and a bit
    digits: int  # places after the decimal sign, for a rounded number
    scale: float  # 0 when no word such as million stands beside it
    money: str


def _values(n: str) -> list[tuple[tuple[float, ...], int]]:
    n = re.sub(r"[ \u00a0\u202f'’]", "", n)
    signs = re.findall(r"[.,]", n)
    parts = re.split(r"[.,]", n)
    if not signs:
        return [((float(n),), 0)]
    if len(set(signs)) > 1:
        whole = re.sub(r"[.,]", "", n[:n.rindex(signs[-1])])
        return [((float(f"{whole}.{parts[-1]}"),), len(parts[-1]))]
    if len(signs) > 1:
        if all(len(p) == 3 for p in parts[1:]):
            return [((float("".join(parts)),), 0)]
        return [((float(p),), 0) for p in parts]  # 31.12.2027: a date, each part for itself
    both = (float("".join(parts)), float(".".join(parts))) if len(parts[1]) == 3 and parts[0] != "0" else (float(".".join(parts)),)
    return [(both, 0 if len(both) > 1 else len(parts[1]))]


def amounts(text: str) -> list[Amount]:
    out = []
    for m in AMOUNT.finditer(text):
        money = MONEY.get((m["before"] or m["after"] or "").casefold(), "")
        out += [Amount(m[0].strip(), v, places, SCALES.get((m["scale"] or "").casefold(), 0), money) for v, places in _values(m["n"])]
    return out


def spelled(n: int) -> list[str]:
    """A whole number below a thousand in English, German and French words."""
    if n < 20:
        return [_ONES[n]] + ([_EINS[n], _UN[n]] if n > 1 else [])  # "ein" and "un" are also the article
    if n < 100:
        ten, one = divmod(n, 10)
        rest = n - ten * 10 if ten in (2, 3, 4, 5, 6, 8) else n - ten * 10 + 10
        return [_TENS[ten - 2] + (f"-{_ONES[one]}" if one else ""), (f"{_EINS[one]}und" if one else "") + _ZEHN[ten - 2],
                _DIX[ten] + ("" if not rest else ("-et-" if rest in (1, 11) and ten < 8 else "-") + _UN[rest])]
    hundred, rest = divmod(n, 100)
    if n > 999:
        return []
    return [f"{_ONES[hundred]}-hundred" + (f"-{spelled(rest)[0]}" if rest else "")]


def _in_words(a: Amount, text: str) -> bool:
    n = a.values[-1]
    if n != int(n) or a.digits:
        return False
    forms = "|".join(re.escape(w).replace(r"\-", r"[\s-]+(?:and\s+)?") for w in spelled(int(n)))
    same = "|".join(w for w, x in SCALES.items() if x == a.scale and len(w) > 2)
    for m in re.finditer(rf"\b(?:{forms})s?\b" + (rf"[\s-]+(?:{same})\b" if same else ""), text, re.I) if forms else ():
        before, after = re.search(r"([^\W\d_]+)[\s-]+(?:and\s+|et-)?$", text[:m.start()]), re.match(r"[\s-]+(?:and\s+|et-)?([^\W\d_]+)", text[m.end():])
        if not any(w and w[1].casefold() in _WORDS for w in (before, after)):  # "seven" inside "thirty-seven" is another number
            return True
    return False


def _same(a: Amount, b: Amount, units: set[float]) -> bool:
    """a is the claim, b the source."""
    if a.money and b.money and a.money != b.money:
        return False
    close = lambda x, y: abs(x - y) <= 1e-9 * max(1, abs(x))
    for x in a.values:
        for y in b.values:
            if close(x, y) and (a.scale == b.scale or not a.scale or not b.scale):
                return True
            for unit in ([b.scale] if b.scale else [1.0, *units]):  # the same amount in another unit, rounded as the claim is
                if a.scale and unit != a.scale and abs(x * a.scale - y * unit) <= .5001 * a.scale * 10 ** -a.digits:
                    return True
                if not a.scale and close(x, y * unit):
                    return True
    return False


def unbacked(claim: str, source: str, around: str = "") -> list[str]:
    """The numbers of a claim that its source does not give. `around` (table head, title, date) backs a year and names a unit."""
    have = amounts(source)
    units = {SCALES[(m["a"] or m["b"]).casefold()] for m in UNIT.finditer(source + " " + around)}
    years = {a.values[0] for a in amounts(around) if re.fullmatch(r"(19|20)\d\d", a.said)}
    return [a.said for a in amounts(re.sub(r"(?m)^\d+[.)] ", "", claim))
            if not any(_same(a, b, units) for b in have) and not _in_words(a, source) and not (a.values[0] in years and re.fullmatch(r"(19|20)\d\d", a.said))]
