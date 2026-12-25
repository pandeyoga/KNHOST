#!/usr/bin/env python3
"""INV-SAMAR-BERKAS-01 (G5-D) — berkas unduhan dan cetakan memuat kode/nama barang seperti terlihat pembacanya, lewat satu pintu.

`services/samar_berkas.py` menyamarkan CSV, Excel, dan halaman cetak dari SEMUA rute (dipanggil `redaksi_respons`), jadi unduhan baru
ikut dengan sendirinya. Yang tidak bisa ditangani di sana harus tertangkap di sini.

MERAH bila di `backend/routers/**` atau `backend/services/**`:
  · `cetak_pdf.buat` tidak lagi memanggil `await html_terlihat(…)` sebelum mengantrekan (PDF tidak bisa disamarkan sesudah jadi);
  · mesin PDF atau antreannya (`render_pdf`, `antrekan`) dipakai langsung, jadi melewati `cetak_pdf.buat`;
  · PDF dibuat pustaka lain di luar `pdf_engine.py`, kecuali tertulis di `PDF_LAIN` dengan alasannya;
  · jawaban berjenis berkas yang tidak dikenal pintu ini (mis. Word, ZIP, teks biasa): tambahkan penyamarnya dulu;
  · pintunya sendiri tidak lagi dipanggil `redaksi_respons`.

    python scripts/guardrails/verify_samar_berkas.py [--self-test]
"""
from __future__ import annotations

import ast
import os
import re
import sys
from typing import Dict, List, Tuple

sys.path.insert(0, os.path.dirname(__file__))
from _common import BACKEND, Guard, G, R, B, X  # noqa: E402

MESIN = "services/pdf_engine.py"
PINTU = "services/cetak_pdf.py"
#: Isi pintu PDF: hanya berkas ini yang boleh memegang mesin dan antreannya.
DALAM = {MESIN, PINTU, "services/pdf_pekerja.py"}
LANGSUNG = {"render_pdf", "antrekan"}
#: Berkas yang menggambar PDF sendiri → mengapa isinya tidak memuat barang.
PDF_LAIN: Dict[str, str] = {
    "services/rnd_kpi_export.py": "laporan KPI desainer: nama orang dan jumlah sample, tanpa kode atau nama barang",
    "services/hr_payroll_pdf.py": "slip gaji karyawan, tanpa barang",
}
PUSTAKA = {"reportlab", "weasyprint", "fpdf", "playwright", "pdfkit", "xhtml2pdf"}
#: Jenis yang disamarkan pintunya, disamarkan sebagai data, atau tidak memuat teks yang bisa dibaca di sini.
DIKENAL = re.compile(r"csv|spreadsheetml|html|application/json|application/pdf|^image/|text/event-stream|octet-stream")
PENGIRIM = {"Response", "StreamingResponse", "FileResponse"}


def _nama(x: ast.AST) -> str:
    return x.id if isinstance(x, ast.Name) else x.attr if isinstance(x, ast.Attribute) else ""


def _lewat_pintu(x: ast.AST) -> bool:
    return isinstance(x, ast.Await) and isinstance(x.value, ast.Call) and _nama(x.value.func) == "html_terlihat"


def _antrean_telanjang(pohon: ast.AST) -> List[int]:
    """Baris di `cetak_pdf.py` yang mengantrekan halaman yang belum disamarkan."""
    salah = []
    for f in (n for n in ast.walk(pohon) if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))):
        tampak = {_nama(t) for n in ast.walk(f) if isinstance(n, ast.Assign) and _lewat_pintu(n.value) for t in n.targets}
        salah += [n.lineno for n in ast.walk(f) if isinstance(n, ast.Call) and _nama(n.func) == "antrekan"
                  and not (n.args and (_lewat_pintu(n.args[0]) or _nama(n.args[0]) in tampak))]
    return salah


