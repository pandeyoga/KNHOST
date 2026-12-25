"""G9-A — cetakan yang memuat foto tetap terbit saat Cloudflare putus; pembacaan surat jalan menyebut sebab yang benar."""
import pytest

from services import cetak_pdf, ekatalog_pdf, penyimpanan_awan as awan, storage_service as st

pytestmark = pytest.mark.anyio


async def test_pdf_katalog_tetap_terbit_tanpa_foto(aplikasi, monkeypatch):
    async def _putus(path):
        raise awan.PenyimpananTakTerhubung("jeda")

    async def _pdf(_html):
        return b"%PDF-"
    dapat = {}

    class _Tmpl:
        def render(self, **k):
            dapat.update(k)
            return "<p>katalog</p>"
    monkeypatch.setattr(st, "get_object", _putus)
    monkeypatch.setattr(ekatalog_pdf, "_TMPL", _Tmpl())
    monkeypatch.setattr(cetak_pdf, "buat", _pdf)
    d = {"entity_id": "ent_ksc", "dalam": {"foto": {"b1": "kn7/product_media/putus.jpg"}},
         "publik": {"barang": [], "judul": "Katalog Uji", "keadaan_per": "2026-12-24", "berlaku_sampai": "2026-12-31"}}
    isi, nama = await ekatalog_pdf.pdf(d)
    assert isi == b"%PDF-" and "katalog-uji" in nama and dapat["foto"] == {}
