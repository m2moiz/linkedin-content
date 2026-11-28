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

HOST = re.compile(r"(?<![\w.-])(?:[\w-]+\.)*(?:linkedin\.com|lnkd\.in)(?![\w-]|\.[a-z])", re.IGNORECASE)
VALUE = re.compile(r"^\s*[\"']?(?:https?://(?:[\w-]+\.)*(?:linkedin\.com|lnkd\.in)(?![\w-]|\.[a-z])|(?:[\w-]+\.)*(?:linkedin\.com|lnkd\.in)/)", re.IGNORECASE)
INSIDE = re.compile(r"https?://(?:[\w-]+\.)*(?:linkedin\.com|lnkd\.in)(?![\w-]|\.[a-z])", re.IGNORECASE)
BROWSER_TOOL = re.compile(r"navigate|open|fetch|browse|computer|goto|visit|tabs?_|page|screenshot|scrape|crawl|http|request|javascript|evaluate|click|type", re.IGNORECASE)
# Commands that only read or write text. A LinkedIn address in one of these opens nothing
# (4 Nov 2026: the first version blocked a test driver typing a sentence that held "fetch" and a LinkedIn URL).
TEXT_VERBS = {"grep", "egrep", "fgrep", "rg", "findstr", "select-string", "echo", "printf", "cat", "type", "head", "tail", "less",
              "more", "wc", "sort", "uniq", "sed", "awk", "cut", "tr", "ls", "dir", "find", "git", "jq", "diff", "cd", "mkdir", "cp", "mv",
              "touch", "test", "tee", "cliclick", "write-output", "get-content", "set-content", "add-content", "out-file"}
OWN_SCRIPT = re.compile(r"linkedin-content[\\/]+scripts[\\/]+[\w-]+\.py\b", re.IGNORECASE)


def shell_units(command: str) -> list[tuple[str, list[str]]]:
    """A shell command as its parts: each run of commands joined by pipes, and the first word of each command."""
    text = re.sub(r"(^|\s)#[^\n\"']*$", r"\1", command, flags=re.MULTILINE)
    out = []
    for unit in re.split(r"\r?\n|;|&&|\|\||&(?!\d|>)", text):
        verbs = []
        for part in unit.split("|"):
            words = re.sub(r"^[({]+\s*", "", part.strip()).split()
            while words and re.match(r"^[A-Za-z_]\w*=", words[0]):
                words.pop(0)
            first = re.sub(r"^[\"']|[\"']$", "", words[0]) if words else ""
            verbs.append(re.sub(r"\.exe$", "", re.split(r"[\\/]", first)[-1], flags=re.IGNORECASE).lower())
        out.append((unit, verbs))
    return out


# Text typed into a file with "<<" is text when a text command takes it (cat, tee) and a program when anything
# else does (python, bash, node). The first is left out of the reading; the second is read whole.
HEREDOC = re.compile(r"^([^\n]*)<<-?\s*[\"']?(\w+)[\"']?[^\n]*\n[\s\S]*?\n\s*\2[ \t]*$", re.MULTILINE)


def shell_reaches(command: str) -> bool:
    while m := HEREDOC.search(command):
        takers = shell_units(m.group(1) + " x")[-1][1]
        whole = m.group(0)
        if HOST.search(whole[whole.index("\n"):]) and not all(v in TEXT_VERBS for v in takers):
            return True
        command = command.replace(whole, whole[:whole.index("<<")], 1)
    for text, verbs in shell_units(command):
        if not HOST.search(text):
            continue
        if re.search(r"\$\(|`|<\(", text):  # a command inside the command: it cannot be read word by word
            return True
        for verb in verbs:
            if not verb or not (verb in TEXT_VERBS or (re.match(r"^(python[\d.]*|py)$", verb) and OWN_SCRIPT.search(text))):
                return True
    return False


def url_reaches(address: str) -> bool:
    from urllib.parse import unquote, urlsplit
    text = address if re.match(r"^[a-z][\w+.-]*://", address, re.IGNORECASE) else "https://" + address
    try:
        url = urlsplit(text)
        host = url.hostname or ""
    except ValueError:
        return bool(HOST.search(address))
    if re.search(r"(^|\.)(linkedin\.com|lnkd\.in)$", host, re.IGNORECASE):
        return True
    return bool(INSIDE.search(unquote(url.path + "?" + url.query)))  # a reader or proxy handed a LinkedIn address


def values_of(x) -> list[str]:
    if isinstance(x, str):
        return [x]
    if isinstance(x, dict):
        return [v for item in x.values() for v in values_of(item)]
    if isinstance(x, list):
        return [v for item in x for v in values_of(item)]
    return []


def verdict(event: dict) -> str:
    tool = event.get("tool_name", "")
    data = event.get("tool_input") or {}
    if tool in ("Bash", "PowerShell"):
        cmd = str(data.get("command", ""))
        if "linkedin-hook-selftest" in cmd:  # a harmless way to see that this hook runs where the plugin is installed
            return "the self-test command (the hook is running)"
        return "a shell command that reaches LinkedIn" if shell_reaches(cmd) else ""
    if tool.startswith("mcp__"):
        if BROWSER_TOOL.search(tool.split("__")[-1]):
            return f"{tool} on LinkedIn" if HOST.search(json.dumps(data)) else ""
        return f"{tool} given a LinkedIn address" if any(VALUE.search(v) for v in values_of(data)) else ""
    if tool == "WebFetch" or (isinstance(data.get("url"), str) and tool not in ("Write", "Edit", "Read", "NotebookEdit", "Grep", "Glob")):
        return f"{tool} to LinkedIn" if url_reaches(str(data.get("url", ""))) else ""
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
