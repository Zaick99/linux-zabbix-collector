<p align="center">
  <img src="assets/zaick-linux.svg" alt="Zaick Linux icon: a Z and a status light" width="88" height="88">
</p>

<h1 align="center">Linux Zabbix Collector</h1>

<p align="center">
  A collector for Linux hosts and templates for Zabbix 8.0. The <b>Homelab</b> and <b>Enterprise</b> profiles share the same dashboard but use different alert thresholds.
</p>

## Quick install of the collector

**Zabbix Agent 2** must already be installed on the Linux host. If you are already `root` (e.g. on Proxmox), drop `sudo`.

**VMs and containers**

```sh
curl -fsSL https://github.com/Zaick99/linux-zabbix-collector/releases/latest/download/get.sh | sudo sh
```

**Physical hosts and Proxmox** (adds SMART, disk temperatures, LVM and Ceph)

```sh
curl -fsSL https://github.com/Zaick99/linux-zabbix-collector/releases/latest/download/get.sh | sudo sh -s -- --with-hardware
```

**NAS** (the exported folders count, not full data disks)

```sh
curl -fsSL https://github.com/Zaick99/linux-zabbix-collector/releases/latest/download/get.sh | sudo sh -s -- --with-hardware --nas
```

After two minutes, **check that it works**:

```sh
curl -fsSL https://github.com/Zaick99/linux-zabbix-collector/releases/latest/download/get.sh | sudo sh -s -- --check
```

To **update**, run the install command again: the configuration is kept. To **remove** it, use `--uninstall` instead of `--check`, or `--purge` to also delete configuration and local data.

The [`get.sh`](get.sh) script downloads the package of the latest release, checks its SHA-256 hash and runs `install.sh`. The collector can read the system logs (`systemd-journal` group): to deny that, add `--no-journal`. With `--with-hardware` it turns on a timer that runs as root and, on Debian/Ubuntu/Proxmox, installs `smartmontools` if missing, leaving its `smartd` service off.

### Download the YAML template

Pick the row by machine and the column by profile.

