# Zaick Linux: extra checks

`collector.py slow` calls `extras.collect(config)` every 5 minutes as the `zabbix` user. It needs Linux and Python ≥ 3.9, with no extra Python packages. Copy `agent/extras.py` next to `collector.py` if it is not there already. Do not give `zabbix` privileges, access to the Docker socket or to the `docker` group.

With no configuration, only the local information available for `maintenance` and `security` is collected: no network checks and no Docker runs. To turn everything off, set `"enable_extras": false` at the top level. To turn off a single section, pass `false` in place of its object or list. Values that cannot be observed, missing or invalid files and empty sections are left out: **missing data does not mean a healthy state or a zero value**.

## Configuration

Merge the `extras` key into `/etc/zaick-linux/config.json` without replacing the other keys. The file must be managed by root and readable, but not writable, by `zabbix`. The endpoints below are examples: keep only the ones you are allowed to check. Commands, credentials and full URLs are not accepted.

```json
{
  "extras": {
    "containers": {"file": "docker.json", "max_age": 900, "allow_stopped": ["nightly-job"]},
    "backups": [
      {"id": "borg-documents", "file": "borg.json", "max_age": 93600},
      {"id": "pbs-vm", "file": "pbs.json", "max_age": 93600}
    ],
    "checks": [
      {"id": "local-name", "kind": "dns", "host": "localhost"},
      {"id": "loopback", "kind": "ping", "host": "127.0.0.1"},
      {"id": "ssh", "kind": "tcp", "host": "127.0.0.1", "port": 22},
      {"id": "app", "kind": "http", "host": "127.0.0.1", "port": 8080, "path": "/ready"},
      {"id": "cert", "kind": "tls", "host": "app.example.org", "port": 443},
      {"id": "web", "kind": "process", "name": "nginx", "min": 1, "max": 32}
    ],
    "maintenance": {"max_age": 86400},
    "security": {"policy": {"max_uid0": 1, "require_mac": true}}
  }
}
```

The `id`s must be stable and unique within each list, 1 to 128 characters from `[-a-zA-Z0-9._:+]`. The first valid ID wins over duplicates. Docker names must start with an alphanumeric character and must not contain `:` or `+`. All validity times are in seconds.

## Status files

Create the status files **only if you need them**, in a directory separate from the one the collector can write to. As an administrator:

```sh
install -d -o root -g zabbix -m 0750 /var/lib/zaick-linux-status
```

Use regular `root:zabbix` files with mode `0640`. The trusted producer writes a temporary file in the same directory and renames it atomically over the final one. Do not give `zabbix` write permission. The `file` parameter only accepts plain `.json` names, not paths. Symlinks, files writable by the group or by others and files over 1 MiB are discarded. For Docker, updates and firewall, `max_age` limits the file's age based on `mtime`; with an expired file the metric is not published again. Also watch for missing data if the producer is essential.

Publish only counters and short results. `detail` is printable text of at most 240 characters: do **not** copy logs, command lines, tokens, repositories, customer names or raw messages. The module cannot recognize a secret put into the text.

### Backups: PBS, Borg, Restic, rsync

At the end of the job, even when it fails, have the program's hook update the configured file, for example `borg.json`:

```json
{"last_good": 1767225600, "duration": 418.5, "size": 104857600, "failures": 1, "ok": 0, "detail": "Last copy failed"}
```

`last_good` is the integer Unix timestamp, in seconds, of the last success, not the time of the last attempt. Leave it unchanged when the job fails. `age` is computed at every reading; an old file is **not** removed from the backup collection. If `age > max_age`, `ok` becomes `0` even if the last job succeeded. With a threshold but no valid date, `ok=1` is not confirmed. `duration` is exported in whole seconds (without the decimal part), `size` in bytes, `failures` counts consecutive failures, `ok` is the numeric `1`/`0` result of the job. Leave out unknown measurements. The producer is the one that reads the results and warnings of its own tool: the collector does not access the repository and does not test restores.

### Docker: optional, separate producer

With `"containers": {}` the collector reads `docker.json` (default validity 900 s). You can provide an external snapshot in this format:

```json
{"containers": [{"id": "api-1", "state": "running", "health": "healthy", "restarts": 2, "cpu": 125.1, "ram": 10485760, "pused": 2.4, "rx": 4000, "tx": 500, "read": 1000, "write": 5000, "oom": 0}]}
```

Alternatively, with local Docker, `/usr/bin/docker`, `/run/docker.sock` and systemd, install the bundled producer **as an administrator**. From the project root, after creating the status directory:

```sh
install -d -o root -g root -m 0755 /usr/local/lib/zaick-linux
install -o root -g root -m 0644 agent/extras.py /usr/local/lib/zaick-linux/extras.py
install -o root -g root -m 0644 agent/zaick-linux-docker.service agent/zaick-linux-docker.timer /etc/systemd/system/
systemctl daemon-reload
systemctl enable --now zaick-linux-docker.timer
systemctl start zaick-linux-docker.service
systemctl status zaick-linux-docker.service --no-pager
```

