"""The page a fact came from, as paragraphs he can read inside the editor.

One request for one address the story itself names. It sends nothing of his, never opens LinkedIn and never an
address on his own network. A page that cannot be read gives a reason, never an empty or invented text.
"""
from __future__ import annotations

import datetime as dt
import html as entities
import ipaddress
import json
import re
import shutil
import socket
import subprocess
import time
import urllib.error
import urllib.request
from html.parser import HTMLParser
from urllib.parse import urlparse

AGENT = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) "
         "Chrome/143.0.0.0 Safari/537.36")
SECONDS = 12
BYTES = 4_000_000
KEEP = 700  # blocks of one page
NEVER = re.compile(r"(^|\.)(linkedin\.com|lnkd\.in)$", re.I)
SKIP = {"script", "style", "noscript", "template", "svg", "nav", "form", "button", "select", "iframe", "figure", "dialog"}
VOID = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "source", "track", "wbr"}
PLAIN = {"p": "p", "li": "li", "blockquote": "p", "dd": "p", "h1": "h", "h2": "h", "h3": "h", "h4": "h", "h5": "h", "dt": "h"}
NOISE = re.compile(r"\b(cookie|consent|newsletter|subscribe|share|social|related|recommend|promo|advert|sidebar|"
                   r"breadcrumb|footer|comments?|paywall|menu|popup|modal|banner)\b", re.I)


class Closed(Exception):
    """The page could not be read. The message is shown to him as it is."""


def normal(text: str) -> str:
    """Words as they are compared: one spelling of quotes, dashes and spaces."""
    text = re.sub(r"[\u2018\u2019\u201b\u2032]", "'", str(text or ""))
    text = re.sub(r"[\u201c\u201d\u201e\u00ab\u00bb]", '"', text)
    text = re.sub(r"[\u2010-\u2015]", "-", text)
    return " ".join(text.split()).casefold()


def check(url: str) -> str:
    """The address itself, or a plain reason not to open it."""
    parts = urlparse(url)
    host = parts.hostname or ""
    if parts.scheme not in ("http", "https") or not host or parts.username:
        raise Closed("This source has no web address.")
    if NEVER.search(host):
        raise Closed("This source is on LinkedIn. Claude does not open LinkedIn. You can open it yourself.")
    try:
        found = {info[4][0] for info in socket.getaddrinfo(host, None)}
    except OSError:
        raise Closed("The site could not be reached.") from None
    for one in found:
        if not ipaddress.ip_address(str(one).split("%")[0]).is_global:
            raise Closed("This address is not a public web page.")
    return url


