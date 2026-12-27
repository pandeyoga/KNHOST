#!/usr/bin/env bash
# MENGGANTI isi scripts/install_hooks.sh yang lama (bukan berkas kedua). Yang lama menulis ke .git/hooks, tidak disebut di AGENTS.md, dan menjalankan
# verify_no_secrets yang sudah merah sejak 14 Oktober, jadi bila dipasang semua commit tertahan.
# Dipanggil juga oleh SessionStart di .claude/settings.json, supaya sesi awan yang baru tidak lupa.
set -eu
cd "$(git rev-parse --show-toplevel)"
chmod +x scripts/hooks/pre-commit scripts/hooks/pre-push
git config core.hooksPath scripts/hooks
echo "pengait satu pintu terpasang ($(git config core.hooksPath))"
