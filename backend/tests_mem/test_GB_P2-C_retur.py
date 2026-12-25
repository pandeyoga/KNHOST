"""P2-C — uang dan pajak retur jual (tinjauan bebas R3a).

1  saldo pelanggan dari beberapa penyelesaian satu retur diperiksa jumlahnya, bukan satu per satu
2  roll dari barang yang ada di dua baris pesanan dikreditkan dengan harga barisnya sendiri
3  harga khusus dipasang di baris yang memintanya
4  draf dokumen pajak ikut batal bersama notanya, dan draf dokumen yang sudah batal tidak bisa diterbitkan
5  ongkir pelanggan dihitung ulang dari biaya kiriman terkini sesudah potongannya dibalik
6  roll yang ditandai hilang lalu ketemu bisa diterima lagi
7–9  diskon tidak melebihi nilai barang; pesan saat roll ditahan dan saat nilainya tertunda; 10  bulan tertutup

Dua orang bersamaan dan server mati di tengah di MongoDB asli: `scripts/uji_mati/retur.py` (balik, hilang)."""
from __future__ import annotations

import pytest

from core_utils import now_iso
from pembantu import buka_periode, tutup_periode
from pembantu_g6c import NILAI, akun, pesanan
from pembantu_g6c_mati import _larik, disapu, dunia, h_sales, mesin, tiap_titik  # noqa: F401  — fixture
from pembantu_rqc import (KIRIMAN, KSC, ambil, balik, buat_kiriman, buat_qc2, pindai, proses_uang, roll_retur, setujui, tandai_hilang,
                          uid, vdi)

pytestmark = pytest.mark.anyio


async def _retur(klien, h_sales, h, dunia, so, kode=None):  # noqa: F811
    [r] = await buat_qc2(klien, h_sales, dunia, [{"kode": k} for k in kode or so["kode"]])
    await setujui(klien, h, r["id"])
    return r["id"]


async def _uang(klien, h, dunia, ret, putusan):  # noqa: F811
    r = await proses_uang(klien, h, ret, putusan, refund_account_id=dunia["rekening"])
    assert r.status_code == 200, r.text
    return r.json()


async def _saldo(dunia):  # noqa: F811
    from services import store_credit_service as sc
    return await sc.balance(dunia["sari"]["id"], KSC)


# ═══ 1. Saldo pelanggan ══════════════════════════════════════════════════════════════════════════════════════════════
@pytest.mark.parametrize("dipakai", [0.0, 1.0, NILAI])
async def test_1_saldo_bertahap_dibalik_hanya_bila_semuanya_masih_ada(klien, kepala_admin, h_sales, db, dunia, dipakai):  # noqa: F811
    await db.store_credit_ledger.delete_many({"customer_id": dunia["sari"]["id"]})   # sisa kasus sebelumnya
    so = await pesanan(db, dunia, bayar=1.0)
    ret = await _retur(klien, h_sales, kepala_admin, dunia, so)
    for roll in so["roll"]:   # dua kali proses uang, dua baris saldo
        await _uang(klien, kepala_admin, dunia, ret, {roll: "store_credit"})
    assert await _saldo(dunia) == 2 * NILAI
    if dipakai:
        lain = await pesanan(db, dunia, bayar=0.0)
        r = await klien.post("/api/store-credit/redeem", headers=kepala_admin, json={
            "customer_id": dunia["sari"]["id"], "entity_id": KSC, "amount": dipakai,
            "allocations": [{"order_id": lain["id"], "amount": dipakai}]})
        assert r.status_code == 200, r.text
    belum = await akun(db)
    r = await balik(klien, kepala_admin, ret)
    if not dipakai:
        assert r.status_code == 200 and await _saldo(dunia) == 0, r.text
        return
    assert r.status_code in (400, 409) and "sudah dipakai" in r.text, (r.status_code, r.text[:300])
    assert await _saldo(dunia) == 2 * NILAI - dipakai and await akun(db) == belum
    d = await db.sales_returns.find_one({"id": ret})
    assert len(d["settlements"]) == 2 and "saga_lock" not in d


