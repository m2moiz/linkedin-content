#!/usr/bin/env python3
"""Make a picture or a PDF of an HTML file with a browser that is already on the computer.

Usage:
  shoot.py <in.html> <out.png|out.pdf> [--size 1080x1350]
  shoot.py --check

Looks for Microsoft Edge, then Google Chrome, then Brave, at their usual places on Windows and macOS and on
PATH. Runs the first one found without a window, with its own temporary profile and a 30 second limit, and
tries the next one when a browser fails or hangs. Prints one plain line saying which browser made the file.
Exit 3, with a plain line, when no browser could make it. Standard library only.
"""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

LIMIT_SECONDS = 30


def candidates() -> list[tuple[str, Path]]:
    """Every browser we know how to drive, in the order we try them, whether or not it is installed."""
    out: list[tuple[str, Path]] = []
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


def shoot(browser: Path, page: Path, out: Path, width: int, height: int) -> str:
    """Run one browser. Returns "" when the file was made, or a plain reason."""
    if out.exists():
        out.unlink()
    with tempfile.TemporaryDirectory(prefix="shoot-") as profile:
        args = [str(browser), "--headless=new", "--disable-gpu", "--hide-scrollbars", "--no-first-run",
                "--no-default-browser-check", f"--user-data-dir={profile}", f"--window-size={width},{height}"]
        if out.suffix.lower() == ".pdf":
            args += ["--no-pdf-header-footer", f"--print-to-pdf={out}"]
        else:
            args += [f"--screenshot={out}"]
        args.append(page.resolve().as_uri())
        try:
            proc = subprocess.Popen(args, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except OSError as e:
            return f"could not start ({e})"
        try:
            proc.wait(timeout=LIMIT_SECONDS)
        except subprocess.TimeoutExpired:
            proc.kill()
            try:
                proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                pass
            # Some browsers write the file and then do not exit. A good file still counts.
            if out.is_file() and out.stat().st_size > 1024:
                return ""
            return f"did not finish in {LIMIT_SECONDS} seconds"
    if not out.is_file() or out.stat().st_size <= 1024:
        return "made no file"
    return ""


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
