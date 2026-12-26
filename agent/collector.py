#!/usr/bin/env python3
"""Zaick Linux. Eseguire come zabbix, mai come root in produzione."""

import argparse, datetime, json, os, platform, re, subprocess, sys, tempfile, time
from pathlib import Path

BASE = Path("/var/lib/zaick-linux")


def text(p):
    try:
        return Path(p).read_text(errors="replace").strip()
    except OSError:
        return ""


def read(p):
    try:
        return json.loads(text(p))
    except ValueError:
        return {}


def write(path, d):
    blob = json.dumps(d, ensure_ascii=True, separators=(",", ":"), allow_nan=False)
    if len(blob) > 15000000:
        raise ValueError("Snapshot troppo grande")
    with tempfile.NamedTemporaryFile(mode="w", dir=path.parent, delete=False) as f:
        f.write(blob)
        f.flush()
    os.replace(f.name, path)


def cmd(*args):
    try:
        return subprocess.run(
            args,
            capture_output=True,
            timeout=3,
            text=True,
            errors="replace",
            env={"LC_ALL": "C", "PATH": "/usr/sbin:/usr/bin:/sbin:/bin"},
        ).stdout.strip()
    except (OSError, subprocess.TimeoutExpired):
        return ""


def sensor():
    vals = []
    for path in Path("/sys/class/hwmon").glob("hwmon*"):
        if text(path / "name") not in (
            "k10temp",
            "coretemp",
            "zenpower",
            "cpu_thermal",
            "cpu-thermal",
            "soc_thermal",
            "cpu_temp",
        ):
            continue
        for f in path.glob("temp*_input"):
            try:
                vals.append(int(text(f)) / 1000)
            except ValueError:
                pass
    if not vals:
        for p in Path("/sys/class/thermal").glob("thermal_zone*"):
            if re.search("cpu|x86_pkg_temp|soc_thermal", text(p / "type"), re.I):
                try:
                    vals.append(int(text(p / "temp")) / 1000)
                except ValueError:
                    pass
    return max((n for n in vals if -20 < n < 160), default=None)


def inventory():
    c = dict(re.findall(r"^([^:\n]+):\s*([^\n]+)", cmd("lscpu"), re.M))
    mem = dict(re.findall(r"^(\w+):\s+(\d+)", text("/proc/meminfo"), re.M))
    dmi = Path("/sys/class/dmi/id")
    osrel = dict(re.findall("^([A-Z_]+)=(.*)$", text("/etc/os-release"), re.M))
    info = dict(
        host=platform.node(),
        cpu=c.get("Model name", platform.machine()),
        arch=platform.machine(),
        kernel=platform.release(),
        os=osrel.get("PRETTY_NAME", "Linux").strip('"'),
        version=osrel.get("VERSION_ID", "").strip('"'),
        threads=os.cpu_count(),
        virt=cmd("systemd-detect-virt"),
        vendor=text(dmi / "sys_vendor"),
        model=text(dmi / "product_name"),
        serial=text(dmi / "product_serial"),
        bios=text(dmi / "bios_version"),
    )
    if "MemTotal" in mem:
        info["ram"] = int(mem["MemTotal"]) * 1024
    if c.get("Socket(s)", "").isdigit():
        info["sockets"] = int(c["Socket(s)"])
        if c.get("Core(s) per socket", "").isdigit():
            info["cores"] = info["sockets"] * int(c["Core(s) per socket"])
    info["ip"] = ", ".join(
        re.findall(r"inet6? (\S+)", cmd("ip", "-o", "addr", "show", "scope", "global"))
    )[:240]
    return {k: v for k, v in info.items() if v not in (None, "")}


