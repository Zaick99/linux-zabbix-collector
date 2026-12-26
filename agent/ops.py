"""Metriche operative Linux senza privilegi o dipendenze esterne."""

from datetime import datetime
import collections
import heapq
import json
import os
from pathlib import Path
import re
import stat
import subprocess
import tempfile
import time

_PROC = Path("/proc")
_CGROUP = Path("/sys/fs/cgroup")
_STATES = {
    "R": "running",
    "S": "sleeping",
    "I": "sleeping",
    "D": "blocked",
    "Z": "zombie",
    "T": "stopped",
    "t": "stopped",
}


def _open_local(path):
    def opener(name, flags):
        return os.open(name, flags | os.O_NONBLOCK | os.O_NOFOLLOW)

    return open(path, "rb", opener=opener)


def _load(path):
    try:
        with _open_local(path) as f:
            if not stat.S_ISREG(os.fstat(f.fileno()).st_mode):
                return {}
            data = json.load(f)
        if isinstance(data, dict):
            return data
    except (OSError, ValueError, RecursionError):
        pass
    return {}


def _save(path, data):
    try:
        temp = tempfile.NamedTemporaryFile(dir=path.parent, delete=False)
        try:
            with temp:
                temp.write(json.dumps(data, separators=(",", ":")).encode())
            os.replace(temp.name, path)
        finally:
            Path(temp.name).unlink(missing_ok=True)
        return True
    except OSError:
        return False


def _io(directory):
    try:
        lines = (directory / "io").read_text().splitlines()
        values = {k: int(v) for k, v in (line.split(":") for line in lines)}
        return values.get("read_bytes"), values.get("write_bytes")
    except (OSError, ValueError):
        return None, None


def _rate(value):
    for unit in ("B/s", "KB/s", "MB/s"):
        if value < 1024:
            return f"{value:.0f} {unit}" if unit == "B/s" else f"{value:.1f} {unit}"
        value /= 1024
    return f"{value:.1f} GB/s"


def _cgroup_io(previous, current, elapsed):
    """I/O su disco per servizio dai cgroup v2: leggibile senza root, a differenza di /proc/PID/io."""
    sample = current["cgio"] = {}
    prior = previous.get("cgio") if isinstance(previous.get("cgio"), dict) else {}
    tops = {"read": [], "write": []}
    for path in sorted(_CGROUP.glob("system.slice/*.service/io.stat")) + [
        _CGROUP / "user.slice/io.stat"
    ]:
        try:
            text = path.read_text()
        except OSError:
            continue
        r = w = 0
        for word in text.split():
            key, _, value = word.partition("=")
            if value.isdecimal():
                r += int(value) if key == "rbytes" else 0
                w += int(value) if key == "wbytes" else 0
        name = path.parent.name.removesuffix(".service")
        name = (
            "utenti"
            if name == "user.slice"
            else re.sub(r"[^a-zA-Z0-9_@.+:-]", "_", name[:64])
        )
        sample[name] = [r, w]
        old = prior.get(name)
        if not elapsed or not isinstance(old, list) or len(old) != 2:
            continue
        for i, key in enumerate(("read", "write")):
            value = _delta(sample[name][i], old[i])
            if value:
                tops[key].append((value / elapsed, "servizio " + name))
    return tops


def _delta(new, old):
    if type(old) is int and type(new) is int and 0 <= old <= new:
        return new - old
    return None


