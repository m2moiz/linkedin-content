#!/usr/bin/env python3
"""Make a picture or a PDF of an HTML file with a browser that is already on the computer.

Usage:
  shoot.py <in.html> <out.png|out.pdf> [--size 1080x1350]
  shoot.py --check

Looks for Microsoft Edge, then Google Chrome, then Brave, at their usual places on Windows and macOS and on
PATH. Runs the first one found without a window, with its own temporary profile, twice if needed (20 seconds, then
60), one picture at a time on the whole computer, and tries the next browser when one fails or hangs. Prints one plain line saying which browser made the file.
Exit 3, with a plain line, when no browser could make it. Standard library only.
"""
from __future__ import annotations

import contextlib
import html
import json
import os
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import time
from pathlib import Path

LIMIT_SECONDS = 60  # a slow computer may need this
FIRST_SECONDS = 20  # a picture takes one to three seconds. A browser that hangs at its first start is quicker started again than waited for
TRIES = 2


def candidates() -> list[tuple[str, Path]]:
    """Every browser we know how to drive, in the order we try them, whether or not it is installed."""
    out: list[tuple[str, Path]] = []
    named = os.environ.get("LINKEDIN_SHOOT_BROWSER", "")  # his own choice of browser program goes first
    if named:
        out.append((Path(named).stem, Path(named)))
    if os.name == "nt":
        roots = [os.environ.get(k, "") for k in ("PROGRAMFILES", "PROGRAMFILES(X86)", "LOCALAPPDATA")]
        tails = [
            ("Microsoft Edge", r"Microsoft\Edge\Application\msedge.exe"),
            ("Google Chrome", r"Google\Chrome\Application\chrome.exe"),
            ("Brave", r"BraveSoftware\Brave-Browser\Application\brave.exe"),
        ]
        for name, tail in tails:
            for root in roots:
                if root:
                    out.append((name, Path(root) / tail))
    else:
        for name, app, binary in [
            ("Microsoft Edge", "Microsoft Edge.app", "Microsoft Edge"),
            ("Google Chrome", "Google Chrome.app", "Google Chrome"),
            ("Brave", "Brave Browser.app", "Brave Browser"),
        ]:
            for base in (Path("/Applications"), Path.home() / "Applications"):
                out.append((name, base / app / "Contents" / "MacOS" / binary))
    for name, exe in [("Microsoft Edge", "msedge"), ("Google Chrome", "google-chrome"), ("Google Chrome", "chrome"),
                      ("Chromium", "chromium"), ("Brave", "brave-browser"), ("Brave", "brave")]:
        found = shutil.which(exe)
        if found:
            out.append((name, Path(found)))
    return out


def installed() -> list[tuple[str, Path]]:
    seen: set[str] = set()
    out = []
    for name, path in candidates():
        if path.is_file() and str(path) not in seen:
            seen.add(str(path))
            out.append((name, path))
    return out


def kill_tree(proc: subprocess.Popen) -> None:
    """Stop the browser and the helper programs it started. On Windows the helpers outlive the main program and
    keep its temporary profile locked."""
    try:
        if os.name == "nt":
            subprocess.run(["taskkill", "/PID", str(proc.pid), "/T", "/F"], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                           stderr=subprocess.DEVNULL, check=False, timeout=15)
        else:
            os.killpg(proc.pid, signal.SIGKILL)
    except (OSError, subprocess.SubprocessError):
        pass
    try:
        proc.kill()
    except OSError:
        pass


@contextlib.contextmanager
def one_at_a_time(wait_seconds: float = 300.0):
    """Several writers may ask for a picture at the same moment, and browsers started together without a window
    fail. A lock file in the temporary folder lets one run at a time. A lock left by a run that died is taken
    over after three minutes; if the wait runs out, the picture is tried anyway."""
    lock = Path(tempfile.gettempdir()) / "linkedin-content-shoot.lock"
    end = time.monotonic() + wait_seconds
    held = None
    while True:
        try:
            held = os.open(str(lock), os.O_CREAT | os.O_EXCL | os.O_WRONLY)
            break
        except FileExistsError:
            try:
                if time.time() - lock.stat().st_mtime > 180:
                    lock.unlink()
                    continue
            except OSError:
                pass
            if time.monotonic() > end:
                break
            time.sleep(0.4)
        except OSError:
            break
    try:
        yield
    finally:
        if held is not None:
            os.close(held)
            try:
                lock.unlink()
            except OSError:
                pass