| Machine | Homelab | Enterprise |
|---|---|---|
| **VMs and containers** | [`zaick-linux-homelab.yaml`](https://github.com/Zaick99/linux-zabbix-collector/releases/latest/download/zaick-linux-homelab.yaml) | [`zaick-linux.yaml`](https://github.com/Zaick99/linux-zabbix-collector/releases/latest/download/zaick-linux.yaml) |
| **Bare metal** (physical servers, Proxmox) | [`zaick-linux-baremetal-homelab.yaml`](https://github.com/Zaick99/linux-zabbix-collector/releases/latest/download/zaick-linux-baremetal-homelab.yaml) | [`zaick-linux-baremetal.yaml`](https://github.com/Zaick99/linux-zabbix-collector/releases/latest/download/zaick-linux-baremetal.yaml) |
| **NAS** (exports NFS folders) | [`zaick-linux-nas-homelab.yaml`](https://github.com/Zaick99/linux-zabbix-collector/releases/latest/download/zaick-linux-nas-homelab.yaml) | [`zaick-linux-nas.yaml`](https://github.com/Zaick99/linux-zabbix-collector/releases/latest/download/zaick-linux-nas.yaml) |

**Homelab** alerts when CPU and RAM stay at 100% for more than 10 minutes; **Enterprise** already at 90% for about 5 minutes.

In Zabbix open **Data collection → Templates → Import** and pick the downloaded file.

In Zabbix 8.0 you find them in the *Services Custom* group, for example as **Linux by Zaick (HOMELAB · VM)**. Link only one template to each host. The original copy in `src/` is for the generator: do not import it.

## Choosing and installing

1. On the Linux host, set up **Zabbix Agent 2 8.0** in passive mode with only the authorized servers/proxies, preferably with TLS. Check that the service runs as `zabbix` and can read `/var/lib/zaick-linux/{fast,slow}.json`. The package opens no ports, creates no users, does not set `Server=` and does not change credentials or network rules.
2. Use the [quick install](#quick-install-of-the-collector) or, to do it by hand, download and extract [`linux-zabbix-collector.tar.gz`](https://github.com/Zaick99/linux-zabbix-collector/releases/latest/download/linux-zabbix-collector.tar.gz). You need systemd, Python ≥3.9 in `/usr/bin/python3`, plus `iproute2` and `util-linux` for the advanced fields. From the extracted folder, after reading the script:

   ```sh
   sudo sh install.sh --with-journal              # VMs and containers
   sudo sh install.sh --with-journal --with-hardware   # physical hosts (Proxmox): SMART, LVM, Ceph
   sudoedit /etc/zaick-linux/config.json
   sudo systemctl start zaick-slow.service zaick-fast.service
   sudo sh check.sh
   ```

   `--with-journal` gives the supplementary `systemd-journal` group **only to the fast collection service**. Weigh log access before turning it on. To deny it, leave out the flag, remove `journal` from `required` if you do not consider it mandatory, and check the existing permissions. If you had already turned it on, also remove `/etc/systemd/system/zaick-fast.service.d/journal.conf` and run `systemctl daemon-reload`. The first cycle has no CPU comparison with a previous cycle: try again after two minutes. On errors: `journalctl -u zaick-fast.service -u zaick-slow.service -n 40 --no-pager`.
3. In Zabbix → **Data collection → Templates → Import**, upload the [template for the machine](#download-the-yaml-template). You can import them all, but **link only one to each host**, through its agent interface. Do not stack the original Linux template or other templates with the same keys. For a migration, save the data first and try it on a test host: unlinking and clearing inherited entities can lose history.
4. Open **Monitoring → Hosts → Dashboards → Zaick Linux**. On the "Services, logs and security" page, the Monitoring panel tells you whether the collector is running. Filesystem discovery runs every 15 minutes; rates and dependent rules need several samples. A 48-hour window does not create data backwards in time. Triggers create events: email/Telegram actions are up to the server.

### Hardware module: what changes

On a physical host `--with-hardware` turns on a timer that runs as root. If `smartctl` is missing and the system uses APT, the script installs `smartmontools` and turns off the freshly installed `smartd` daemon. The Zaick timer reads the SMART state: it does not replace the notifications or self-tests of `smartd`. To keep those too, configure the daemon and turn it back on with `sudo systemctl enable --now smartmontools.service`.

## VMs, bare metal and NAS

| | VMs and containers | Bare metal | NAS |
|---|---|---|---|
| **Full local disks** | Alert | Alert | **No alert on data disks**; still on `/`, `/boot`, `/var`, `/usr`, `/tmp`, `/opt` |
| **Network mount (NFS, CIFS) almost full** | Critical: Homelab 95%, Enterprise 90% | Same as VMs | Same as VMs, if the NAS mounts any |
| **Folders exported over NFS** | – | – | Early warning (90% / 80%), critical (95% / 90%), fill-up forecast and missing folder |
| **SMART on the first page** | No: it is read on the physical host | Yes | Yes |
| **CPU temperature** | Off: the physical host measures it | Yes, with alert | Yes, with alert |

On the NAS the collector reads the folders from `/var/lib/nfs/etab` or `/etc/exports`. Folders on the same disk or pool (e.g. mergerfs) fill up together: they raise **a single alert** that lists them. Early warning and forecast come only from the NAS; machines that mount the folder only raise the critical alert.

Install the collector on the NAS with `--nas`: it adds `"role": "nas"` to `/etc/zaick-linux/config.json`, so the health index ignores full data disks too. To follow folders not exported over NFS (e.g. Samba), list them in `"shares": ["/srv/data"]`.

**Moving from one template to another:** import the new one, then on the host choose **Unlink** (not "Unlink and clear") for the old one and link the new one: the keys are the same. The VM templates keep the technical names of the earlier `zaick-linux` and `zaick-linux-homelab`: reimporting them updates them in place. If you had customized `{$VFS.FS.PUSED.MAX.CRIT}` for a network mount, it now uses `{$ZAICK.NFS.PUSED.MAX}`.

## Alerts with the details in the title

The title tells you straight away what happened, for example:

- `Systemd: failed units: snmpd.service (exited with error 1)`
- `SMART sdc: pending sectors · MODEL · sectors: 8 pending, 24 reallocated`
- `Network mount /mnt/nas: almost full · 95.2% used, 690 GB free`

The title captures the moment the alert opens. The reason a service failed and the names of blocked processes need collector 1.4.0 or later; the rest also works with older ones.

## Behaviour and default thresholds

| Check | Enterprise | Homelab |
|---|---|---|
| CPU and RAM | ≥90% for about 5 min | 100% for more than 10 min |
| Busy I/O | ≥90% | ≥100% for more than 10 min |
| Local filesystems and inodes | 80% warning, 90% critical | 100% for more than 10 min, no warning |
| Network / swap | 85% / 80% | ≥100% for more than 10 min |
| Read or write latency | >20 ms, 15 min | >100 ms, 20 min |
| CPU / HDD / SSD | 85 / 50 / 70 °C | 95 / 55 / 80 °C |
| Agent unreachable | 3 min | 10 min |

Saturation uses the **minimum of all samples**, not the average. At a 60 s interval: Enterprise needs 6 samples in 340 s with at least 295 s between the first and the last; Homelab needs 12 samples in 700 s and a gap strictly greater than 600 s (normally 11 minutes). One reading below the threshold breaks the sequence. Do not change the interval without adjusting `sat()` in the generator. Samples are observed, not every moment between two readings. CPU = 100 − idle; RAM = 100 − available percentage, not the cache. Normalized load can go above 100%. Space is measured against the space that is actually usable. Inodes on dynamic filesystems or without useful counts are left out.

**Homelab risk:** 99.9% is not 100%. Out-of-memory, write errors or bandwidth below nominal because of overhead can come before the alert or prevent it. Real faults (OOM, failing SMART, read-only, failed service) are independent and do not wait for saturation. Adjust the temperature thresholds to the manufacturer's limits: they are not hardware safety limits.

### Per-host customization

| Macro | Purpose |
|---|---|
| `{$CPU.UTIL.CRIT}` / `{$MEMORY.UTIL.MAX}` | CPU and RAM, values from 0 to 100 |
| `{$ZAICK.DISK.BUSY:"sda"}` | Disk I/O activity |
| `{$VFS.FS.PUSED.MAX.CRIT:"/data"}` | Used space on /data |
| `{$ZAICK.NFS.PUSED.MAX:"/mnt/nas"}` | Network mount: used space above which to alert |
| `{$ZAICK.NFS.ALERT:"/mnt/nas"}` | `0` turns off the alert on that network mount |
| `{$ZAICK.SHARE.PUSED.WARN:"/srv/nas"}` / `{$ZAICK.SHARE.PUSED.CRIT:"/srv/nas"}` | NAS: shared space warning and critical |
| `{$ZAICK.FS.ALERT:"/data"}` | Space alerts on a local filesystem: `1` on, `0` off |
| `{$ZAICK.INODES.CRIT:"/data"}` | Used inodes |
| `{$IF.UTIL.MAX:"ens18"}` | Bandwidth threshold in percent |
| `{$ZAICK.IF.BPS:"ens18"}` | Only if the driver does not expose the speed: e.g. `1000000000` for 1 Gbit/s |
| `{$IFCONTROL:"ens18"}` | `0` leaves out the link-down trigger, not the collection |
| `{$ZAICK.SYSTEMD.ALERT:"example.service"}` | `0` leaves out the prototype alerts for the unit, not the global statistics |
| `{$ZAICK.BACKUP.MAX:"nas"}` | Maximum backup age per ID |
| `{$ZAICK.FAST.REQUIRED}` / `{$ZAICK.SLOW.REQUIRED}` | "Collection stopped" alert: **off by default (0)**. Set `1` on the hosts where the collector is installed |
| `{$ZAICK.EVENT.QUIET}` | Log and SMART events: the problem stays open until this much time passes with no new occurrences (default 24h) |

The `MATCHES`/`NOT_MATCHES` regexes can be configured. Temporary interfaces, loops, duplicate partitions, device mapper, pseudo-filesystems and the most common container paths are left out by default. Non-ephemeral bridges, bonds, VLAN interfaces, NVMe, virtual disks and md arrays are kept. Space refers to mounts, I/O to devices. Do not add up overlapping physical and logical devices. Bandwidth is `max(RX, TX) / speed` in bit/s full duplex, not a measure of your Internet speed. Negative speed = N/A. In a VM the NIC can advertise a virtual value. Mounts whose names the key cannot handle are left out on purpose.

### Dashboard at a glance

The first page ("Overview") uses cards written in plain English, made to understand the problem in a second:
- **Machine status**: "✔ ALL GOOD" or the list of things to check ("RAM almost full (97%)"); next to it are the open alerts in Zabbix.
- **Values always against the total**: "RAM IN USE 13.1 / 15.5 GB", "SWAP 1.1 / 8.0 GB", "/ 10.1 / 64.2 GB · 16%", with a bar and a colour (green, yellow above 40, orange above 60, red above 90, grey = not available).
- Network with link speed, physical disks with health and temperature, errors in the logs, containers/VMs, backups, RAID/Ceph and a technical sheet.
Small tiles are coloured in full; lists have a dark background and colour only on the stripe, value and bar. The code of each card is in `src/cards/*.js` and is computed by the Zabbix server (JavaScript preprocessing): no plugins needed.

### "Collector not installed" alert

If `zaick-linux` is not installed on the host, the template opens a **Warning** alert "Monitoring: Zaick collector not installed". It cannot be closed by hand and closes by itself once the collector is installed (checked every 10 minutes). The cards show "Collector not installed" instead of staying empty.

### Alerts: one event, open until it is fixed

Each problem creates **a single event** and stays open until the cause is really fixed: no open/close at every sample.
- Saturation and temperatures: close only when the maximum of the last 10 min (Homelab 15 min) drops 5 points below the threshold.
- Agent, collection and required data: close after 10/15 min of continuous operation.
- Log errors, failed logins, new SMART sectors or errors: stay open until `{$ZAICK.EVENT.QUIET}` passes with no new occurrences.
- Changes to host name, operating system, `/etc/passwd`, packages and reboots: stay open until you close them (*Close problem* in the acknowledgement).
All problems can be closed by hand. Repeated **notifications** depend on the operations of the action on the server (escalation steps), not on the template.

### Colours and dashboard

Instant usage values and temperatures in °C: green up to 40, yellow above 40, orange above 60, red above 90. Uplink: red below 100 Mbit/s, orange at 100, yellow above 100 and below 1000, green from 1 Gbit/s. Widgets use numeric thresholds and the unrounded value; on history lines the colours identify the series. OK/KO state, coverage and health have their own scales. An empty, grey or N/A field **does not mean OK**.

The pages change with the type of machine and show only the essentials:

| Machine | Pages |
|---|---|
| VM | Overview; Disks and network folders; Performance; Services, logs and security |
| Bare metal | Overview; Disks; VMs, containers and backups; Performance; Services, logs and security |
| NAS | Overview; Shared folders; Disks; Performance; Services, logs and security |

All the other data (GPUs, kernel, inodes, single interfaces…) is still collected, with its alerts: you find it in **Latest data** by filtering on the `component` or `resource` tag.

### VMs, containers and data that cannot be seen

The **System · environment and data not visible** item says what kind of machine it is and what cannot be measured from inside. In a VM (KVM/Proxmox), CPU temperature, SMART, disk temperature and the real uplink speed belong to the physical host: install the collector on the Proxmox node too to see them. `virtio` NICs do not declare their speed (`-1` → *not declared*, grey); set `{$ZAICK.IF.BPS:"ens18"}` to compute saturation. Emulated video cards (QEMU, VirtIO, VMware…) are not counted as GPUs.

**Load per vCPU** = average load ÷ vCPUs × 100: it also counts processes waiting for disk or network, so it can go above 100% with little CPU use. For the CPU look at **CPU · utilization**; if load is high and utilization low, look at **CPU · I/O wait** and the I/O pressure. NFS shares have their own traffic, latency and timeouts (in a VM, on the Disks and network folders page); NFS/SMB filesystems show up in the space discovery.

**Proxmox VE (physical node).** Without root the collector sees the running guests (VMs and CTs, from cgroups: CPU, RAM, network, disk, out-of-memory) and the results of vzdump backups from the Proxmox task log (`/var/log/pve/tasks`). With `--with-hardware`, a root timer adds SMART and disk temperature, LVM/LVM-thin and the Ceph cluster state. A guest that is shut down stays visible as *exited* for 7 days.

## Local collection and reliability

`fast` every minute: inventory, processes, journal, services, PSI, network, state and coverage. `slow` every five minutes: hardware and extra modules. JSON writes are atomic; Agent 2 reads the two files every 30/120 seconds. The template discards duplicates and snapshots older than 180/900 seconds. It does not enable `system.run`, remote commands or generic sudo. The basic install **does not enable** the privileged modules. For **SMART health and temperature**, also install `smartmontools` and, after reading the privileged section of `docs/hardware.md`, copy the two files `agent/zaick-linux-hardware.{service,timer}` to `/etc/systemd/system/` as root and follow the setup steps. The files are already included, there is no need to write them again. For GPUs, Docker, backups, probes and logs, see:

- [Services, processes and logs](docs/ops.md)
- [GPUs, disks and pools](docs/hardware.md)
- [Backups, containers, security and probes](docs/extras.md)
- [Lab test of release 1.0.0](docs/testing.md)

In the configuration file, `mounts`, `devices` and `interfaces` are the **expected** lists (e.g. `["/", "/data"]`, `["sda"]`, `["ens18"]`); without a list there is no way to tell whether a removal was intended. The `required` key says which local sources are mandatory. Include `smart` on servers with SMART disks, not on VMs that do not expose them. Zabbix filters do not change the local collection: configure the collector too for service exceptions. On hosts that have no gateway on purpose, the network part can be penalized.

The score is a **custom diagnostic index**, not a probability of failure. The diagnosis gives the reason for every score below 100, e.g. `Resources 60 (I/O pressure 34%)`. Categories with no sensors (hardware in a VM) get no score: they do not count as 100. Each category uses its worst indicator and the available weights are renormalized: services 20, storage 20, kernel 15, resources 15, network 10, hardware 10, security 5, backup 5. With a blocking condition (critical service missing, read-only root, required device missing, SMART or pool KO) the result does not go above 25; with a required source missing it is N/A. Coverage is the weight of the groups that can be scored, not how many sensors are installed. The calculation is local and separate from the triggers: a notification filter does not change the score. Widgets can show the last known value when collection stops: always check the time, agent state and freshness alerts.

Temperatures depend on hwmon/thermal and on the available drivers. The CPU topology seen from a VM does not necessarily match the hypervisor's cores. The log history keeps the received selections for 30 days and **is not a complete or guaranteed archive**: a snapshot not read before the next cycle can be lost. Restrict access to logs, inventory and history. Linear projections are indicative and use up to 7 days of data; growth uses up to 24 hours, 7 days or 30 days when available. The server's global housekeeping limits take precedence.

### Language

Since release 1.5.0 everything is in English: dashboard, item and trigger names, card texts and the collector's messages. The UUIDs and item keys did not change, so reimporting the templates updates them in place, with no duplicates and no history loss. The cards still read the summaries and journal lines written by older collectors in Italian, so hosts can be updated one at a time. The only change in a trigger expression is `systemd.state`, which now compares against the raw `degraded` value instead of a translated one.

## Updating, testing and removal

Template changes: `src/build.py` generates the six templates from the exact copy of the original template in `src/linux-original.txt`. The collector uses only the standard library; regenerating and testing also need PyYAML.

```sh
python3 src/build.py
PYTHONPATH=agent python3 -m unittest discover -s tests
```

The install puts the code in `/usr/local/lib/zaick-linux/`, the configuration in `/etc/zaick-linux/config.json`, the snapshots in `/var/lib/zaick-linux/` and the units in `/etc/systemd/system/`. The optional modules can also write to `/run/zaick-linux/`. An update keeps the existing configuration.

To uninstall from the project folder: `sudo sh uninstall.sh`. To remove **configuration and local data too**: `sudo sh uninstall.sh --purge`. Neither command deletes the history on the Zabbix server.

Templates derived from Linux by Zabbix agent 8.0-3 by Zabbix SIA, modified for Zaick. GNU AGPL v3 license, see LICENSE. The package contains no Zabbix binaries or credentials.
