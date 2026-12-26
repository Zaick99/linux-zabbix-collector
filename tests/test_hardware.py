"""Offline fixtures for the optional hardware collector. No host tools or disks."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "agent"))
try:
    import hardware as hw
finally:
    sys.path.pop(0)


class HardwareTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.snapshot = self.root / "run/hardware.json"
        self.snapshot.parent.mkdir(mode=0o750)
        self.outputs = {}
        self.calls = []
        for p in (patch.object(hw, "_SYS", self.root / "sys"),
                  patch.object(hw, "_SNAPSHOT", self.snapshot),
                  patch.object(hw, "_ROOT_UID", os.geteuid()),
                  patch.object(hw, "_SCRUB_DIR", self.root / "scrub"),
                  patch.object(subprocess, "run", self.command)):
            p.start()
            self.addCleanup(p.stop)

    def command(self, args, **kwargs):
        self.assertNotIsInstance(args, str)
        self.assertFalse(kwargs.get("shell", False))
        self.assertTrue(0 < kwargs["timeout"] <= 5)
        self.assertEqual(kwargs["env"]["LC_ALL"], "C")
        self.assertEqual(kwargs["env"]["PATH"], "/usr/sbin:/usr/bin:/sbin:/bin")
        self.calls.append(args)
        name = Path(args[0]).name
        if name in ("zpool", "ceph"):
            name += " " + args[1]
        if name == "smartctl":
            name += " " + args[-1]
        if name not in self.outputs:
            raise FileNotFoundError(name)
        item = self.outputs[name]
        if isinstance(item, Exception):
            raise item
        rc, output = item if isinstance(item, tuple) else (0, item)
        return subprocess.CompletedProcess(args, rc, output)

    def files(self, directory, **files):
        for name, value in files.items():
            path = self.root / directory / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(str(value) + "\n", encoding="utf-8")

    def test_virtual_disks_are_skipped(self):
        self.files("sys/block/sda", **{"device/type": "0", "device/vendor": "QEMU    ", "device/model": "QEMU HARDDISK"})
        self.outputs["smartctl /dev/sda"] = json.dumps({"temperature": {"current": 0}})
        self.assertEqual(list(hw._smart(hw._Commands())), [])
        self.assertEqual(self.calls, [])

    def test_ceph_health_in_root_snapshot(self):
        conf = self.root / "ceph.conf"
        with patch.object(hw, "_CEPH_CONF", (conf,)):
            self.assertEqual(hw._ceph(hw._Commands()), [])
            conf.write_text("[global]\n")
            self.outputs["ceph health"] = json.dumps({"status": "HEALTH_WARN", "checks": {
                "POOL_NO_REDUNDANCY": {"summary": {"message": "1 pool(s) have no replicas configured"}}}})
            self.outputs["ceph df"] = json.dumps({"stats": {"total_bytes": 1000, "total_used_raw_bytes": 250}})
            row, = hw._ceph(hw._Commands())
            self.assertEqual((row["state"], row["ok"], row["errors"], row["pused"]), ("HEALTH_WARN", 1, 1, 25.0))
            self.assertIn("no replicas", row["detail"])
            self.outputs["ceph health"] = json.dumps({"status": "HEALTH_ERR", "checks": {}})
            self.assertEqual(hw._ceph(hw._Commands())[0]["ok"], 0)
            del self.outputs["ceph health"]
            row, = hw._ceph(hw._Commands())
            self.assertEqual(row["state"], "not responding")
            self.assertNotIn("ok", row)
        cached = hw._cached({"pools": [{"id": "ceph:cluster", "kind": "ceph", "state": "HEALTH_OK", "ok": 1}]}, "pools")
        self.assertEqual(cached["ceph:cluster"]["ok"], 1)

    def test_absence_is_not_a_zero_measurement(self):
        self.assertEqual(hw.collect({"smartctl": "run-me", "hardware": {"cmd": "run-me"}}),
                         {"smart": [], "gpu": [], "pools": [], "gpu_count": 0,
                          "gpu_models": "Nessuna GPU dedicata", "vram": 0})
        self.assertNotIn("run-me", repr(self.calls))

    def test_md_degraded_rebuild_and_idle(self):
        self.files("sys/block/md0/md", array_state="active", level="raid1", raid_disks=2,
                   degraded=1, sync_action="recover", sync_completed="123 / 1000",
                   sync_speed=512, mismatch_cnt=2)
        self.files("sys/block/md127/md", array_state="clean", degraded=0, sync_action="idle",
                   sync_completed="none", mismatch_cnt=0)
        self.files("sys/block/md1/md", array_state="inactive", sync_completed="1/0")
        result = {p["id"]: p for p in hw.collect({})["pools"]}
        p = result["md:md0"]
        self.assertEqual((p["kind"], p["ok"], p["progress"], p["errors"]), ("md", 0, 12.3, 2))
        for field in ("raid1", "recover", "degraded=1", "512"):
            self.assertIn(field, p["detail"])
        self.assertEqual(result["md:md127"]["ok"], 1)
        self.assertNotIn("progress", result["md:md127"])
        self.assertEqual(result["md:md1"]["ok"], 0)
        self.assertNotIn("progress", result["md:md1"])

    def test_nvidia_csv_and_partial_metrics(self):
        self.outputs["nvidia-smi"] = ('00000000:0A:00.0, "Quadro, demo", 47, 8, 4096, 1024\n'
                                     '00000000:0b:00.0, Tesla, [N/A], 0, 2048, 0\n'
                                     'not/an/id, bogus, 66, 0, 0, 0\n')
        data = hw.collect({})
        self.assertEqual(data["gpu_count"], 2)
        self.assertEqual(data["gpu"][0], dict(id="0000:0a:00.0", model="Quadro, demo", temp=47,
                                             util=8, vram=2**32, used=2**30, pused=25))
        self.assertNotIn("temp", data["gpu"][1])
        self.assertEqual(data["gpu"][1]["pused"], 0)
        self.assertIn("Tesla", data["gpu_models"])
        self.assertEqual(data["vram"], 6 * 2**30)

    def test_emulated_display_is_not_a_gpu(self):
        self.outputs["nvidia-smi"] = subprocess.TimeoutExpired("nvidia-smi", 1)
        for slot, vendor in (("00:02.0", "0x1234"), ("00:03.0", "0x1af4"), ("00:04.0", "0x1a03")):
            self.files("sys/bus/pci/devices/0000:" + slot, vendor=vendor, device="0x1111",
                       **{"class": "0x030000"})
        data = hw.collect({})
        self.assertEqual((data["gpu"], data["gpu_count"], data["vram"]), ([], 0, 0))

    def test_pci_fallback_and_amd_sysfs(self):
        self.outputs["nvidia-smi"] = subprocess.TimeoutExpired("nvidia-smi", 1)
        self.outputs["lspci"] = ('0000:01:00.0 "VGA compatible controller" "AMD" "Navi 21" -r01\n')
        dev = "sys/bus/pci/devices/0000:01:00.0"
        self.files(dev, vendor="0x1002", device="0x1234", gpu_busy_percent=12,
                   mem_info_vram_total=10000, mem_info_vram_used=1000, **{"class": "0x030000"})
        self.files(dev + "/hwmon/hwmon2", temp1_input=51750)
        self.files("sys/bus/pci/devices/0000:02:00.0", vendor="0x8086", device="0xbeef",
                   **{"class": "0x038000"})
        self.files("sys/bus/pci/devices/0000:03:00.0", **{"class": "0x040300"})
        data = hw.collect({})
        self.assertEqual(data["gpu_count"], 2)
        self.assertEqual(data["gpu"][0], dict(id="0000:01:00.0", model="AMD Navi 21", temp=51.75,
                                             util=12, vram=10000, used=1000, pused=10))
        self.assertIn("beef", data["gpu"][1]["model"])
        self.assertNotIn("vram", data)
        self.outputs["nvidia-smi"] = "00000000:02:00.0, Tesla, N/A, N/A, N/A, N/A\n"
        self.assertEqual(hw.collect({})["gpu"][1], {"id": "0000:02:00.0", "model": "Tesla"})

    def test_zfs_scan_and_pool_counters_not_child_totals(self):
        self.outputs["zpool list"] = "tank\tDEGRADED\t1024\t256\nbackup\tONLINE\t4096\t512\n"
        self.outputs["zpool status"] = """
  pool: tank
 state: DEGRADED
  scan: resilver in progress since Thu Oct 17 10:00:00 2024
        1000 scanned, 400 issued
        100 resilvered, 25.60% done, 00:01:02 to go