# ═══ 4. Dokumen pajak nota yang batal ════════════════════════════════════════════════════════════════════════════════
async def _pajak(klien, db, h, dunia, so):  # noqa: F811
    """Pembeli berdata pajak dan faktur pesanannya terbit: nota retur sesudah ini lahir dengan draf dokumen pajaknya."""
    await db.customers.update_one({"id": dunia["sari"]["id"]}, {"$set": {"npwp": "0012345678901000", "tax_profile": {"tax_address": "Jl. Kain 1, Bandung"}}})
    r = await klien.post(f"/api/sales-orders/{so['id']}/tax-invoice", headers={**h, "X-Entity-Id": KSC}, json={})
    assert r.status_code == 200, r.text


async def _dok(db, so, **q):
    return await db.tax_invoices.find({"order_id": so["id"], "doc_kind": "retur", **q}, {"_id": 0}).sort("created_at", 1).to_list(20)


async def _retur_lama(klien, db, h, dunia, so):  # noqa: F811
    """Retur gaya lama satu roll, diselesaikan utuh jadi saldo pelanggan."""
    roll, sr = so["roll"][0], uid("sr")
    await db.sales_returns.insert_one({
        "id": sr, "number": f"RJ/P2C/{sr[-6:]}", "entity_id": KSC, "status": "inspected", "order_id": so["id"], "order_number": so["number"],
        "customer_id": dunia["sari"]["id"], "customer_name": "Toko Sari", "attachments": [{"id": "att_p2c", "name": "foto.jpg"}],
        "created_at": now_iso(), "goods_arrived_at": now_iso(), "roll_locations": {roll: {"stage": "received", "warehouse_id": dunia["gdj"]}},
        "items": [{"product_id": dunia["produk"], "product_name": "Kain Uji RQC", "quantity_returned": 40, "unit": "yard", "condition": "ok",
                   "reason": "salah warna", "roll_ids": [roll], "roll_qtys": {roll: 40}, "inspection": {
                       "grade": "A", "roll_results": {roll: {"grade": "A", "actual_qty": 40, "condition": "ok"}}}}]})
    r = await klien.post(f"/api/sales-returns/{sr}/settle", headers=h, json={"outcome": "store_credit", "decision_note": "uji"})
    assert r.status_code == 200, r.text
    return sr


async def _terbitkan(klien, h, f):
    return await klien.post(f"/api/tax-invoices/{f['id']}/issue", headers={**h, "X-Entity-Id": KSC}, json={})


@pytest.mark.parametrize("cara", ["per_roll", "utuh"])
async def test_4_draf_pajak_batal_bersama_notanya(klien, kepala_admin, h_sales, db, dunia, cara):  # noqa: F811
    from services import faktur_koreksi as fk
    so = await pesanan(db, dunia, bayar=1.0)
    await _pajak(klien, db, kepala_admin, dunia, so)
    if cara == "utuh":
        ret = await _retur_lama(klien, db, kepala_admin, dunia, so)
    else:
        ret = await _retur(klien, h_sales, kepala_admin, dunia, so)
        await _uang(klien, kepala_admin, dunia, ret, {r: "store_credit" for r in so["roll"]})
    [f] = await _dok(db, so, status="draf")
    r = await balik(klien, kepala_admin, ret)
    assert r.status_code == 200, r.text
    [f] = await _dok(db, so)
    assert f["status"] == "batal" and "sudah" not in f["discard_reason"] and "active_key" not in f, f
    assert (await fk.periksa())["salah"] == []
    if cara == "per_roll":   # diproses ulang: hanya nota yang berlaku yang punya draf, dan draf itu bisa terbit
        await _uang(klien, kepala_admin, dunia, ret, {r: "store_credit" for r in so["roll"]})
        [baru] = await _dok(db, so, status="draf")
        assert (await _terbitkan(klien, kepala_admin, baru)).status_code == 200


