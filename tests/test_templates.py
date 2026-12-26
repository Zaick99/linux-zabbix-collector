from pathlib import Path
import unittest, re, yaml

ROOT = Path(__file__).resolve().parents[1]


class Templates(unittest.TestCase):
    def test_export(self):
        seen = set()
        for name in ["zaick-linux", "zaick-linux-homelab"]:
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
        for name in ["zaick-linux", "zaick-linux-homelab"]:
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
        for name in ["zaick-linux", "zaick-linux-homelab"]:
            t = yaml.load(
                (ROOT / (name + ".yaml")).read_text(),
                Loader=getattr(yaml, "CSafeLoader", yaml.SafeLoader),
            )["zabbix_export"]["templates"][0]
            pages = t["dashboards"][0]["pages"]
            self.assertGreaterEqual(len(pages), 16)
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
            self.assertEqual(top[1]["type"], "problems")  # problemi aperti accanto allo stato
            keys = {f["value"]["key"] for w in pages[0]["widgets"] for f in w.get("fields", []) if f["type"] == "ITEM"}
            self.assertLessEqual({"zaick.card." + k for k in ("cpu", "ram", "swap", "temp", "uptime", "access")}, keys)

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
     for name in ['zaick-linux','zaick-linux-homelab']:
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
        """Ogni scheda HTML è JavaScript valido e mostra usato/totale, non solo il libero."""
        import shutil
        import subprocess

        node = shutil.which("node")
        if node is None:
            self.skipTest("node non disponibile")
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
        self.assertIn("2,0 / 2,0 GB", html)
        self.assertIn("EF4444", html)  # rosso: RAM piena
        self.assertIn("Non configurata", render("zaick.card.swap", mem))
        self.assertIn("Collector non installato", render("zaick.card.temp", '{"missing":1}'))
        self.assertIn("MONITORAGGIO INCOMPLETO", render("zaick.card.status", '{"missing":1}'))
        import time as _t

        ok = '{"epoch":%d,"health":{"score":100,"issues":[]}}' % _t.time()
        self.assertIn("TUTTO A POSTO", render("zaick.card.status", ok))
        bad = '{"epoch":%d,"health":{"score":40,"issues":[{"level":"crit","text":"Memoria RAM quasi piena (97%%)"}]}}' % _t.time()
        self.assertIn("Memoria RAM quasi piena (97%)", render("zaick.card.status", bad))
        self.assertIn("DATI FERMI", render("zaick.card.status", '{"epoch":1000,"health":{}}'))
        acc = '{"epoch":%d,"access":{"ok":1,"recent":12,"hour":40,"day":41,"last":"20/12 14:38 · utente root da 192.0.2.9 · SSH","top":"192.0.2.9 (SSH) ×41: root"}}' % _t.time()
        self.assertIn("41 tentativi", render("zaick.card.access", acc))
        self.assertIn("F97316", render("zaick.card.access", acc))  # arancione: 40 nell'ultima ora
        listing = render("zaick.card.access_list", acc)
        self.assertIn("192.0.2.9 (SSH) ×41: root", listing)
        self.assertIn("Nessuno", render("zaick.card.access", '{"epoch":%d,"access":{"ok":1,"recent":0,"hour":0,"day":0}}' % _t.time()))
        self.assertIn("aggiorna", render("zaick.card.access_list", '{"epoch":%d}' % _t.time()))
        self.assertIn("&lt;script&gt;", render("zaick.card.backups",
                      '{"epoch":%d,"backups":[{"id":"<script>","ok":0,"detail":"x"}]}' % _t.time()))

    def test_disk_util_uses_io_ticks_not_weighted_time(self):
        for name in ["zaick-linux", "zaick-linux-homelab"]:
            t = yaml.load((ROOT / (name + ".yaml")).read_text(), Loader=getattr(yaml, "CSafeLoader", yaml.SafeLoader))
            protos = {p["key"]: p for r in t["zabbix_export"]["templates"][0]["discovery_rules"] for p in r.get("item_prototypes", [])}
            util = protos["vfs.dev.util[{#DEVNAME}]"]
            self.assertEqual(util["master_item"]["key"], "vfs.file.contents[/sys/block/{#DEVNAME}/stat]")
            self.assertEqual(util["preprocessing"][0]["parameters"], ["$[9]"])  # io_ticks, non il tempo pesato
            self.assertIn("Math.min(100", util["preprocessing"][-1]["parameters"][0])
            fc = protos["zaick.fs.forecast.spazio[{#FSNAME}]"]["trigger_prototypes"][0]
            self.assertIn("{$ZAICK.FS.DAYS}", fc["expression"])

    def test_alarms_open_once_until_resolved(self):
        static = {"Kernel: limite file aperti troppo basso", "Kernel: limite processi troppo basso",
                  "Sicurezza: più account con UID 0", "SMART {#ZID}: usura elevata", "SMART {#ZID}: settori in attesa",
                  "SMART {#ZID}: settori non correggibili", "SMART {#ZID}: avviso critico", "Backup {#ZID}: troppo vecchio",
                  "Test {#ZID}: certificato in scadenza", "Aggiornamenti: di sicurezza disponibili"}
        for name in ["zaick-linux", "zaick-linux-homelab"]:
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
                self.assertNotIn("type", tr, tr["name"])  # un solo evento per problema
                if tr["name"] in static:
                    continue
                self.assertIn(tr.get("recovery_mode"), ("RECOVERY_EXPRESSION", "NONE"), tr["name"])
                if tr["name"] == "Monitoraggio: collector Zaick non installato":
                    self.assertNotIn("manual_close", tr)  # resta finché il collector non viene installato
                    self.assertEqual(tr["priority"], "WARNING")
                    continue
                self.assertEqual(tr.get("manual_close"), "YES", tr["name"])
                if tr["recovery_mode"] == "RECOVERY_EXPRESSION":
                    self.assertNotEqual(tr["recovery_expression"], tr["expression"], tr["name"])


if __name__ == "__main__":
    unittest.main()