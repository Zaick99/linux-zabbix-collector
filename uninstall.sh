#!/bin/sh
# Zaick Linux: rimozione. --purge cancella anche configurazione e dati locali.
set -eu
PATH=/usr/sbin:/usr/bin:/sbin:/bin; export PATH
[ "$(id -u)" = 0 ] || { printf '%s\n' 'Richiesto root' >&2; exit 1; }
for t in zaick-fast zaick-slow zaick-linux-hardware zaick-linux-docker; do
 systemctl disable --now "$t.timer" >/dev/null 2>&1 || true
 rm -f "/etc/systemd/system/$t.timer" "/etc/systemd/system/$t.service"
done
rm -rf /etc/systemd/system/zaick-fast.service.d /usr/local/lib/zaick-linux
systemctl daemon-reload
if [ "${1:-}" = --purge ]; then rm -rf /etc/zaick-linux /var/lib/zaick-linux /run/zaick-linux; fi
printf '%s\n' 'Zaick Linux rimosso.'
