#!/bin/bash
# jalur.sh siapkan            bekukan data acuan sebagai pg_dasar (sekali)
# jalur.sh nyala <n> [ui]     server jalur n: port 82n0, basis data uji_pgn; "ui" = sajikan layar jadi di port 92n0
# jalur.sh mati <n>           matikan jalur n
set -u; D=$(cd "$(dirname "$0")" && pwd); AKAR=$(cd "$D/../../../.." && pwd); T=${KN_JALUR:?isi KN_JALUR = folder kerja sementara}; mkdir -p $T
echo 500 > /proc/self/oom_score_adj 2>/dev/null
salin() { docker exec kn-mongo sh -c "mongodump --quiet --db $1 --archive | mongorestore --quiet --archive --nsFrom '$1.*' --nsTo '$2.*'"; }
isi() { docker exec kn-mongo mongosh --quiet --eval "db.getSiblingDB('$1').users.estimatedDocumentCount()"; }
case "$1" in
siapkan) [ "$(isi pg_dasar)" = 0 ] && salin "${2:-audit_ui}" pg_dasar; echo "pg_dasar: $(isi pg_dasar) pengguna";;
mati) [ -f $T/be.$2.pid ] && kill $(cat $T/be.$2.pid) 2>/dev/null; [ -f $T/ui.$2.pid ] && kill $(cat $T/ui.$2.pid) 2>/dev/null; rm -f $T/be.$2.pid $T/ui.$2.pid; echo mati $2;;
nyala) n=$2; P=$((8200+10*n)); DB=uji_pg$n; F=$((P+1000)); [ "$(isi $DB)" = 0 ] && salin pg_dasar $DB; "$0" mati $n >/dev/null
  set -a; . $KN_ENV; set +a; cd $AKAR/backend; export PATH=$KN_VENV/bin:$PATH TZ=Asia/Jakarta DB_NAME=$DB KN_DISABLE_SCHEDULER=1 PYTHONPYCACHEPREFIX=$T/pyc LOCAL_STORAGE_DIR=$T/unggah.$n CORS_ORIGINS="http://127.0.0.1:$F"
  mkdir -p $T/unggah.$n; setsid nohup uvicorn server:app --host 127.0.0.1 --port $P --log-level warning > $T/be.$n.log 2>&1 < /dev/null & echo $! > $T/be.$n.pid
  for i in $(seq 1 360); do [ "$(curl -s -o /dev/null -w '%{http_code}' http://127.0.0.1:$P/api/)" = 200 ] && break; sleep 0.5; done
  [ "$(curl -s -o /dev/null -w '%{http_code}' http://127.0.0.1:$P/api/)" = 200 ] || { tail -5 $T/be.$n.log; exit 1; }
  [ "${3:-}" = ui ] && { setsid nohup python3 $KN_SAJIKAN $KN_LAYAR $F $P > /dev/null 2>&1 < /dev/null & echo $! > $T/ui.$n.pid; }
  echo "jalur $n siap: http://127.0.0.1:$P/api basis data $DB${3:+ , layar http://127.0.0.1:$F}";;
esac
