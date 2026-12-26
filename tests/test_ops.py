"""Offline tests of the operational collector; no real services."""

import json
import os
from pathlib import Path
import subprocess
import tempfile
import time
import unittest
from unittest.mock import patch

from agent import ops


class OpsTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.proc = self.root / "proc"
        self.boot = self.proc / "sys/kernel/random/boot_id"
        self.boot.parent.mkdir(parents=True)
        self.boot.write_text("boot-1")
        self.now = 100
        old_tz = os.environ.get("TZ")
        os.environ["TZ"] = "UTC"
        time.tzset()
        self.addCleanup(lambda: (os.environ.pop("TZ") if old_tz is None else os.environ.update(TZ=old_tz), time.tzset()))
        self.calls = []
        self.output = {}
        for p in (patch.object(ops, "_PROC", self.proc),
                  patch.object(ops, "_CGROUP", self.root / "cgroup"),
                  patch.object(subprocess, "run", self.command),
                  patch("time.monotonic", side_effect=lambda: self.now),
                  patch("time.time", side_effect=lambda: 1700000000 + self.now)):
            p.start()
            self.addCleanup(p.stop)

    def command(self, args, **kwargs):
        self.assertNotIsInstance(args, str)
        self.assertFalse(kwargs.get("shell"))
        self.assertTrue(0 < kwargs["timeout"] <= 5)
        self.assertEqual(kwargs["env"]["LC_ALL"], "C")
        self.calls.append(args)
        name = Path(args[0]).name
        if name == "systemctl":
            name = "units" if "*.service" in args else "manager"
        if name not in self.output:
            raise FileNotFoundError(name)
        data = self.output[name]
        if isinstance(data, Exception):
            raise data
        return subprocess.CompletedProcess(args, 0, data)

    def collect(self, **opts):
        return ops.collect({"ops": {"state_dir": str(self.root), **opts}})

    def pid(self, n, state="S", name="test", rss=10, threads=2, start=1,
            user=0, kernel=0, io=None):
        directory = self.proc / str(n)
        directory.mkdir(exist_ok=True)
        fields = [state] + [0] * 10 + [user, kernel, 0, 0, 0, 0, threads, 0, start, 0, rss]
        text = f"{n} ({name}) " + " ".join(map(str, fields)) + "\n"
        (directory / "stat").write_text(text)
        (directory / "cmdline").write_text("private-argument")
        if io:
            (directory / "io").write_text(f"read_bytes: {io[0]}\nwrite_bytes: {io[1]}\n")

    def test_states_and_rankings_without_arguments(self):
        for n, state in enumerate("RDSISTtZSSSS", 1):
            self.pid(n, state, name=f"task{n}", rss=n)
        self.pid(13, name="a ) b\nc", threads=9, rss=13)
        (self.proc / "14").mkdir()
        p = self.collect()["process"]
        for key, value in dict(running=1, blocked=1, sleeping=8, stopped=2,
                               zombie=1, total=13, threads=33).items():
            self.assertEqual(p[key], value, key)
        self.assertNotIn("private-argument", repr(p))
        self.assertEqual(len(p["top_ram"].splitlines()), 10)
        self.assertIn("(13)", p["top_threads"].splitlines()[0])
        self.assertIn(str(13 * os.sysconf("SC_PAGE_SIZE")), p["top_ram"].splitlines()[0])
        self.assertIn("task12 (12)", p["top_ram"].splitlines()[1])
        self.assertNotIn("top_cpu", p)
        self.assertTrue(p["top_read"].startswith("N/A"))  # no data does not become "zero"

    def test_cpu_io_delta_pid_reuse_and_reboot(self):
        ticks = os.sysconf("SC_CLK_TCK")
        self.pid(7, name="worker", user=10, io=(100, 200))
        self.pid(8, start=2, io=(0, 0))
        self.collect()
        self.now += 10
        self.pid(7, name="worker", user=10 + ticks, kernel=ticks, io=(200, 201))
        self.pid(8, start=3, user=50000, io=(50000, 50000))
        p = self.collect()["process"]
        self.assertEqual(p["top_cpu"], "worker (7) 20.0%")
        self.assertEqual(p["top_read"], "worker (7) 10 B/s")
        self.assertEqual(p["top_write"], "worker (7) 0 B/s")
        state = self.root / "ops.json"
        self.assertEqual(state.stat().st_mode & 0o777, 0o600)
        self.assertNotIn("worker", state.read_text())
        self.boot.write_text("boot-2")
        self.now += 1
        self.assertNotIn("top_cpu", self.collect()["process"])
        state.write_text("{")
        self.now += 1
        self.assertNotIn("top_read", self.collect()["process"])

    def test_io_per_service_without_root(self):
        cg = self.root / "cgroup"
        unit = cg / "system.slice/qbittorrent-nox.service"
        unit.mkdir(parents=True)
        (unit / "io.stat").write_text("8:0 rbytes=1000 wbytes=0 rios=1 wios=0\n")
        self.pid(7, name="qbittorrent-nox")  # /proc/7/io not readable
        self.collect()
        self.now += 10
        (unit / "io.stat").write_text("8:0 rbytes=1000 wbytes=0\n8:16 rbytes=20480 wbytes=2097152\n")
        p = self.collect()["process"]
        self.assertEqual(p["top_read"], "service qbittorrent-nox 2.0 KB/s")
        self.assertEqual(p["top_write"], "service qbittorrent-nox 204.8 KB/s")
        (unit / "io.stat").unlink()
        self.now += 10
        p = self.collect()["process"]
        self.assertTrue(p["top_read"].startswith("N/A"), p["top_read"])

    def test_systemd_discovery_filters_and_critical(self):
        def unit(name, active, sub, kind="simple"):
            return f"Id={name}\nActiveState={active}\nSubState={sub}\nType={kind}"

        self.output["manager"] = "SystemState=degraded\nNFailedUnits=3\n"
        self.output["units"] = "\n\n".join([
            unit("sshd@1.service", "active", "running") +
            "\nNRestarts=2\nMemoryCurrent=4096\nUnitFileState=enabled\nCPUUsageNSec=2000",
            unit("wait.service", "activating", "start"),
            unit("slow.service", "deactivating", "stop"),
            unit("bad.service", "failed", "failed") +
            "\nMemoryCurrent=18446744073709551615\nCPUUsageNSec=[not set]",
            unit("db.service", "inactive", "dead"),
            unit("old.service", "inactive", "dead"),
            unit("once.service", "active", "exited", "oneshot"),
            unit("run.scope", "active", "running"),
            unit("daily.timer", "active", "waiting"),
            unit("lost.timer", "failed", "failed"),
            unit("mnt-backup.mount", "failed", "failed"),
            unit("inject,].service", "active", "running"),
        ])
        critical = ["sshd@1.service", "wait.service", "db.service", "missing.service",
                    "bad.service", "db.service", "--version", "x,].service", None]
        result = self.collect(critical_services=critical, command="arbitrary")
        self.assertEqual(result["systemd"], {"state": "degraded", "failed": 3, "down": 4})
        units = {u["id"]: u for u in result["services"]}
        self.assertEqual(set(units), {"sshd@1.service", "wait.service", "slow.service",
                                      "db.service", "missing.service", "bad.service",
                                      "lost.timer", "mnt-backup.mount"})
        self.assertEqual(units["sshd@1.service"], dict(id="sshd@1.service", active="active",
                         sub="running", critical=1, enabled="enabled", restarts=2,
                         ram=4096, failed=0, down=0, stuck=0))
        self.assertEqual(units["missing.service"]["active"], "not-found")
        self.assertEqual(units["missing.service"]["down"], 1)
        self.assertEqual(units["wait.service"]["stuck"], 1)
        self.assertEqual(units["slow.service"]["stuck"], 1)
        self.assertNotIn("ram", units["bad.service"])
        self.assertEqual(units["lost.timer"]["failed"], 1)
        self.assertEqual(units["mnt-backup.mount"]["down"], 0)
        self.assertNotIn("arbitrary", repr(self.calls))
        self.assertNotIn("missing.service", repr(self.calls))
        self.assertNotIn("--version", repr(self.calls))

    def test_systemd_delta_and_counter_reset(self):
        def sample(restarts, cpu):
            self.output["units"] = ("Id=db.service\nActiveState=active\nSubState=running\n"
                                    f"NRestarts={restarts}\nCPUUsageNSec={cpu}")
            self.now += 10
            return self.collect()

        sample(2, 1_000_000_000)
        data = sample(6, 2_500_000_000)
        self.assertEqual(data["systemd"]["restarts"], 4)
        self.assertEqual(data["services"][0]["cpu"], 15.0)
        data = sample(1, 100)
        self.assertNotIn("cpu", data["services"][0])
        self.assertNotIn("restarts", data["systemd"])
        self.boot.write_text("boot-2")
        self.assertNotIn("restarts", sample(10, 1000)["systemd"])

    def entry(self, n, message, priority=6, transport="syslog", age=0):
        return json.dumps({"__CURSOR": f"s=abcd;i={n}",
                           "__REALTIME_TIMESTAMP": str((1700000000 + self.now - age) * 10**6),
                           "MESSAGE": message, "PRIORITY": str(priority), "_TRANSPORT": transport})

    def sshd(self, n, message, pid=4242, ident="sshd", priority=6, age=0):
        row = json.loads(self.entry(n, message, priority, age=age))
        row.update(SYSLOG_IDENTIFIER=ident, _PID=str(pid))
        return json.dumps(row)

    def test_failed_logins_counted_per_attempt_and_window(self):
        # Real OpenSSH 9/10 lines on Debian: 2 attempts = 8 lines.
        rows = [
            self.sshd(1, "pam_unix(sshd:auth): authentication failure; logname= uid=0 euid=0 tty=ssh ruser= rhost=192.0.2.9  user=root", priority=5),
            self.sshd(2, "Failed password for root from 192.0.2.9 port 55224 ssh2"),
            self.sshd(3, "Connection closed by authenticating user root 192.0.2.9 port 55224 [preauth]"),
            self.sshd(4, "Invalid user admin from 192.0.2.7 port 47370", pid=4243),
            self.sshd(5, "pam_unix(sshd:auth): check pass; user unknown", pid=4243, priority=5),
            self.sshd(6, "pam_unix(sshd:auth): authentication failure; logname= uid=0 euid=0 tty=ssh ruser= rhost=192.0.2.7", pid=4243, priority=5),
            self.sshd(7, "Failed password for invalid user admin from 192.0.2.7 port 47370 ssh2", pid=4243),
            self.sshd(8, "Connection closed by invalid user admin 192.0.2.7 port 47370 [preauth]", pid=4243),
        ]
        self.output["journalctl"] = "\n".join(rows)
        a = self.collect()["access"]
        self.assertEqual((a["ok"], a["recent"], a["hour"], a["day"]), (1, 2, 2, 2))
        self.assertIn("user admin from 192.0.2.7 · SSH", a["last"])
        self.assertIn("192.0.2.9 (SSH) ×1: root", a["top"])
        # Next cycle: the second wrong password in the same connection counts, the duplicate PAM line does not.
        self.now += 60
        self.output["journalctl"] = "\n".join([rows[-1],
            self.sshd(9, "pam_unix(sshd:auth): authentication failure; logname= uid=0 euid=0 tty=ssh ruser= rhost=192.0.2.9  user=root", priority=5),
            self.sshd(10, "Failed password for root from 192.0.2.9 port 55224 ssh2")])
        a = self.collect()["access"]
        self.assertEqual((a["recent"], a["day"]), (3, 3))
        # Scanner without password, Proxmox web, console, su and sudo (3 wrong passwords).
        self.now += 60
        self.output["journalctl"] = "\n".join([
            self.sshd(10, "Failed password for root from 192.0.2.9 port 55224 ssh2"),
            self.sshd(11, "Invalid user oracle from 203.0.113.5 port 4000", pid=5000),
            self.sshd(12, "authentication failure; rhost=::ffff:203.0.113.20 user=root@pam msg=Authentication failure", pid=900, ident="pvedaemon", priority=3),
            self.sshd(13, "pam_unix(login:auth): authentication failure; logname=LOGIN uid=0 euid=0 tty=/dev/tty1 ruser= rhost=  user=root", pid=901, ident="login", priority=5),
            self.sshd(14, "FAILED LOGIN (1) on '/dev/tty1' FOR 'root', Authentication failure", pid=901, ident="login", priority=5),
            self.sshd(15, "pam_unix(su:auth): authentication failure; logname=alice uid=1000 euid=0 tty=/dev/pts/0 ruser=alice rhost=  user=root", pid=902, ident="su", priority=5),
            self.sshd(16, "FAILED SU (to root) alice on pts/0", pid=902, ident="su", priority=5),
            self.sshd(17, "pam_unix(sudo:auth): authentication failure; logname=alice uid=1000 euid=0 tty=/dev/pts/0 ruser=alice rhost=  user=alice", pid=903, ident="sudo", priority=5),
            self.sshd(18, "alice : 3 incorrect password attempts ; TTY=pts/0 ; PWD=/home/alice ; USER=root ; COMMAND=/bin/ls", pid=903, ident="sudo", priority=5),
            self.sshd(19, "Accepted publickey for root from 192.0.2.2 port 1 ssh2", pid=904),
        ])
        a = self.collect()["access"]
        self.assertEqual(a["recent"], 3 + 1 + 1 + 1 + 1 + 3)
        self.assertIn("203.0.113.20 (Proxmox web) ×1: root@pam", a["top"])
        self.assertIn("192.0.2.9 (SSH) ×2: root", a["top"])
        self.assertIn("local (sudo) ×3: alice", a["top"])
        self.assertIn("local (su) ×1: alice>root", a["top"])
        # The windows roll: after 10 minutes the 5-minute one is empty, the hour and the day are not.
        self.now += 600
        self.output["journalctl"] = self.sshd(19, "Accepted publickey for root from 192.0.2.2 port 1 ssh2", pid=904)
        a = self.collect()["access"]
        self.assertEqual((a["recent"], a["hour"], a["day"]), (0, 10, 10))
        self.now += 7200
        a = self.collect()["access"]
        self.assertEqual((a["recent"], a["hour"], a["day"]), (0, 0, 10))
        self.now += 86400
        a = self.collect()["access"]
        self.assertEqual(a["day"], 0)
        self.assertEqual(a["last"], "no failed attempts in the last 24 hours")

    def test_failed_logins_scanner_grouped_by_source(self):
        self.output["journalctl"] = "\n".join(
            self.sshd(n, f"Invalid user u{n} from 203.0.113.5 port {4000 + n}", pid=6000 + n) for n in range(1, 8))
        a = self.collect()["access"]
        self.assertEqual(a["recent"], 7)
        self.assertEqual(a["top"], "203.0.113.5 (SSH) ×7: u7, u6, u5 and 4 more")

    def test_failed_logins_without_details_and_without_journal(self):
        self.output["journalctl"] = self.sshd(1, "Failed password for bob from 198.51.100.3 port 1 ssh2")
        a = self.collect(journal_messages=False)["access"]
        self.assertEqual(a["day"], 1)
        self.assertNotIn("bob", repr(a) + (self.root / "ops.json").read_text())
        self.assertNotIn("top", a)
        self.output["journalctl"] = subprocess.TimeoutExpired("journalctl", 4)
        self.assertEqual(self.collect()["access"]["ok"], 0)

    def test_journal_position_privacy_and_empty_cycle(self):
        old = self.entry(1, "Out of memory", age=180)
        event = self.entry(2, "Failed password for bob from 198.51.100.3", 3)
        info = self.entry(3, "Semplice avviso")
        self.output["journalctl"] = "\n".join([old, event, info])
        data = self.collect(journal_messages=False)["journal"]
        self.assertEqual(data["ok"], 1)
        self.assertEqual(data["total"], 2)
        self.assertEqual(data["auth"], 1)
        self.assertEqual(data["oom"], 0)
        self.assertEqual(data["lines"], "11-14 22:15:00 · Login")
        self.assertNotIn("bob", repr(data) + (self.root / "ops.json").read_text())
        self.assertNotIn("password", repr(data))
        self.output["journalctl"] = info
        self.now += 60
        empty = self.collect(journal_messages=False)["journal"]
        self.assertEqual(empty["ok"], 1)
        self.assertEqual(empty["total"], 0)
        self.assertNotIn("lines", empty)
        args = self.calls[-1]
        self.assertIn("--cursor=s=abcd;i=3", args)
        self.assertIn("--system", args)
        self.assertTrue(any(s.startswith("--lines=") for s in args))
        self.assertNotIn("--all", args)

    def test_categories_severity_and_allowed_excerpts(self):
        rows = [self.entry(1, "Out of memory: Killed process 123", 2, "kernel"),
                self.entry(2, "anomalia", 4, "kernel"),
                self.entry(3, "Buffer I/O error on dev sda", 3, "kernel"),
                self.entry(4, "authentication failure; user=alice secret=123"),
                self.entry(5, "Failed to start myunit.service"),
                self.entry(6, "Link is Down password:xyz"),
                self.entry(7, "segfault at 0 ip xyz"),
                self.entry(8, "mce: [Hardware Error]: XYZ"),
                self.entry(9, "alert xyz", 1), self.entry(10, None, 6),
                self.entry(11, "BUG: soft lockup - CPU#1 stuck", 3, "kernel")]
        self.output["journalctl"] = "\n".join(rows)
        j = self.collect(journal_messages=False)["journal"]
        for k in ("oom", "kernel", "storage", "auth", "service", "network", "crash", "hardware", "warning"):
            self.assertEqual(j[k], 1, k)
        self.assertEqual(j["critical"], 2)
        self.assertEqual(j["total"], 11)
        self.assertIn("hardware", j["summary"])
        self.assertEqual(len(j["lines"].splitlines()), 10)
        self.assertIn("Kernel warning", j["lines"])
        self.assertIn("Critical", j["lines"])
        for private in ("xyz", "alice", "123", "secret", "password", "myunit.service", "sda"):
            self.assertNotIn(private, repr(j).lower())

    def test_generic_service_errors(self):
        self.output["journalctl"] = "\n".join([
            self.entry(1, "pvestatd: storage 'nas' is not online", 3),
            self.entry(2, "info qualsiasi", 6),
            self.entry(3, "avviso applicazione", 4)])
        j = self.collect()["journal"]
        self.assertEqual(j["error"], 1)
        self.assertIn("Error · pvestatd: storage 'nas' is not online", j["lines"])
        self.assertNotIn("avviso applicazione", j["lines"])
        self.assertIn("error 1", j["summary"])

    def test_readable_messages_without_secrets(self):
        secret = "A" * 40
        pw, tk = "pass" + "word", "tok" + "en"
        self.output["journalctl"] = self.entry(
            1, "authentication failure; user=alice " + pw + "=hun" + "ter2 " + tk + ": abc " + secret, 3)
        lines = self.collect()["journal"]["lines"]
        self.assertIn("authentication failure; user=alice", lines)
        self.assertIn(pw + "=" + "***", lines)
        self.assertIn(tk + "=" + "***", lines)
        self.assertNotIn("hun" + "ter2", lines)
        self.assertNotIn(secret, lines)

    def test_journal_limits_unexpected_data_and_duplicates(self):
        rows = ["not JSON", "[]", json.dumps({"__CURSOR": "a", "PRIORITY": "2",
                    "__REALTIME_TIMESTAMP": "9" * 25})]
        event = self.entry(1, "segfault " + "secret" * 1000, 3)
        rows += [event, event] + [self.entry(i, "Out of memory") for i in range(2, 602)]
        self.output["journalctl"] = "\n".join(rows)
        journal = self.collect(journal_messages=False)["journal"]
        self.assertEqual(journal["total"], 500)
        self.assertEqual(journal["crash"], 1)
        self.assertEqual(journal["oom"], 499)
        self.assertEqual(len(journal["lines"].splitlines()), 20)
        # Messages off: only time and category, never the message text.
        self.assertTrue(all(line.count(" · ") == 1 for line in journal["lines"].splitlines()))
        self.assertNotIn("secret", journal["lines"])
        self.assertIn("limit", journal["summary"])
        self.assertLessEqual(len(journal["lines"].encode()), 2048)
        self.assertEqual(json.loads((self.root / "ops.json").read_text())["cursor"], "s=abcd;i=500")

    def test_timeout_and_unwritable_state_do_not_republish_events(self):
        self.pid(9)
        self.output["units"] = subprocess.TimeoutExpired("systemctl", 4)
        self.output["journalctl"] = self.entry(1, "Failed password")
        data = self.collect(critical_services=["db.service"])
        self.assertEqual(data["services"], [])
        self.assertNotIn("down", data["systemd"])
        self.output["journalctl"] = subprocess.TimeoutExpired("journalctl", 4)
        self.assertEqual(self.collect()["journal"]["ok"], 0)
        self.output["journalctl"] = self.entry(2, "Failed password")
        with patch.object(os, "replace", side_effect=PermissionError):
            unavailable = self.collect()
        self.assertIn("--cursor=s=abcd;i=1", self.calls[-1])
        self.assertEqual(unavailable["journal"]["ok"], 0)
        self.assertNotIn("lines", unavailable["journal"])
        self.assertNotIn("total", unavailable["journal"])
        self.assertEqual(unavailable["process"]["total"], 1)
        self.assertEqual(set(x.name for x in self.root.iterdir()), {"proc", "ops.json"})
        self.assertEqual(self.collect()["journal"]["auth"], 1)

    def test_optional_syslog_rotation_partial_line_and_back_to_journal(self):
        log = self.root / "syslog"
        log.write_text("old segfault event\n")
        with patch.object(ops, "_LOGS", [log]):
            self.assertEqual(self.collect()["journal"]["ok"], 0)
            self.assertEqual(self.collect(syslog_fallback=True)["journal"]["total"], 0)
            with log.open("a") as f:
                f.write("2023-11-14T22:14:00+00:00 host sshd: Failed password for alice\n")
                f.write("Out of memory")
            journal = self.collect(syslog_fallback=True)["journal"]
            self.assertIn("syslog", journal["summary"])
            self.assertTrue(journal["lines"].startswith("11-14 22:14:00 · Login · "))
            self.assertEqual(journal["total"], 1)
            with log.open("a") as f:
                f.write("\n")
            self.assertEqual(self.collect(syslog_fallback=True)["journal"]["oom"], 1)
            log.rename(self.root / "syslog.1")
            log.write_text("kernel: I/O error\n")
            self.assertEqual(self.collect(syslog_fallback=True)["journal"]["storage"], 1)
            self.now += 30
            self.output["journalctl"] = "\n".join([self.entry(1, "I/O error", age=40),
                                                   self.entry(2, "segfault")])
            journal = self.collect(syslog_fallback=True)["journal"]
            self.assertEqual(journal["total"], 1)
            self.assertEqual(journal["crash"], 1)

    def test_empty_discovery_is_not_a_failed_command(self):
        self.output["manager"] = "SystemState=running\nNFailedUnits=0\n"
        self.output["units"] = ""
        data = self.collect(critical_services=["db.service"])
        self.assertEqual(data["systemd"]["down"], 1)
        self.output["units"] = "answer that cannot be parsed"
        self.assertNotIn("down", self.collect(critical_services=["db.service"])["systemd"])

    def test_invalid_state_path_does_not_block_instant_measurements(self):
        self.pid(42)
        self.output["journalctl"] = self.entry(1, "segfault")
        for path in (None, 42, "\x00", "percorso/relativo"):
            with self.subTest(path=path):
                d = self.collect(state_dir=path)
                self.assertEqual(d["process"]["total"], 1)
                self.assertEqual(d["journal"]["ok"], 0)
                self.assertNotIn("lines", d["journal"])

    def test_state_does_not_follow_symlinks(self):
        target = self.root / "altro.json"
        target.write_text(json.dumps({"cursor": "esterno"}))
        state = self.root / "ops.json"
        state.symlink_to(target)
        self.output["journalctl"] = self.entry(1, "segfault")
        self.collect()
        self.assertNotIn("esterno", repr(self.calls))
        self.assertFalse(state.is_symlink())
        self.assertEqual(json.loads(target.read_text()), {"cursor": "esterno"})


class Reasons(unittest.TestCase):
    def test_failed_unit_reason(self):
        import ops

        self.assertEqual(ops._why({"Result": "exit-code", "ExecMainStatus": "203"}), "exited with error 203")
        self.assertEqual(ops._why({"Result": "exit-code"}), "command failed")
        self.assertEqual(ops._why({"Result": "oom-kill"}), "killed for running out of memory")
        self.assertEqual(ops._why({}), "failed")
