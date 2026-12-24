#!/usr/bin/env python3
"""His LinkedIn folder, as the board reads and writes it. No rules live here.

Writes only: <folder>/.linkedin-content/ (settings.json, board.log, server.json, active.json) and
<folder>/weeks/<monday>/board.json. Everything else in his folder is read, never written.
"""
from __future__ import annotations

import datetime as dt
import json
import os
import time
import re
from pathlib import Path

OURS = ".linkedin-content"
MONDAY = re.compile(r"\d{4}-\d{2}-\d{2}")
# His Radar writes digest_linkedin_radar_<date>-V1.docx; older ones are .md. Anything after the date is allowed.
RADAR = re.compile(r"digest_linkedin_radar_(\d{4}-\d{2}-\d{2})[^/\\]*\.(md|docx|txt)$", re.IGNORECASE)
REF_LINE = re.compile(r"^- `(?P<path>[^`]+)` · (?P<note>.*?)(?: · added \d{4}-\d{2}-\d{2})?\s*$")
PAGE_TYPES = {".html": "text/html; charset=utf-8", ".png": "image/png", ".jpg": "image/jpeg",
              ".jpeg": "image/jpeg", ".pdf": "application/pdf"}


class Unreadable(Exception):
    """A file of his that could not be read. The message names it, relative to his folder."""


def is_linkedin_folder(folder: Path) -> bool:
    return (folder / "LINKEDIN.md").is_file()


def our_dir(folder: Path) -> Path:
    d = folder / OURS
    d.mkdir(exist_ok=True)
    return d


def _check_monday(monday: str) -> str:
    if not MONDAY.fullmatch(monday):
        raise ValueError(f"not a week: {monday}")
    return monday


def _write_whole(path: Path, text: str) -> None:
    """Written to a temp file beside it, then renamed, so a crash never leaves half a file."""
    tmp = path.with_name(f"{path.name}.{os.getpid()}.tmp")  # one temp name per program, so two never share it
    with open(tmp, "w", encoding="utf-8", newline="\n") as f:
        f.write(text)
    # Windows refuses to replace a file while another program is reading it (seen on Windows 11, 28 Nov 2026,
    # with server.json). The reader is done within a moment, so the replace is tried again a few times.
    for attempt in range(10):
        try:
            os.replace(tmp, path)
            return
        except PermissionError:
            if attempt == 9:
                raise
            time.sleep(0.05)


def _read_json(path: Path) -> object:
    with open(path, encoding="utf-8-sig") as f:  # Windows PowerShell puts a byte order mark first
        return json.load(f)


# ---------- the board ----------

def board_path(folder: Path, monday: str) -> Path:
    return folder / "weeks" / _check_monday(monday) / "board.json"


def read_board(folder: Path, monday: str) -> dict | None:
    """The saved board for a week, or None when there is none yet."""
    p = board_path(folder, monday)
    if not p.is_file():
        return None
    try:
        data = _read_json(p)
    except (OSError, ValueError) as e:
        raise Unreadable(f"Could not read weeks/{monday}/board.json") from e
    if not isinstance(data, dict) or not isinstance(data.get("days"), list):
        raise Unreadable(f"Could not read weeks/{monday}/board.json")
    for d in data["days"]:
        if not (isinstance(d, dict) and isinstance(d.get("key"), str) and isinstance(d.get("status"), str)
                and isinstance(d.get("ideas"), list) and all(isinstance(i, dict) and isinstance(i.get("id"), str) for i in d["ideas"])):
            raise Unreadable(f"Could not read weeks/{monday}/board.json")
    if data.get("week") != monday:
        # A copied week folder: saving it would write over the week its file names (review finding F05).
        raise Unreadable(f"weeks/{monday}/board.json says it is the week of {str(data.get('week'))[:20]}. It looks like a copy of another week's folder")
    return data


