"""G3-A putaran 6 — membuat PDF tidak menghentikan permintaan orang lain: satu pintu (`services/cetak_pdf.py`), satu PDF
sekaligus di proses sendiri, menurut urutan datang. Yang menunggu mendapat hasilnya; yang terlalu lama mendapat pesan."""
from __future__ import annotations

import ast
import asyncio
import sys
import textwrap
import time
from pathlib import Path

import pytest

BACKEND = Path(__file__).resolve().parents[1]
PINTU = {"services/pdf_engine.py", "services/pdf_pekerja.py"}       # mesin + satu-satunya pemanggilnya
MESIN = {"weasyprint", "reportlab", "playwright", "fpdf", "xhtml2pdf"}
#: Pekerja tiruan: isi HTML = perintah ("tidur 0.5", "mati", "salah"); jawabannya "nomor-proses|mulai|selesai|perintah".
TIRUAN = textwrap.dedent("""
    import os, sys, time
    sys.path.insert(0, {akar!r})
    from services import pdf_pekerja
    def buat(isi):
        t = time.time(); kerja, _, lama = isi.partition(" ")
        if kerja == "tidur": time.sleep(float(lama))
        if kerja == "mati": os._exit(9)
        if kerja == "salah": raise ValueError("gambar kop rusak")
        if kerja == "cetak": print("catatan pustaka ke layar", flush=True)
        return f"{{os.getpid()}}|{{t}}|{{time.time()}}|{{isi}}".encode()
    pdf_pekerja.layani(buat)
""")


@pytest.fixture
def pintu(monkeypatch):
    from services import cetak_pdf
    cetak_pdf.hentikan()
    monkeypatch.setattr(cetak_pdf, "PERINTAH", [sys.executable, "-c", TIRUAN.format(akar=str(BACKEND))])
    yield cetak_pdf
    cetak_pdf.hentikan()


def _baca(isi: bytes):
    pid, mulai, selesai, perintah = isi.decode().split("|")
    return int(pid), float(mulai), float(selesai), perintah


# ── penjaga ────────────────────────────────────────────────────────────────────────────────────────────────────────
def _berkas() -> dict:
    """{jalur: isi} kode aplikasi (tanpa uji, alat, dan data contoh)."""
    return {f.relative_to(BACKEND).as_posix(): f.read_text(encoding="utf-8")
            for pola in ("*.py", "routers/**/*.py", "services/**/*.py") for f in sorted(BACKEND.glob(pola))
            if not f.name.startswith(("test_", "seed"))}


def _pembuat_reportlab(pohon: ast.AST) -> set:
    """Fungsi di berkas itu yang memakai mesin cetak, langsung atau lewat fungsi lain di berkas yang sama."""
    nama = {a.asname or a.name for n in pohon.body if isinstance(n, ast.ImportFrom) and (n.module or "").split(".")[0] in MESIN
            for a in n.names}
    fungsi = {n.name: n for n in pohon.body if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))}
    kena = {k for k, f in fungsi.items() if any(
        (isinstance(x, ast.ImportFrom) and (x.module or "").split(".")[0] in MESIN)
        or (isinstance(x, ast.Name) and x.id in nama) for x in ast.walk(f))}
    while True:
        lagi = {k for k, f in fungsi.items() if k not in kena and any(isinstance(x, ast.Name) and x.id in kena for x in ast.walk(f))}
        if not lagi:
            return kena
        kena |= lagi


def test_penjaga_pdf_hanya_lewat_satu_pintu():
    """Merah bila ada yang memanggil mesin cetak langsung: selama itu berjalan, seluruh server berhenti melayani."""
    salah, teks = [], {r: t for r, t in _berkas().items() if r not in PINTU}
    lab = {r.removesuffix(".py").replace("/", "."): _pembuat_reportlab(ast.parse(t)) for r, t in teks.items() if any(m in t for m in MESIN)}
    assert len(teks) > 300 and lab.get("services.hr_payroll_pdf"), "penjaga tidak lagi membaca kodenya"
    dicari = {"render_pdf"} | {n for isi in lab.values() for n in isi if n != "render"} | {m.rsplit(".", 1)[-1] for m in lab}
    for r, t in teks.items():
        if not any(n in t for n in dicari):
            continue
        p = ast.parse(t)
        salah += [f"{r}:{n.lineno} memakai render_pdf" for n in ast.walk(p)
                  if (isinstance(n, ast.Name) and n.id == "render_pdf") or (isinstance(n, ast.Attribute) and n.attr == "render_pdf")
                  or (isinstance(n, ast.ImportFrom) and any(a.name == "render_pdf" for a in n.names))]
        modul, fungsi = {}, {}      # nama di berkas ini → modul / pembuat PDF bermesin reportlab
        for n in ast.walk(p):
            if isinstance(n, ast.ImportFrom):
                for a in n.names:
                    if lab.get(f"{n.module}.{a.name}"):
                        modul[a.asname or a.name] = lab[f"{n.module}.{a.name}"]
                    if a.name in lab.get(n.module or "", ()):
                        fungsi[a.asname or a.name] = a.name
        for f in (n for n in ast.walk(p) if isinstance(n, ast.AsyncFunctionDef)):
            for c in (n for n in ast.walk(f) if isinstance(n, ast.Call)):
                g = c.func
                if (isinstance(g, ast.Name) and g.id in fungsi) or (
                        isinstance(g, ast.Attribute) and isinstance(g.value, ast.Name) and g.attr in modul.get(g.value.id, ())):
                    salah.append(f"{r}:{c.lineno} membuat PDF di alur utama")
    assert not salah, "Buat PDF lewat services/cetak_pdf.py (`buat` / `buat_kecil`):\n" + "\n".join(sorted(set(salah)))


