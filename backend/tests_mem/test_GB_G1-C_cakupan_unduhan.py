"""G1-C — unduhan Pusat Export memakai penyaring kepemilikan yang SAMA dengan daftar layarnya.

Aturan yang dikunci:
* satu pintu `services/pemilik_dokumen.py` per koleksi; daftar layar dan dataset ekspor membacanya;
* pemilik dibandingkan dengan id akun, bukan nama/email yang tersimpan sebagai tampilan;
* dataset yang memuat pelanggan/sales WAJIB menyatakan aturan pemiliknya atau alasan terbukanya; yang lupa ditolak
  untuk peran bercakupan terbatas (tutup bila lupa);
* peran bercakupan "semua" tidak berubah.
"""
from __future__ import annotations

import pytest

pytestmark = pytest.mark.anyio

KSC = "ent_ksc"
T = "2026-12-20T03:00:00+00:00"


@pytest.fixture(scope="module")
async def d(db, akun):
    ani, budi = await akun("sales"), await akun("sales")
    await db.customers.insert_many([
        {"id": "g1c_c_ani", "name": "Toko Ani", "entity_id": KSC, "assigned_sales_id": ani["id"], "status": "active"},
        {"id": "g1c_c_budi", "name": "Toko Budi", "entity_id": KSC, "assigned_sales_id": budi["id"], "status": "active"}])
    for nama, u, lain in (("ani", ani, budi), ("budi", budi, ani)):
        cid, so, nm = f"g1c_c_{nama}", f"g1c_so_{nama}", f"Toko {nama.title()}"
        dasar = {"entity_id": KSC, "customer_id": cid, "customer_name": nm, "created_at": T}
        await db.sales_orders.insert_one({**dasar, "id": so, "number": f"G1C/SO-{nama}", "status": "approved",
                                          "order_type": "regular", "sales_id": u["id"], "created_by": u["id"],
                                          "grand_total": 1000.0, "items": []})
        # `created_by` dokumen ini menyimpan NAMA / EMAIL (bentuk data sebenarnya), id akun di `created_by_id`.
        await db.sales_returns.insert_one({**dasar, "id": f"g1c_ret_{nama}", "number": f"G1C/RET-{nama}", "order_id": so,
                                           "status": "draft", "created_by": "Orang Kantor", "created_by_id": "x"})
        await db.special_orders.insert_one({**dasar, "id": f"g1c_od_{nama}", "number": f"G1C/OD-{nama}", "status": "draft",
                                            "total_amount": 10.0, "created_by": u["email"]})
        await db.ar_receipts.insert_one({**dasar, "id": f"g1c_ar_{nama}", "number": f"G1C/AR-{nama}", "status": "posted",
                                         "amount": 100.0, "created_by": "kasir", "receipt_date": T[:10],
                                         "allocations": [{"order_id": so, "order_number": f"G1C/SO-{nama}", "amount": 100.0}]})
        await db.tax_invoices.insert_one({**dasar, "id": f"g1c_fp_{nama}", "number": f"G1C/FP-{nama}", "order_id": so,
                                          "status": "issued", "created_by": "Keuangan"})
        await db.credit_notes.insert_one({**dasar, "id": f"g1c_cn_{nama}", "number": f"G1C/CN-{nama}", "order_id": so,
                                          "status": "posted", "gross_amount": 5.0, "created_by": "Keuangan"})
        await db.credit_overrides.insert_one({**dasar, "id": f"g1c_co_{nama}", "number": f"G1C/CO-{nama}",
                                              "status": "pending", "amount": 5.0, "requested_by": u["name"],
                                              "requested_by_id": u["id"]})
        await db.store_credit_ledger.insert_one({**dasar, "id": f"g1c_sc_{nama}", "type": "adjust", "amount": 5.0,
                                                 "status": "posted", "ref_number": f"G1C/SC-{nama}"})
        await db.payment_variance_decisions.insert_one({**dasar, "id": f"g1c_pv_{nama}", "number": f"G1C/PV-{nama}",
                                                        "status": "decided", "amount": 1.0})
        # harga khusus dari checkout menyimpan NAMA di `requested_by`, id di `requested_by_id`
        await db.price_approvals.insert_one({**dasar, "id": f"g1c_pa_{nama}", "status": "pending", "so_id": so,
                                             "requested_by": u["name"], "requested_by_id": u["id"], "scope": "order"})
        await db.sales_targets.insert_one({"id": f"g1c_tg_{nama}", "entity_id": KSC, "sales_id": u["id"],
                                           "sales_name": u["name"], "period": "2026-12", "period_type": "month",
                                           "target_sales_amount": 5.0, "created_at": T})
        await db.doc_amendments.insert_one({"id": f"g1c_am_{nama}", "number": f"G1C/AMD-{nama}", "entity_id": KSC,
                                            "doc_type": "sales_order", "doc_id": so, "doc_number": f"G1C/SO-{nama}",
                                            "status": "auto_applied", "proposed_by": "Kantor", "proposed_by_id": "x",
                                            "proposed_at": T})
        await db.return_grade_impairments.insert_one({"id": f"g1c_gi_{nama}", "entity_id": KSC, "return_id": f"g1c_ret_{nama}",
                                                      "return_number": f"G1C/RET-{nama}", "amount": 1.0, "created_at": T})
    return {"ani": ani, "budi": budi}