def basics(config, base):
    inv = inventory()
    d = {"inventory": inv}
    # In VM e container la temperatura è quella dell'host fisico: la misura lui.
    temp = sensor() if inv.get("virt", "none") == "none" else None
    if temp is not None:
        d["cpu_temp"] = temp
    mem = dict(re.findall(r"^(\w+):\s+(\d+)", text("/proc/meminfo"), re.M))
    if "MemAvailable" in mem and "MemTotal" in mem:
        d["memory"] = 100 - 100 * int(mem["MemAvailable"]) / int(mem["MemTotal"])
    prev = read(base / "counters.json")
    now = {"time": time.monotonic()}
    elapsed = now["time"] - prev.get("time", 0)
    stat = text("/proc/stat")
    cpus = []
    for name, row in re.findall(r"^(cpu\d*) +(.*)$", stat, re.M):
        values = list(map(int, row.split()[:8]))
        total = sum(values)
        idle = values[3]
        now[name] = [total, idle]
        if name in prev and 1 < elapsed < 180 and total > prev[name][0]:
            v = round(
                max(
                    0,
                    min(
                        100,
                        100 * (1 - (idle - prev[name][1]) / (total - prev[name][0])),
                    ),
                ),
                2,
            )
            if name == "cpu":
                d["cpu"] = v
            else:
                cpus.append({"id": name, "util": v})
    if cpus:
        d["cores"] = cpus
    d["psi"] = {}
    for k in ("cpu", "memory", "io"):
        for cat, rest in re.findall(
            "^(some|full) (.*)$", text("/proc/pressure/" + k), re.M
        ):
            if k == "cpu" and cat == "full":
                continue
            for sec, val in re.findall(r"avg(\d+)=(\S+)", rest):
                d["psi"][k + "_" + cat + "_" + sec] = float(val)
    mounts = {}
    ro = 0
    for line in text("/proc/self/mounts").splitlines():
        parts = line.split()
        if len(parts) < 4:
            continue
        _, path, typ, options = parts[:4]
        path = path.replace("\\040", " ")
        if path != "/" and (
            typ
            not in (
                "ext2",
                "ext3",
                "ext4",
                "xfs",
                "zfs",
                "btrfs",
                "f2fs",
                "vfat",
                "exfat",
                "bcachefs",
                "ntfs3",
            )
            or re.match(
                r"^/(dev|sys|proc|run|snap|var/lib/(docker|kubelet|containers))(/|$)",
                path,
            )
        ):
            continue
        try:
            v = os.statvfs(path)
            used = v.f_blocks - v.f_bfree
            if used + v.f_bavail > 0:
                mounts[path] = round(100 * used / (used + v.f_bavail), 3)
            if path == "/" and "ro" in options.split(","):
                ro = 1
        except OSError:
            continue
    if config.get("role") == "nas":
        # Sul NAS i dischi dati possono riempirsi: contano quelli di sistema e le cartelle esportate.
        mounts = {k: v for k, v in mounts.items() if SYSTEM_MOUNT.match(k)}
        d["role"] = "nas"
    if mounts:
        d.update(fs=max(mounts.values()), readonly=ro)
    extra = config.get("shares", [])
    exported = shares(extra if isinstance(extra, list) else [])
    if exported:
        d["shares"] = exported
    d["missing_mounts"] = (
        ", ".join(k for k in config.get("mounts", []) if not os.path.ismount(k)) or "—"
    )
    d["missing_devices"] = (
        ", ".join(
            k for k in config.get("devices", []) if k not in os.listdir("/sys/block")
        )
        or "—"
    )
    n = {}
    rt = text("/proc/net/route")
    devs = Path("/sys/class/net")
    n["route"] = int(
        any(
            l.split()[1] == "00000000"
            for l in rt.splitlines()[1:]
            if len(l.split()) >= 2
        )
        or any(
            l.startswith("0" * 32 + " 00") and not l.endswith("lo")
            for l in text("/proc/net/ipv6_route").splitlines()
        )
    )
    d["missing_nics"] = (
        ", ".join(k for k in config.get("interfaces", []) if k not in os.listdir(devs))
        or "—"
    )
    for proto, fields in [
        ("Tcp", ["RetransSegs", "CurrEstab", "AttemptFails"]),
        ("Udp", ["InErrors"]),
    ]:
        rows = [
            l.split()
            for l in text("/proc/net/snmp").splitlines()
            if l.startswith(proto + ":")
        ]
        if len(rows) == 2:
            for k, v in zip(*rows):
                if k in fields:
                    n[k] = int(v)
    for f in ["tcp", "tcp6"]:
        tab = text("/proc/net/" + f).splitlines()[1:]
        for k, code in [("timewait", "06"), ("closewait", "08")]:
            n[k] = n.get(k, 0) + sum(
                1 for l in tab if len(l.split()) > 3 and l.split()[3] == code
            )
    try:
        nf = "/proc/sys/net/netfilter/nf_conntrack_"
        n["conntrack"] = 100 * int(text(nf + "count")) / int(text(nf + "max"))
    except (ValueError, ZeroDivisionError):
        pass
    d["network"] = n
    counters = nfs_counters(text("/proc/self/mountstats"))
    now["nfs"] = {k: v["c"] for k, v in counters.items()}
    if counters:
        d["nfs"] = nfs(prev.get("nfs", {}), counters, elapsed)
    if stat:
        m = re.search(r"^processes (\d+)", stat, re.M)
        if m:
            d["forks"] = int(m[1])
    write(base / "counters.json", now)
    return d


