# Processes, services and journal: local collection

`agent/ops.py` exposes `collect(config)`. The `fast` collector passes it the whole JSON object of `/etc/zaick-linux/config.json` every 60 seconds. It needs Linux and Python ≥ 3.9, with no extra Python packages. It does not start or change services, does not use `sudo` and does not run commands given in the configuration.

## Configuration

Example to merge into the existing file:

```json
{
  "ops": {
    "critical_services": ["nginx.service", "mariadb.service"],
    "journal_messages": true,
    "syslog_fallback": false,
    "state_dir": "/var/lib/zaick-linux"
  }
}
```

- **Replace the example names** with the real `Id`s of the daemons that must stay running. To check the canonical ID: `systemctl show --property=Id nginx.service`. No aliases, globs or one-shot units. The default list is empty: no service is required by default.
- Run as `zabbix`. The state directory must already exist, be private, be writable and be given as an absolute path. Use a single instance per directory. For isolated tests set `ops.state_dir`, without touching the production state.
- Reading the system journal is optional. The `systemd-journal` group, where the distribution has it, gives broad access to the logs: weigh the impact before granting it. The module does not change permissions or groups. Without access, `journal.ok=0`, unless the explicitly enabled fallback is available.

## How to read the result

Measurements that are not available are **left out**, not set to zero. The module runs two `systemctl show` queries and one `journalctl` query, with a 4 s timeout each and no shell. If one source fails, the others stay usable.

### `services` and `systemd`

Discovery covers the loaded services, the failed `.mount` and `.timer` units and the required services. It leaves out `.scope` units and, unless they failed or were asked for explicitly, services that are inactive, `oneshot` or already finished (`exited`). The `id`s for Zabbix discovery include the suffix, are at most 255 characters long and allow only ASCII letters, digits and `_@:.+-`. Names with escapes, spaces or other characters are ignored, not rewritten.

| Field per unit | Meaning |
| --- | --- |
| `active`, `sub`, `enabled` | `ActiveState`, `SubState` and `UnitFileState` as text. `enabled` does not mean the daemon is running. |
| `critical`, `down` | `critical=1` if the service is required. `down=1` only if it is required and not running; a normal reload is not a stop. If it is missing after a successful discovery, it shows up with `active=not-found`. A command error does not pretend to be a stop. |
| `failed`, `stuck` | `failed=1` in the `failed` state; `stuck=1` while `activating` or `deactivating`. A single transition does not prove it is stuck: look at whether it persists over several samples. |
| `ram`, `cpu`, `restarts` | `MemoryCurrent` in bytes, average percentage derived from `CPUUsageNSec`, and the `NRestarts` counter of automatic restarts. They depend on the accounting available. |

`systemd.state` is the manager's state; `failed` is `NFailedUnits` (including units not discovered) or, if that is not available, the number of visible failures. `down` counts the required services that are not running. **`systemd.restarts` is the sum of the increments** since the previous cycle, not the historical total. Counters that were reset, new units and counters that cannot be compared are left out. If no comparison is possible, the key is missing.

### `process`

The module reads `/proc/<pid>/stat` and, where allowed, `/proc/<pid>/io`. `total` counts the visible processes, `threads` adds up the threads. The states are `running` (R), `blocked` (D), `sleeping` (S/I), `stopped` (T/t) and `zombie` (Z). Short-lived processes, permissions, `hidepid` and namespaces can limit what is visible.

The multi-line rankings show at most ten entries, in the `comm (PID) value` format. The name is cleaned up and limited; it can be truncated or chosen by the process. Arguments and environment variables are never read.

- `top_ram`: RSS in bytes; `top_threads`: number of threads.
- `top_cpu`: increase in user and kernel time divided by the monotonic time elapsed. For services too, 100% equals one core; higher values are possible.
- `top_read`, `top_write`: bytes/s read from and written to disk. As `zabbix`, other users' `/proc/PID/io` is not readable: in that case the `io.stat` counters of the systemd services are used (cgroup v2, needs `DefaultIOAccounting=yes`); if those are missing too, the field says N/A instead of showing zero. I/O to NFS is not local disk I/O: see the NFS metrics.

