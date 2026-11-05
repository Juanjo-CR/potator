"""Heuristic reading of shell commands and their outputs: entities, state-changing actions, errors and notices.

Everything here is regular expressions over text; no model is involved and nothing is executed. Entities are strings
such as "service nginx", "package curl", "file /etc/nginx/nginx.conf", "port 8080" and "http /health 200".

It misses whatever it has no pattern for. For example `docker compose up -d` (no entity), `kubectl apply -f app.yaml`
(no action), a file written by a script (`python gen.py` creating out.json), `cd dir && make install`, and ports or
paths that only appear inside a config file it never reads.
"""

from __future__ import annotations

import re

SHELL_END = r"[^;&|<>\n]*"  # the arguments of one command, up to the next shell operator
SERVICE_VERBS = {"start", "stop", "restart", "reload", "enable", "disable"}

SYSTEMCTL = re.compile(
    r"\bsystemctl\s+(?:-\S+\s+)*(start|stop|restart|reload|enable|disable|status)\s+(" + SHELL_END + ")"
)
SERVICE = re.compile(r"\bservice\s+([\w@.-]+)\s+(start|stop|restart|reload|status)\b")
PACKAGER = re.compile(
    r"\b(apt-get|apt|dnf|yum|zypper|apk|pip3?|npm|cargo|pacman)\s+(?:-\S+\s+)*"
    r"(install|reinstall|remove|purge|uninstall|upgrade|update|add|del|-S\w*|-R\w*|-U)\s+(" + SHELL_END + ")"
)
PACKAGE_VERB = {
    "add": "install",
    "reinstall": "install",
    "-U": "upgrade",
    "update": "upgrade",
    "del": "remove",
    "purge": "remove",
    "uninstall": "remove",
}
PACKAGER_VALUE_FLAGS = frozenset({"-r", "--requirement", "-c", "--constraint", "-t", "--target", "-i", "--index-url"})
REDIRECT = re.compile(r"(?<![\d&<])>>?\s*([^\s;&|<>]+)")
TEE = re.compile(r"\btee\s+(?:-a\s+)?([^\s;&|<>]+)")
SED_INPLACE = re.compile(r"\bsed\s+(?:-\S+\s+)*-i\S*\s+(?:-\S+\s+)*(?:'[^']*'|\"[^\"]*\"|\S+)\s+([^\s;&|<>]+)")
FILE_VERBS = re.compile(r"\b(cp|mv|mkdir|rm|touch|chmod|chown)\s+(" + SHELL_END + ")")
PORT_ARG = re.compile(r"(?:--port[= ]|(?<!\S)-p\s+)(\d{2,5})\b")
PORT_IN_TEXT = re.compile(r"(?:\b\d{1,3}(?:\.\d{1,3}){3}|\blocalhost|\*|\]|::):(\d{2,5})\b|\bport (\d{2,5})\b")
HTTP_STATUS = re.compile(r"\bHTTP/[12](?:\.[01])? (\d{3})\b")
URL_PATH = re.compile(r"https?://[^/\s'\"]+(/[^\s'\"]*)?")
ABS_PATH = re.compile(r"(?<![\w.:/])/(?:[\w.-]+/)*[\w.-]{2,}")
ERROR_LINE = re.compile(
    r"(?i)\b(error|failed|failure|refused|timed out|cannot|can't|denied|not found|no such|"
    r"not installed|unmet|forbidden|unauthorized|no space|already in use)\b|\w(Error|Exception)\b|"
    r"^E: |HTTP/[12](?:\.[01])? [45]\d\d"
)
LOG_READ = re.compile(r"\b(journalctl|dmesg)\b|\b(tail|cat|head|less|grep|awk|sed\s+-n)\b[^|;&]*(/var/log/|\.log\b)")
NOTICE = re.compile(
    r"(?i)\b(warning|warn|note|notice|deprecated|caution|attention|important|hint)\b\s*[:\])-]|"
    r"\b(do not|don't|must not|must|never|requires?|required|only if|only when|only works|forbidden|not allowed|"
    r"cannot|can't|no such file|does not satisfy|unmet|unsupported|replaced by|refused|denied|not installed|"
    r"not running|dependency)\b"
)


def _args(text: str, value_flags: frozenset = frozenset()) -> list[str]:
    """The words of an argument list that are not options, skipping the value of `value_flags`."""
    out, skip = [], False
    for w in text.split():
        if skip:
            skip = False
        elif w in value_flags:
            skip = True
        elif not w.startswith("-"):
            out.append(w.strip("'\""))
    return out