# ── antrean ────────────────────────────────────────────────────────────────────────────────────────────────────────
@pytest.mark.anyio
async def test_permintaan_lain_tetap_jalan_dan_satu_pdf_sekaligus(pintu):
    denyut = []

    async def _denyut():
        while True:
            denyut.append(time.time())
            await asyncio.sleep(0.01)
    d = asyncio.create_task(_denyut())
    hasil = [_baca(x) for x in await asyncio.gather(*(pintu.buat(f"tidur 0.{n}") for n in (5, 4, 3)))]
    d.cancel()
    assert [h[3] for h in hasil] == ["tidur 0.5", "tidur 0.4", "tidur 0.3"], "tiap permintaan mendapat hasilnya sendiri"
    assert len({h[0] for h in hasil}) == 1, "satu proses untuk semua"
    assert all(b[1] >= a[2] for a, b in zip(hasil, hasil[1:])), "satu PDF sekaligus, menurut urutan datang"
    selama = [t for t in denyut if hasil[0][1] <= t <= hasil[-1][2]]
    assert len(selama) > 20, f"alur utama harus terus berjalan selama PDF dibuat (hanya {len(selama)} denyut)"


@pytest.mark.anyio
async def test_menunggu_terlalu_lama_mendapat_pesan(pintu, monkeypatch):
    await pintu.buat("siap")
    monkeypatch.setattr(pintu, "BATAS_TUNGGU", 0.6)
    pertama = asyncio.wrap_future(pintu.antrekan("tidur 2", time.monotonic() + 60))
    await asyncio.sleep(0.3)
    with pytest.raises(pintu.PdfTertunda) as e:
        await pintu.buat("cetak dokumen kedua")
    assert e.value.status_code == 503 and e.value.detail == pintu.PESAN_ANTRE == str(e.value)
    assert _baca(await pertama)[3] == "tidur 2", "yang lebih dulu tetap mendapat hasilnya"
    monkeypatch.setattr(pintu, "BATAS_TUNGGU", 30)
    assert _baca(await pintu.buat("sesudah"))[3] == "sesudah", "jawaban tidak tertukar dengan yang batal"


@pytest.mark.anyio
@pytest.mark.parametrize("batas", ["BATAS_BUAT", "BATAS_TUNGGU"])
async def test_pdf_terlalu_lama_dihentikan_dan_yang_berikutnya_jalan(pintu, monkeypatch, batas):
    await pintu.buat("siap")
    monkeypatch.setattr(pintu, batas, 0.5)
    t = time.time()
    with pytest.raises(pintu.PdfTertunda) as e:
        await pintu.buat("tidur 20")
    assert time.time() - t < 10 and e.value.status_code == 503 and e.value.detail == pintu.PESAN_LAMA
    monkeypatch.setattr(pintu, batas, 30)
    assert _baca(await pintu.buat("berikutnya"))[3] == "berikutnya"


@pytest.mark.anyio
async def test_proses_mati_dan_galat_mesin(pintu):
    pid = _baca(await pintu.buat("cetak"))[0]          # tulisan pustaka ke layar tidak merusak jawaban
    with pytest.raises(pintu.PdfTertunda) as e:
        await pintu.buat("mati")
    assert e.value.detail == pintu.PESAN_TERHENTI
    baru = _baca(await pintu.buat("lagi"))[0]
    assert baru != pid, "proses baru dinyalakan sendiri"
    with pytest.raises(RuntimeError, match="gambar kop rusak"):
        await pintu.buat("salah")
    assert _baca(await pintu.buat("lagi"))[0] == baru
    import os
    import signal
    os.kill(baru, signal.SIGKILL)                      # mati saat menganggur: pengguna tidak merasakannya
    await asyncio.sleep(0.2)
    assert _baca(await pintu.buat("lagi"))[3] == "lagi"


@pytest.mark.anyio
async def test_hasil_pekerja_sama_dengan_mesin():
    import fitz
    from services import cetak_pdf
    from services.pdf_engine import render_pdf
    baris = "".join(f"<tr><td>{i}</td><td>Kain Émbun № {i}</td></tr>" for i in range(120))
    html = f"<style>@page{{size:A5}}body{{font-family:'DejaVu Sans'}}</style><h1>Contoh</h1><table>{baris}</table>"
    a, b = (fitz.open(stream=x, filetype="pdf") for x in (render_pdf(html)[0], await cetak_pdf.buat(html)))
    assert len(a) == len(b) > 1 and [p.get_text() for p in a] == [p.get_text() for p in b]
    assert [p.get_pixmap().samples for p in a] == [p.get_pixmap().samples for p in b]