def shoot_once(browser: Path, page: Path, out: Path, width: int, height: int, limit: float = LIMIT_SECONDS) -> str:
    """Run one browser once. Returns "" when the file was made, or a plain reason."""
    if out.exists():
        out.unlink()
    why = ""
    # A profile the browser's helpers still hold cannot always be removed on Windows: that must not lose the picture.
    with tempfile.TemporaryDirectory(prefix="shoot-", ignore_cleanup_errors=True) as profile:
        said = Path(profile) / "browser-said.txt"
        args = [str(browser), "--headless=new", "--disable-gpu", "--hide-scrollbars", "--no-first-run",
                "--no-default-browser-check", f"--user-data-dir={profile}", f"--window-size={width},{height}"]
        if out.suffix.lower() == ".pdf":
            args += ["--no-pdf-header-footer", f"--print-to-pdf={out}"]
        else:
            args += [f"--screenshot={out}"]
        args.append(page.resolve().as_uri())
        try:
            with open(said, "wb") as err:
                proc = subprocess.Popen(args, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=err,
                                        start_new_session=os.name != "nt")
        except OSError as e:
            return f"could not start ({e})"
        try:
            proc.wait(timeout=limit)
        except subprocess.TimeoutExpired:
            why = f"did not finish in {limit:g} seconds"
        finally:
            kill_tree(proc)
            try:
                proc.wait(timeout=5)
            except (subprocess.TimeoutExpired, OSError):
                pass
        try:  # what the browser itself said, for the reason line
            lines = [ln.strip() for ln in said.read_text(encoding="utf-8", errors="replace").splitlines() if ln.strip()]
        except OSError:
            lines = []
    # Some browsers write the file and then do not exit. A good file counts, whatever else happened.
    if out.is_file() and out.stat().st_size > 1024:
        return ""
    reason = why or "made no file"
    return reason + (f" (it said: {lines[-1][:140]})" if lines else "")


def measure(browser: Path, page: Path, script: str, width: int, height: int) -> object:
    """What a function finds on the page once its fonts are there, or None when this browser cannot say."""
    return _measure(browser, page, script, width, height, FIRST_SECONDS / 2) or _measure(browser, page, script, width, height, LIMIT_SECONDS / 2)


def _measure(browser: Path, page: Path, script: str, width: int, height: int, limit: float) -> object:
    asked = page.with_name("asked-" + page.name)
    tail = ("<script>document.fonts.ready.then(() => { const o = document.createElement('pre'); o.id = 'li-measured'; "
            f"o.textContent = JSON.stringify(({script})()); document.body.append(o) }})</script>")
    try:
        asked.write_text(page.read_text(encoding="utf-8").replace("</body>", tail + "</body>"), encoding="utf-8")
        with tempfile.TemporaryDirectory(prefix="shoot-", ignore_cleanup_errors=True) as profile:
            said = Path(profile) / "page.html"
            with open(said, "wb") as f:
                proc = subprocess.Popen([str(browser), "--headless=new", "--disable-gpu", "--hide-scrollbars", "--no-first-run", "--no-default-browser-check",
                                         f"--user-data-dir={profile}", f"--window-size={width},{height}", "--virtual-time-budget=3000", "--dump-dom", asked.resolve().as_uri()],
                                        stdin=subprocess.DEVNULL, stdout=f, stderr=subprocess.DEVNULL, start_new_session=os.name != "nt")
            try:
                proc.wait(timeout=limit)
            except subprocess.TimeoutExpired:
                pass
            finally:
                kill_tree(proc)
                with contextlib.suppress(subprocess.TimeoutExpired, OSError):
                    proc.wait(timeout=5)
            found = re.search(r'<pre id="li-measured">(.*?)</pre>', said.read_text(encoding="utf-8", errors="replace"), re.S)
            return json.loads(html.unescape(found[1])) if found else None
    except (OSError, ValueError):
        return None
    finally:
        asked.unlink(missing_ok=True)


def shoot(browser: Path, page: Path, out: Path, width: int, height: int) -> str:
    """Run one browser, a second time if the first try made nothing. Returns "" or the last reason."""
    why = ""
    for attempt in range(TRIES):
        why = shoot_once(browser, page, out, width, height, LIMIT_SECONDS if attempt else min(FIRST_SECONDS, LIMIT_SECONDS))
        if not why:
            return ""
        time.sleep(.3)
    return why + f", tried {TRIES} times"


def main(argv: list[str]) -> int:
    if argv[:1] == ["--check"]:
        found = installed()
        if not found:
            print("No browser found for picture files. Looked for Microsoft Edge, Google Chrome and Brave.")
            return 3
        for name, path in found:
            print(f"{name}: {path}")
        return 0
    size = "1080x1350"
    if "--size" in argv:
        i = argv.index("--size")
        if i + 1 >= len(argv):
            print(__doc__)
            return 2
        size = argv[i + 1]
        argv = argv[:i] + argv[i + 2:]
    if len(argv) != 2:
        print(__doc__)
        return 2
    page, out = Path(argv[0]), Path(argv[1])
    if not page.is_file():
        print(f"No such page: {page}")
        return 2
    if out.suffix.lower() not in (".png", ".pdf"):
        print("The output file must end in .png or .pdf")
        return 2
    try:
        width, height = (int(x) for x in size.lower().split("x"))
    except ValueError:
        print("--size is written like 1080x1350")
        return 2
    out.parent.mkdir(parents=True, exist_ok=True)
    tried = []
    with one_at_a_time():
        for name, path in installed():
            why = shoot(path, page, out, width, height)
            if not why:
                print(f"{out.name} made with {name} ({out.stat().st_size // 1024} KB)")
                return 0
            tried.append(f"{name} {why}")
    if tried:
        print("No picture file was made. " + "; ".join(tried) + ".")
    else:
        print("No browser found for picture files. Looked for Microsoft Edge, Google Chrome and Brave.")
    return 3


if __name__ == "__main__":
    for _stream in (sys.stdout, sys.stderr):  # a Windows console is cp1252 by default
        if hasattr(_stream, "reconfigure"):
            _stream.reconfigure(encoding="utf-8", errors="replace")
    sys.exit(main(sys.argv[1:]))
