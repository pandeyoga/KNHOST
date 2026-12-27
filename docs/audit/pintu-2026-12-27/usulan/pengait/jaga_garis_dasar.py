#!/usr/bin/env python3
"""Pengait PreToolUse: garis dasar pemeriksa tidak boleh disunting tangan. Keluar 2 = ditolak, alasannya dibaca agen."""
import json
import sys

d = json.load(sys.stdin)
p = str((d.get("tool_input") or {}).get("file_path") or "").replace("\\", "/")
if "/guardrails/baselines/" in p:
    print("Garis dasar hanya boleh menyusut, lewat `python scripts/guardrails/verify_satu_pintu.py --rapikan`. Yang BARU diperbaiki di kodenya. Bila memang harus dikecualikan, "
          "berhenti dan tanyakan pemilik dalam kata sehari-hari; jawabannya ditulis di registri (izin atau disetujui_pemilik).", file=sys.stderr)
    sys.exit(2)
