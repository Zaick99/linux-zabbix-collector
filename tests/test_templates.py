from pathlib import Path
import unittest, re, yaml

ROOT = Path(__file__).resolve().parents[1]
NAMES = ["zaick-linux" + r + p for r in ("", "-baremetal", "-nas") for p in ("", "-homelab")]


class Templates(unittest.TestCase):
    def test_export(self):
        seen = set()
        for name in NAMES:
            p = ROOT / (name + ".yaml")
            self.assertTrue(p.exists(), str(p))
            text = p.read_text()
            e = yaml.load(text, Loader=getattr(yaml, "CSafeLoader", yaml.SafeLoader))[
                "zabbix_export"
            ]
            t = e["templates"][0]
            self.assertEqual(t["template"], name)
            self.assertEqual(e["version"], "8.0")
            self.assertNotIn("/Linux by Zabbix agent/", text)
            ids = re.findall("uuid: ([a-f0-9]{32})", text)[1:]
            self.assertEqual(len(ids), len(set(ids)))
            self.assertFalse(seen.intersection(ids))
            seen.update(ids)
            ma = {m["macro"]: m["value"] for m in t["macros"]}
            items = {i["key"]: i for i in t["items"]}
            for k, m in [
                ("system.cpu.util", "CPU.UTIL.CRIT"),
                ("vm.memory.util", "MEMORY.UTIL.MAX"),
            ]:
                exp = items[k]["triggers"][0]["expression"]
                self.assertIn("lastclock(", exp)
                self.assertIn(">=", exp)
                self.assertEqual(
                    ma["{$" + m + "}"], "100" if "homelab" in name else "90"
                )
            self.assertFalse(
                set(
                    "{$" + x + "}"
                    for x in re.findall(r"\{\$([A-Z0-9._]+)(?::|\})", text)
                )
                - set(ma)
            )

    def test_telemetry(self):
        for name in NAMES:
            t = yaml.load(
                (ROOT / (name + ".yaml")).read_text(),
                Loader=getattr(yaml, "CSafeLoader", yaml.SafeLoader),
            )["zabbix_export"]["templates"][0]
            keys = {i["key"] for i in t["items"]}
            for k in [
                "health.score",
                "health.complete",
                "systemd.failed",
                "process.zombie",
                "psi.io_some_60",
                "inventory.cores",
                "journal.lines",
                "security.bad",
                "maintenance.updates",
                "cpu_temp",
            ]:
                self.assertIn("zaick." + k, keys)
            self.assertTrue(
                {
                    "zaick." + k + ".discovery"
                    for k in "smart gpu pools services cores containers backups checks".split()
                }
                <= {x["key"] for x in t["discovery_rules"]}
            )

    def test_dashboard(self):
        for name in NAMES:
            t = yaml.load(
                (ROOT / (name + ".yaml")).read_text(),
                Loader=getattr(yaml, "CSafeLoader", yaml.SafeLoader),
            )["zabbix_export"]["templates"][0]
            pages = t["dashboards"][0]["pages"]
            self.assertIn(len(pages), (4, 5))  # few pages, only the essentials
            self.assertLessEqual(max(int(w["y"]) + int(w["height"]) for w in pages[0]["widgets"]), 17)
            refs = set()
            gnames = {
                g["name"]
                for r in t["discovery_rules"]
                for g in r.get("graph_prototypes", [])
            }
            items = {i["key"] for i in t["items"]}
            for page in pages:
                grid = set()
                for w in page["widgets"]:
                    x, y, sw, sh = [
                        int(w.get(n, 0)) for n in ("x", "y", "width", "height")
                    ]
                    self.assertTrue(x + sw <= 72 and y + sh <= 64)
                    slots = {(u, v) for u in range(x, x + sw) for v in range(y, y + sh)}
                    self.assertFalse(slots & grid)
                    grid.update(slots)
                    fields = {f["name"]: f["value"] for f in w.get("fields", [])}
                    for f in w.get("fields", []):
                        if f["type"] == "ITEM":
                            self.assertIn(f["value"]["key"], items)
                        if f["type"] == "GRAPH_PROTOTYPE":
                            self.assertIn(f["value"]["name"], gnames)
                        if f["name"] == "reference":
                            self.assertNotIn(f["value"], refs)
                            refs.add(f["value"])
                    if w["type"] in ["graphprototype", "svggraph"]:
                        self.assertEqual(fields["time_period.from"], "now-48h")
            top = pages[0]["widgets"][:2]
            self.assertEqual(top[0]["fields"][0]["value"]["key"], "zaick.card.status")
            self.assertEqual(top[1]["type"], "problems")  # open problems next to the status
            keys = {f["value"]["key"] for w in pages[0]["widgets"] for f in w.get("fields", []) if f["type"] == "ITEM"}
            self.assertLessEqual({"zaick.card." + k for k in ("cpu", "ram", "uptime")}, keys)
            role = "nas" if "-nas" in name else "baremetal" if "-baremetal" in name else "vm"
            self.assertEqual("zaick.card.shares" in keys, role == "nas")
            self.assertEqual("zaick.card.temp" in keys, role != "vm")
            self.assertEqual("zaick.card.smart" in keys, role != "vm")
            off = {i["key"] for i in t["items"] if i.get("status") == "DISABLED"}
            self.assertEqual({"zaick.cpu_temp", "zaick.card.temp"} <= off, role == "vm")
            alarm = next(x for i in t["items"] for x in i.get("triggers", []) if x["name"] == "CPU: high temperature")
            self.assertEqual(alarm.get("status") == "DISABLED", role == "vm")

    def test_missing_and_windows(self):
        t = yaml.load(
            (ROOT / "zaick-linux-homelab.yaml").read_text(),
            Loader=getattr(yaml, "CSafeLoader", yaml.SafeLoader),
        )["zabbix_export"]["templates"][0]
        it = {i["key"]: i for i in t["items"]}
        for n in ("fast", "slow"):
            m = it["vfs.file.contents[/var/lib/zaick-linux/" + n + ".json]"]
            self.assertEqual(m["preprocessing"][0]["type"], "CHECK_NOT_SUPPORTED")
        for k in ("system.cpu.util", "vm.memory.util"):
            e = it[k]["triggers"][0]["expression"]
            self.assertIn("#12", e)
            self.assertIn(">600", e)
            self.assertIn("700s)>=12", e)
        for m in [
            "CPU.UTIL.CRIT",
            "MEMORY.UTIL.MAX",
            "ZAICK.DISK.BUSY",
            "VFS.FS.PUSED.MAX.CRIT",
            "ZAICK.INODES.CRIT",
            "IF.UTIL.MAX",
            "ZAICK.SWAP.MAX",
        ]:
            self.assertEqual(
                next(d["value"] for d in t["macros"] if d["macro"] == "{$" + m + "}"),
                "100",
            )


    def test_patterns_match_names(self):
     for name in NAMES:
      t=yaml.load((ROOT/(name+'.yaml')).read_text(),Loader=getattr(yaml,'CSafeLoader',yaml.SafeLoader))['zabbix_export']['templates'][0]
      names=[i['name'] for i in t['items']]+[re.sub(r'\{#[A-Z]+\}','x',p['name']) for r in t['discovery_rules'] for p in r['item_prototypes']]
      for page in t['dashboards'][0]['pages']:
       for w in page['widgets']:
        for f in w.get('fields',[]):
         if f['name'].startswith('items.') or ('.items.' in f['name'] and f['name'].startswith('ds.')):
          rx=re.compile('^'+'.*'.join(map(re.escape,f['value'].split('*')))+'$',re.I)
          self.assertTrue(any(rx.match(n) for n in names),(page['name'],w.get('name'),f['value']))
      self.assertTrue(t['name'].startswith('Linux by Zaick ('))
      self.assertFalse([i['name'] for i in t['items'] if re.search(r'\b(Number of|Free|Total|Interface|Load average)\b',i['name'])])

    def test_cards_render_plain_language(self):
        """Every HTML card is valid JavaScript and shows used/total, not just the free space."""
        import shutil
        import subprocess

        node = shutil.which("node")
        if node is None:
            self.skipTest("node not available")
        t = yaml.load((ROOT / "zaick-linux.yaml").read_text(), Loader=getattr(yaml, "CSafeLoader", yaml.SafeLoader))
        cards = {i["key"]: i["preprocessing"][0]["parameters"][0] for i in t["zabbix_export"]["templates"][0]["items"]
                 if i["key"].startswith("zaick.card.")}
        self.assertGreaterEqual(len(cards), 17)

        def render(key, value):
            src = "function f(value){" + cards[key] + "}\nprocess.stdout.write(f(require('fs').readFileSync(0,'utf8')));"
            r = subprocess.run([node, "-e", src], input=value, capture_output=True, text=True, check=True)
            return r.stdout

        mem = "MemTotal: 2097152 kB\nMemFree: 1024 kB\nMemAvailable: 20480 kB\nSwapTotal: 0 kB\nSwapFree: 0 kB\n"
        html = render("zaick.card.ram", mem)
        self.assertIn("2.0 / 2.0 GB", html)
        self.assertIn("DC2626", html)  # red: RAM full
        self.assertIn("Not configured", render("zaick.card.swap", mem))
        self.assertIn("Collector not installed", render("zaick.card.temp", '{"missing":1}'))
        self.assertIn("MONITORING INCOMPLETE", render("zaick.card.status", '{"missing":1}'))
        import time as _t

        ok = '{"epoch":%d,"health":{"score":100,"issues":[]}}' % _t.time()
        self.assertIn("ALL GOOD", render("zaick.card.status", ok))
        bad = '{"epoch":%d,"health":{"score":40,"issues":[{"level":"crit","text":"RAM almost full (97%%)"}]}}' % _t.time()
        self.assertIn("RAM almost full (97%)", render("zaick.card.status", bad))
        self.assertIn("DATA STALLED", render("zaick.card.status", '{"epoch":1000,"health":{}}'))
        # Collectors before the translation write the summary in Italian: the card still reads it.
        old = '{"epoch":%d,"health":{"summary":"Mancano: cpu · Servizi 100"}}' % _t.time()
        self.assertIn("Missing data: cpu", render("zaick.card.status", old))
        acc = '{"epoch":%d,"access":{"ok":1,"recent":12,"hour":40,"day":41,"last":"12-20 14:38 · user root from 192.0.2.9 · SSH","top":"192.0.2.9 (SSH) ×41: root"}}' % _t.time()
        self.assertIn("41 attempts", render("zaick.card.access", acc))
        self.assertIn("EA580C", render("zaick.card.access", acc))  # orange: 40 in the last hour
        listing = render("zaick.card.access_list", acc)
        self.assertIn("192.0.2.9 (SSH) ×41: root", listing)
        self.assertIn("None", render("zaick.card.access", '{"epoch":%d,"access":{"ok":1,"recent":0,"hour":0,"day":0}}' % _t.time()))
        self.assertIn("update", render("zaick.card.access_list", '{"epoch":%d}' % _t.time()))
        self.assertIn("&lt;script&gt;", render("zaick.card.backups",
                      '{"epoch":%d,"backups":[{"id":"<script>","ok":0,"detail":"x"}]}' % _t.time()))

    def test_disk_util_uses_io_ticks_not_weighted_time(self):
        for name in NAMES:
            t = yaml.load((ROOT / (name + ".yaml")).read_text(), Loader=getattr(yaml, "CSafeLoader", yaml.SafeLoader))
            protos = {p["key"]: p for r in t["zabbix_export"]["templates"][0]["discovery_rules"] for p in r.get("item_prototypes", [])}
            util = protos["vfs.dev.util[{#DEVNAME}]"]
            self.assertEqual(util["master_item"]["key"], "vfs.file.contents[/sys/block/{#DEVNAME}/stat]")
            self.assertEqual(util["preprocessing"][0]["parameters"], ["$[9]"])  # io_ticks, not the weighted time
            self.assertIn("Math.min(100", util["preprocessing"][-1]["parameters"][0])
            fc = protos["zaick.fs.forecast.spazio[{#FSNAME}]"]["trigger_prototypes"][0]
            self.assertIn("{$ZAICK.FS.DAYS}", fc["expression"])

    def test_alarms_open_once_until_resolved(self):
        static = {"Kernel: open files limit too low", "Kernel: process limit too low",
                  "Security: more than one account with UID 0", "SMART {#ZID}: high wear", "SMART {#ZID}: pending sectors",
                  "SMART {#ZID}: uncorrectable sectors", "SMART {#ZID}: critical warning", "Backup {#ZID}: too old",
                  "Test {#ZID}: certificate expiring", "Updates: security updates available"}
        for name in NAMES:
            text = (ROOT / (name + ".yaml")).read_text()
            self.assertNotRegex(text, r"\{#[A-Z]+\}-5")
            found = []

            def walk(x):
                if isinstance(x, dict):
                    if "expression" in x and "uuid" in x and "priority" in x:
                        found.append(x)
                    for v in x.values():
                        walk(v)
                elif isinstance(x, list):
                    for v in x:
                        walk(v)

            walk(yaml.load(text, Loader=getattr(yaml, "CSafeLoader", yaml.SafeLoader)))
            self.assertGreater(len(found), 50)
            for tr in found:
                self.assertNotIn("type", tr, tr["name"])  # a single event per problem
                if tr["name"] in static:
                    continue
                self.assertIn(tr.get("recovery_mode"), ("RECOVERY_EXPRESSION", "NONE"), tr["name"])
                if tr["name"] == "Monitoring: Zaick collector not installed":
                    self.assertNotIn("manual_close", tr)  # stays until the collector is installed
                    self.assertEqual(tr["priority"], "WARNING")
                    continue
                self.assertEqual(tr.get("manual_close"), "YES", tr["name"])
                if tr["recovery_mode"] == "RECOVERY_EXPRESSION":
                    self.assertNotEqual(tr["recovery_expression"], tr["expression"], tr["name"])

    def test_space_alarms_by_role(self):
        for name in NAMES:
            t = yaml.load((ROOT / (name + ".yaml")).read_text(), Loader=getattr(yaml, "CSafeLoader", yaml.SafeLoader))["zabbix_export"]["templates"][0]
            nas = "-nas" in name
            macros = {m["macro"]: m["value"] for m in t["macros"]}
            rules = {r["key"]: r for r in t["discovery_rules"]}
            space = {x["name"]: x for p in rules["vfs.fs.get[short]"]["item_prototypes"] for x in p.get("trigger_prototypes", [])}
            # NAS data disks have no space alert, the system ones do.
            self.assertEqual(macros["{$ZAICK.FS.ALERT}"], "0" if nas else "1")
            system = [m for m in macros if m.startswith("{$ZAICK.FS.ALERT:regex:")]
            self.assertEqual(len(system), int(nas))
            if nas:
                rx = re.compile(re.search(r'regex:"(.+)"}$', system[0])[1])
                for path, want in (("/", 1), ("/var", 1), ("/boot/efi", 1), ("/mnt/disk1", 0), ("/srv/nas", 0), ("/home", 0)):
                    self.assertEqual(bool(rx.search(path)), bool(want), path)
                import sys

                sys.path.insert(0, str(ROOT / "agent"))
                import collector

                self.assertEqual(rx.pattern.replace("(", "(?:"), collector.SYSTEM_MOUNT.pattern)
            for title in ("almost out of space", "fills up within a few days"):
                self.assertIn('{$ZAICK.FS.ALERT:"{#FSNAME}"}=1', space["Filesystem {#FSNAME}: " + title]["expression"])
            # Network mounts have their own threshold and warn before 100%.
            net = space["Network mount {#FSNAME}: almost full"]
            self.assertIn('{$ZAICK.FS.LOCAL:"{#FSTYPE}"}=0', net["expression"])
            self.assertIn('{$ZAICK.FS.LOCAL:"{#FSTYPE}"}=1 or', net["recovery_expression"])
            self.assertLess(int(macros["{$ZAICK.NFS.PUSED.MAX}"]), 100)
            for fstype in ("nfs", "nfs4", "cifs", "smb3"):
                self.assertEqual(macros['{$ZAICK.FS.LOCAL:"' + fstype + '"}'], "0")
            self.assertEqual("zaick.shares.discovery" in rules, nas)
            if nas:
                titles = {x["name"] for p in rules["zaick.shares.discovery"]["item_prototypes"] for x in p.get("trigger_prototypes", [])}
                self.assertEqual(titles, {"Shared space {#ZID}: " + x for x in ("almost full", "running out", "fills up within a few days", "folder unavailable")})

    def test_nas_cards_ignore_full_data_disks(self):
        import json, shutil, subprocess, time

        node = shutil.which("node")
        if node is None:
            self.skipTest("node not available")

        def render(name, key, value):
            t = yaml.load((ROOT / (name + ".yaml")).read_text(), Loader=getattr(yaml, "CSafeLoader", yaml.SafeLoader))
            code = next(i for i in t["zabbix_export"]["templates"][0]["items"] if i["key"] == "zaick.card." + key)["preprocessing"][0]["parameters"][0]
            src = "function f(value){" + code + "}\nprocess.stdout.write(f(require('fs').readFileSync(0,'utf8')));"
            return subprocess.run([node, "-e", src], input=json.dumps(value), capture_output=True, text=True, check=True).stdout

        fs = [{"fsname": "/", "fstype": "ext4", "bytes": {"total": 100, "used": 10, "free": 90}},
              {"fsname": "/mnt/disk1", "fstype": "ext4", "bytes": {"total": 100, "used": 99, "free": 1}}]
        self.assertNotIn("DC2626", render("zaick-linux-nas", "disks", fs))
        self.assertIn("DC2626", render("zaick-linux", "disks", fs))
        fast = {"epoch": int(time.time()), "shares": [{"id": "/srv/nas", "ok": 1, "folders": "/srv/nas/a, /srv/nas/b", "pused": 96.0, "used": 96, "total": 100}]}
        html = render("zaick-linux-nas", "shares", fast)
        self.assertIn("DC2626", html)
        self.assertIn("/srv/nas/a, /srv/nas/b", html)
        fast["shares"] = [{"id": "/srv/nas", "ok": 0, "folders": "/srv/nas/a", "missing": "/srv/nas/a", "pused": 1.0, "used": 1, "total": 100}]
        self.assertIn("missing /srv/nas/a", render("zaick-linux-nas", "shares", fast))

    def test_alarm_titles_have_details(self):
        import json, shutil, subprocess

        node = shutil.which("node")
        if node is None:
            self.skipTest("node not available")
        for name in NAMES:
            t = yaml.load((ROOT / (name + ".yaml")).read_text(), Loader=getattr(yaml, "CSafeLoader", yaml.SafeLoader))["zabbix_export"]["templates"][0]
            keys = {i["key"] for i in t["items"]} | {p["key"] for r in t["discovery_rules"] for p in r["item_prototypes"]}
            events = {}
            for x in [i for i in t["items"]] + [p for r in t["discovery_rules"] for p in r["item_prototypes"]]:
                for tr in x.get("triggers", []) + x.get("trigger_prototypes", []):
                    if "event_name" in tr:
                        events[tr["name"]] = tr["event_name"]
                        self.assertNotIn("/" + name + "/", tr["event_name"])
                        for k in re.findall(r"last\(/\{HOST\.HOST\}/([\w.]+(?:\[[^\]]*\])?)\)", tr["event_name"]):
                            self.assertIn(k, keys, tr["name"])
            for n in ("Logs: critical events", "Systemd: failed units", "Service {#ZID}: failed", "SMART {#ZID}: pending sectors", "Network mount {#FSNAME}: almost full"):
                self.assertIn("{?last(", events[n])
        pre = {i["key"]: i["preprocessing"][-1]["parameters"][0] for i in t["items"] if i["key"].startswith("zaick.detail.")}
        pre.update({p["key"].split("[")[0]: p["preprocessing"][-1]["parameters"][0] for r in t["discovery_rules"] for p in r["item_prototypes"] if ".why[" in p["key"]})

        def run(key, value):
            src = "function f(value){" + pre[key] + "}\nprocess.stdout.write(String(f(require('fs').readFileSync(0,'utf8'))));"
            return subprocess.run([node, "-e", src], input=json.dumps(value), capture_output=True, text=True, check=True).stdout

        units = [{"id": "a.service", "failed": 1, "why": "exited with error 1"}, {"id": "b.service", "failed": 1}, {"id": "c.service", "failed": 0}]
        self.assertEqual(run("zaick.detail.systemd", {"services": units}), "a.service (exited with error 1), b.service")
        log = "12-26 16:00:18 · Critical · Device: /dev/sdx, 8 pending\n12-26 16:00:19 · Error · other\n12-26 16:00:19 · Critical · mail · missing"
        self.assertEqual(run("zaick.detail.critical", {"journal": {"critical": 2, "lines": log}}), "Device: /dev/sdx, 8 pending (+1)")
        self.assertEqual(run("zaick.detail.critical", {"journal": {"critical": 0, "lines": log}}), "null")
        self.assertEqual(run("zaick.detail.critical", {"journal": {"critical": 1, "lines": "12-26 16:00:18 · Disk · I/O error"}}), "I/O error")
        self.assertEqual(run("zaick.detail.missing", {"health": {"summary": "Missing: cpu, journal · Services 100"}}), "cpu, journal")
        # Lines and summaries from collectors before the translation are still understood.
        old = "26/12 16:00:18 · Critico · Device: /dev/sdy, 2 pending"
        self.assertEqual(run("zaick.detail.critical", {"journal": {"critical": 1, "lines": old}}), "Device: /dev/sdy, 2 pending")
        self.assertEqual(run("zaick.detail.missing", {"health": {"summary": "Mancano: cpu · Servizi 100"}}), "cpu")
        self.assertEqual(run("zaick.smart.why", {"model": "MODEL", "pending": 8, "reallocated": 24}), "MODEL · sectors: 8 pending, 24 reallocated")
        self.assertEqual(run("zaick.services.why", {"active": "failed", "sub": "failed"}), "state failed/failed")


if __name__ == "__main__":
    unittest.main()