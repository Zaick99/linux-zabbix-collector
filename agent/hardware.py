"""Optional Linux hardware collector; stdlib only. See docs/hardware.md."""
import csv
import json
import os
import re
import shlex
import stat
import subprocess
import sys
import tempfile
import time
from pathlib import Path

_SYS = Path("/sys")
_SNAPSHOT = Path("/run/zaick-linux/hardware.json")
_SCRUB_DIR = Path("/var/lib/btrfs")
_CEPH_CONF = (Path("/etc/ceph/ceph.conf"), Path("/etc/pve/ceph.conf"))
_ROOT_UID = 0
# Adattatori video emulati o di gestione (BMC): non sono GPU.
_NOT_GPU_VENDORS = {"0x1234", "0x1af4", "0x1b36", "0x15ad", "0x80ee", "0x1414", "0x1a03", "0x102b", "0x1013"}


def collect(config):
    """Return only observed data. Configuration never supplies paths or commands."""
    run = _Commands()
    gpu = _gpus(run)
    snapshot = _snapshot()
    smart = _cached(snapshot, "smart")
    pools = _cached(snapshot, "pools")
    for pool in (*_md(), *_btrfs(), *_zfs(run), *_lvm(run)):
        pools[pool["id"]] = pool
    data = {"smart": [smart[k] for k in sorted(smart)], "gpu": gpu,
            "pools": [pools[k] for k in sorted(pools)], "gpu_count": len(gpu),
            "gpu_models": ", ".join(g["model"] for g in gpu if "model" in g) or "Nessuna GPU dedicata"}
    if not gpu:
        data["vram"] = 0
    elif all("vram" in g for g in gpu):
        data["vram"] = sum(g["vram"] for g in gpu)
    return data


def _read(path, limit=4096):
    try:
        with path.open(encoding="utf-8", errors="replace") as f:
            return f.read(limit).strip()
    except OSError:
        return ""


def _entries(path):
    try:
        return sorted(path.iterdir())
    except OSError:
        return []


def _num(value, low=0, high=None):
    text = str(value).strip()
    if not re.fullmatch(r"-?[0-9]{1,20}(?:\.[0-9]{1,8})?", text):
        return None
    n = float(text) if "." in text else int(text)
    if n >= low and (high is None or n <= high):
        return n


def _pct(used, total):
    if total and used is not None and 0 <= used <= total:
        return round(100 * used / total, 2)


def _record(**fields):
    return {k: v for k, v in fields.items() if v is not None and v != ""}


def _md():
    for block in _entries(_SYS / "block"):
        if not re.fullmatch(r"md[0-9]+", block.name):
            continue
        md = block / "md"
        state = _read(md / "array_state")
        if not state or state == "clear":
            continue
        degraded = _num(_read(md / "degraded"))
        errors = _num(_read(md / "mismatch_cnt"))
        level = _read(md / "level")
        ok = None
        if degraded or state in ("inactive", "suspended", "broken"):
            ok = 0
        elif state in ("active", "active-idle", "clean", "read-auto", "readonly"):
            if degraded == 0 or level in ("raid0", "linear"):
                ok = 1
        done, _, total = _read(md / "sync_completed").partition("/")
        info = _record(level=level, disks=_read(md / "raid_disks"), degraded=degraded,
                       sync=_read(md / "sync_action"), KiB_s=_num(_read(md / "sync_speed")),
                       mismatches=errors)
        yield _record(id="md:" + block.name, kind="md", state=state, ok=ok, errors=errors,
                      progress=_pct(_num(done), _num(total)),
                      detail=" ".join(f"{k}={v}" for k, v in info.items()))


class _Commands:
    """One subprocess time budget per call, independent of global environment."""

    def __init__(self, budget=5, per_call=1.5):
        self.deadline = time.monotonic() + budget
        self.per_call = per_call

    def __call__(self, *argv):
        timeout = min(self.per_call, self.deadline - time.monotonic())
        if timeout <= 0:
            return ""
        try:
            proc = subprocess.run(argv, timeout=timeout, stdin=subprocess.DEVNULL,
                                  stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                  encoding="utf-8", errors="replace",
                                  env={"LC_ALL": "C", "PATH": "/usr/sbin:/usr/bin:/sbin:/bin"})
        except (OSError, subprocess.TimeoutExpired):
            return ""
        # SMART uses a bit mask: health failures can accompany good JSON.
        if argv[0] == "smartctl" and proc.returncode >= 0 and not proc.returncode & 3:
            return proc.stdout
        return proc.stdout if proc.returncode == 0 else ""