def _file_actions(cmd: str) -> list[tuple[str, str]]:
    acts = []
    for m in FILE_VERBS.finditer(cmd):
        verb, args = m.group(1), _args(m.group(2))
        if verb in ("cp", "mv") and len(args) >= 2:
            acts += [("move", f"file {a}") for a in args[:-1]] if verb == "mv" else []
            acts.append(("write", f"file {args[-1]}"))
        elif verb in ("chmod", "chown"):
            acts += [(verb, f"file {a}") for a in args[1:]]
        elif verb in ("mkdir", "rm", "touch"):
            acts += [({"rm": "remove", "touch": "write"}.get(verb, verb), f"file {a}") for a in args]
    edited = {m.group(1) for m in SED_INPLACE.finditer(cmd)}
    acts += [("edit", f"file {f}") for f in sorted(edited)]
    written = [m.group(1) for m in REDIRECT.finditer(cmd)] + [m.group(1) for m in TEE.finditer(cmd)]
    acts += [("write", f"file {f}") for f in written if not f.startswith(("/dev/", "&")) and f not in edited]
    return acts


def actions(cmd: str) -> list[tuple[str, str]]:
    """The state-changing (verb, entity) pairs a command asks for, whether or not it succeeded."""
    acts = []
    for m in SYSTEMCTL.finditer(cmd):
        if m.group(1) in SERVICE_VERBS:
            acts += [(m.group(1), f"service {u.removesuffix('.service')}") for u in _args(m.group(2))]
    acts += [(m.group(2), f"service {m.group(1)}") for m in SERVICE.finditer(cmd) if m.group(2) in SERVICE_VERBS]
    for m in PACKAGER.finditer(cmd):
        verb = m.group(2)
        verb = (
            "install" if verb.startswith("-S") else "remove" if verb.startswith("-R") else PACKAGE_VERB.get(verb, verb)
        )
        acts += [(verb, f"package {p}") for p in _args(m.group(3), PACKAGER_VALUE_FLAGS)]
    return acts + _file_actions(cmd)


def is_log_read(cmd: str) -> bool:
    """True for commands that print log content, whose lines are noisy by nature and are not scanned for words."""
    return bool(LOG_READ.search(cmd))


def entities(cmd: str, out: str) -> set[str]:
    """Every entity the command names or its output reports."""
    found = {e for _, e in actions(cmd)}
    found |= {f"service {u.removesuffix('.service')}" for m in SYSTEMCTL.finditer(cmd) for u in _args(m.group(2))}
    found |= {f"service {m.group(1)}" for m in SERVICE.finditer(cmd)}
    found |= {f"port {p}" for p in PORT_ARG.findall(cmd)}
    scan_all = re.search(r"\b(ss|netstat|lsof)\b", cmd) is not None
    for line in out.splitlines():
        if scan_all or ERROR_LINE.search(line):
            found |= {f"port {a or b}" for a, b in PORT_IN_TEXT.findall(line)}
        if ERROR_LINE.search(line) and not is_log_read(cmd):
            found |= {f"file {p.rstrip('.,:;)')}" for p in ABS_PATH.findall(line)}
    url = URL_PATH.search(cmd)
    path = (url.group(1) or "/") if url else ""
    codes = HTTP_STATUS.findall(out)
    if "%{http_code}" in cmd and (last := out.strip().splitlines()[-1:]) and re.fullmatch(r"\d{3}", last[0].strip()):
        codes.append(last[0].strip())
    return found | {f"http {path} {c}".replace("  ", " ") for c in codes}


def error_text(cmd: str, out: str, rc: int, limit: int = 1500) -> str | None:
    """The literal output if the call failed (exit code != 0, HTTP 4xx/5xx, or "error"/"failed" in a non-log output)."""
    body = out.rstrip()
    failed = rc != 0 or re.search(r"HTTP/[12](?:\.[01])? [45]\d\d", body) is not None
    if failed or (not is_log_read(cmd) and re.search(r"(?i)\b(error|failed)\b", body)):
        return body[:limit] + (f"\n[exit code: {rc}]" if rc else "")
    return None


def error_signature(cmd: str, err: str, rc: int) -> str:
    """Program | first error line with digits masked | exit code, so `--port 5432` and `--port 5433` refused match."""
    words = cmd.split()
    line = next((x for x in err.splitlines() if x.strip() and not x.startswith("[exit code")), "")
    return f"{words[0] if words else ''}|{re.sub(r'[0-9]+', '#', line.strip().lower())[:80]}|{rc}"


def first_error_line(out: str) -> str:
    """The first line that looks like an error (else the first line), cut to 160 characters."""
    lines = [x.strip() for x in out.splitlines() if x.strip() and not x.startswith("[exit code")]
    return next((x for x in lines if ERROR_LINE.search(x)), lines[0] if lines else "(no output)")[:160]


def notice_lines(cmd: str, out: str, limit: int = 3) -> list[str]:
    """Up to `limit` output lines that carry a warning or a restriction (log reads are skipped)."""
    if is_log_read(cmd):
        return []
    found = [x.strip()[:220] for x in out.splitlines() if x.strip() and NOTICE.search(x)]
    return [x for x in found if not x.startswith("[exit code")][:limit]
