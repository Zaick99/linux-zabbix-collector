"""Optional, unprivileged metrics for the zaick-linux agent."""

from collections import Counter
import http.client
import ipaddress
import json
import os
from pathlib import Path
import queue
import re
import socket
import ssl
import stat
import subprocess
import sys
import tempfile
import threading
import time

CHECK_BUDGET = 3.0
ROOT = Path("/")
STATUS_DIR = Path("/var/lib/zaick-linux-status")
ENV = {"LC_ALL": "C", "PATH": "/usr/bin:/bin", "HOME": "/nonexistent"}


def _items(items):
    seen = set()
    if not isinstance(items, list):
        return
    for item in items:
        name = item.get("id") if isinstance(item, dict) else None
        if (isinstance(name, str) and re.fullmatch(r"[-a-zA-Z0-9._:+]{1,128}", name)
                and name not in seen):
            seen.add(name)
            yield item


def _uint(value):
    return type(value) is int and 0 <= value < 2 ** 64


def _fields(data, integers=(), numbers=(), flags=()):
    row = {}
    for key in integers:
        if _uint(data.get(key)):
            row[key] = data[key]
    for key in numbers:
        value = data.get(key)
        if _uint(value) or (type(value) is float and 0 <= value < 2 ** 64):
            row[key] = value
    for key in flags:
        if _uint(data.get(key)) and data[key] <= 1:
            row[key] = data[key]
    return row


def _detail(row, data):
    detail = data.get("detail")
    if isinstance(detail, str) and detail.isprintable() and detail:
        row["detail"] = detail[:240]


def _status(name, max_age=None):
    # Only dedicated status files, never arbitrary paths or links/FIFOs.
    if not isinstance(name, str) or not re.fullmatch(r"[A-Za-z0-9_+-][-.A-Za-z0-9_+]{0,119}\.json", name):
        return {}
    limit = 1024 * 1024
    try:
        fd = os.open(STATUS_DIR / name, os.O_RDONLY | os.O_NONBLOCK | os.O_NOFOLLOW)
        with os.fdopen(fd, "rb") as stream:
            info = os.fstat(fd)
            if not stat.S_ISREG(info.st_mode) or info.st_mode & 0o022 or info.st_size > limit:
                return {}
            if max_age is not None and not 0 <= time.time() - info.st_mtime <= max_age:
                return {}
            payload = stream.read(limit + 1)
            if len(payload) <= limit:
                data = json.loads(payload)
                if isinstance(data, dict):
                    return data
    except (OSError, ValueError, RecursionError):
        pass
    return {}


def _backup(item):
    data = _status(item.get("file"))
    row = _fields(data, ("size", "failures"), ("duration",), ("ok",))
    if "duration" in row:
        row["duration"] = int(row["duration"])  # Zabbix: unsigned seconds
    _detail(row, data)
    last, now = data.get("last_good"), int(time.time())
    if _uint(last) and 0 < last <= now:
        row["age"] = now - last
        limit = item.get("max_age")
        if _uint(limit) and row["age"] > limit:
            row["ok"] = 0
    elif "max_age" in item and row.get("ok") == 1:
        del row["ok"]
    if row:
        return {"id": item["id"], **row}


def collect(config):
    """Only passive host signals by default; all probe targets are explicit."""
    options = config.get("extras", {})
    if not isinstance(options, dict):
        return {}
    result = {}
    backups = [row for item in _items(options.get("backups")) if (row := _backup(item))]
    if backups:
        result["backups"] = backups
    docker = options.get("containers")
    if isinstance(docker, dict):
        rows = list(_containers(docker))
        if rows:
            result["containers"] = rows
    pve = options.get("proxmox", {})
    if isinstance(pve, dict) and pve.get("enabled", True) is not False and ROOT == Path("/"):
        state_path = Path(config.get("ops", {}).get("state_dir", "/var/lib/zaick-linux")) / "guests.json"
        try:
            state = json.loads(state_path.read_text())
        except (OSError, ValueError):
            state = {}
        now = int(time.time())
        guests, sample = _proxmox_guests(state if isinstance(state, dict) else {}, now)
        if guests:
            result.setdefault("containers", []).extend(guests)
        if sample:
            try:
                tmp = state_path.with_suffix(".tmp")
                tmp.write_text(json.dumps({"guests": sample}))
                os.replace(tmp, state_path)
            except OSError:
                pass
        vz = _vzdump(now)
        if vz:
            result.setdefault("backups", []).extend(vz)
    checks = _checks(options.get("checks"))
    if checks:
        result["checks"] = checks
    maintenance = options.get("maintenance", {})
    if isinstance(maintenance, dict) and (row := _maintenance(maintenance)):
        result["maintenance"] = row
    security = options.get("security", {})
    if isinstance(security, dict) and (row := _security(security)):
        result["security"] = row
    return result


