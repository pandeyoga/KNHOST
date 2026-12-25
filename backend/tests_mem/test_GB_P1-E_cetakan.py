"""P1-E butir 8 — nama sangat panjang di cetakan (N1), jumlah lembar Daftar Kemasan (N2), dua alarm palsu pemeriksa keutuhan (P1)."""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

from services import pdf_engine, pdf_resolvers, pdf_service
from services.pdf_lampiran import susun

pytestmark = pytest.mark.anyio
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
CFG = pdf_service.DEFAULT_TEMPLATE_CFG


def _roll(kode, nama, warna="Hitam", grade="", kg=0):
    return {"roll_no": "KSC-26-000123", "sku": kode, "product_name": nama, "color": warna, "lot": "LOT-7", "grade": grade,
            "length": 99.75, "unit": "yard", "weight_kg": kg}


PENDEK = _roll("FSC-3", "Katun 30s")
PANJANG = _roll("FINE-SUMMERCOTTON-3-HITAM", "FINE SUMMERCOTTON 3 Hitam Pekat", "Hitam Pekat", "A", 19.25)
SATU_KATA = _roll("K1", "W" * 70)


def _surat(rolls):
    _rows, n, lampiran = pdf_resolvers._daftar_kemasan(rolls, "KSC/SJ-00158", "KSC/SO-01234 · Pengiriman ke-1")
    return {"title": "Surat Jalan", "number": "KSC/SJ-00158", "columns": [], "items": [], "appendix": lampiran,
            "_kemasan": {"number": "KSC/SJ-00158", "keterangan": "KSC/SO-01234 · Pengiriman ke-1"},
            "meta": [{"label": "Lampiran", "value": f"{n} lembar daftar kemasan · {len(rolls)} roll"}]}


@pytest.mark.parametrize("rolls", [[PENDEK] * 90, [PANJANG] * 90, [SATU_KATA] * 40, [PENDEK, PANJANG, SATU_KATA] * 30],
                         ids=["pendek", "dua_baris", "satu_kata", "campur"])
@pytest.mark.parametrize("ubah", [{}, {"paper_size": "A5"}, {"orientation": "landscape"}, {"margin_top": 40}], ids=["A4", "A5", "rebah", "tepi_lebar"])
def test_jumlah_lampiran_sama_dengan_lembar_tercetak(rolls, ubah):
    from weasyprint import HTML
    cfg = {**CFG, **ubah}
    d = susun(_surat(rolls), cfg)
    n = len(d["appendix"])
    assert len(HTML(string=pdf_engine.render_html(cfg, {"company_name": "PT Uji"}, d)).render().pages) == n + 1   # + lembar surat
    assert d["appendix"][0]["title"].startswith(f"Lampiran 1/{n} ·") and d["meta"][0]["value"].startswith(f"{n} lembar")
    urut = [r["no"] for a in d["appendix"] for r in a["items"]]
    assert urut == list(range(1, len(rolls) + 1))


def test_pembagian_lembar_tidak_mengubah_sidik_isi():
    asal = _surat([PANJANG] * 45)
    tanpa = {k: v for k, v in asal.items() if k != "_kemasan"}
    assert pdf_service.content_hash(asal) == pdf_service.content_hash(tanpa)   # tanda tangan surat lama tetap berlaku
    susun(asal, CFG)
    assert pdf_service.content_hash(asal) == pdf_service.content_hash(tanpa)
    assert susun(tanpa, CFG) is tanpa   # lampiran dokumen lain tidak disentuh


def test_nama_satu_kata_panjang_tidak_menimpa_kolom_dari():
    from weasyprint import HTML
    d = {"title": "Faktur", "number": "X", "columns": [], "items": [], "party_to": {"name": "W" * 150}, "meta": []}
    hal = HTML(string=pdf_engine.render_html(CFG, {"company_name": "PT Uji", "address": "Jl. Uji"}, d)).render().pages[0]

    def kotak(b, kelas):
        el = getattr(b, "element", None)
        if el is not None and kelas in (el.get("class") or "").split():
            yield b
        for c in getattr(b, "children", None) or []:
            yield from kotak(c, kelas)

    def teks(b):
        if hasattr(b, "text"):
            yield b
        for c in getattr(b, "children", None) or []:
            yield from teks(c)
    dari, kepada = list(kotak(hal._page_box, "party"))[:2]
    assert min(t.position_x for t in teks(kepada)) >= dari.position_x + dari.width


async def test_nama_toko_dibatasi_saat_baru_saja():
    from fastapi import HTTPException

    from services.customer_identity import MAKS_NAMA_TOKO, periksa_nama_toko
    assert periksa_nama_toko("Toko " + "a" * (MAKS_NAMA_TOKO - 5), "", baru=True)
    with pytest.raises(HTTPException) as g:
        periksa_nama_toko("Toko " + "a" * MAKS_NAMA_TOKO, "", baru=True)
    assert g.value.status_code == 400
    assert periksa_nama_toko("Toko " + "a" * MAKS_NAMA_TOKO, "")   # nama lama tetap bisa dipakai memesan


async def test_pemeriksa_keutuhan_tanpa_alarm_palsu(db):
    from integrity_terhenti import saldo_kredit
    from verify_data_integrity import nomor_kembar
    await db.store_credit_ledger.insert_many([
        {"id": "sc1", "entity_id": "e1", "customer_id": "c1", "amount": 100.0},
        {"id": "sc2", "entity_id": "e1", "customer_id": "c1", "amount": 60.0, "status": "void"}])
    assert (await saldo_kredit(db))[("e1", "c1")] == 100.0
    await db.shipments.insert_many([
        *[{"id": f"s{i}", "shipment_no": "P1E/SJ-1", "batch_id": "b1", "order_id": "o1"} for i in range(5)],
        *[{"id": f"l{i}", "shipment_no": "P1E/SJ-2", "order_id": "o2"} for i in range(2)],
        {"id": "k1", "shipment_no": "P1E/SJ-3", "batch_id": "b3", "order_id": "o3"},
        {"id": "k2", "shipment_no": "P1E/SJ-3", "batch_id": "b4", "order_id": "o4"}])
    assert [(r["_id"], r["n"]) for r in await nomor_kembar(db, "shipments", "shipment_no") if r["_id"].startswith("P1E/")] == [("P1E/SJ-3", 2)]
