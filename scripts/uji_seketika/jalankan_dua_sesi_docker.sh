#!/usr/bin/env bash
# DS-T14 — jalankan scripts/uji_seketika/dua_sesi.js di kontainer uji kn-uji-pw:1 (Node 22 + Playwright 1.49.1 + mongosh;
# dibangun dari docs/pelatihan/2026-11-18_keuangan/uji/rekonsiliasi/docker/Dockerfile) terhadap tumpukan dev kn-dev.
#
#   export MSYS_NO_PATHCONV=1            # Git Bash di Windows
#   bash scripts/uji_seketika/jalankan_dua_sesi_docker.sh
#
# * Peramban di kontainer membuka frontend dev KN_FE (bawaan kn-uji-frontend) di http://localhost:3000. Bundelnya memanggil
#   backend di http://localhost:<KN_FE_BACKEND_PORT> (REACT_APP_BACKEND_URL kontainer itu; bawaan 8063) — port itu
#   DITERUSKAN ke backend KN_BE (bawaan kn-dev-backend-1, basis data test_database) supaya peramban, API uji, dan restart
#   memakai backend yang sama. CORS backend itu mengizinkan http://localhost:3000.
# * Langkah restart: dua_sesi.js menulis <KN_HASIL>/minta_restart; skrip ini (di host) menjalankan
#   `docker compose -f docker-compose.dev.yml restart backend` lalu menulis kode keluarnya ke <KN_HASIL>/restart_selesai.
# * Hasil: <KN_HASIL>/dua_sesi.json (+ tangkapan layar bila galat). Bawaan KN_HASIL = .work/uji_seketika (diabaikan git).
set -u
REPO="$(cd "$(dirname "$0")/../.." && pwd)"
export MSYS_NO_PATHCONV=1
HASIL="${KN_HASIL:-$REPO/.work/uji_seketika}"
FE="${KN_FE:-kn-uji-frontend}"
BE="${KN_BE:-kn-dev-backend-1}"
FE_BE_PORT="${KN_FE_BACKEND_PORT:-8063}"
mkdir -p "$HASIL"
rm -f "$HASIL/minta_restart" "$HASIL/restart_selesai" "$HASIL/restart_waktu"

docker run --rm --name kn-ds-dua-sesi --network "${KN_NET:-kn-dev_default}" \
  -v "$REPO:/work" -v "$HASIL:/hasil" \
  -e KN_HASIL=/hasil \
  -e KN_TERUSKAN="3000=$FE:3000,$FE_BE_PORT=$BE:8001,8001=$BE:8001" \
  -e KN_MONGO_URL="mongodb://mongo:27017/${KN_DB:-test_database}" \
  -e KN_TANPA_RESTART="${KN_TANPA_RESTART:-}" \
  -w /work/scripts/uji_seketika "${KN_IMG:-kn-uji-pw:1}" \
  node dua_sesi.js &
PID=$!

while kill -0 "$PID" 2>/dev/null; do
  if [ -f "$HASIL/minta_restart" ]; then
    rm -f "$HASIL/minta_restart"
    echo "== runner host: docker compose -f docker-compose.dev.yml restart backend"
    (cd "$REPO" && docker compose -f docker-compose.dev.yml restart backend)
    KODE_RESTART=$?
    docker inspect "$BE" --format '{{.State.FinishedAt}} {{.State.StartedAt}}' > "$HASIL/restart_waktu" 2>/dev/null
    echo "$KODE_RESTART" > "$HASIL/restart_selesai"
  fi
  sleep 0.2
done
wait "$PID"
KODE=$?
echo "== dua_sesi.js keluar dengan kode $KODE; rincian $HASIL/dua_sesi.json"
exit "$KODE"