def _cached(options, default, seconds):
    ttl = options.get("max_age", seconds)
    if not _uint(ttl):
        return {}
    return _status(options.get("file", default), ttl)


def _containers(options):
    data = _cached(options, "docker.json", 900)
    allowed = options.get("allow_stopped")
    for item in _items(data.get("containers")):
        name, state = item["id"], item.get("state")
        if not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_.-]*", name):
            continue
        if state not in ("running", "paused", "restarting", "dead", "created", "exited", "removing"):
            continue
        row = _fields(item, ("restarts", "ram", "rx", "tx", "read", "write"),
                      ("cpu", "pused"), ("oom",))
        if item.get("health") in ("healthy", "unhealthy", "starting", "none"):
            row["health"] = item["health"]
        expected = state in ("exited", "created", "paused") and isinstance(allowed, list) and name in allowed
        bad = ((state != "running" and not expected) or row.get("health") == "unhealthy"
               or row.get("oom") == 1)
        yield {"id": name, "state": state, "bad": int(bad), **row}


def _ubuntu_counts(ttl):
    path = ROOT / "var/lib/update-notifier/updates-available"
    try:
        if not _uint(ttl) or not 0 <= time.time() - path.stat().st_mtime <= ttl:
            return {}
        with path.open("rb") as stream:
            text = stream.read(8192)
    except OSError:
        return {}
    total = re.search(rb"(?m)^([0-9]{1,9}) updates? can be applied immediately\.", text)
    security = re.search(rb"(?m)^([0-9]{1,9}) of these updates (?:is|are) (?:a )?(?:standard )?security updates?\.", text)
    if not total:
        return {}
    row = {"updates": int(total[1])}
    if security and int(security[1]) <= row["updates"]:
        row["security"] = int(security[1])
    return row