def _pci_id(value):
    value = value.strip().lower()
    if re.fullmatch(r"(?:0000)?[0-9a-f]{4}:[0-9a-f]{2}:[0-9a-f]{2}\.[0-7]", value):
        return value[-12:]


def _gpus(run):
    devices = {}
    text = run("nvidia-smi", "--query-gpu=pci.bus_id,name,temperature.gpu,utilization.gpu,"
               "memory.total,memory.used", "--format=csv,noheader,nounits")
    for line in text.splitlines():
        if len(line) > 4096:
            continue
        try:
            row = next(csv.reader([line], skipinitialspace=True, strict=True))
        except csv.Error:
            continue
        if len(row) != 6 or not _pci_id(row[0]):
            continue
        key = _pci_id(row[0])
        total, used = _num(row[4], 1), _num(row[5])
        name = row[1].strip()
        if name in ("[N/A]", "N/A", "[Not Supported]"):
            name = None
        devices[key] = _record(id=key, model=name, temp=_num(row[2], -100, 250),
                               util=_num(row[3], 0, 100), vram=total and total * 2**20,
                               used=used and used * 2**20, pused=_pct(used, total))
    pci = [d for d in _entries(_SYS / "bus/pci/devices") if _pci_id(d.name)
           and d.name not in devices and _read(d / "class").startswith("0x03")
           and _read(d / "vendor") not in _NOT_GPU_VENDORS]
    names = {}
    if pci:
        for line in run("lspci", "-Dmm", "-d", "::03xx").splitlines():
            try:
                fields = shlex.split(line)
            except ValueError:
                continue
            if len(fields) >= 4:
                names[fields[0]] = " ".join(fields[2:4])
    for dev in pci:
        vendor = _read(dev / "vendor")
        model = names.get(dev.name) or _read(dev / "product_name")
        if not model:
            model = ":".join(filter(None, (vendor, _read(dev / "device"))))
        gpu = _record(id=dev.name, model=model)
        if vendor == "0x1002":
            total = _num(_read(dev / "mem_info_vram_total"), 1)
            used = _num(_read(dev / "mem_info_vram_used"))
            gpu.update(_record(util=_num(_read(dev / "gpu_busy_percent"), 0, 100),
                               vram=total, used=used, pused=_pct(used, total)))
            for monitor in _entries(dev / "hwmon"):
                temp = _num(_read(monitor / "temp1_input"), -100000, 250000)
                if temp is not None:
                    gpu["temp"] = temp / 1000
                    break
        devices[dev.name] = gpu
    return [devices[k] for k in sorted(devices)]


def _valid(value):
    return isinstance(value, str) and re.fullmatch(r"[-a-zA-Z0-9._:+]{1,256}", value)


def _zfs(run):
    pools = {}
    for line in run("zpool", "list", "-Hp", "-o", "name,health,size,allocated").splitlines():
        fields = line.split()
        if len(fields) != 4 or not _valid(fields[0]):
            continue
        name, state, total, used = fields
        pools[name] = _record(id="zfs:" + name, kind="zfs", state=state,
                              ok=int(state == "ONLINE") if state != "-" else None,
                              pused=_pct(_num(used), _num(total)))
    if not pools:
        return []
    sections = re.split(r"(?m)^\s*pool:\s*(\S+)[ \t]*$", run("zpool", "status", "-p"))
    for name, body in zip(sections[1::2], sections[2::2]):
        if name not in pools:
            continue
        info = []
        scanning = False
        for line in body.splitlines():
            text = line.strip()
            if re.match(r"^[a-zA-Z]+:", text):
                scanning = text.startswith("scan:")
            if scanning and text:
                info.append(text)
                match = re.search(r"([0-9.]+)% done", text)
                if match:
                    pools[name].update(_record(progress=_num(match[1], 0, 100)))
            if text.startswith("errors:"):
                info.append(text)
                if "permanent errors" in text.lower() or re.search(r"[1-9]\d* data errors?", text):
                    pools[name]["ok"] = 0
            fields = text.split()
            if len(fields) >= 5 and fields[0] == name and all(n.isdigit() for n in fields[2:5]):
                counts = list(map(_num, fields[2:5]))
                if None not in counts:
                    pools[name]["errors"] = sum(counts)
                    info.append("read/write/cksum=" + "/".join(fields[2:5]))
        pools[name].update(_record(detail=" ".join(info)[:1024]))
    return list(pools.values())


