#!/usr/bin/env bash
# DS-T19 — bukti perluasan RFID "data seketika" terhadap tumpukan dev kn-dev (rencana Task 19 Step 1–2):
#   1) data uji ber-penanda UJI_DS_RFID (rfid_data_uji.py siapkan, di kontainer backend dev);
#   2) uji dua sesi RFID (rfid_dua_sesi.js, image kn-uji-pw:1, port seperti jalankan_dua_sesi_docker.sh);
#   3) SJ uji + uji beban 20 lintasan ×2 seri (rfid_beban.py, di kontainer backend dev);
#   4) SELALU: bersihkan per id + cari sisa penanda (baca-saja).
#
#   export MSYS_NO_PATHCONV=1            # Git Bash di Windows
#   bash scripts/uji_seketika/jalankan_rfid_docker.sh [semua|dua-sesi|beban]
#
# Hasil di <KN_HASIL> (bawaan .work/uji_seketika, diabaikan git): rfid_dua_sesi.json, rfid_beban.json,
# rfid_data_uji.json.selesai-<t> (catatan pembersihan), rfid_jejak.json.
set -u
REPO="$(cd "$(dirname "$0")/../.." && pwd)"
export MSYS_NO_PATHCONV=1
MODE="${1:-semua}"
HASIL="${KN_HASIL:-$REPO/.work/uji_seketika}"
FE="${KN_FE:-kn-uji-frontend}"
BE="${KN_BE:-kn-dev-backend-1}"
FE_BE_PORT="${KN_FE_BACKEND_PORT:-8063}"
DATA_BE=/app/.work/uji_seketika/rfid_data_uji.json     # jalur di kontainer backend (repo = /app)
PY="docker exec $BE python /app/scripts/uji_seketika/rfid_data_uji.py"
mkdir -p "$HASIL"

$PY siapkan --data "$DATA_BE" || exit 1
bersih() {
  echo "== bersihkan data uji (per id)"
  $PY bersihkan --data "$DATA_BE"
  echo "== sisa penanda/id uji (baca-saja; audit_logs = jejak yang disengaja)"
  $PY jejak --data "$DATA_BE" | tee "$HASIL/rfid_jejak.json"
}
trap bersih EXIT

KODE=0
if [ "$MODE" = "semua" ] || [ "$MODE" = "dua-sesi" ]; then
  docker run --rm --name kn-ds19-rfid --network "${KN_NET:-kn-dev_default}" \
    -v "$REPO:/work" -v "$HASIL:/hasil" \
    -e KN_HASIL=/hasil -e KN_DATA=/hasil/rfid_data_uji.json \
    -e KN_API_LANGSUNG="http://$BE:8001/api" \
    -e KN_TERUSKAN="3000=$FE:3000,$FE_BE_PORT=$BE:8001,8001=$BE:8001" \
    -e KN_MONGO_URL="mongodb://mongo:27017/${KN_DB:-test_database}" \
    -w /work/scripts/uji_seketika "${KN_IMG:-kn-uji-pw:1}" \
    node rfid_dua_sesi.js
  KODE=$?
  echo "== rfid_dua_sesi.js keluar dengan kode $KODE; rincian $HASIL/rfid_dua_sesi.json"
fi
if [ "$MODE" = "semua" ] || [ "$MODE" = "beban" ]; then
  $PY sj --data "$DATA_BE" || exit 1
  docker exec "$BE" python /app/scripts/uji_seketika/rfid_beban.py --data "$DATA_BE" \
    --api http://127.0.0.1:8001/api --out /app/.work/uji_seketika/rfid_beban.json
  K2=$?
  echo "== rfid_beban.py keluar dengan kode $K2; rincian $HASIL/rfid_beban.json"
  [ "$KODE" = 0 ] && KODE=$K2
fi
exit "$KODE"