def _apt_parse(text, lists_age=None):
    """Conta i pacchetti da una simulazione apt-get, senza privilegi."""
    installs = [line for line in text.splitlines() if line.startswith("Inst ")]
    security = [line for line in installs if re.search(r"\(.*securi", line, re.I)]
    row = {"updates": len(installs), "security": len(security)}
    note = f"{len(installs)} aggiornamenti disponibili, {len(security)} di sicurezza"
    if lists_age is not None:
        hours = int(lists_age // 3600)
        note += f"; elenco pacchetti aggiornato {hours} h fa" if hours < 48 else \
            f"; elenco pacchetti vecchio di {hours // 24} giorni: esegui apt update"
    row["detail"] = note
    return row


def _apt_counts():
    if ROOT != Path("/") or not Path("/usr/bin/apt-get").is_file():
        return {}
    try:
        done = subprocess.run(["/usr/bin/apt-get", "-s", "-q", "-o", "Debug::NoLocking=1", "dist-upgrade"],
                              capture_output=True, text=True, errors="replace", timeout=90,
                              env=ENV, stdin=subprocess.DEVNULL)
    except (OSError, subprocess.SubprocessError):
        return {}
    if done.returncode != 0:
        return {}
    try:
        stamps = [p.stat().st_mtime for p in Path("/var/lib/apt/lists").glob("*Release")]
        age = time.time() - max(stamps) if stamps else None
    except OSError:
        age = None
    return _apt_parse(done.stdout, age)


def _maintenance(options):
    data = _cached(options, "updates.json", 86400)
    row = _fields(data, ("updates", "security"), flags=("reboot",))
    _detail(row, data)
    if not data and "file" not in options:
        row.update(_ubuntu_counts(options.get("max_age", 86400)) or _apt_counts())
    try:
        kernels = [p.name[8:] for p in (ROOT / "boot").glob("vmlinuz-*")
                   if re.fullmatch(r"vmlinuz-\d+\.\d+[-.a-zA-Z0-9_+]*", p.name) and p.is_file()]
        if kernels:
            row["kernel"] = max(kernels, key=lambda v: [int(x) if x.isdigit() else x
                                                         for x in re.split(r"(\d+)", v)])
    except OSError:
        pass
    reasons = []
    try:
        if (ROOT / "run/reboot-required").exists():
            row["reboot"] = 1
            pkgs = []
            try:
                for line in (ROOT / "run/reboot-required.pkgs").read_text(errors="replace").split():
                    if re.fullmatch(r"[a-z0-9][a-z0-9.+-]{0,80}", line) and line not in pkgs:
                        pkgs.append(line)
            except OSError:
                pass
            reasons.append("pacchetti aggiornati: " + ", ".join(pkgs[:6]) + (" …" if len(pkgs) > 6 else "")
                           if pkgs else "segnalato dal sistema (/run/reboot-required)")
        elif (ROOT / "etc/debian_version").is_file():
            row.setdefault("reboot", 0)
    except OSError:
        pass
    running = os.uname().release if ROOT == Path("/") else None
    if running and row.get("kernel") and row["kernel"] != running:
        reasons.append(f"kernel installato {row['kernel']}, in esecuzione {running}")
    if reasons:
        note = "Riavvio consigliato · " + " · ".join(reasons)
        row["detail"] = (row["detail"] + " · " + note if row.get("detail") else note)[:240]
    return row


def _listening():
    ports = set()
    try:
        for name in ("tcp", "tcp6"):
            path = ROOT / "proc/net" / name
            if name == "tcp6" and not path.exists():
                continue
            with path.open("rb") as stream:
                next(stream)
                for i, line in enumerate(stream):
                    if i >= 65536:
                        return None
                    columns = line.split()
                    if columns[3] == b"0A":
                        ports.add(int(columns[1].split(b":")[1], 16))
        return ports
    except (OSError, ValueError, IndexError, StopIteration):
        return None


def _policy(row, ports, policy):
    if not isinstance(policy, dict):
        return
    violations = []
    limit = policy.get("max_uid0")
    if _uint(limit):
        violations.append(row["uid0"] > limit if "uid0" in row else None)
    if policy.get("require_firewall") is True:
        violations.append(row["firewall"] != "active" if "firewall" in row else None)
    if policy.get("require_mac") is True:
        violations.append(row["mac"] not in ("SELinux enforcing", "AppArmor enabled")
                          if "mac" in row else None)
    allowed = policy.get("allowed_tcp")
    if isinstance(allowed, list) and all(_port(p) for p in allowed):
        violations.append(not ports.issubset(allowed) if ports is not None else None)
    if any(violations):
        row["bad"] = 1
    elif violations and None not in violations:
        row["bad"] = 0


def _port(value):
    return _uint(value) and 1 <= value <= 65535


_FIREWALLS = ("nftables", "ufw", "firewalld", "netfilter-persistent", "iptables", "pve-firewall", "shorewall")


def _firewall_units():
    """Servizi firewall attivi secondo systemd; le regole richiedono root e non sono lette."""
    if ROOT != Path("/"):
        return None
    active = []
    for unit in _FIREWALLS:
        try:
            done = subprocess.run(["systemctl", "is-active", "--quiet", unit + ".service"],
                                  env=ENV, timeout=3, stdin=subprocess.DEVNULL,
                                  stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except (OSError, subprocess.SubprocessError):
            return None
        if done.returncode == 0:
            active.append(unit)
    return active


def _security(options):
    data = _cached(options, "firewall.json", 900)
    row = {}
    if data.get("firewall") in ("active", "inactive"):
        row["firewall"] = data["firewall"]
        _detail(row, data)
    elif "file" not in options and (units := _firewall_units()) is not None:
        row["firewall"] = "active" if units else "inactive"
        row["detail"] = ("Firewall attivo: " + ", ".join(units) if units else
                         "Nessun servizio firewall attivo sulla macchina (può essere gestito da Proxmox o dal router)")
    try:
        with (ROOT / "etc/passwd").open("rb") as stream:
            ids = [line.split(b":", 3)[2] for line in stream if line.count(b":") >= 3]
            if ids:
                row["uid0"] = sum(bool(uid) and not uid.strip(b"0") for uid in ids)
    except OSError:
        pass
    for path, mapping in (("sys/fs/selinux/enforce", {b"1": "SELinux enforcing", b"0": "SELinux permissive"}),
                          ("sys/module/apparmor/parameters/enabled", {b"Y": "AppArmor enabled", b"N": "AppArmor disabled"})):
        try:
            row["mac"] = mapping[(ROOT / path).read_bytes().strip()]
            break
        except (OSError, KeyError):
            continue
    ports = _listening()
    if ports is not None:
        summary = ",".join(map(str, sorted(ports)[:64])) or "none"
        row["ports"] = "tcp: " + summary + (",..." if len(ports) > 64 else "")
    _policy(row, ports, options.get("policy"))
    return row


def _process_names():
    names = Counter()
    try:
        for pid in (ROOT / "proc").iterdir():
            if pid.name.isdecimal():
                try:
                    names[(pid / "comm").read_bytes().rstrip(b"\n")] += 1
                except OSError:
                    continue
    except OSError:
        pass
    return names


def _checks(items):
    names = None
    rows = {}
    done = queue.Queue()
    pending = 0
    deadline = time.monotonic() + CHECK_BUDGET

    def run(target):
        done.put((target["id"], _probe(target)))

    for item in _items(items):
        kind = item.get("kind")
        if kind == "process":
            name = item.get("name")
            low, high = item.get("min", 1), item.get("max", 2 ** 64 - 1)
            if not (isinstance(name, str) and name.isprintable() and 0 < len(name) <= 15
                    and _uint(low) and _uint(high) and low <= high):
                continue
            if names is None:
                names = _process_names()
            if names:
                count = names[name.encode()]
                rows[item["id"]] = {"kind": kind, "state": f"count={count}",
                                    "ok": int(low <= count <= high)}
        elif kind in ("http", "tcp", "dns", "tls", "ping") and pending < 16:
            # Socket timeouts do not bound libc resolution. Never join a stuck resolver.
            try:
                threading.Thread(target=run, args=(item,), daemon=True).start()
            except RuntimeError:
                continue
            rows[item["id"]] = {"kind": kind, "state": "timeout", "ok": 0}
            pending += 1
    for _ in range(pending):
        try:
            name, result = done.get(timeout=max(0, deadline - time.monotonic()))
        except queue.Empty:
            break
        if result:
            rows[name].update(result)
        else:
            del rows[name]
    return [{"id": name, **row} for name, row in rows.items()]


def _host(host):
    if not isinstance(host, str) or not 1 <= len(host) <= 253:
        return False
    if ":" in host:
        try:
            return "%" not in host and bool(ipaddress.IPv6Address(host))
        except ValueError:
            return False
    label = r"[a-zA-Z0-9](?:[-a-zA-Z0-9]{0,61}[a-zA-Z0-9])?"
    return all(re.fullmatch(label, part) for part in host.removesuffix(".").split("."))


def _ping(host):
    try:
        proc = subprocess.run(["/usr/bin/ping", "-n", "-q", "-c", "3", "-i", "0.25",
                               "-w", "2", "--", host], stdout=subprocess.PIPE,
                              stderr=subprocess.DEVNULL, env=ENV, text=True, timeout=2.5)
    except OSError:
        return
    except subprocess.TimeoutExpired:
        return {"ok": 0, "state": "timeout"}
    loss = re.search(r"(\d+(?:\.\d+)?)% packet loss", proc.stdout)
    if not loss:
        return
    result = {"ok": int(proc.returncode == 0), "state": loss.group(),
              "loss": float(loss[1])}
    timing = re.search(r"= [\d.]+/([\d.]+)/[\d.]+/([\d.]+) ms", proc.stdout)
    if timing:
        result.update(ms=float(timing[1]), jitter=float(timing[2]))
    return result


def _probe(item):
    kind, host, port = item["kind"], item.get("host"), item.get("port")
    if not _host(host) or ("port" in item and not _port(port)):
        return
    if kind == "ping":
        return _ping(host)
    if kind == "http":
        https = item.get("https", False)
        if type(https) is not bool:
            return
        path = item.get("path", "/")
        if not isinstance(path, str) or not re.fullmatch(r"/(?!/)[-A-Za-z0-9._~/]{0,255}", path):
            return
    start = time.monotonic()
    try:
        if kind == "dns":
            addrs = socket.getaddrinfo(host, None, type=socket.SOCK_STREAM)
            result = {"ok": int(bool(addrs)), "state": f"addresses={len(addrs)}"}
        elif kind == "tcp" and _port(port):
            with socket.create_connection((host, port), timeout=1.5):
                result = {"ok": 1, "state": "TCP connected"}
        elif kind == "tls":
            ctx = ssl.create_default_context()
            with socket.create_connection((host, port or 443), timeout=1.5) as conn:
                with ctx.wrap_socket(conn, server_hostname=host) as sock:
                    result = {"ok": 1, "state": "TLS verified"}
                    expires = sock.getpeercert().get("notAfter")
                    if expires:
                        seconds = ssl.cert_time_to_seconds(expires) - time.time()
                        result["days"] = max(0, int(seconds // 86400))
        elif kind == "http":
            cls = http.client.HTTPSConnection if https else http.client.HTTPConnection
            connection = cls(host, port or cls.default_port, timeout=1.5)
            try:
                connection.request("GET", path)
                with connection.getresponse() as response:
                    code = response.status
                    result = {"ok": int(200 <= code < 300), "state": f"HTTP {code}"}
            finally:
                connection.close()
        else:
            return
    except (OSError, http.client.HTTPException, ValueError) as exc:
        result = {"ok": 0, "state": type(exc).__name__}
    result["ms"] = round((time.monotonic() - start) * 1000, 3)
    return result


# Standalone producer only. No configuration is loaded or passed to Docker.
def _docker(*args):
    return subprocess.check_output(
        ["/usr/bin/docker", "--host=unix:///run/docker.sock", *args],
        env=ENV, text=True, timeout=20, stderr=subprocess.DEVNULL).splitlines()


def _stats(data):
    values = {}
    for key, field in (("CPUPerc", "cpu"), ("MemPerc", "pused")):
        value = data.get(key, "")
        if re.fullmatch(r"\d+(?:\.\d+)?%", value):
            values[field] = float(value[:-1])
    for key, fields in (("MemUsage", ("ram",)), ("NetIO", ("rx", "tx")),
                        ("BlockIO", ("read", "write"))):
        for field, part in zip(fields, data.get(key, "").split("/")):
            match = re.fullmatch(r"(\d+(?:\.\d+)?)\s*([kKMGTPE]?)(i?)B", part.strip())
            if match:
                value, unit, binary = match.groups()
                power = "KMGTPE".find(unit.upper()) + 1 if unit else 0
                values[field] = round(float(value) * (1024 if binary else 1000) ** power)
    return values


def _docker_snapshot():
    ids = _docker("ps", "--all", "--quiet", "--no-trunc")
    if len(ids) > 1024 or any(not re.fullmatch(r"[0-9a-f]{64}", i) for i in ids):
        raise ValueError("Invalid or oversized Docker inventory")
    rows = {}
    if ids:
        fmt = ('{{.Id}} {{.Name}} {{.State.Status}} '
               '{{with index .State "Health"}}{{.Status}}{{else}}none{{end}} '
               '{{.State.OOMKilled}} {{.RestartCount}}')
        for line in _docker("inspect", "--type=container", "--format", fmt, *ids):
            ident, name, state, health, oom, restarts = line.split()
            rows[ident] = {"id": name.lstrip("/"), "state": state, "health": health,
                           "oom": int(oom == "true"), "restarts": int(restarts)}
        try:
            lines = _docker("stats", "--no-stream", "--no-trunc", "--format", "{{json .}}")
        except subprocess.SubprocessError:
            lines = []  # Inventory and health are still useful without counters.
        for line in lines:
            stats = json.loads(line)
            if stats["ID"] in rows:
                rows[stats["ID"]].update(_stats(stats))
    with tempfile.NamedTemporaryFile(dir=STATUS_DIR, mode="w", delete=False) as stream:
        try:
            json.dump({"containers": list(rows.values())}, stream, allow_nan=False)
            stream.flush()
            os.fchmod(stream.fileno(), 0o640)
            os.replace(stream.name, STATUS_DIR / "docker.json")
        finally:
            Path(stream.name).unlink(missing_ok=True)

def _main(args):
    if args != ["--docker-snapshot"]:
        return 2
    try:
        _docker_snapshot()
    except (OSError, ValueError, KeyError, subprocess.SubprocessError) as exc:
        print("Docker snapshot failed:", type(exc).__name__, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(_main(sys.argv[1:]))


# --- Proxmox VE: guest in esecuzione e backup vzdump, senza privilegi --------------------------

CGROUP = Path("/sys/fs/cgroup")
PVE_TASKS = Path("/var/log/pve/tasks")


def _int_file(path):
    try:
        text = path.read_text().strip()
    except OSError:
        return None
    return int(text) if text.isdecimal() else None


def _kv_file(path):
    try:
        return {k: int(v) for k, v in (line.split()[:2] for line in path.read_text().splitlines() if len(line.split()) >= 2)
                if v.isdecimal()}
    except (OSError, ValueError):
        return {}


def _io_bytes(path):
    r = w = 0
    try:
        for word in path.read_text().split():
            key, _, value = word.partition("=")
            if value.isdecimal():
                r += int(value) if key == "rbytes" else 0
                w += int(value) if key == "wbytes" else 0
    except OSError:
        return None, None
    return r, w


def _nic_bytes(prefix):
    """Byte visti dall'host sulle interfacce tap/veth del guest: rx guest = tx host."""
    rx = tx = 0
    found = False
    for nic in sorted((ROOT / "sys/class/net").glob(prefix + "i*")):
        a = _int_file(nic / "statistics/tx_bytes")
        b = _int_file(nic / "statistics/rx_bytes")
        if a is not None and b is not None:
            rx, tx, found = rx + a, tx + b, True
    return (rx, tx) if found else (None, None)


def _vm_name(scope):
    try:
        pid = (scope / "cgroup.procs").read_text().split()[0]
        args = (ROOT / "proc" / pid / "cmdline").read_bytes().split(b"\0")
        name = args[args.index(b"-name") + 1].decode(errors="replace").split(",")[0]
    except (OSError, IndexError, ValueError):
        return ""
    return name if re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,62}", name) else ""


def _ct_name(vmid):
    try:
        for line in (ROOT / "var/lib/lxc" / vmid / "config").read_text(errors="replace").splitlines():
            key, _, value = line.partition("=")
            if key.strip() == "lxc.uts.name":
                name = value.strip()
                return name if re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,62}", name) else ""
    except OSError:
        pass
    return ""


def _guests():
    """Guest Proxmox in esecuzione dai cgroup v2 (leggibili da utenti non privilegiati)."""
    found = []
    for scope in sorted((CGROUP / "qemu.slice").glob("*.scope")):
        vmid = scope.name[:-6]
        if vmid.isdecimal():
            found.append(("VM", vmid, scope, _vm_name(scope), "tap" + vmid))
    for group in sorted((CGROUP / "lxc").glob("*")):
        if group.name.isdecimal() and group.is_dir():
            found.append(("CT", group.name, group, _ct_name(group.name), "veth" + group.name))
    return found


def _proxmox_guests(state, now):
    rows, sample = [], {}
    prior = state.get("guests") if isinstance(state.get("guests"), dict) else {}
    cpus = os.cpu_count() or 1
    for kind, vmid, group, name, nic in _guests():
        gid = f"{kind} {vmid}" + (f" {name}" if name else "")
        cpu = _kv_file(group / "cpu.stat").get("usage_usec")
        ram = _int_file(group / "memory.current")
        limit = _int_file(group / "memory.max")
        oom = _kv_file(group / "memory.events").get("oom_kill")
        read, write = _io_bytes(group / "io.stat")
        rx, tx = _nic_bytes(nic)
        sample[gid] = [now, cpu, oom]
        row = {"id": gid, "state": "running"}
        for key, value in (("ram", ram), ("rx", rx), ("tx", tx), ("read", read), ("write", write)):
            if value is not None:
                row[key] = value
        if ram is not None and limit:
            row["pused"] = round(100 * ram / limit, 2)
        old = prior.get(gid)
        if isinstance(old, list) and len(old) == 3 and cpu is not None and isinstance(old[1], int) and 0 < now - old[0] < 3600:
            delta = cpu - old[1]
            if delta >= 0:
                row["cpu"] = round(100 * delta / 1e6 / (now - old[0]) / cpus, 2)
        new_oom = oom is not None and isinstance(old, list) and isinstance(old[2], int) and oom > old[2]
        row["oom"] = int(new_oom)
        row["bad"] = int(new_oom)
        rows.append(row)
    # Un guest visto prima e ora assente: spento o migrato. Resta visibile come "fermo", non è un guasto.
    for gid, old in prior.items():
        if gid not in sample and isinstance(old, list) and len(old) == 3 and now - old[0] < 7 * 86400:
            rows.append({"id": gid, "state": "exited", "bad": 0, "oom": 0})
            sample[gid] = old
    return rows, sample


_UPID = re.compile(r"^UPID:[^:]+:[0-9A-F]{8}:[0-9A-F]{8,9}:([0-9A-F]{8}):vzdump:([^:]*):[^:]+:\s+([0-9A-F]{8})\s+(.*)$")


def _vzdump(now, max_age=86400 * 8):
    """Esito dei backup vzdump per guest dal registro attività di Proxmox (se leggibile)."""
    try:
        lines = (PVE_TASKS / "index").read_text(errors="replace").splitlines()[-2000:]
    except OSError:
        return None
    results = {}
    for line in lines:
        m = _UPID.match(line)
        if not m:
            continue
        start, end, status = int(m[1], 16), int(m[3], 16), m[4].strip()
        if now - end > max_age:
            continue
        upid = line.split()[0]
        log = ""
        for sub in PVE_TASKS.glob("?"):
            try:
                log = (sub / upid).read_text(errors="replace")[-200000:]
                break
            except OSError:
                continue
        ok_ids = {x[0]: x[1] for x in re.findall(r"Finished Backup of VM (\d+) \((\d+:\d+:\d+)\)", log)}
        bad_ids = dict(re.findall(r"ERROR: Backup of VM (\d+) failed - (.{0,160})", log))
        if not ok_ids and not bad_ids and m[2].isdecimal():
            (ok_ids if status == "OK" or status.startswith("WARNINGS") else bad_ids)[m[2]] = "" if status == "OK" else status
        for vmid, duration in ok_ids.items():
            h, mi, se = map(int, duration.split(":")) if duration else (0, 0, 0)
            results.setdefault(vmid, []).append((end, True, h * 3600 + mi * 60 + se, ""))
        for vmid, error in bad_ids.items():
            results.setdefault(vmid, []).append((end, False, end - start, error))
    rows = []
    for vmid, runs in sorted(results.items()):
        runs.sort()
        good = [r for r in runs if r[1]]
        failures = 0
        for run in reversed(runs):
            if run[1]:
                break
            failures += 1
        row = {"id": "vzdump " + vmid, "failures": failures, "ok": int(runs[-1][1])}
        if good:
            row["age"] = now - good[-1][0]
            row["duration"] = good[-1][2]
        last = runs[-1]
        row["detail"] = ("Ultimo backup riuscito" if last[1] else "Ultimo backup fallito: " + last[3])[:240]
        rows.append(row)
    return rows