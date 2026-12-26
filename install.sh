#!/bin/sh
# Zaick Linux: installazione locale a privilegi minimi. Non modifica Zabbix Server.
set -eu
PATH=/usr/sbin:/usr/bin:/sbin:/bin; export PATH
cd "$(dirname "$0")"
JOURNAL=0; HARDWARE=0; NAS=0
for arg in "$@"; do
 case "$arg" in
  --help|-h) printf '%s\n' 'sudo sh install.sh [--with-journal] [--with-hardware] [--nas]' \
   '  --with-journal   lettura dei log di sistema (registro errori)' \
   '  --with-hardware  timer root per SMART, temperature dischi, LVM e Ceph (solo host fisici)' \
   '  --nas            NAS: contano le cartelle esportate, non il riempimento dei dischi dati'; exit 0;;
  --with-journal) JOURNAL=1;;
  --with-hardware) HARDWARE=1;;
  --nas) NAS=1;;
  *) printf '%s\n' "Opzione sconosciuta: $arg" >&2; exit 2;;
 esac
done
[ "$(id -u)" = 0 ] || { printf '%s\n' 'Richiesto root per la sola installazione' >&2;exit 1; }
[ -d /run/systemd/system ] || { printf '%s\n' 'Serve systemd' >&2; exit 1; }
id zabbix >/dev/null 2>&1 && getent group zabbix >/dev/null || { printf '%s\n' 'Utente zabbix assente: installa prima zabbix-agent2' >&2; exit 1; }
if [ "$JOURNAL" = 1 ]; then getent group systemd-journal >/dev/null || { printf '%s\n' 'Gruppo systemd-journal assente' >&2;exit 1; }; fi
if [ ! -x /usr/bin/python3 ]; then
 if command -v apt-get >/dev/null; then printf '%s\n' 'Installo python3...'; apt-get install -y python3 >/dev/null
 else printf '%s\n' 'Serve python3: installalo e rilancia' >&2; exit 1; fi
fi
/usr/bin/python3 -c 'import sys; sys.exit(sys.version_info < (3,9))' || { printf '%s\n' 'Serve Python 3.9 o superiore' >&2; exit 1; }
for f in collector ops hardware extras; do test -r "agent/$f.py"; done
install -d -o root -g root -m 755 /usr/local/lib/zaick-linux
install -d -o root -g zabbix -m 750 /etc/zaick-linux
install -d -o zabbix -g zabbix -m 700 /var/lib/zaick-linux
for f in collector ops hardware extras; do install -o root -g root -m 644 "agent/$f.py" /usr/local/lib/zaick-linux/; done
if [ ! -e /etc/zaick-linux/config.json ]; then install -o root -g zabbix -m 640 agent/config.json /etc/zaick-linux/; fi
if [ "$NAS" = 1 ]; then
 # Aggiunge solo la chiave "role": il resto della configurazione resta com'è.
 /usr/bin/python3 -I -c 'import json,sys
p=sys.argv[1]; d=json.load(open(p))
if d.get("role")!="nas":
 d["role"]="nas"; s=json.dumps(d,indent=2,ensure_ascii=False)+"\n"
 open(p,"w").write(s)' /etc/zaick-linux/config.json || { printf '%s\n' 'config.json non valido: correggilo e rilancia' >&2; exit 1; }
fi
for mode in fast slow; do
 for suffix in service timer; do install -o root -g root -m 644 "agent/zaick-$mode.$suffix" /etc/systemd/system/; done
done
if [ "$HARDWARE" = 1 ]; then
 if systemd-detect-virt -q; then printf '%s\n' "Macchina virtuale o container ($(systemd-detect-virt)): SMART e sensori sono sull'host fisico, salto --with-hardware" >&2; HARDWARE=0
 elif ! command -v smartctl >/dev/null; then
  if command -v apt-get >/dev/null; then printf '%s\n' 'Installo smartmontools...'; apt-get install -y smartmontools >/dev/null
   # smartd parte da solo e prova a mandare email a root: senza /usr/bin/mail riempie il journal di errori critici.
   # I controlli SMART li fa il timer Zaick, quindi smartd installato da qui viene spento (riattivabile a mano).
   systemctl disable --now smartmontools.service >/dev/null 2>&1 && printf '%s\n' 'smartd disattivato: i controlli SMART li fa Zaick (riattiva con: systemctl enable --now smartmontools)'
  else printf '%s\n' 'smartctl assente: installa smartmontools per i dati SMART' >&2; fi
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
printf '%s\n' "Installato. Tra 2 minuti verifica con: ${ZAICK_CHECK:-sudo sh check.sh}"