class _Follow(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        check(newurl)  # a redirect may not lead where the first address may not go
        return super().redirect_request(req, fp, code, msg, headers, newurl)


SLOW = "This page took too long to open."
MISSING = "This page does not exist any more. Check the link."
SHUT = "The site did not let Claude read this page."


def _open(url: str) -> tuple[bytes, str]:
    ask = urllib.request.Request(url, headers={"User-Agent": AGENT, "Accept": "text/html,application/xhtml+xml",
                                               "Accept-Language": "en;q=0.9,fr;q=0.8,de;q=0.7"})
    end = time.monotonic() + SECONDS  # for the whole page: a site may also send a little every second, for ever
    with urllib.request.build_opener(_Follow()).open(ask, timeout=SECONDS) as answer:
        body = b""
        while part := answer.read1(65536):
            body += part
            if len(body) >= BYTES:
                break
            if time.monotonic() > end:
                raise Closed(SLOW)
        return body, answer.headers.get("Content-Type", "")


def _curl(url: str) -> tuple[bytes, str]:
    """Some sites refuse Python and answer curl, which Windows and macOS both carry. No redirect is followed here."""
    tool = shutil.which("curl")
    if not tool:
        raise Closed(SHUT)
    run = subprocess.run([tool, "-sS", "--compressed", "--max-time", str(SECONDS), "--max-filesize", str(BYTES), "-A", AGENT,
                          "-w", "\n%{http_code} %{content_type}", "--", url], capture_output=True, timeout=SECONDS + 3, check=False)
    body, _, tail = run.stdout.rpartition(b"\n")
    code, _, kind = tail.decode("ascii", "replace").partition(" ")
    if run.returncode or code != "200":
        raise Closed(SLOW if run.returncode == 28 else MISSING if code in ("404", "410") else SHUT)
    return body, kind


def fetch(url: str) -> dict:
    """One page as {title, site, by, date, url, blocks}."""
    check(url)
    try:
        body, kind = _open(url)
    except Closed:
        raise
    except (urllib.error.URLError, OSError, ValueError):
        try:
            body, kind = _curl(url)
        except (OSError, subprocess.SubprocessError):
            raise Closed(SHUT) from None
    if kind and not re.search(r"html|text/plain|xml", kind, re.I):
        raise Closed("This source is a file, not a web page. Open the original to read it.")
    charset = re.search(rb"charset=[\"']?([\w-]+)", kind.encode() + b" " + body[:3000], re.I)
    try:
        text = body.decode(charset[1].decode() if charset else "utf-8")
    except (LookupError, UnicodeDecodeError):
        text = body.decode("cp1252", "replace")  # what browsers do with an old page that does not say
    page = read_html(text)
    if sum(len(b["x"]) for b in page["blocks"]) < 700:
        raise Closed("The site showed Claude an empty page, or one that needs a login.")
    if sum(len(b["x"]) for b in page["blocks"]) < 3000 and LOGIN.search(" ".join([page["title"], *(b["x"][:80] for b in page["blocks"][:6])])):
        raise Closed("This page needs a login.")
    page["url"] = url
    page["site"] = page["site"] or re.sub(r"^www\.", "", urlparse(url).hostname or "")
    return page


class _Reader(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.path: list[tuple[str, bool]] = []  # (tag, whether its content is left out)
        self.blocks: list[dict] = []
        self.meta: dict[str, str] = {}
        self.title = ""
        self.text = ""
        self.kind = "p"
        self.top = False  # inside the first heading of the page
        self.bold = 0
        self.strong = ""
        self.main = 0
        self.pre = 0
        self.row: list[str] | None = None  # the cells of a table row so far
        self.data: list[str] = []  # what a site states as data beside the page: its text, its date, its author
        self.times: list[tuple[int, str]] = []  # (blocks before it, the date of a <time>)

    def hidden(self) -> bool:
        return any(out for _, out in self.path)

    def end(self) -> None:
        parts = re.split(r"\n[ \t]*\n", self.text) if self.pre else [self.text]
        strong = " ".join(self.strong.split())
        for said in filter(None, (" ".join(x.split()) for x in parts)):
            self.blocks.append({"t": self.kind, "x": said, "main": self.main > 0, "strong": bool(strong) and strong == said, "h1": self.top})
        self.text = self.strong = ""

    def cell(self) -> None:
        said = " ".join(self.text.split())
        if self.row is not None and said:
            self.row.append(said)
        self.text = self.strong = ""

    def handle_starttag(self, tag, attrs):
        a = {k: v or "" for k, v in attrs}
        if tag == "meta":
            key = (a.get("property") or a.get("name") or a.get("itemprop") or "").lower()
            if key and a.get("content"):
                self.meta.setdefault(key, a["content"].strip())
        if tag == "time" and a.get("datetime"):
            self.times.append((len(self.blocks), a["datetime"]))
        if tag == "br":
            self.text += " "
        if tag in VOID:
            return
        role = a.get("class", "") + " " + a.get("id", "") + " " + a.get("role", "")
        out = tag in SKIP or a.get("aria-hidden") == "true" or tag in ("aside", "footer", "header") and not self.main or (
            tag in ("div", "section", "ul") and bool(NOISE.search(role.replace("-", " ").replace("_", " "))) and len(role) < 160)
        if tag == "tr" and not self.hidden():
            self.end()
            self.row = []
        elif self.row is None and (tag in PLAIN or tag in ("div", "section", "article", "ul", "ol")):
            if not self.hidden():
                self.end()
            self.kind, self.top = PLAIN.get(tag, "p"), tag == "h1"
        if tag in ("article", "main"):
            self.main += 1
        if tag == "pre":
            self.end()
            self.pre += 1
        if tag == "script" and "ld+json" in a.get("type", ""):
            self.data.append("")
        if tag in ("b", "strong"):
            self.bold += 1
        self.path.append((tag, out))

    def handle_endtag(self, tag):
        if tag in VOID or tag not in [t for t, _ in self.path]:
            return
        if self.row is not None:
            if tag in ("td", "th"):
                self.cell()
            elif tag == "tr":
                self.cell()
                if self.row:
                    self.blocks.append({"t": "row", "x": " · ".join(self.row), "cells": self.row, "main": self.main > 0, "strong": False})
                self.row = None
        elif (tag in PLAIN or tag in ("div", "section", "article", "ul", "ol")) and not self.hidden():
            self.end()
            self.kind, self.top = "p", False
        while self.path:
            last, _ = self.path.pop()
            if last in ("article", "main"):
                self.main -= 1
            if last in ("b", "strong"):
                self.bold -= 1
            if last == "pre":
                self.end()
                self.pre -= 1
            if last == tag:
                break

    def handle_data(self, data):
        if self.path and self.path[-1][0] == "title" and not self.title:
            self.title = " ".join(data.split())
        elif self.path and self.path[-1][0] == "script" and self.data:
            self.data[-1] += data
        elif not self.hidden() and not any(t in ("head", "title") for t, _ in self.path):
            self.text += data
            if self.bold:
                self.strong += data


LOGIN = re.compile(r"\b(sign in|log in|login|anmelden|se connecter|connexion)\b", re.I)
WHO = r"[A-ZÀ-Þ][\w.'’-]*(?: (?:[A-ZÀ-Þ][\w.'’-]*|de|von|van|der|la|le)){0,4}"
ROLE = (r"operator|chief|officer|president|chair|ceo|cfo|coo|cto|analyst|director|head|partner|vp|manager|moderator|"
        r"host|editor|founder|research|securities|capital|bank|investor|relations")


def _somebody(name: str, blocks: list[dict]) -> bool:
    """A label of the site is no speaker. Two words that nobody uses in a sentence are one only when they look like a name."""
    if re.match(r"(view|read|see|related|featured|show|load|learn|more|all|latest|top|key|next|previous|about|contact|note|source|disclaimer|update|photo|image)\b", name, re.I):
        return False
    rx = re.compile(rf"\b{re.escape(name.split()[-1])}\b")
    return " " in name or any(len(b["x"]) > 60 and rx.search(b["x"], len(name) + 1) for b in blocks)


def speakers(blocks: list[dict]) -> list[dict]:
    """A transcript keeps who is talking: a line that is only a name belongs to what follows it."""
    inline: dict[str, int] = {}
    for b in blocks:
        if m := re.match(rf"^({WHO}): \S", b["x"]):
            inline[m[1]] = inline.get(m[1], 0) + 1
    inline = {name: n for name, n in inline.items() if _somebody(name, blocks)}
    names: dict[str, int] = {}
    for b in blocks:
        if re.fullmatch(WHO, b["x"]) and " " in b["x"] and _somebody(b["x"], blocks):
            names[b["x"]] = names.get(b["x"], 0) + 1
    out, who, role = [], "", ""
    for b in blocks:
        name = re.fullmatch(rf"({WHO})(?:\s*(?:--|[-–—:,(])\s*(.{{0,80}}?)\)?)?:?", b["x"]) if len(b["x"]) < 110 else None
        spoken = re.match(rf"^({WHO}): (.+)$", b["x"], re.S)
        if spoken and inline.get(spoken[1], 0) > 1:
            who, role = spoken[1], ""
            out.append({**b, "t": "say", "x": spoken[2], "who": who, "role": role})
        elif name and (name[1] == "Operator" or names.get(b["x"], 0) > 1 or name[2] and re.search(ROLE, name[2], re.I)) and not b["x"].endswith("."):
            who, role = name[1], (name[2] or "").strip(" :")
        elif who and b["t"] == "h":
            who = role = ""
            out.append(b)
        elif who:
            out.append({**b, "t": "say", "who": who, "role": role})
        else:
            out.append(b)
    turns = [b["who"] for b in out if b["t"] == "say"]
    # Two people who both speak, or an operator who opens the line. One name in a news story is no transcript.
    talk = "Operator" in turns or len({w for w in turns if turns.count(w) > 1}) > 1
    return out if len(turns) > 5 and talk else blocks


def _stated(data: list[str], title: str) -> dict[str, str]:
    """The article as the site states it as data: {text, date, by}. Of several, the one with this title."""
    found: list[dict] = []

    def walk(x: object) -> None:
        if isinstance(x, dict):
            if isinstance(x.get("articleBody"), str) or x.get("datePublished") and (x.get("headline") or x.get("author")):
                found.append(x)
            for v in x.values():
                walk(v)
        elif isinstance(x, list):
            for v in x:
                walk(v)

    for raw in data:
        try:
            walk(json.loads(raw, strict=False))
        except ValueError:
            continue
    if not found:
        return {"text": "", "date": "", "by": ""}
    best = max(found, key=lambda x: (_alike(entities.unescape(str(x.get("headline") or x.get("name") or "")), title), len(str(x.get("articleBody") or ""))))
    people = best.get("author")
    people = people if isinstance(people, list) else [people]
    names = [str(a.get("name") if isinstance(a, dict) else a or "").strip() for a in people if a]
    first, last = str(best.get("datePublished") or ""), str(best.get("dateModified") or "")
    old = first[:4].isdigit() and last[:4].isdigit() and int(last[:4]) - int(first[:4]) > 1  # an encyclopedia: the day it was begun says nothing
    return {"text": max((str(x.get("articleBody") or "") for x in found), key=len), "date": "" if old else first,
            "by": ", ".join(n for n in names if n and not re.match(r"https?:", n))[:80]}


def _alike(a: str, b: str, much: float = .6) -> bool:
    """Two forms of one title."""
    x, y = set(re.findall(r"\w{3,}", normal(a))), set(re.findall(r"\w{3,}", normal(b)))
    return bool(x and y) and len(x & y) >= much * min(len(x), len(y)) and len(x & y) > 1


LEFTOVER = re.compile(r"(go back|back|menu|\d+ min(ute)?s?\.?( read)?|share|print|listen|(reg )?ad|advertisement|anzeige|werbung|publicité|recommended for you|"
                      r"mehr zum thema|read more|interview|©.*|all rights reserved.*|listen print view|more context|loading stories|video|podcast|news|"
                      r"facebook|linkedin|youtube|rss|spotify|instagram|twitter|x|whatsapp|contenu partenaire|voir le webcast|à voir aussi.*|continue after ad|videos by .{2,20}|la rédaction)", re.I)
BOX = re.compile(r"(more context|mehr zum thema|recommended for you|recommended reading|à voir aussi.*)", re.I)  # the headings right after it are links
MORE = re.compile(r"(you (might|may) also like|related( (articles?|stories|posts|content|topics|links|reading))?|more (from|on|stories|news|in) .{0,40}|more like this|read next|up next|keep reading|"
                  r"latest( (news|stories|articles))?|most (read|popular)|trending|recommended|editor'?s picks|what to read next|see also|view all|"
                  r"(auch|ebenfalls) interessant.*|das könnte sie auch interessieren|lesen sie auch.*|mehr (von|aus|zum) .{0,40}|weitere (artikel|beiträge|nachrichten|themen|news).*|aktuelle (artikel|news).*|"
                  r"meistgelesen.*|(à|a) lire (aussi|également).*|sur le même (sujet|thème).*|articles? (liés|similaires|connexes).*|les plus lus|dernières actualités)\W*", re.I)
FOOT = re.compile(r"\b(about us|contact us|terms of (service|use)|privacy policy|advertise with|impressum|datenschutz|mentions légales)\b", re.I)
MONTHS = "January February March April May June July August September October November December".split()
MONTH = "|".join(f"{m[:3]}(?:{m[3:]})?" if m[3:] else m for m in MONTHS)
ANY_MONTH = MONTH + r"|Jän|Jan\w*|Feb\w*|Mär\w*|Mai|Juni|Juli|Okt\w*|Dez\w*|janv\w*|févr\w*|mars|avr\w*|mai|juin|juil\w*|août|sept\w*|oct\w*|nov\w*|déc\w*"
DATED = re.compile(rf"(?:.{{0,30}}?\b|\w{{0,20}})(?:\d{{1,2}}\.? (?:{ANY_MONTH})\.? 20\d\d|(?:{ANY_MONTH})\.? \d{{1,2}},? 20\d\d|\d{{1,2}}\.\d{{1,2}}\.20\d\d)(?:.{{0,40}})", re.I)
LONG = 140


def _spoken_date(blocks: list[dict]) -> str:
    """"Published November 20, 2026" near the top, where the page states no date as data."""
    for b in blocks[:8]:
        if len(b["x"]) < 60:
            m = re.search(rf"\b({MONTH})\.? (\d{{1,2}}),? (20\d\d)\b", b["x"])
            n = re.search(rf"\b(\d{{1,2}}) ({MONTH})\.? (20\d\d)\b", b["x"])
            if m or n:
                number, month, year = (m[2], m[1], m[3]) if m else (n[1], n[2], n[3])  # type: ignore[index]
                return f"{int(number)} {next(x for x in MONTHS if x.startswith(month[:3]))} {year}"
    return ""


def _first(blocks: list[dict], title: str) -> int:
    """Where the article begins: after the heading that carries its title. Above it stand the menus."""
    for wanted in ("h1", "h"):
        for n, b in enumerate(blocks):
            if b["t"] == "h" and (wanted == "h" or b.get("h1")) and _alike(b["x"], title, .35 if wanted == "h1" else .6) and sum(len(x["x"]) for x in blocks[n:] if len(x["x"]) > LONG) > 600:
                return n + 1
    return 0


def _last(blocks: list[dict], by: str) -> int:
    """Where the article ends: before the first run of other headlines, dates and labels."""
    def after(n: int) -> int:  # the place behind the last real paragraph before n, with a list that belongs to it
        k = max((i for i in range(n) if len(blocks[i]["x"]) > LONG or blocks[i]["t"] in ("say", "row")), default=n - 1) + 1
        while k < n and blocks[k]["t"] == "li":
            k += 1
        return k

    end = len(blocks)
    size, whole = 0, sum(len(b["x"]) for b in blocks)
    for n, b in enumerate(blocks):
        name = re.sub(r"^(by|von|par|written by|about) ", "", b["x"], flags=re.I)
        if n > 3 and (size > 600 and MORE.fullmatch(b["x"]) or size > .5 * whole and len(b["x"]) < 80 and (
                by and name in by or name != b["x"] and re.fullmatch(WHO, name) or FOOT.search(b["x"]))):  # who wrote it, or the foot of the site
            end = n
            break
        size += len(b["x"])
    dates = [n for n in range(6, end) if len(blocks[n]["x"]) < 60 and blocks[n]["t"] in ("p", "h") and DATED.fullmatch(blocks[n]["x"])]
    for a, b in zip(dates, dates[1:]):
        if b - a < 12:
            end = after(a)
            break
    tail = after(end)
    if end - tail > 4:
        end = tail + (len(blocks[tail]["x"]) > 60)
    while end > 3 and blocks[end - 1]["t"] in ("p", "h") and len(blocks[end - 1]["x"]) < 100 and not re.search(r"[.!?:…\"”»)]$", blocks[end - 1]["x"]):
        end -= 1  # labels and headings with nothing under them
    return end


def _boxes(blocks: list[dict]) -> list[dict]:
    """Three headings in a row with nothing under them are links to other articles."""
    out: list[dict] = []
    n = 0
    while n < len(blocks):
        k = n
        while k < len(blocks) and blocks[k]["t"] == "h":
            k += 1
        if k - n < 3 or n < 2:
            out += blocks[n:max(k, n + 1)]
        elif k < len(blocks) and k - n < 4 and len(blocks[k - 1]["x"]) < 60:  # the last one may head the text below
            out.append(blocks[k - 1])
        n = max(k, n + 1)
    return out


def read_html(text: str) -> dict:
    reader = _Reader()
    reader.feed(text)
    reader.close()
    reader.end()
    blocks = reader.blocks
    m = reader.meta
    title = entities.unescape(m.get("og:title") or m.get("twitter:title") or reader.title)
    start = 0
    if sum(len(b["x"]) for b in blocks if b["main"]) > 600:
        start = next(n for n, b in enumerate(blocks) if b["main"])
        blocks = [b for b in blocks if b["main"]]
    kept: list[dict] = []
    seen: set[str] = set()
    boxed = False
    for b in blocks:
        key = normal(b["x"])
        boxed = bool(BOX.fullmatch(b["x"])) or boxed and b["t"] == "h"
        if boxed or key in seen and len(key) > 30 or len(key) < 2 or LEFTOVER.fullmatch(b["x"]):
            continue
        seen.add(key)
        if len(b["x"]) > 1600:  # a page without paragraphs: a few sentences at a time
            part = ""
            for sentence in re.split(r"(?<=[.!?]) +(?=[A-Z\"“])", b["x"]):
                if part and len(part) + len(sentence) > 600:
                    kept.append({**b, "x": part})
                    part = ""
                part = (part + " " + sentence).strip()
            kept.append({**b, "x": part})
            continue
        if b["strong"] and b["t"] == "p" and len(b["x"]) < 110 and not b["x"].endswith((".", "?", "!")):
            b = {**b, "t": "h"}
        kept.append(b)
    stated = _stated(reader.data, title)
    dated = _spoken_date(kept)
    if not dated and (near := next((d for n, d in reader.times if n - start < 8), "")):
        dated = day(near)
    if sum(len(b["x"]) for b in kept) < 700 < len(stated["text"]):
        kept = [{"t": "p", "x": " ".join(x.split())} for x in re.split(r"\n\s*\n|\r\n", entities.unescape(stated["text"])) if x.strip()]
    if begin := _first(kept, title):
        dated = _spoken_date(kept[max(0, begin - 3):]) or dated
        kept = kept[begin:]
    first = next((n for n, b in enumerate(kept[:8]) if len(b["x"]) > 60), 0)  # date and byline lines above the text
    again = [b["x"] for b in kept]  # a short line that comes back is the name of who speaks
    kept = [b for n, b in enumerate(kept) if b["t"] == "h" or b.get("strong") and b["x"].endswith("?") or n == first - 1 and again.count(b["x"]) > 1 or n >= first and not (
        n < 9 and b["t"] == "p" and len(b["x"]) < 60 and not b["x"].endswith((".", "?", "!", ":", '"', "”", "“")) and again.count(b["x"]) == 1)]
    named = re.sub(r"^https?://\S+$", "", m.get("author", "")) or stated["by"]
    site = entities.unescape(m.get("og:site_name", ""))[:60]
    if normal(named) in normal(site + " " + title) or site and normal(site) in normal(named) or "wiki" in named.casefold():  # the site itself is no author
        named = ""
    kept = kept[:_last(kept, named)]
    kept = speakers([{k: b[k] for k in ("t", "x", "cells", "strong") if b.get(k)} for b in _boxes(kept)])
    if len(kept) > 1 and kept[0]["t"] == "h" and normal(kept[0]["x"]) in normal(title):
        kept = kept[1:]
    given = [m.get("article:published_time"), m.get("datepublished"), stated["date"], m.get("date")]
    return {"title": title[:200], "site": site, "by": named[:80],
            "date": next((d for v in given if v and (d := day(v) or _spoken_date([{"x": v}]))), "") or dated,
            "url": "", "blocks": kept[:KEEP], "more": len(kept) > KEEP}


def day(value: str) -> str:
    """2026-11-02T10:00Z as "2 November 2026". Anything unclear is left out."""
    m = re.match(r"(\d{4})-(\d{2})-(\d{2})", value)
    try:
        d = dt.date(int(m[1]), int(m[2]), int(m[3])) if m else None
    except ValueError:
        d = None
    return f"{d.day} {d:%B %Y}" if d else ""


LINK = re.compile(r"\[([^\]]+)\]\((https?://[^)\s]+)\)")


def plain(text: str) -> str:
    """Markdown as he would read it."""
    text = re.sub(r"\\([.\-*_#>\[\]()!+])", r"\1", LINK.sub(r"\1", text))
    return " ".join(re.sub(r"(\*\*|__|`)", "", text).split())


def read_markdown(text: str) -> list[dict]:
    """His own files: headings, paragraphs, bullets and table rows, in order. `line` is the row in the file."""
    out: list[dict] = []
    para: list[str] = []
    fenced = False
    start = 0

    def end() -> None:
        if para:
            raw = " ".join(para)
            out.append({"t": "p", "x": plain(raw), "raw": raw, "line": start})
            para.clear()

    lines = re.sub(r"\A---\n.*?\n---\n", lambda m: "\n" * m[0].count("\n"), text, flags=re.S).splitlines()
    for n, line in enumerate(lines, 1):
        s = re.sub(r"^(?:>\s?)+", "", line.strip()).strip()  # a quoted passage reads like any other
        if s.startswith("```"):
            end()
            fenced = not fenced
            continue
        if fenced:
            continue
        if not s or re.fullmatch(r"[|:\s-]+", s):
            end()
        elif m := re.match(r"#{1,6} (.+)", s):
            end()
            out.append({"t": "h", "x": plain(m[1]), "raw": s, "line": n})
        elif s.startswith("|"):
            end()
            cells = [plain(c) for c in s.strip("|").split("|")]
            out.append({"t": "row", "x": " · ".join(c for c in cells if c), "cells": cells, "raw": s, "line": n})
        elif m := re.match(r"(?:[-*•↳]|\d+\\?[.)]) (.+)", s):
            end()
            out.append({"t": "li", "x": plain(m[1]), "raw": m[1], "line": n})
        else:
            if not para:
                start = n
            para.append(s)
    end()
    return [b for b in out if b["x"]]


def radar_page(text: str, name: str, token: str) -> str:
    """The whole Radar as a page he can read, with every article one click away."""
    def said(raw: str) -> str:
        out, at = "", 0
        for m in re.finditer(r"\[([^\]]+)\]\((https?://[^\s)]+)\)|https?://[^\s)>\]\"|]+", raw):
            url = m[2] or m[0].rstrip(".,;")
            out += entities.escape(plain(raw[at:m.start()])) + " " * raw[at:m.start()].endswith(" ")
            out += f'<a target="_blank" rel="noopener noreferrer" href="{entities.escape(url)}">{entities.escape(plain(m[1]) if m[1] else urlparse(url).hostname or url)}</a>'
            at = m.end() - (len(m[0]) - len(url) if not m[2] else 0)
        return out + " " * raw[at:at + 1].isspace() + entities.escape(plain(raw[at:]))

    body, rows = "", False
    for b in read_markdown(text):
        if b["t"] == "li" and not rows:
            body += "<ul>"
        elif b["t"] != "li" and rows:
            body += "</ul>"
        rows = b["t"] == "li"
        body += f"<h2>{entities.escape(b['x'])}</h2>" if b["t"] == "h" else f"<li>{said(b['raw'])}</li>" if rows else f"<p>{said(b['raw'].strip('|').replace('|', ' · ') if b['t'] == 'row' else b['raw'])}</p>"
    return (f'<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><meta name="referrer" content="no-referrer"><title>Your Radar</title>'
            f'<link rel="stylesheet" href="/assets/vendor/fonts.css?t={token}"><link rel="stylesheet" href="/assets/reading.css?t={token}"><link rel="stylesheet" href="/assets/together.css?t={token}"></head>'
            f'<body><main class="radar-page"><h1>Your Radar</h1><p class="fine">{entities.escape(name)}</p>{body}{"</ul>" if rows else ""}</main></body></html>')


def terms(text: str) -> set[str]:
    return {w.rstrip(".").rstrip("s") for w in re.findall(r"[a-zà-ÿ0-9$€%.]{3,}", normal(text)) if w.rstrip(".") not in
            {"the", "and", "for", "that", "with", "this", "from", "are", "was", "you", "your", "his", "not", "but", "have"}}


def closest(blocks: list[dict], text: str, budget: int) -> list[int]:
    """The blocks that speak about this text, with their neighbours, in order, up to `budget` characters."""
    want = terms(text)
    rank = sorted(range(len(blocks)), key=lambda n: (-len(want & terms(blocks[n]["x"])), n))
    chosen: set[int] = set()
    size = 0
    for n in rank:
        if not want & terms(blocks[n]["x"]):
            break
        for near in (n, n - 1, n + 1):
            if 0 <= near < len(blocks) and near not in chosen:
                size += len(blocks[near]["x"])
                if size > budget:
                    return sorted(chosen)
                chosen.add(near)
    return sorted(chosen)


def share_out(blocks: list[dict], days: dict[str, str]) -> dict[int, str]:
    """Which day each paragraph belongs to: the one whose story speaks about it most, where a word that few of the stories use counts more.
    Every day comes to the same answer by itself, so two posts written at the same moment never reach for the same fact.
    A moment of his life is for his Sunday, unless a story of another day tells it."""
    want = {d: terms(t) for d, t in sorted(days.items())}
    weight = {w: 1 / sum(w in have for have in want.values()) for w in set().union(*want.values())} if want else {}
    out, under = {}, ""
    sunday = next((d for d in want if dt.date.fromisoformat(d).weekday() == 6), "")
    for n, b in enumerate(blocks):
        under = b["x"] if b.get("t") == "h" else under
        if not want or b.get("shut") or b.get("t") == "h" or not b["x"]:
            continue
        words = terms(b["x"])
        near = {d: round(sum(weight[w] for w in words & have), 6) for d, have in want.items()}
        tied = [d for d in near if near[d] == max(near.values())]
        if sunday and "turning points" in under.lower() and max(len(words & want[d]) for d in tied) < 5:
            tied = [sunday]
        out[n] = tied[n % len(tied)]
    return out


def locate(blocks: list[dict], quote: str, near: int | None = None) -> int | None:
    """Where these words stand on the page, or None. A quote that is not there word for word is not found."""
    want = normal(quote)
    if len(want) < 4:
        return None
    order = list(range(len(blocks)))
    if near is not None:
        order.sort(key=lambda n: abs(n - near))
    return next((n for n in order if want in normal(blocks[n]["x"])), None)