# Stesso elenco di {$ZAICK.FS.ALERT} nel template NAS (src/build.py).
SYSTEM_MOUNT = re.compile(r"^/(?:boot|boot/efi|efi|usr|var|var/log|tmp|opt)?$")


def unescape(path):
    return re.sub(r"\\([0-7]{3})", lambda m: chr(int(m[1], 8)), path)


def export_paths(etab, files):
    """Cartelle esportate via NFS: etab (export attivi), altrimenti /etc/exports e exports.d."""
    out = []
    for raw in [etab] if etab.strip() else files:
        for line in raw.replace("\\\n", " ").splitlines():
            m = re.match(r'^\s*(?:"(/[^"]*)"|(/\S*))', line)
            if m:
                path = unescape(m[1] or m[2])
                path = path.rstrip("/") or "/"
                if path not in out:
                    out.append(path)
    return out


def usage(path):
    v = os.statvfs(path)
    used = v.f_blocks - v.f_bfree
    total = used + v.f_bavail
    if total <= 0:
        return {}
    return {
        "pused": round(100 * used / total, 3),
        "used": used * v.f_frsize,
        "total": total * v.f_frsize,
    }


def shares(extra=()):
    """Spazio dietro le cartelle esportate: una voce per filesystem, non per cartella.

    Più cartelle sullo stesso disco o pool (es. mergerfs) si riempiono insieme: un solo allarme.
    Una cartella con quota propria ha una dimensione diversa dal suo filesystem e resta a sé.
    """
    files = [text("/etc/exports")]
    files += [text(p) for p in sorted(Path("/etc/exports.d").glob("*.exports"))]
    paths = export_paths(text("/var/lib/nfs/etab"), files)
    paths += [
        p for p in extra if isinstance(p, str) and p.startswith("/") and p not in paths
    ]
    table = {}
    for line in text("/proc/self/mounts").splitlines():
        parts = line.split()
        if len(parts) >= 3:
            table[unescape(parts[1])] = parts[2]
    rows = {}
    for path in paths:
        mount = max(
            (m for m in table if m == "/" or path == m or path.startswith(m + "/")),
            key=len,
            default="/",
        )
        # Riesportazione di un altro server: statvfs può bloccarsi se quel server non risponde.
        if re.match(r"^(nfs|cifs|smb)", table.get(mount, "")):
            continue
        try:
            whole = usage(mount)
        except OSError:
            whole = {}
        ok = 1
        try:
            space = usage(path)
        except PermissionError:
            space = whole  # zabbix non può attraversare la cartella: vale il filesystem
        except OSError:
            space, ok = whole, 0
        key = path if whole and space.get("total") != whole.get("total") else mount
        row = rows.setdefault(key, {"id": key, "ok": 1, "folders": [], **space})
        row["folders"].append(path)
        if not ok:
            row["ok"] = 0
            row.setdefault("missing", []).append(path)
    return [
        {
            **row,
            "folders": ", ".join(row["folders"])[:1000],
            **({"missing": ", ".join(row["missing"])[:1000]} if "missing" in row else {}),
        }
        for row in rows.values()
    ]


def nfs_counters(raw):
    """Contatori cumulativi per mount NFS da /proc/self/mountstats (leggibile senza root)."""
    out = {}
    current = None
    for line in raw.splitlines():
        m = re.match(r"^device (\S+) mounted on (\S+) with fstype (nfs4?)\b", line)
        if m:
            current = out[m[2].replace("\\040", " ")] = {"server": m[1], "c": [0] * 7}
            continue
        if line.startswith("device "):
            current = None
        if current is None:
            continue
        parts = line.split()
        if parts[:1] == ["bytes:"] and len(parts) >= 7:
            current["c"][0:2] = [int(parts[5]), int(parts[6])]  # server read / write
        elif parts[:1] in (["READ:"], ["WRITE:"]) and len(parts) >= 8:
            ops, timeouts, rtt = int(parts[1]), int(parts[3]), int(parts[7])
            i = 2 if parts[0] == "READ:" else 4
            current["c"][i : i + 2] = [ops, rtt]
            current["c"][6] += timeouts
    return out