def _processes(previous, current, elapsed):
    ticks = os.sysconf("SC_CLK_TCK")
    snapshot = current["pids"] = {}
    prior = previous.get("pids") or {}
    page = os.sysconf("SC_PAGE_SIZE")
    counts = dict.fromkeys(_STATES.values(), 0)
    counts.update(threads=0, total=0)
    tops = {k: [] for k in ("ram", "threads", "cpu", "read", "write")}
    hidden = visible = 0
    names = {"blocked": {}, "zombie": {}}
    try:
        dirs = list(_PROC.iterdir())
    except OSError:
        return {}
    for directory in dirs:
        pid = directory.name
        if not pid.isdecimal():
            continue
        try:
            # comm (campo 2) può contenere parentesi, spazi e perfino newline.
            stat = (directory / "stat").read_text(errors="replace")
            comm, _, rest = stat.partition("(")[2].rpartition(")")
            fields = rest.split()  # a partire dallo stato, campo 3
            threads, rss = int(fields[17]), int(fields[21]) * page
            cpu, start = int(fields[11]) + int(fields[12]), int(fields[19])
        except (OSError, ValueError, IndexError):
            continue  # processo terminato o non visibile
        counts["total"] += 1
        counts["threads"] += threads
        if fields[0] in _STATES:
            counts[_STATES[fields[0]]] += 1
        name = re.sub(r"[^a-zA-Z0-9_@.+:/-]", "_", comm[:64])
        label = f"{name} ({pid})"
        group = names.get(_STATES.get(fields[0]))
        if group is not None:
            group[name] = group.get(name, 0) + 1
        tops["ram"].append((rss, label))
        tops["threads"].append((threads, label))
        sample = snapshot[pid] = [start, cpu, *_io(directory)]
        if sample[2] is None:
            hidden += 1
        else:
            visible += 1
        old = prior.get(pid) if isinstance(prior, dict) else None
        if not (
            elapsed and isinstance(old, list) and len(old) == 4 and old[0] == start
        ):
            continue
        for i, key in enumerate(("cpu", "read", "write"), 1):
            value = _delta(sample[i], old[i])
            if value is not None:
                value = (
                    round(100 * value / (ticks * elapsed), 2)
                    if key == "cpu"
                    else value / elapsed
                )
                tops[key].append((value, label))
    if not counts["total"]:
        return {}
    for key, group in names.items():
        if group:
            rows = heapq.nlargest(5, group.items(), key=lambda x: x[1])
            counts[key + "_names"] = ", ".join(
                n if c == 1 else f"{n} ×{c}" for n, c in rows
            )
    cgroups = None
    if hidden > visible:
        # Senza root /proc/PID/io degli altri utenti non è leggibile: si passa ai servizi.
        tops.update(_cgroup_io(previous, current, elapsed))
        cgroups = bool(current.get("cgio"))
    for key, rows in tops.items():
        if rows:
            fmt = (
                (lambda v: f"{v}%")
                if key == "cpu"
                else _rate
                if key in ("read", "write")
                else str
            )
            counts["top_" + key] = "\n".join(
                f"{name} {fmt(value)}" for value, name in heapq.nlargest(10, rows)
            )
        elif key in ("read", "write") and cgroups is False:
            counts["top_" + key] = (
                "N/D · l'I/O per processo richiede root: abilita DefaultIOAccounting=yes "
                "in systemd per vederlo per servizio"
            )
        elif key in ("read", "write") and cgroups and elapsed:
            counts["top_" + key] = "Nessuna attività su disco locale nel minuto"

    return counts


_SHOW = ("systemctl", "--no-pager", "show")
_UNIT = re.compile(r"[a-zA-Z0-9_@:.+-]+\.(?:service|mount|timer)")


def _run(*args):
    try:
        result = subprocess.run(
            args,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            stdin=subprocess.DEVNULL,
            timeout=4,
            encoding="utf-8",
            errors="replace",
            env={"LC_ALL": "C", "PATH": "/usr/bin:/bin"},
        )
        if result.returncode == 0:
            return result.stdout
    except (OSError, subprocess.TimeoutExpired):
        pass
    return None


def _props(block):
    return dict(line.split("=", 1) for line in block.splitlines() if "=" in line)


def _number(raw):
    if raw and raw.isdecimal() and len(raw) <= 20 and int(raw) < 2**64 - 1:
        return int(raw)
    return None


def _valid(name):
    return isinstance(name, str) and len(name) <= 255 and _UNIT.fullmatch(name)


_RESULTS = {
    "timeout": "tempo scaduto",
    "watchdog": "non rispondeva (watchdog)",
    "signal": "terminato da un segnale",
    "core-dump": "andato in crash",
    "oom-kill": "chiuso per memoria esaurita",
    "start-limit-hit": "troppi riavvii ravvicinati",
    "resources": "risorse o file mancanti",
    "dependency": "dipendenza non avviata",
}


