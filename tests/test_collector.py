import unittest, sys, tempfile, json
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "agent"))


class Health(unittest.TestCase):
    def test_collector(self):
        self.assertTrue((Path(sys.path[0]) / "collector.py").exists())
        import collector as c

        with tempfile.TemporaryDirectory() as d:
            data = c.basics({}, Path(d))
            self.assertIn("cpu", data["inventory"])
            self.assertGreater(data["inventory"]["ram"], 0)
            self.assertNotIn("secret", json.dumps(data))
            c.write(Path(d) / "data.json", data)
            self.assertEqual(json.loads((Path(d) / "data.json").read_text()), data)

    def test_isolated_state(self):
        import collector, ops
        from unittest.mock import patch

        with tempfile.TemporaryDirectory() as d:
            with (
                patch.object(
                    sys,
                    "argv",
                    ["collector.py", "fast", "--dir", d, "--config", d + "/cfg"],
                ),
                patch.object(ops, "collect", return_value={}) as gather,
            ):
                collector.main()
                self.assertEqual(
                    gather.call_args.args[0].get("ops", {}).get("state_dir"), d
                )

    def test_score(self):
        import collector as c

        f = {
            "cpu": 10,
            "memory": 25,
            "fs": 12,
            "readonly": 0,
            "systemd": {"state": "running", "down": 0, "failed": 0},
            "journal": {"ok": 1, "critical": 0},
            "process": {"blocked": 0, "zombie": 0},
            "network": {"route": 1},
        }
        self.assertEqual(c.health(f, {}, [])["score"], 100)
        for s in ({"smart": [{"ok": 0}]}, {"pools": [{"ok": 0}]}):
            self.assertLess(c.health(f, s, [])["score"], 40)
        f["systemd"]["down"] = 1
        self.assertLess(c.health(f, {}, [])["score"], 40)
        self.assertNotIn("score", c.health({}, {}, ["journal"]))
        self.assertNotIn("score", c.health(f, {}, ["smart"]))

    def test_export_paths(self):
        import collector as c

        etab = "/srv/nas/pve\t192.0.2.0/24(rw,sync)\n/srv/con\\040spazio\t*(ro)\n/srv/nas/pve\t192.0.2.9(rw)\n"
        self.assertEqual(c.export_paths(etab, ["/altro *(rw)"]), ["/srv/nas/pve", "/srv/con spazio"])
        conf = '# commento\n"/srv/a b" *(rw)\n/srv/c/ \\\n  192.0.2.1(rw)\n\n'
        self.assertEqual(c.export_paths("", [conf]), ["/srv/a b", "/srv/c"])

    def test_shares_grouped_by_filesystem(self):
        """Più cartelle sullo stesso pool: una voce sola. Cartella sparita: ok=0."""
        import collector as c
        from types import SimpleNamespace as V
        from unittest.mock import patch

        files = {
            "/var/lib/nfs/etab": "/srv/nas/a\t*(rw)\n/srv/nas/b\t*(rw)\n/srv/nas/via\t*(rw)\n/mnt/disk1/t\t*(rw)\n/mnt/remoto\t*(rw)\n/srv/nas/quota\t*(rw)",
            "/proc/self/mounts": "/dev/sda1 / ext4 rw 0 0\n1:2 /srv/nas fuse.mergerfs rw 0 0\n/dev/sdb1 /mnt/disk1 ext4 rw 0 0\nx:/y /mnt/remoto nfs4 rw 0 0",
        }

        def statvfs(path):
            if path == "/srv/nas/via":
                raise FileNotFoundError(path)
            if path == "/srv/nas/b":
                raise PermissionError(path)
            self.assertNotEqual(path, "/mnt/remoto")  # potrebbe bloccarsi
            size = 1000 if path.startswith("/mnt") else 50 if path.endswith("quota") else 2000
            return V(f_blocks=size, f_bfree=size // 10, f_bavail=size // 10, f_frsize=4096)

        with patch.object(c, "text", lambda p: files.get(str(p), "")), patch.object(c.os, "statvfs", statvfs):
            rows = {r["id"]: r for r in c.shares()}
        self.assertEqual(set(rows), {"/srv/nas", "/mnt/disk1", "/srv/nas/quota"})
        self.assertEqual(rows["/srv/nas"]["folders"], "/srv/nas/a, /srv/nas/b, /srv/nas/via")
        self.assertEqual((rows["/srv/nas"]["ok"], rows["/srv/nas"]["missing"]), (0, "/srv/nas/via"))
        self.assertEqual(rows["/mnt/disk1"]["ok"], 1)
        self.assertEqual(rows["/mnt/disk1"]["pused"], 90.0)

    def test_nas_score_follows_shares(self):
        import collector as c

        f = {"cpu": 1, "memory": 1, "fs": 10, "readonly": 0, "role": "nas",
             "shares": [{"id": "/srv/nas", "ok": 1, "pused": 96.0}]}
        r = c.health(f, {}, [])
        self.assertIn("Spazio condiviso /srv/nas quasi pieno (96%)", [i["text"] for i in r["issues"]])
        f["shares"][0]["pused"] = 50.0
        self.assertEqual(c.health(f, {}, [])["score"], 100)
        f["shares"][0].update(ok=0, missing="/srv/nas/a")
        self.assertIn("Cartella condivisa /srv/nas/a non disponibile", [i["text"] for i in c.health(f, {}, [])["issues"]])

    def test_reasons_and_io_pressure(self):
        import collector as c

        f = {"cpu": 26, "memory": 30, "fs": 42, "readonly": 0,
             "psi": {"io_some_60": 34.0, "io_full_60": 12.0, "cpu_some_60": 4.0},
             "systemd": {"state": "running", "down": 0, "failed": 0},
             "journal": {"ok": 1, "critical": 0, "kernel": 2},
             "process": {"blocked": 0, "zombie": 0}, "network": {"route": 1}}
        h = c.health(f, {}, [])
        self.assertIn("Risorse 60 (pressione I/O 34%)", h["summary"])
        self.assertIn("Kernel 60 (2 errori kernel nei log)", h["summary"])
        self.assertIn("Servizi 100", h["summary"])
        self.assertLess(h["score"], 90)
        self.assertNotIn("Hardware", h["summary"])  # VM: nessun sensore, nessun voto finto

    def test_plain_language_issues(self):
        import collector as c

        f = {"cpu": 20, "memory": 97, "fs": 50, "readonly": 0, "psi": {"io_some_60": 30.0},
             "systemd": {"state": "running", "down": 0, "failed": 2},
             "journal": {"ok": 1, "critical": 0}, "process": {"blocked": 0, "zombie": 0}, "network": {"route": 1}}
        issues = c.health(f, {}, [])["issues"]
        self.assertIn({"level": "crit", "text": "Memoria RAM quasi piena (97%)"}, issues)
        texts = [i["text"] for i in issues]
        self.assertIn("2 servizi di sistema non funzionano", texts)
        self.assertIn("Sistema rallentato: aspetta disco o rete (30% del tempo)", texts)
        self.assertEqual(c.health({"memory": 10, "fs": 10}, {}, ["cpu"])["issues"],
                         [{"level": "info", "text": "Primo minuto di raccolta: dati in arrivo"}])
        self.assertEqual(c.plain("qualcosa di nuovo"), "Qualcosa di nuovo")
        attack = c.health({"memory": 10, "fs": 10, "access": {"ok": 1, "hour": 42}}, {}, [])
        self.assertIn({"level": "warn", "text": "Qualcuno prova a entrare: 42 accessi falliti nell'ultima ora"}, attack["issues"])
        self.assertIn("Sicurezza 60", attack["summary"])
        calm = c.health({"memory": 10, "fs": 10, "access": {"ok": 1, "hour": 3}}, {}, [])
        self.assertEqual(calm["issues"], [])

    def test_nfs_mountstats(self):
        import collector as c

        def raw(sr, sw, rops, rrtt, wops, wrtt, tmo):
            return (
                "device sysfs mounted on /sys with fstype sysfs\n"
                "device nas:/volume1/dl mounted on /mnt/dl with fstype nfs4 statvers=1.1\n"
                f"\tbytes:\t0 0 0 0 {sr} {sw} 0 0\n"
                "\tper-op statistics\n"
                f"\t        READ: {rops} {rops} {tmo} 0 0 0 {rrtt} 0 0\n"
                f"\t       WRITE: {wops} {wops} 0 0 0 0 {wrtt} 0 0\n"
            )

        a = c.nfs_counters(raw(0, 0, 10, 50, 10, 100, 0))
        self.assertEqual(list(a), ["/mnt/dl"])
        b = c.nfs_counters(raw(6_000_000, 12_000_000, 110, 2050, 60, 1100, 1))
        rows = c.nfs({k: v["c"] for k, v in a.items()}, b, 60)
        self.assertEqual(rows[0], {"id": "/mnt/dl", "server": "nas:/volume1/dl", "read": 100000,
                                   "write": 200000, "timeouts": 1, "read_ms": 20.0, "write_ms": 20.0})
        self.assertEqual(c.nfs({}, b, 60), [{"id": "/mnt/dl", "server": "nas:/volume1/dl"}])
        f = {"fs": 10, "nfs": rows}
        self.assertIn("timeout verso il server", c.health(f, {}, [])["summary"])

    def test_environment_vm(self):
        import collector as c

        text = c.environment({"inventory": {"virt": "kvm"}}, {})
        self.assertTrue(text.startswith("VM KVM"))
        self.assertIn("temperatura CPU", text)
        self.assertIn("SMART", text)
        self.assertIn("Proxmox", text)
        self.assertTrue(c.environment({"inventory": {"virt": "lxc"}}, {}).startswith("Container LXC"))


if __name__ == "__main__":
    unittest.main()