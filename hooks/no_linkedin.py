#!/usr/bin/env python3
"""PreToolUse hook: the LinkedIn skill never opens, fetches or drives LinkedIn (SKILL.md, invariants).

Reads the hook's JSON on stdin. Blocks (exit 2, reason on stderr) when a call would reach linkedin.com
or lnkd.in: WebFetch to such a URL, a shell command that downloads or opens one, or a browser or fetch
tool from any connector given one. Writing a LinkedIn URL into a file, or searching the web, is allowed:
the folder keeps profile links for tags, and that is not opening LinkedIn.
"""
import json
import re
import sys

HOST = re.compile(r"(?:https?://)?(?:[\w-]+\.)*(?:linkedin\.com|lnkd\.in)\b", re.IGNORECASE)
LI_URL = r"[\"']?(?:https?://)?(?:[\w-]+\.)*(?:linkedin\.com|lnkd\.in)\b"
# A shell call reaches LinkedIn only when a downloader, a browser opener or an HTTP call is handed a LinkedIn URL.
# Text that only mentions linkedin.com (a grep, an echo, a sentence typed into an app) is not opening LinkedIn
# (4 Nov 2026: the first version blocked a test driver typing a sentence that held "fetch" and a LinkedIn URL).
FLAGS = r"(?:\s+-[-\w]+(?:\s+(?!-)[^\s\"']+)?)*\s+"
SHELL_REACH = re.compile(
    r"\b(?:curl|wget|Invoke-WebRequest|Invoke-RestMethod|iwr|irm)\b" + FLAGS + LI_URL
    + r"|(?:^|[;&|(]\s*)(?:open|xdg-open|start|explorer(?:\.exe)?)\b" + FLAGS + LI_URL  # a browser opener, as a command
    + r"|\b(?:requests\.get|urlopen|httpx\.get|page\.goto|fetch)\(\s*" + LI_URL,
    re.IGNORECASE)
BROWSER_TOOL = re.compile(r"navigate|open|fetch|browse|computer|goto|visit|tabs?_|read_page|get_page|screenshot", re.IGNORECASE)


def verdict(event: dict) -> str:
    tool = event.get("tool_name", "")
    data = event.get("tool_input") or {}
    if tool == "WebFetch":
        return "WebFetch to LinkedIn" if HOST.search(str(data.get("url", ""))) else ""
    if tool in ("Bash", "PowerShell"):
        cmd = str(data.get("command", ""))
        if "linkedin-hook-selftest" in cmd:  # a harmless way to see that this hook runs where the plugin is installed
            return "the self-test command (the hook is running)"
        return "a shell command that reaches LinkedIn" if SHELL_REACH.search(cmd) else ""
    if tool.startswith("mcp__") and BROWSER_TOOL.search(tool.split("__")[-1]):
        return f"{tool} on LinkedIn" if HOST.search(json.dumps(data)) else ""
    return ""


def main() -> int:
    try:
        event = json.load(sys.stdin)
    except ValueError:
        return 0
    why = verdict(event)
    if why:
        print(f"Blocked: {why}. The LinkedIn skill never opens LinkedIn; the author posts himself. "
              "His Radar digest in radar/ is the only LinkedIn data it reads.", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