def write_board(folder: Path, board: dict) -> None:
    p = board_path(folder, board["week"])
    p.parent.mkdir(parents=True, exist_ok=True)
    _write_whole(p, json.dumps(board, ensure_ascii=False, indent=1) + "\n")


def read_old_week(folder: Path, monday: str) -> dict | None:
    """The 1.8.0 week file weeks/<monday>.md as plain rows, read-only. None when there is no such file."""
    p = folder / "weeks" / f"{_check_monday(monday)}.md"
    if not p.is_file():
        return None
    try:
        with open(p, encoding="utf-8") as f:
            lines = f.read().splitlines()
    except (OSError, UnicodeDecodeError) as e:
        raise Unreadable(f"Could not read weeks/{monday}.md") from e
    rows: list[dict] = []
    not_picked: list[dict] = []
    head: list[str] = []
    part = ""
    for ln in lines:
        if ln.startswith("## "):
            part = ln[3:].strip().lower()
            continue
        if ln.startswith("|") and not part:
            cells = [c.strip() for c in ln.strip().strip("|").split("|")]
            if not head:
                head = [c.lower() for c in cells]
            elif not all(set(c) <= set("-: ") for c in cells) and len(cells) == len(head):
                r = dict(zip(head, cells))
                rows.append({"day": r.get("day", ""), "label": r.get("label", ""), "idea": r.get("idea", ""),
                             "funnel": r.get("funnel", ""), "format": r.get("format", ""), "status": r.get("status", "")})
        elif part.startswith("ideas not picked") and (m := re.match(r"^(Mon|Tue|Wed|Thu|Fri|Sat|Sun):\s*(.+)$", ln)):
            not_picked.append({"day": m.group(1), "idea": m.group(2)})
    return {"rows": rows, "not_picked": not_picked}


def post_dirs(folder: Path) -> dict[str, str]:
    """posts/<date>-<slug> folders by their date, for the days of a 1.8.0 week."""
    out: dict[str, str] = {}
    posts = folder / "posts"
    if posts.is_dir():
        for p in sorted(posts.iterdir()):
            if p.is_dir() and MONDAY.match(p.name):
                out.setdefault(p.name[:10], f"posts/{p.name}")
    return out


def newest_page(folder: Path, post_dir: str | None) -> str:
    """Open the latest finished revision first. During preparation, open the most recent stage."""
    if not post_dir:
        return ""
    d = folder / post_dir
    try:
        pages = [p for p in d.iterdir() if p.is_file() and p.suffix == ".html"]
    except OSError:
        return ""
    if not pages:
        return ""
    stages = ("pick-text", "refining", "pick-visual", "ready")  # the order he meets them, for files of the same age
    # The visual picker can be rebuilt after the final page. Stage takes precedence over mtime.
    ready = newest_pages(folder, post_dir).get("ready")
    if ready:
        return f"{post_dir}/{ready}"
    pages = [p for p in pages if not re.fullmatch(r"ready(?:-\d{1,3})?\.html", p.name)]
    if not pages:
        return ""
    best = max(pages, key=lambda p: (int(p.stat().st_mtime), max((n for n, st in enumerate(stages) if p.name.startswith(st)), default=-1), p.name))
    return f"{post_dir}/{best.name}"


STAGES = ("pick-text", "refining", "pick-visual", "ready")


def newest_pages(folder: Path, rel_dir: str) -> dict:
    """For one post folder: the newest page of each stage, as {"ready": "ready-3.html", ...}. A changed page is
    written under a new number, and a number may be missing (review finding F29)."""
    out: dict = {}
    if not rel_dir or page_file(folder, rel_dir.rstrip("/") + "/x.html") is None and not (folder / rel_dir).is_dir():
        return out
    try:
        root, d = folder.resolve(), (folder / rel_dir).resolve()
        if not any(str(d).startswith(str((root / top).resolve()) + os.sep) for top in ("weeks", "posts")):
            return out
        names = [p.name for p in d.iterdir() if p.is_file() and p.suffix == ".html"]
    except (OSError, ValueError):
        return out
    for stage in STAGES:
        best = (-1, "")
        for name in names:
            m = re.fullmatch(re.escape(stage) + r"(?:-(\d{1,3}))?\.html", name)
            if m:
                best = max(best, (int(m.group(1) or 1), name))
        if best[1]:
            out[stage] = best[1]
        if stage == "ready" and best[1] and (put := _put_back(d, best[0])) is not None:
            out.pop(stage) if not put else out.update({stage: put})
    return out