def _why(props):
    """Motivo leggibile del fallimento di un'unità."""
    result = props.get("Result", "")
    if result == "exit-code":
        code = props.get("ExecMainStatus")  # assente per mount e timer
        return "uscito con errore " + code if code else "comando non riuscito"
    return _RESULTS.get(result, "fallito")


def _systemd(opts, previous, current, elapsed):
    manager = _props(_run(*_SHOW, "--property=SystemState,NFailedUnits") or "")
    summary = {}
    if manager.get("SystemState"):
        summary["state"] = manager["SystemState"]
    failed = _number(manager.get("NFailedUnits"))
    if failed is not None:
        summary["failed"] = failed
    data = _run(
        *_SHOW,
        "--all",
        "--property=Id,ActiveState,SubState,Type,UnitFileState,"
        "NRestarts,MemoryCurrent,CPUUsageNSec,Result,ExecMainStatus",
        "--",
        "*.service",
        "*.mount",
        "*.timer",
    )
    if data is None or (data.strip() and not re.search(r"^Id=.+", data, re.MULTILINE)):
        return summary, []
    names = opts.get("critical_services")
    if not isinstance(names, list):
        names = []
    critical = {n for n in names if _valid(n) and n.endswith(".service")}
    units = {}
    snapshot = current["units"] = {}
    prior = previous.get("units")
    for block in data.split("\n\n"):
        props = _props(block)
        name = props.get("Id")
        active, sub = props.get("ActiveState"), props.get("SubState")
        if not (_valid(name) and active and sub):
            continue
        required = name in critical
        if not required and active != "failed":
            if (
                not name.endswith(".service")
                or active == "inactive"
                or props.get("Type") == "oneshot"
                or sub == "exited"
            ):
                continue
        running = active in ("active", "reloading") and sub in (
            "running",
            "reload",
            "reloading",
        )
        unit = units[name] = dict(
            id=name,
            active=active,
            sub=sub,
            critical=int(required),
            failed=int(active == "failed"),
            down=int(required and not running),
            stuck=int(active in ("activating", "deactivating")),
        )
        if active == "failed":
            unit["why"] = _why(props)
        if props.get("UnitFileState"):
            unit["enabled"] = props["UnitFileState"]
        for field, key in (("MemoryCurrent", "ram"), ("NRestarts", "restarts")):
            value = _number(props.get(field))
            if value is not None:
                unit[key] = value
        cpu = _number(props.get("CPUUsageNSec"))
        snapshot[name] = [unit.get("restarts"), cpu]
        old = prior.get(name) if isinstance(prior, dict) else None
        if elapsed and isinstance(old, list) and len(old) == 2:
            restarts = _delta(unit.get("restarts"), old[0])
            if restarts is not None:
                summary["restarts"] = summary.get("restarts", 0) + restarts
            delta = _delta(cpu, old[1])
            if delta is not None:
                unit["cpu"] = round(delta * 100 / (1e9 * elapsed), 2)
    for name in critical - units.keys():
        units[name] = dict(
            id=name, active="not-found", critical=1, failed=0, down=1, stuck=0
        )
    summary["down"] = sum(u["down"] for u in units.values())
    summary.setdefault("failed", sum(u["failed"] for u in units.values()))
    return summary, [units[name] for name in sorted(units)]


_LIMIT = 500


def _cursor(value):
    return isinstance(value, str) and re.fullmatch(r"[!-~]{1,512}", value)


