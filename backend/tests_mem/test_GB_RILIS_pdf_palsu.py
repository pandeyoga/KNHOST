"""Rilis 25 Des 2026 — server tanpa pustaka huruf (Pango) dulu menjawab PDF satu halaman bertuliskan "PDF fallback (reportlab)." untuk
semua dokumen, dan kiriman otomatis ke pelanggan mencatatnya terkirim. Sekarang mesin yang tidak ada = galat yang menyebut sebabnya."""
import sys

import pytest


@pytest.fixture()
def tanpa_mesin(monkeypatch):
    monkeypatch.setitem(sys.modules, "weasyprint", None)
    monkeypatch.setitem(sys.modules, "playwright", None)
    monkeypatch.setitem(sys.modules, "playwright.sync_api", None)


def test_RILIS_tanpa_mesin_cetak_tidak_ada_pdf_palsu(tanpa_mesin):
    from services import pdf_engine
    with pytest.raises(RuntimeError, match="Mesin cetak PDF"):
        pdf_engine.render_pdf("<p>Faktur</p>")


async def test_RILIS_kiriman_otomatis_yang_gagal_dicetak_tercatat_gagal(db, monkeypatch, tmp_path):
    """Lewat proses pekerja yang sungguh, dengan pustaka hurufnya disembunyikan."""
    from services import cetak_pdf
    from services import delivery_service as ds
    for nama in ("weasyprint", "playwright"):
        (tmp_path / f"{nama}.py").write_text("raise OSError('cannot load library')\n", encoding="utf-8")
    monkeypatch.setenv("PYTHONPATH", str(tmp_path))
    monkeypatch.setattr(cetak_pdf, "PERINTAH", [sys.executable, "-c", (
        f"import sys; sys.path.insert(0, {str(tmp_path)!r}); from services.pdf_pekerja import layani; "
        "from services.pdf_engine import render_pdf; layani(lambda h: render_pdf(h)[0])")])
    cetak_pdf.hentikan()

    async def setelan():
        return {"enabled": True, "simulate": True, "default_country_code": "62"}

    async def dokumen(*_a, **_k):
        return await cetak_pdf.buat("<p>Faktur</p>"), "application/pdf", {"doc": {}, "source": {}}
    monkeypatch.setattr(ds, "get_settings", setelan)
    monkeypatch.setattr(ds.pdfsvc, "render_document", dokumen)
    try:
        with pytest.raises(cetak_pdf.PdfTertunda) as galat:
            await ds.send_whatsapp("sales_order", "so_uji_pdf_palsu", "ent_ksc", "08123456789", "", "", "Sistem", auto=True)
    finally:
        cetak_pdf.hentikan()
    assert galat.value.status_code == 503
    baris = await db.document_deliveries.find_one({"source_id": "so_uji_pdf_palsu"}, {"_id": 0})
    assert baris and baris["status"] == "failed" and "Mesin cetak PDF" in baris["error"], baris
