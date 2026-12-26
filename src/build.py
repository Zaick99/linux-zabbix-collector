# SPDX-License-Identifier: AGPL-3.0-or-later
# Derivato da Linux by Zabbix agent 8.0-3, Zabbix SIA. Modifiche Zaick.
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
# Le VM tengono i nomi tecnici originali: chi reimporta aggiorna il template esistente senza perdere lo storico.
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
    t["vendor"] = {"name": "Zaick", "version": "1.4.0"}
    t["name"] = "Linux by Zaick (" + profile.upper() + " · " + kind_name + ")"
    e["template_groups"] = [{"uuid": "ca5770d198df4eb4a838b4c5a039b80f", "name": "Services Custom"}]
    t["groups"] = [{"name": "Services Custom"}]
    t["description"] = (
        f"Zaick Linux • {profile} • {kind_name}. Derivato da Zabbix Linux 8.0-3. Agent 2 passivo; per dati estesi installare i timer inclusi nel pacchetto."
    )
    t["readme"] = (
        t["description"]
        + " Non associare insieme al template Linux originale o all’altro profilo. Le soglie di colore sono indipendenti dagli allarmi. Consultare README.md per permessi, SMART e journal."
    )
    t["tags"].append(dict(tag="profile", value=profile))
    t["tags"].append(dict(tag="tipo", value=kind_name))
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
        return mac(n, p, desc="Espressione regolare PCRE: " + n, group="Filtri LLD")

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
        it[k]["description"] = "Load medio aggregato, non normalizzato."
    for k, lab in [
        ("system.sw.os[name]", "Distribuzione e versione"),
        ("system.hw.cpu[0,model]", "CPU · modello"),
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
        "Carico normalizzato · 1m",
        "cpu",
        "%",
        "FLOAT",
        calc="100*last(//system.cpu.load[all,avg1])/last(//system.cpu.num)",
    )
    item(
        "zaick.swap",
        "Swap occupata",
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
        m = mac("ZAICK.LIMIT.PCT", 80, 98, "Limite PID o file aperti (%)", pat=pct)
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
            "zaick.swap", mac("ZAICK.SWAP.MAX", 80, 100, "Swap utilizzata (%)", pat=pct)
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

    # Filesystem e disco
    pused = "vfs.fs.dependent.size[{#FSNAME},pused]"
    inodes = "zaick.fs.inodes[{#FSNAME}]"
    busy = "vfs.dev.util[{#DEVNAME}]"
    fi["vfs.fs.dependent.size[{#FSNAME},used]"]["history"] = "35d"
    fi["vfs.fs.dependent.inode[{#FSNAME},pfree]"].pop("trigger_prototypes")
    fi[pused].pop("trigger_prototypes")
    fi[inodes] = item(
        inodes,
        "FS [{#FSNAME}]: Inodes usati",
        "storage",
        "%",
        "FLOAT",
        "vfs.fs.get[full,{#FSNAME}]",
        [jp("$.inodes.pused")],
        rule=fs,
    )
    # Spazio locale: su VM e bare metal tutti i filesystem locali; sul NAS solo quelli di sistema,
    # perché i dischi dati possono riempirsi (contano le cartelle esportate, regola "shares").
    # Condivisioni di rete: soglia propria, avviso prima che il mount si riempia.
    mac("ZAICK.FS.ALERT", 0 if nas else 1, 0 if nas else 1,
        "Allarmi di spazio per filesystem, contesto percorso: 1 attivi, 0 spenti", pat="^[01]$")
    if nas:
        mac('ZAICK.FS.ALERT:regex:"^/(boot|boot/efi|efi|usr|var|var/log|tmp|opt)?$"', 1, 1,
            "Filesystem di sistema del NAS: allarmi di spazio sempre attivi", pat="^[01]$")
    mac("ZAICK.FS.LOCAL", 1, 1, "Tipo di filesystem locale (1) o di rete (0), contesto tipo", pat="^[01]$")
    mac("ZAICK.NFS.ALERT", 1, 1, "Allarme mount di rete quasi pieno, contesto percorso: 1 attivo, 0 spento", pat="^[01]$")
    mac("ZAICK.NFS.PUSED.MAX", 90, 95, "Mount di rete (nfs/cifs): spazio usato % oltre cui avvisare, contesto percorso", pat=pct)
    for fstype in ("nfs", "nfs4", "cifs", "smb3"):
        mac('ZAICK.FS.LOCAL:"' + fstype + '"', 0, 0, "Condivisione di rete", pat="^[01]$")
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
                mac(prefix + "." + s, l, 100, "Inode usati (%) " + s, pat=pct)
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
    # Agent 2 8.0 (vfs.dev.get) chiama io_time_ms il campo 11 di /sys/block/*/stat, che è il tempo PESATO
    # (coda media × 100): sui dischi lenti l'«occupato %» supera il 100% e fa scattare falsi «I/O saturo».
    # Il tempo di attività vero è il campo 10 (io_ticks, indice 9), già letto dal master /sys/block/*/stat.
    di[busy].update(master_item={"key": "vfs.file.contents[/sys/block/{#DEVNAME}/stat]"},
                    preprocessing=[jp("$[9]"), pp("CHANGE_PER_SECOND"), pp("MULTIPLIER", "0.1"),
                                   js("return Math.min(100, Math.max(0, Number(value)));")])
    mac("ZAICK.DISK.BUSY", 90, 100, "Attività I/O (%) per disco", pat=pct)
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
        title = "FS [{#FSNAME}]: giorni residui " + metric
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
            vm="Zaick previsione",
        )
        if metric == "spazio":
            days = mac("ZAICK.FS.DAYS", 7, 3, "Avviso se il filesystem si riempie entro questi giorni al ritmo attuale (previsione su 7 giorni)")
            fk = "zaick.fs.forecast.spazio[{#FSNAME}]"
            # Sulle condivisioni di rete l'avviso arriva già dal NAS: un solo evento per lo stesso disco.
            mac("ZAICK.FS.FORECAST", 1, 1, "Avviso di riempimento previsto: 1 attivo, 0 spento. Spento sulle condivisioni di rete (nfs/cifs): lo segnala il NAS")
            for fstype in ("nfs", "nfs4", "cifs", "smb3"):
                mac('ZAICK.FS.FORECAST:"' + fstype + '"', 0, 0, "Condivisione di rete: il riempimento lo segnala il NAS che la esporta")
            ft = trig(fc, "FS {#FSNAME}: si riempie entro pochi giorni",
                      f'{ctx("ZAICK.FS.FORECAST", "FSTYPE")}=1 and {ctx("ZAICK.FS.ALERT", "FSNAME")}=1 and max({ptr(fk)},#2)<{days} and last({ptr(pused)})>=50',
                      "AVERAGE", "capacity", True)
            ft["opdata"] = "pieno tra {{ITEM.LASTVALUE1}.fmtnum(1)} giorni · usato {{ITEM.LASTVALUE2}.fmtnum(0)}%"
            ft["description"] = ("Al ritmo di crescita degli ultimi giorni il filesystem si riempie prima della soglia {$ZAICK.FS.DAYS}. "
                                 "Libera spazio o sposta i dati: quando è pieno i programmi che scrivono (download, database, log) si bloccano.")
    for hours in (24, 168, 720):
        item(
            f"zaick.fs.growth.{hours}[{{#FSNAME}}]",
            f"FS [{{#FSNAME}}]: crescita fino a {hours}h",
            "forecast",
            "B",
            "FLOAT",
            calc=f"last(//vfs.fs.dependent.size[{{#FSNAME}},used])-first(//vfs.fs.dependent.size[{{#FSNAME}},used],{hours}h)",
            rule=fs,
            delay="1h",
        )

    # Rete: -1 sconosciuta, 0 down. Non sommare RX e TX.
    def valmap(n, values):
        t["valuemaps"].append(
            dict(
                uuid=uid("map/" + n),
                name=n,
                mappings=[dict(value=str(v), newvalue=l) for v, l in values.items()],
            )
        )

    valmap("Zaick disponibilità", {-1: "N/D"})
    valmap("Zaick velocità", {-1: "non dichiarata (scheda virtuale)", 0: "link scollegato"})
    valmap("Zaick previsione", {36500: "nessun esaurimento previsto"})
    valmap("Zaick esito", {0: "KO", 1: "OK"})
    valmap("Zaick guasto", {0: "OK", 1: "Problema"})
    speed = 'net.if.get.speed["{#IFNAME}"]'
    nr = 'zaick.net.util["{#IFNAME}"]'
    oper = 'net.if.get.operstate["{#IFNAME}"]'
    mac(
        "ZAICK.IF.BPS",
        0,
        0,
        "Velocità nominale in bit/s se assente, contesto interfaccia. 0 = N/D.",
        pat="^[0-9]+$",
    )
    ni[speed].update(
        value_type="FLOAT",
        valuemap={"name": "Zaick velocità"},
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
            "NIC {#IFNAME} · pacchetti " + x,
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
        "NIC {#IFNAME} · saturazione",
        "network",
        "%",
        "FLOAT",
        calc=f"({s}>0)*100*{mx}/({s}+({s}=0))-({s}<=0)",
        rule=net,
        vm="Zaick disponibilità",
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


    # Telemetria locale. Nessun system.run o sudo lato agent.
    def raw(mode,age,period):
        k='vfs.file.contents[/var/lib/zaick-linux/'+mode+'.json]'
        item(k,'Zaick · snapshot '+mode,'raw',vt='TEXT',delay=period,history='0',pre=[pp('CHECK_NOT_SUPPORTED','-1',skip=True),js('var x=JSON.parse(value); if(!x.epoch || Math.abs(Date.now()/1000-x.epoch)>'+str(age)+') return null;return value;'),pp('DISCARD_UNCHANGED_HEARTBEAT','30m')]);return k
    fast=raw('fast',180,'30s');slow=raw('slow',900,'2m')
    labels={'cpu_temp':'CPU · temperatura massima','health.score':'Indice di salute','health.summary':'Diagnosi','health.complete':'Copertura obbligatoria','health.coverage':'Peso valutato','systemd.failed':'Unità fallite','systemd.down':'Servizi critici assenti','journal.lines':'Registro selettivo','inventory.cpu':'CPU · modello rilevato','inventory.cores':'Core esposti','inventory.ram':'RAM rilevata','table':'Scheda macchina','inventory.threads':'Thread / vCPU','inventory.sockets':'Socket','inventory.virt':'Virtualizzazione','inventory.ip':'Indirizzi IP','inventory.vram':'VRAM rilevata','inventory.gpu_count':'GPU rilevate','inventory.gpu_models':'Modelli GPU'}
    def spec(s):
        f,_,u=s.partition(':');vt={'s':'CHAR','t':'TEXT','f':'FLOAT','%':'FLOAT','°C':'FLOAT','ms':'FLOAT','flt':'FLOAT','d':'FLOAT'}.get(u,'UNSIGNED');unit='' if u in ('s','t','f','ok','bad','flt','rate') else {'sec':'s','ms':'!ms','d':'!d'}.get(u,u)
        return f,unit,vt,{'ok':'Zaick esito','bad':'Zaick guasto'}.get(u)
    def scalar(prefix,fields,parent=fast):
        for field in fields.split():
            f,unit,vt,vm=spec(field);path=(prefix+'.' if prefix else '')+f;key='zaick.'+path;prep=[jp('$.'+path)]
            if field.endswith(':rate'):prep.append(pp('CHANGE_PER_SECOND'));vt='FLOAT';unit='!op/s'
            if path=='health.score':prep=[js('var h=JSON.parse(value).health;return typeof h.score==="number"?h.score:-1;')];vt='FLOAT';vm='Zaick disponibilità'
            tr={'systemd.state':{'running':'in esecuzione','degraded':'degradato','starting':'in avvio','initializing':'in avvio','maintenance':'manutenzione','stopping':'in arresto'},'security.firewall':{'active':'attivo','inactive':'nessuno attivo'},'security.mac':{'AppArmor enabled':'AppArmor attivo','AppArmor disabled':'AppArmor disattivato','SELinux enforcing':'SELinux attivo','SELinux permissive':'SELinux permissivo'}}.get(path)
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
    item('zaick.slow.epoch','Ultimo snapshot esteso','system','unixtime',parent=slow,pre=[jp('$.epoch')])
    # Dettagli per i titoli degli avvisi: ricavati dai dati già raccolti, senza aggiornare il collector.
    DETAIL = {
        'systemd': "var u=(d.services||[]).filter(function(x){return x.failed;}).map(function(x){return x.id+(x.why?' ('+x.why+')':'');});return u.length?cut(u):'nessuna unità fallita';",
        'down': "var u=(d.services||[]).filter(function(x){return x.down;}).map(function(x){return x.id;});return u.length?cut(u):'nessuno fermo';",
        # Solo quando ci sono eventi critici: altrimenti resta l'ultimo noto.
        'critical': "var j=d.journal||{};if(!j.critical)return null;var l=String(j.lines||'').split('\\n').filter(Boolean),c=l.filter(function(x){return / · Critico · /.test(x);});if(!c.length)c=l.slice(-1);"
                    "var s=[];c.forEach(function(x){x=x.split(' · ').slice(2).join(' · ');if(x&&s.indexOf(x)<0)s.push(x);});if(!s.length)return j.critical+' eventi, testo non disponibile';return s[0]+(s.length>1?' (+'+(s.length-1)+')':'');",
        'missing': "var m=String((d.health||{}).summary||'').match(/Mancano: ([^·]+)/);return m?m[1].trim():'nessun dato mancante';",
        'blocked': "return (d.process||{}).blocked_names||'nomi non disponibili';",
        'zombie': "return (d.process||{}).zombie_names||'nomi non disponibili';",
    }
    for k, code in DETAIL.items():
        item('zaick.detail.'+k, 'Dettaglio · '+k, 'system', '', 'TEXT', fast,
             [js("var d=JSON.parse(value);function cut(a){return a.slice(0,5).join(', ')+(a.length>5?' e altri '+(a.length-5):'');}"+code)])
    # Protezione da dati mancanti, dipendenze per evitare tempeste.
    off=it['zabbix[host,agent,available]']['triggers'][0]
    for k,tm,label in [('epoch','4m','base'),('slow.epoch','16m','esteso')]:
        ena=mac('ZAICK.'+('SLOW' if 'slow' in k else 'FAST')+'.REQUIRED',0,0,'Avviso raccolta '+label+' ferma: 0 = disattivato (predefinito), 1 = attivo. Impostalo a 1 sui singoli host dove il collector è installato',pat='^[01]$')
        tr=trig(it['zaick.'+k],'snapshot '+label+' assente',f'{ena}=1 and nodata({ptr("zaick."+k)},{tm})=1','AVERAGE','availability',dep=off)
        if k=='epoch':stale=tr
    def warn(k,title,cond,level='WARNING',scope='availability'):
        kk='zaick.'+k;return trig(it[kk],title,cond.replace('@',ptr(kk)),level,scope,dep=stale)
    warn('health.complete','telemetria incompleta','max(@,4m)=0 and count(@,4m)>=3','WARNING');warn('systemd.down','servizi critici non attivi','min(@,'+('3m' if home else '1m')+')>0','HIGH')
    failed_units=warn('systemd.failed','unità systemd fallite','min(@,'+('5m' if home else '1m')+')>0');degraded=warn('systemd.state','sistema degradato','count(@,'+('10m' if home else '2m')+',"ne","degradato")=0 and count(@,'+('10m' if home else '2m')+')>='+('9' if home else '2')+' and last(@)="degradato"','INFO')
    # Lo stato «degradato» è l'effetto delle unità fallite: un avviso in meno per lo stesso guasto.
    degraded['dependencies'].append({n:failed_units[n] for n in ('name','expression')})
    for k in ('missing_mounts','missing_nics','missing_devices'):warn(k,'risorse obbligatorie assenti · '+k,'last(@)<>"—"','HIGH')
    warn('cpu_temp','temperatura CPU elevata','min(@,5m)>='+mac('ZAICK.TEMP.CPU',85,95,'Massima temperatura CPU in °C'),'HIGH','hardware')
    for k in ['zombie','blocked']:warn('process.'+k,'processi '+k+' persistenti','min(@,5m)>'+mac('ZAICK.PROC.'+k.upper(),3,10,'Numero di processi '+k))
    warn('journal.critical','eventi gravi nel journal','max(@,5m)>0','HIGH','logs');warn('access.recent','errori di autenticazione ripetuti','last(@)>='+mac('ZAICK.AUTH.MAX',8,25,'Tentativi di accesso falliti in 5 minuti (SSH, console, su/sudo, web Proxmox)'),'WARNING','security')
    warn('security.uid0','più identità UID 0','last(@)>1','DISASTER','security');warn('security.bad','policy di sicurezza non rispettata','last(@)=1','WARNING','security')
    if not home:warn('maintenance.security','aggiornamenti di sicurezza disponibili','last(@)>0','INFO','maintenance')
    if not home:
        for res in ['cpu_some','memory_full','io_full']:warn('psi.'+res+'_60','pressione '+res,'min(@,5m)>'+mac('ZAICK.PSI.'+res.upper(),50 if res=='cpu_some' else 15,desc='Pressione Linux PSI in %',pat=pct),'WARNING','performance')
    def discovery(key,label,fields,master):
        macroid='{#ZID}';base='ZAICK.'+key.upper();f1=filt(base+'.MATCHES','^.+$');f2=filt(base+'.NOT_MATCHES','^$')
        path='$.'+key;rule=dict(uuid=uid('lld/'+key),name='Zaick · '+label,key='zaick.'+key+'.discovery',type='DEPENDENT',master_item={'key':master},lifetime='7d',enabled_lifetime_type='DISABLE_AFTER',enabled_lifetime='1h',lld_macro_paths=[dict(lld_macro=macroid,path='$.id')],filter=dict(evaltype='AND',conditions=[dict(macro=macroid,value=f1),dict(macro=macroid,value=f2,operator='NOT_MATCHES_REGEX')]),preprocessing=[jp(path),js('return JSON.stringify(JSON.parse(value).map(function(x){return {id:x.id};}));'),pp('DISCARD_UNCHANGED_HEARTBEAT','1h')],item_prototypes=[]);R.append(rule)
        def kk(f):return 'zaick.'+key+'.'+f+'["{#ZID}"]'
        parent=kk('raw');item(parent,label+' {#ZID} · dati','raw','','TEXT',master,[jp(path+'[?(@.id=="{#ZID}")].first()')],rule=rule,history='0')
        for fld in fields.split():
            f,u,v,vm=spec(fld);prep=[jp('$.'+f)]
            if v=='CHAR' or (key=='services' and f in ['critical','enabled']):prep.append(pp('DISCARD_UNCHANGED_HEARTBEAT','1h'))
            if key=='containers' and f in ('rx','tx','read','write'):prep.append(pp('CHANGE_PER_SECOND'));u,v='Bps','FLOAT'
            d=item(kk(f),label+' {#ZID} · '+f,key,u,v,parent,prep,rule=rule,vm=vm);d['tags'].append(tag('risorsa',macroid))
            def pt(title,expr,severity='WARNING',scope='availability',rec=None):
                return trig(d,label+' {#ZID}: '+title,expr.replace('@',ptr(kk(f))),severity,scope,True,rec=rec)
            if f=='ok':pt('esito negativo','last(@)=0','DISASTER' if key in ['smart','pools'] else 'HIGH')
            if f=='bad':pt('stato anomalo','last(@)=1','AVERAGE')
            if key=='smart':
                if f in ['pending','uncorrectable','critical']:pt(f+' non nullo','last(@)>0','HIGH','hardware')
                if f in ['crc','reallocated','media_errors','unsafe']:pt('incremento '+f,'change(@)>0','WARNING','hardware')
                if f=='wear':pt('usura elevata','last(@)>='+mac('ZAICK.SSD.WEAR',90,98,'Percentuale usura SSD'),'HIGH','hardware')
                if f=='temp':
                    hdd=mac('ZAICK.HDD.TEMP',50,55,'Temperatura HDD in °C');ssd=mac('ZAICK.SSD.TEMP',70,80,'Temperatura flash in °C');kind=L(kk('kind'))
                    trig(rule,'SMART {#ZID}: temperatura elevata',f'({kind}="HDD" and {L(kk(f))}>={hdd}) or ({kind}<>"HDD" and {L(kk(f))}>={ssd})','HIGH','hardware',True)
            if key=='services':
                if f in ('down','failed','stuck'):
                    mac('ZAICK.SYSTEMD.ALERT',1,1,'Abilita alert unità, contesto nome unità (1/0)',pat='^[01]$')
                    mins={'down':(1,3),'failed':(1,5),'stuck':(3,10)}[f][home];pt(f,ctx('ZAICK.SYSTEMD.ALERT','ZID')+'=1 and '+f'min(@,{mins}m)=1 and count(@,{mins+1}m)>={mins+1}', 'HIGH' if f=='down' else 'WARNING')
                if f=='restarts':
                    lim=mac('ZAICK.SYSTEMD.RESTART.MAX',3,5,'Riavvii automatici unità');dur=mac('ZAICK.SYSTEMD.RESTART.PERIOD','5m','10m','Finestra riavvii systemd');pt('riavvii ripetuti',ctx('ZAICK.SYSTEMD.ALERT','ZID')+'=1 and '+f'last(@)-min(@,{dur})>={lim}')
            if key=='backups' and f=='age':
                mac('ZAICK.BACKUP.MAX','36h','72h','Età massima backup per ID');pt('backup scaduto','last(@)>'+ctx('ZAICK.BACKUP.MAX','ZID'),'HIGH')
            if key=='nfs' and f=='timeouts':pt('timeout verso il server','min(@,'+('15m' if home else '5m')+')>0','WARNING')
            if key=='checks' and f=='days':pt('certificato prossimo a scadenza','last(@)<'+mac('ZAICK.TLS.DAYS',21,10,'Giorni residui TLS'))
        return rule,kk
    def ll(k,n,f,m,graphs=()):
        rule,key=discovery(k,n,f,m)
        for suffix,keys,percent in graphs:graph(n+' {#ZID} · '+suffix,[key(x) for x in keys.split()],rule,percent)
    ll('cores','Core','util:%',fast,[('CPU','util',True)])
    ll('nfs','NFS','server:s read:Bps write:Bps read_ms:ms write_ms:ms timeouts',fast,[('Traffico','read write',False),('Latenza','read_ms write_ms',False)])
    if nas:
        rule,kk=discovery('shares','Condivisa','folders:t missing:t ok:ok pused:% used:B total:B',fast)
        sp={x['key']:x for x in rule['item_prototypes']};pk=kk('pused');sp[pk]['history']='35d'
        # Dati dal collector (un minuto, letti a passi di 30 s): finestra a tempo, non a numero esatto di campioni.
        hold=lambda m:f'min({ptr(pk)},{"10m" if home else "5m"})>={m} and count({ptr(pk)},{"10m" if home else "5m"})>={8 if home else 4}'
        crit=trig(sp[pk],'Condivisa {#ZID}: spazio quasi esaurito',hold(ctx('ZAICK.SHARE.PUSED.CRIT','ZID')),'HIGH','capacity',True)
        trig(sp[pk],'Condivisa {#ZID}: spazio in esaurimento',hold(ctx('ZAICK.SHARE.PUSED.WARN','ZID')),'WARNING','capacity',True,crit)
        mac('ZAICK.SHARE.PUSED.WARN',80,90,'Spazio dietro le cartelle esportate: preavviso (%), contesto percorso',pat=pct);mac('ZAICK.SHARE.PUSED.CRIT',90,95,'Spazio dietro le cartelle esportate: critico (%), contesto percorso',pat=pct)
        fk=kk('forecast');fc=item(fk,'Condivisa {#ZID} · forecast','forecast','!d','FLOAT',calc=f'timeleft(//{pk},7d,100)/86400',pre=[js('var n=Number(value); return (n<0||n>36500) ? 36500 : n;')],rule=rule,delay='1h',vm='Zaick previsione')
        mac('ZAICK.SHARE.FORECAST',1,1,'Avviso di riempimento previsto delle cartelle esportate, contesto percorso: 1 attivo, 0 spento',pat='^[01]$')
        ft=trig(fc,'Condivisa {#ZID}: si riempie entro pochi giorni',f'{ctx("ZAICK.SHARE.FORECAST","ZID")}=1 and max({ptr(fk)},#2)<{{$ZAICK.FS.DAYS}} and last({ptr(pk)})>=50','AVERAGE','capacity',True)
        ft['opdata']='pieno tra {{ITEM.LASTVALUE1}.fmtnum(1)} giorni · usato {{ITEM.LASTVALUE2}.fmtnum(0)}%'
        ft['description']='Al ritmo degli ultimi giorni lo spazio dietro le cartelle NFS finisce prima della soglia {$ZAICK.FS.DAYS}: le macchine che le montano non potranno più scrivere.'
        graph('Condivisa {#ZID} · Spazio',[pk],rule,True)
    ll('services','Unità','active:s sub:s enabled:s restarts ram:B cpu:% failed:bad stuck:bad down:bad critical',fast,[('CPU','cpu',False),('RAM','ram',False)])
    ll('smart','SMART','model:s kind:s ok:ok temp:°C hours:h wear:% reallocated pending uncorrectable crc media_errors spare:% critical unsafe powercycles',slow,[('Temperatura','temp',False),('Usura','wear',True)])
    ll('gpu','GPU','model:s temp:°C util:% vram:B used:B pused:%',slow,[('GPU e VRAM','util pused',True)])
    ll('pools','Pool','kind:s state:s ok:ok pused:% metadata:% progress:% errors detail:t',slow,[('Capacità','pused metadata',True)])
    ll('containers','Container','state:s health:s restarts cpu:% ram:B pused:% rx:B tx:B read:B write:B oom:bad bad:bad',slow,[('CPU','cpu',False),('RAM','pused',True)])
    ll('backups','Backup','age:sec duration:sec size:B failures ok:ok detail:t',slow,[('Durata','duration',False)])
    ll('checks','Test','kind:s state:t ok:ok ms:ms loss:% jitter:ms days:d',slow,[('Latenza','ms jitter',False)])
    # Motivo in chiaro per ogni risorsa, usato nei titoli degli avvisi.
    WHY = {
        'services': "return x.why||('stato '+x.active+(x.sub?'/'+x.sub:''));",
        'smart': "var a=[];[['pending','in attesa'],['uncorrectable','non correggibili'],['reallocated','riallocati'],['media_errors','errori del supporto']].forEach(function(k){if(x[k[0]]>0)a.push(x[k[0]]+' '+k[1]);});return (x.model||'modello sconosciuto')+(a.length?' · settori: '+a.join(', '):'');",
        'pools': "return [x.state,x.detail].filter(Boolean).join(' · ')||'dettagli non disponibili';",
        'containers': "return [x.state,x.health&&x.health!=='none'?x.health:'',x.oom?'memoria esaurita':'',x.restarts?x.restarts+' riavvii':''].filter(Boolean).join(' · ')||'dettagli non disponibili';",
        'backups': "return x.detail||'dettagli non disponibili';",
        'checks': "return x.state||'dettagli non disponibili';",
    }
    for fam, code in WHY.items():
        rule = next(r for r in R if r['key'] == 'zaick.' + fam + '.discovery')
        item('zaick.' + fam + '.why["{#ZID}"]', fam + ' why', fam, '', 'TEXT', 'zaick.' + fam + '.raw["{#ZID}"]',
             [js('var x=JSON.parse(value);' + code)], rule=rule)
    graph('Zaick · CPU e memoria',['system.cpu.util','vm.memory.util','zaick.swap'],percent=True)
    graph('Zaick · pressione Linux',['zaick.psi.'+k+'_60' for k in ('cpu_some','memory_some','io_some')],percent=True)
    graph('Zaick · temperatura CPU',['zaick.cpu_temp']);graph('Zaick · salute',['zaick.health.score'],percent=True)


    # Schede HTML della dashboard: valori chiari a colpo d'occhio ("RAM in uso 2,5 / 7,8 GB"), colori Zaick.
    # Il codice JavaScript di ogni scheda sta in src/cards/<nome>.js (prima riga: sorgente e titolo).
    CARD_DIR = Path(__file__).with_name('cards')
    JS_PRE = (CARD_DIR / '_prelude.js').read_text()
    CARDS = {}
    for path in sorted(CARD_DIR.glob('[a-z]*.js')):
        head, _, code = path.read_text().partition('\n')
        src, label = re.fullmatch(r'// sorgente: (\S+) · titolo: (.+)', head).groups()
        CARDS[path.stem] = (src, label, code)
    item('vfs.file.contents[/proc/meminfo]', 'RAM · dati del kernel (grezzi)', 'raw', '', 'TEXT', history='0')
    item('vfs.fs.get', 'Filesystem · elenco completo (grezzo)', 'raw', '', 'TEXT', delay='5m', history='0')
    item('vfs.file.exists[/etc/systemd/system/zaick-fast.timer]', 'Monitoraggio · collector Zaick installato', 'system', '', 'UNSIGNED', delay='10m', history='7d', vm='Zaick esito')
    # Sorgenti dedicate alle schede: se il file manca (collector non installato) la scheda lo dice invece di restare vuota.
    for mode, period_ in (('fast', '1m'), ('slow', '2m')):
        miss = {"type": "CHECK_NOT_SUPPORTED", "parameters": ["-1"], "error_handler": "CUSTOM_VALUE", "error_handler_params": '{"missing":1}'}
        item(f'vfs.file.contents[/var/lib/zaick-linux/{mode}.json,UTF-8]', 'Zaick · raccolta '+('base' if mode=='fast' else 'estesa')+' (sorgente delle schede)', 'raw', '', 'TEXT', pre=[miss], delay=period_, history='0')
    CARD_MASTER = {'meminfo': 'vfs.file.contents[/proc/meminfo]', 'fsget': 'vfs.fs.get', 'collector': 'vfs.file.exists[/etc/systemd/system/zaick-fast.timer]',
                   'fast': 'vfs.file.contents[/var/lib/zaick-linux/fast.json,UTF-8]', 'slow': 'vfs.file.contents[/var/lib/zaick-linux/slow.json,UTF-8]'}
    GUARD = {'fast': 360, 'slow': 1500}
    for name, (src, label, code) in CARDS.items():
        if name == 'shares' and not nas:
            continue
        code = f"var NAS={int(nas)};" + code
        if src in GUARD and name != 'status':
            code = f"var g=GUARD(value,{json.dumps(label.upper())},{GUARD[src]});if(g)return g;" + code
        item('zaick.card.' + name, 'Scheda · ' + label, 'dashboard', '', 'TEXT', CARD_MASTER.get(src, src),
             [js(JS_PRE + code), pp('DISCARD_UNCHANGED_HEARTBEAT', '30m')], history='1h')
    inst = it['vfs.file.exists[/etc/systemd/system/zaick-fast.timer]']
    t_inst = trig(inst, 'collector non installato', 'last(/' + host + '/vfs.file.exists[/etc/systemd/system/zaick-fast.timer])=0', 'WARNING', 'availability')
    t_inst['description'] = ("Il collector zaick-linux non è installato su questo host: mancano temperatura, SMART, servizi, log, "
                             "backup e salute. Installa il pacchetto (sudo sh install.sh --with-journal). Il problema si chiude da solo "
                             "quando il collector viene installato; non si può chiudere a mano.")
    # Dashboard host, griglia 72 colonne, finestre esplicite; colori non legati alle notifiche.
    for short,key in [('fs','vfs.fs.dependent.size[*,pused]'),('net','zaick.net.util[*]'),('disk','vfs.dev.util[*]')]:
        item('zaick.max.'+short,'Picco corrente · '+short,'overview','%','FLOAT',calc='max(last_foreach(//'+key+',5m))',vm='Zaick disponibilità')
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
        f=period()+[field('legend_statistic',1),field('righty',0),field('legend_columns',min(len(keys),2))]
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
    def problems(y,x=0,ww=72,h=6,past=False):w('problems','Cronologia eventi' if past else 'Problemi aperti',x,y,ww,h,[field('show',2 if past else 3),field('show_opdata',1),field('show_lines',30 if past else 10)]+(period('7d') if past else []))
    cpu='system.cpu.util';mem='vm.memory.util';utc='system.uptime';temp='zaick.cpu_temp';nt='zaick.max.net';ct='zaick.health.complete';hs='zaick.health.score';z='zaick.';env='zaick.environment'
    io='system.cpu.util[,iowait]';psio='zaick.psi.io_some_60'
    traffic=[('Interfaccia * · traffico ricevuto','Ricevuti',5,False),('Interfaccia * · traffico inviato','Inviati',9,True)]
    page('Panoramica')
    card('status',0,0,36,3);w('problems','Avvisi aperti · da risolvere',36,0,36,3,[field('show',3),field('show_opdata',1),field('show_timeline',0),field('show_lines',10)])
    for n_,name in enumerate(['cpu','ram','swap','collector' if vm else 'temp','uptime','updates','services','access']):card(name,(n_%4)*18,3+2*(n_//4),18,2)
    card('shares' if nas else 'disks',0,7,36,4);card('net',36,7,36,4)
    if vm:card('logs',0,11,72,3)  # SMART e dischi fisici si leggono sull'host, non nella VM
    else:card('smart',0,11,36,3);card('logs',36,11,36,3)
    card('disks' if nas else 'guests',0,14,36,3);card('backups',36,14,36,3)
    plot('CPU e attesa I/O · 48 ore',[cpu,io],0,17,24);plot('RAM e swap · 48 ore',[mem,'zaick.swap'],24,17,24);pplot('Traffico di rete · 48 ore',traffic,48,17)
    card('pools',0,22,36,3);card('system',36,22,36,9)
    pplot('Dischi · lettura e scrittura · 48 ore',[('Disco * · velocità lettura','Lettura',5,False),('Disco * · velocità scrittura','Scrittura',9,True)],0,25,36,6)
    pplot('Filesystem · spazio usato % · 48 ore',[('FS * · spazio usato %','Spazio',3,False)],0,31,72)

    page('CPU e memoria');top([('cpu',0,0,18,2),('ram',18,0,18,2),('swap',36,0,18,2),('temp',54,0,18,2)],2);row(0,[(utc,'Uptime'),('system.hw.cpu[0,model]','Modello CPU'),('system.cpu.num','vCPU / thread'),('vm.memory.size[total]','RAM totale',None,1)])
    row(2,[(cpu,'Uso CPU',scale,1),('system.cpu.load[all,avg1]','Carico 1 min',None,2),('system.cpu.load[all,avg5]','Carico 5 min',None,2),('system.cpu.load[all,avg15]','Carico 15 min',None,2),(temp,'Temperatura CPU',scale,1),('zaick.swap','Swap',scale,1)])
    plot('CPU · ripartizione',[cpu]+['system.cpu.util[,'+k+']' for k in ('user','system','steal','iowait')],0,4);plot('Carico medio',['system.cpu.load[all,avg'+k+']' for k in ('1','5','15')],36,4)
    plot('RAM e swap',[mem,'zaick.swap'],0,9);plot('Memoria per tipologia',['vm.memory.size['+k+']' for k in ['total','available','cached','buffers']],36,9)
    plot('Pressione (tempo perso in attesa)',[z+'psi.'+k+'_60' for k in ('cpu_some','memory_some','io_some','io_full','memory_full')],0,14);plot('Temperatura CPU',[temp],36,14)
    honey('Utilizzo per core','Core * · utilizzo',0,19,72,6);gp('Per core','Core {#ZID} · CPU',25,cols=3)
    page('Dischi fisici');top([('smart',0,0,72,3)],3);honey('Salute SMART','SMART * · esito',0,0,24,st=ok);honey('Temperatura','SMART * · temperatura',24,0,24);honey('Usura SSD/NVMe','SMART * · usura',48,0,24)
    honey('Occupazione per disco','Disco * · occupato %',0,5,72,4)
    gp('Lettura e scrittura',dev['graph_prototypes'][2]['name'],9)
    pplot('Lettura per disco',[('Disco * · velocità lettura','Lettura',5,False)],0,19,36);pplot('Scrittura per disco',[('Disco * · velocità scrittura','Scrittura',9,False)],36,19,36)
    pplot('Occupazione % per disco',[('Disco * · occupato %','Occupato',3,False)],0,24,36);pplot('Latenza per disco',[('Disco * · latenza lettura','Lettura',5,False),('Disco * · latenza scrittura','Scrittura',9,False)],36,24,36)
    gp('Occupazione e coda',dev['graph_prototypes'][3]['name'],29,0,36,2,1);gp('IOPS',dev['graph_prototypes'][1]['name'],29,36,36,2,1)
    pplot('Temperatura per disco',[('SMART * · temperatura','°C',4,False)],0,34,36);pplot('Usura per disco',[('SMART * · usura','Usura',6,False)],36,34,36)
    honey('Condivisioni NFS · lettura (vuoto se assenti)','NFS * · lettura',0,39,24,st=None);honey('NFS · scrittura','NFS * · scrittura',24,39,24,st=None);honey('NFS · latenza lettura','NFS * · latenza lettura',48,39,24,st=[(0,G),(20,Y),(50,O),(200,RD)])
    gp('NFS · traffico','NFS {#ZID} · Traffico',44,0,36,1);gp('NFS · latenza','NFS {#ZID} · Latenza',44,36,36,1)
    page('Filesystem')
    if nas:
        top([('shares',0,0,36,4),('disks',36,0,36,4)],4);honey('Spazio dietro le cartelle esportate','Spazio condiviso * · spazio usato %',0,0,36);honey("Cartelle esportate · giorni all'esaurimento","Spazio condiviso * · giorni all'esaurimento",36,0,36,st=[(0,RD),(3,O),(14,Y),(30,G)]);OFF[0]+=5
    else:top([('disks',0,0,72,4)],4)
    honey('Spazio occupato'+(' · dischi (possono riempirsi)' if nas else ''),'FS * · spazio usato %',0,0,st=None if nas else scale);honey('Inode occupati','FS * · inode usati %',36,0)
    gp('Spazio %',fs['graph_prototypes'][0]['name'],5);gp('Inode %',gino,15)
    remain=[(0,RD),(3,O),(14,Y),(30,G)];honey('Giorni all\'esaurimento · spazio',"FS * · giorni all'esaurimento spazio",0,25,st=None if nas else remain);honey('Giorni all\'esaurimento · inode',"FS * · giorni all'esaurimento inode",36,25,st=remain)
    for i,h in enumerate(['24 h','7 giorni','30 giorni']):honey('Crescita · '+h,'FS * · crescita '+h,24*i,30,24,st=None)
    gp('Ripartizione spazio',fs['graph_prototypes'][1]['name'],35)
    page('Rete');top([('net',0,0,72,4)],4);honey('Stato link','Interfaccia * · stato link',0,0,24,st=[(0,NA),(1,RD),(4,O),(6,G)]);honey('Velocità link (grigio = non dichiarata)','Interfaccia * · velocità link',24,0,24,st=link);honey('Saturazione banda','Interfaccia * · saturazione banda',48,0,24)
    honey('Ricevuti','Interfaccia * · traffico ricevuto',0,5,st=None);honey('Inviati','Interfaccia * · traffico inviato',36,5,st=None);gp('Traffico, errori e scarti',net['graph_prototypes'][0]['name'],10);gp('Saturazione per interfaccia',gnet,20)
    row(30,[(z+'network.'+k,n,st) for k,n,st in [('route','Default route',ok),('CurrEstab','Connessioni TCP',None),('timewait','TIME_WAIT',None),('closewait','CLOSE_WAIT',None),('conntrack','Conntrack',scale),('RetransSegs','Ritrasmissioni/s',None)]])
    plot('Ritrasmissioni ed errori',[z+'network.'+k for k in ['RetransSegs','AttemptFails','InErrors']],0,32);honey('Test configurati (vuoto se nessuno)','Test * · esito',36,32,st=ok);gp('Test · latenza e jitter','Test {#ZID} · Latenza',37)
    page('Inventario e GPU');top([('system',0,0,72,9)],9);row(0,[(utc,'Uptime'),('system.boottime','Ultimo avvio'),('agent.version','Versione agent'),('system.sw.arch','Architettura')]);history('zaick.table','Scheda tecnica',0,2,40,11);history('system.uname','Kernel',40,2,32,3,1,'7d');history(z+'inventory.ip','Indirizzi IP',40,5,32,3,1,'7d');history(env,'Ambiente e dati non visibili',40,8,32,5,1,'7d')
    row(13,[(k,n) for k,n in [(z+'inventory.sockets','Socket'),(z+'inventory.cores','Core'),('system.cpu.num','vCPU / thread'),('vm.memory.size[total]','RAM'),(z+'inventory.gpu_count','GPU dedicate'),(z+'inventory.gpu_models','Modelli GPU'),(z+'inventory.vram','VRAM')]])
    for i,k in enumerate(['utilizzo','VRAM usata %','temperatura']):honey(['Utilizzo GPU','VRAM usata','Temperatura GPU'][i],'GPU * · '+k,24*i,15,24)
    gp('Utilizzo GPU e memoria','GPU {#ZID} · GPU e VRAM',20)
    page('Servizi systemd');top([('services',0,0,72,2)],2);row(0,[(z+'systemd.state','Stato systemd'),(z+'systemd.failed','Unità fallite',bad),(z+'systemd.down','Obbligatori fermi',bad),(z+'systemd.restarts','Riavvii nel minuto')]);honey('Servizi falliti','Servizio * · fallito',0,2,36,7,bad);honey('Servizi obbligatori fermi','Servizio * · obbligatorio fermo',36,2,36,7,bad)
    honey('CPU per servizio','Servizio * · CPU',0,9,36,7);honey('RAM per servizio','Servizio * · RAM',36,9,36,7,None);gp('CPU per servizio','Unità {#ZID} · CPU',16,cols=3);gp('RAM per servizio','Unità {#ZID} · RAM',26,cols=3);plot('Guasti e riavvii',[z+'systemd.'+k for k in ('failed','down','restarts')],0,36,72)
    page('Processi');row(0,[(k,n) for k,n in [('proc.num','Processi'),(z+'process.threads','Thread'),('proc.num[,,run]','In esecuzione'),(z+'process.zombie','Zombie'),(z+'process.blocked','Bloccati (attesa I/O)'),(z+'process.sleeping','In attesa')]])
    for i,(k,n) in enumerate([('cpu','CPU'),('ram','RAM'),('threads','thread'),('read','lettura disco'),('write','scrittura disco')]):history(z+'process.top_'+k,'Top 10 per '+n,36*(i%2),2+7*(i//2),36,7)
    plot('Zombie e bloccati',[z+'process.zombie',z+'process.blocked'],36,16,36,7);plot('Processi e thread',['proc.num',z+'process.threads'],0,23);plot('Processi creati al secondo',[z+'forks'],36,23)
    page('Kernel e stabilità');row(0,[(z+'journal.'+k,n,bad) for k,n in [('oom','Memoria esaurita'),('kernel','Errori kernel'),('warning','Avvisi kernel'),('hardware','Hardware'),('storage','Disco'),('crash','Crash'),('critical','Critici')]])
    plot('Errori kernel, OOM e crash',[z+'journal.'+k for k in ('kernel','warning','oom','crash','hardware')],0,2);plot('Interrupt e cambi di contesto',['system.cpu.intr','system.cpu.switches'],36,2)
    plot('Pressione I/O totale',[z+'psi.io_full_'+n for n in ('10','60','300')],0,7);plot('Pressione RAM totale',[z+'psi.memory_full_'+n for n in ('10','60','300')],36,7);history(z+'journal.lines','Registro eventi',0,12,72,10,20,'7d')
    page('Sicurezza');top([('access_list',0,0,72,5)],5);row(0,[(z+'security.uid0','Account UID 0'),(z+'security.firewall','Firewall'),(z+'security.mac','SELinux / AppArmor'),(z+'security.bad','Policy violata',bad)])
    history(z+'security.ports','Porte TCP in ascolto',0,2);history(z+'security.detail','Dettagli sicurezza',36,2);plot('Accessi falliti · per ora e negli ultimi 5 minuti',[z+'access.hour',z+'access.recent'],0,8);history('vfs.file.cksum[/etc/passwd,sha256]','Impronta /etc/passwd',36,8,36,5,4,'7d');problems(13)
    page('Manutenzione');top([('updates',0,0,36,2),('collector',36,0,36,2)],2);row(0,[(z+'maintenance.updates','Aggiornamenti'),(z+'maintenance.security','Di sicurezza'),(z+'maintenance.reboot','Riavvio richiesto',bad),('system.sw.packages.get','Pacchetti installati')]);history(z+'maintenance.detail','Stato aggiornamenti',0,2);history(z+'maintenance.kernel','Kernel più recente installato',36,2);row(8,[(z+'epoch','Ultima raccolta base'),(z+'slow.epoch','Ultima raccolta estesa'),(z+'health.coverage','Copertura salute'),(ct,'Dati obbligatori',ok)]);plot('Indice salute e copertura',[hs,z+'health.coverage'],0,10,72);history(z+'health.summary','Diagnosi · storico',0,15,72,8,12)
    page('Registro errori');top([('logs',0,0,72,3)],3);row(0,[(z+'journal.ok','Lettura log',ok),(z+'journal.total','Eventi letti nel minuto'),(z+'journal.error','Errori servizi',bad),(z+'journal.critical','Critici',bad),(z+'journal.oom','Memoria esaurita',bad),(z+'access.hour','Accessi falliti · ultima ora',bad)])
    history(z+'journal.summary','Ultimo controllo dei log',0,2,72,2);history(z+'journal.lines','Errori rilevati · ultimi 30 giorni (vuoto = nessun errore)',0,4,72,12,80,'30d')
    plot('Sistema e applicazioni',[z+'journal.'+k for k in ['error','kernel','warning','oom','service','crash']],0,16);plot('Rete, accessi e dischi',[z+'journal.'+k for k in ['network','auth','storage','hardware']],36,16)
    page('Problemi');problems(0,h=8);problems(8,h=10,past=True);w('toptriggers','Problemi più frequenti',0,18,72,7)
    page('RAID, ZFS, Ceph e LVM');top([('pools',0,0,72,3)],3);honey('Salute (ZFS, RAID, Btrfs senza root · LVM e Ceph con --with-hardware)','Pool * · esito',0,0,st=ok);honey('Errori o avvisi','Pool * · errori',36,0,st=bad);honey('Spazio usato','Pool * · spazio usato %',0,5);honey('Metadati','Pool * · metadati %',36,5);honey('Avanzamento scrub/ricostruzione','Pool * · avanzamento',0,10,72,4,None);gp('Spazio e metadati','Pool {#ZID} · Capacità',14)
    page('Container e VM');top([('guests',0,0,72,3)],3);honey('Stato anomalo (Docker e guest Proxmox in esecuzione)','Container * · anomalia',0,0,st=bad);honey('Memoria esaurita','Container * · memoria esaurita',36,0,st=bad);honey('CPU (% dell\'host)','Container * · CPU',0,5);honey('RAM % del limite','Container * · RAM %',36,5);gp('CPU','Container {#ZID} · CPU',10);gp('RAM','Container {#ZID} · RAM',20)
    honey('Rete · ricevuti','Container * · traffico ricevuto',0,30,st=None);honey('Rete · inviati','Container * · traffico inviato',36,30,st=None);honey('Disco · lettura','Container * · lettura disco',0,35,st=None);honey('Disco · scrittura','Container * · scrittura disco',36,35,st=None)
    page('Backup');top([('backups',0,0,72,3)],3);honey('Esito (backup vzdump di Proxmox o file di stato)','Backup * · esito',0,0,st=ok);honey('Età ultimo successo','Backup * · età ultimo successo',36,0,st=None);honey('Dimensione','Backup * · dimensione',0,5,st=None);honey('Errori consecutivi','Backup * · errori consecutivi',36,5,st=bad);gp('Durata','Backup {#ZID} · Durata',10)


    # Localizzazione: nomi italiani chiari, stessi UUID e chiavi.
    N={'agent.hostname':'Agent · nome host configurato','agent.ping':'Agent · raggiungibile','agent.variant':'Agent · variante','agent.version':'Agent · versione',
        'kernel.maxfiles':'Kernel · limite file aperti','kernel.maxproc':'Kernel · limite processi','kernel.openfiles':'Kernel · file aperti','net.if.get':'Rete · interfacce (dati grezzi)',
        'proc.num':'Processi · totali','proc.num[,,run]':'Processi · in esecuzione','system.boottime':'Sistema · ultimo avvio','system.cpu.intr':'CPU · interrupt al secondo',
        'system.cpu.load[all,avg1]':'CPU · carico medio 1 min','system.cpu.load[all,avg5]':'CPU · carico medio 5 min','system.cpu.load[all,avg15]':'CPU · carico medio 15 min',
        'system.cpu.num':'CPU · vCPU / thread','system.cpu.switches':'CPU · cambi di contesto al secondo','system.cpu.util':'CPU · utilizzo',
        'system.cpu.util[,guest]':'CPU · tempo guest','system.cpu.util[,guest_nice]':'CPU · tempo guest nice','system.cpu.util[,idle]':'CPU · inattiva',
        'system.cpu.util[,interrupt]':'CPU · tempo interrupt','system.cpu.util[,iowait]':'CPU · attesa I/O','system.cpu.util[,nice]':'CPU · tempo nice',
        'system.cpu.util[,softirq]':'CPU · tempo softirq','system.cpu.util[,steal]':'CPU · tempo sottratto dall\'hypervisor','system.cpu.util[,system]':'CPU · tempo kernel',
        'system.cpu.util[,user]':'CPU · tempo utente','system.hostname':'Sistema · nome host','system.localtime':'Sistema · ora locale','system.sw.arch':'Sistema · architettura',
        'system.sw.os':'Sistema · kernel (versione completa)','system.sw.packages.get':'Sistema · pacchetti installati','system.swap.size[,free]':'Swap · libera',
        'system.swap.size[,pfree]':'Swap · libera %','system.swap.size[,total]':'Swap · totale','system.uname':'Sistema · descrizione (uname)','system.uptime':'Sistema · uptime',
        'system.users.num':'Sistema · utenti collegati','vfs.dev.get[disk_stats,.*]':'Dischi · dati grezzi','vfs.file.cksum[/etc/passwd,sha256]':'Sicurezza · impronta /etc/passwd',
        'vm.memory.size[available]':'RAM · disponibile','vm.memory.size[pavailable]':'RAM · disponibile %','vm.memory.size[total]':'RAM · totale','vm.memory.util':'RAM · utilizzo',
        'zabbix[host,agent,available]':'Agent · disponibilità','system.sw.os[name]':'Sistema · distribuzione','system.hw.cpu[0,model]':'CPU · modello',
        'vm.memory.size[cached]':'RAM · cache','vm.memory.size[buffers]':'RAM · buffer','zaick.cpu.load':'CPU · carico per vCPU (incluse attese I/O)','zaick.swap':'Swap · utilizzo',
        'vfs.file.contents[/var/lib/zaick-linux/fast.json]':'Zaick · raccolta base (dati grezzi)','vfs.file.contents[/var/lib/zaick-linux/slow.json]':'Zaick · raccolta estesa (dati grezzi)',
        'zaick.epoch':'Zaick · ultima raccolta base','zaick.slow.epoch':'Zaick · ultima raccolta estesa','zaick.cpu_temp':'CPU · temperatura','zaick.table':'Sistema · scheda tecnica',
        'zaick.environment':'Sistema · ambiente e dati non visibili','zaick.missing_mounts':'Controllo · mount attesi mancanti','zaick.missing_nics':'Controllo · interfacce attese mancanti',
        'zaick.missing_devices':'Controllo · dischi attesi mancanti','zaick.forks':'Processi · creati al secondo','zaick.health.score':'Salute · indice','zaick.health.summary':'Salute · diagnosi',
        'zaick.health.complete':'Salute · dati obbligatori presenti','zaick.health.coverage':'Salute · copertura %','zaick.health.blocked':'Salute · blocco critico',
        'zaick.inventory.cores':'CPU · core visibili','zaick.inventory.sockets':'CPU · socket','zaick.inventory.virt':'Sistema · virtualizzazione','zaick.inventory.vendor':'Hardware · produttore',
        'zaick.inventory.model':'Hardware · modello','zaick.inventory.bios':'Hardware · versione BIOS','zaick.inventory.ip':'Rete · indirizzi IP','zaick.inventory.gpu_count':'GPU · numero',
        'zaick.inventory.gpu_models':'GPU · modelli','zaick.inventory.vram':'GPU · VRAM totale','zaick.systemd.state':'Systemd · stato','zaick.systemd.failed':'Systemd · unità fallite',
        'zaick.systemd.down':'Systemd · servizi obbligatori fermi','zaick.systemd.restarts':'Systemd · riavvii automatici nel minuto','zaick.process.zombie':'Processi · zombie',
        'zaick.process.blocked':'Processi · bloccati in attesa I/O (D)','zaick.process.sleeping':'Processi · in attesa','zaick.process.stopped':'Processi · sospesi',
        'zaick.process.threads':'Processi · thread totali','zaick.process.top_cpu':'Processi · top 10 CPU','zaick.process.top_ram':'Processi · top 10 RAM',
        'zaick.process.top_threads':'Processi · top 10 thread','zaick.process.top_read':'Processi · top 10 lettura disco','zaick.process.top_write':'Processi · top 10 scrittura disco',
        'zaick.journal.ok':'Log · lettura journal','zaick.journal.total':'Log · eventi letti nel minuto','zaick.journal.critical':'Log · eventi critici','zaick.journal.oom':'Log · memoria esaurita (OOM)',
        'zaick.journal.kernel':'Log · errori kernel','zaick.journal.warning':'Log · avvisi kernel','zaick.journal.error':'Log · errori di servizi e applicazioni','zaick.journal.storage':'Log · errori disco','zaick.journal.auth':'Log · righe di accesso fallito','zaick.access.ok':'Sicurezza · lettura accessi','zaick.access.recent':'Sicurezza · accessi falliti negli ultimi 5 minuti','zaick.access.hour':'Sicurezza · accessi falliti nell\'ultima ora','zaick.access.day':'Sicurezza · accessi falliti nelle ultime 24 ore','zaick.access.last':'Sicurezza · ultimo accesso fallito','zaick.access.top':'Sicurezza · da dove arrivano gli accessi falliti (24 ore)',
        'zaick.journal.service':'Log · errori servizi','zaick.journal.network':'Log · errori rete','zaick.journal.crash':'Log · crash applicazioni','zaick.journal.hardware':'Log · errori hardware',
        'zaick.journal.lines':'Log · ultimi eventi','zaick.journal.summary':'Log · riepilogo','zaick.network.route':'Rete · default route','zaick.network.CurrEstab':'Rete · connessioni TCP attive',
        'zaick.network.RetransSegs':'Rete · ritrasmissioni TCP al secondo','zaick.network.AttemptFails':'Rete · connessioni TCP fallite al secondo','zaick.network.InErrors':'Rete · errori UDP al secondo',
        'zaick.network.closewait':'Rete · TCP in CLOSE_WAIT','zaick.network.timewait':'Rete · TCP in TIME_WAIT','zaick.network.conntrack':'Rete · tabella conntrack %',
        'zaick.maintenance.updates':'Aggiornamenti · disponibili','zaick.maintenance.security':'Aggiornamenti · di sicurezza','zaick.maintenance.reboot':'Aggiornamenti · riavvio richiesto',
        'zaick.maintenance.kernel':'Aggiornamenti · kernel più recente installato','zaick.maintenance.detail':'Aggiornamenti · stato','zaick.security.uid0':'Sicurezza · account con UID 0',
        'zaick.security.firewall':'Sicurezza · firewall','zaick.security.mac':'Sicurezza · SELinux / AppArmor','zaick.security.ports':'Sicurezza · porte TCP in ascolto',
        'zaick.security.detail':'Sicurezza · dettagli','zaick.security.bad':'Sicurezza · policy violata','zaick.max.fs':'Filesystem · il più pieno %','zaick.max.net':'Rete · interfaccia più carica %',
        'zaick.max.disk':'Dischi · il più occupato %',
        'zaick.detail.systemd':'Systemd · quali unità sono fallite','zaick.detail.down':'Systemd · quali servizi obbligatori sono fermi','zaick.detail.critical':'Log · ultimo evento critico',
        'zaick.detail.missing':'Salute · quali dati mancano','zaick.detail.blocked':'Processi · quali sono bloccati','zaick.detail.zombie':'Processi · quali sono zombie'}
    for res,lab in [('cpu','CPU'),('memory','RAM'),('io','I/O')]:
        for kind,kl in [('some','parziale'),('full','totale')]:
            for sec in (10,60,300):N[f'zaick.psi.{res}_{kind}_{sec}']=f'Pressione · {lab} {kl} {sec} s'
    P={'net.if.get.config':'Interfaccia {#IFNAME} · configurazione (grezza)','net.if.get.in.dropped':'Interfaccia {#IFNAME} · scartati in ingresso','net.if.get.in.errors':'Interfaccia {#IFNAME} · errori in ingresso',
        'net.if.get.in':'Interfaccia {#IFNAME} · traffico ricevuto','net.if.get.operstate':'Interfaccia {#IFNAME} · stato link','net.if.get.out.dropped':'Interfaccia {#IFNAME} · scartati in uscita',
        'net.if.get.out.errors':'Interfaccia {#IFNAME} · errori in uscita','net.if.get.out':'Interfaccia {#IFNAME} · traffico inviato','net.if.get.speed':'Interfaccia {#IFNAME} · velocità link',
        'net.if.get.type':'Interfaccia {#IFNAME} · tipo','net.if.get.values':'Interfaccia {#IFNAME} · statistiche (grezze)','zaick.net.in.pps':'Interfaccia {#IFNAME} · pacchetti ricevuti/s',
        'zaick.net.out.pps':'Interfaccia {#IFNAME} · pacchetti inviati/s','zaick.net.mac':'Interfaccia {#IFNAME} · indirizzo MAC','zaick.net.util':'Interfaccia {#IFNAME} · saturazione banda',
        'vfs.dev.queue_size':'Disco {#DEVNAME} · coda media','vfs.dev.read.await':'Disco {#DEVNAME} · latenza lettura','vfs.dev.read.rate':'Disco {#DEVNAME} · letture/s (IOPS)',
        'vfs.dev.read.time.rate':'Disco {#DEVNAME} · tempo lettura (grezzo)','vfs.dev.read':'Disco {#DEVNAME} · velocità lettura','vfs.dev.stats':'Disco {#DEVNAME} · statistiche (grezze)',
        'vfs.dev.util':'Disco {#DEVNAME} · occupato %','vfs.dev.write.await':'Disco {#DEVNAME} · latenza scrittura','vfs.dev.write.rate':'Disco {#DEVNAME} · scritture/s (IOPS)',
        'vfs.dev.write.time.rate':'Disco {#DEVNAME} · tempo scrittura (grezzo)','vfs.dev.write':'Disco {#DEVNAME} · velocità scrittura','vfs.file.contents':'Disco {#DEVNAME} · contatori (grezzi)',
        'vfs.fs.dependent.inode':'FS {#FSNAME} · inode liberi %','vfs.fs.dependent.size[{#FSNAME},free]':'FS {#FSNAME} · spazio disponibile','vfs.fs.dependent.size[{#FSNAME},pused]':'FS {#FSNAME} · spazio usato %',
        'vfs.fs.dependent.size[{#FSNAME},total]':'FS {#FSNAME} · spazio totale','vfs.fs.dependent.size[{#FSNAME},used]':'FS {#FSNAME} · spazio usato','vfs.fs.dependent':'FS {#FSNAME} · sola lettura',
        'vfs.fs.get':'FS {#FSNAME} · dati (grezzi)','zaick.fs.inodes':'FS {#FSNAME} · inode usati %','zaick.fs.forecast.spazio':'FS {#FSNAME} · giorni all\'esaurimento spazio',
        'zaick.fs.forecast.inode':'FS {#FSNAME} · giorni all\'esaurimento inode','zaick.fs.growth.24':'FS {#FSNAME} · crescita 24 h','zaick.fs.growth.168':'FS {#FSNAME} · crescita 7 giorni',
        'zaick.fs.growth.720':'FS {#FSNAME} · crescita 30 giorni'}
    F={'cores':('Core',{'util':'utilizzo'}),'services':('Servizio',{'active':'stato','sub':'sottostato','enabled':'avvio automatico','restarts':'riavvii','ram':'RAM','cpu':'CPU','failed':'fallito','stuck':'bloccato in avvio/arresto','down':'obbligatorio fermo','critical':'obbligatorio'}),
        'smart':('SMART',{'model':'modello','kind':'tipo','ok':'esito','temp':'temperatura','hours':'ore di funzionamento','wear':'usura','reallocated':'settori riallocati','pending':'settori in attesa','uncorrectable':'settori non correggibili','crc':'errori CRC cavo','media_errors':'errori supporto','spare':'riserva disponibile','critical':'avviso critico','unsafe':'spegnimenti non sicuri','powercycles':'cicli di accensione'}),
        'gpu':('GPU',{'model':'modello','temp':'temperatura','util':'utilizzo','vram':'VRAM totale','used':'VRAM usata','pused':'VRAM usata %'}),
        'pools':('Pool',{'kind':'tipo','state':'stato','ok':'esito','pused':'spazio usato %','metadata':'metadati %','progress':'avanzamento','errors':'errori','detail':'dettagli'}),
        'containers':('Container',{'state':'stato','health':'salute','restarts':'riavvii','cpu':'CPU','ram':'RAM','pused':'RAM %','rx':'traffico ricevuto','tx':'traffico inviato','read':'lettura disco','write':'scrittura disco','oom':'memoria esaurita','bad':'anomalia'}),
        'backups':('Backup',{'age':'età ultimo successo','duration':'durata','size':'dimensione','failures':'errori consecutivi','ok':'esito','detail':'dettagli'}),
        'nfs':('NFS',{'server':'server','read':'lettura','write':'scrittura','read_ms':'latenza lettura','write_ms':'latenza scrittura','timeouts':'timeout'}),
        'shares':('Spazio condiviso',{'folders':'cartelle esportate','missing':'cartelle mancanti','ok':'esito','pused':'spazio usato %','used':'spazio usato','total':'spazio totale','forecast':'giorni all\'esaurimento'}),
        'checks':('Test',{'kind':'tipo','state':'risultato','ok':'esito','ms':'latenza','loss':'perdita pacchetti','jitter':'jitter','days':'giorni alla scadenza TLS'})}
    RN={'net.if.get.discovery':'Interfacce di rete','vfs.dev.dependent.discovery':'Dischi','vfs.fs.get[short]':'Filesystem'}
    for k,(lab,_) in F.items():
        RN['zaick.'+k+'.discovery']={'cores':'Core CPU','services':'Servizi systemd','smart':'Dischi SMART','gpu':'GPU','pools':'Pool storage','containers':'Container','backups':'Backup','checks':'Test di rete','nfs':'Condivisioni NFS','shares':'Cartelle esportate via NFS'}[k]
    for x in I:
        if x['key'] in N:x['name']=N[x['key']]
        elif not x['key'].startswith(('zaick.max','zaick.card.','vfs.file.contents[/proc/meminfo]','vfs.fs.get','vfs.file.exists[','vfs.file.contents[/var/lib/zaick-linux/fast.json,UTF-8]','vfs.file.contents[/var/lib/zaick-linux/slow.json,UTF-8]')):raise ValueError('nome mancante '+x['key'])
    for r in R:
        r['name']=RN[r['key']]
        for x in r['item_prototypes']:
            k=x['key'];base=k.split('[')[0];fam=k.split('.')[1] if k.startswith('zaick.') else ''
            if k in P:x['name']=P[k]
            elif base in P:x['name']=P[base]
            elif fam in F:
                lab,fl=F[fam];f=base.split('.')[-1];x['name']=lab+' {#ZID} · '+('motivo' if f=='why' else fl.get(f) or 'dati (grezzi)')
            else:raise ValueError('nome mancante '+k)
    TN={'Zaick: FS {#FSNAME}: mount di rete quasi pieno':'Mount di rete {#FSNAME}: quasi pieno','Zaick: Condivisa {#ZID}: esito negativo':'Spazio condiviso {#ZID}: cartella non disponibile',
        'Zaick: Condivisa {#ZID}: spazio quasi esaurito':'Spazio condiviso {#ZID}: quasi pieno','Zaick: Condivisa {#ZID}: spazio in esaurimento':'Spazio condiviso {#ZID}: in esaurimento',
        'Zaick: Condivisa {#ZID}: si riempie entro pochi giorni':'Spazio condiviso {#ZID}: si riempie entro pochi giorni','Linux: /etc/passwd has been changed':'Sicurezza: /etc/passwd modificato','Linux: Configured max number of open file descriptors is too low':'Kernel: limite file aperti troppo basso',
        'Linux: Configured max number of processes is too low':'Kernel: limite processi troppo basso','Linux: FS [{#FSNAME}]: Filesystem has become read-only':'Filesystem {#FSNAME}: passato in sola lettura',
        'Linux: Getting closer to file descriptors limit':'Kernel: vicino al limite di file aperti','Linux: Getting closer to process limit':'Kernel: vicino al limite di processi',
        'Linux: Interface {#IFNAME}: Ethernet has changed to lower speed than it was before':'Rete {#IFNAME}: velocità del link diminuita','Linux: Interface {#IFNAME}: High error rate':'Rete {#IFNAME}: troppi errori',
        'Linux: Interface {#IFNAME}: Link down':'Rete {#IFNAME}: link scollegato','Linux: Lack of available memory':'RAM: memoria disponibile quasi esaurita','Linux: Load average is too high':'CPU: carico medio troppo alto',
        'Linux: Number of installed packages has been changed':'Sistema: pacchetti installati cambiati','Linux: Operating system description has changed':'Sistema: sistema operativo cambiato',
        'Linux: System name has changed':'Sistema: nome host cambiato','Linux: System time is out of sync':'Sistema: orologio non sincronizzato','Linux: Zabbix agent is not available':'Agent: non raggiungibile',
        'Linux: {#DEVNAME}: Disk read/write request responses are too high':'Disco {#DEVNAME}: latenza elevata','Linux: {HOST.NAME} has been restarted':'Sistema: {HOST.NAME} riavviato',
        'Zaick: CPU satura':'CPU: satura','Zaick: RAM satura':'RAM: satura','Zaick: Swap satura':'Swap: satura','Zaick: snapshot base assente':'Monitoraggio: raccolta base ferma',
        'Zaick: snapshot esteso assente':'Monitoraggio: raccolta estesa ferma','Zaick: telemetria incompleta':'Monitoraggio: dati obbligatori incompleti','Zaick: temperatura CPU elevata':'CPU: temperatura elevata',
        'Zaick: risorse obbligatorie assenti · missing_devices':'Dischi: disco atteso mancante','Zaick: risorse obbligatorie assenti · missing_mounts':'Filesystem: mount atteso mancante',
        'Zaick: risorse obbligatorie assenti · missing_nics':'Rete: interfaccia attesa mancante','Zaick: sistema degradato':'Systemd: sistema degradato','Zaick: unità systemd fallite':'Systemd: unità fallite',
        'Zaick: servizi critici non attivi':'Systemd: servizi obbligatori fermi','Zaick: processi zombie persistenti':'Processi: zombie persistenti','Zaick: processi blocked persistenti':'Processi: bloccati in attesa I/O',
        'Zaick: eventi gravi nel journal':'Log: eventi critici','Zaick: errori di autenticazione ripetuti':'Sicurezza: accessi falliti ripetuti','Zaick: più identità UID 0':'Sicurezza: più account con UID 0',
        'Zaick: policy di sicurezza non rispettata':'Sicurezza: policy non rispettata','Zaick: aggiornamenti di sicurezza disponibili':'Aggiornamenti: di sicurezza disponibili',
        'Zaick: pressione cpu_some':'CPU: pressione elevata','Zaick: pressione io_full':'Dischi: pressione I/O elevata','Zaick: pressione memory_full':'RAM: pressione elevata',
        'Zaick: NIC {#IFNAME}: banda satura':'Rete {#IFNAME}: banda satura','Zaick: {#DEVNAME}: I/O saturo':'Disco {#DEVNAME}: I/O saturo',
        'Zaick: FS {#FSNAME}: spazio esaurimento critico':'Filesystem {#FSNAME}: spazio quasi esaurito','Zaick: FS {#FSNAME}: spazio in esaurimento':'Filesystem {#FSNAME}: spazio in esaurimento',
        'Zaick: FS {#FSNAME}: inode esaurimento critico':'Filesystem {#FSNAME}: inode quasi esauriti','Zaick: FS {#FSNAME}: inode in esaurimento':'Filesystem {#FSNAME}: inode in esaurimento',
        'Zaick: Unità {#ZID}: down':'Servizio {#ZID}: obbligatorio fermo','Zaick: Unità {#ZID}: failed':'Servizio {#ZID}: fallito','Zaick: Unità {#ZID}: stuck':'Servizio {#ZID}: bloccato in avvio/arresto',
        'Zaick: Unità {#ZID}: riavvii ripetuti':'Servizio {#ZID}: riavvii ripetuti','Zaick: SMART {#ZID}: esito negativo':'SMART {#ZID}: disco in errore','Zaick: SMART {#ZID}: temperatura elevata':'SMART {#ZID}: temperatura elevata',
        'Zaick: SMART {#ZID}: usura elevata':'SMART {#ZID}: usura elevata','Zaick: SMART {#ZID}: incremento reallocated':'SMART {#ZID}: nuovi settori riallocati','Zaick: SMART {#ZID}: pending non nullo':'SMART {#ZID}: settori in attesa',
        'Zaick: SMART {#ZID}: uncorrectable non nullo':'SMART {#ZID}: settori non correggibili','Zaick: SMART {#ZID}: incremento crc':'SMART {#ZID}: nuovi errori CRC (cavo)',
        'Zaick: SMART {#ZID}: incremento media_errors':'SMART {#ZID}: nuovi errori del supporto','Zaick: SMART {#ZID}: critical non nullo':'SMART {#ZID}: avviso critico',
        'Zaick: SMART {#ZID}: incremento unsafe':'SMART {#ZID}: nuovi spegnimenti non sicuri','Zaick: Pool {#ZID}: esito negativo':'Pool {#ZID}: degradato o in errore',
        'Zaick: Container {#ZID}: stato anomalo':'Container {#ZID}: stato anomalo','Zaick: Backup {#ZID}: backup scaduto':'Backup {#ZID}: troppo vecchio','Zaick: Backup {#ZID}: esito negativo':'Backup {#ZID}: fallito',
        'Zaick: Test {#ZID}: esito negativo':'Test {#ZID}: fallito','Zaick: collector non installato':'Monitoraggio: collector Zaick non installato','Zaick: FS {#FSNAME}: si riempie entro pochi giorni':'Filesystem {#FSNAME}: si riempie entro pochi giorni','Zaick: NFS {#ZID}: timeout verso il server':'NFS {#ZID}: timeout verso il server','Zaick: Test {#ZID}: certificato prossimo a scadenza':'Test {#ZID}: certificato in scadenza'}
    OP={'{ITEM.LASTVALUE1} open, {ITEM.LASTVALUE2} limit.':'{ITEM.LASTVALUE1} aperti, limite {ITEM.LASTVALUE2}','{ITEM.LASTVALUE1} active, {ITEM.LASTVALUE2} limit.':'{ITEM.LASTVALUE1} attivi, limite {ITEM.LASTVALUE2}',
        'Available: {ITEM.LASTVALUE1}, total: {ITEM.LASTVALUE2}':'Disponibile {ITEM.LASTVALUE1} su {ITEM.LASTVALUE2}','Current state: {ITEM.LASTVALUE1}':'Stato: {ITEM.LASTVALUE1}',
        'Current reported speed: {ITEM.LASTVALUE1}':'Velocità attuale: {ITEM.LASTVALUE1}','errors in: {ITEM.LASTVALUE1}, errors out: {ITEM.LASTVALUE2}':'Errori in ingresso {ITEM.LASTVALUE1}, in uscita {ITEM.LASTVALUE2}',
        'Load averages(1m 5m 15m): ({ITEM.LASTVALUE1} {ITEM.LASTVALUE3} {ITEM.LASTVALUE4}), # of CPUs: {ITEM.LASTVALUE2}':'Carico 1/5/15 min: {ITEM.LASTVALUE1} {ITEM.LASTVALUE3} {ITEM.LASTVALUE4} · vCPU {ITEM.LASTVALUE2}',
        'Space used: {{ITEM.LASTVALUE1}.fmtnum(1)}%':'Spazio usato: {{ITEM.LASTVALUE1}.fmtnum(1)}%','Free inodes: {ITEM.LASTVALUE1}':'Inode liberi: {ITEM.LASTVALUE1}',
        'In: {ITEM.LASTVALUE1}, out: {ITEM.LASTVALUE3}, speed: {ITEM.LASTVALUE2}':'Ricevuti {ITEM.LASTVALUE1}, inviati {ITEM.LASTVALUE3}, velocità {ITEM.LASTVALUE2}'}
    GN={'Linux: CPU jumps':'CPU · interrupt e cambi di contesto','Linux: CPU usage':'CPU · ripartizione','Linux: CPU utilization':'CPU · utilizzo','Linux: Memory usage':'RAM · totale e disponibile',
        'Linux: Memory utilization':'RAM · utilizzo','Linux: Processes':'Processi','Linux: Swap usage':'Swap','Linux: System load':'CPU · carico medio',
        'Interface {#IFNAME}: Network traffic':'Interfaccia {#IFNAME} · traffico, errori e scarti','{#DEVNAME}: Disk average waiting time':'Disco {#DEVNAME} · latenza',
        '{#DEVNAME}: Disk read/write rates':'Disco {#DEVNAME} · IOPS','{#DEVNAME}: Disk read/write throughput':'Disco {#DEVNAME} · lettura e scrittura','{#DEVNAME}: Disk utilization and queue':'Disco {#DEVNAME} · occupazione e coda',
        'FS [{#FSTYPE}({#FSNAME})]: Space usage graph, in % (relative to max available)':'FS {#FSNAME} ({#FSTYPE}) · spazio usato %','FS [{#FSTYPE}({#FSNAME})]: Space utilization chart (relative to total)':'FS {#FSNAME} ({#FSTYPE}) · ripartizione spazio',
        'Inode · {#FSNAME}':'FS {#FSNAME} · inode usati %','Saturazione · {#IFNAME}':'Interfaccia {#IFNAME} · saturazione %','Unità {#ZID} · CPU':'Servizio {#ZID} · CPU','Unità {#ZID} · RAM':'Servizio {#ZID} · RAM'}
    seen=set()
    def walk(x):
        if isinstance(x,dict):
            if 'expression' in x and 'name' in x:
                if x['name'] not in TN and x['name'] not in TN.values():raise ValueError('trigger senza traduzione '+x['name'])
                x['name']=TN.get(x['name'],x['name']);x.pop('event_name',None)
                if 'opdata' in x:x['opdata']=OP.get(x['opdata'],x['opdata'])
            if 'graph_items' in x and x.get('name') in GN:x['name']=GN[x['name']]
            if x.get('type')=='GRAPH_PROTOTYPE' and isinstance(x.get('value'),dict):x['value']['name']=GN.get(x['value']['name'],x['value']['name'])
            for v in x.values():walk(v)
        elif isinstance(x,list):
            for v in x:walk(v)
    walk(e)
    VM={'ifOperStatus':{'0':'sconosciuto','1':'assente','2':'scollegato','3':'livello inferiore giù','4':'in test','5':'dormiente','6':'attivo'},
        'Linux::Interface protocol types':{'0':'fisica','1':'virtuale','2':'loopback','3':'sconosciuta'},'zabbix.host.available':{'0':'non disponibile','1':'disponibile','2':'sconosciuto'},
        'Zabbix agent ping status':{'1':'attivo'}}
    for v in t['valuemaps']:
        for m in v['mappings']:m['newvalue']=VM.get(v['name'],{}).get(m['value'],m['newvalue'])


    # LLD: battito 30 min. Cambiare il passo azzera anche lo storico "scarta invariati" sul server,
    # così le discovery già esistenti applicano subito nomi e correzioni dei prototipi.
    for r in R:
        for step in r.get("preprocessing", []):
            if step["type"] == "DISCARD_UNCHANGED_HEARTBEAT":
                step["parameters"] = ["30m"]
    # Allarmi stabili: un solo evento per problema, aperto finché la causa non è risolta.
    quiet = mac("ZAICK.EVENT.QUIET", "24h", "24h", "Eventi da log e SMART: il problema resta aperto finché non passa questo tempo senza nuove occorrenze (o lo chiudi a mano)")
    rw = "15m" if home else "10m"
    IR = r"/" + re.escape(host) + r"/[\w.\-]+(?:\[[^\]]*\])?"
    alert = '{$ZAICK.SYSTEMD.ALERT:"{#ZID}"}'
    MR = r'\{\$[A-Z0-9_.]+(?::"[^"]*")?\}'  # macro, anche con contesto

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
        "degraded": lambda ex: f'count({first("count", ex)},{rw},"eq","degradato")=0',
        "unit": lambda ex: alert + f"=0 or max({first('min', ex)},{rw})=0",
        "restarts": lambda ex: alert + f"=0 or last({first('last', ex)})-min({first('last', ex)},1h)=0",
        "smarttemp": lambda ex: re.sub(r"last\((" + IR + r")\)>=(" + MR + ")", lambda m: f"max({m[1]},{rw})<{m[2]}-5", ex),
        "memavail": lambda ex: f"min({first('max', ex)},{rw})>{{$MEMORY.AVAILABLE.MIN}}*1.5",
        "load": lambda ex: f"max({first('min', ex)},{rw})/last({first('last', ex)})<{{$LOAD_AVG_PER_CPU.MAX.WARN}}*0.8",
    }
    POLICY = {
        "gated": ["Filesystem {#FSNAME}: spazio quasi esaurito", "Filesystem {#FSNAME}: spazio in esaurimento", "Mount di rete {#FSNAME}: quasi pieno"],
        "sat": ["CPU: satura", "RAM: satura", "Swap: satura", "Rete {#IFNAME}: banda satura", "Disco {#DEVNAME}: I/O saturo",
                "Spazio condiviso {#ZID}: quasi pieno", "Spazio condiviso {#ZID}: in esaurimento",
                "Filesystem {#FSNAME}: inode quasi esauriti", "Filesystem {#FSNAME}: inode in esaurimento", "CPU: temperatura elevata"],
        "flip": ["Systemd: unità fallite", "Systemd: servizi obbligatori fermi", "Processi: zombie persistenti",
                 "Processi: bloccati in attesa I/O", "NFS {#ZID}: timeout verso il server", "Kernel: vicino al limite di file aperti",
                 "Kernel: vicino al limite di processi", "Disco {#DEVNAME}: latenza elevata", "CPU: pressione elevata",
                 "RAM: pressione elevata", "Dischi: pressione I/O elevata"],
        "ok": ["Spazio condiviso {#ZID}: cartella non disponibile", "SMART {#ZID}: disco in errore", "Pool {#ZID}: degradato o in errore", "Backup {#ZID}: fallito", "Test {#ZID}: fallito"],
        "bad": ["Container {#ZID}: stato anomalo", "Sicurezza: policy non rispettata"],
        "missing": ["Filesystem: mount atteso mancante", "Rete: interfaccia attesa mancante", "Dischi: disco atteso mancante"],
        "event": ["Log: eventi critici"], "auth": ["Sicurezza: accessi falliti ripetuti"],
        "increment": ["SMART {#ZID}: nuovi settori riallocati", "SMART {#ZID}: nuovi errori CRC (cavo)",
                      "SMART {#ZID}: nuovi errori del supporto", "SMART {#ZID}: nuovi spegnimenti non sicuri"],
        "agent": ["Agent: non raggiungibile"], "complete": ["Monitoraggio: dati obbligatori incompleti"],
        "installed": ["Monitoraggio: collector Zaick non installato"],
        "forecast": ["Filesystem {#FSNAME}: si riempie entro pochi giorni", "Spazio condiviso {#ZID}: si riempie entro pochi giorni"],
        "fast": ["Monitoraggio: raccolta base ferma"], "slow": ["Monitoraggio: raccolta estesa ferma"],
        "degraded": ["Systemd: sistema degradato"],
        "unit": ["Servizio {#ZID}: fallito", "Servizio {#ZID}: bloccato in avvio/arresto", "Servizio {#ZID}: obbligatorio fermo"],
        "restarts": ["Servizio {#ZID}: riavvii ripetuti"], "smarttemp": ["SMART {#ZID}: temperatura elevata"],
        "memavail": ["RAM: memoria disponibile quasi esaurita"], "load": ["CPU: carico medio troppo alto"],
        # Avvisi informativi: restano aperti finché non li chiudi a mano.
        "notice": ["Sistema: nome host cambiato", "Sistema: sistema operativo cambiato", "Sistema: {HOST.NAME} riavviato",
                   "Sicurezza: /etc/passwd modificato", "Sistema: pacchetti installati cambiati"],
        # Stato persistente o recupero già con isteresi: invariati.
        "keep": ["Kernel: limite file aperti troppo basso", "Kernel: limite processi troppo basso", "Sicurezza: più account con UID 0",
                 "SMART {#ZID}: usura elevata", "SMART {#ZID}: settori in attesa", "SMART {#ZID}: settori non correggibili",
                 "SMART {#ZID}: avviso critico", "Backup {#ZID}: troppo vecchio", "Test {#ZID}: certificato in scadenza",
                 "Aggiornamenti: di sicurezza disponibili", "Sistema: orologio non sincronizzato", "Rete {#IFNAME}: link scollegato",
                 "Rete {#IFNAME}: velocità del link diminuita", "Rete {#IFNAME}: troppi errori", "Filesystem {#FSNAME}: passato in sola lettura"],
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
            raise ValueError("politica di recupero mancante per " + tr["name"])
        tr.pop("type", None)  # generazione eventi singola: un evento per problema
        if kind == "keep":
            continue
        if kind == "notice":
            tr["recovery_mode"] = "NONE"
            tr.pop("recovery_expression", None)
        else:
            tr["recovery_mode"] = "RECOVERY_EXPRESSION"
            tr["recovery_expression"] = REC[kind](tr["expression"])
        if kind == "installed":
            tr.pop("manual_close", None)  # resta finché il collector non viene installato
            continue
        tr["manual_close"] = "YES"
    byname = {tr["name"]: tr for tr in triggers}
    # Titolo dell'evento con il dettaglio concreto. Il nome del trigger resta fisso.
    # {HOST.HOST} e non il nome del template: Zabbix non lo riscrive quando associa il template a un host.
    def V(k):
        return "{?last(/{HOST.HOST}/" + k + ")}"

    def num(k, d=0):
        return "{{?last(/{HOST.HOST}/" + k + ")}.fmtnum(" + str(d) + ")}"

    def gb(ex):
        return "{{?(" + ex + ")/1073741824}.fmtnum(0)} GB"

    def z(k):
        return "zaick." + k + '["{#ZID}"]'

    fsfree = " · " + num("vfs.fs.dependent.size[{#FSNAME},pused]", 1) + "% usato, liberi " + gb("last(/{HOST.HOST}/vfs.fs.dependent.size[{#FSNAME},free])")
    shfree = " · " + num(z("shares.pused"), 1) + "% usato, liberi " + gb("last(/{HOST.HOST}/" + z("shares.total") + ")-last(/{HOST.HOST}/" + z("shares.used") + ")")
    disk = " · " + V(z("smart.why"))
    EVENT = {
        "CPU: satura": " al " + num("system.cpu.util") + "%",
        "RAM: satura": " al " + num("vm.memory.util") + "%",
        "Swap: satura": " al " + num("zaick.swap") + "%",
        "CPU: temperatura elevata": ": " + num("zaick.cpu_temp") + " °C",
        "Sistema: nome host cambiato": " in " + V("system.hostname"),
        "Filesystem: mount atteso mancante": ": " + V("zaick.missing_mounts"),
        "Rete: interfaccia attesa mancante": ": " + V("zaick.missing_nics"),
        "Dischi: disco atteso mancante": ": " + V("zaick.missing_devices"),
        "Monitoraggio: dati obbligatori incompleti": ": " + V("zaick.detail.missing"),
        "Systemd: unità fallite": ": " + V("zaick.detail.systemd"),
        "Systemd: sistema degradato": ": " + V("zaick.detail.systemd"),
        "Systemd: servizi obbligatori fermi": ": " + V("zaick.detail.down"),
        "Processi: zombie persistenti": ": " + num("zaick.process.zombie") + " · " + V("zaick.detail.zombie"),
        "Processi: bloccati in attesa I/O": ": " + num("zaick.process.blocked") + " · " + V("zaick.detail.blocked"),
        "Log: eventi critici": ": " + V("zaick.detail.critical"),
        "Sicurezza: accessi falliti ripetuti": ": " + num("zaick.access.recent") + " in 5 minuti · " + V("zaick.access.last"),
        "Sicurezza: più account con UID 0": ": " + num("zaick.security.uid0"),
        "Sicurezza: policy non rispettata": ": " + V("zaick.security.detail"),
        "Kernel: vicino al limite di file aperti": ": " + num("kernel.openfiles") + " su " + num("kernel.maxfiles"),
        "Kernel: vicino al limite di processi": ": " + num("proc.num") + " su " + num("kernel.maxproc"),
        "Rete {#IFNAME}: banda satura": " al " + num('zaick.net.util["{#IFNAME}"]') + "%",
        "Disco {#DEVNAME}: I/O saturo": " al " + num("vfs.dev.util[{#DEVNAME}]") + "%",
        "Disco {#DEVNAME}: latenza elevata": ": lettura " + num("vfs.dev.read.await[{#DEVNAME}]") + " ms, scrittura " + num("vfs.dev.write.await[{#DEVNAME}]") + " ms",
        "Mount di rete {#FSNAME}: quasi pieno": fsfree,
        "Filesystem {#FSNAME}: spazio quasi esaurito": fsfree,
        "Filesystem {#FSNAME}: spazio in esaurimento": fsfree,
        "Filesystem {#FSNAME}: inode quasi esauriti": ": " + num("zaick.fs.inodes[{#FSNAME}]") + "%",
        "Filesystem {#FSNAME}: inode in esaurimento": ": " + num("zaick.fs.inodes[{#FSNAME}]") + "%",
        "Spazio condiviso {#ZID}: quasi pieno": shfree,
        "Spazio condiviso {#ZID}: in esaurimento": shfree,
        "Spazio condiviso {#ZID}: cartella non disponibile": ": " + V(z("shares.missing")),
        "NFS {#ZID}: timeout verso il server": " " + V(z("nfs.server")),
        "Servizio {#ZID}: fallito": ": " + V(z("services.why")),
        "Servizio {#ZID}: bloccato in avvio/arresto": ": " + V(z("services.why")),
        "Servizio {#ZID}: obbligatorio fermo": ": " + V(z("services.why")),
        "Servizio {#ZID}: riavvii ripetuti": ": " + num(z("services.restarts")) + " in totale",
        "SMART {#ZID}: usura elevata": ": " + num(z("smart.wear")) + "%" + disk,
        "SMART {#ZID}: temperatura elevata": ": " + num(z("smart.temp")) + " °C" + disk,
        "Pool {#ZID}: degradato o in errore": ": " + V(z("pools.why")),
        "Container {#ZID}: stato anomalo": ": " + V(z("containers.why")),
        "Backup {#ZID}: fallito": ": " + V(z("backups.why")),
        "Backup {#ZID}: troppo vecchio": ": ultimo riuscito {{?last(/{HOST.HOST}/" + z("backups.age") + ")/3600}.fmtnum(0)} ore fa",
        "Test {#ZID}: fallito": ": " + V(z("checks.why")),
        "Test {#ZID}: certificato in scadenza": " tra " + num(z("checks.days")) + " giorni",
    }
    for n in ("disco in errore", "nuovi settori riallocati", "settori in attesa", "settori non correggibili",
              "nuovi errori CRC (cavo)", "nuovi errori del supporto", "avviso critico", "nuovi spegnimenti non sicuri"):
        EVENT["SMART {#ZID}: " + n] = disk
    for what, fk, pk in (("Filesystem {#FSNAME}", "zaick.fs.forecast.spazio[{#FSNAME}]", fsfree), ("Spazio condiviso {#ZID}", z("shares.forecast"), shfree)):
        EVENT[what + ": si riempie entro pochi giorni"] = None
        if what + ": si riempie entro pochi giorni" in byname:
            byname[what + ": si riempie entro pochi giorni"]["event_name"] = what + ": pieno tra circa " + num(fk, 1) + " giorni" + pk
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