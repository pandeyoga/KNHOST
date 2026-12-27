#!/usr/bin/env python3
"""INV-NAMA-01 — setiap nama yang dipakai layar memang ada (diimpor atau dibuat) di berkasnya.

Nama yang lupa diimpor lolos build produksi dan lolos uji yang tidak melewati barisnya, lalu mengganti seluruh layar dengan
"gagal ditampilkan" begitu orang sampai ke sana. Kejadian: 27 Des 2026, jendela SPK QC pesanan yang sudah selesai (`can`).
Pemeriksanya ESLint proyek sendiri (`frontend/eslint.config.mjs`, aturan `no-undef` dan aturan kesalahan nyata lain).

  python scripts/guardrails/verify_nama_layar.py              # semua berkas frontend/src
  python scripts/guardrails/verify_nama_layar.py --self-test  # bukti-merah
"""
import json
import shutil
import subprocess
import sys
from pathlib import Path

FRONTEND = Path(__file__).resolve().parents[2] / "frontend"
ESLINT = FRONTEND / "node_modules" / "eslint" / "bin" / "eslint.js"
# Berkas uji tidak dikirim ke peramban, dan nama yang hilang di sana langsung memerahkan ujinya sendiri.
BUKAN_LAYAR = ["--ignore-pattern", "**/__tests__/**", "--ignore-pattern", "**/*.test.js", "--ignore-pattern", "**/*.test.jsx"]


def periksa(argumen, masukan=None):
    """→ [(berkas, baris, aturan, pesan)] kesalahan (bukan peringatan) dari ESLint; galat alatnya sendiri dilempar."""
    p = subprocess.run([shutil.which("node"), str(ESLINT), "--quiet", "--format", "json", *argumen], cwd=FRONTEND, input=masukan,
                       capture_output=True, text=True, timeout=600)
    if p.returncode not in (0, 1):
        raise RuntimeError((p.stderr or p.stdout).strip()[:800])
    return [(f["filePath"].replace(f"{FRONTEND}/", ""), m.get("line", 0), m.get("ruleId") or "sintaks", m["message"]) for f in json.loads(p.stdout) for m in f["messages"]]


def self_test() -> int:
    def temuan(isi, berkas="src/features/contoh/Contoh.jsx"):
        return [a for _, _, a, _ in periksa(["--stdin", "--stdin-filename", berkas], isi)]
    kasus = {
        "nama yang lupa diimpor tertangkap": temuan("export const boleh = (u) => can(u, 'inspection', 'create');\n") == ["no-undef"],
        "komponen yang lupa diimpor tertangkap": "react/jsx-no-undef" in temuan("export default function A() { return <Button />; }\n"),
        "nama yang diimpor, lokal, atau milik peramban lolos": temuan(
            "import { can } from '../../config/roles';\nexport const f = (u) => { const x = window.innerWidth; return can(u, 'a', 'b') && x > document.title.length; };\n") == [],
        "nama uji hanya sah di berkas uji": temuan("jest.fn();\n") == ["no-undef"] and temuan("jest.fn();\n", "src/features/contoh/__tests__/a.test.js") == [],
    }
    for nama, benar in kasus.items():
        print(f"  {'✓' if benar else '✗'} {nama}")
    return 0 if all(kasus.values()) else 1


def main() -> int:
    if not shutil.which("node") or not ESLINT.exists():
        print("LEWAT: node atau ESLint tidak terpasang di sini, jadi nama yang dipakai layar TIDAK diperiksa.")
        return 0
    if "--self-test" in sys.argv:
        return self_test()
    salah = periksa([*BUKAN_LAYAR, "src"])
    for berkas, baris, aturan, pesan in salah:
        print(f"  ✗ frontend/{berkas}:{baris}  {pesan} [{aturan}]")
    print(f"INV-NAMA-01: {'GAGAL, ' + str(len(salah)) + ' nama atau kesalahan' if salah else 'LULUS, semua nama yang dipakai layar ada di berkasnya'}.")
    return 1 if salah else 0


if __name__ == "__main__":
    sys.exit(main())