async def test_4_draf_dokumen_batal_tidak_terbit(klien, kepala_admin, h_sales, db, dunia):  # noqa: F811
    """Draf yang tertinggal (data lama): penerbitannya ditolak, job harian membuangnya."""
    from services import faktur_koreksi as fk, tax_invoice_service as tis
    so = await pesanan(db, dunia, bayar=1.0)
    await _pajak(klien, db, kepala_admin, dunia, so)
    ret = await _retur(klien, h_sales, kepala_admin, dunia, so)
    await _uang(klien, kepala_admin, dunia, ret, {r: "store_credit" for r in so["roll"]})
    [f] = await _dok(db, so, status="draf")
    await db.credit_notes.update_one({"id": f["credit_note_id"]}, {"$set": {"status": "void"}})
    r = await _terbitkan(klien, kepala_admin, f)
    assert r.status_code == 409 and "sudah dibatalkan" in r.text, r.text
    assert len((await fk.periksa())["salah"]) == 1
    await tis.job_tax_draft_backfill()
    assert [x["status"] for x in await _dok(db, so)] == ["batal"] and (await fk.periksa())["salah"] == []
    sj = {"order_id": so["id"], "shipment_no": so["shipment_no"], "trigger": "surat_jalan"}
    assert await tis.sumber_batal(sj) == ""
    await db.shipments.update_one({"id": so["shipment_id"]}, {"$set": {"status": "cancelled"}})
    assert so["shipment_no"] in await tis.sumber_batal(sj)


async def test_4_dokumen_yang_sudah_terbit_ditandai_perlu_dibatalkan(klien, kepala_admin, h_sales, db, dunia):  # noqa: F811
    so = await pesanan(db, dunia, bayar=1.0)
    await _pajak(klien, db, kepala_admin, dunia, so)
    ret = await _retur(klien, h_sales, kepala_admin, dunia, so)
    await _uang(klien, kepala_admin, dunia, ret, {r: "store_credit" for r in so["roll"]})
    [f] = await _dok(db, so, status="draf")
    assert (await _terbitkan(klien, kepala_admin, f)).status_code == 200
    assert (await balik(klien, kepala_admin, ret)).status_code == 200
    [f] = await _dok(db, so)
    assert f["status"] == "normal" and f["perlu_diganti"]["batal"].startswith("Nota kredit") and f["perlu_diganti"]["selisih_ppn"] == -f["ppn_amount"]
    r = await klien.post(f"/api/tax-invoices/{f['id']}/cancel", headers={**kepala_admin, "X-Entity-Id": KSC}, json={"reason": "nota retur dibatalkan"})
    assert r.status_code == 200, r.text
    [f] = await _dok(db, so)
    assert f["status"] == "batal" and "perlu_diganti" not in f


# ═══ 5. Ongkir pelanggan ═════════════════════════════════════════════════════════════════════════════════════════════
@pytest.mark.parametrize("kini", [60_000, 150_000, None])
async def test_5_ongkir_mengikuti_biaya_kiriman_terkini(klien, kepala_admin, h_sales, db, dunia, kini):  # noqa: F811
    """Dipotong 100.000, biayanya diubah (None = pelanggan tidak jadi menanggung), returnya dibalik lalu diproses lagi."""
    h, so = kepala_admin, await pesanan(db, dunia, bayar=1.0)
    [r] = await buat_qc2(klien, h_sales, dunia, [{"kode": k} for k in so["kode"]], complaint_code="salah_pesan")
    ret = r["id"]
    await setujui(klien, h, ret)
    m = await buat_kiriman(klien, h, dunia, so["kode"], asal="toko")
    assert (await klien.post(f"{KIRIMAN}/{m['id']}/dispatch", headers=h, json={})).status_code == 200

    async def biaya(n):
        x = await klien.put(f"{KIRIMAN}/{m['id']}/cost", headers=h, json={"amount": n, "vat_amount": 0, "pay_account_code": ""})
        assert x.status_code == 200, x.text

    async def entri():
        return [(e["status"], e["amount"]) for e in (await db.sales_returns.find_one({"id": ret}))["ongkir_pelanggan"]]
    await biaya(100_000)
    putusan = {roll: "refund" for roll in so["roll"]}
    await _uang(klien, h, dunia, ret, putusan)
    assert await entri() == [("dipotong", 100_000)]
    await biaya(kini or 60_000)
    if kini is None:
        await db.sales_returns.update_one({"id": ret}, {"$set": {"ongkir_bearer": "kn"}})
    assert (await balik(klien, h, ret)).status_code == 200
    harap = kini or 0
    assert await entri() == ([("terbuka", harap)] if harap else [])
    assert (await db.return_manifests.find_one({"id": m["id"]}))["allocations"][0]["kelebihan"] == 0
    awal = await akun(db)
    await _uang(klien, h, dunia, ret, putusan)
    assert await entri() == ([("dipotong", harap)] if harap else [])
    assert round(awal["kas"] - (await akun(db))["kas"], 2) == 2 * NILAI - harap


