"""Run from the project root: python3 -B -m unittest discover -s tests."""

from http.server import BaseHTTPRequestHandler, HTTPServer
import json
import shutil
import socket
import ssl
import threading
import os
from pathlib import Path
import subprocess
import tempfile
import time
import unittest
from unittest.mock import patch

from agent import extras


class ExtrasTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        override = patch.object(extras, "STATUS_DIR", self.base)
        override.start()
        self.addCleanup(override.stop)

    def status(self, name, data):
        path = self.base / name
        path.write_text(json.dumps(data), encoding="utf-8")
        path.chmod(0o640)
        return path

    def collect(self, **options):
        return extras.collect({"extras": {"maintenance": False, "security": False, **options}})

    def test_backup_age_uses_last_success_not_file_time(self):
        self.status("db.json", {"last_good": 100, "duration": 3.5, "size": 200,
                                "failures": 1, "ok": 0, "detail": "copy failed",
                                "other": "not for export"})
        with patch.object(time, "time", return_value=140):
            result = self.collect(backups=[{"id": "db:01+1", "file": "db.json"}])
        self.assertEqual(result, {"backups": [{"id": "db:01+1", "age": 40,
                            "duration": 3, "size": 200, "failures": 1,
                            "ok": 0, "detail": "copy failed"}]})

    def test_backup_schema_junk_duplicate_ids_and_stale_success(self):
        self.status("db.json", {"last_good": 50, "ok": 1, "duration": 3,
                                "size": -1, "failures": "1"})
        self.status("bad.json", {"duration": float("inf"), "last_good": 150,
                                 "ok": 2, "detail": ["not text"], "size": True})
        jobs = [{"id": i, "file": "db.json", "max_age": 30}
                for i in ["db", "db", "", "bad,id", "x]", "a b", []]]
        with patch.object(time, "time", return_value=100):
            value = self.collect(backups=jobs + [{"id": "bad", "file": "bad.json"}])
        self.assertEqual(value, {"backups": [{"id": "db", "ok": 0, "age": 50, "duration": 3}]})

    def test_bad_files_do_not_escape_or_block_collection(self):
        path = self.status("valid.json", {"ok": 1})
        (self.base / "link.json").symlink_to(path)
        (self.base / "huge.json").write_bytes(b'{"ok": 1}' + b' ' * 1100000)
        (self.base / "broken.json").write_bytes(b'{')
        self.status("list.json", [1, 2])
        jobs = [{"id": str(i), "file": file} for i, file in enumerate([
            str(path), "link.json", "huge.json", "broken.json", "list.json",
            "missing.json", "../" + self.base.name + "/valid.json", None, "valid.json"])]
        self.assertEqual(self.collect(backups=jobs), {"backups": [{"id": "8", "ok": 1}]})

    def test_containers_recompute_bad_filter_names_and_metrics(self):
        rows = [
            {"id": "api-1", "state": "running", "health": "healthy", "restarts": 3,
             "cpu": 139.5, "ram": 400, "pused": 2.0, "rx": 1, "tx": 2, "read": 3,
             "write": 4, "oom": 0},
            {"id": "api-1", "state": "dead"}, {"id": "a/b", "state": "running"},
            {"id": "job", "state": "exited", "bad": 1, "secrets": "ignored"},
            {"id": "down", "state": "exited", "bad": 0},
            {"id": "retry", "state": "restarting"},
            {"id": "api-2", "state": "running", "health": "unhealthy"},
            {"id": "worker", "state": "running", "oom": 1, "cpu": -10},
            {"id": "mystery", "state": "unexpected"}, {"id": "-bad", "state": "running"},
        ]
        path = self.status("docker.json", {"containers": rows})
        config = {"allow_stopped": ["job", "retry"]}
        self.assertEqual(self.collect(containers=config), {"containers": [
            dict(rows[0], bad=0), {"id": "job", "state": "exited", "bad": 0},
            {"id": "down", "state": "exited", "bad": 1},
            *[dict(row, bad=1) for row in rows[5:7]],
            {"id": "worker", "state": "running", "oom": 1, "bad": 1}]})
        os.utime(path, (1, 1))
        self.assertEqual(self.collect(containers=config), {})

    def test_timer_publishes_only_projected_metrics(self):
        # Fixture at the Docker CLI boundary: no daemon or privileges needed.
        ident = "c" * 64
        stats = {"ID": ident, "CPUPerc": "121.31%", "MemUsage": "2.5MiB / 4GiB",
                 "MemPerc": "0.06%", "BlockIO": "8kB / 1MB", "NetIO": "1GB / 22B",
                 "unwanted": "private"}
        responses = [ident, f"{ident} /web running healthy false 3", json.dumps(stats)]
        with patch.object(subprocess, "check_output", side_effect=responses) as cli:
            extras._docker_snapshot()
        for args, kwargs in cli.call_args_list:
            self.assertEqual(args[0][0], "/usr/bin/docker")
            self.assertFalse(kwargs.get("shell"))
            self.assertIn("--host=unix:///run/docker.sock", args[0])
            self.assertLessEqual(kwargs["timeout"], 30)
        path = self.base / "docker.json"
        self.assertEqual(path.stat().st_mode & 0o777, 0o640)
        self.assertNotIn("private", path.read_text())
        self.assertEqual(self.collect(containers={}), {"containers": [{
            "id": "web", "state": "running", "health": "healthy", "oom": 0, "bad": 0,
            "restarts": 3, "cpu": 121.31, "ram": 2621440, "pused": 0.06,
            "rx": 1000000000, "tx": 22, "read": 8000, "write": 1000000}]})

    def test_partial_docker_stats_do_not_hide_down_containers(self):
        ident = "c" * 64
        with patch.object(subprocess, "check_output", side_effect=[
                ident, f"{ident} /db exited none true 3", subprocess.TimeoutExpired("stats", 20)]):
            extras._docker_snapshot()
        self.assertEqual(self.collect(containers={})["containers"], [
            {"id": "db", "state": "exited", "health": "none", "bad": 1,
             "oom": 1, "restarts": 3}])

    def host_file(self, file, text):
        path = self.base / file
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        return path

    def test_apt_simulation_counts_security(self):
        text = ("Inst libc6 [2.41-11] (2.41-12 Debian:13.2/stable [amd64])\n"
                "Inst openssl [3.5.1-1] (3.5.4-1 Debian-Security:13/stable-security [amd64])\n"
                "Conf libc6 (2.41-12 Debian:13.2/stable [amd64])\n")
        row = extras._apt_parse(text, 7200)
        self.assertEqual((row["updates"], row["security"]), (2, 1))
        self.assertIn("2 h fa", row["detail"])
        self.assertIn("apt update", extras._apt_parse("", 5 * 86400)["detail"])

    def test_proxmox_guests_and_vzdump_without_root(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            cg = root / "cg"
            vm = cg / "qemu.slice/101.scope"
            ct = cg / "lxc/100"
            for g in (vm, ct):
                g.mkdir(parents=True)
                (g / "memory.max").write_text("max\n" if g is vm else "1073741824\n")
                (g / "memory.events").write_text("low 0\noom 0\noom_kill 0\n")
                (g / "io.stat").write_text("8:0 rbytes=100 wbytes=200 rios=1 wios=1\n")
            (vm / "cgroup.procs").write_text("4242\n")
            (root / "proc/4242").mkdir(parents=True)
            (root / "proc/4242/cmdline").write_bytes(b"/usr/bin/kvm\0-id\0101\0-name\0demo-web,debug-threads=on\0")
            (root / "var/lib/lxc/100").mkdir(parents=True)
            (root / "var/lib/lxc/100/config").write_text("lxc.uts.name = pihole\n")
            nic = root / "sys/class/net/tap101i0/statistics"
            nic.mkdir(parents=True)
            (nic / "tx_bytes").write_text("5000\n")
            (nic / "rx_bytes").write_text("7000\n")
            for g, usage, ram in ((vm, 1_000_000, 2048), (ct, 0, 512)):
                (g / "cpu.stat").write_text(f"usage_usec {usage}\n")
                (g / "memory.current").write_text(f"{ram}\n")
            with patch.object(extras, "ROOT", root), patch.object(extras, "CGROUP", cg), \
                    patch("os.cpu_count", return_value=2):
                rows, sample = extras._proxmox_guests({}, 1000)
                (vm / "cpu.stat").write_text("usage_usec 61000000\n")  # 60 s CPU in 60 s su 2 vCPU
                (ct / "memory.events").write_text("oom_kill 1\n")
                rows, sample = extras._proxmox_guests({"guests": sample}, 1060)
                by = {r["id"]: r for r in rows}
                self.assertEqual(set(by), {"VM 101 demo-web", "CT 100 pihole"})
                vmrow = by["VM 101 demo-web"]
                self.assertEqual((vmrow["cpu"], vmrow["rx"], vmrow["tx"], vmrow["read"]), (50.0, 5000, 7000, 100))
                self.assertNotIn("pused", vmrow)
                self.assertEqual((by["CT 100 pihole"]["oom"], by["CT 100 pihole"]["bad"]), (1, 1))
                self.assertEqual(by["CT 100 pihole"]["pused"], round(100 * 512 / 1073741824, 2))
                import shutil as sh
                sh.rmtree(ct)
                rows, _ = extras._proxmox_guests({"guests": sample}, 1120)
                gone = {r["id"]: r for r in rows}["CT 100 pihole"]
                self.assertEqual((gone["state"], gone["bad"]), ("exited", 0))
            tasks = root / "tasks"
            (tasks / "B").mkdir(parents=True)
            ok = "UPID:pve-demo:00001234:00ABCDEF:6765A1B0:vzdump::root@pam:"
            bad = "UPID:pve-demo:00001235:00ABCDF0:6766F330:vzdump::root@pam:"
            (tasks / "index").write_text(f"{ok} 6765A1EC OK\n{bad} 6766F36C job errors\n")
            (tasks / "B" / ok).write_text("INFO: Finished Backup of VM 100 (00:01:02)\nINFO: Finished Backup of VM 101 (00:00:30)\n")
            (tasks / "B" / bad).write_text("INFO: Finished Backup of VM 100 (00:01:00)\nERROR: Backup of VM 101 failed - storage 'nas' is not online\n")
            with patch.object(extras, "PVE_TASKS", tasks):
                vz = {r["id"]: r for r in extras._vzdump(0x6766F36C + 3600)}
            self.assertEqual((vz["vzdump 100"]["ok"], vz["vzdump 100"]["age"], vz["vzdump 100"]["duration"]), (1, 3600, 60))
            self.assertEqual((vz["vzdump 101"]["ok"], vz["vzdump 101"]["failures"]), (0, 1))
            self.assertIn("storage 'nas' is not online", vz["vzdump 101"]["detail"])
            with patch.object(extras, "PVE_TASKS", root / "assente"):
                self.assertIsNone(extras._vzdump(0))

    def test_reboot_reason_lists_packages(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            (root / "run").mkdir()
            (root / "run/reboot-required").write_text("")
            (root / "run/reboot-required.pkgs").write_text("proxmox-kernel-7.0\nlibc6\nlibc6\n")
            with patch.object(extras, "ROOT", root):
                row = extras._maintenance({"file": "x.json"})
        self.assertEqual(row["reboot"], 1)
        self.assertEqual(row["detail"], "Riavvio consigliato · pacchetti aggiornati: proxmox-kernel-7.0, libc6")

    def test_firewall_from_systemd_units(self):
        with patch.object(extras, "_firewall_units", return_value=["nftables"]):
            value = extras._security({})
        self.assertEqual(value["firewall"], "active")
        self.assertIn("nftables", value["detail"])
        with patch.object(extras, "_firewall_units", return_value=[]):
            self.assertEqual(extras._security({})["firewall"], "inactive")

    def test_maintenance_local_and_cached_signals_are_independent(self):
        self.host_file("boot/vmlinuz-6.9.9-amd64", "")
        self.host_file("boot/vmlinuz-6.10.1-amd64", "")
        self.host_file("run/reboot-required", "")
        path = self.status("updates.json", {"updates": 6, "security": 2,
                                           "detail": "apt", "other": "ignored"})
        with patch.object(extras, "ROOT", self.base, create=True):
            value = self.collect(maintenance={})
            self.assertEqual(value, {"maintenance": {"reboot": 1, "kernel": "6.10.1-amd64",
                                                      "updates": 6, "security": 2,
                                                       "detail": "apt · Riavvio consigliato · segnalato dal sistema (/run/reboot-required)"}})
            os.utime(path, (1, 1))
            self.assertEqual(self.collect(maintenance={}),
                             {"maintenance": {"reboot": 1, "kernel": "6.10.1-amd64",
                                      "detail": "Riavvio consigliato · segnalato dal sistema (/run/reboot-required)"}})

    def test_security_signals_no_usernames_addresses_or_implicit_policy(self):
        self.host_file("etc/passwd", "root:x:0:0::/:/bin/sh\nadmin:x:0:1::/:/bin/bash\nuser:x:99:2::::\n")
        self.host_file("sys/module/apparmor/parameters/enabled", "Y\n")
        self.host_file("proc/net/tcp", "sl local_address rem_address st\n0: 00000000:01BB 0:0 0A\n"
                       "1: 00000000:0001 0:0 01\n2: 0100007F:0016 0:0 0A\n")
        self.host_file("proc/net/tcp6", "sl local_address rem_address st\n0: 0000:01BB 0:0 0A\n")
        self.status("firewall.json", {"firewall": "active", "detail": "nftables"})
        with patch.object(extras, "ROOT", self.base, create=True):
            expected = {"uid0": 2, "mac": "AppArmor enabled", "ports": "tcp: 22,443",
                        "firewall": "active", "detail": "nftables"}
            self.assertEqual(self.collect(security={}), {"security": expected})
            policy = {"max_uid0": 2, "allowed_tcp": [22, 443], "require_firewall": True,
                      "require_mac": True}
            self.assertEqual(self.collect(security={"policy": policy})["security"]["bad"], 0)
            for k, v in [("max_uid0", 1), ("allowed_tcp", [22])]:
                value = self.collect(security={"policy": {**policy, k: v}})
                self.assertEqual(value["security"]["bad"], 1)

    def test_no_false_success_when_security_source_unavailable(self):
        self.host_file("sys/fs/selinux/enforce", "0\n")
        with patch.object(extras, "ROOT", self.base, create=True):
            need_fw = self.collect(security={"policy": {"require_firewall": True}})
            self.assertEqual(need_fw, {"security": {"mac": "SELinux permissive"}})
            need_mac = self.collect(security={"policy": {"require_mac": True}})
            self.assertEqual(need_mac["security"]["bad"], 1)

    def test_exact_process_count_visible_names_only(self):
        self.host_file("proc/112/comm", "nginx\n")
        self.host_file("proc/244/comm", "nginx\n")
        self.host_file("proc/332/comm", "nginx-smoke\n")
        self.host_file("proc/self/comm", "nginx\n")
        checks = [{"id": "web", "kind": "process", "name": "nginx", "min": 2, "max": 2},
                  {"id": "cache", "kind": "process", "name": "redis"},
                  {"id": "web", "kind": "process", "name": "redis"}]
        with patch.object(extras, "ROOT", self.base):
            value = self.collect(checks=checks)
        self.assertEqual(value, {"checks": [
            {"id": "web", "kind": "process", "ok": 1, "state": "count=2"},
            {"id": "cache", "kind": "process", "ok": 0, "state": "count=0"}]})

    def test_loopback_dns_tcp_http_and_rejected_redirect(self):
        paths = []

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):
                paths.append(self.path)
                self.send_response(204 if self.path == "/ready" else 302)
                self.send_header("Location", "/never-follow")
                self.end_headers()

            def log_message(self, *args):
                pass

        with HTTPServer(("127.0.0.1", 0), Handler) as server:
            thread = threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.02})
            thread.start()
            target = {"host": "127.0.0.1", "port": server.server_port}
            try:
                rows = self.collect(checks=[
                    {"kind": "dns", "host": "localhost", "id": "resolver"},
                    {"kind": "tcp", "id": "socket", **target},
                    {"kind": "http", "id": "ready", "path": "/ready", **target},
                    {"kind": "http", "id": "redirect", **target}])["checks"]
            finally:
                server.shutdown()
                thread.join()
        self.assertCountEqual(paths, ["/ready", "/"])
        self.assertEqual([r["ok"] for r in rows], [1, 1, 1, 0])
        self.assertEqual([r["state"] for r in rows[2:]], ["HTTP 204", "HTTP 302"])
        self.assertTrue(all(r["ms"] >= 0 for r in rows))
        self.assertEqual(self.collect(checks=[{"kind": "tcp", "id": "closed", **target}])
                         ["checks"][0]["ok"], 0)

    def test_no_default_network_or_injected_targets(self):
        targets = [{"id": str(i), "kind": "http", "host": "127.0.0.1", **bad}
                   for i, bad in enumerate([{"host": "-bad"}, {"host": "user:password@host"},
                         {"host": "a\r\nb"}, {"path": "//other/"}, {"path": "/?token=x"},
                         {"port": -1}, {"path": "/\r\n"}, {"host": "host:80"},
                         {"kind": "ping", "host": "-I"}, {"kind": "shell", "cmd": "id"}])]
        with patch.object(socket, "getaddrinfo") as resolve, patch.object(subprocess, "run") as cmd:
            self.assertEqual(self.collect(), {})
            self.assertEqual(self.collect(checks=targets), {})
            cmd.assert_not_called()
            resolve.assert_not_called()

    @unittest.skipUnless(shutil.which("openssl"), "optional loopback TLS fixture")
    def test_tls_verifies_chain_and_exposes_days_only_if_trusted(self):
        # Ephemeral test-only key and certificate; no system trust store changes.
        cert, key = self.base / "cert.pem", self.base / "test.key"
        subprocess.run([shutil.which("openssl"), "req", "-x509", "-newkey", "rsa:2048",
                        "-nodes", "-days", "3", "-subj", "/CN=localhost", "-addext",
                        "subjectAltName=IP:127.0.0.1", "-keyout", key, "-out", cert],
                       check=True, capture_output=True, timeout=10)
        context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        context.load_cert_chain(cert, key)
        class Ready(BaseHTTPRequestHandler):
            def handle_one_request(self):
                # The certificate-only probe closes TLS without sending HTTP.
                try:
                    super().handle_one_request()
                except ConnectionResetError:
                    self.close_connection = True

            def do_GET(self):
                self.send_response(204)
                self.end_headers()

            def log_message(self, *args):
                pass

        with HTTPServer(("127.0.0.1", 0), Ready) as server:
            server.socket = context.wrap_socket(server.socket, server_side=True)
            thread = threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.02})
            thread.start()
            check = {"kind": "tls", "id": "tls", "host": "127.0.0.1", "port": server.server_port}
            try:
                untrusted = self.collect(checks=[check])["checks"][0]
                self.assertEqual(untrusted["ok"], 0)
                self.assertNotIn("days", untrusted)
                with patch.dict(os.environ, SSL_CERT_FILE=str(cert)):
                    https = dict(check, id="secure", kind="http", https=True)
                    trusted, web = self.collect(checks=[check, https])["checks"]
                self.assertEqual(web["state"], "HTTP 204")
                self.assertEqual(trusted["ok"], 1)
                self.assertIn(trusted["days"], (2, 3))
            finally:
                server.shutdown()
                thread.join()

    @unittest.skipUnless(Path("/usr/bin/ping").exists(), "optional iputils-ping")
    def test_real_ping_loopback(self):
        value = self.collect(checks=[{"id": "ping", "kind": "ping", "host": "127.0.0.1"}])
        self.assertIn("checks", value)
        row = value["checks"][0]
        self.assertEqual(row["ok"], 1)
        self.assertEqual(row["loss"], 0)
        self.assertGreaterEqual(row["ms"], 0)
        self.assertGreaterEqual(row["jitter"], 0)

    def test_slow_resolver_cannot_block_other_probes(self):
        gate = threading.Event()
        original = socket.getaddrinfo

        def resolve(host, *args, **kwargs):
            if host == "example.invalid":
                gate.wait(1.0)
                raise socket.gaierror()
            return original(host, *args, **kwargs)

        with patch.object(socket, "getaddrinfo", resolve), patch.object(extras, "CHECK_BUDGET", 0.1, create=True):
            start = time.monotonic()
            try:
                rows = self.collect(checks=[{"id": "slow", "kind": "dns", "host": "example.invalid"},
                                            {"id": "fast", "kind": "dns", "host": "localhost"}])["checks"]
            finally:
                gate.set()
            self.assertLess(time.monotonic() - start, 0.75)
        self.assertEqual([r["ok"] for r in rows], [0, 1])
        self.assertEqual(rows[0]["state"], "timeout")

    def test_invalid_config_does_not_break_parent_collector(self):
        for value in (None, False, [], "no", 3):
            with self.subTest(value=value):
                self.assertEqual(extras.collect({"extras": value}), {})
        self.assertEqual(self.collect(backups=[{}, True], checks=[{}, None], containers=True), {})

    def test_passive_ubuntu_counts_omit_unrecognized_or_stale_text(self):
        cache = self.host_file("var/lib/update-notifier/updates-available",
                               "\n5 updates can be applied immediately.\n"
                               "3 of these updates are standard security updates.\n")
        self.host_file("etc/debian_version", "12\n")
        with patch.object(extras, "ROOT", self.base):
            self.assertEqual(extras.collect({})["maintenance"],
                             {"updates": 5, "security": 3, "reboot": 0})
            os.utime(cache, (1, 1))
            self.assertEqual(extras.collect({})["maintenance"], {"reboot": 0})
            cache.write_text("7 extra updates: optional services", encoding="utf-8")
            self.assertEqual(extras.collect({})["maintenance"], {"reboot": 0})

    def test_timer_entry_is_not_a_command_dispatcher(self):
        with patch.object(extras, "_docker_snapshot") as snapshot:
            self.assertNotEqual(extras._main([]), 0)
            self.assertNotEqual(extras._main(["--docker-snapshot", "--host=bad"]), 0)
            snapshot.assert_not_called()
            self.assertEqual(extras._main(["--docker-snapshot"]), 0)
            snapshot.assert_called_once_with()

    def test_untrusted_files_and_missing_freshness_never_mark_backups_green(self):
        path = self.status("db.json", {"ok": 1})
        path.chmod(0o666)
        job = {"id": "db", "file": "db.json"}
        self.assertEqual(self.collect(backups=[job]), {})
        path.chmod(0o640)
        self.assertEqual(self.collect(backups=[dict(job, max_age=3600)]), {})
        self.assertEqual(self.collect(backups=[job]), {"backups": [{"id": "db", "ok": 1}]})

    def test_uid_zero_count_includes_leading_zeroes(self):
        self.host_file("etc/passwd", "root:x:0:0::/:/bin/sh\nother:x:000:42::/:/bin/sh\n")
        with patch.object(extras, "ROOT", self.base):
            value = self.collect(security={"policy": {"max_uid0": 1}})
        self.assertEqual(value, {"security": {"uid0": 2, "bad": 1}})