def nfs(previous, current, elapsed):
    rows = []
    for mount, value in current.items():
        row = {"id": mount, "server": value["server"]}
        old = previous.get(mount) if isinstance(previous, dict) else None
        if 1 < elapsed < 900 and isinstance(old, list) and len(old) == 7:
            d = [a - b for a, b in zip(value["c"], old)]
            if min(d) >= 0:
                row.update(
                    read=int(d[0] / elapsed),
                    write=int(d[1] / elapsed),
                    timeouts=d[6],
                    read_ms=round(d[3] / d[2], 1) if d[2] else 0.0,
                    write_ms=round(d[5] / d[4], 1) if d[4] else 0.0,
                )
        rows.append(row)
    return rows


_PLAIN = [
    (r"^RAM (\d+)%$", "Memoria RAM quasi piena ({0}%)"),
    (r"^CPU (\d+)%$", "Processore al limite ({0}%)"),
    (r"^filesystem più pieno (\d+)%$", "Disco quasi pieno ({0}%)"),
    (r"^cartella NFS (.+) non disponibile$", "Cartella condivisa {0} non disponibile"),
    (r"^spazio condiviso (.+) (\d+)%$", "Spazio condiviso {0} quasi pieno ({1}%)"),
    (
        r"^pressione I/O totale (\d+)%$",
        "Sistema bloccato in attesa di disco o rete ({0}% del tempo)",
    ),
    (
        r"^pressione I/O (\d+)%$",
        "Sistema rallentato: aspetta disco o rete ({0}% del tempo)",
    ),
    (
        r"^pressione CPU (\d+)%$",
        "Processore sovraccarico: i programmi aspettano ({0}% del tempo)",
    ),
    (
        r"^pressione RAM(?: totale)? (\d+)%$",
        "Memoria insufficiente: i programmi aspettano ({0}% del tempo)",
    ),
    (r"^(\d+) unità fallite$", "{0} servizi di sistema non funzionano"),
    (r"^systemd degradato$", "Alcuni servizi di sistema non sono partiti"),
    (r"^servizio obbligatorio fermo$", "Un servizio indispensabile è fermo"),
    (
        r"^(\d+) zombie, (\d+) bloccati$",
        "Programmi bloccati ({0} zombie, {1} in attesa)",
    ),
    (r"^container (.+) anomalo$", "Container {0} con problemi"),
    (r"^(\d+) eventi critici nei log$", "Errori gravi nei log ({0})"),
    (
        r"^(\d+) memoria esaurita \(OOM\) nei log$",
        "Memoria esaurita: il sistema ha chiuso un programma",
    ),
    (r"^(\d+) errori disco nei log$", "Errori del disco nei log ({0})"),
    (r"^(\d+) errori hardware nei log$", "Errori hardware nei log ({0})"),
    (r"^(\d+) errori kernel nei log$", "Errori del sistema operativo nei log ({0})"),
    (r"^(\d+) crash applicazioni nei log$", "Programmi andati in crash ({0})"),
    (r"^SMART (.+) in errore$", "Disco {0} guasto o in avaria: sostituirlo"),
    (r"^pool (.+) degradato$", "Archivio dati {0} degradato"),
    (
        r"^NFS (.+): (\d+) timeout verso il server$",
        "Il NAS non risponde sulla condivisione {0}",
    ),
    (r"^CPU (\d+) °C$", "Processore molto caldo ({0} °C)"),
    (r"^GPU (.+) (\d+) °C$", "Scheda video {0} molto calda ({1} °C)"),
    (r"^disco (.+) (\d+) °C$", "Disco {0} molto caldo ({1} °C)"),
    (
        r"^nessuna default route$",
        "Nessun collegamento verso Internet (manca il gateway)",
    ),
    (r"^interfaccia attesa mancante: (.+)$", "Scheda di rete {0} sparita"),
    (r"^mount atteso mancante: (.+)$", "Disco o cartella {0} non montato"),
    (r"^disco atteso mancante: (.+)$", "Disco {0} sparito"),
    (
        r"^filesystem root in sola lettura$",
        "Disco di sistema in sola lettura: possibile guasto",
    ),
    (r"^test (.+) fallito$", "Controllo {0} fallito"),
    (r"^backup (.+) fallito$", "Backup {0} fallito"),
    (r"^policy di sicurezza violata$", "Regola di sicurezza non rispettata"),
    (
        r"^(\d+) accessi falliti nell'ultima ora$",
        "Qualcuno prova a entrare: {0} accessi falliti nell'ultima ora",
    ),
    (r"^(\d+) account con UID 0$", "{0} utenti con poteri di amministratore"),
]


