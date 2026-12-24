#!/usr/bin/env python3
"""Tulis `frontend/src/utils/kamusStatus.json` dari kamus status server (`backend/doc_status_registry.py`).

Pakai: python scripts/buat_kamus_status.py        (tanpa basis data)
Penjaga INV-STATUS-01 (`scripts/guardrails/verify_pintu_status.py`) merah bila berkasnya tertinggal dari kamus server.
"""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
import doc_status_registry as kamus  # noqa: E402

BERKAS = ROOT / "frontend" / "src" / "utils" / "kamusStatus.json"


def isi() -> str:
    return json.dumps(kamus.kamus_layar(), ensure_ascii=False, indent=2) + "\n"


if __name__ == "__main__":
    BERKAS.write_text(isi(), encoding="utf-8", newline="\n")
    print(f"ditulis: {BERKAS.relative_to(ROOT)}")