SHOWN = "shown.txt"  # after Undo: the page that counts although a later one is there


def _put_back(d: Path, last: int) -> str | None:
    """The finished page Undo went back to, "" when that is the time before there was one, and None when the newest page counts."""
    try:
        name, _, at = (d / SHOWN).read_text(encoding="utf-8").strip().partition(" ")
    except (OSError, UnicodeDecodeError):
        return None
    if at != str(last):  # another page was made since
        return None
    return "" if name == "-" else name if re.fullmatch(r"ready(?:-\d{1,3})?\.html", name) and (d / name).is_file() else None


def show_page(folder: Path, post_dir: str, name: str) -> None:
    """Undo and Redo of a picture. Every page and every drawing stays in the folder."""
    d = folder / post_dir
    last = max((int(m[1] or 1) for p in d.glob("ready*.html") if (m := re.fullmatch(r"ready(?:-(\d{1,3}))?\.html", p.name))), default=0)
    _write_whole(d / SHOWN, f"{name or '-'} {last}\n")


# ---------- our own small files ----------

def read_settings(folder: Path) -> object:
    p = folder / OURS / "settings.json"
    try:
        return _read_json(p) if p.is_file() else None
    except (OSError, ValueError):
        return None


def write_settings(folder: Path, settings: dict) -> None:
    _write_whole(our_dir(folder) / "settings.json", json.dumps(settings, indent=1) + "\n")


def read_active(folder: Path) -> str:
    """The week Claude's commands act on when they name none."""
    p = folder / OURS / "active.json"
    try:
        week = _read_json(p).get("week", "") if p.is_file() else ""  # type: ignore[union-attr]
    except (OSError, ValueError, AttributeError):
        return ""
    return week if isinstance(week, str) and MONDAY.fullmatch(week) else ""


def read_jobs(folder: Path) -> list[dict]:
    """What was asked of Claude and how far each ask got. An unreadable file counts as none."""
    try:
        data = _read_json(our_dir(folder) / "jobs.json")
    except (OSError, ValueError):
        return []
    jobs = data.get("jobs") if isinstance(data, dict) else None
    return [j for j in jobs if isinstance(j, dict) and isinstance(j.get("id"), int) and isinstance(j.get("state"), str)] if isinstance(jobs, list) else []


def write_jobs(folder: Path, jobs: list[dict]) -> None:
    _write_whole(our_dir(folder) / "jobs.json", json.dumps({"schema": 1, "jobs": jobs}, ensure_ascii=False, indent=1) + "\n")


def write_active(folder: Path, monday: str) -> None:
    _write_whole(our_dir(folder) / "active.json", json.dumps({"week": _check_monday(monday)}) + "\n")