# ═══ 6. Roll hilang yang ketemu ══════════════════════════════════════════════════════════════════════════════════════
async def _ketemu(klien, h, ret, roll, alasan="ketemu di gudang ekspedisi"):
    return await klien.post(f"/api/sales-returns/{ret}/qc2/rolls/{roll}/found", headers=h, json={"reason": alasan})


async def _hapus_buku(db) -> float:
    n = 0.0
    async for j in db.journal_entries.find({"entity_id": KSC, "status": {"$ne": "void"}}, {"_id": 0, "lines": 1}):
        n += sum(float(b.get("debit") or 0) - float(b.get("credit") or 0) for b in j["lines"] if b["account_code"] == "5-9500")
    return round(n, 2)


async def _retur_hilang(klien, h, h_sales, db, dunia, *, dibawa=True):  # noqa: F811
    """Dua roll dua tahap, uang sudah diproses; roll pertama ditandai hilang."""
    so = await pesanan(db, dunia, bayar=1.0)
    ret = await _retur(klien, h_sales, h, dunia, so)
    if dibawa:
        await ambil(klien, h_sales, ret, dunia["rolls"][so["kode"][0]]["roll_no"], holder_type="ekspedisi", holder_name="JNE")
    await _uang(klien, h, dunia, ret, {r: "store_credit" for r in so["roll"]})
    r = await tandai_hilang(klien, h, ret, so["roll"][0])
    assert r.status_code == 200, r.text
    return so, ret


@pytest.mark.parametrize("dibawa", [True, False])
async def test_6_roll_hilang_ketemu_lalu_diterima(klien, kepala_admin, h_sales, db, dunia, dibawa):  # noqa: F811
    h, buku0 = kepala_admin, await _hapus_buku(db)
    so, ret = await _retur_hilang(klien, h, h_sales, db, dunia, dibawa=dibawa)
    roll, no = so["roll"][0], dunia["rolls"][so["kode"][0]]["roll_no"]
    assert await _hapus_buku(db) > buku0
    r = await klien.post(f"/api/sales-returns/{ret}/scan", headers=h, json={"stage": "received", "codes": [no], "warehouse_id": dunia["gdj"]})
    assert r.status_code >= 400                                        # masih tercatat hilang
    assert (await _ketemu(klien, h, ret, roll, "x")).status_code == 400
    r = await _ketemu(klien, h, ret, roll)
    assert r.status_code == 200, r.text
    d = await db.sales_returns.find_one({"id": ret})
    lok = d["roll_locations"].get(roll)
    assert (lok["stage"], lok["holder"]["name"]) == ("with_holder", "JNE") if dibawa else lok is None, lok
    assert "saga_lock" not in d and await _hapus_buku(db) == buku0
    assert (await _ketemu(klien, h, ret, roll)).status_code == 409      # sekali saja
    # hilang sekali lagi berjurnal sendiri, lalu ketemu lagi dan diterima
    assert (await tandai_hilang(klien, h, ret, roll)).status_code == 200 and await _hapus_buku(db) > buku0
    assert await vdi().inv_rqc_02(db) == []
    assert (await _ketemu(klien, h, ret, roll)).status_code == 200 and await _hapus_buku(db) == buku0
    await pindai(klien, h, ret, "received", no, dunia["gdj"])
    [x] = [x for x in await roll_retur(ret) if x["return_intake"]["source_roll_id"] == roll]
    assert x["return_intake"]["state"] == "valued" and x["status"] == "quarantine", x
    assert await vdi().inv_rqc_02(db) == [] and await vdi().inv_rqc_01(db) == []