def _journal(previous, current):
    # Cursore inclusivo per distinguere una coda vuota da un journal inaccessibile.
    cursor = previous.get("cursor")
    if _cursor(cursor):
        current["cursor"] = cursor
        position = ["--cursor=" + cursor, f"--lines={_LIMIT + 1}"]
    else:
        position = [f"--lines={_LIMIT}"]
    data = _run(
        "journalctl",
        "--system",
        "--no-pager",
        "--output=json",
        "--output-fields=MESSAGE,PRIORITY,_TRANSPORT,SYSLOG_IDENTIFIER,_PID",
        *position,
    )
    if not data:
        return None
    events = []
    cutoff = 0 if _cursor(cursor) else time.time() - 60
    switched = previous.get("syslog_time")
    if isinstance(switched, (int, float)):
        cutoff = max(cutoff, switched)
    last = None
    seen = set()
    for line in data.split("\n"):
        try:
            record = json.loads(line)
            if not isinstance(record, dict) or not _cursor(record.get("__CURSOR")):
                continue
            stamp = int(record["__REALTIME_TIMESTAMP"]) / 1e6
        except (ValueError, KeyError, TypeError, RecursionError, OverflowError):
            continue
        key = record["__CURSOR"]
        if key in seen:
            continue
        seen.add(key)
        last = key
        if last == cursor or not cutoff <= stamp < 253402300800:  # anno <= 9999
            continue
        message = record.get("MESSAGE")
        events.append(
            (
                stamp,
                message[:4096] if isinstance(message, str) else "",
                record.get("PRIORITY"),
                record.get("_TRANSPORT"),
                str(record.get("SYSLOG_IDENTIFIER") or "")[:64],
                str(record.get("_PID") or "")[:16],
            )
        )
        if len(events) >= _LIMIT:
            break
    if last is None:
        return None
    current["cursor"] = last
    return events


_LOGS = (Path("/var/log/syslog"), Path("/var/log/messages"))
_SYSLOG_TAG = re.compile(r"\s([\w.@-]{1,64})(?:\[(\d{1,10})\])?:\s")
_MAX_BYTES = 256 * 1024


def _log_time(text, now):
    try:
        stamp = datetime.fromisoformat(text[:48].split()[0].replace("Z", "+00:00"))
        if stamp.tzinfo:
            return stamp.timestamp()
    except (ValueError, IndexError, OSError, OverflowError):
        pass
    return now


def _syslog(previous, current):
    now = time.time()
    old = previous.get("syslog")
    for path in _LOGS:
        try:
            with _open_local(path) as f:
                info = os.fstat(f.fileno())
                if not stat.S_ISREG(info.st_mode):
                    continue
                identity = [info.st_dev, info.st_ino]
                offset = info.st_size  # primo accesso: stabilisce solo la posizione
                if isinstance(old, list) and len(old) == 3 and type(old[2]) is int:
                    offset = (
                        old[2]
                        if old[:2] == identity and 0 <= old[2] <= info.st_size
                        else 0
                    )
                f.seek(offset)
                data = f.read(_MAX_BYTES)
        except OSError:
            continue
        events = []
        # Una riga incompleta resta sul file per il ciclo seguente.
        for raw in data.split(b"\n", _LIMIT)[:-1]:
            offset += len(raw) + 1
            message = raw[:4096].decode("utf-8", "replace")
            tag = _SYSLOG_TAG.search(message[:160])
            ident, pid = (tag[1], tag[2] or "") if tag else ("", "")
            events.append((_log_time(message, now), message, None, None, ident, pid))
        if not events and len(data) == _MAX_BYTES:
            offset += len(data)  # evita di rimanere bloccati su una riga enorme
        current.pop("cursor", None)
        current.update(syslog=[*identity, offset], syslog_time=now)
        return events
    return None


# Solo frammenti letterali ammessi: mai catture libere o contesto del messaggio.
_EVENTS = {
    "oom": r"out of memory|oom-kill(?:er)?|oom_reaper|killed process|oom kill",
    "hardware": r"hardware error|machine check|uncorrected error|edac mc|thermal trip|overheat",
    "storage": r"i/o error|blk_update_request|ext[234]-fs error|btrfs error|xfs corruption|"
    r"filesystem error|read-only file system|no space left on device|medium error|"
    r"ata bus error|nvme timeout|degraded array",
    "auth": r"failed password|failed publickey|authentication failure|authentication failed|"
    r"invalid user|account locked|maximum authentication attempts|pam_auth_err",
    "crash": r"segfault|segmentation fault|core dumped|dumped core|fatal signal|"
    r"general protection fault",
    "service": r"failed to start|failed with result|main process exited|start request repeated|"
    r"watchdog timeout|scheduled restart job|failed to mount|dependency failed",
    "network": r"link (?:is )?down|lost carrier|carrier lost|network is unreachable|"
    r"no route to host|netdev watchdog|dhcp timeout|"
    r"temporary failure in name resolution",
    "kernel": r"kernel panic|kernel bug|oops:|soft lockup|hard lockup|hung task|"
    r"blocked for more than",
}
_PATTERNS = [(key, re.compile(expr)) for key, expr in _EVENTS.items()]


