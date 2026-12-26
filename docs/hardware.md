# Hardware: disks, GPUs and pools

`agent/hardware.py` needs Python ≥ 3.9 and only the standard library. The
`slow` collector calls it every five minutes as `zabbix`. It needs no `sudo`,
no `system.run`, no disk access for the agent and no network connections.
To turn it off, set `"enable_hardware": false` in the existing JSON file
`/etc/zaick-linux/config.json`. The module takes no commands, arguments or
paths from the file. **SMART is optional and stays empty without a valid snapshot.**

Local check, as the agent user, from the directory that holds `hardware.py`:

```sh
python3 -B -c 'import hardware, json; print(json.dumps(hardware.collect({}), indent=2))'
```

The result always includes `smart`, `gpu`, `pools` (lists), `gpu_count` (number)
and `gpu_models` (string). An empty list means no objects were detected: it does
not prove they are healthy. A metric that is not available is **missing**; do not
replace it with zero in Zabbix checks. IDs are unique per list and use only
`[-a-zA-Z0-9._:+]`. Device names, unlike serial numbers, can change after a
reboot or a replacement.

## Collection without privileges

- **GPU**: `id` is the PCI address, e.g. `0000:01:00.0`. `nvidia-smi` provides
  the NVIDIA data, sysfs the AMD data (`gpu_busy_percent`, VRAM, `temp1_input`).
  For other PCI video controllers the module uses `lspci` if present, otherwise
  the name exposed by the kernel or the vendor and device IDs. Virtual displays
  and management controllers can also show up in the inventory.
  `model`, `temp` (°C), `util` (%), `vram` and `used` (bytes), `pused` (% of
  VRAM) depend on the driver. The total `vram` only shows up if the capacity is
  known for **all** GPUs and there is at least one.
- **Pools**: `id` includes `kind`; `state` describes the state, `ok` is 1 for a
  state considered normal, 0 for a detected problem. `pused`, `metadata` and
  `progress` are percentages. `errors` means something different for each type:
  look at it separately from `ok`. `detail` holds the technical data.

| Type and ID | Sources and meaning |
| --- | --- |
| `md:md0` | `/sys/block/md*/md`: array state, level, members, missing disks, operation, speed and sync progress. Degraded or inactive → `ok=0`; `errors` is `mismatch_cnt`, not a count of failed disks. No filesystem fill percentage. |
| `zfs:tank` | `zpool list` and `zpool status -p`: allocated/size, health, scrub or resilver with progress and time when available. `errors` adds up READ/WRITE/CKSUM of the pool line, without adding the vdevs again. State other than ONLINE or permanent data errors → `ok=0`. Imported pools only. |
| `btrfs:<UUID>` | `/sys/fs/btrfs`: one entry per filesystem with allocation statistics. `pused` estimates the physical bytes used (data, metadata and system, copies included) against the device capacity; it is not the same as `df`, especially with partly used partitions or mixed profiles. `metadata` is the used share of the allocated logical metadata blocks. `errors` adds up the persistent device counters when complete. Missing devices, errors or uncorrectable errors in the last scrub → `ok=0`. If readable, `/var/lib/btrfs/scrub.status.<UUID>` v1 describes the last recorded scrub: `incomplete` does not prove it is still running. |
| `lvm:vg:lv` | `lvs --reportformat json`: visible thin pools, caches, cache pools, mirrors and RAIDs, not single linear or thin LVs. Data/metadata and copy percentages, RAID sync and mismatches when exposed. Inactive LV, abnormal health flag or full thin pool → `ok=0`. |

External tools are optional. The limit is 1.5 s per command, with an overall
budget of 5 s for the external processes of the regular collection. The limit
does not cover reads stuck in the kernel. Missing tools, unsupported options,
insufficient permissions or timeouts can give partial results. No command starts
scrubs, rebuilds or SMART tests.

## Optional privileged snapshot

It is not installed or turned on automatically. If you need it, use the separate
runner `hardware.py --snapshot` with a `smartctl` that has JSON output
(smartmontools); it also collects ZFS and LVM if the tools are there. The runner
accepts no other arguments. The agent calls neither the runner nor `smartctl`.
The timer does not collect GPU data and does not change the storage system.