def log(folder: Path, *parts: str) -> None:
    """One line in board.log: the time, then what happened. Never any post text."""
    line = "\t".join([dt.datetime.now().isoformat(timespec="seconds")] + [str(p).replace("\t", " ").replace("\n", " ") for p in parts])
    p = our_dir(folder) / "board.log"
    with open(p, "a", encoding="utf-8", newline="\n") as f:
        f.write(line + "\n")
    try:
        if p.stat().st_size > LOG_MAX:  # the older half goes, so the file never grows for ever
            kept = p.read_text(encoding="utf-8", errors="replace").splitlines()
            _write_whole(p, "\n".join(kept[len(kept) // 2:]) + "\n")
    except OSError:
        pass


LOG_MAX = 400_000  # bytes of board.log, about 5,000 lines
TRACE_MAX = 2_000_000  # bytes; past this the older half is dropped


def trace(folder: Path, kind: str, **fields: object) -> None:
    """One line in trace.jsonl: the time, the kind, and what is known about it. Names, counts and times only:
    never the text of an idea or a post. A trace that cannot be written never stops the board."""
    try:
        p = our_dir(folder) / "trace.jsonl"
        line = json.dumps({"t": dt.datetime.now().isoformat(timespec="milliseconds"), "kind": kind, **fields}, ensure_ascii=False)
        with open(p, "a", encoding="utf-8", newline="\n") as f:
            f.write(line + "\n")
        if p.stat().st_size > TRACE_MAX:
            lines = p.read_text(encoding="utf-8").splitlines()
            _write_whole(p, "\n".join(lines[len(lines) // 2:]) + "\n")
    except (OSError, TypeError, ValueError):
        pass


def read_trace(folder: Path, last: int = 200) -> list[dict]:
    try:
        lines = (our_dir(folder) / "trace.jsonl").read_text(encoding="utf-8").splitlines()
    except OSError:
        return []
    out = []
    for ln in lines[-max(1, min(last, 5000)):]:
        try:
            out.append(json.loads(ln))
        except ValueError:
            continue
    return out


def read_server(folder: Path) -> dict | None:
    p = folder / OURS / "server.json"
    try:
        data = _read_json(p) if p.is_file() else None
    except (OSError, ValueError):
        return None
    ok = (isinstance(data, dict) and isinstance(data.get("port"), int) and not isinstance(data.get("port"), bool)
          and 0 < data["port"] < 65536 and isinstance(data.get("token"), str) and data["token"])
    return data if ok else None


def write_server(folder: Path, info: dict) -> None:
    p = our_dir(folder) / "server.json"
    _write_whole(p, json.dumps(info) + "\n")
    try:
        os.chmod(p, 0o600)  # it holds the token: for him alone (no effect on Windows, where the folder is his own)
    except OSError:
        pass


def clear_server(folder: Path, pid: int | None = None) -> None:
    info = read_server(folder)
    if info is not None and (pid is None or info.get("pid") == pid):
        try:
            (folder / OURS / "server.json").unlink()
        except OSError:
            pass


# ---------- what Claude reads, shown read-only ----------

def radar_places(folder: Path) -> list[Path]:
    """Where a Radar digest may be: the radar folder inside his LinkedIn folder, and any folder beside the
    LinkedIn folder with "radar" in its name (his Radar routine writes to "2. Linkedin radar digest" there)."""
    places = [folder / "radar"]
    try:
        places += sorted(p for p in folder.parent.iterdir() if p.is_dir() and p != folder and "radar" in p.name.lower())
    except OSError:
        pass
    return places


def digest_revision(path: Path, date: str) -> int:
    """The Markdown copy can keep its revision only in the first few lines."""
    rx = re.compile(re.escape(date) + r"[-_]v(\d{1,5})\b", re.I)
    match = rx.search(path.name)
    if not match and path.suffix.lower() in (".md", ".txt") and not path.is_symlink():
        try:
            with path.open("rb") as f:
                match = rx.search(f.read(1024).decode("utf-8", errors="replace"))
        except OSError:
            pass
    return int(match.group(1)) if match else 0


def newest_digest(folder: Path) -> tuple[str, Path] | None:
    """Compare dates, then revisions numerically. Prefer Markdown at the same revision."""
    found = []
    for place in radar_places(folder):
        try:
            for p in place.iterdir():
                if not p.is_symlink() and p.is_file() and (m := RADAR.search(p.name)):
                    found.append((m.group(1), p.suffix.lower() == ".md", p))
        except OSError:
            continue
    if not found:
        return None
    latest = max(row[0] for row in found)
    date, _, path = max((row for row in found if row[0] == latest),
                        key=lambda x: (digest_revision(x[2], x[0]), x[1], x[2].name))
    return date, path


def radar(folder: Path, today: str) -> dict:
    """The newest Radar digest by the date in its name, and where it was found."""
    best = newest_digest(folder)
    if best is None:
        return {"date": "", "age_days": None, "file": "", "where": ""}
    date, path = best
    where = path.parent.name if path.parent != folder / "radar" else "radar"
    try:
        age = (dt.date.fromisoformat(today) - dt.date.fromisoformat(date)).days
    except ValueError:
        age = None
    info = {"date": date, "age_days": age, "file": path.name, "where": where}
    if revision := digest_revision(path, date):
        info["revision"] = revision
    return info


def sources(folder: Path) -> dict:
    """Counts and names only: inbox items, bench entries, guidance files, and the folders linked in settings.md."""
    def files(d: Path) -> list[str]:
        try:
            return sorted(p.name for p in d.iterdir() if p.is_file() and p.name != "README.md" and not p.name.startswith("."))
        except OSError:
            return []

    bench = 0
    try:
        with open(folder / "bench.md", encoding="utf-8") as f:
            bench = sum(1 for ln in f if re.match(r"^## \d{4}-\d{2}-\d{2}", ln))
    except (OSError, UnicodeDecodeError):
        pass
    linked: list[dict] = []
    granola = ""
    has_settings = (folder / "settings.md").is_file()
    if has_settings:
        try:
            with open(folder / "settings.md", encoding="utf-8") as f:
                part = ""
                for ln in f.read().splitlines():
                    if ln.startswith("## "):
                        part = ln[3:].strip().lower()
                    elif part == "reference folders" and (m := REF_LINE.match(ln)):
                        p = Path(m["path"]).expanduser()
                        linked.append({"path": m["path"], "note": m["note"],
                                       "found": (p if p.is_absolute() else folder / p).is_dir()})
                    elif part == "granola" and (g := re.match(r"^- Granola: (\w+)", ln)):
                        granola = g.group(1)
        except (OSError, UnicodeDecodeError, RuntimeError, ValueError):  # RuntimeError: a "~name" path of no such user
            has_settings = False
    return {"inbox": len(files(folder / "inbox")), "bench": bench, "guidance": files(folder / "guidance"),
            "settings_md": has_settings, "linked": linked, "granola": granola}


# ---------- files the server may hand out ----------

def page_file(folder: Path, rel: str) -> Path | None:
    """A page of his under weeks/ or posts/ (html, png, jpg, pdf), or None. Nothing outside those two folders."""
    if not rel or rel.startswith(("/", "\\")) or "\\" in rel or re.match(r"^[A-Za-z]:", rel):
        return None
    try:
        root = folder.resolve()
        target = (root / rel).resolve()
    except (OSError, ValueError):
        return None
    if target.suffix.lower() not in PAGE_TYPES or not target.is_file():
        return None
    for top in ("weeks", "posts"):
        try:
            target.relative_to((root / top).resolve())
            return target
        except ValueError:
            continue
    return None


def asset_file(assets: Path, rel: str) -> Path | None:
    """A file of the board page itself, inside its own folder only."""
    if not rel or rel.startswith(("/", "\\")) or "\\" in rel:
        return None
    try:
        root = assets.resolve()
        target = (root / rel).resolve()
        target.relative_to(root)
    except (OSError, ValueError):
        return None
    return target if target.is_file() else None


def read_selection(folder: Path, monday: str) -> list[str]:
    path = our_dir(folder) / ("dates-" + _check_monday(monday) + ".json")
    try:
        dates = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    return dates if isinstance(dates, list) and all(isinstance(d, str) for d in dates) else []


def save_selection(folder: Path, monday: str, dates: list[str]) -> None:
    path = our_dir(folder) / ("dates-" + _check_monday(monday) + ".json")
    _write_whole(path, json.dumps(sorted(set(dates))) + "\n")