async def test_6_hilang_uang_diproses_ulang(klien, kepala_admin, h_sales, db, dunia):  # noqa: F811
    """Sesudah dibalik dan diproses lagi rollnya tetap hilang: bisa dibatalkan (tanpa jurnal) atau ditandai hilang lagi."""
    h, buku0 = kepala_admin, await _hapus_buku(db)
    so, ret = await _retur_hilang(klien, h, h_sales, db, dunia)
    roll = so["roll"][0]
    assert (await balik(klien, h, ret)).status_code == 200
    await _uang(klien, h, dunia, ret, {r: "store_credit" for r in so["roll"]})
    r = await klien.get(f"/api/sales-returns/{ret}/qc2/fates", headers=h)
    assert {x["roll_id"]: x["transit"] for x in r.json()["items"]} == {r: "open" for r in so["roll"]}
    assert (await tandai_hilang(klien, h, ret, roll)).status_code == 200
    assert (await balik(klien, h, ret)).status_code == 200 and await _hapus_buku(db) == buku0
    assert (await _ketemu(klien, h, ret, roll)).status_code == 200
    d = await db.sales_returns.find_one({"id": ret})
    assert d["roll_locations"][roll]["stage"] == "with_holder" and d["status"] == "approved"
    assert await vdi().inv_rqc_02(db) == [] and await vdi().inv_rqc_01(db) == []


async def test_6_ditolak(klien, kepala_admin, h_sales, db, dunia):  # noqa: F811
    """Jurnal penghapusan yang belum terbit, roll yang tidak hilang, dan retur yang sudah berakhir: ditolak tanpa tulisan."""
    h = kepala_admin
    so, ret = await _retur_hilang(klien, h, h_sales, db, dunia)
    assert "tidak tercatat hilang" in (await _ketemu(klien, h, ret, so["roll"][1])).text
    await db.return_transit_values.update_one({"return_id": ret, "status": "lost"}, {"$set": {"loss_gl_status": "failed"}})
    r = await _ketemu(klien, h, ret, so["roll"][0])
    assert r.status_code == 409 and "Posting Gagal" in r.text, r.text
    await db.return_transit_values.update_one({"return_id": ret, "status": "lost"}, {"$set": {"loss_gl_status": "posted"}})
    await db.sales_returns.update_one({"id": ret}, {"$set": {"status": "rejected"}})
    r = await _ketemu(klien, h, ret, so["roll"][0])
    assert r.status_code == 409 and "retur baru" in r.text, r.text


async def test_6_mati_di_tiap_tulisan(klien, kepala_admin, h_sales, db, dunia, mesin):  # noqa: F811
    async def siapkan():
        so, ret = await _retur_hilang(klien, kepala_admin, h_sales, db, dunia)
        return {"id": ret, "so": so["id"], "roll": so["roll"]}

    async def lihat(db_, rid):
        d = await db_.sales_returns.find_one({"id": rid})
        t = [x async for x in db_.return_transit_values.find({"return_id": rid})]
        ids = [x["id"] for x in t]
        return {"lokasi": [(v or {}).get("stage") for v in d["roll_locations"].values()], "tahap": d["goods_stage"], "kunci": "saga_lock" in d,
                "transit": sorted(x["status"] for x in t), "pindai": [e["stage"] for e in d["journey_events"]],
                "jurnal": sorted([j["source_type"] async for j in db_.journal_entries.find({"source_id": {"$in": ids}})])}
    await tiap_titik(db, mesin, siapkan, lambda c: _ketemu(klien, kepala_admin, c["id"], c["roll"][0]), disapu, lihat=lihat)


# ═══ Ringan ══════════════════════════════════════════════════════════════════════════════════════════════════════════
async def test_7_diskon_tidak_melebihi_nilai_barang(klien, kepala_admin, h_sales, db, dunia):  # noqa: F811
    so = await pesanan(db, dunia, bayar=1.0)
    ret = await _retur(klien, h_sales, kepala_admin, dunia, so, so["kode"][:1])

    async def putus(*baris):
        return await klien.post(f"/api/sales-returns/{ret}/compensation", headers=kepala_admin, json={"note": "diskon hasil QC", "lines": [
            {"kind": "discount", "product_id": dunia["produk"], "qty": q, "amount": n, "evidence_ids": []} for q, n in baris]})
    r = await putus((40, 2_000_001))          # 40 yd × 50.000
    assert r.status_code == 400 and "melebihi nilai barang" in r.text, r.text
    r = await putus((10, 100_000), (20, 300_000))
    assert r.status_code == 400 and "dua kali" in r.text, r.text
    assert (await putus((40, 2_000_000))).status_code == 200


