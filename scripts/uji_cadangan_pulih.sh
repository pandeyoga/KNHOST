#!/usr/bin/env bash
# uji_cadangan_pulih.sh — latihan cadangan dan pemulihan (deploy/backup.sh) di salinan sekali pakai.
#   bash scripts/uji_cadangan_pulih.sh
# Memakai kontainer dan volume sendiri berawalan `uji-cadangan`; TIDAK menyentuh kontainer `kn-*` maupun datanya.
# Butuh Docker dan image mongo:7 (dipakai juga sebagai pengganti wadah backend: yang diuji hanya volume fotonya).
set -uo pipefail
REPO="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
KERJA="$(mktemp -d)"
A="$KERJA/app"; D="$A/deploy"; B="$D/backups"
mkdir -p "$D"; cp "$REPO/deploy/backup.sh" "$D/backup.sh"
printf 'DB_NAME=uji_cadangan\n' > "$D/.env"
cat > "$D/docker-compose.yml" <<'Y'
name: uji-cadangan
services:
  mongo:
    image: mongo:7
    command: ["mongod", "--quiet", "--wiredTigerCacheSizeGB", "0.25"]
  backend:
    image: mongo:7
    entrypoint: ["sleep", "infinity"]
    volumes: ["uploads:/data/uploads"]
volumes:
  uploads:
Y
C() { docker compose --env-file "$D/.env" -f "$D/docker-compose.yml" "$@"; }
bersih() { C down -v --remove-orphans >/dev/null 2>&1; rm -rf "$KERJA"; }
trap bersih EXIT
MERAH=0
cek() { if [ "$2" = "$3" ]; then printf ' OK    %s\n' "$1"; else printf ' GAGAL %s (harap "%s", dapat "%s")\n' "$1" "$2" "$3"; MERAH=1; fi; }
db() { C exec -T mongo mongosh --quiet uji_cadangan --eval "$1" | tail -1 | tr -d '\r'; }
foto() { C exec -T backend sh -c "cat /data/uploads/$1 2>/dev/null || echo TIDAK-ADA" | tr -d '\r'; }
isi_awal() {
  db 'db.nota.drop(); db.nota.insertOne({_id:1, isi:"awal"}); 1' >/dev/null
  C exec -T backend sh -c 'rm -rf /data/uploads/* && mkdir -p /data/uploads/bukti && echo foto-awal > /data/uploads/bukti/a.jpg && echo lampiran > "/data/uploads/surat jalan.pdf"'
}
rusak() {
  db 'db.nota.updateOne({_id:1},{$set:{isi:"rusak"}}); 1' >/dev/null
  C exec -T backend sh -c 'rm -rf /data/uploads/bukti "/data/uploads/surat jalan.pdf"; echo baru > /data/uploads/sesudah.jpg'
}
C up -d >/dev/null 2>&1 || { echo "wadah uji tidak menyala"; exit 1; }
for _ in $(seq 60); do [ "$(db 'db.adminCommand("ping").ok' 2>/dev/null)" = 1 ] && break; sleep 1; done

echo "== 1. Cadangan lengkap lalu pulih"
isi_awal; rm -rf "$B"
bash "$D/backup.sh" > "$KERJA/log" 2>&1; cek "cadangan selesai tanpa galat" 0 $?
ARSIP="$(ls "$B"/uji_cadangan-*.archive.gz 2>/dev/null | head -1)"; FOTO="$(ls "$B"/uploads-*.tar.gz 2>/dev/null | head -1)"
cek "arsip foto terbentuk" ada "$([ -n "$FOTO" ] && echo ada || echo tidak)"
cek "tidak ada berkas setengah jadi" 0 "$(find "$B" -name '*.sementara' | wc -l)"
rusak
(cd "$A" && bash deploy/backup.sh restore "deploy/backups/$(basename "$ARSIP")") > "$KERJA/log" 2>&1; cek "pemulihan selesai tanpa galat" 0 $?
cek "data kembali" awal "$(db 'db.nota.findOne().isi')"
cek "foto kembali" foto-awal "$(foto bukti/a.jpg)"
cek "lampiran bernama spasi kembali" lampiran "$(foto '"surat jalan.pdf"')"
cek "foto yang diunggah sesudah cadangan tidak terhapus" baru "$(foto sesudah.jpg)"

echo "== 2. Arsip foto hilang atau rusak: berhenti sebelum menyentuh data"
rusak; SIMPAN="$KERJA/foto-simpan.gz"; [ -n "$FOTO" ] && mv "$FOTO" "$SIMPAN"
bash "$D/backup.sh" restore "$ARSIP" > "$KERJA/log" 2>&1; cek "tanpa arsip foto ditolak" 1 $?
cek "data belum disentuh" rusak "$(db 'db.nota.findOne().isi')"
FOTO="${FOTO:-$B/uploads-x.tar.gz}"; head -c 60 "$ARSIP" > "$FOTO"
bash "$D/backup.sh" restore "$ARSIP" > "$KERJA/log" 2>&1; cek "arsip foto rusak ditolak" 1 $?
cek "data belum disentuh" rusak "$(db 'db.nota.findOne().isi')"
bash "$D/backup.sh" restore "$ARSIP" --tanpa-foto > "$KERJA/log" 2>&1; cek "--tanpa-foto memulihkan data saja" 0 $?
cek "data kembali" awal "$(db 'db.nota.findOne().isi')"
head -c 60 "$ARSIP" > "$B/uji_cadangan-2020-01-01_0000.archive.gz"; rusak
bash "$D/backup.sh" restore "$B/uji_cadangan-2020-01-01_0000.archive.gz" --tanpa-foto > "$KERJA/log" 2>&1; cek "arsip data rusak ditolak" 1 $?
cek "data belum disentuh" rusak "$(db 'db.nota.findOne().isi')"

echo "== 3. Cadangan foto gagal: berisik, arsip lama tidak dibuang"
rm -rf "$B"; mkdir -p "$B"; for f in uji_cadangan-2020-01-01_0000.archive.gz uploads-2020-01-01_0000.tar.gz; do echo lama > "$B/$f"; touch -d '30 days ago' "$B/$f"; done
C rm -sf backend >/dev/null 2>&1
bash "$D/backup.sh" > "$KERJA/log" 2>&1; cek "kode keluar bukan nol" 1 $?
cek "log menyebut GAGAL dan foto" ya "$(grep -qi 'GAGAL.*foto' "$KERJA/log" && echo ya || echo tidak)"
cek "arsip data hari ini tetap ada" 1 "$(find "$B" -name 'uji_cadangan-*.archive.gz' -mtime -1 | wc -l)"
cek "arsip lama tidak dibuang" 2 "$(find "$B" -mtime +14 -name '*.gz' | wc -l)"
C up -d backend >/dev/null 2>&1
bash "$D/backup.sh" > "$KERJA/log" 2>&1; cek "sesudah pulih cadangan berhasil lagi" 0 $?
cek "arsip lewat 14 hari dibuang" 0 "$(find "$B" -mtime +14 -name '*.gz' | wc -l)"

[ "$MERAH" = 0 ] && echo "HIJAU: cadangan dan pemulihan lengkap" || { echo "MERAH"; tail -5 "$KERJA/log"; }
exit "$MERAH"