The snapshot is a UTF-8 JSON object with the normalized `smart` and `pools` lists.
It can also be produced by a trusted local service that follows the same schema,
not with the raw output of `smartctl`. The path is fixed:
`/run/zaick-linux/hardware.json`. Directory and file must belong to root, must not
be links and must not be writable by the group or others. The reader ignores
files that are not regular, larger than 1 MiB, older than 900 s or dated more
than 30 s in the future. Publishing uses a temporary file in the same directory
and `os.replace`. For the same ID, the pool record collected directly wins.
An ID repeated in the snapshot is counted only once.

**SMART**: from `/sys/block` the runner reads only the `sd[a-z]+` disks of SCSI
type 0 and the first namespace, in lexical order, of each `nvmeX`. Partitions,
loops, device mapper, md arrays and RAID controllers that need specific options
are left out. `-n standby` for `sd*` disks limits wake-ups, but some USB bridges
or controllers can still wake a disk. Disks in standby or with no useful
measurements can be missing. The runner limits each command to 5 s and all the
commands together to 110 s; with many slow disks the last ones might not be
queried.

- `id` (e.g. `sda`), `model`, `kind` (`HDD`, `SSD` or `NVMe` when it can be identified).
- `ok`: 1 if SMART returned a passing result, 0 if failing; it is not inferred
  from the exit code alone. `temp` in °C, `hours` in hours, `powercycles` in
  power cycles.
- `reallocated`, `pending`, `uncorrectable`, `crc`: raw ATA values of attributes
  5, 197, 198 and 199. Check their meaning for the model in use.
- `wear`: percentage of life used as reported by the device (it can go above
  100). For SSDs with `Media_Wearout_Indicator`, when there is no explicit
  percentage, it is an estimate equal to 100 minus the normalized value.
- NVMe: `spare` (% of spare), `critical` (warning mask), `media_errors` and
  `unsafe` (media errors and unsafe shutdowns).

### Manual setup on systemd

Check the Python path, that the `zabbix` group exists and that the module and the
directories holding it are owned by root: **no unprivileged user must be able to
change them**. Keep `/run/zaick-linux` for data published by root; do not use it
as a cache the agent can write to. Save the two examples below as root-owned
files in `/etc/systemd/system/`.

`zaick-linux-hardware.service`:

```ini
[Unit]
Description=Zaick Linux - SMART and pool snapshot

[Service]
Type=oneshot
User=root
Group=zabbix
UMask=0027
RuntimeDirectory=zaick-linux
RuntimeDirectoryMode=0750
RuntimeDirectoryPreserve=yes
ExecStart=/usr/bin/python3 -I -B /usr/local/lib/zaick-linux/hardware.py --snapshot
TimeoutStartSec=130s
NoNewPrivileges=yes
PrivateTmp=yes
ProtectHome=yes
ProtectSystem=full
ProtectKernelTunables=yes
ProtectControlGroups=yes
RestrictAddressFamilies=AF_UNIX AF_NETLINK
```

`zaick-linux-hardware.timer`:

```ini
[Unit]
Description=Zaick Linux - refresh hardware every five minutes

[Timer]
OnBootSec=1min
OnUnitActiveSec=5min
AccuracySec=15s
Unit=zaick-linux-hardware.service

[Install]
WantedBy=timers.target
```

From an admin shell, **only if you want the timer**:

```sh
systemctl daemon-reload
systemctl start zaick-linux-hardware.service
stat -c '%U:%G %a %n' /run/zaick-linux /run/zaick-linux/hardware.json
systemctl enable --now zaick-linux-hardware.timer
```

Expect `root:zabbix` and permissions `750` on the directory, `640` on the file.
Repeat the collector check as `zabbix`. If something goes wrong, check
`journalctl -u zaick-linux-hardware.service` and access to the tools. A file with
no measurements is possible even when the service succeeds. To turn it off:
`systemctl disable --now zaick-linux-hardware.timer`; the leftover snapshot
expires on its own. Turning the module off in the collector does not stop the timer.

### Tests without dedicated hardware

From the project root, without privileges and without external Python dependencies:

```sh
python3 -B -m unittest discover -s tests -p test_hardware.py -v
```

The tests use local sample data and simulate the external programs; they neither
read nor change the host's disks and do not install units.

### smartd

If `install.sh --with-hardware` installs `smartmontools`, it turns off the `smartd` daemon that the package starts by itself:
without a mail program it tries to email root and writes critical errors to the journal ("Your system does not have /usr/bin/mail").
The `zaick-linux-hardware` timer does the SMART checks. If `smartd` was already installed before, it stays as it was.
To turn it back on: `systemctl enable --now smartmontools`.
