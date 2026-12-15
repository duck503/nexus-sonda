#!/usr/bin/env bash
set -euo pipefail

MNT=""
for d in /media/"$USER"/nexus /run/media/"$USER"/nexus /mnt/nexus; do
  [ -d "$d" ] && MNT="$d" && break
done

if [ -z "$MNT" ]; then
  MNT=$(lsblk -rn -o LABEL,MOUNTPOINT 2>/dev/null | awk '$1=="nexus" && $2!="" {print $2; exit}')
fi

if [ -z "$MNT" ] || [ ! -d "$MNT" ]; then
  echo "Volumen 'nexus' no montado. Conecta el disco PS2 o móntalo primero." >&2
  exit 1
fi

REMOVED=0
for pattern in ".Trash-*" ".Trashes" ".fseventsd" "System Volume Information"; do
  for target in "$MNT"/$pattern; do
    if [ -e "$target" ]; then
      rm -rf -- "$target"
      REMOVED=$((REMOVED + 1))
    fi
  done
done

sync -f "$MNT"
echo "Limpieza completada en $MNT ($REMOVED elemento(s) eliminados)."