def plain(reason):
    """Traduce il motivo tecnico in una frase comprensibile a chiunque."""
    for pattern, text in _PLAIN:
        m = re.match(pattern, reason)
        if m:
            return text.format(*m.groups())
    return reason[:1].upper() + reason[1:]


def health(f, s, required):
    """Indice 0-100: ogni gruppo vale il suo controllo peggiore, con il motivo."""
    groups = {}
    failing = []
    notes = []
    stop = False

    def rate(name, weight, checks):
        valid = [c for c in checks if c and c[0] is not None]
        if valid:
            value, why = min(valid, key=lambda c: c[0])
            groups[name] = (weight, value, why if value < 100 else "")
            failing.extend(c for c in valid if c[0] < 100 and c[1])

    def band(x, label):
        if x is None:
            return None
        value = 0 if x >= 99 else 40 if x >= 90 else 80 if x >= 75 else 100
        return (value, f"{label} {x:.0f}%")

    def pressure(x, label, limits):
        if x is None:
            return None
        value = next((v for limit, v in limits if x >= limit), 100)
        return (value, f"pressione {label} {x:.0f}%")

    def hot(x, label, warn):
        if x is None:
            return None
        value = (
            0 if x >= warn + 10 else 40 if x >= warn else 80 if x >= warn - 10 else 100
        )
        return (value, f"{label} {x:.0f} °C")

    sd = f.get("systemd", {})
    p = f.get("process", {})
    j = f.get("journal", {})
    net = f.get("network", {})
    psi = f.get("psi", {})
    some = [(50, 40), (25, 60), (10, 80)]
    full = [(25, 40), (10, 60), (5, 80)]
    if sd.get("down"):
        stop = True
        notes.append("servizio obbligatorio fermo")
    services = [
        (0, "servizio obbligatorio fermo")
        if sd.get("down")
        else (40, f"{sd.get('failed')} unità fallite")
        if sd.get("failed")
        else (40, "systemd degradato")
        if sd.get("state") == "degraded"
        else (100, "")
        if sd.get("state") == "running"
        else None,
        (65, f"{p.get('zombie', 0)} zombie, {p.get('blocked', 0)} bloccati")
        if p.get("blocked", 0) > 5 or p.get("zombie", 0) > 5
        else (100, "")
        if "blocked" in p
        else None,
    ]
    services += [
        (0, f"container {x['id']} anomalo")
        for x in s.get("containers", [])
        if x.get("bad")
    ]
    rate("servizi", 20, services)
    storage = [band(f.get("fs"), "filesystem più pieno")]
    if f.get("readonly"):
        storage.append((0, "filesystem root in sola lettura"))
    for k, label in (
        ("missing_mounts", "mount atteso mancante"),
        ("missing_devices", "disco atteso mancante"),
    ):
        if f.get(k, "—") != "—":
            storage.append((0, label + ": " + f[k]))
    for x in f.get("shares", []):
        if not x.get("ok"):
            storage.append((0, f"cartella NFS {x.get('missing', x['id'])} non disponibile"))
    for x in f.get("nfs", []):
        if x.get("timeouts"):
            storage.append(
                (40, f"NFS {x['id']}: {x['timeouts']} timeout verso il server")
            )
    for x in s.get("smart", []):
        if "ok" in x:
            storage.append(
                (100, "") if x["ok"] else (0, f"SMART {x.get('id')} in errore")
            )
    for x in s.get("pools", []):
        if "ok" in x:
            storage.append(
                (100, "") if x["ok"] else (0, f"pool {x.get('id')} degradato")
            )
    if any(
        c and c[0] == 0 and c[1] != "filesystem più pieno 100%" for c in storage[1:]
    ):
        stop = True
        notes.append("storage critico")
    if f.get("role") == "nas":
        storage += [
            band(x.get("pused"), f"spazio condiviso {x['id']}") for x in f.get("shares", [])
        ]
    rate("storage", 20, storage)
    kernel = None
    if j.get("ok"):
        kernel = (100, "")
        for key, value, label in (
            ("kernel", 60, "errori kernel"),
            ("crash", 60, "crash applicazioni"),
            ("storage", 40, "errori disco"),
            ("hardware", 40, "errori hardware"),
            ("oom", 40, "memoria esaurita (OOM)"),
            ("critical", 0, "eventi critici"),
        ):
            if j.get(key) and value < kernel[0]:
                kernel = (value, f"{j[key]} {label} nei log")
    rate("kernel", 15, [kernel])
    rate(
        "risorse",
        15,
        [
            band(f.get("cpu"), "CPU"),
            band(f.get("memory"), "RAM"),
            pressure(psi.get("cpu_some_60"), "CPU", some),
            pressure(psi.get("memory_some_60"), "RAM", some),
            pressure(psi.get("io_some_60"), "I/O", some),
            pressure(psi.get("memory_full_60"), "RAM totale", full),
            pressure(psi.get("io_full_60"), "I/O totale", full),
        ],
    )
    network = [
        ((100, "") if net["route"] else (0, "nessuna default route"))
        if "route" in net
        else None
    ]
    if f.get("missing_nics", "—") != "—":
        network.append((0, "interfaccia attesa mancante: " + f["missing_nics"]))
    network += [
        (100, "") if x["ok"] else (0, f"test {x.get('id')} fallito")
        for x in s.get("checks", [])
        if "ok" in x
    ]
    rate("rete", 10, network)
    hardware = [hot(f.get("cpu_temp"), "CPU", 85)]
    hardware += [
        hot(x.get("temp"), "GPU " + str(x.get("id")), 85) for x in s.get("gpu", [])
    ]
    hardware += [
        hot(
            x.get("temp"),
            "disco " + str(x.get("id")),
            50 if x.get("kind") == "HDD" else 70,
        )
        for x in s.get("smart", [])
    ]
    rate("hardware", 10, hardware)
    sec = s.get("security", {})
    acc = f.get("access", {})
    hour = (
        acc.get("hour")
        if isinstance(acc, dict) and isinstance(acc.get("hour"), int)
        else None
    )
    rate(
        "sicurezza",
        5,
        [
            None
            if hour is None
            else (
                (100, "")
                if hour < 10
                else (
                    (60 if hour < 100 else 30),
                    f"{hour} accessi falliti nell'ultima ora",
                )
            ),
            ((0, "policy di sicurezza violata") if sec["bad"] else (100, ""))
            if "bad" in sec
            else None,
            ((0, f"{sec['uid0']} account con UID 0") if sec["uid0"] > 1 else (100, ""))
            if "uid0" in sec
            else None,
        ],
    )
    rate(
        "backup",
        5,
        [
            (100, "") if x["ok"] else (0, f"backup {x.get('id')} fallito")
            for x in s.get("backups", [])
            if "ok" in x
        ],
    )
    q = {**f, **s}
    missing = [
        k
        for k in required
        if q.get(k) in (None, "", [], {})
        or (k == "journal" and not j.get("ok"))
        or (k == "smart" and not any("ok" in v for v in s.get("smart", [])))
        or (
            k == "systemd"
            and sd.get("state")
            not in ("running", "degraded", "starting", "maintenance")
        )
    ]
    if "memory" not in f or "fs" not in f:
        missing.append("risorse")
    if f.get("errors") or s.get("errors"):
        missing += f.get("errors", []) + s.get("errors", [])
    out = {
        "complete": int(not missing),
        "coverage": sum(x[0] for x in groups.values()),
        "blocked": int(stop),
    }
    if not missing and groups:
        out["score"] = min(
            25 if stop else 100,
            round(sum(w * v for w, v, _ in groups.values()) / out["coverage"]),
        )
    parts = [
        name.capitalize() + " " + str(v) + (f" ({why})" if why else "")
        for name, (w, v, why) in groups.items()
    ]
    issues = [
        {"level": "crit" if v < 50 else "warn", "text": plain(why)}
        for v, why in sorted(failing, key=lambda c: c[0])
    ]
    if missing:
        first = [m for m in missing if m != "cpu" or len(missing) > 1]
        issues.append(
            {
                "level": "info",
                "text": "Dati mancanti: " + ", ".join(first)
                if first
                else "Primo minuto di raccolta: dati in arrivo",
            }
        )
    out["issues"] = issues
    out["summary"] = (
        " · ".join(
            (["Mancano: " + ", ".join(missing)] if missing else []) + notes + parts
        )
        or "N/D"
    )
    return out