_LABELS = {
    "oom": "Memoria esaurita",
    "hardware": "Hardware",
    "storage": "Disco",
    "auth": "Accesso",
    "crash": "Crash",
    "service": "Servizio",
    "network": "Rete",
    "kernel": "Kernel",
    "warning": "Avviso kernel",
    "error": "Errore",
    "critical": "Critico",
}
_SECRET = re.compile(
    r"(?i)\b(pass(?:word|wd)?|pwd|secret|token|api[_-]?key|auth(?:orization)?|key)"
    r"(\s*[=:]\s*|\s+)(\S+)"
)
_BLOB = re.compile(r"[A-Za-z0-9+/_=-]{32,}")


def _clean(message):
    """Testo leggibile del messaggio, senza segreti evidenti né sequenze lunghe."""
    text = " ".join("".join(c if c.isprintable() else " " for c in message).split())
    text = _SECRET.sub(
        lambda m: m.group(1) + "=***" if m.group(2).strip() else m.group(0), text
    )
    text = _BLOB.sub("…", text)
    return text[:180] + ("…" if len(text) > 180 else "")


def _report(events, messages):
    if events is None:
        return {"ok": 0, "summary": "Journal non disponibile"}
    result = dict.fromkeys(_EVENTS, 0)
    result.update(ok=1, total=len(events), critical=0, warning=0, error=0)
    lines = []
    for stamp, message, priority, transport, *_ in events:
        critical = priority in ("0", "1", "2")
        result["critical"] += int(critical)
        text = message.lower()
        for category, regex in _PATTERNS:
            if regex.search(text):
                break
        else:
            if transport == "kernel" and (critical or priority in ("3", "4")):
                category = "critical" if critical else "warning"
            elif critical:
                category = "critical"
            elif priority == "3":
                category = (
                    "error"  # errore generico di un servizio o di un'applicazione
                )
            else:
                continue
        if category != "critical":
            result[category] += 1
        line = (
            time.strftime("%d/%m %H:%M:%S", time.localtime(stamp))
            + " · "
            + _LABELS[category]
        )
        if messages and message:
            line += " · " + _clean(message)
        lines.append(line)
    if lines:
        result["lines"] = "\n".join(lines[-20:])
    counts = [
        f"{_LABELS[k].lower()} {result[k]}"
        for k in ("critical", *_EVENTS, "warning", "error")
        if result[k]
    ]
    if len(events) == _LIMIT:
        counts.append("limite di lettura raggiunto")
    result["summary"] = f"Eventi letti: {len(events)}" + (
        " · " + ", ".join(counts) if counts else " · nessun errore"
    )
    return result


# --- Accessi falliti: tentativi reali (non righe di log), finestre mobili 5 min / 1 h / 24 h --------------

# Un tentativo produce più righe (sshd "Failed password" + PAM "authentication failure" + "Invalid user"):
# si raggruppa per processo e si conta il massimo, così un tentativo vale 1.
_AUTH_FAILED = (
    re.compile(
        r"failed (?:password|publickey|keyboard-interactive(?:/pam)?|none) for (?:invalid user )?(\S+) from (\S+)"
    ),
    re.compile(r"failed login \(\d+\) on '[^']*'(?: from '([^']*)')? for '([^']*)'"),
    re.compile(r"failed su \(to (\S+)\) (\S+) on"),
    re.compile(r"authentication failure; rhost=(\S+) user=(\S+)"),
)
_AUTH_SUDO = re.compile(r"(?:^|:\s)(\d{1,3}) incorrect password attempts?")
_AUTH_INVALID = re.compile(r"^invalid user (\S*) from (\S+)")
_AUTH_PAM = re.compile(
    r"pam_[\w-]+\(([\w.@-]+):auth\): authentication failure(?:;.*?rhost=(\S*))?(?:.*?\buser=(\S+))?"
)
_SAFE = re.compile(r"[^A-Za-z0-9._@:%+>-]")
_AUTH_KEEP = 86400


