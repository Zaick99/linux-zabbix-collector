#!/bin/sh
# Zaick Linux: downloads the latest release, checks its hash and installs the collector.
#   curl -fsSL https://github.com/Zaick99/linux-zabbix-collector/releases/latest/download/get.sh | sudo sh
set -eu
PATH=/usr/sbin:/usr/bin:/sbin:/bin; export PATH
URL=https://github.com/Zaick99/linux-zabbix-collector/releases/latest/download
PKG=linux-zabbix-collector.tar.gz

die() { printf '%s\n' "$*" >&2; exit 1; }

usage() {
 printf '%s\n' "Usage: curl -fsSL $URL/get.sh | sudo sh -s -- [options]" \
  '  (none)           installs or updates the collector, with system log reading' \
  '  --with-hardware  adds SMART, disk temperatures, LVM and Ceph (physical hosts only)' \
  '  --nas            for NAS: the exported folders count, not full data disks' \
  '  --no-journal     does not let the collector read the system logs' \
  '  --check          checks that collection works' \
  '  --uninstall      removes the collector, keeps configuration and data' \
  '  --purge          also removes configuration and local data'
}

fetch() {
 if command -v curl >/dev/null; then curl -fsSL --retry 3 -o "$2" "$1"
 elif command -v wget >/dev/null; then wget -qO "$2" "$1"
 else die 'curl or wget is required'; fi || die "Download failed: $1"
}

# Everything in a function: if the download stops halfway, sh runs nothing.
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
   *) usage >&2; die "Unknown option: $arg";;
  esac
 done
 [ "$(uname -s)" = Linux ] || die 'This script only works on Linux'
 [ "$(id -u)" = 0 ] || die 'Root permissions are required: use sudo sh'
 for c in tar gzip sha256sum; do command -v "$c" >/dev/null || die "Command $c is missing"; done

 TMP=$(mktemp -d); trap 'rm -rf "$TMP"' EXIT; trap 'exit 1' HUP INT TERM
 cd "$TMP"
 fetch "$URL/$PKG" "$PKG"
 fetch "$URL/SHA256SUMS" SHA256SUMS
 grep " $PKG\$" SHA256SUMS > pkg.sum || die "Hash of $PKG missing from SHA256SUMS"
 sha256sum -c pkg.sum >/dev/null || die 'Hash does not match: package discarded'
 tar -xzf "$PKG" --no-same-owner
 cd linux-zabbix-collector

 # stdin is the script itself (curl | sh): child commands must not read it.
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
