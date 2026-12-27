<div align="center">

<img src="assets/readme/hero.svg" width="100%" alt="Zaick Linux, a collector, templates and a plain-English dashboard for Linux hosts in Zabbix 8.0">

# Linux Zabbix Collector: Linux monitoring for Zabbix 8.0

**A small collector and six templates that turn Zabbix into a dashboard you can read in a second.**<br>
VMs, bare metal, Proxmox and NAS, with Homelab and Enterprise alert profiles.

<a href="https://github.com/Zaick99/linux-zabbix-collector/releases/latest"><img src="assets/readme/badge-release.svg" height="28" alt="Release 1.4.1"></a>
<a href="LICENSE"><img src="assets/readme/badge-license.svg" height="28" alt="AGPL-3.0 license"></a>
<a href="#download-the-template"><img src="assets/readme/badge-zabbix.svg" height="28" alt="Zabbix 8.0"></a>

<a href="#install"><img src="assets/readme/badge-install.svg" height="28" alt="Install"></a>
<a href="docs/guide.md"><img src="assets/readme/badge-guide.svg" height="28" alt="Guide"></a>
<a href="#download-the-template"><img src="assets/readme/badge-templates.svg" height="28" alt="Templates"></a>

<br>

<img src="assets/readme/card-alerts.svg" width="49%" alt="Says what broke: alert titles carry the detail, which unit failed, which disk, how full">
<img src="assets/readme/card-dashboard.svg" width="49%" alt="Readable in a second: plain-English cards that show used against total, coloured by severity">
<img src="assets/readme/card-disks.svg" width="49%" alt="Disks that talk: SMART health and temperature, ZFS, Btrfs, LVM, md RAID and Ceph">
<img src="assets/readme/card-profiles.svg" width="49%" alt="Homelab or Enterprise: Homelab waits for 100% for ten minutes, Enterprise speaks up at 90%">
<img src="assets/readme/card-privilege.svg" width="49%" alt="No root, no system.run: runs as zabbix with read-only checks, root only for SMART if you ask">
<img src="assets/readme/card-install.svg" width="49%" alt="One line to install: curl, sudo sh, done; the hash is checked and updates keep your settings">

<img src="assets/readme/pond.svg" width="100%" alt="">

## One page, the whole machine

<img src="assets/readme/dashboard.png" width="828" alt="The Overview page of a bare-metal host: machine status with the things to check, open alerts, CPU, RAM, temperature, uptime, VMs and containers, disk space, SMART and ZFS">

<sub><b>Bare metal</b>: two things to check, both spelled out, next to the alerts that opened for them.</sub>

<img src="assets/readme/pond.svg" width="100%" alt="">

</div>

## Install

**Zabbix Agent 2** must already be on the host. If you are already `root` (on Proxmox, say), drop `sudo`.

| Machine | Command |
|---|---|
| **VMs and containers** | `curl -fsSL https://github.com/Zaick99/linux-zabbix-collector/releases/latest/download/get.sh \| sudo sh` |
| **Physical hosts and Proxmox** | `curl -fsSL https://github.com/Zaick99/linux-zabbix-collector/releases/latest/download/get.sh \| sudo sh -s -- --with-hardware` |
| **NAS** | `curl -fsSL https://github.com/Zaick99/linux-zabbix-collector/releases/latest/download/get.sh \| sudo sh -s -- --with-hardware --nas` |

Two minutes later, check it with `--check` in place of the options. Run the same command again to **update**: the configuration stays. `--uninstall` removes it, `--purge` takes configuration and local data too.
[`get.sh`](get.sh) downloads the latest release, checks its SHA-256 hash and runs `install.sh`. `--with-hardware` adds a root timer for SMART, disk temperatures, LVM and Ceph; `--no-journal` keeps the collector away from the system logs.

## Download the template

| Machine | Homelab | Enterprise |
|---|---|---|
| **VMs and containers** | [`zaick-linux-homelab.yaml`](https://github.com/Zaick99/linux-zabbix-collector/releases/latest/download/zaick-linux-homelab.yaml) | [`zaick-linux.yaml`](https://github.com/Zaick99/linux-zabbix-collector/releases/latest/download/zaick-linux.yaml) |
| **Bare metal**, Proxmox | [`zaick-linux-baremetal-homelab.yaml`](https://github.com/Zaick99/linux-zabbix-collector/releases/latest/download/zaick-linux-baremetal-homelab.yaml) | [`zaick-linux-baremetal.yaml`](https://github.com/Zaick99/linux-zabbix-collector/releases/latest/download/zaick-linux-baremetal.yaml) |
| **NAS**, exports NFS folders | [`zaick-linux-nas-homelab.yaml`](https://github.com/Zaick99/linux-zabbix-collector/releases/latest/download/zaick-linux-nas-homelab.yaml) | [`zaick-linux-nas.yaml`](https://github.com/Zaick99/linux-zabbix-collector/releases/latest/download/zaick-linux-nas.yaml) |

In Zabbix open **Data collection → Templates → Import**. They land in *Services Custom* as **Linux by Zaick (…)**. Link **one** template per host.

## What it does

- **Status in plain English**: "RAM almost full (97%)", "2 system services are not working", with a health index and its reasons.
- **Alerts with the detail in the title**: `Network mount /mnt/nas: almost full · 95.2% used, 690 GB free`. One event per problem, open until it is really fixed.
- **Disks**: space, inodes, fill-up forecast, I/O and latency; on physical hosts SMART, temperature, ZFS, Btrfs, LVM, md RAID and Ceph.
- **Services and logs**: failed and stuck systemd units with the reason, critical journal events, failed logins counted per attempt.
- **Proxmox and NAS**: running VMs and containers, vzdump backups, NFS exports grouped by pool, full data disks ignored.
- **Extras when you want them**: Docker, backups from PBS, Borg or Restic, DNS, TCP, HTTP and TLS probes, updates and security policy.

Thresholds, macros and how each alert opens and closes are in the [guide](docs/guide.md).

## Questions

**Homelab or Enterprise?** Homelab alerts when CPU or RAM stay at 100% for more than ten minutes, Enterprise at 90% for about five.
Real faults, such as a failing disk, a read-only root or a failed service, alert the same way in both.

**Does it need root?** No. The collector runs as `zabbix`, reads `/proc`, `/sys` and `systemctl`, and needs no `system.run` or sudo.
Root is used only by the optional hardware timer, for SMART and Ceph.

**Does it replace Linux by Zabbix agent?** Yes: the templates start from it, with the same keys, so link one or the other, not both.
Moving from one Zaick template to another keeps the history: **Unlink**, not "Unlink and clear".

**Is it free?** Yes, under the AGPL v3, with no account and no telemetry. The collector talks only to the local Zabbix agent.

## Building

Python 3.9 or later; PyYAML to rebuild the templates.

```bash
python3 src/build.py
PYTHONPATH=agent python3 -m unittest discover -s tests
```

The cards are JavaScript in `src/cards/`, run by the Zabbix server: no plugins.

## License

[AGPL v3](LICENSE). The templates derive from Linux by Zabbix agent 8.0-3 by Zabbix SIA. No Zabbix binaries or credentials are included.
More: [services and logs](docs/ops.md), [hardware](docs/hardware.md), [extras](docs/extras.md), [lab test](docs/testing.md).

<div align="center">

<sub>Sample data in the picture: the real dashboard cards, run on a made-up bare-metal host.</sub>

<br><br>

<a href="https://github.com/Zaick99/linux-zabbix-collector"><img src="assets/readme/finale.svg" width="100%" alt="Take the duck home. If it caught a full disk before you did, leave it a star."></a>

</div>