def periksa(berkas: str, teks: str) -> List[Tuple[int, str]]:
    pohon = ast.parse(teks)
    salah = [(b, "halaman PDF belum lewat `await html_terlihat(…)`") for b in (_antrean_telanjang(pohon) if berkas == PINTU else [])]
    for a in ast.walk(pohon):
        if isinstance(a, (ast.Import, ast.ImportFrom)) and berkas != MESIN and berkas not in PDF_LAIN:
            modul = [a.module or ""] if isinstance(a, ast.ImportFrom) else [n.name for n in a.names]
            if any(m.split(".")[0] in PUSTAKA for m in modul):
                salah.append((a.lineno, "PDF dibuat di luar `pdf_engine` → pakai `await cetak_pdf.buat(html)`"))
        if berkas not in DALAM and isinstance(a, (ast.Name, ast.Attribute)) and _nama(a) in LANGSUNG:
            salah.append((a.lineno, f"memakai `{_nama(a)}` langsung → pakai `await cetak_pdf.buat(html)`"))
        if not isinstance(a, ast.Call):
            continue
        if _nama(a.func) in PENGIRIM:
            for k in a.keywords:
                if k.arg == "media_type" and isinstance(k.value, ast.Constant) and not DIKENAL.search(str(k.value.value)):
                    salah.append((a.lineno, f"jenis berkas `{k.value.value}` tidak dikenal `samar_berkas`"))
    return sorted(salah)


def main() -> int:
    g = Guard("INV-SAMAR-BERKAS-01", "berkas unduhan & cetakan disamarkan lewat satu pintu")
    ada = set()
    for akar in ("routers", "services"):
        for p in sorted((BACKEND / akar).rglob("*.py")):
            nama = p.relative_to(BACKEND).as_posix()
            ada.add(nama)
            g.bump()
            for baris, sebab in periksa(nama, p.read_text(encoding="utf-8")):
                g.add(f"{nama}:{baris} {sebab}")
    if "antrekan(" not in (BACKEND / PINTU).read_text(encoding="utf-8").partition("async def buat(")[2]:
        g.add(f"{PINTU} `buat` tidak lagi mengantrekan PDF → penjaga ini tidak memeriksa apa pun")
    for nama in PDF_LAIN:
        if nama not in ada:
            g.add(f"PDF_LAIN `{nama}` tidak ada lagi → hapus pengecualiannya")
    if "samar_berkas.samarkan(" not in (BACKEND / "services/redaksi_respons.py").read_text(encoding="utf-8"):
        g.add("services/redaksi_respons.py tidak lagi memanggil `samar_berkas.samarkan`")
    return g.finish()


def self_test() -> int:
    x = "routers/x.py"
    kasus = [
        ("halaman langsung ke mesin PDF → MERAH", x, "def f(h):\n    return render_pdf(h)", 1),
        ("lewat utas lain tanpa pintu → MERAH", x, "async def f(h):\n    return await asyncio.to_thread(pdf_engine.render_pdf, h)", 1),
        ("antreannya dipakai langsung → MERAH", x, "async def f(h):\n    return cetak_pdf.antrekan(h, 9)", 1),
        ("pintu PDF lupa menyamarkan → MERAH", PINTU, "async def buat(h):\n    return antrekan(h, 9)", 1),
        ("pintu PDF menyamarkan tanpa await → MERAH", PINTU, "async def buat(h):\n    h = html_terlihat(h)\n    return antrekan(h, 9)", 1),
        ("pustaka PDF lain → MERAH", x, "from reportlab.pdfgen import canvas", 1),
        ("jenis berkas baru → MERAH", x, 'def f(b):\n    return Response(content=b, media_type="application/zip")', 1),
        ("lewat pintu → hijau", x, "async def f(h):\n    return await cetak_pdf.buat(h)", 0),
        ("pintu PDF menyamarkan dulu → hijau", PINTU, "async def buat(h):\n    h = await html_terlihat(h)\n    return antrekan(h, 9)", 0),
        ("jenis yang dikenal → hijau", x, 'def f(b):\n    return Response(b, media_type="text/csv; charset=utf-8"), Response(b, media_type=tipe)', 0),
        ("mesinnya sendiri → hijau", MESIN, "from weasyprint import HTML", 0),
    ]
    gagal = 0
    print(f"{B}== SELF-TEST INV-SAMAR-BERKAS-01 =={X}")
    for nama, berkas, isi, harap in kasus:
        dapat = len(periksa(berkas, isi))
        gagal += dapat != harap
        print(f"  [{G + 'PASS' + X if dapat == harap else R + 'FAIL' + X}] {nama} (harap={harap}, dapat={dapat})")
    print(f"{R}{B}  SELF-TEST MERAH ({gagal} kasus).{X}" if gagal else f"{G}  HIJAU — penjaga menuduh berkas yang melewati pintunya dan menerima yang benar.{X}")
    return gagal


if __name__ == "__main__":
    raise SystemExit((1 if self_test() else 0) if "--self-test" in sys.argv else main())
