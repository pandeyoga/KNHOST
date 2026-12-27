#!/usr/bin/env bash
# Pengait Stop: agen belum boleh berkata selesai selama pemeriksa cepatnya merah. Keluar 2 = agen melanjutkan dengan pesan di bawah.
cd "$CLAUDE_PROJECT_DIR" || exit 0
grep -q '"stop_hook_active": *true' <(cat) && exit 0   # sudah pernah ditahan sekali; jangan berputar
git status --porcelain -- backend frontend/src | grep -q . || exit 0
python3 scripts/guardrails/satu_pintu/jalankan_semua.py --hanya pekerjaan,penjaga > /tmp/satu_pintu.out 2>&1 && exit 0
{ echo "Belum selesai: pemeriksa satu pintu merah."; grep -a '✗' /tmp/satu_pintu.out | head -8; } >&2
exit 2