def _ceph(run):
    """Stato del cluster Ceph: richiede il portachiavi admin, quindi solo nello snapshot root."""
    if not any(p.exists() for p in _CEPH_CONF):
        return []
    data = _json(run("ceph", "health", "detail", "--format", "json"))
    status = data.get("status")
    if status not in ("HEALTH_OK", "HEALTH_WARN", "HEALTH_ERR"):
        return [_record(id="ceph:cluster", kind="ceph", state="non risponde",
                        detail="il comando ceph health non ha risposto")]
    checks = _obj(data.get("checks"))
    notes = [k + ": " + (_text(_obj(_obj(v).get("summary")).get("message")) or "") for k, v in sorted(checks.items())]
    stats = _obj(_json(run("ceph", "df", "--format", "json")).get("stats"))
    return [_record(id="ceph:cluster", kind="ceph", state=status, ok=int(status != "HEALTH_ERR"),
                    errors=len(checks), pused=_pct(_num(stats.get("total_used_raw_bytes")), _num(stats.get("total_bytes"))),
                    detail=(" · ".join(notes) or "nessun avviso")[:1024])]


def _json(text):
    try:
        obj = json.loads(text)
        return obj if isinstance(obj, dict) else {}
    except (ValueError, RecursionError):
        return {}


def _rows(items):
    if isinstance(items, list):
        yield from (row for row in items if isinstance(row, dict))


def _lvm(run):
    result = {}
    data = _json(run("lvs", "--reportformat", "json", "-o",
                     "vg_name,lv_name,lv_attr,segtype,lv_health_status,data_percent,"
                     "metadata_percent,copy_percent,raid_sync_action,raid_mismatch_count"))
    for report in _rows(data.get("report")):
        for row in _rows(report.get("lv")):
            vg, lv = row.get("vg_name"), row.get("lv_name")
            seg = str(row.get("segtype", ""))
            if not (_valid(vg) and _valid(lv)) or ":" in vg or ":" in lv:
                continue
            if seg not in ("thin-pool", "cache-pool", "cache", "mirror") and not seg.startswith("raid"):
                continue
            key = f"lvm:{vg}:{lv}"
            attr = str(row.get("lv_attr") or "")
            health = str(row.get("lv_health_status") or "").strip()
            active = attr[4:5]
            status = {"a": "active", "-": "inactive", "s": "suspended"}.get(active)
            if attr[8:9] not in ("", "-") and not health:
                health = "flag=" + attr[8]
            used = _num(row.get("data_percent"), 0, 100)
            meta = _num(row.get("metadata_percent"), 0, 100)
            full = seg == "thin-pool" and 100 in (used, meta)
            ok = int(active == "a") if active else None
            if health or full:
                ok = 0
            state = health or ("full" if full else status)
            action = row.get("raid_sync_action")
            detail = f"{seg} {attr}" + (f" sync={action}" if action else "")
            result[key] = _record(id=key, kind="lvm", state=state, ok=ok, pused=used,
                                  metadata=meta, progress=_num(row.get("copy_percent"), 0, 100),
                                  errors=_num(row.get("raid_mismatch_count")), detail=detail.strip())
    return list(result.values())


def _sum_all(values):
    values = list(values)
    if values and None not in values:
        return sum(values)


def _scrub(uuid):
    # The last btrfs-progs v1 record need not correspond to a running job.
    lines = _read(_SCRUB_DIR / ("scrub.status." + uuid), 131072).splitlines()
    if not lines or lines[0] != "scrub status:1":
        return {}
    rows = [dict(re.findall(r"\|([a-z_]+):([0-9]+)", line))
            for line in lines[1:] if line.startswith(uuid + ":")]
    if not rows:
        return {}
    state = "finished" if all(d.get("finished") == "1" for d in rows) else "incomplete"
    if any(d.get("canceled") == "1" for d in rows):
        state = "canceled"
    counts = {k: _sum_all(_num(d.get(k)) for d in rows)
              for k in ("corrected_errors", "uncorrectable_errors")}
    return _record(scrub=state, t_start=rows[0].get("t_start"), **counts)


