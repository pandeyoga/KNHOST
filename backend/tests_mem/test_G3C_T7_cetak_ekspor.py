"""G3-C T7 — cetak, WA manual, dan ekspor memakai redaktor yang sama (07 §3.2-5/6; M37 usul a; P8 "kolom tetap ada,
nominalnya dibintangi").

Hitungan tangan: SO 8 yard × Rp150.000 = Rp1.200.000; PPN 11% Rp132.000; total Rp1.332.000 ("Satu juta tiga ratus
tiga puluh dua ribu rupiah"). Peran tersamar (kustom TANPA ACUAN: `order.view`, `document.print`, `data_export.*`, tanpa
`nominal.harga_jual`) mencetak SO: qty "8 yard" tetap, harga/subtotal/DPP/PPN/total "Rp ••••", terbilang "—".
"""
from __future__ import annotations

import uuid

import pytest

pytestmark = pytest.mark.anyio
KSC = "ent_ksc"


async def _so(db) -> dict:
    so = {"id": f"so_g3c_t7_{uuid.uuid4().hex[:6]}", "number": f"SO-G3C7-{uuid.uuid4().hex[:12]}", "entity_id": KSC,
          "customer_id": "cus_g3c_t7", "customer_name": "Toko Cetak", "status": "approved", "order_type": "regular",
          "payment_status": "pending", "total_amount": 1200000.0, "net_subtotal": 1200000.0, "dpp": 1200000.0,
          "ppn_rate": 11, "ppn_amount": 132000.0, "grand_total": 1332000.0, "paid_total": 0.0,
          "created_at": "2026-11-28T00:00:00+00:00", "updated_at": "2026-11-28T00:00:00+00:00",
          "items": [{"product_id": "p_g3c7", "product_name": "Kain Cetak", "sku": "KC-7", "quantity": 8, "unit": "yard",
                     "price": 150000.0, "discount_percent": 0, "line_total": 1200000.0, "subtotal": 1200000.0}]}
    await db.sales_orders.insert_one(dict(so))
    return so


IZIN = {"order": ["view"], "document": ["view", "print"], "data_export": ["view", "export"], "customer": ["view"]}


async def _h(peran_tanpa_acuan, akun, sesi, izin, label):
    rid = await peran_tanpa_acuan(izin, label=label)
    return await sesi(await akun(rid, entitas=(KSC,)), entitas=KSC)


async def test_G3C_T7_U1_cetak_so_tersamar(klien, db, peran_tanpa_acuan, akun, sesi):
    so = await _so(db)
    h = await _h(peran_tanpa_acuan, akun, sesi, IZIN, "Cetak Tanpa Harga Uji")
    r = await klien.get(f"/api/pdf/render/sales_order/{so['id']}?format=html", headers=h)
    assert r.status_code == 200, r.text
    html = r.text
    for angka in ("150.000", "1.200.000", "132.000", "1.332.000", "tiga ratus tiga puluh dua ribu"):
        assert angka not in html, angka
    assert "Rp ••••" in html and "8 yard" in html and so["number"] in html


async def test_G3C_T7_U2_cetak_berizin_utuh(klien, db, peran_tanpa_acuan, akun, sesi):
    so = await _so(db)
    h = await _h(peran_tanpa_acuan, akun, sesi, {**IZIN, "nominal": ["harga_jual"]}, "Cetak Berharga Uji")
    r = await klien.get(f"/api/pdf/render/sales_order/{so['id']}?format=html", headers=h)
    assert r.status_code == 200 and "1.332.000" in r.text and "Rp ••••" not in r.text


async def test_G3C_T7_U3_wa_manual_kelompok_sama_dengan_cetak(klien, db, peran_tanpa_acuan, akun, sesi, monkeypatch):
    from services import pdf_service as ps
    seen = []

    async def _palsu(doc_type, source_id, entity_id, fmt="pdf", cfg_override=None, public_base="", hidden=None,
                     override_layer="", nominal_hidden=None):
        seen.append(set(nominal_hidden or ()))
        return b"%PDF-uji", "application/pdf", {"source": {"id": source_id, "number": "N", "entity_id": KSC}, "doc": {}}
    monkeypatch.setattr(ps, "render_document", _palsu)
    so = await _so(db)
    h = await _h(peran_tanpa_acuan, akun, sesi, {"document_delivery": ["send"], "order": ["view"]}, "WA Tanpa Harga Uji")
    r = await klien.post("/api/deliveries/whatsapp/send", headers=h,
                         json={"doc_type": "sales_order", "source_id": so["id"], "entity_id": KSC, "to": "081234567890"})
    assert r.status_code == 200, r.text
    assert seen and "harga_jual" in seen[-1]


async def test_G3C_T7_U4_ekspor_kolom_tetap_isi_tersamar(klien, db, peran_tanpa_acuan, akun, sesi):
    so = await _so(db)
    h = await _h(peran_tanpa_acuan, akun, sesi, IZIN, "Ekspor Tanpa Harga Uji")
    spec = {"dataset": "sales_orders", "columns": ["number", "status", "grand_total", "ppn_amount"],
            "search": so["number"], "limit": 20}
    r = await klien.post("/api/export-center/preview", headers=h, json=spec)
    assert r.status_code == 200, r.text
    j = r.json()
    assert [c["key"] for c in j["columns"]] == ["number", "status", "grand_total", "ppn_amount"]   # kolom tetap
    row = next(x for x in j["rows"] if x["number"] == so["number"])
    assert row["grand_total"] == "••••" and row["ppn_amount"] == "••••"
    for bad in ({**spec, "sort": [{"key": "grand_total", "dir": "desc"}]},
                {**spec, "filter": {"field": "grand_total", "cmp": "gt", "value": 1000000}},
                {**spec, "group_by": ["grand_total"], "columns": ["grand_total"]}):
        r = await klien.post("/api/export-center/preview", headers=h, json=bad)
        assert r.status_code == 403, r.text
    # ringkasan per status boleh: Σ total ikut tersamar, jumlah baris tetap
    r = await klien.post("/api/export-center/preview", headers=h,
                         json={**spec, "group_by": ["status"], "columns": ["status", "grand_total"]})
    assert r.status_code == 200, r.text
    assert all(x["grand_total"] == "••••" and x["_rows"] >= 1 for x in r.json()["rows"])


async def test_G3C_T7_U5_ekspor_berizin_utuh(klien, db, peran_tanpa_acuan, akun, sesi):
    so = await _so(db)
    h = await _h(peran_tanpa_acuan, akun, sesi, {**IZIN, "nominal": ["harga_jual"]}, "Ekspor Berharga Uji")
    r = await klien.post("/api/export-center/preview", headers=h, json={
        "dataset": "sales_orders", "columns": ["number", "grand_total"], "search": so["number"],
        "sort": [{"key": "grand_total", "dir": "desc"}], "limit": 20})
    assert r.status_code == 200, r.text
    row = next(x for x in r.json()["rows"] if x["number"] == so["number"])
    assert row["grand_total"] == 1332000.0


async def test_G3C_T7_U6_daftar_pusat_dokumen_tersamar(klien, db, peran_tanpa_acuan, akun, sesi):
    so = await _so(db)
    h = await _h(peran_tanpa_acuan, akun, sesi, IZIN, "Pusat Dokumen Tanpa Harga Uji")
    r = await klien.get("/api/pdf/documents/sales_order", headers=h)
    assert r.status_code == 200, r.text
    assert "1332000" not in r.text and so["number"] in r.text