@pytest.mark.parametrize("cara", ["per_roll", "utuh"])
async def test_8_pesan_balik_saat_roll_returnya_ditahan(klien, kepala_admin, h_sales, db, dunia, cara):  # noqa: F811
    so = await pesanan(db, dunia, bayar=1.0)
    if cara == "utuh":
        ret = await _retur_lama(klien, db, kepala_admin, dunia, so)
    else:
        ret = await _retur(klien, h_sales, kepala_admin, dunia, so)
        await pindai(klien, kepala_admin, ret, "received", [dunia["rolls"][k]["roll_no"] for k in so["kode"]], dunia["gdj"])
        await _uang(klien, kepala_admin, dunia, ret, {r: "store_credit" for r in so["roll"]})
    x = await db.inventory_rolls.find_one({"return_id": ret, "origin_type": "return"})
    await db.inventory_rolls.update_one({"id": x["id"]}, {"$set": {"status": "blocked", "hold": {"prev_status": "quarantine"}}})
    r = await balik(klien, kepala_admin, ret)
    assert r.status_code in (400, 409) and "Lepas tahanannya" in r.text, r.text
    await db.inventory_rolls.update_one({"id": x["id"]}, {"$set": {"status": "quarantine"}, "$unset": {"hold": ""}})
    assert (await balik(klien, kepala_admin, ret)).status_code == 200


async def test_9_nasib_saat_nilainya_tertunda_bulan_terkunci(klien, kepala_admin, h_sales, db, dunia):  # noqa: F811
    from services.book_date import tanggal_buku
    so = await pesanan(db, dunia, bayar=1.0)
    roll = so["roll"][0]
    ret = await _retur(klien, h_sales, kepala_admin, dunia, so)
    await _uang(klien, kepala_admin, dunia, ret, {r: "store_credit" for r in so["roll"]})
    tutup = await tutup_periode(KSC, tanggal_buku()[:7])
    try:
        await pindai(klien, kepala_admin, ret, "received", dunia["rolls"][so["kode"][0]]["roll_no"], dunia["gdj"])
    finally:
        await buka_periode(tutup["id"])
    r = await klien.post(f"/api/sales-returns/{ret}/qc2/rolls/{roll}/fate", headers=kepala_admin, json={})
    assert r.status_code == 409 and "Posting Gagal" in r.text, r.text
    r = await klien.get(f"/api/sales-returns/{ret}/qc2/fates", headers=kepala_admin)
    assert {x["roll_id"]: x["blocked"] for x in r.json()["items"]} == {
        roll: "NILAI_BELUM_MASUK", so["roll"][1]: "UANG_PELANGGAN_BELUM_DIPROSES"}


async def test_10_uang_mundur_dari_bulan_tertutup(klien, kepala_admin, h_sales, db, dunia):  # noqa: F811
    """Sama dengan pintu kas lain: bulan yang sudah ditutup tidak berubah di buku besar, pembaliknya bertanggal hari ini, dan saldo kas
    menurut daftar kas = menurut buku besar."""
    from services.posting_registry import tanggal_pembalik
    so = await pesanan(db, dunia, bayar=1.0)
    ret = await _retur(klien, h_sales, kepala_admin, dunia, so)
    awal = await akun(db)
    await _uang(klien, kepala_admin, dunia, ret, {r: "refund" for r in so["roll"]})
    q = {"source_type": "sales_return", "source_id": {"$regex": ret}}
    await db.journal_entries.update_many(q, {"$set": {"date": "2025-01-15"}})
    await db.cash_transactions.update_many({"ref_id": {"$regex": ret}}, {"$set": {"txn_date": "2025-01-15"}})
    tutup = await tutup_periode(KSC, "2025-01")
    try:
        assert (await balik(klien, kepala_admin, ret)).status_code == 200
    finally:
        await buka_periode(tutup["id"])
    assert tanggal_pembalik("2025-01-15") == ""      # = hari ini, aturan semua pintu batal kas
    pembalik = [j["date"][:7] async for j in db.journal_entries.find({"source_type": "sales_return_reversal", "source_id": {"$regex": ret}})]
    assert pembalik and "2025-01" not in pembalik and await akun(db) == awal
    assert await db.cash_transactions.count_documents({"ref_id": {"$regex": ret}, "status": {"$ne": "void"}}) == 0
