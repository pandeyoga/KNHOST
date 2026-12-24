#!/usr/bin/env bash
# backup.sh — cadangan database KN + foto/lampiran ke deploy/backups/, simpan 14 hari (cron harian 02:30).
#   bash deploy/backup.sh                                   → cadangkan sekarang
#   bash deploy/backup.sh restore <arsip .archive.gz>       → pulihkan data BESERTA foto dari cadangan yang sama
#   bash deploy/backup.sh restore <arsip> --tanpa-foto      → pulihkan data saja (arsip fotonya memang tidak ada)
# Dua arsip satu cadangan berbagi cap waktu: <db>-YYYY-MM-DD_HHMM.archive.gz dan uploads-YYYY-MM-DD_HHMM.tar.gz.
# Yang gagal selalu bersuara (kode keluar 1 + baris "GAGAL"); arsip lama hanya dibuang sesudah cadangan baru lengkap.
# Latihan pulih di salinan: bash scripts/uji_cadangan_pulih.sh
set -euo pipefail
APP_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
ENV_FILE="$APP_DIR/deploy/.env"
DEST="$APP_DIR/deploy/backups"
KEEP_DAYS=14
compose() { docker compose --env-file "$ENV_FILE" -f "$APP_DIR/deploy/docker-compose.yml" "$@"; }
gagal() { printf '%s GAGAL: %s\n' "$(date '+%F %T')" "$*" >&2; exit 1; }
DB_NAME="$(grep '^DB_NAME=' "$ENV_FILE" | cut -d= -f2)"

# tar atas volume foto backend, lewat wadah sekali pakai dari image backend sendiri: tidak perlu mengunduh image lain,
# dan tetap jalan walaupun backend sedang berhenti.
tar_foto() {
  local id
  id="$(compose ps -a -q backend | head -1)"
  [ -n "$id" ] || { echo "wadah backend tidak ditemukan" >&2; return 2; }
  docker run --rm -i --network none --user 0 --volumes-from "$id" --entrypoint tar \
    "$(docker inspect -f '{{.Image}}' "$id")" "$@"
}
# Arsip utuh sampai akhir? (cadangan yang terpotong karena disk penuh tetap punya nama dan ukuran)
utuh() { [ -s "$1" ] && gzip -t "$1" 2>/dev/null; }
jumlah_foto() { tar -tzf "$1" | grep -vc '/$' || true; }

if [ "${1:-}" = "restore" ]; then
  FILE="${2:?berkas arsip wajib}"
  utuh "$FILE" || gagal "arsip data tidak ada atau rusak: $FILE. Tidak ada yang diubah."
  if [ "${3:-}" != "--tanpa-foto" ]; then
    CAP="$(basename "$FILE" .archive.gz | grep -oE '[0-9]{4}-[0-9]{2}-[0-9]{2}_[0-9]{4}$' || true)"
    FOTO="$(dirname "$FILE")/uploads-$CAP.tar.gz"
    { utuh "$FOTO" && tar -tzf "$FOTO" >/dev/null 2>&1; } || gagal "arsip foto tidak ada atau rusak: $FOTO. Tidak ada yang diubah.
      Pilih cadangan lain, atau pulihkan data saja: bash deploy/backup.sh restore $FILE --tanpa-foto"
    # Foto lebih dulu karena hanya menambah atau mengganti; foto yang diunggah sesudah cadangan tidak dihapus.
    echo "==> pulihkan $(jumlah_foto "$FOTO") foto/lampiran dari $FOTO"
    tar_foto -xzf - -C /data < "$FOTO" || gagal "foto tidak bisa dipulihkan. Data belum diubah."
  fi
  echo "==> pulihkan $FILE → db $DB_NAME (data lama DITIMPA)"
  compose exec -T mongo mongorestore --archive --gzip --drop --nsInclude="$DB_NAME.*" < "$FILE" \
    || gagal "data tidak pulih seluruhnya. Ulangi perintah ini sebelum aplikasi dipakai."
  echo "selesai"; exit 0
fi

mkdir -p "$DEST"
STAMP="$(date +%F_%H%M)"
OUT="$DEST/${DB_NAME}-$STAMP.archive.gz"
FOTO="$DEST/uploads-$STAMP.tar.gz"
trap 'rm -f "$OUT.sementara" "$FOTO.sementara"' EXIT

# Data dulu, baru foto: setiap foto yang disebut data pada saat itu pasti sudah ada di volume.
{ compose exec -T mongo mongodump --quiet --db "$DB_NAME" --archive --gzip > "$OUT.sementara" && utuh "$OUT.sementara"; } \
  || gagal "data tidak tercadangkan (cek ruang disk dan wadah mongo). Arsip lama tidak dibuang."
mv -f "$OUT.sementara" "$OUT"
cp -f "$ENV_FILE" "$DEST/.env.last" && chmod 600 "$DEST/.env.last"

# tar keluar 1 = ada berkas berubah selagi dibaca (aplikasi tetap jalan); arsipnya sah. 2 ke atas = gagal.
RC=0; tar_foto -czf - -C /data uploads > "$FOTO.sementara" || RC=$?
{ [ "$RC" -le 1 ] && utuh "$FOTO.sementara"; } \
  || gagal "foto dan lampiran TIDAK tercadangkan (cek ruang disk dan wadah backend). Data tersimpan di $OUT. Arsip lama tidak dibuang."
mv -f "$FOTO.sementara" "$FOTO"

find "$DEST" \( -name "*.archive.gz" -o -name "uploads-*.tar.gz" \) -mtime +$KEEP_DAYS -delete
echo "$(date '+%F %T') backup OK → $OUT ($(du -h "$OUT" | cut -f1)) + $(jumlah_foto "$FOTO") foto/lampiran ($(du -h "$FOTO" | cut -f1))"