async def _ekspor(klien, h, dataset, kolom):
    r = await klien.post("/api/export-center/preview", headers=h, json={"dataset": dataset, "columns": [kolom], "limit": 200})
    assert r.status_code == 200, (dataset, r.text)
    return {str(x.get(kolom) or "") for x in r.json()["rows"]}


#: dataset → (kolom penanda, isi milik Ani, isi milik Budi)
MILIK = {
    "sales_returns": ("number", "G1C/RET-ani", "G1C/RET-budi"),
    "ar_receipts": ("number", "G1C/AR-ani", "G1C/AR-budi"),
    "cash_allocations": ("order_number", "G1C/SO-ani", "G1C/SO-budi"),
    "tax_invoices": ("number", "G1C/FP-ani", "G1C/FP-budi"),
    "credit_notes": ("number", "G1C/CN-ani", "G1C/CN-budi"),
    "credit_overrides": ("customer_name", "Toko Ani", "Toko Budi"),
    "store_credit_ledger": ("ref_number", "G1C/SC-ani", "G1C/SC-budi"),
    "payment_variance_decisions": ("customer_name", "Toko Ani", "Toko Budi"),
    "doc_amendments": ("doc_number", "G1C/SO-ani", "G1C/SO-budi"),
    "return_grade_impairments": ("return_number", "G1C/RET-ani", "G1C/RET-budi"),
}


@pytest.mark.parametrize("dataset", sorted(MILIK))
async def test_sales_hanya_mengunduh_miliknya(klien, sesi, d, dataset):
    kolom, milik, rekan = MILIK[dataset]
    isi = await _ekspor(klien, await sesi(d["ani"]), dataset, kolom)
    assert milik in isi, (dataset, isi)
    assert rekan not in isi, (dataset, isi)


@pytest.mark.parametrize("dataset", ["sales_targets", "price_approvals"])
async def test_target_dan_pengajuan_harga_milik_sendiri(klien, sesi, d, dataset):
    kolom = {"sales_targets": "sales_name", "price_approvals": "requested_by"}[dataset]
    assert await _ekspor(klien, await sesi(d["ani"]), dataset, kolom) == {d["ani"]["name"]}


@pytest.mark.parametrize("dataset", sorted(MILIK))
async def test_cakupan_semua_tidak_berubah(klien, kepala_admin, d, dataset):
    kolom, a, b = MILIK[dataset]
    assert {a, b} <= await _ekspor(klien, {**kepala_admin, "X-Entity-Id": KSC}, dataset, kolom)