@pytest.mark.anyio
async def test_cetakan_kecil_di_utas_sendiri_tetap_membaca_konteks():
    import contextvars
    import threading
    from services import cetak_pdf
    var = contextvars.ContextVar("uji_p6", default="kosong")
    var.set("PT aktif")
    utas, isi, kata = await cetak_pdf.buat_kecil(lambda a, b="": (threading.get_ident(), var.get(), a + b), "x", b="y")
    assert utas != threading.get_ident() and (isi, kata) == ("PT aktif", "xy")


# ── pesannya sampai ke pengguna ────────────────────────────────────────────────────────────────────────────────────
@pytest.mark.anyio
async def test_pesan_sampai_di_semua_rute_cetak(aplikasi, klien, db, kepala_admin, monkeypatch):
    from services import cetak_pdf
    html = []

    async def _penuh(isi):
        html.append(isi)
        raise cetak_pdf.PdfTertunda(cetak_pdf.PESAN_ANTRE)
    monkeypatch.setattr(cetak_pdf, "buat", _penuh)
    ent = "ent_ksc"
    await db.customers.insert_one({"id": "cus_p6", "code": "P6", "name": "Toko P6", "entity_id": ent, "entity_ids": [ent], "status": "active"})
    await db.suppliers.insert_one({"id": "sup_p6", "code": "S6", "name": "Pemasok P6", "status": "active", "entity_ids": [ent]})
    await db.sales_orders.insert_one({"id": "so_p6", "number": "SO-P6", "entity_id": ent, "customer_id": "cus_p6", "customer_name": "Toko P6",
                                      "status": "confirmed", "items": [], "created_at": "2026-12-01T00:00:00+00:00"})
    await db.qc_inspections.insert_one({"id": "ins_p6", "number": "INS-P6", "entity_id": ent, "status": "draft", "items": [],
                                        "created_at": "2026-12-01T00:00:00+00:00"})
    for url in ("/api/pdf/render/sales_order/so_p6", "/api/customers/cus_p6/statement.pdf", "/api/customers/cus_p6/statement/combined.pdf",
                "/api/suppliers/sup_p6/statement.pdf", "/api/marketing/calendar.pdf", "/api/documents/trace/sales_order/so_p6/print",
                "/api/color-library/customer-colors/cus_p6/card", "/api/penjualan/unduh?format=pdf"):
        n = len(html)
        r = await klien.get(url, headers=kepala_admin)
        assert len(html) == n + 1, f"{url} tidak lewat pintu PDF: {r.status_code} {r.text[:200]}"
        assert r.status_code == 503 and r.json()["detail"] == cetak_pdf.PESAN_ANTRE, f"{url}: {r.status_code} {r.text[:200]}"
    from services import pdf_service
    n = len(html)
    with pytest.raises(cetak_pdf.PdfTertunda):   # cetakan lepas (daftar ambil gabungan)
        await pdf_service.cetak_lepas({"title": "Daftar ambil", "number": "", "status": None, "meta": [], "columns": [], "items": [], "totals": [], "signatures": [], "_amount": 0}, [ent])
    assert len(html) == n + 1


@pytest.mark.anyio
async def test_kirim_otomatis_yang_gagal_dicetak_tercatat(aplikasi, db, monkeypatch):
    """Kiriman WhatsApp otomatis tidak punya layar untuk menampilkan pesan: kegagalannya masuk riwayat kiriman dokumen itu."""
    from services import cetak_pdf, delivery_service as ds

    async def _penuh(_isi):
        raise cetak_pdf.PdfTertunda(cetak_pdf.PESAN_ANTRE)
    monkeypatch.setattr(cetak_pdf, "buat", _penuh)
    await db.sales_orders.update_one({"id": "so_p6w"}, {"$set": {"id": "so_p6w", "number": "SO-P6W", "entity_id": "ent_ksc", "status": "confirmed",
                                                                "items": [], "created_at": "2026-12-01T00:00:00+00:00"}}, upsert=True)
    await ds.create_rule({"doc_type": "sales_order", "event": "confirmed", "recipient_mode": "fixed", "fixed_number": "0811111111"}, "uji")
    r = await ds.dispatch_event("sales_order", "so_p6w", "confirmed", "ent_ksc", "uji")
    assert r["dispatched"] == 0 and len(r["skipped"]) == 1
    riwayat = await ds.list_deliveries("sales_order", "so_p6w")
    assert len(riwayat) == 1 and riwayat[0]["status"] == "failed" and riwayat[0]["error"] == cetak_pdf.PESAN_ANTRE and riwayat[0]["auto"]