def environment(d, s):
    """Tipo di macchina e misure che non possono essere viste dall'interno."""
    virt = d.get("inventory", {}).get("virt", "")
    containers = (
        "lxc",
        "lxc-libvirt",
        "docker",
        "podman",
        "openvz",
        "systemd-nspawn",
        "wsl",
        "rkt",
    )
    kind = (
        "Macchina fisica"
        if virt in ("", "none")
        else "Container " + virt.upper()
        if virt in containers
        else "VM " + virt.upper()
    )
    hidden = []
    if "cpu_temp" not in d:
        hidden.append("temperatura CPU")
    if not s.get("smart"):
        hidden.append("SMART e temperatura dischi")
    speeds = []
    for nic in Path("/sys/class/net").glob("*"):
        if (nic / "device").exists():
            try:
                speeds.append(int(text(nic / "speed")))
            except ValueError:
                speeds.append(-1)
    if speeds and max(speeds) <= 0:
        hidden.append("velocità del link")
    if not hidden:
        return kind + " · sensori disponibili"
    where = (
        "si leggono sull'host fisico (es. Proxmox)"
        if kind != "Macchina fisica"
        else "servono driver dei sensori o lo snapshot SMART (docs/hardware.md)"
    )
    return kind + " · non visibili: " + ", ".join(hidden) + " · " + where


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("mode", choices=["fast", "slow", "basic"])
    ap.add_argument("--dir", type=Path, default=BASE)
    ap.add_argument("--config", type=Path, default=Path("/etc/zaick-linux/config.json"))
    a = ap.parse_args()
    os.umask(0o077)
    a.dir.mkdir(mode=0o700, parents=True, exist_ok=True)
    config = json.loads(a.config.read_text()) if a.config.exists() else {}

    options = config.setdefault("ops", {})
    if isinstance(options, dict):
        options.setdefault("state_dir", str(a.dir.resolve()))

    def gather(name):
        try:
            return __import__(name).collect(config)
        except Exception as e:
            print(name + ": " + type(e).__name__, file=sys.stderr)
            errors.append(name)
            return {}

    errors = []
    now = int(time.time())
    if a.mode == "slow":
        d = {}
        for k in ("hardware", "extras"):
            if config.get("enable_" + k, True):
                d.update(gather(k))
    else:
        d = basics(config, a.dir)
        if a.mode != "basic":
            d.update(gather("ops"))
        s = read(a.dir / "slow.json")
        s = s if abs(now - s.get("epoch", 0)) < 900 else {}
        d["errors"] = errors
        d["environment"] = environment(d, s)
        d["health"] = health(
            d, s, config.get("required", ["systemd", "process", "journal", "cpu"])
        )
        inv = d["inventory"]
        up = int(float(text("/proc/uptime").split()[0] or 0))
        days, rest = divmod(up, 86400)
        inv["uptime"] = (
            f"{days} {'giorno' if days == 1 else 'giorni'}, " if days else ""
        ) + (f"{rest // 3600} h {rest % 3600 // 60} min")
        for k in ("gpu_count", "gpu_models", "vram"):
            if k in s:
                inv[k] = s[k]
        for k in ("ram", "vram"):
            if k in inv:
                inv[k + "_gib"] = round(inv[k] / (1024**3), 2)
        fields = [
            ("Host", "host"),
            ("Sistema operativo", "os"),
            ("Versione", "version"),
            ("Kernel", "kernel"),
            ("Architettura", "arch"),
            ("Virtualizzazione", "virt"),
            ("Produttore", "vendor"),
            ("Modello", "model"),
            ("BIOS", "bios"),
            ("CPU", "cpu"),
            ("Socket", "sockets"),
            ("Core visibili", "cores"),
            ("Thread / vCPU", "threads"),
            ("RAM (GiB)", "ram_gib"),
            ("GPU rilevate", "gpu_count"),
            ("Modelli GPU", "gpu_models"),
            ("VRAM (GiB)", "vram_gib"),
            ("Indirizzi IP", "ip"),
            ("Uptime", "uptime"),
        ]
        d["table"] = "\n".join(
            f"{label:<20}  {inv.get(k, 'N/D')}" for label, k in fields
        )
    d.update(epoch=now, errors=errors)
    write(a.dir / (a.mode + ".json"), d)


if __name__ == "__main__":
    main()