async def test_jumlah_unduhan_sama_dengan_daftar_layar(klien, sesi, d):
    """Retur, Pesanan Khusus, Persetujuan Harga, Izin Kredit: baris unduhan = baris daftar yang dibuka orang yang sama."""
    h = await sesi(d["ani"])
    for jalur, dataset in (("/api/sales-returns", "sales_returns"), ("/api/special-orders", "special_orders"),
                           ("/api/price-approvals", "price_approvals"), ("/api/credit-overrides", "credit_overrides")):
        r = await klien.get(jalur, headers=h)
        assert r.status_code == 200, (jalur, r.text)
        j = r.json()
        baris = j["items"] if isinstance(j, dict) else j
        p = await klien.post("/api/export-center/preview", headers=h, json={"dataset": dataset, "limit": 1})
        assert p.status_code == 200, p.text
        assert baris and p.json()["total"] == len(baris), (dataset, len(baris), p.json()["total"])


async def test_pengajuan_harga_dari_checkout_tampil_di_daftar_pengajunya(klien, sesi, d):
    r = await klien.get("/api/price-approvals", headers=await sesi(d["ani"]))
    assert {"g1c_pa_ani"} == {x["id"] for x in r.json()} & {"g1c_pa_ani", "g1c_pa_budi"}


async def test_setiap_dataset_ber_pelanggan_menyatakan_pemilik():
    from services import pemilik_dokumen as pd
    from services.export_registry import DATASETS
    lupa = [ds["id"] for ds in DATASETS if pd.perlu_pemilik(ds) and not pd.aturan_dataset(ds)]
    assert lupa == []
    asing = [ds["id"] for ds in DATASETS if ds.get("owner_scope") and ds["owner_scope"] not in pd.ATURAN]
    assert asing == []
    for ds in DATASETS:   # yang terbuka wajib beralasan
        if ds.get("owner_open") is not None:
            assert len(str(ds["owner_open"])) > 15, ds["id"]


async def test_dataset_yang_lupa_ditolak_untuk_cakupan_terbatas(d):
    from fastapi import HTTPException
    from services import export_engine as eng
    palsu = {"id": "uji_lupa", "label": "Uji", "collection": "koleksi_uji", "columns": [{"path": "customer_name"}], "joins": []}
    with pytest.raises(HTTPException) as e:
        await eng._owner_clause(palsu, d["ani"])
    assert e.value.status_code == 403
    assert await eng._owner_clause(palsu, {"id": "adm", "role": "admin"}) is None


async def test_unduhan_barang_memakai_pagar_eksklusif_dan_lini(klien, sesi, db, akun, d):
    """PS-20 / FASE L — daftar Barang menyembunyikan barang eksklusif sales lain dan lini di luar tugas; unduhan sama."""
    ani, budi = d["ani"], d["budi"]
    await db.products.insert_many([
        {"id": "g1c_p_umum", "sku": "G1C-UMUM", "name": "Umum", "status": "active", "line_code": "woven", "created_at": T},
        {"id": "g1c_p_budi", "sku": "G1C-EKS-BUDI", "name": "Eksklusif", "status": "active", "created_at": T,
         "exclusivity": "sales_tertentu", "owner_sales_ids": [budi["id"]]},
        {"id": "g1c_p_grey", "sku": "G1C-GREY", "name": "Bahan", "status": "active", "stage": "grey", "created_at": T},
        {"id": "g1c_p_print", "sku": "G1C-PRINT", "name": "Print", "status": "active", "line_code": "printing",
         "created_at": T}])
    milik = {"G1C-UMUM", "G1C-EKS-BUDI", "G1C-GREY", "G1C-PRINT"}

    async def unduh(u):
        r = await klien.post("/api/export-center/preview", headers=await sesi(u), json={
            "dataset": "products", "columns": ["sku"], "limit": 200, "filter": {"field": "sku", "cmp": "starts", "value": "G1C-"}})
        assert r.status_code == 200, r.text
        return {x["sku"] for x in r.json()["rows"]} & milik
    assert await unduh(ani) == {"G1C-UMUM", "G1C-PRINT"}
    assert await unduh(budi) == {"G1C-UMUM", "G1C-PRINT", "G1C-EKS-BUDI"}
    await db.users.update_one({"id": ani["id"]}, {"$set": {"allowed_line_codes": ["woven"]}})
    try:
        assert await unduh(ani) == {"G1C-UMUM"}
    finally:
        await db.users.update_one({"id": ani["id"]}, {"$unset": {"allowed_line_codes": ""}})