def _device_errors(dev):
    fields = dict(re.findall(r"(?m)^([a-z_]+)_errs ([0-9]+)$", _read(dev / "error_stats")))
    return _sum_all(_num(fields.get(k)) for k in
                    ("read", "write", "flush", "corruption", "generation"))


def _btrfs():
    for fs in _entries(_SYS / "fs/btrfs"):
        if not re.fullmatch(r"[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}", fs.name):
            continue
        alloc = fs / "allocation"
        if not _entries(alloc):
            continue
        devs = _entries(fs / "devinfo")
        missing = [_num(_read(dev / "missing"), 0, 1) for dev in devs]
        counts = [_device_errors(dev) for dev in devs]
        meta = alloc / "metadata"
        metadata = _pct(_num(_read(meta / "bytes_used")), _num(_read(meta / "total_bytes")))
        used = _sum_all(_num(_read(alloc / part / "disk_used"))
                        for part in ("data", "metadata", "system"))
        disks = _entries(fs / "devices")
        sectors = _sum_all(_num(_read(dev / "size")) for dev in disks)
        pused = None
        if sectors and len(disks) == len(devs) and _sum_all(missing) == 0:
            pused = _pct(used, sectors * 512)
        scrub = _scrub(fs.name)
        state, ok = "mounted", None
        if any(missing):
            state, ok = "degraded", 0
        elif any(counts) or scrub.get("uncorrectable_errors"):
            state, ok = "errors", 0
        elif _sum_all(missing) == 0 and _sum_all(counts) == 0:
            state, ok = "online", 1
        info = _record(label=_read(fs / "label"), devices=len(devs) or None,
                       missing=_sum_all(missing), **scrub)
        yield _record(id="btrfs:" + fs.name, kind="btrfs", state=state, ok=ok, pused=pused,
                      metadata=metadata, errors=_sum_all(counts),
                      detail=" ".join(f"{k}={v}" for k, v in info.items()))


_MAX_BYTES = 1024 * 1024
_SMART = ("ok", "temp", "hours", "wear", "reallocated", "pending", "uncorrectable",
          "crc", "media_errors", "spare", "critical", "unsafe", "powercycles")
_POOL = ("ok", "pused", "metadata", "progress", "errors")


def _text(value):
    if isinstance(value, str):
        return " ".join(value.encode("utf-8", "replace").decode().split())[:1024]


def _cached(snapshot, group):
    records = {}
    for item in _rows(snapshot.get(group)):
        key = item.get("id")
        kind = item.get("kind")
        if not _valid(key):
            continue
        if group == "smart":
            row = _record(id=key, model=_text(item.get("model")),
                          kind=kind if kind in ("SSD", "HDD", "NVMe") else None)
            fields = _SMART
        else:
            if kind not in ("zfs", "lvm", "md", "btrfs", "ceph") or not key.startswith(kind + ":"):
                continue
            row = _record(id=key, kind=kind, state=_text(item.get("state")),
                          detail=_text(item.get("detail")))
            fields = _POOL
        for k in fields:
            n = _num(item.get(k), -100 if k == "temp" else 0)
            if n is None or (k == "ok" and n not in (0, 1)):
                continue
            if k in ("spare", "pused", "metadata", "progress") and n > 100:
                continue
            row[k] = n
        if row.keys() - {"id", "kind"}:
            records[key] = row
    return records


def _trusted(st):
    return st.st_uid == _ROOT_UID and not st.st_mode & 0o022


def _check_directory():
    st = _SNAPSHOT.parent.lstat()
    if not stat.S_ISDIR(st.st_mode) or not _trusted(st):
        raise PermissionError("unsafe snapshot directory")


def _snapshot():
    try:
        _check_directory()
        fd = os.open(_SNAPSHOT, os.O_RDONLY | os.O_NONBLOCK | os.O_NOFOLLOW)
        with os.fdopen(fd, "rb") as f:
            st = os.fstat(fd)
            if not stat.S_ISREG(st.st_mode) or not _trusted(st) or st.st_size > _MAX_BYTES:
                return {}
            if not -30 <= time.time() - st.st_mtime <= 900:
                return {}
            return _json(f.read(_MAX_BYTES).decode("utf-8"))
    except (OSError, UnicodeError):
        return {}