def _who(value):
    value = _SAFE.sub("", value or "")[:64]
    return value[7:] if value.startswith("::ffff:") else value


def _service(ident, pam):
    name = (pam or ident or "").lower()
    if name.startswith("sshd"):
        return "SSH"
    if name.startswith(("pvedaemon", "pveproxy", "proxmox")):
        return "web Proxmox"
    if name in ("login", "agetty"):
        return "console"
    return _SAFE.sub("", name)[:24] or "sconosciuto"


def _parse_auth(text):
    """(tipo, utente, origine) di una riga di accesso fallito, oppure None."""
    for n, regex in enumerate(_AUTH_FAILED):
        m = regex.search(text)
        if m:
            if n == 0:
                return "failed", m[1], m[2]
            if n == 1:
                return "failed", m[2], m[1] or "locale"
            if n == 2:
                return "failed", m[2] + ">" + m[1], "locale"
            return "failed", m[2], m[1]
    m = _AUTH_SUDO.search(text)
    if m:
        return "sudo", int(m[1]), None
    m = _AUTH_INVALID.search(text)
    if m:
        return "invalid", m[1], m[2]
    m = _AUTH_PAM.search(text)
    if m:
        return "pam", m[3] or "", m[2] or "", m[1]
    return None


def _access(events, previous, current, messages):
    """Conta i tentativi di accesso falliti e mantiene lo storico per finestre mobili."""
    now = time.time()
    if events is None:
        return {
            "ok": 0,
            "last": "Log non leggibili: reinstalla il collector con --with-journal",
        }
    groups = {}
    for stamp, message, _priority, _transport, *extra in events:
        text = message.lower()
        if (
            "fail" not in text
            and "invalid user" not in text
            and "incorrect password" not in text
        ):
            continue
        found = _parse_auth(text)
        if not found:
            continue
        ident = extra[0] if extra else ""
        pid = extra[1] if len(extra) > 1 else ""
        key = (ident or "?") + ":" + (pid or str(int(stamp)))
        g = groups.setdefault(
            key,
            {
                "failed": 0,
                "pam": 0,
                "invalid": 0,
                "stamp": stamp,
                "ident": ident,
                "user": "",
                "src": "",
                "pam_service": "",
            },
        )
        kind, user, src = found[0], found[1], found[2]
        if kind == "sudo":
            g["failed"] += user
            user = ""
        else:
            g[kind] += 1
        if kind == "pam":
            g["pam_service"] = found[3]
        if user and (not g["user"] or kind == "failed"):
            g["user"] = str(user)
        if src and (not g["src"] or kind == "failed"):
            g["src"] = src
        g["stamp"] = max(g["stamp"], stamp)
    # Righe dello stesso tentativo divise tra due cicli: si sottrae quanto già contato.
    before = (
        previous.get("auth_pids") if isinstance(previous.get("auth_pids"), dict) else {}
    )
    seen = {}
    attempts = []
    for key, g in groups.items():
        old = (
            before.get(key)
            if isinstance(before.get(key), list) and len(before.get(key)) == 3
            else [0, 0, 0]
        )
        old = [x if isinstance(x, int) and x >= 0 else 0 for x in old]
        merged = [
            old[0] + g["failed"],
            old[1] + g["pam"],
            min(1, old[2] + g["invalid"]),
        ]
        new = max(merged) - max(old)
        seen[key] = merged
        if new > 0:
            attempts.append((g, new))
    current["auth_pids"] = dict(list(seen.items())[-300:])
    buckets = (
        previous.get("auth_min") if isinstance(previous.get("auth_min"), dict) else {}
    )
    minute_now = int(now // 60)
    counts = {
        k: v
        for k, v in buckets.items()
        if isinstance(k, str)
        and k.isdecimal()
        and isinstance(v, int)
        and 0 < v
        and minute_now - int(k) < _AUTH_KEEP // 60
    }
    recent = (
        previous.get("auth_list")
        if messages and isinstance(previous.get("auth_list"), list)
        else []
    )
    recent = [
        r
        for r in recent
        if isinstance(r, list)
        and len(r) == 4
        and isinstance(r[0], (int, float))
        and now - r[0] < _AUTH_KEEP
    ]
    for g, n in attempts:
        minute = str(int(min(g["stamp"], now) // 60))
        counts[minute] = counts.get(minute, 0) + n
        if messages:
            service = _service(g["ident"], g["pam_service"])
            remote = service in ("SSH", "web Proxmox")
            row = [
                round(g["stamp"]),
                _who(g["user"]) or "?",
                _who(g["src"]) or ("?" if remote else "locale"),
                service,
            ]
            recent.extend([row] * min(n, 20))
    current["auth_min"] = counts
    if messages:
        current["auth_list"] = recent[-300:]

    def window(seconds):
        return sum(v for k, v in counts.items() if minute_now - int(k) < seconds // 60)

    result = {
        "ok": 1,
        "recent": window(300),
        "hour": window(3600),
        "day": window(_AUTH_KEEP),
    }
    if not messages:
        result["last"] = (
            "dettagli disattivati (journal_messages=false)"
            if result["day"]
            else "nessun tentativo fallito nelle ultime 24 ore"
        )
        return result
    if recent:
        stamp, user, src, service = recent[-1]
        result["last"] = (
            time.strftime("%d/%m %H:%M", time.localtime(stamp))
            + f" · utente {user} da {src} · {service}"
        )
        # Per origine (indirizzo e servizio): uno scanner prova molti nomi utente dallo stesso indirizzo.
        top = collections.Counter((r[2], r[3]) for r in recent).most_common(8)
        parts = []
        for (src, service), count in top:
            users = list(
                dict.fromkeys(
                    r[1] for r in reversed(recent) if r[2] == src and r[3] == service
                )
            )
            names = ", ".join(users[:3]) + (
                f" e altri {len(users) - 3}" if len(users) > 3 else ""
            )
            parts.append(f"{src} ({service}) ×{count}: {names}")
        result["top"] = " · ".join(parts)
    else:
        result["last"] = "nessun tentativo fallito nelle ultime 24 ore"
        result["top"] = "—"
    return result


def collect(config):
    """Restituisce un campione; una sola istanza per directory di stato."""
    opts = config.get("ops", {})
    if not isinstance(opts, dict):
        opts = {}
    directory = opts.get("state_dir", "/var/lib/zaick-linux")
    path = None
    if (
        isinstance(directory, (str, Path))
        and "\x00" not in str(directory)
        and Path(directory).is_absolute()
    ):
        path = Path(directory) / "ops.json"
    previous = _load(path) if path else {}
    try:
        boot = (_PROC / "sys/kernel/random/boot_id").read_text().strip()
    except OSError:
        boot = None
    now = time.monotonic()
    current = {"boot": boot, "time": now}
    then = previous.get("time")
    elapsed = 0
    if (
        boot
        and boot == previous.get("boot")
        and isinstance(then, (int, float))
        and 0 <= then < now
    ):
        elapsed = now - then
    result = {"process": _processes(previous, current, elapsed)}
    result["systemd"], result["services"] = _systemd(opts, previous, current, elapsed)
    events = _journal(previous, current)
    if events is None and opts.get("syslog_fallback") is True:
        events = _syslog(previous, current)
    messages = opts.get("journal_messages", True) is not False
    journal = result["journal"] = _report(events, messages)
    result["access"] = _access(events, previous, current, messages)
    if "syslog" in current:
        journal.pop("critical", None)  # i log testuali non garantiscono la priorità
        journal["summary"] = "syslog: " + journal["summary"]
    if path is None or not _save(path, current):
        result["journal"] = {"ok": 0, "summary": "Stato non scrivibile"}
        result["access"] = {"ok": 0, "last": "Stato non scrivibile"}
    return result
