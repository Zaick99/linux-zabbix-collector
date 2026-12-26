#!/bin/sh
# Zaick Linux: scarica l'ultima release, ne verifica l'hash e installa il collector.
#   curl -fsSL https://github.com/Zaick99/linux-zabbix-collector/releases/latest/download/get.sh | sudo sh
set -eu
PATH=/usr/sbin:/usr/bin:/sbin:/bin; export PATH
URL=https://github.com/Zaick99/linux-zabbix-collector/releases/latest/download
PKG=linux-zabbix-collector.tar.gz

die() { printf '%s\n' "$*" >&2; exit 1; }

usage() {
 printf '%s\n' "Uso: curl -fsSL $URL/get.sh | sudo sh -s -- [opzioni]" \
  '  (nessuna)        installa o aggiorna il collector, con lettura dei log di sistema' \
  '  --with-hardware  aggiunge SMART, temperature dischi, LVM e Ceph (solo host fisici)' \
  '  --nas            per i NAS: contano le cartelle esportate, non i dischi dati pieni' \
  '  --no-journal     non concede al collector la lettura dei log di sistema' \
  '  --check          controlla che la raccolta funzioni' \
  '  --uninstall      rimuove il collector, conserva configurazione e dati' \
  '  --purge          rimuove anche configurazione e dati locali'
}

fetch() {
 if command -v curl >/dev/null; then curl -fsSL --retry 3 -o "$2" "$1"
 elif command -v wget >/dev/null; then wget -qO "$2" "$1"
 else die 'Serve curl o wget'; fi || die "Download non riuscito: $1"
}

# Tutto in una funzione: se il download si interrompe a metà, sh non esegue nulla.
main() {
 ACTION=install; JOURNAL=--with-journal; HARDWARE=; NAS=
 for arg in "$@"; do
  case "$arg" in
   --help|-h) usage; exit 0;;
   --with-hardware) HARDWARE=--with-hardware;;
   --nas) NAS=--nas;;
   --with-journal) JOURNAL=--with-journal;;
   --no-journal) JOURNAL=;;
   --check) ACTION=check;;
   --uninstall) ACTION=uninstall;;
   --purge) ACTION=purge;;
   *) usage >&2; die "Opzione sconosciuta: $arg";;
  esac
 done
 [ "$(uname -s)" = Linux ] || die 'Questo script funziona solo su Linux'
 [ "$(id -u)" = 0 ] || die 'Servono i permessi di root: usa sudo sh'
 for c in tar gzip sha256sum; do command -v "$c" >/dev/null || die "Manca il comando $c"; done

 TMP=$(mktemp -d); trap 'rm -rf "$TMP"' EXIT; trap 'exit 1' HUP INT TERM
 cd "$TMP"
 fetch "$URL/$PKG" "$PKG"
 fetch "$URL/SHA256SUMS" SHA256SUMS
 grep " $PKG\$" SHA256SUMS > pkg.sum || die "Hash di $PKG assente in SHA256SUMS"
 sha256sum -c pkg.sum >/dev/null || die 'Hash non corrispondente: pacchetto scartato'
 tar -xzf "$PKG" --no-same-owner
 cd linux-zabbix-collector

 # Lo stdin è lo script stesso (curl | sh): i comandi figli non devono leggerlo.
 case "$ACTION" in
  install)
   DEBIAN_FRONTEND=noninteractive; export DEBIAN_FRONTEND
   ZAICK_CHECK="curl -fsSL $URL/get.sh | sudo sh -s -- --check"; export ZAICK_CHECK
   # shellcheck disable=SC2086
   sh install.sh $JOURNAL $HARDWARE $NAS </dev/null;;
  check) sh check.sh </dev/null;;
  uninstall) sh uninstall.sh </dev/null;;
  purge) sh uninstall.sh --purge </dev/null;;
 esac
}

main "$@"