def _obj(value):
    return value if isinstance(value, dict) else {}


def _ata(data, row):
    rpm = _num(data.get("rotation_rate"))
    if rpm is not None:
        row["kind"] = "HDD" if rpm else "SSD"
    row["wear"] = _num(_obj(data.get("endurance_used")).get("current_percent"))
    fields = {5: "reallocated", 197: "pending", 198: "uncorrectable", 199: "crc"}
    for attr in _rows(_obj(data.get("ata_smart_attributes")).get("table")):
        field = fields.get(_num(attr.get("id")))
        if field:
            row[field] = _num(_obj(attr.get("raw")).get("value"))
        if (row["wear"] is None and row.get("kind") == "SSD"
                and attr.get("name") == "Media_Wearout_Indicator"):
            left = _num(attr.get("value"), 0, 100)
            if left is not None:
                row["wear"] = 100 - left


def _nvme(data, row):
    log = _obj(data.get("nvme_smart_health_information_log"))
    row.update(kind="NVMe", critical=_num(log.get("critical_warning")),
               spare=_num(log.get("available_spare"), 0, 100),
               wear=_num(log.get("percentage_used")), media_errors=_num(log.get("media_errors")),
               unsafe=_num(log.get("unsafe_shutdowns")))
    if row["temp"] is None:
        row["temp"] = _num(log.get("temperature"), -100, 250)
    if row["hours"] is None:
        row["hours"] = _num(log.get("power_on_hours"))
    if row["powercycles"] is None:
        row["powercycles"] = _num(log.get("power_cycles"))


def _smart(run):
    seen = set()
    for block in _entries(_SYS / "block"):
        nvme = re.fullmatch(r"(nvme[0-9]+)n[0-9]+", block.name)
        if nvme:
            if nvme[1] in seen:
                continue
            seen.add(nvme[1])
            power = ()
        elif re.fullmatch(r"sd[a-z]+", block.name) and _read(block / "device/type") == "0":
            power = ("-n", "standby")
        else:
            continue
        vendor = _read(block / "device/vendor") + " " + _read(block / "device/model")
        if re.search(r"(?i)qemu|vbox|virtual|vmware|msft", vendor):
            continue  # disco virtuale: nessun dato SMART reale
        data = _json(run("smartctl", "-j", *power, "-i", "-H", "-A", "/dev/" + block.name))
        passed = _obj(data.get("smart_status")).get("passed")
        row = dict(id=block.name, model=_text(data.get("model_name") or data.get("product")),
                   ok=int(passed) if isinstance(passed, bool) else None,
                   temp=_num(_obj(data.get("temperature")).get("current"), -100, 250),
                   hours=_num(_obj(data.get("power_on_time")).get("hours")),
                   powercycles=_num(data.get("power_cycle_count")))
        if nvme or data.get("nvme_smart_health_information_log"):
            _nvme(data, row)
        else:
            _ata(data, row)
        if row.get("temp") == 0 and row.get("ok") is None:
            row["temp"] = None  # 0 °C senza esito SMART: valore fittizio del controller
        row = _record(**row)
        if any(k in row for k in _SMART):
            yield row


def _write_snapshot():
    """Explicit, separate root process only. Does not read config or existing JSON."""
    if os.geteuid() != _ROOT_UID:
        raise PermissionError("root required for --snapshot")
    _check_directory()
    run = _Commands(budget=110, per_call=5)
    payload = {"pools": [*_zfs(run), *_lvm(run), *_ceph(run)], "smart": list(_smart(run))}
    raw = json.dumps(payload, allow_nan=False, separators=(",", ":")).encode()
    if len(raw) > _MAX_BYTES:
        raise ValueError("snapshot exceeds 1 MiB")
    fd, path = tempfile.mkstemp(dir=_SNAPSHOT.parent, prefix=".hardware-")
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(raw)
            f.flush()
            os.fchmod(fd, 0o640)
        os.replace(path, _SNAPSHOT)
    finally:
        Path(path).unlink(missing_ok=True)


def _main(args):
    if args != ["--snapshot"]:
        raise SystemExit("usage: hardware.py --snapshot")
    _write_snapshot()


if __name__ == "__main__":
    _main(sys.argv[1:])