Deltas need two valid readings in the same boot. For processes, both the PID and the process start time must match. A reboot, PID reuse or a counter going down do not create artificial spikes.

### `journal`: privacy and limits

`ok=1` means a readable source and a saved state. `total` counts all the new valid records of the cycle, not just the selected ones. `critical` counts priorities 0–2 and can overlap with a category. The categories are mutually exclusive, in order of precedence: `oom`, `hardware`, `storage`, `auth`, `crash`, `service`, `network`, `kernel`. Kernel warnings with priority 0–4 that are not classified elsewhere also go into `kernel`. Recognition is based on known expressions, mostly in English: localized, binary, truncated or unusual messages can slip through, and false positives are possible.

- `summary` sums up the cycle. `lines` **is missing when there are no new selected events**. Otherwise it shows at most the last 20, with local time and category, for example `11-14 22:15:00 · Login`.
- Classification looks locally at no more than 4096 characters of each message. With `journal_messages: true` (the default) the log shows time, category and the cleaned-up message text: control characters removed, values after `password`, `token`, `secret`, `key` and the like replaced with `***`, long key-like sequences removed, at most 180 characters. The text can contain user names, units and IP addresses: restrict access to the dashboard. With `false` only time and category remain. Besides the known patterns (OOM, disk, logins, crashes, services, network, kernel), every message with priority *err* or higher is reported as "Error".
- On the first cycle, the last 60 s among the last 500 records are considered. After that it starts again from the cursor (inclusive), drops the entry already seen and handles at most 500 new records per cycle. Entries that are not selected move the cursor forward too. A flow above the limit builds up a backlog; rotation can remove events that were not read yet. An empty journal with no readable cursor is reported as not available.
- If `syslog_fallback: true` and the journal is not available, the first readable regular file among `/var/log/syslog` and `/var/log/messages` is used, without following symlinks. On first access it starts from the end. After that it reads at most 256 KiB and 500 lines per cycle. Inode changes and visible truncations are detected. An ISO timestamp with a time zone, if present, is converted; otherwise the collection time is used. `critical` is left out because the text format does not guarantee the priority. Exceptionally long lines, rotations and source changes can cause losses or duplicates.

## State and checks

`ops.json` is replaced atomically with `0600` permissions. It only holds the sampling references, the identifiers with their counters and the read cursor or position. It holds no log messages, `comm` names or command lines. If the state is missing or unreadable, it starts again as on the first sample, possibly repeating recent events. If it cannot be saved, the module does not publish events and returns `journal.ok=0` with the reason in `summary`.

From the project root, for the offline tests with synthetic data and temporary directories:

```sh
python3 -B -m unittest discover -s tests -p test_ops.py -v
```

To check the real permissions without changing the timer's state, run as the collector user, from the project root:

```sh
python3 -B -c 'from agent.ops import collect
from tempfile import TemporaryDirectory
with TemporaryDirectory() as d:
    for _ in range(2):
        x = collect({"ops": {"state_dir": d}})
        print(x["systemd"], x["process"].get("total"), x["journal"]["ok"], x["journal"]["summary"])'
```

## Failed logins

The collector counts failed login **attempts**, not log lines: one SSH attempt writes 2–3 lines
(`Failed password`, `pam_unix(...): authentication failure`, `Invalid user`) that are grouped by process.
SSH, console (`FAILED LOGIN`), `su`, `sudo` (`N incorrect password attempts`) and the Proxmox web interface (`pvedaemon`) are recognized.

The counts are rolling windows saved in `ops.json` (minute by minute, 24 hours): `access.recent` (5 minutes), `access.hour`, `access.day`.
This way the value does not drop back to 0 on the next cycle and is not lost if Zabbix skips a reading. With `journal_messages=true`
you also see the last attempt and the main sources (user, address, service); with `false` only the numbers remain.

The "Security: repeated failed logins" alert fires when the attempts in 5 minutes reach `{$ZAICK.AUTH.MAX}`
(Enterprise 8, Homelab 25) and closes after an hour below the threshold. In the health index, 10 or more attempts in the last hour
bring Security down to 60 (100 or more: 30).