The sandboxed service runs as root every 5 minutes. Access to the socket is equivalent to administrative privileges: protect the script, directory and units from changes. The producer only uses fixed Docker commands, does not read `config.json`, picks the fields with `inspect --format` and does not save environment variables, labels or logs. Limit: 1024 containers; if the inventory fails, the previous file stays until it expires. Update this copy of `extras.py` too when you update the module.

`bad=1` for `unhealthy`, OOM, a restart or a state other than `running`. `allow_stopped` only allows `exited`, `created` or `paused` for the listed names; it does not hide OOMs or restarts. `health=none` means there is no HEALTHCHECK. `oom` is `State.OOMKilled`, not the event history. `cpu` can go above 100% on several cores. `ram`, network and I/O are bytes, `pused` is the memory percentage. CLI statistics are rounded and can be missing; cumulative counters can reset. A deleted container disappears: the module has no expected inventory.

## Explicit checks

Each entry returns `id`, `kind`, a short `state`, a numeric `ok` and only the measurements that are available. Up to 16 network checks in parallel, a shared 3 s wait, 1.5 s socket timeout. A stuck system resolver can finish after the deadline without holding up the collector process. Use ASCII host names or IP addresses without a scheme, embedded port or zone identifier. Ports are integers from 1 to 65535.

| `kind` | Behaviour |
|---|---|
| `dns` | Resolution through the system's `getaddrinfo`, including NSS, cache and `/etc/hosts`. It does not query a chosen name server. |
| `ping` | Needs an iputils-compatible `/usr/bin/ping` that `zabbix` can already use. Three requests, `loss` in %, `ms` average RTT, `jitter` the deviation reported by ping. `ok` follows the exit code. If there is no summary that can be parsed, the check is left out. |
| `tcp` | Connection to the given `port`, with no authentication and no application data. |
| `http` | GET on `path` (default `/`), port 80, or `"https": true` for HTTPS, port 443. Only 2xx responses are valid. No proxy, redirects, query, custom headers or reading of the body. Plain path up to 256 characters, without a leading `//`. Use endpoints with no side effects. |
| `tls` | Direct handshake, port 443 by default. Checks the name and the chain against the system CAs, like HTTPS. Only after a successful check does it return `days`, whole days until expiry. No STARTTLS. |
| `process` | Exact match against `/proc/PID/comm`, not the arguments. Pick the visible name (usually within 15 bytes). `state=count=N`, inclusive limits, `min` defaults to 1, `max` optional. Visibility is limited by namespaces and `hidepid`; it does not tell zombies apart. |

For DNS, TCP, HTTP and TLS, `ms` measures the elapsed time, including any resolution. Connection or certificate errors give `ok=0`; text received from the endpoint is not exported.

## Maintenance and security

- `maintenance` reads `updates.json` (validity 86400 s), for example `{"updates": 12, "security": 3, "reboot": 0, "detail": "Package check completed"}`. Have the package management system produce the counts after a successful check; `security` is the number of security updates. With no explicit `file` and no usable JSON, it tries the recognized English summary in `/var/lib/update-notifier/updates-available`. It never refreshes indexes or installs packages.
- `/run/reboot-required` forces `reboot=1`. On Debian and derivatives its absence counts as `0` when there is no external value. It does not prove that every component is up to date. `kernel` is the highest version among the `/boot/vmlinuz-*` images readable by name, with natural sorting: not necessarily the running kernel or the one picked at the next boot. Variants and pre-release versions may need a manual comparison.
- `security.uid0` counts the local accounts with UID zero in `/etc/passwd`, not remote accounts. `mac` reports SELinux enforcing/permissive or AppArmor enabled/disabled from sysfs, not profile coverage. `ports` sums up to 64 TCP ports listening in the current namespace, local ones included, without addresses or processes. It does not include UDP and does not measure reachability from outside. If a table goes over 65536 lines the value is left out.
- `firewall.json` (validity 900 s), for example `{"firewall": "active", "detail": "nftables check"}`, must come from a reliable administrative check. Allowed values: `active`, `inactive`. Do not infer the state from an installed package; the collector neither reads nor changes rules.
- In `security.policy`, `max_uid0`, `require_mac`, `require_firewall` and `allowed_tcp` (list of allowed ports, not required ones; `[]` forbids any TCP listener) are optional. `require_mac` needs SELinux enforcing or AppArmor enabled. A certain violation gives `bad=1`; `bad=0` only if all the active conditions can be checked and are met. With no active rules, or with too little data and no known violation, `bad` is left out.

## Checks

From the project root:

```sh
python3 -B -m unittest discover -s tests -p test_extras.py -v
systemd-analyze verify agent/zaick-linux-docker.service agent/zaick-linux-docker.timer
```

The tests use temporary files and services on loopback, without querying a real Docker. The optional ICMP and TLS tests need iputils and the `openssl` command respectively. After installing, check as `zabbix` the sections in `slow.json` and the `errors` field; a missing external producer does not cause a global error.