config:
        NAME STATE READ WRITE CKSUM
        tank DEGRADED 1 0 2
          mirror-0 DEGRADED 1 0 2
errors: No known data errors
  pool: backup
 state: ONLINE
  scan: scrub repaired 0B in 00:01:00 with 0 errors on Fri Oct 18
config:
        NAME STATE READ WRITE CKSUM
        backup ONLINE 0 0 0
errors: No known data errors
"""
        pools = {p["id"]: p for p in hw.collect({})["pools"]}
        p = pools["zfs:tank"]
        self.assertEqual((p["ok"], p["errors"], p["pused"], p["progress"]), (0, 3, 25, 25.6))
        self.assertIn("resilver", p["detail"])
        self.assertIn("00:01:02", p["detail"])
        self.assertEqual(pools["zfs:backup"]["ok"], 1)
        self.assertEqual(pools["zfs:backup"]["errors"], 0)
        self.assertIn("scrub", pools["zfs:backup"]["detail"])
        self.assertNotIn("progress", pools["zfs:backup"])

    def test_lvm_pools_only_and_health(self):
        rows = [dict(vg_name="vg", lv_name="data+1", lv_attr="twi-aotz--", segtype="thin-pool",
                     data_percent="81.21", metadata_percent="8.78", lv_health_status=""),
                dict(vg_name="vg", lv_name="root", segtype="thin", data_percent="20.0"),
                dict(vg_name="vg", lv_name="disk", segtype="raid5", lv_attr="rwi-aor-p-",
                     lv_health_status="partial", copy_percent="12.56", raid_sync_action="recover",
                     raid_mismatch_count="9"),
                dict(vg_name="vg", lv_name="disk", segtype="raid5", lv_attr="rwi-aor-p-",
                     lv_health_status="partial", copy_percent="12.56", raid_sync_action="recover",
                     raid_mismatch_count="9"),
                dict(vg_name="vg", lv_name="cache", segtype="cache-pool", lv_attr="Cwi---C---"),
                dict(vg_name="vg", lv_name="bad/a", segtype="thin-pool")]
        self.outputs["lvs"] = json.dumps({"report": [{"lv": rows}]})
        data = hw.collect({})
        self.assertEqual(len(data["pools"]), 3)
        pools = {p["id"]: p for p in data["pools"]}
        p = pools["lvm:vg:data+1"]
        self.assertEqual((p["ok"], p["pused"], p["metadata"]), (1, 81.21, 8.78))
        p = pools["lvm:vg:disk"]
        self.assertEqual((p["ok"], p["progress"], p["errors"]), (0, 12.56, 9))
        self.assertIn("recover", p["detail"])
        self.assertIn("partial", p["state"])
        self.assertEqual(pools["lvm:vg:cache"]["ok"], 0)
        self.assertNotIn("pused", pools["lvm:vg:cache"])
        for bad in ("{{", "[]", '{"report": [null, {"lv": 1}]}'):
            self.outputs["lvs"] = bad
            self.assertEqual(hw.collect({})["pools"], [])

    def test_btrfs_device_counters_allocation_and_scrub(self):
        uuid = "12683981-fb1b-474a-a22d-974fbe8f891e"
        fs = "sys/fs/btrfs/" + uuid
        self.files(fs, label="home")
        self.files(fs + "/devices/sda1", size=1000)
        self.files(fs + "/devinfo/1", missing=0, error_stats=(
            "write_errs 0\nread_errs 2\nflush_errs 0\ncorruption_errs 1\ngeneration_errs 0"))
        self.files(fs + "/allocation/data", disk_used=200000)
        self.files(fs + "/allocation/system", disk_used=4800)
        self.files(fs + "/allocation/metadata", disk_used=51200, bytes_used=25600, total_bytes=102400)
        self.files("scrub", **{"scrub.status." + uuid: f"scrub status:1\n{uuid}:1|finished:1|"
                               "canceled:0|uncorrectable_errors:2|corrected_errors:3"})
        p, = hw.collect({})["pools"]
        self.assertEqual(p["id"], "btrfs:" + uuid)
        self.assertEqual((p["pused"], p["metadata"], p["errors"], p["ok"]), (50, 25, 3, 0))
        self.assertIn("scrub", p["detail"])
        self.assertIn("uncorrectable_errors=2", p["detail"])
        self.assertIn("home", p["detail"])
        self.files(fs + "/devinfo/2", missing=1)
        p, = hw.collect({})["pools"]
        self.assertEqual(p["state"], "degraded")
        self.assertNotIn("pused", p)
        self.assertNotIn("errors", p)

    def test_trusted_cache_selects_known_metrics_and_unique_ids(self):
        self.snapshot.write_text(json.dumps({
            "smart": [dict(id="sda", kind="SSD", temp=-1, ok=0, hours=55, wear=115, command="no"),
                      dict(id="sda", kind="SSD", temp=-1, ok=0, hours=55, wear=115),
                      dict(id="sdb", kind="unknown", temp=float("nan"), hours=-2, model="disk", ok=1),
                      dict(id="hd à", ok=1), dict(id="a/b", ok=1), dict(id="sdc"), None],
            "pools": [dict(id="zfs:pool", kind="zfs", ok=1, state="ONLINE", pused=20),
                      dict(id="sn:broken", kind="zfs", ok=1, state="ONLINE"),
                      dict(id="zfs:foo", kind="md", ok=0)],
            "gpu": [dict(id="weird", model="nonexistent")] }))
        self.snapshot.chmod(0o640)
        data = hw.collect({})
        self.assertEqual(data["smart"], [dict(id="sda", kind="SSD", temp=-1, ok=0, hours=55, wear=115),
                                         dict(id="sdb", model="disk", ok=1)])
        self.assertEqual(data["pools"], [dict(id="zfs:pool", kind="zfs", ok=1, state="ONLINE", pused=20)])
        self.assertEqual(data["gpu_count"], 0)
        self.outputs["zpool list"] = "pool\tDEGRADED\t1024\t256\n"
        p, = hw.collect({})["pools"]
        self.assertEqual((p["ok"], p["pused"]), (0, 25))
        self.assertNotIn("smartctl", repr(self.calls))

    def test_refuse_untrusted_stale_or_invalid_snapshot(self):
        good = '{"smart":[{"id":"sda","ok":1}]}'
        self.snapshot.write_text(good)
        self.snapshot.chmod(0o666)
        self.assertEqual(hw.collect({})["smart"], [])
        self.snapshot.chmod(0o640)
        with patch.object(hw, "_ROOT_UID", os.geteuid() + 1):
            self.assertEqual(hw.collect({})["smart"], [])
        self.snapshot.parent.chmod(0o770)
        self.assertEqual(hw.collect({})["smart"], [])
        self.snapshot.parent.chmod(0o750)
        for when in (time.time() - 901, time.time() + 3600):
            os.utime(self.snapshot, (when, when))
            self.assertEqual(hw.collect({})["smart"], [])
        for bad in (b"\xff", b"{", b"[1]", b"[" * 2000, good.encode() + b" " * (2**20)):
            self.snapshot.write_bytes(bad)
            self.assertEqual(hw.collect({})["smart"], [])
        self.snapshot.write_text(good)
        target = self.snapshot.rename(self.root / "target")
        self.snapshot.symlink_to(target)
        self.assertEqual(hw.collect({})["smart"], [])
        self.snapshot.unlink()
        os.mkfifo(self.snapshot)
        self.assertEqual(hw.collect({})["smart"], [])

    def test_smart_snapshot_fixed_targets_and_ata(self):
        for dev in ("sda", "sdb", "sdc", "sr0", "sda1", "md1", "dm-0", "sda;bad", "loop7"):
            self.files("sys/block/" + dev, size=8192, **{"device/type": 0})
        self.files("sys/block/sr0", **{"device/type": 5})
        report = {"model_name": "SATA one", "rotation_rate": 7200,
                  "smart_status": {"passed": False}, "temperature": {"current": 36},
                  "power_on_time": {"hours": 15523}, "power_cycle_count": 212,
                  "ata_smart_attributes": {"table": [
                      {"id": attr, "raw": {"value": val}}
                      for attr, val in [(5, 2), (197, 8), (198, 9), (199, 10), (233, 12345)]]}}
        self.outputs["smartctl /dev/sda"] = (8, json.dumps(report))
        self.outputs["smartctl /dev/sdb"] = (2, '{"device":{"name":"/dev/sdb"}}')
        self.outputs["smartctl /dev/sdc"] = json.dumps({"rotation_rate": 0, "model_name": "SSD two",
            "smart_status": {"passed": True}, "ata_smart_attributes": {"table": [
            {"id": 233, "name": "Media_Wearout_Indicator", "value": 93, "raw": {"value": 42}}]}})
        hw._write_snapshot()
        commands = [args for args in self.calls if args[0] == "smartctl"]
        self.assertEqual([x[-1] for x in commands], ["/dev/sda", "/dev/sdb", "/dev/sdc"])
        self.assertTrue(all("-n" in x and "standby" in x for x in commands))
        self.assertEqual(self.snapshot.stat().st_mode & 0o777, 0o640)
        smart = hw.collect({})["smart"]
        self.assertEqual(smart, [dict(id="sda", model="SATA one", kind="HDD", ok=0, temp=36,
                                      hours=15523, powercycles=212, reallocated=2, pending=8,
                                      uncorrectable=9, crc=10),
                                 dict(id="sdc", kind="SSD", model="SSD two", ok=1, wear=7)])

    def test_smart_nvme_uses_controller_values_once(self):
        for name in ("nvme2n1", "nvme2n2", "nvme2n1p2", "nvme3n1"):
            self.files("sys/block/" + name, size=8192)
        report = {"model_name": "Test NVMe", "smart_status": {"passed": False},
                  "nvme_smart_health_information_log": {"temperature": 44, "percentage_used": 110,
                      "available_spare": 87, "power_on_hours": 1976, "power_cycles": 55,
                      "critical_warning": 2, "media_errors": 1, "unsafe_shutdowns": 6}}
        self.outputs["smartctl /dev/nvme2n1"] = (8, json.dumps(report))
        self.outputs["smartctl /dev/nvme3n1"] = subprocess.TimeoutExpired("smartctl", 5)
        hw._write_snapshot()
        smart, = hw.collect({})["smart"]
        self.assertEqual(smart, dict(id="nvme2n1", kind="NVMe", model="Test NVMe", temp=44, wear=110,
                                     spare=87, hours=1976, powercycles=55, critical=2, media_errors=1,
                                     unsafe=6, ok=0))
        self.assertNotIn("/dev/nvme2n2", repr(self.calls))
        self.assertNotIn("/dev/nvme2n1p2", repr(self.calls))

    def test_root_cli_restricts_arguments_and_keeps_old_on_failure(self):
        self.snapshot.write_text("previous")
        with self.assertRaises(SystemExit):
            hw._main(["--snapshot", "/dev/ignored"])
        with patch.object(os, "geteuid", return_value=hw._ROOT_UID + 1):
            with self.assertRaises(PermissionError):
                hw._main(["--snapshot"])
        self.assertEqual(self.calls, [])
        self.outputs["zpool list"] = "pool\tONLINE\t4096\t512\n"
        with patch.object(os, "replace", side_effect=OSError("test")):
            with self.assertRaises(OSError):
                hw._main(["--snapshot"])
        self.assertEqual(self.snapshot.read_text(), "previous")
        self.assertEqual(list(self.snapshot.parent.iterdir()), [self.snapshot])
        hw._main(["--snapshot"])
        self.outputs.clear()
        p, = hw.collect({})["pools"]
        self.assertEqual(p["id"], "zfs:pool")

    def test_smart_scsi_endurance_and_missing_health(self):
        self.files("sys/block/sda", **{"device/type": 0})
        self.outputs["smartctl /dev/sda"] = json.dumps({"rotation_rate": 0,
            "product": "SAS flash", "endurance_used": {"current_percent": 35}})
        hw._write_snapshot()
        disk, = hw.collect({})["smart"]
        self.assertEqual((disk["model"], disk["wear"]), ("SAS flash", 35))
        self.assertNotIn("ok", disk)

    def test_btrfs_scanned_but_unmounted_is_not_a_pool(self):
        fs = "sys/fs/btrfs/12683981-fb1b-474a-a22d-974fbe8f891e"
        self.files(fs + "/devices/sda2", size=8192)
        self.assertEqual(hw.collect({})["pools"], [])

    def test_bad_gpu_output_isolated_to_invalid_rows(self):
        self.outputs["nvidia-smi"] = ("x" * (2**18) + "\n"
                                     '00000000:0A:00.0, [N/A], [N/A], [N/A], [N/A], [N/A]\n')
        self.outputs["zpool list"] = "pool\tONLINE\t4096\t512\n"
        data = hw.collect({})
        self.assertEqual(data["gpu"], [{"id": "0000:0a:00.0"}])
        self.assertEqual(data["pools"][0]["id"], "zfs:pool")

    def test_deadline_optionally_stops_external_tools_not_sysfs(self):
        self.files("sys/block/md0/md", array_state="clean", degraded=0)
        with patch.object(time, "monotonic", side_effect=[1.0, 6.5, 6.6, 6.7, 6.8]):
            p, = hw.collect({})["pools"]
        self.assertEqual(self.calls, [])
        self.assertEqual((p["kind"], p["ok"]), ("md", 1))


if __name__ == "__main__":
    unittest.main()