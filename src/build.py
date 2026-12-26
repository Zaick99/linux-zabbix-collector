# SPDX-License-Identifier: AGPL-3.0-or-later
# Derived from Linux by Zabbix agent 8.0-3, Zabbix SIA. Zaick changes.
import yaml, uuid, re, json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
source = (ROOT / "src/linux-original.txt").read_text()


class Dump(yaml.SafeDumper):
    def ignore_aliases(self, data):
        return True

    def increase_indent(self, flow=False, indentless=False):
        return super().increase_indent(flow, False)


Dump.add_representer(
    str,
    lambda d, s: d.represent_scalar(
        "tag:yaml.org,2002:str", s, style="|" if "\n" in s else None
    ),
)
# VMs keep the original technical names: reimporting updates the existing template without losing history.
ROLES = {"vm": ("", "VM"), "baremetal": ("-baremetal", "Bare metal"), "nas": ("-nas", "NAS")}
for role, home in [(r, h) for r in ROLES for h in (False, True)]:
    suffix, kind_name = ROLES[role]
    nas, vm = role == "nas", role == "vm"
    host = "zaick-linux" + suffix + ("-homelab" if home else "")
    profile = "Homelab" if home else "Enterprise"
    e = yaml.safe_load(source.replace("Linux by Zabbix agent", host))["zabbix_export"]
    t = e["templates"][0]

    def uid(s):
        return uuid.UUID(
            bytes=uuid.uuid5(uuid.NAMESPACE_URL, host + "/" + s).bytes, version=4
        ).hex

    def renew(x):
        if isinstance(x, list):
            for v in x:
                renew(v)
        elif isinstance(x, dict):
            if "uuid" in x:
                x["uuid"] = uid(x["uuid"])
            for v in x.values():
                renew(v)

    renew(t)
    renew(e["graphs"])
    renew(e["triggers"])
    t["vendor"] = {"name": "Zaick", "version": "1.5.0"}
    t["name"] = "Linux by Zaick (" + profile.upper() + " · " + kind_name + ")"
    e["template_groups"] = [{"uuid": "ca5770d198df4eb4a838b4c5a039b80f", "name": "Services Custom"}]
    t["groups"] = [{"name": "Services Custom"}]
    t["description"] = (
        f"Zaick Linux • {profile} • {kind_name}. Derived from Zabbix Linux 8.0-3. Passive Agent 2; for extended data install the timers included in the package."
    )
    t["readme"] = (
        t["description"]
        + " Do not link together with the original Linux template or the other profile. Colour thresholds are independent of alerts. See README.md for permissions, SMART and journal."
    )
    t["tags"].append(dict(tag="profile", value=profile))
    t["tags"].append(dict(tag="type", value=kind_name))
    I = t["items"]
    R = t["discovery_rules"]
    net, dev, fs = R

    def idx(seq):
        return {x["key"]: x for x in seq}

    it = idx(I)
    ni, di, fi = [idx(q["item_prototypes"]) for q in R]
    master = "vfs.dev.get[disk_stats,.*]"

    def tag(k, v):
        return {"tag": k, "value": v}

    def mac(name, ent, hom=None, desc=None, group="Zaick", pat=None):
        m = "{$" + name + "}"
        v = str(hom if home and hom is not None else ent)
        mm = next((x for x in t["macros"] if x["macro"] == m), None)
        if not mm:
            mm = dict(macro=m)
            t["macros"].append(mm)
        mm["value"] = v
        if desc:
            mm["description"] = desc
            mm["config"] = dict(
                type="TEXT",
                priority="0",
                section_name=group,
                label=name,
                description=desc,
            )
        if pat:
            mm["config"]["regex"] = pat
        return m

    pct = r"^(?:100(?:\.0+)?|(?:[0-9]|[1-9][0-9])(?:\.[0-9]+)?)$"

    def filt(n, p):
        return mac(n, p, desc="PCRE regular expression: " + n, group="LLD filters")

    filt("NET.IF.IFNAME.MATCHES", r"^[a-zA-Z0-9_.:@-]+$")
    filt(
        "NET.IF.IFNAME.NOT_MATCHES",
        r"^(?:lo[0-9]*|dummy\d+|ifb\d+|veth.*|docker\d+|br-[a-f0-9]{12}|cali[a-zA-Z0-9]+|flannel\.\d+|cni\d+|lxcbr\d+|virbr\d+-nic|vnet\d+|fw(?:br|ln|pr)\d+.*|tap\d+i\d+)$",
    )
    filt("VFS.DEV.DEVNAME.MATCHES", r"^[a-zA-Z0-9_.-]+$")
    filt(
        "VFS.DEV.DEVNAME.NOT_MATCHES",
        r"^(?:(?:loop|ram|zram|fd|sr|nbd|zd|dm-)\d+|(?:[svh]d|xvd)[a-z]+\d+|(?:nvme\d+n\d+|mmcblk\d+|md\d+)p\d+|mmcblk\d+(?:boot\d+|rpmb))$",
    )
    filt("VFS.FS.FSNAME.MATCHES", r'^/[^,\[\]"\r\n]*$')
    filt(
        "VFS.FS.FSNAME.NOT_MATCHES",
        r"^/(?:dev|sys|proc|run|snap|var/lib/(?:docker/(?:overlay2|containers)|kubelet/pods|containers/storage/overlay|lxcfs))(?:/|$)",
    )
    filt(
        "VFS.FS.FSTYPE.MATCHES",
        r"^(?:ext[234]|xfs|btrfs|zfs|f2fs|vfat|exfat|ntfs3?|jfs|reiserfs|bcachefs|fuseblk|ufs|ocfs2|gfs2|nfs4?|cifs|smb3)$",
    )
    filt(
        "VFS.FS.FSTYPE.NOT_MATCHES",
        r"^(?:tmpfs|devtmpfs|proc|sysfs|squashfs|overlay|ramfs|cgroup2?)$",
    )
    for m, a, bv in [
        ("CPU.UTIL.CRIT", 90, 100),
        ("MEMORY.UTIL.MAX", 90, 100),
        ("IF.UTIL.MAX", 85, 100),
        ("VFS.FS.PUSED.MAX.CRIT", 90, 100),
        ("VFS.FS.PUSED.MAX.WARN", 80, 100),
        ("IF.ERRORS.WARN", 2, 20),
        ("VFS.DEV.READ.AWAIT.WARN", 20, 100),
        ("VFS.DEV.WRITE.AWAIT.WARN", 20, 100),
        ("AGENT.TIMEOUT", "3m", "10m"),
        ("SYSTEM.FUZZYTIME.MAX", "60s", "180s"),
        ("SYSTEM.FUZZYTIME.MIN", "10s", "30s"),
    ]:
        mac(m, a, bv)
    for m in t["macros"]:
        if "regex" in m["config"]:
            m["config"]["regex"] = (
                pct
                if any(s in m["macro"] for s in ["UTIL", "PUSED", "PFREE"])
                else r"^[0-9]+(?:\.[0-9]+)?$"
            )

    def ptr(k):
        return "/" + host + "/" + k

    def L(k):
        return "last(" + ptr(k) + ")"

    def ctx(m, id):
        return "{$" + m + ':"{#' + id + '}"}'

    def pp(tp, *args, skip=False):
        a = {"type": tp, "parameters": list(args)}
        if skip:
            a["error_handler"] = "DISCARD_VALUE"
        return a

    def js(code):
        return pp("JAVASCRIPT", code)

    def jp(path):
        return pp("JSONPATH", path, skip=True)

    def item(
        key,
        name,
        comp,
        unit="",
        vt="UNSIGNED",
        parent=None,
        pre=None,
        calc=None,
        rule=None,
        delay="1m",
        history="14d",
        vm=None,
    ):
        d = dict(
            uuid=uid("item/" + key),
            key=key,
            name=name,
            tags=[tag("component", comp)],
            history=history,
        )
        if vt != "UNSIGNED":
            d["value_type"] = vt
        if unit:
            d["units"] = unit
        if calc:
            d.update(type="CALCULATED", params=calc)
        if parent:
            d.update(type="DEPENDENT", master_item={"key": parent})
        else:
            d["delay"] = delay
        if pre:
            d["preprocessing"] = pre
        if vm:
            d["valuemap"] = {"name": vm}
        if rule is not None:
            rule["item_prototypes"].append(d)
        else:
            I.append(d)
            it[key] = d
        return d

    # title is internal and seeds the UUID: the name users see comes from TN further down.
    def trig(
        o,
        title,
        expr,
        level="WARNING",
        scope="performance",
        proto=False,
        dep=None,
        rec=None,
    ):
        k = o.get("key", "")
        a = dict(
            uuid=uid("trigger/" + k + title),
            name="Zaick: " + title,
            expression=expr,
            priority=level,
            tags=[tag("scope", scope)],
        )
        if rec:
            a.update(recovery_mode="RECOVERY_EXPRESSION", recovery_expression=rec)
        if dep:
            a["dependencies"] = [
                {
                    n: v
                    for n, v in dep.items()
                    if n in ("name", "expression", "recovery_expression")
                }
            ]
        o.setdefault("trigger_prototypes" if proto else "triggers", []).append(a)
        return a

    def sat(k, lim):
        a = ptr(k)
        n, tm, cut = (12, 700, ">600") if home else (6, 340, ">=295")
        return f"min({a},#{n})>={lim} and count({a},{tm}s)>={n} and lastclock({a})-lastclock({a},#{n}){cut}"

    for k in (
        "net.if.get",
        master,
        "system.cpu.util[,idle]",
        "vm.memory.size[pavailable]",
        "system.swap.size[,pfree]",
    ):
        it[k]["delay"] = "1m"
    for k in ["system.cpu.util", "vm.memory.util"]:
        it[k]["preprocessing"] = [
            js("return Math.max(0,Math.min(100,100-Number(value)));")
        ]
        it[k]["triggers"] = []
    for q in (net, dev, fs):
        q.update(
            lifetime="7d", enabled_lifetime_type="DISABLE_AFTER", enabled_lifetime="1h"
        )
    fs["delay"] = "15m"
    fi["vfs.fs.get[full,{#FSNAME}]"]["delay"] = "1m"
    fs["overrides"][0]["filter"]["conditions"][0]["value"] = (
        "^(btrfs|zfs|vfat|exfat|ntfs3?|fuseblk|nfs4?|cifs|smb3)$"
    )
    for r in [net, dev]:
        r["preprocessing"].insert(
            1,
            js(
                "return JSON.stringify(JSON.parse(value).map(function(x){return {name:x.name};}));"
            ),
        )
    for k in [
        "system.cpu.load[all,avg1]",
        "system.cpu.load[all,avg5]",
        "system.cpu.load[all,avg15]",
    ]:
        it[k]["description"] = "Aggregate load average, not normalized."
    for k, lab in [
        ("system.sw.os[name]", "Distribution and version"),
        ("system.hw.cpu[0,model]", "CPU · model"),
    ]:
        item(
            k,
            lab,
            "inventory",
            vt="CHAR",
            delay="1h",
            pre=[pp("DISCARD_UNCHANGED_HEARTBEAT", "12h")],
        )
    for m in ("cached", "buffers"):
        item("vm.memory.size[" + m + "]", "RAM · " + m, "memory", "B")
    item(
        "zaick.cpu.load",
        "Normalized load · 1m",
        "cpu",
        "%",
        "FLOAT",
        calc="100*last(//system.cpu.load[all,avg1])/last(//system.cpu.num)",
    )
    item(
        "zaick.swap",
        "Swap used",
        "memory",
        "%",
        "FLOAT",
        parent="system.swap.size[,pfree]",
        pre=[js("return 100-Number(value);")],
    )
    e["triggers"] = e["triggers"][:2] + ([] if home else e["triggers"][3:])
    it["kernel.openfiles"].pop("preprocessing", None)
    for tr, k, lim in zip(
        e["triggers"][:2],
        ["kernel.openfiles", "proc.num"],
        ["kernel.maxfiles", "kernel.maxproc"],
    ):
        m = mac("ZAICK.LIMIT.PCT", 80, 98, "PID or open files limit (%)", pat=pct)
        tr["expression"] = f"min({ptr(k)},5m)/{L(lim)}*100>={m}"
        tr.pop("event_name")
        it[lim]["triggers"][0]["dependencies"][0]["expression"] = tr["expression"]
    if home:
        it["system.sw.packages.get"].pop("triggers")
        it["system.uptime"]["triggers"][0]["priority"] = "INFO"
    else:
        it["system.sw.packages.get"]["triggers"][0]["priority"] = "INFO"
    for k, m, lab in [
        ("system.cpu.util", "CPU.UTIL.CRIT", "CPU"),
        ("vm.memory.util", "MEMORY.UTIL.MAX", "RAM"),
    ]:
        trig(
            it[k],
            lab + " satura",
            sat(k, "{$" + m + "}"),
            "AVERAGE",
            "capacity",
            dep=None if home else e["triggers"][3 if lab == "CPU" else 2],
        )
    trig(
        e,
        "Swap satura",
        sat(
            "zaick.swap", mac("ZAICK.SWAP.MAX", 80, 100, "Swap used (%)", pat=pct)
        )
        + " and "
        + L("system.swap.size[,total]")
        + ">0",
    )

    def graph(name, keys, rule=None, percent=False):
        a = {
            "uuid": uid("graph/" + name),
            "name": name,
            "graph_items": [],
            "ymin_type_1": "FIXED",
        }
        if percent:
            a.update(ymax_type_1="FIXED", yaxismax="100")
        for n, k in enumerate(keys):
            a["graph_items"].append(
                dict(
                    sortorder=str(n),
                    drawtype="BOLD_LINE",
                    color=["38BDF8", "A78BFA", "14B8A6", "F59E0B"][n],
                    item=dict(host=host, key=k),
                )
            )
        (
            e["graphs"] if rule is None else rule.setdefault("graph_prototypes", [])
        ).append(a)
        return name

    # Filesystems and disks
    pused = "vfs.fs.dependent.size[{#FSNAME},pused]"
    inodes = "zaick.fs.inodes[{#FSNAME}]"
    busy = "vfs.dev.util[{#DEVNAME}]"
    fi["vfs.fs.dependent.size[{#FSNAME},used]"]["history"] = "35d"
    fi["vfs.fs.dependent.inode[{#FSNAME},pfree]"].pop("trigger_prototypes")
    fi[pused].pop("trigger_prototypes")
    fi[inodes] = item(
        inodes,
        "FS [{#FSNAME}]: Inodes used",
        "storage",
        "%",
        "FLOAT",
        "vfs.fs.get[full,{#FSNAME}]",
        [jp("$.inodes.pused")],
        rule=fs,
    )
    # Local space: on VMs and bare metal all local filesystems; on the NAS only the system ones,
    # because the data disks may fill up (the exported folders count, "shares" rule).
    # Network shares: their own threshold, a warning before the mount fills up.
    mac("ZAICK.FS.ALERT", 0 if nas else 1, 0 if nas else 1,
        "Space alerts per filesystem, path context: 1 on, 0 off", pat="^[01]$")
    if nas:
        mac('ZAICK.FS.ALERT:regex:"^/(boot|boot/efi|efi|usr|var|var/log|tmp|opt)?$"', 1, 1,
            "NAS system filesystems: space alerts always on", pat="^[01]$")
    mac("ZAICK.FS.LOCAL", 1, 1, "Filesystem type local (1) or network (0), type context", pat="^[01]$")
    mac("ZAICK.NFS.ALERT", 1, 1, "Network mount almost full alert, path context: 1 on, 0 off", pat="^[01]$")
    mac("ZAICK.NFS.PUSED.MAX", 90, 95, "Network mount (nfs/cifs): used space % above which to warn, path context", pat=pct)
    for fstype in ("nfs", "nfs4", "cifs", "smb3"):
        mac('ZAICK.FS.LOCAL:"' + fstype + '"', 0, 0, "Network share", pat="^[01]$")
    local = f'{ctx("ZAICK.FS.ALERT", "FSNAME")}=1 and {ctx("ZAICK.FS.LOCAL", "FSTYPE")}=1 and '
    trig(fi[pused], "FS {#FSNAME}: mount di rete quasi pieno",
         f'{ctx("ZAICK.NFS.ALERT", "FSNAME")}=1 and {ctx("ZAICK.FS.LOCAL", "FSTYPE")}=0 and ' + sat(pused, ctx("ZAICK.NFS.PUSED.MAX", "FSNAME")),
         "HIGH", "capacity", True)
    for k, prefix, label in [
        (inodes, "ZAICK.INODES", "inode"),
        (pused, "VFS.FS.PUSED.MAX", "spazio"),
    ]:
        if k == inodes:
            for s, l in [("WARN", 80), ("CRIT", 90)]:
                mac(prefix + "." + s, l, 100, "Inodes used (%) " + s, pat=pct)
        cr = trig(
            fi[k],
            "FS {#FSNAME}: " + label + " esaurimento critico",
            (local if k == pused else "") + sat(k, ctx(prefix + ".CRIT", "FSNAME")),
            "HIGH",
            "capacity",
            True,
        )
        if not home:
            trig(
                fi[k],
                "FS {#FSNAME}: " + label + " in esaurimento",
                (local if k == pused else "") + sat(k, ctx(prefix + ".WARN", "FSNAME")),
                "WARNING",
                "capacity",
                True,
                cr,
            )
    # Agent 2 8.0 (vfs.dev.get) calls field 11 of /sys/block/*/stat io_time_ms, but it is the WEIGHTED time
    # (average queue × 100): on slow disks "busy %" goes above 100% and fires false "I/O saturated" alerts.
    # The real busy time is field 10 (io_ticks, index 9), already read by the /sys/block/*/stat master item.
    di[busy].update(master_item={"key": "vfs.file.contents[/sys/block/{#DEVNAME}/stat]"},
                    preprocessing=[jp("$[9]"), pp("CHANGE_PER_SECOND"), pp("MULTIPLIER", "0.1"),
                                   js("return Math.min(100, Math.max(0, Number(value)));")])
    mac("ZAICK.DISK.BUSY", 90, 100, "I/O activity (%) per disk", pat=pct)
    trig(
        di[busy],
        "{#DEVNAME}: I/O saturo",
        sat(busy, ctx("ZAICK.DISK.BUSY", "DEVNAME")),
        proto=True,
    )
    if home:
        tr = dev["trigger_prototypes"][0]
        tr["expression"] = tr["expression"].replace("15m", "20m")
        tr.pop("event_name")
    gino = graph("Inode · {#FSNAME}", [inodes], fs, True)
    for metric, key in [("spazio", pused), ("inode", inodes)]:
        title = "FS [{#FSNAME}]: days left " + metric
        fc = item(
            "zaick.fs.forecast." + metric + "[{#FSNAME}]",
            title,
            "forecast",
            "!d",
            "FLOAT",
            calc=f"timeleft(//{key},7d,100)/86400",
            pre=[js("var n=Number(value); return (n<0||n>36500) ? 36500 : n;")],
            rule=fs,
            delay="1h",
            vm="Zaick forecast",
        )
        if metric == "spazio":
            days = mac("ZAICK.FS.DAYS", 7, 3, "Warn if the filesystem fills up within this many days at the current rate (7-day forecast)")
            fk = "zaick.fs.forecast.spazio[{#FSNAME}]"
            # On network shares the warning already comes from the NAS: a single event for the same disk.
            mac("ZAICK.FS.FORECAST", 1, 1, "Predicted fill-up warning: 1 on, 0 off. Off on network shares (nfs/cifs): the NAS reports it")
            for fstype in ("nfs", "nfs4", "cifs", "smb3"):
                mac('ZAICK.FS.FORECAST:"' + fstype + '"', 0, 0, "Network share: the NAS that exports it reports the fill-up")
            ft = trig(fc, "FS {#FSNAME}: si riempie entro pochi giorni",
                      f'{ctx("ZAICK.FS.FORECAST", "FSTYPE")}=1 and {ctx("ZAICK.FS.ALERT", "FSNAME")}=1 and max({ptr(fk)},#2)<{days} and last({ptr(pused)})>=50',
                      "AVERAGE", "capacity", True)
            ft["opdata"] = "full in {{ITEM.LASTVALUE1}.fmtnum(1)} days · used {{ITEM.LASTVALUE2}.fmtnum(0)}%"
            ft["description"] = ("At the growth rate of the last few days the filesystem fills up before the {$ZAICK.FS.DAYS} threshold. "
                                 "Free some space or move the data: once it is full, programs that write (downloads, databases, logs) stop working.")
    for hours in (24, 168, 720):
        item(
            f"zaick.fs.growth.{hours}[{{#FSNAME}}]",
            f"FS [{{#FSNAME}}]: growth up to {hours}h",
            "forecast",
            "B",
            "FLOAT",
            calc=f"last(//vfs.fs.dependent.size[{{#FSNAME}},used])-first(//vfs.fs.dependent.size[{{#FSNAME}},used],{hours}h)",
            rule=fs,
            delay="1h",
        )

    # Network: -1 unknown, 0 down. Do not add RX and TX together.
    # UUID derived from the map's historical (Italian) name: reimporting updates the existing map.
    MAP_SEED = {"Zaick availability": "Zaick disponibilità", "Zaick speed": "Zaick velocità", "Zaick forecast": "Zaick previsione",
                "Zaick result": "Zaick esito", "Zaick fault": "Zaick guasto"}

    def valmap(n, values):
        t["valuemaps"].append(
            dict(
                uuid=uid("map/" + MAP_SEED[n]),
                name=n,
                mappings=[dict(value=str(v), newvalue=l) for v, l in values.items()],
            )
        )

    valmap("Zaick availability", {-1: "N/A"})
    valmap("Zaick speed", {-1: "not reported (virtual card)", 0: "link down"})
    valmap("Zaick forecast", {36500: "not expected to run out"})
    valmap("Zaick result", {0: "KO", 1: "OK"})
    valmap("Zaick fault", {0: "OK", 1: "Problem"})
    speed = 'net.if.get.speed["{#IFNAME}"]'
    nr = 'zaick.net.util["{#IFNAME}"]'
    oper = 'net.if.get.operstate["{#IFNAME}"]'
    mac(
        "ZAICK.IF.BPS",
        0,
        0,
        "Nominal speed in bit/s if missing, interface context. 0 = N/A.",
        pat="^[0-9]+$",
    )
    ni[speed].update(
        value_type="FLOAT",
        valuemap={"name": "Zaick speed"},
        preprocessing=[
            js(
                "var x=JSON.parse(value),s=Number(x.speed),fb=Number("
                + ctx("ZAICK.IF.BPS", "IFNAME")
                + "); if(/^(down|lowerlayerdown|notpresent)$/.test(x.operational_state))return 0;return s>0&&s<4294967295?s*1000000:(fb>0?fb:-1);"
            ),
            pp("DISCARD_UNCHANGED_HEARTBEAT", "1h"),
        ],
    )
    for x in ("in", "out"):
        for y in ("errors", "dropped"):
            ni["net.if.get." + x + "." + y + '["{#IFNAME}"]']["value_type"] = "FLOAT"
        item(
            "zaick.net." + x + '.pps["{#IFNAME}"]',
            "NIC {#IFNAME} · packets " + x,
            "network",
            "!pps",
            "FLOAT",
            'net.if.get.values["{#IFNAME}"]',
            [jp("$." + x + ".packets"), pp("CHANGE_PER_SECOND")],
            rule=net,
        )
    for f in ("mac",):
        item(
            "zaick.net." + f + '["{#IFNAME}"]',
            "NIC {#IFNAME} · " + f,
            "network",
            "",
            "CHAR",
            'net.if.get.config["{#IFNAME}"]',
            [jp("$." + f), pp("DISCARD_UNCHANGED_HEARTBEAT", "6h")],
            rule=net,
        )
    ni[oper]["preprocessing"] = [
        js(
            'var x=JSON.parse(value),s=x.operational_state;if(s==="unknown"&&Number(x.carrier)===1)return 6;var i={unknown:0,notpresent:1,down:2,lowerlayerdown:3,testing:4,dormant:5,up:6};return s in i?i[s]:0;'
        )
    ]
    s = "last(//" + speed + ")"
    mx = 'max(last(//net.if.get.in["{#IFNAME}"]),last(//net.if.get.out["{#IFNAME}"]))'
    nic = item(
        nr,
        "NIC {#IFNAME} · saturation",
        "network",
        "%",
        "FLOAT",
        calc=f"({s}>0)*100*{mx}/({s}+({s}=0))-({s}<=0)",
        rule=net,
        vm="Zaick availability",
    )
    net["trigger_prototypes"].pop(1)
    down = ni[oper]["trigger_prototypes"][0]
    for tr in net["trigger_prototypes"]:
        tr["dependencies"][0]["expression"] = down["expression"]
    trig(
        nic,
        "NIC {#IFNAME}: banda satura",
        sat(nr, ctx("IF.UTIL.MAX", "IFNAME")),
        proto=True,
        dep=down,
    )
    if home:
        error = net["trigger_prototypes"][1]
        error.pop("event_name")
        error["expression"] = error["expression"].replace("5m", "15m")
        error["recovery_expression"] = error["recovery_expression"].replace("5m", "15m")
    gnet = graph("Saturazione · {#IFNAME}", [nr], net, True)


    # Local telemetry. No system.run or sudo on the agent side.
    def raw(mode,age,period):
        k='vfs.file.contents[/var/lib/zaick-linux/'+mode+'.json]'
        item(k,'Zaick · snapshot '+mode,'raw',vt='TEXT',delay=period,history='0',pre=[pp('CHECK_NOT_SUPPORTED','-1',skip=True),js('var x=JSON.parse(value); if(!x.epoch || Math.abs(Date.now()/1000-x.epoch)>'+str(age)+') return null;return value;'),pp('DISCARD_UNCHANGED_HEARTBEAT','30m')]);return k
    fast=raw('fast',180,'30s');slow=raw('slow',900,'2m')
    labels={'cpu_temp':'CPU · maximum temperature','health.score':'Health index','health.summary':'Diagnosis','health.complete':'Required coverage','health.coverage':'Weight assessed','systemd.failed':'Failed units','systemd.down':'Critical services missing','journal.lines':'Selected log','inventory.cpu':'CPU · detected model','inventory.cores':'Exposed cores','inventory.ram':'Detected RAM','table':'Machine sheet','inventory.threads':'Threads / vCPUs','inventory.sockets':'Sockets','inventory.virt':'Virtualization','inventory.ip':'IP addresses','inventory.vram':'Detected VRAM','inventory.gpu_count':'GPUs detected','inventory.gpu_models':'GPU models'}
    def spec(s):
        f,_,u=s.partition(':');vt={'s':'CHAR','t':'TEXT','f':'FLOAT','%':'FLOAT','°C':'FLOAT','ms':'FLOAT','flt':'FLOAT','d':'FLOAT'}.get(u,'UNSIGNED');unit='' if u in ('s','t','f','ok','bad','flt','rate') else {'sec':'s','ms':'!ms','d':'!d'}.get(u,u)
        return f,unit,vt,{'ok':'Zaick result','bad':'Zaick fault'}.get(u)
    def scalar(prefix,fields,parent=fast):
        for field in fields.split():
            f,unit,vt,vm=spec(field);path=(prefix+'.' if prefix else '')+f;key='zaick.'+path;prep=[jp('$.'+path)]
            if field.endswith(':rate'):prep.append(pp('CHANGE_PER_SECOND'));vt='FLOAT';unit='!op/s'
            if path=='health.score':prep=[js('var h=JSON.parse(value).health;return typeof h.score==="number"?h.score:-1;')];vt='FLOAT';vm='Zaick availability'
            tr={'systemd.state':{'initializing':'starting'},'security.firewall':{'inactive':'none active'}}.get(path)
            if tr:prep.append(js('var m='+json.dumps(tr,ensure_ascii=False)+';return m[value]||value;'))
            if prefix=='inventory':prep.append(pp('DISCARD_UNCHANGED_HEARTBEAT','6h'))
            item(key,labels.get(path,path.replace('.',' · ').replace('_',' ')),prefix or 'system',unit,vt,parent,prep,history='30d' if path=='journal.lines' else ('3d' if vt=='TEXT' else '14d'),vm=vm)
    scalar('','epoch:unixtime cpu_temp:°C table:t environment:t missing_mounts:t missing_nics:t missing_devices:t forks:rate')
    scalar('health','score:f summary:t complete:ok coverage:% blocked:bad');scalar('inventory','cores sockets virt:s vendor:s model:s bios:s ip:s gpu_count gpu_models:t vram:B')
    scalar('systemd','state:s failed down restarts');scalar('process','zombie blocked sleeping stopped threads top_cpu:t top_ram:t top_threads:t top_read:t top_write:t')
    scalar('journal','ok:ok total critical oom kernel warning error storage auth service network crash hardware lines:t summary:t')
    scalar('access','ok:ok recent hour day last:t top:t')
    scalar('network','route:ok CurrEstab RetransSegs:rate AttemptFails:rate InErrors:rate closewait timewait conntrack:%')
    scalar('psi',' '.join(k+'_'+str(sec)+':%' for k in ['cpu_some','memory_some','memory_full','io_some','io_full'] for sec in (10,60,300)))
    scalar('maintenance','updates security reboot:bad kernel:s detail:t',slow);scalar('security','uid0 firewall:s mac:s ports:t detail:t bad:bad',slow)
    item('zaick.slow.epoch','Last extended snapshot','system','unixtime',parent=slow,pre=[jp('$.epoch')])
    # Details for the alert titles: taken from data already collected, without updating the collector.
    DETAIL = {
        'systemd': "var u=(d.services||[]).filter(function(x){return x.failed;}).map(function(x){return x.id+(x.why?' ('+x.why+')':'');});return u.length?cut(u):'no failed units';",
        'down': "var u=(d.services||[]).filter(function(x){return x.down;}).map(function(x){return x.id;});return u.length?cut(u):'none down';",
        # Only when there are critical events: otherwise the last known one stays.
        'critical': "var j=d.journal||{};if(!j.critical)return null;var l=String(j.lines||'').split('\\n').filter(Boolean),c=l.filter(function(x){return / · (Critico|Critical) · /.test(x);});if(!c.length)c=l.slice(-1);"
                    "var s=[];c.forEach(function(x){x=x.split(' · ').slice(2).join(' · ');if(x&&s.indexOf(x)<0)s.push(x);});if(!s.length)return j.critical+' events, text not available';return s[0]+(s.length>1?' (+'+(s.length-1)+')':'');",
        'missing': "var m=String((d.health||{}).summary||'').match(/(?:Mancano|Missing): ([^·]+)/);return m?m[1].trim():'no data missing';",
        'blocked': "return (d.process||{}).blocked_names||'names not available';",
        'zombie': "return (d.process||{}).zombie_names||'names not available';",
    }
    for k, code in DETAIL.items():
        item('zaick.detail.'+k, 'Detail · '+k, 'system', '', 'TEXT', fast,
             [js("var d=JSON.parse(value);function cut(a){return a.slice(0,5).join(', ')+(a.length>5?' and '+(a.length-5)+' more':'');}"+code)])
    # Protection against missing data, dependencies to avoid alert storms.
    off=it['zabbix[host,agent,available]']['triggers'][0]
    for k,tm,label in [('epoch','4m','base'),('slow.epoch','16m','esteso')]:
        ena=mac('ZAICK.'+('SLOW' if 'slow' in k else 'FAST')+'.REQUIRED',0,0,'Warning when the '+{'base':'basic','esteso':'extended'}[label]+' collection stops: 0 = off (default), 1 = on. Set it to 1 on the hosts where the collector is installed',pat='^[01]$')
        tr=trig(it['zaick.'+k],'snapshot '+label+' assente',f'{ena}=1 and nodata({ptr("zaick."+k)},{tm})=1','AVERAGE','availability',dep=off)
        if k=='epoch':stale=tr
    def warn(k,title,cond,level='WARNING',scope='availability'):
        kk='zaick.'+k;return trig(it[kk],title,cond.replace('@',ptr(kk)),level,scope,dep=stale)
    warn('health.complete','telemetria incompleta','max(@,4m)=0 and count(@,4m)>=3','WARNING');warn('systemd.down','servizi critici non attivi','min(@,'+('3m' if home else '1m')+')>0','HIGH')
    failed_units=warn('systemd.failed','unità systemd fallite','min(@,'+('5m' if home else '1m')+')>0');degraded=warn('systemd.state','sistema degradato','count(@,'+('10m' if home else '2m')+',"ne","degraded")=0 and count(@,'+('10m' if home else '2m')+')>='+('9' if home else '2')+' and last(@)="degraded"','INFO')
    # The degraded state is the effect of the failed units: one alert less for the same fault.
    degraded['dependencies'].append({n:failed_units[n] for n in ('name','expression')})
    for k in ('missing_mounts','missing_nics','missing_devices'):warn(k,'risorse obbligatorie assenti · '+k,'last(@)<>"—"','HIGH')
    warn('cpu_temp','temperatura CPU elevata','min(@,5m)>='+mac('ZAICK.TEMP.CPU',85,95,'Maximum CPU temperature in °C'),'HIGH','hardware')
    for k in ['zombie','blocked']:warn('process.'+k,'processi '+k+' persistenti','min(@,5m)>'+mac('ZAICK.PROC.'+k.upper(),3,10,'Number of '+k+' processes'))
    warn('journal.critical','eventi gravi nel journal','max(@,5m)>0','HIGH','logs');warn('access.recent','errori di autenticazione ripetuti','last(@)>='+mac('ZAICK.AUTH.MAX',8,25,'Failed login attempts in 5 minutes (SSH, console, su/sudo, Proxmox web)'),'WARNING','security')
    warn('security.uid0','più identità UID 0','last(@)>1','DISASTER','security');warn('security.bad','policy di sicurezza non rispettata','last(@)=1','WARNING','security')
    if not home:warn('maintenance.security','aggiornamenti di sicurezza disponibili','last(@)>0','INFO','maintenance')
    if not home:
        for res in ['cpu_some','memory_full','io_full']:warn('psi.'+res+'_60','pressione '+res,'min(@,5m)>'+mac('ZAICK.PSI.'+res.upper(),50 if res=='cpu_some' else 15,desc='Linux PSI pressure in %',pat=pct),'WARNING','performance')
    def discovery(key,label,fields,master):
        macroid='{#ZID}';base='ZAICK.'+key.upper();f1=filt(base+'.MATCHES','^.+$');f2=filt(base+'.NOT_MATCHES','^$')
        path='$.'+key;rule=dict(uuid=uid('lld/'+key),name='Zaick · '+label,key='zaick.'+key+'.discovery',type='DEPENDENT',master_item={'key':master},lifetime='7d',enabled_lifetime_type='DISABLE_AFTER',enabled_lifetime='1h',lld_macro_paths=[dict(lld_macro=macroid,path='$.id')],filter=dict(evaltype='AND',conditions=[dict(macro=macroid,value=f1),dict(macro=macroid,value=f2,operator='NOT_MATCHES_REGEX')]),preprocessing=[jp(path),js('return JSON.stringify(JSON.parse(value).map(function(x){return {id:x.id};}));'),pp('DISCARD_UNCHANGED_HEARTBEAT','1h')],item_prototypes=[]);R.append(rule)
        def kk(f):return 'zaick.'+key+'.'+f+'["{#ZID}"]'
        parent=kk('raw');item(parent,label+' {#ZID} · data','raw','','TEXT',master,[jp(path+'[?(@.id=="{#ZID}")].first()')],rule=rule,history='0')
        for fld in fields.split():
            f,u,v,vm=spec(fld);prep=[jp('$.'+f)]
            if v=='CHAR' or (key=='services' and f in ['critical','enabled']):prep.append(pp('DISCARD_UNCHANGED_HEARTBEAT','1h'))
            if key=='containers' and f in ('rx','tx','read','write'):prep.append(pp('CHANGE_PER_SECOND'));u,v='Bps','FLOAT'
            d=item(kk(f),label+' {#ZID} · '+f,key,u,v,parent,prep,rule=rule,vm=vm);d['tags'].append(tag('resource',macroid))
            def pt(title,expr,severity='WARNING',scope='availability',rec=None):
                return trig(d,label+' {#ZID}: '+title,expr.replace('@',ptr(kk(f))),severity,scope,True,rec=rec)
            if f=='ok':pt('esito negativo','last(@)=0','DISASTER' if key in ['smart','pools'] else 'HIGH')
            if f=='bad':pt('stato anomalo','last(@)=1','AVERAGE')
            if key=='smart':
                if f in ['pending','uncorrectable','critical']:pt(f+' non nullo','last(@)>0','HIGH','hardware')
                if f in ['crc','reallocated','media_errors','unsafe']:pt('incremento '+f,'change(@)>0','WARNING','hardware')
                if f=='wear':pt('usura elevata','last(@)>='+mac('ZAICK.SSD.WEAR',90,98,'SSD wear percentage'),'HIGH','hardware')
                if f=='temp':
                    hdd=mac('ZAICK.HDD.TEMP',50,55,'HDD temperature in °C');ssd=mac('ZAICK.SSD.TEMP',70,80,'Flash temperature in °C');kind=L(kk('kind'))
                    trig(rule,'SMART {#ZID}: temperatura elevata',f'({kind}="HDD" and {L(kk(f))}>={hdd}) or ({kind}<>"HDD" and {L(kk(f))}>={ssd})','HIGH','hardware',True)
            if key=='services':
                if f in ('down','failed','stuck'):
                    mac('ZAICK.SYSTEMD.ALERT',1,1,'Enable unit alerts, unit name context (1/0)',pat='^[01]$')
                    mins={'down':(1,3),'failed':(1,5),'stuck':(3,10)}[f][home];pt(f,ctx('ZAICK.SYSTEMD.ALERT','ZID')+'=1 and '+f'min(@,{mins}m)=1 and count(@,{mins+1}m)>={mins+1}', 'HIGH' if f=='down' else 'WARNING')
                if f=='restarts':
                    lim=mac('ZAICK.SYSTEMD.RESTART.MAX',3,5,'Automatic unit restarts');dur=mac('ZAICK.SYSTEMD.RESTART.PERIOD','5m','10m','Systemd restart window');pt('riavvii ripetuti',ctx('ZAICK.SYSTEMD.ALERT','ZID')+'=1 and '+f'last(@)-min(@,{dur})>={lim}')
            if key=='backups' and f=='age':
                mac('ZAICK.BACKUP.MAX','36h','72h','Maximum backup age per ID');pt('backup scaduto','last(@)>'+ctx('ZAICK.BACKUP.MAX','ZID'),'HIGH')
            if key=='nfs' and f=='timeouts':pt('timeout verso il server','min(@,'+('15m' if home else '5m')+')>0','WARNING')
            if key=='checks' and f=='days':pt('certificato prossimo a scadenza','last(@)<'+mac('ZAICK.TLS.DAYS',21,10,'Days left on TLS certificate'))
        return rule,kk
    def ll(k,n,f,m,graphs=()):
        rule,key=discovery(k,n,f,m)
        for suffix,keys,percent in graphs:graph(n+' {#ZID} · '+suffix,[key(x) for x in keys.split()],rule,percent)
    ll('cores','Core','util:%',fast,[('CPU','util',True)])
    ll('nfs','NFS','server:s read:Bps write:Bps read_ms:ms write_ms:ms timeouts',fast,[('Traffico','read write',False),('Latenza','read_ms write_ms',False)])
    if nas:
        rule,kk=discovery('shares','Condivisa','folders:t missing:t ok:ok pused:% used:B total:B',fast)
        sp={x['key']:x for x in rule['item_prototypes']};pk=kk('pused');sp[pk]['history']='35d'
        # Collector data (one minute, read every 30 s): a time window, not an exact number of samples.
        hold=lambda m:f'min({ptr(pk)},{"10m" if home else "5m"})>={m} and count({ptr(pk)},{"10m" if home else "5m"})>={8 if home else 4}'
        crit=trig(sp[pk],'Condivisa {#ZID}: spazio quasi esaurito',hold(ctx('ZAICK.SHARE.PUSED.CRIT','ZID')),'HIGH','capacity',True)
        trig(sp[pk],'Condivisa {#ZID}: spazio in esaurimento',hold(ctx('ZAICK.SHARE.PUSED.WARN','ZID')),'WARNING','capacity',True,crit)
        mac('ZAICK.SHARE.PUSED.WARN',80,90,'Space behind the exported folders: early warning (%), path context',pat=pct);mac('ZAICK.SHARE.PUSED.CRIT',90,95,'Space behind the exported folders: critical (%), path context',pat=pct)
        fk=kk('forecast');fc=item(fk,'Condivisa {#ZID} · forecast','forecast','!d','FLOAT',calc=f'timeleft(//{pk},7d,100)/86400',pre=[js('var n=Number(value); return (n<0||n>36500) ? 36500 : n;')],rule=rule,delay='1h',vm='Zaick forecast')
        mac('ZAICK.SHARE.FORECAST',1,1,'Predicted fill-up warning for the exported folders, path context: 1 on, 0 off',pat='^[01]$')
        ft=trig(fc,'Condivisa {#ZID}: si riempie entro pochi giorni',f'{ctx("ZAICK.SHARE.FORECAST","ZID")}=1 and max({ptr(fk)},#2)<{{$ZAICK.FS.DAYS}} and last({ptr(pk)})>=50','AVERAGE','capacity',True)
        ft['opdata']='full in {{ITEM.LASTVALUE1}.fmtnum(1)} days · used {{ITEM.LASTVALUE2}.fmtnum(0)}%'
        ft['description']='At the rate of the last few days the space behind the NFS folders runs out before the {$ZAICK.FS.DAYS} threshold: the machines that mount them will no longer be able to write.'
        graph('Condivisa {#ZID} · Spazio',[pk],rule,True)
    ll('services','Unità','active:s sub:s enabled:s restarts ram:B cpu:% failed:bad stuck:bad down:bad critical',fast,[('CPU','cpu',False),('RAM','ram',False)])
    ll('smart','SMART','model:s kind:s ok:ok temp:°C hours:h wear:% reallocated pending uncorrectable crc media_errors spare:% critical unsafe powercycles',slow,[('Temperatura','temp',False),('Usura','wear',True)])
    ll('gpu','GPU','model:s temp:°C util:% vram:B used:B pused:%',slow,[('GPU e VRAM','util pused',True)])
    ll('pools','Pool','kind:s state:s ok:ok pused:% metadata:% progress:% errors detail:t',slow,[('Capacità','pused metadata',True)])
    ll('containers','Container','state:s health:s restarts cpu:% ram:B pused:% rx:B tx:B read:B write:B oom:bad bad:bad',slow,[('CPU','cpu',False),('RAM','pused',True)])
    ll('backups','Backup','age:sec duration:sec size:B failures ok:ok detail:t',slow,[('Durata','duration',False)])
    ll('checks','Test','kind:s state:t ok:ok ms:ms loss:% jitter:ms days:d',slow,[('Latenza','ms jitter',False)])
    # Plain reason for each resource, used in the alert titles.
    WHY = {
        'services': "return x.why||('state '+x.active+(x.sub?'/'+x.sub:''));",
        'smart': "var a=[];[['pending','pending'],['uncorrectable','uncorrectable'],['reallocated','reallocated'],['media_errors','media errors']].forEach(function(k){if(x[k[0]]>0)a.push(x[k[0]]+' '+k[1]);});return (x.model||'unknown model')+(a.length?' · sectors: '+a.join(', '):'');",
        'pools': "return [x.state,x.detail].filter(Boolean).join(' · ')||'details not available';",
        'containers': "return [x.state,x.health&&x.health!=='none'?x.health:'',x.oom?'out of memory':'',x.restarts?x.restarts+' restarts':''].filter(Boolean).join(' · ')||'details not available';",
        'backups': "return x.detail||'details not available';",
        'checks': "return x.state||'details not available';",
    }
    for fam, code in WHY.items():
        rule = next(r for r in R if r['key'] == 'zaick.' + fam + '.discovery')
        item('zaick.' + fam + '.why["{#ZID}"]', fam + ' why', fam, '', 'TEXT', 'zaick.' + fam + '.raw["{#ZID}"]',
             [js('var x=JSON.parse(value);' + code)], rule=rule)
    graph('Zaick · CPU e memoria',['system.cpu.util','vm.memory.util','zaick.swap'],percent=True)
    graph('Zaick · pressione Linux',['zaick.psi.'+k+'_60' for k in ('cpu_some','memory_some','io_some')],percent=True)
    graph('Zaick · temperatura CPU',['zaick.cpu_temp']) if not vm else None;graph('Zaick · salute',['zaick.health.score'],percent=True)


    # HTML dashboard cards: values clear at a glance ("RAM in use 2.5 / 7.8 GB"), Zaick colours.
    # The JavaScript of each card lives in src/cards/<name>.js (first line: source and title).
    CARD_DIR = Path(__file__).with_name('cards')
    JS_PRE = (CARD_DIR / '_prelude.js').read_text()
    CARDS = {}
    for path in sorted(CARD_DIR.glob('[a-z]*.js')):
        head, _, code = path.read_text().partition('\n')
        src, label = re.fullmatch(r'// source: (\S+) · title: (.+)', head).groups()
        CARDS[path.stem] = (src, label, code)
    item('vfs.file.contents[/proc/meminfo]', 'RAM · kernel data (raw)', 'raw', '', 'TEXT', history='0')
    item('vfs.fs.get', 'Filesystem · full list (raw)', 'raw', '', 'TEXT', delay='5m', history='0')
    item('vfs.file.exists[/etc/systemd/system/zaick-fast.timer]', 'Monitoring · Zaick collector installed', 'system', '', 'UNSIGNED', delay='10m', history='7d', vm='Zaick result')
    # Sources dedicated to the cards: if the file is missing (collector not installed) the card says so instead of staying empty.
    for mode, period_ in (('fast', '1m'), ('slow', '2m')):
        miss = {"type": "CHECK_NOT_SUPPORTED", "parameters": ["-1"], "error_handler": "CUSTOM_VALUE", "error_handler_params": '{"missing":1}'}
        item(f'vfs.file.contents[/var/lib/zaick-linux/{mode}.json,UTF-8]', 'Zaick · '+('basic' if mode=='fast' else 'extended')+' collection (card source)', 'raw', '', 'TEXT', pre=[miss], delay=period_, history='0')
    CARD_MASTER = {'meminfo': 'vfs.file.contents[/proc/meminfo]', 'fsget': 'vfs.fs.get', 'collector': 'vfs.file.exists[/etc/systemd/system/zaick-fast.timer]',
                   'fast': 'vfs.file.contents[/var/lib/zaick-linux/fast.json,UTF-8]', 'slow': 'vfs.file.contents[/var/lib/zaick-linux/slow.json,UTF-8]'}
    GUARD = {'fast': 360, 'slow': 1500}
    for name, (src, label, code) in CARDS.items():
        if name == 'shares' and not nas:
            continue
        code = f"var NAS={int(nas)};" + code
        if src in GUARD and name != 'status':
            code = f"var g=GUARD(value,{json.dumps(label.upper())},{GUARD[src]});if(g)return g;" + code
        item('zaick.card.' + name, 'Card · ' + label, 'dashboard', '', 'TEXT', CARD_MASTER.get(src, src),
             [js(JS_PRE + code), pp('DISCARD_UNCHANGED_HEARTBEAT', '30m')], history='1h')
    inst = it['vfs.file.exists[/etc/systemd/system/zaick-fast.timer]']
    t_inst = trig(inst, 'collector non installato', 'last(/' + host + '/vfs.file.exists[/etc/systemd/system/zaick-fast.timer])=0', 'WARNING', 'availability')
    t_inst['description'] = ("The zaick-linux collector is not installed on this host: temperature, SMART, services, logs, "
                             "backups and health are missing. Install the package (sudo sh install.sh --with-journal). The problem closes by itself "
                             "when the collector is installed; it cannot be closed by hand.")
    # Host dashboard, 72-column grid, explicit time windows; colours not tied to notifications.
    for short,key in [('fs','vfs.fs.dependent.size[*,pused]'),('net','zaick.net.util[*]'),('disk','vfs.dev.util[*]')]:
        item('zaick.max.'+short,'Current peak · '+short,'overview','%','FLOAT',calc='max(last_foreach(//'+key+',5m))',vm='Zaick availability')
    G,Y,O,RD,NA='22C55E','EAB308','F97316','EF4444','94A3B8'
    scale=[(-1,NA),(0,G),(40.000001,Y),(60.000001,O),(90.000001,RD)];inv=[(-1,NA),(0,RD),(40,O),(70,Y),(90,G)];ok=[(0,RD),(1,G)];bad=[(0,G),(1,RD)];link=[(-1,NA),(0,RD),(100000000,O),(100000001,Y),(1000000000,G)]
    pages=[];t['dashboards']=[dict(uuid=uid('dashboard'),name='Zaick Linux · '+profile+' · '+kind_name,pages=pages)];counter=0
    def page(n):
        global W
        W=[];pages.append(dict(name=f'{len(pages)+1:02d} · '+n,widgets=W))
        OFF[0]=0
    def card(name,x,y,ww,hh):
        k='zaick.card.'+name;w('itemhistory',CARDS[name][1],x,y,ww,hh,[ref(k,'columns.0.itemid'),field('columns.0.name',CARDS[name][1]),field('columns.0.display',4),field('layout',1),field('show_lines',1),field('show_timestamp',0),field('show_column_header',0)]+period('1h'),hide=True)
    def top(specs,height):
        for spec in specs:card(*spec)
        OFF[0]=height
    def field(n,v,ty=None):return {'type':ty or ('INTEGER' if isinstance(v,int) else 'STRING'),'name':n,'value':str(v) if not isinstance(v,dict) else v}
    def ref(k,n='itemid.0'):return field(n,dict(host=host,key=k),'ITEM')
    OFF=[0]
    def w(tp,title,x,y,ww,hh,fs=None,hide=False):
        global counter
        counter+=1;a=dict(type=tp,name=title,x=str(x),y=str(int(y)+OFF[0]),width=str(ww),height=str(hh));fs=list(fs or [])
        if hide:a['hide_header']='YES'
        if tp in ['svggraph','graphprototype','honeycomb','itemhistory','problems','toptriggers']:fs.append(field('reference',f'Z{counter:04d}'))
        if fs:a['fields']=fs
        W.append(a)
    def color(st):return [field('thresholds.'+str(i)+'.'+k,str(v)) for i,(l,c) in enumerate(st or []) for k,v in [('color',c),('threshold',l)]]
    def tile(k,label,x,y,width=12,h=2,st=None,d=0):w('item',label,x,y,width,h,[ref(k),field('show.0',2),field('decimal_places',d)]+color(st))
    def row(y,ls,h=2):
        width=72//len(ls)
        for i,s in enumerate(ls):tile(s[0],s[1],width*i,y,width,h,*s[2:])
    def gauge(k,label,x,y,width=12,cap=100):
        w('gauge',label,x,y,width,4,[ref(k),field('angle',270),field('min','0'),field('max',str(cap)),field('decimal_places',1),field('th_show_arc',1),field('value_arc_size',18),field('empty_color',NA)]+[field('show.'+str(i),v) for i,v in enumerate([2,3,4,5])]+color([c for c in scale if c[0]>=0]))
    def period(ago='48h'):return [field('time_period.from','now-'+ago),field('time_period.to','now')]
    def plot(title,keys,x,y,width=36,h=5):
        f=period()+[field('legend_statistic',1),field('righty',0),field('legend_columns',min(len(keys),2)),field('legend_lines',len(keys))]
        for i,k in enumerate(keys):
            p='ds.'+str(i)+'.';f.extend([field(p+'color.0',['38BDF8','A78BFA','14B8A6','F59E0B','EC4899','8BBA44'][i]),field(p+'dataset_type',0),ref(k,p+'itemids.0'),field(p+'width',2),field(p+'fill',2 if not i else 0)])
        w('svggraph',title+' · 48 h',x,y,width,h,f)
    def pplot(title,series,x,y,width=24,h=5):
        f=period()+[field('legend_statistic',0),field('righty',0),field('legend_columns',2)]
        for i,(pattern,label,pal,invert) in enumerate(series):
            p='ds.'+str(i)+'.';f.extend([field(p+'dataset_type',1),field(p+'items.0',pattern),field(p+'data_set_label',label),field(p+'color_palette',pal),field(p+'width',2),field(p+'fill',3),field(p+'transparency',3)])
            if invert:f.append(field(p+'invert_values',1))
        w('svggraph',title+' · 48 h',x,y,width,h,f)
    def honey(title,pattern,x,y,width=36,h=5,st=scale):
        f=[field('items.0',pattern),field('primary_label','{ITEM.NAME}'),field('secondary_label_decimal_places',1),field('bg_color',NA),field('interpolation',0)]+color(st);w('honeycomb',title,x,y,width,h,f)
    def gp(title,g,y,x=0,width=72,cols=2,rows=2):
        w('graphprototype',title+' · 48 h',x,y,width,5*rows,period()+[field('graphid.0',dict(host=host,name=g),'GRAPH_PROTOTYPE'),field('source_type',2),field('columns',cols),field('rows',rows)])
    def history(k,title,x,y,width=36,h=6,lines=1,ago='48h'):
        w('itemhistory',title,x,y,width,h,[ref(k,'columns.0.itemid'),field('columns.0.name',title),field('columns.0.display',1),field('columns.0.monospace_font',1),field('show_lines',lines),field('show_timestamp',int(lines>1)),field('show_column_header',0)]+period(ago))
    def problems(y,x=0,ww=72,h=6,past=False):w('problems','Event history' if past else 'Open problems',x,y,ww,h,[field('show',2 if past else 3),field('show_opdata',1),field('show_lines',30 if past else 10)]+(period('7d') if past else []))
    cpu='system.cpu.util';mem='vm.memory.util';utc='system.uptime';temp='zaick.cpu_temp';nt='zaick.max.net';ct='zaick.health.complete';hs='zaick.health.score';z='zaick.';env='zaick.environment'
    io='system.cpu.util[,iowait]';psio='zaick.psi.io_some_60'
    traffic=[('Interface * · received traffic','Received',5,False),('Interface * · sent traffic','Sent',9,True)]
    # Few pages, different per machine type: the first says whether all is well, the others explain why.
    # All other data is still collected and can be browsed in Monitoring → Latest data.
    remain=[(0,RD),(3,O),(14,Y),(30,G)]
    def cards(y,*names):
        for i,n in enumerate(names):card(n,i*(72//len(names)),y,72//len(names),2)
    def head():
        card('status',0,0,36,3);w('problems','Open alerts · to fix',36,0,36,3,[field('show',3),field('show_opdata',0),field('show_timeline',0),field('show_lines',10)])
    diskio=[('Disk * · read speed','Read',5,False),('Disk * · write speed','Write',9,True)]
    page('Overview');head()
    if nas:
        cards(3,'cpu','ram','temp','uptime')
        card('shares',0,5,36,4);card('smart',36,5,36,4)
        pplot('Shared folders · used space %',[('Shared space * · used space %','Space',3,False)],0,9,24);pplot('Disks · read and write',diskio,24,9,24);pplot('Network traffic',traffic,48,9,24)
    elif vm:
        cards(3,'cpu','ram','services','uptime')
        card('disks',0,5,36,4);card('net',36,5,36,4)
        plot('CPU and RAM',[cpu,mem],0,9);pplot('Network traffic',traffic,36,9,36)
    else:
        cards(3,'cpu','ram','temp','uptime')
        card('guests',0,5,36,4);card('disks',36,5,36,4)
        card('smart',0,9,36,3);card('pools',36,9,36,3)
        plot('CPU and RAM',[cpu,mem],0,12);pplot('Network traffic',traffic,36,12,36)
    if nas:
        page('Shared folders');card('shares',0,0,36,4);honey('Days until full','Shared space * · days until full',36,0,36,4,st=remain)
        pplot('Used space %',[('Shared space * · used space %','Space',3,False)],0,4,72)
        card('disks',0,9,36,4);honey('Disk growth · 24 hours','FS * · growth 24 h',36,9,36,4,None)
    if vm:
        page('Disks and network folders');card('disks',0,0,36,4);honey('Days until full','FS * · days until space runs out',36,0,36,4,st=remain)
        pplot('Used space %',[('FS * · used space %','Space',3,False)],0,4,36);pplot('Read and write',diskio,36,4,36)
        pplot('Network folders (NFS) · traffic',[('NFS * · read','Read',5,False),('NFS * · write','Write',9,True)],0,9,36);pplot('Network folders (NFS) · latency',[('NFS * · read latency','Read',5,False),('NFS * · write latency','Write',9,False)],36,9,36)
    else:
        page('Disks');card('smart',0,0,36,4);card('pools',36,0,36,4)
        honey('Disk temperature','SMART * · temperature',0,4,36,3);honey('Busy %','Disk * · busy %',36,4,36,3)
        pplot('Read and write',diskio,0,7,36);pplot('Latency',[('Disk * · read latency','Read',5,False),('Disk * · write latency','Write',9,False)],36,7,36)
        if not nas:
            pplot('Used space %',[('FS * · used space %','Space',3,False)],0,12,36);honey('Days until full','FS * · days until space runs out',36,12,36,5,st=remain)
    if role=='baremetal':
        page('VMs, containers and backups');card('guests',0,0,36,5);card('backups',36,0,36,5)
        pplot('CPU per VM and container',[('Container * · CPU','CPU',5,False)],0,5,36);pplot('RAM % of the limit',[('Container * · RAM %','RAM',9,False)],36,5,36)
    page('Performance');cards(0,'cpu','ram','swap')
    plot('CPU',[cpu,io],0,2);plot('RAM and swap',[mem,'zaick.swap'],36,2)
    plot('Waits (pressure): CPU, RAM, disk',[z+'psi.'+k+'_60' for k in ('cpu_some','memory_some','io_some')],0,7)
    if vm:pplot('Disks busy %',[('Disk * · busy %','Busy',3,False)],36,7,36)
    else:plot('CPU temperature',[temp],36,7)
    history(z+'process.top_cpu','Processes · most CPU',0,12,36,5);history(z+'process.top_ram','Processes · most RAM',36,12,36,5)
    page('Services, logs and security');cards(0,'services','updates','access','collector')
    if role=='baremetal':card('logs',0,2,72,3)
    else:card('logs',0,2,36,3);card('guests' if vm else 'backups',36,2,36,3)
    history(z+'journal.lines','Errors in the logs · last 7 days',0,5,72,6,30,'7d')
    card('system',0,11,36,7);card('access_list',36,11,36,7)


    # Names: clear English names, same UUIDs and keys.
    N={'agent.hostname':'Agent · configured host name','agent.ping':'Agent · reachable','agent.variant':'Agent · variant','agent.version':'Agent · version',
        'kernel.maxfiles':'Kernel · open files limit','kernel.maxproc':'Kernel · process limit','kernel.openfiles':'Kernel · open files','net.if.get':'Network · interfaces (raw data)',
        'proc.num':'Processes · total','proc.num[,,run]':'Processes · running','system.boottime':'System · last boot','system.cpu.intr':'CPU · interrupts per second',
        'system.cpu.load[all,avg1]':'CPU · load average 1 min','system.cpu.load[all,avg5]':'CPU · load average 5 min','system.cpu.load[all,avg15]':'CPU · load average 15 min',
        'system.cpu.num':'CPU · vCPUs / threads','system.cpu.switches':'CPU · context switches per second','system.cpu.util':'CPU · utilization',
        'system.cpu.util[,guest]':'CPU · guest time','system.cpu.util[,guest_nice]':'CPU · guest nice time','system.cpu.util[,idle]':'CPU · idle',
        'system.cpu.util[,interrupt]':'CPU · interrupt time','system.cpu.util[,iowait]':'CPU · I/O wait','system.cpu.util[,nice]':'CPU · nice time',
        'system.cpu.util[,softirq]':'CPU · softirq time','system.cpu.util[,steal]':'CPU · time stolen by the hypervisor','system.cpu.util[,system]':'CPU · kernel time',
        'system.cpu.util[,user]':'CPU · user time','system.hostname':'System · host name','system.localtime':'System · local time','system.sw.arch':'System · architecture',
        'system.sw.os':'System · kernel (full version)','system.sw.packages.get':'System · installed packages','system.swap.size[,free]':'Swap · free',
        'system.swap.size[,pfree]':'Swap · free %','system.swap.size[,total]':'Swap · total','system.uname':'System · description (uname)','system.uptime':'System · uptime',
        'system.users.num':'System · logged-in users','vfs.dev.get[disk_stats,.*]':'Disks · raw data','vfs.file.cksum[/etc/passwd,sha256]':'Security · /etc/passwd checksum',
        'vm.memory.size[available]':'RAM · available','vm.memory.size[pavailable]':'RAM · available %','vm.memory.size[total]':'RAM · total','vm.memory.util':'RAM · utilization',
        'zabbix[host,agent,available]':'Agent · availability','system.sw.os[name]':'System · distribution','system.hw.cpu[0,model]':'CPU · model',
        'vm.memory.size[cached]':'RAM · cache','vm.memory.size[buffers]':'RAM · buffers','zaick.cpu.load':'CPU · load per vCPU (including I/O waits)','zaick.swap':'Swap · utilization',
        'vfs.file.contents[/var/lib/zaick-linux/fast.json]':'Zaick · basic collection (raw data)','vfs.file.contents[/var/lib/zaick-linux/slow.json]':'Zaick · extended collection (raw data)',
        'zaick.epoch':'Zaick · last basic collection','zaick.slow.epoch':'Zaick · last extended collection','zaick.cpu_temp':'CPU · temperature','zaick.table':'System · system sheet',
        'zaick.environment':'System · environment and data not visible','zaick.missing_mounts':'Check · expected mounts missing','zaick.missing_nics':'Check · expected interfaces missing',
        'zaick.missing_devices':'Check · expected disks missing','zaick.forks':'Processes · created per second','zaick.health.score':'Health · index','zaick.health.summary':'Health · diagnosis',
        'zaick.health.complete':'Health · required data present','zaick.health.coverage':'Health · coverage %','zaick.health.blocked':'Health · critical block',
        'zaick.inventory.cores':'CPU · visible cores','zaick.inventory.sockets':'CPU · sockets','zaick.inventory.virt':'System · virtualization','zaick.inventory.vendor':'Hardware · vendor',
        'zaick.inventory.model':'Hardware · model','zaick.inventory.bios':'Hardware · BIOS version','zaick.inventory.ip':'Network · IP addresses','zaick.inventory.gpu_count':'GPU · count',
        'zaick.inventory.gpu_models':'GPU · models','zaick.inventory.vram':'GPU · total VRAM','zaick.systemd.state':'Systemd · state','zaick.systemd.failed':'Systemd · failed units',
        'zaick.systemd.down':'Systemd · required services down','zaick.systemd.restarts':'Systemd · automatic restarts in the minute','zaick.process.zombie':'Processes · zombie',
        'zaick.process.blocked':'Processes · blocked waiting for I/O (D)','zaick.process.sleeping':'Processes · sleeping','zaick.process.stopped':'Processes · stopped',
        'zaick.process.threads':'Processes · total threads','zaick.process.top_cpu':'Processes · top 10 CPU','zaick.process.top_ram':'Processes · top 10 RAM',
        'zaick.process.top_threads':'Processes · top 10 threads','zaick.process.top_read':'Processes · top 10 disk read','zaick.process.top_write':'Processes · top 10 disk write',
        'zaick.journal.ok':'Logs · journal reading','zaick.journal.total':'Logs · events read in the minute','zaick.journal.critical':'Logs · critical events','zaick.journal.oom':'Logs · out of memory (OOM)',
        'zaick.journal.kernel':'Logs · kernel errors','zaick.journal.warning':'Logs · kernel warnings','zaick.journal.error':'Logs · service and application errors','zaick.journal.storage':'Logs · disk errors','zaick.journal.auth':'Logs · failed login lines','zaick.access.ok':'Security · login log reading','zaick.access.recent':'Security · failed logins in the last 5 minutes','zaick.access.hour':'Security · failed logins in the last hour','zaick.access.day':'Security · failed logins in the last 24 hours','zaick.access.last':'Security · last failed login','zaick.access.top':'Security · where failed logins come from (24 hours)',
        'zaick.journal.service':'Logs · service errors','zaick.journal.network':'Logs · network errors','zaick.journal.crash':'Logs · application crashes','zaick.journal.hardware':'Logs · hardware errors',
        'zaick.journal.lines':'Logs · latest events','zaick.journal.summary':'Logs · summary','zaick.network.route':'Network · default route','zaick.network.CurrEstab':'Network · active TCP connections',
        'zaick.network.RetransSegs':'Network · TCP retransmissions per second','zaick.network.AttemptFails':'Network · failed TCP connections per second','zaick.network.InErrors':'Network · UDP errors per second',
        'zaick.network.closewait':'Network · TCP in CLOSE_WAIT','zaick.network.timewait':'Network · TCP in TIME_WAIT','zaick.network.conntrack':'Network · conntrack table %',
        'zaick.maintenance.updates':'Updates · available','zaick.maintenance.security':'Updates · security','zaick.maintenance.reboot':'Updates · reboot required',
        'zaick.maintenance.kernel':'Updates · newest installed kernel','zaick.maintenance.detail':'Updates · status','zaick.security.uid0':'Security · accounts with UID 0',
        'zaick.security.firewall':'Security · firewall','zaick.security.mac':'Security · SELinux / AppArmor','zaick.security.ports':'Security · listening TCP ports',
        'zaick.security.detail':'Security · details','zaick.security.bad':'Security · policy violated','zaick.max.fs':'Filesystem · fullest %','zaick.max.net':'Network · busiest interface %',
        'zaick.max.disk':'Disks · busiest %',
        'zaick.detail.systemd':'Systemd · which units failed','zaick.detail.down':'Systemd · which required services are down','zaick.detail.critical':'Logs · last critical event',
        'zaick.detail.missing':'Health · which data is missing','zaick.detail.blocked':'Processes · which are blocked','zaick.detail.zombie':'Processes · which are zombies'}
    for res,lab in [('cpu','CPU'),('memory','RAM'),('io','I/O')]:
        for kind,kl in [('some','some'),('full','full')]:
            for sec in (10,60,300):N[f'zaick.psi.{res}_{kind}_{sec}']=f'Pressure · {lab} {kl} {sec} s'
    P={'net.if.get.config':'Interface {#IFNAME} · configuration (raw)','net.if.get.in.dropped':'Interface {#IFNAME} · dropped inbound','net.if.get.in.errors':'Interface {#IFNAME} · inbound errors',
        'net.if.get.in':'Interface {#IFNAME} · received traffic','net.if.get.operstate':'Interface {#IFNAME} · link state','net.if.get.out.dropped':'Interface {#IFNAME} · dropped outbound',
        'net.if.get.out.errors':'Interface {#IFNAME} · outbound errors','net.if.get.out':'Interface {#IFNAME} · sent traffic','net.if.get.speed':'Interface {#IFNAME} · link speed',
        'net.if.get.type':'Interface {#IFNAME} · type','net.if.get.values':'Interface {#IFNAME} · statistics (raw)','zaick.net.in.pps':'Interface {#IFNAME} · packets received/s',
        'zaick.net.out.pps':'Interface {#IFNAME} · packets sent/s','zaick.net.mac':'Interface {#IFNAME} · MAC address','zaick.net.util':'Interface {#IFNAME} · bandwidth saturation',
        'vfs.dev.queue_size':'Disk {#DEVNAME} · average queue','vfs.dev.read.await':'Disk {#DEVNAME} · read latency','vfs.dev.read.rate':'Disk {#DEVNAME} · reads/s (IOPS)',
        'vfs.dev.read.time.rate':'Disk {#DEVNAME} · read time (raw)','vfs.dev.read':'Disk {#DEVNAME} · read speed','vfs.dev.stats':'Disk {#DEVNAME} · statistics (raw)',
        'vfs.dev.util':'Disk {#DEVNAME} · busy %','vfs.dev.write.await':'Disk {#DEVNAME} · write latency','vfs.dev.write.rate':'Disk {#DEVNAME} · writes/s (IOPS)',
        'vfs.dev.write.time.rate':'Disk {#DEVNAME} · write time (raw)','vfs.dev.write':'Disk {#DEVNAME} · write speed','vfs.file.contents':'Disk {#DEVNAME} · counters (raw)',
        'vfs.fs.dependent.inode':'FS {#FSNAME} · free inodes %','vfs.fs.dependent.size[{#FSNAME},free]':'FS {#FSNAME} · available space','vfs.fs.dependent.size[{#FSNAME},pused]':'FS {#FSNAME} · used space %',
        'vfs.fs.dependent.size[{#FSNAME},total]':'FS {#FSNAME} · total space','vfs.fs.dependent.size[{#FSNAME},used]':'FS {#FSNAME} · used space','vfs.fs.dependent':'FS {#FSNAME} · read-only',
        'vfs.fs.get':'FS {#FSNAME} · data (raw)','zaick.fs.inodes':'FS {#FSNAME} · used inodes %','zaick.fs.forecast.spazio':'FS {#FSNAME} · days until space runs out',
        'zaick.fs.forecast.inode':'FS {#FSNAME} · days until inodes run out','zaick.fs.growth.24':'FS {#FSNAME} · growth 24 h','zaick.fs.growth.168':'FS {#FSNAME} · growth 7 days',
        'zaick.fs.growth.720':'FS {#FSNAME} · growth 30 days'}
    F={'cores':('Core',{'util':'utilization'}),'services':('Service',{'active':'state','sub':'substate','enabled':'start at boot','restarts':'restarts','ram':'RAM','cpu':'CPU','failed':'failed','stuck':'stuck starting/stopping','down':'required and down','critical':'required'}),
        'smart':('SMART',{'model':'model','kind':'type','ok':'result','temp':'temperature','hours':'power-on hours','wear':'wear','reallocated':'reallocated sectors','pending':'pending sectors','uncorrectable':'uncorrectable sectors','crc':'cable CRC errors','media_errors':'media errors','spare':'available spare','critical':'critical warning','unsafe':'unsafe shutdowns','powercycles':'power cycles'}),
        'gpu':('GPU',{'model':'model','temp':'temperature','util':'utilization','vram':'total VRAM','used':'VRAM used','pused':'VRAM used %'}),
        'pools':('Pool',{'kind':'type','state':'state','ok':'result','pused':'used space %','metadata':'metadata %','progress':'progress','errors':'errors','detail':'details'}),
        'containers':('Container',{'state':'state','health':'health','restarts':'restarts','cpu':'CPU','ram':'RAM','pused':'RAM %','rx':'received traffic','tx':'sent traffic','read':'disk read','write':'disk write','oom':'out of memory','bad':'anomaly'}),
        'backups':('Backup',{'age':'age of last success','duration':'duration','size':'size','failures':'consecutive failures','ok':'result','detail':'details'}),
        'nfs':('NFS',{'server':'server','read':'read','write':'write','read_ms':'read latency','write_ms':'write latency','timeouts':'timeouts'}),
        'shares':('Shared space',{'folders':'exported folders','missing':'missing folders','ok':'result','pused':'used space %','used':'used space','total':'total space','forecast':'days until full'}),
        'checks':('Test',{'kind':'type','state':'outcome','ok':'result','ms':'latency','loss':'packet loss','jitter':'jitter','days':'days until TLS expiry'})}
    RN={'net.if.get.discovery':'Network interfaces','vfs.dev.dependent.discovery':'Disks','vfs.fs.get[short]':'Filesystems'}
    for k,(lab,_) in F.items():
        RN['zaick.'+k+'.discovery']={'cores':'CPU cores','services':'Systemd services','smart':'SMART disks','gpu':'GPUs','pools':'Storage pools','containers':'Containers','backups':'Backups','checks':'Network tests','nfs':'NFS shares','shares':'Folders exported over NFS'}[k]
    for x in I:
        if x['key'] in N:x['name']=N[x['key']]
        elif not x['key'].startswith(('zaick.max','zaick.card.','vfs.file.contents[/proc/meminfo]','vfs.fs.get','vfs.file.exists[','vfs.file.contents[/var/lib/zaick-linux/fast.json,UTF-8]','vfs.file.contents[/var/lib/zaick-linux/slow.json,UTF-8]')):raise ValueError('missing name '+x['key'])
    for r in R:
        r['name']=RN[r['key']]
        for x in r['item_prototypes']:
            k=x['key'];base=k.split('[')[0];fam=k.split('.')[1] if k.startswith('zaick.') else ''
            if k in P:x['name']=P[k]
            elif base in P:x['name']=P[base]
            elif fam in F:
                lab,fl=F[fam];f=base.split('.')[-1];x['name']=lab+' {#ZID} · '+('reason' if f=='why' else fl.get(f) or 'data (raw)')
            else:raise ValueError('missing name '+k)
    # Trigger names. The keys are the internal titles, in Italian like the first release: the trigger UUIDs
    # come from them (see trig()), so they stay as they are; only the values are what users see.
    TN={'Zaick: FS {#FSNAME}: mount di rete quasi pieno':'Network mount {#FSNAME}: almost full','Zaick: Condivisa {#ZID}: esito negativo':'Shared space {#ZID}: folder unavailable',
        'Zaick: Condivisa {#ZID}: spazio quasi esaurito':'Shared space {#ZID}: almost full','Zaick: Condivisa {#ZID}: spazio in esaurimento':'Shared space {#ZID}: running out',
        'Zaick: Condivisa {#ZID}: si riempie entro pochi giorni':'Shared space {#ZID}: fills up within a few days','Linux: /etc/passwd has been changed':'Security: /etc/passwd changed','Linux: Configured max number of open file descriptors is too low':'Kernel: open files limit too low',
        'Linux: Configured max number of processes is too low':'Kernel: process limit too low','Linux: FS [{#FSNAME}]: Filesystem has become read-only':'Filesystem {#FSNAME}: became read-only',
        'Linux: Getting closer to file descriptors limit':'Kernel: close to the open files limit','Linux: Getting closer to process limit':'Kernel: close to the process limit',
        'Linux: Interface {#IFNAME}: Ethernet has changed to lower speed than it was before':'Network {#IFNAME}: link speed dropped','Linux: Interface {#IFNAME}: High error rate':'Network {#IFNAME}: too many errors',
        'Linux: Interface {#IFNAME}: Link down':'Network {#IFNAME}: link down','Linux: Lack of available memory':'RAM: available memory almost exhausted','Linux: Load average is too high':'CPU: load average too high',
        'Linux: Number of installed packages has been changed':'System: installed packages changed','Linux: Operating system description has changed':'System: operating system changed',
        'Linux: System name has changed':'System: host name changed','Linux: System time is out of sync':'System: clock out of sync','Linux: Zabbix agent is not available':'Agent: unreachable',
        'Linux: {#DEVNAME}: Disk read/write request responses are too high':'Disk {#DEVNAME}: high latency','Linux: {HOST.NAME} has been restarted':'System: {HOST.NAME} restarted',
        'Zaick: CPU satura':'CPU: saturated','Zaick: RAM satura':'RAM: saturated','Zaick: Swap satura':'Swap: saturated','Zaick: snapshot base assente':'Monitoring: basic collection stopped',
        'Zaick: snapshot esteso assente':'Monitoring: extended collection stopped','Zaick: telemetria incompleta':'Monitoring: required data incomplete','Zaick: temperatura CPU elevata':'CPU: high temperature',
        'Zaick: risorse obbligatorie assenti · missing_devices':'Disks: expected disk missing','Zaick: risorse obbligatorie assenti · missing_mounts':'Filesystem: expected mount missing',
        'Zaick: risorse obbligatorie assenti · missing_nics':'Network: expected interface missing','Zaick: sistema degradato':'Systemd: system degraded','Zaick: unità systemd fallite':'Systemd: failed units',
        'Zaick: servizi critici non attivi':'Systemd: required services down','Zaick: processi zombie persistenti':'Processes: persistent zombies','Zaick: processi blocked persistenti':'Processes: blocked waiting for I/O',
        'Zaick: eventi gravi nel journal':'Logs: critical events','Zaick: errori di autenticazione ripetuti':'Security: repeated failed logins','Zaick: più identità UID 0':'Security: more than one account with UID 0',
        'Zaick: policy di sicurezza non rispettata':'Security: policy not met','Zaick: aggiornamenti di sicurezza disponibili':'Updates: security updates available',
        'Zaick: pressione cpu_some':'CPU: high pressure','Zaick: pressione io_full':'Disks: high I/O pressure','Zaick: pressione memory_full':'RAM: high pressure',
        'Zaick: NIC {#IFNAME}: banda satura':'Network {#IFNAME}: bandwidth saturated','Zaick: {#DEVNAME}: I/O saturo':'Disk {#DEVNAME}: I/O saturated',
        'Zaick: FS {#FSNAME}: spazio esaurimento critico':'Filesystem {#FSNAME}: almost out of space','Zaick: FS {#FSNAME}: spazio in esaurimento':'Filesystem {#FSNAME}: running out of space',
        'Zaick: FS {#FSNAME}: inode esaurimento critico':'Filesystem {#FSNAME}: almost out of inodes','Zaick: FS {#FSNAME}: inode in esaurimento':'Filesystem {#FSNAME}: running out of inodes',
        'Zaick: Unità {#ZID}: down':'Service {#ZID}: required and down','Zaick: Unità {#ZID}: failed':'Service {#ZID}: failed','Zaick: Unità {#ZID}: stuck':'Service {#ZID}: stuck starting/stopping',
        'Zaick: Unità {#ZID}: riavvii ripetuti':'Service {#ZID}: repeated restarts','Zaick: SMART {#ZID}: esito negativo':'SMART {#ZID}: disk failing','Zaick: SMART {#ZID}: temperatura elevata':'SMART {#ZID}: high temperature',
        'Zaick: SMART {#ZID}: usura elevata':'SMART {#ZID}: high wear','Zaick: SMART {#ZID}: incremento reallocated':'SMART {#ZID}: new reallocated sectors','Zaick: SMART {#ZID}: pending non nullo':'SMART {#ZID}: pending sectors',
        'Zaick: SMART {#ZID}: uncorrectable non nullo':'SMART {#ZID}: uncorrectable sectors','Zaick: SMART {#ZID}: incremento crc':'SMART {#ZID}: new CRC errors (cable)',
        'Zaick: SMART {#ZID}: incremento media_errors':'SMART {#ZID}: new media errors','Zaick: SMART {#ZID}: critical non nullo':'SMART {#ZID}: critical warning',
        'Zaick: SMART {#ZID}: incremento unsafe':'SMART {#ZID}: new unsafe shutdowns','Zaick: Pool {#ZID}: esito negativo':'Pool {#ZID}: degraded or failing',
        'Zaick: Container {#ZID}: stato anomalo':'Container {#ZID}: abnormal state','Zaick: Backup {#ZID}: backup scaduto':'Backup {#ZID}: too old','Zaick: Backup {#ZID}: esito negativo':'Backup {#ZID}: failed',
        'Zaick: Test {#ZID}: esito negativo':'Test {#ZID}: failed','Zaick: collector non installato':'Monitoring: Zaick collector not installed','Zaick: FS {#FSNAME}: si riempie entro pochi giorni':'Filesystem {#FSNAME}: fills up within a few days','Zaick: NFS {#ZID}: timeout verso il server':'NFS {#ZID}: timeouts to the server','Zaick: Test {#ZID}: certificato prossimo a scadenza':'Test {#ZID}: certificate expiring'}
    OP={'{ITEM.LASTVALUE1} open, {ITEM.LASTVALUE2} limit.':'{ITEM.LASTVALUE1} open, limit {ITEM.LASTVALUE2}','{ITEM.LASTVALUE1} active, {ITEM.LASTVALUE2} limit.':'{ITEM.LASTVALUE1} active, limit {ITEM.LASTVALUE2}',
        'Available: {ITEM.LASTVALUE1}, total: {ITEM.LASTVALUE2}':'Available {ITEM.LASTVALUE1} of {ITEM.LASTVALUE2}','Current state: {ITEM.LASTVALUE1}':'State: {ITEM.LASTVALUE1}',
        'Current reported speed: {ITEM.LASTVALUE1}':'Current speed: {ITEM.LASTVALUE1}','errors in: {ITEM.LASTVALUE1}, errors out: {ITEM.LASTVALUE2}':'Inbound errors {ITEM.LASTVALUE1}, outbound {ITEM.LASTVALUE2}',
        'Load averages(1m 5m 15m): ({ITEM.LASTVALUE1} {ITEM.LASTVALUE3} {ITEM.LASTVALUE4}), # of CPUs: {ITEM.LASTVALUE2}':'Load 1/5/15 min: {ITEM.LASTVALUE1} {ITEM.LASTVALUE3} {ITEM.LASTVALUE4} · vCPUs {ITEM.LASTVALUE2}',
        'Space used: {{ITEM.LASTVALUE1}.fmtnum(1)}%':'Space used: {{ITEM.LASTVALUE1}.fmtnum(1)}%','Free inodes: {ITEM.LASTVALUE1}':'Free inodes: {ITEM.LASTVALUE1}',
        'In: {ITEM.LASTVALUE1}, out: {ITEM.LASTVALUE3}, speed: {ITEM.LASTVALUE2}':'Received {ITEM.LASTVALUE1}, sent {ITEM.LASTVALUE3}, speed {ITEM.LASTVALUE2}'}
    # Graph names. The keys are the names the UUIDs come from: they must not change.
    GN={'Linux: CPU jumps':'CPU · interrupts and context switches','Linux: CPU usage':'CPU · breakdown','Linux: CPU utilization':'CPU · utilization','Linux: Memory usage':'RAM · total and available',
        'Linux: Memory utilization':'RAM · utilization','Linux: Processes':'Processes','Linux: Swap usage':'Swap','Linux: System load':'CPU · load average',
        'Interface {#IFNAME}: Network traffic':'Interface {#IFNAME} · traffic, errors and drops','{#DEVNAME}: Disk average waiting time':'Disk {#DEVNAME} · latency',
        '{#DEVNAME}: Disk read/write rates':'Disk {#DEVNAME} · IOPS','{#DEVNAME}: Disk read/write throughput':'Disk {#DEVNAME} · read and write','{#DEVNAME}: Disk utilization and queue':'Disk {#DEVNAME} · busy time and queue',
        'FS [{#FSTYPE}({#FSNAME})]: Space usage graph, in % (relative to max available)':'FS {#FSNAME} ({#FSTYPE}) · used space %','FS [{#FSTYPE}({#FSNAME})]: Space utilization chart (relative to total)':'FS {#FSNAME} ({#FSTYPE}) · space breakdown',
        'Inode · {#FSNAME}':'FS {#FSNAME} · used inodes %','Saturazione · {#IFNAME}':'Interface {#IFNAME} · saturation %','Unità {#ZID} · CPU':'Service {#ZID} · CPU','Unità {#ZID} · RAM':'Service {#ZID} · RAM',
        'Core {#ZID} · CPU':'Core {#ZID} · CPU','NFS {#ZID} · Traffico':'NFS {#ZID} · traffic','NFS {#ZID} · Latenza':'NFS {#ZID} · latency',
        'SMART {#ZID} · Temperatura':'SMART {#ZID} · temperature','SMART {#ZID} · Usura':'SMART {#ZID} · wear','GPU {#ZID} · GPU e VRAM':'GPU {#ZID} · GPU and VRAM',
        'Pool {#ZID} · Capacità':'Pool {#ZID} · capacity','Container {#ZID} · CPU':'Container {#ZID} · CPU','Container {#ZID} · RAM':'Container {#ZID} · RAM',
        'Backup {#ZID} · Durata':'Backup {#ZID} · duration','Test {#ZID} · Latenza':'Test {#ZID} · latency','Condivisa {#ZID} · Spazio':'Shared space {#ZID} · space',
        'Zaick · CPU e memoria':'Zaick · CPU and memory','Zaick · pressione Linux':'Zaick · Linux pressure','Zaick · temperatura CPU':'Zaick · CPU temperature','Zaick · salute':'Zaick · health'}
    seen=set()
    def walk(x):
        if isinstance(x,dict):
            if 'expression' in x and 'name' in x:
                if x['name'] not in TN and x['name'] not in TN.values():raise ValueError('trigger without a name '+x['name'])
                x['name']=TN.get(x['name'],x['name']);x.pop('event_name',None)
                if 'opdata' in x:x['opdata']=OP.get(x['opdata'],x['opdata'])
            if 'graph_items' in x and x.get('name') in GN:x['name']=GN[x['name']]
            if x.get('type')=='GRAPH_PROTOTYPE' and isinstance(x.get('value'),dict):x['value']['name']=GN.get(x['value']['name'],x['value']['name'])
            for v in x.values():walk(v)
        elif isinstance(x,list):
            for v in x:walk(v)
    walk(e)
    VM={}  # the original Zabbix value maps are already in English
    for v in t['valuemaps']:
        for m in v['mappings']:m['newvalue']=VM.get(v['name'],{}).get(m['value'],m['newvalue'])


    # LLD: 30 min heartbeat. Changing the step also resets the server's "discard unchanged" history,
    # so existing discoveries apply the prototype names and fixes right away.
    for r in R:
        for step in r.get("preprocessing", []):
            if step["type"] == "DISCARD_UNCHANGED_HEARTBEAT":
                step["parameters"] = ["30m"]
    # Stable alerts: a single event per problem, open until the cause is fixed.
    quiet = mac("ZAICK.EVENT.QUIET", "24h", "24h", "Log and SMART events: the problem stays open until this much time passes without new occurrences (or you close it by hand)")
    rw = "15m" if home else "10m"
    IR = r"/" + re.escape(host) + r"/[\w.\-]+(?:\[[^\]]*\])?"
    alert = '{$ZAICK.SYSTEMD.ALERT:"{#ZID}"}'
    MR = r'\{\$[A-Z0-9_.]+(?::"[^"]*")?\}'  # macro, also with context

    def first(f, ex):
        return re.search(f + r"\((" + IR + r")", ex)[1]

    def flip(ex):
        ex = re.sub(r"min\((" + IR + r"),[^()]+?\)", lambda m: "max(" + m[1] + "," + rw + ")", ex)
        ex = ex.replace(">=", "\0").replace(">", "<=").replace("\0", "<")
        return ex.replace(" or ", " and ").replace("\nor ", "\nand ")

    def sat(ex):
        m = re.search(r"min\((" + IR + r"),[^()]+?\)\s*>=?\s*(" + MR + r"|[0-9.]+)", ex)
        return f"max({m[1]},{rw})<{m[2]}-5"

    def back_ok(ex):
        return f"min({first('last', ex)},#3)=1"

    def back_zero(ex):
        return f"max({first('last', ex)},#3)=0"

    def gated(ex):
        return " or ".join(g + "=" + ("0" if v == "1" else "1") for g, v in re.findall("(" + MR + ")=([01]) and", ex)) + " or " + sat(ex)

    REC = {
        "gated": gated,
        "sat": sat, "flip": flip, "ok": back_ok, "bad": back_zero,
        "missing": lambda ex: f'count({first("last", ex)},#3,"eq","—")=3',
        "event": lambda ex: f"max({first('max', ex)},{quiet})=0",
        "auth": lambda ex: f"max({first('last', ex)},1h)<" + re.search(r">=\s*(\S+)$", ex)[1],
        "increment": lambda ex: f"max({first('change', ex)},{quiet})-min({first('change', ex)},{quiet})=0",
        "agent": lambda ex: f"min({first('max', ex)},{rw})=1",
        "installed": lambda ex: f"last({first('last', ex)})=1",
        "forecast": lambda ex: "".join(g + "=0 or " for g in re.findall("(" + MR + ")=1 and", ex)) + f"min({first('max', ex)},#2)>=" + re.search(r"<(" + MR + r")", ex)[1] + "*1.5",
        "complete": lambda ex: f"min({first('max', ex)},{rw})=1",
        "fast": lambda ex: "{$ZAICK.FAST.REQUIRED}=0 or count(" + first("nodata", ex) + ",10m)>=5",
        "slow": lambda ex: "{$ZAICK.SLOW.REQUIRED}=0 or count(" + first("nodata", ex) + ",30m)>=3",
        "degraded": lambda ex: f'count({first("count", ex)},{rw},"eq","degraded")=0',
        "unit": lambda ex: alert + f"=0 or max({first('min', ex)},{rw})=0",
        "restarts": lambda ex: alert + f"=0 or last({first('last', ex)})-min({first('last', ex)},1h)=0",
        "smarttemp": lambda ex: re.sub(r"last\((" + IR + r")\)>=(" + MR + ")", lambda m: f"max({m[1]},{rw})<{m[2]}-5", ex),
        "memavail": lambda ex: f"min({first('max', ex)},{rw})>{{$MEMORY.AVAILABLE.MIN}}*1.5",
        "load": lambda ex: f"max({first('min', ex)},{rw})/last({first('last', ex)})<{{$LOAD_AVG_PER_CPU.MAX.WARN}}*0.8",
    }
    POLICY = {
        "gated": ["Filesystem {#FSNAME}: almost out of space", "Filesystem {#FSNAME}: running out of space", "Network mount {#FSNAME}: almost full"],
        "sat": ["CPU: saturated", "RAM: saturated", "Swap: saturated", "Network {#IFNAME}: bandwidth saturated", "Disk {#DEVNAME}: I/O saturated",
                "Shared space {#ZID}: almost full", "Shared space {#ZID}: running out",
                "Filesystem {#FSNAME}: almost out of inodes", "Filesystem {#FSNAME}: running out of inodes", "CPU: high temperature"],
        "flip": ["Systemd: failed units", "Systemd: required services down", "Processes: persistent zombies",
                 "Processes: blocked waiting for I/O", "NFS {#ZID}: timeouts to the server", "Kernel: close to the open files limit",
                 "Kernel: close to the process limit", "Disk {#DEVNAME}: high latency", "CPU: high pressure",
                 "RAM: high pressure", "Disks: high I/O pressure"],
        "ok": ["Shared space {#ZID}: folder unavailable", "SMART {#ZID}: disk failing", "Pool {#ZID}: degraded or failing", "Backup {#ZID}: failed", "Test {#ZID}: failed"],
        "bad": ["Container {#ZID}: abnormal state", "Security: policy not met"],
        "missing": ["Filesystem: expected mount missing", "Network: expected interface missing", "Disks: expected disk missing"],
        "event": ["Logs: critical events"], "auth": ["Security: repeated failed logins"],
        "increment": ["SMART {#ZID}: new reallocated sectors", "SMART {#ZID}: new CRC errors (cable)",
                      "SMART {#ZID}: new media errors", "SMART {#ZID}: new unsafe shutdowns"],
        "agent": ["Agent: unreachable"], "complete": ["Monitoring: required data incomplete"],
        "installed": ["Monitoring: Zaick collector not installed"],
        "forecast": ["Filesystem {#FSNAME}: fills up within a few days", "Shared space {#ZID}: fills up within a few days"],
        "fast": ["Monitoring: basic collection stopped"], "slow": ["Monitoring: extended collection stopped"],
        "degraded": ["Systemd: system degraded"],
        "unit": ["Service {#ZID}: failed", "Service {#ZID}: stuck starting/stopping", "Service {#ZID}: required and down"],
        "restarts": ["Service {#ZID}: repeated restarts"], "smarttemp": ["SMART {#ZID}: high temperature"],
        "memavail": ["RAM: available memory almost exhausted"], "load": ["CPU: load average too high"],
        # Information alerts: they stay open until you close them by hand.
        "notice": ["System: host name changed", "System: operating system changed", "System: {HOST.NAME} restarted",
                   "Security: /etc/passwd changed", "System: installed packages changed"],
        # Persistent state or recovery that already has hysteresis: unchanged.
        "keep": ["Kernel: open files limit too low", "Kernel: process limit too low", "Security: more than one account with UID 0",
                 "SMART {#ZID}: high wear", "SMART {#ZID}: pending sectors", "SMART {#ZID}: uncorrectable sectors",
                 "SMART {#ZID}: critical warning", "Backup {#ZID}: too old", "Test {#ZID}: certificate expiring",
                 "Updates: security updates available", "System: clock out of sync", "Network {#IFNAME}: link down",
                 "Network {#IFNAME}: link speed dropped", "Network {#IFNAME}: too many errors", "Filesystem {#FSNAME}: became read-only"],
    }
    policy = {name: kind for kind, names in POLICY.items() for name in names}
    triggers, deps = [], []

    def collect_triggers(x):
        if isinstance(x, dict):
            if "expression" in x and "uuid" in x and "priority" in x:
                triggers.append(x)
            for d in x.get("dependencies", []) if isinstance(x.get("dependencies"), list) else []:
                deps.append(d)
            for v in x.values():
                collect_triggers(v)
        elif isinstance(x, list):
            for v in x:
                collect_triggers(v)

    collect_triggers(e)
    for tr in triggers:
        kind = policy.get(tr["name"])
        if kind is None:
            raise ValueError("missing recovery policy for " + tr["name"])
        tr.pop("type", None)  # single event generation: one event per problem
        if kind == "keep":
            continue
        if kind == "notice":
            tr["recovery_mode"] = "NONE"
            tr.pop("recovery_expression", None)
        else:
            tr["recovery_mode"] = "RECOVERY_EXPRESSION"
            tr["recovery_expression"] = REC[kind](tr["expression"])
        if kind == "installed":
            tr.pop("manual_close", None)  # stays until the collector is installed
            continue
        tr["manual_close"] = "YES"
    byname = {tr["name"]: tr for tr in triggers}
    if vm:
        # In VMs the temperature is not needed: it belongs to the physical host, which has its own alert.
        # Disabled rather than removed, so reimporting turns it off where the template is already in use.
        gpu = next(r for r in R if r["key"] == "zaick.gpu.discovery")["item_prototypes"]
        for i in list(it.values()) + gpu:
            if i["key"] in ("zaick.cpu_temp", "zaick.card.temp", 'zaick.gpu.temp["{#ZID}"]'):
                i["status"] = "DISABLED"
        byname["CPU: high temperature"]["status"] = "DISABLED"
    # Event title with the concrete detail. The trigger name stays fixed.
    # {HOST.HOST} and not the template name: Zabbix does not rewrite it when it links the template to a host.
    def V(k):
        return "{?last(/{HOST.HOST}/" + k + ")}"

    def num(k, d=0):
        return "{{?last(/{HOST.HOST}/" + k + ")}.fmtnum(" + str(d) + ")}"

    def gb(ex):
        return "{{?(" + ex + ")/1073741824}.fmtnum(0)} GB"

    def z(k):
        return "zaick." + k + '["{#ZID}"]'

    fsfree = " · " + num("vfs.fs.dependent.size[{#FSNAME},pused]", 1) + "% used, " + gb("last(/{HOST.HOST}/vfs.fs.dependent.size[{#FSNAME},free])") + " free"
    shfree = " · " + num(z("shares.pused"), 1) + "% used, " + gb("last(/{HOST.HOST}/" + z("shares.total") + ")-last(/{HOST.HOST}/" + z("shares.used") + ")") + " free"
    disk = " · " + V(z("smart.why"))
    EVENT = {
        "CPU: saturated": " at " + num("system.cpu.util") + "%",
        "RAM: saturated": " at " + num("vm.memory.util") + "%",
        "Swap: saturated": " at " + num("zaick.swap") + "%",
        "CPU: high temperature": ": " + num("zaick.cpu_temp") + " °C",
        "System: host name changed": " to " + V("system.hostname"),
        "Filesystem: expected mount missing": ": " + V("zaick.missing_mounts"),
        "Network: expected interface missing": ": " + V("zaick.missing_nics"),
        "Disks: expected disk missing": ": " + V("zaick.missing_devices"),
        "Monitoring: required data incomplete": ": " + V("zaick.detail.missing"),
        "Systemd: failed units": ": " + V("zaick.detail.systemd"),
        "Systemd: system degraded": ": " + V("zaick.detail.systemd"),
        "Systemd: required services down": ": " + V("zaick.detail.down"),
        "Processes: persistent zombies": ": " + num("zaick.process.zombie") + " · " + V("zaick.detail.zombie"),
        "Processes: blocked waiting for I/O": ": " + num("zaick.process.blocked") + " · " + V("zaick.detail.blocked"),
        "Logs: critical events": ": " + V("zaick.detail.critical"),
        "Security: repeated failed logins": ": " + num("zaick.access.recent") + " in 5 minutes · " + V("zaick.access.last"),
        "Security: more than one account with UID 0": ": " + num("zaick.security.uid0"),
        "Security: policy not met": ": " + V("zaick.security.detail"),
        "Kernel: close to the open files limit": ": " + num("kernel.openfiles") + " of " + num("kernel.maxfiles"),
        "Kernel: close to the process limit": ": " + num("proc.num") + " of " + num("kernel.maxproc"),
        "Network {#IFNAME}: bandwidth saturated": " at " + num('zaick.net.util["{#IFNAME}"]') + "%",
        "Disk {#DEVNAME}: I/O saturated": " at " + num("vfs.dev.util[{#DEVNAME}]") + "%",
        "Disk {#DEVNAME}: high latency": ": read " + num("vfs.dev.read.await[{#DEVNAME}]") + " ms, write " + num("vfs.dev.write.await[{#DEVNAME}]") + " ms",
        "Network mount {#FSNAME}: almost full": fsfree,
        "Filesystem {#FSNAME}: almost out of space": fsfree,
        "Filesystem {#FSNAME}: running out of space": fsfree,
        "Filesystem {#FSNAME}: almost out of inodes": ": " + num("zaick.fs.inodes[{#FSNAME}]") + "%",
        "Filesystem {#FSNAME}: running out of inodes": ": " + num("zaick.fs.inodes[{#FSNAME}]") + "%",
        "Shared space {#ZID}: almost full": shfree,
        "Shared space {#ZID}: running out": shfree,
        "Shared space {#ZID}: folder unavailable": ": " + V(z("shares.missing")),
        "NFS {#ZID}: timeouts to the server": " " + V(z("nfs.server")),
        "Service {#ZID}: failed": ": " + V(z("services.why")),
        "Service {#ZID}: stuck starting/stopping": ": " + V(z("services.why")),
        "Service {#ZID}: required and down": ": " + V(z("services.why")),
        "Service {#ZID}: repeated restarts": ": " + num(z("services.restarts")) + " in total",
        "SMART {#ZID}: high wear": ": " + num(z("smart.wear")) + "%" + disk,
        "SMART {#ZID}: high temperature": ": " + num(z("smart.temp")) + " °C" + disk,
        "Pool {#ZID}: degraded or failing": ": " + V(z("pools.why")),
        "Container {#ZID}: abnormal state": ": " + V(z("containers.why")),
        "Backup {#ZID}: failed": ": " + V(z("backups.why")),
        "Backup {#ZID}: too old": ": last success {{?last(/{HOST.HOST}/" + z("backups.age") + ")/3600}.fmtnum(0)} hours ago",
        "Test {#ZID}: failed": ": " + V(z("checks.why")),
        "Test {#ZID}: certificate expiring": " in " + num(z("checks.days")) + " days",
    }
    for n in ("disk failing", "new reallocated sectors", "pending sectors", "uncorrectable sectors",
              "new CRC errors (cable)", "new media errors", "critical warning", "new unsafe shutdowns"):
        EVENT["SMART {#ZID}: " + n] = disk
    for what, fk, pk in (("Filesystem {#FSNAME}", "zaick.fs.forecast.spazio[{#FSNAME}]", fsfree), ("Shared space {#ZID}", z("shares.forecast"), shfree)):
        EVENT[what + ": fills up within a few days"] = None
        if what + ": fills up within a few days" in byname:
            byname[what + ": fills up within a few days"]["event_name"] = what + ": full in about " + num(fk, 1) + " days" + pk
    for n, extra in EVENT.items():
        if extra and n in byname:
            byname[n]["event_name"] = n + extra
    for d in deps:
        tr = byname[d["name"]]
        d["expression"] = tr["expression"]
        if "recovery_expression" in tr:
            d["recovery_expression"] = tr["recovery_expression"]
        else:
            d.pop("recovery_expression", None)
    text = json.dumps(t, ensure_ascii=False)
    used = set(
        re.findall(r"\{\$([A-Z0-9_.]+)(?:\}|:)", json.dumps([I, R, e["triggers"]]))
    )
    t["macros"] = [m for m in t["macros"] if re.match(r"\{\$([A-Z0-9_.]+)", m["macro"])[1] in used]
    for n, m in enumerate(t["macros"], 1):
        m["config"]["priority"] = str(n)
    (ROOT / (host + ".yaml")).write_text(
        yaml.dump(
            {"zabbix_export": e},
            Dumper=Dump,
            sort_keys=False,
            allow_unicode=True,
            width=1100,
        )
    )