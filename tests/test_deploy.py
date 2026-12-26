import unittest, subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


class Deployment(unittest.TestCase):
    def test_no_privileged_agent(self):
        p = ROOT / "install.sh"
        self.assertTrue(p.exists())
        subprocess.run(["sh", "-n", str(p)], check=True)
        subprocess.run(["sh", "-n", str(ROOT / "uninstall.sh")], check=True)
        subprocess.run(["sh", "-n", str(ROOT / "get.sh")], check=True)
        for n in ("fast", "slow"):
            t = (ROOT / "agent" / ("zaick-" + n + ".service")).read_text()
            self.assertIn("User=zabbix", t)
            self.assertIn("NoNewPrivileges=yes", t)
            self.assertNotIn("sudo", t)
            self.assertIn("collector.py " + n, t)
            self.assertIn(
                "OnUnitActiveSec=",
                (ROOT / "agent" / ("zaick-" + n + ".timer")).read_text(),
            )


if __name__ == "__main__":
    unittest.main()