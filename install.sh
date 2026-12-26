#!/bin/sh
# Zaick Linux: local install with minimal privileges. Does not change the Zabbix server.
set -eu
PATH=/usr/sbin:/usr/bin:/sbin:/bin; export PATH
cd "$(dirname "$0")"
JOURNAL=0; HARDWARE=0; NAS=0
for arg in "$@"; do
 case "$arg" in
  --help|-h) printf '%s\n' 'sudo sh install.sh [--with-journal] [--with-hardware] [--nas]' \
   '  --with-journal   read the system logs (error log)' \
   '  --with-hardware  root timer for SMART, disk temperatures, LVM and Ceph (physical hosts only)' \
   '  --nas            NAS: the exported folders count, not how full the data disks are'; exit 0;;
  --with-journal) JOURNAL=1;;
  --with-hardware) HARDWARE=1;;
  --nas) NAS=1;;
  *) printf '%s\n' "Unknown option: $arg" >&2; exit 2;;
 esac
done
[ "$(id -u)" = 0 ] || { printf '%s\n' 'Root is required for the installation only' >&2;exit 1; }
[ -d /run/systemd/system ] || { printf '%s\n' 'systemd is required' >&2; exit 1; }
id zabbix >/dev/null 2>&1 && getent group zabbix >/dev/null || { printf '%s\n' 'User zabbix missing: install zabbix-agent2 first' >&2; exit 1; }
if [ "$JOURNAL" = 1 ]; then getent group systemd-journal >/dev/null || { printf '%s\n' 'Group systemd-journal missing' >&2;exit 1; }; fi
if [ ! -x /usr/bin/python3 ]; then
 if command -v apt-get >/dev/null; then printf '%s\n' 'Installing python3...'; apt-get install -y python3 >/dev/null
 else printf '%s\n' 'python3 is required: install it and run again' >&2; exit 1; fi
fi
/usr/bin/python3 -c 'import sys; sys.exit(sys.version_info < (3,9))' || { printf '%s\n' 'Python 3.9 or later is required' >&2; exit 1; }
for f in collector ops hardware extras; do test -r "agent/$f.py"; done
install -d -o root -g root -m 755 /usr/local/lib/zaick-linux
install -d -o root -g zabbix -m 750 /etc/zaick-linux
install -d -o zabbix -g zabbix -m 700 /var/lib/zaick-linux
for f in collector ops hardware extras; do install -o root -g root -m 644 "agent/$f.py" /usr/local/lib/zaick-linux/; done
if [ ! -e /etc/zaick-linux/config.json ]; then install -o root -g zabbix -m 640 agent/config.json /etc/zaick-linux/; fi
if [ "$NAS" = 1 ]; then
 # Only adds the "role" key: the rest of the configuration stays as it is.
 /usr/bin/python3 -I -c 'import json,sys
p=sys.argv[1]; d=json.load(open(p))
if d.get("role")!="nas":
 d["role"]="nas"; s=json.dumps(d,indent=2,ensure_ascii=False)+"\n"
 open(p,"w").write(s)' /etc/zaick-linux/config.json || { printf '%s\n' 'config.json is not valid: fix it and run again' >&2; exit 1; }
fi
for mode in fast slow; do
 for suffix in service timer; do install -o root -g root -m 644 "agent/zaick-$mode.$suffix" /etc/systemd/system/; done
done
if [ "$HARDWARE" = 1 ]; then
 if systemd-detect-virt -q; then printf '%s\n' "Virtual machine or container ($(systemd-detect-virt)): SMART and sensors are on the physical host, skipping --with-hardware" >&2; HARDWARE=0
 elif ! command -v smartctl >/dev/null; then
  if command -v apt-get >/dev/null; then printf '%s\n' 'Installing smartmontools...'; apt-get install -y smartmontools >/dev/null
   # smartd starts by itself and tries to email root: without /usr/bin/mail it fills the journal with critical errors.
   # The Zaick timer does the SMART checks, so the smartd installed from here is turned off (it can be turned back on by hand).
   systemctl disable --now smartmontools.service >/dev/null 2>&1 && printf '%s\n' 'smartd turned off: Zaick does the SMART checks (turn it back on with: systemctl enable --now smartmontools)'
  else printf '%s\n' 'smartctl missing: install smartmontools for SMART data' >&2; fi
 fi
fi
if [ "$HARDWARE" = 1 ]; then
 for suffix in service timer; do install -o root -g root -m 644 "agent/zaick-linux-hardware.$suffix" /etc/systemd/system/; done
fi
if [ "$JOURNAL" = 1 ]; then
 install -d -o root -g root -m 755 /etc/systemd/system/zaick-fast.service.d
 install -m 644 agent/journal.conf /etc/systemd/system/zaick-fast.service.d/journal.conf
fi
systemctl daemon-reload
systemctl enable --now zaick-fast.timer zaick-slow.timer
if [ "$HARDWARE" = 1 ]; then systemctl enable --now zaick-linux-hardware.timer; systemctl start zaick-linux-hardware.service || true; fi
systemctl start zaick-slow.service zaick-fast.service
systemctl is-active zaick-fast.timer zaick-slow.timer
printf '%s\n' "Installed. In 2 minutes check it with: ${ZAICK_CHECK:-sudo sh check.sh}"
