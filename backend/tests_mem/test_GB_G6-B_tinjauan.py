"""G6-B putaran perbaikan — temuan tinjauan 24 Des (koreksi pesanan satu pintu).

Tiap uji di sini menirukan satu temuan: keadaan pesanan berubah selagi permintaannya menunggu, dua pekerjaan di pesanan yang
sama, barang pengganti berharga lama, rute lama pada pesanan ber-uang-muka, cicilan yang disusun orang, jenjang nominal, dan
nota pada pesanan yang baru sebagian terkirim. Pesanan, pelanggan, barang, dan roll memakai FIXTURE `test_GB_G6-B_permintaan`
(100 m merah × 10.000 + 50 m linen × 15.000 = 1.750.000 + PPN 11 % = 1.942.500). Balapan di MongoDB asli dijalankan terpisah.
"""
from __future__ import annotations

import asyncio
import contextvars
import importlib

import pytest

from pembantu import koreksi_pesanan
from services import kunci_pesanan as kp

_p = importlib.import_module("tests_mem.test_GB_G6-B_permintaan")
dunia, kain, kedua_diskon = _p.dunia, _p.kain, _p.kedua_diskon   # fixture bersama
ajukan, barang, pesan, pratinjau, putus, so_kini, uid = (
    _p.ajukan, _p.barang, _p.pesan, _p.pratinjau, _p.putus, _p.so_kini, _p.uid)
KSC = _p.KSC
pytestmark = pytest.mark.anyio


# ── alat ────────────────────────────────────────────────────────────────────────────────────────────────────────────
async def _amd(db, amd_id: str) -> dict:
    return await db.doc_amendments.find_one({"id": amd_id}, {"_id": 0})


async def _nota(db, oid: str) -> list:
    return [n async for n in db.credit_notes.find({"order_id": oid, "status": {"$ne": "void"}}, {"_id": 0})]


async def _akun(db, oid: str, kode: str) -> float:
    """Debit − kredit satu akun dari semua jurnal pesanan itu."""
    total = 0.0
    async for je in db.journal_entries.find({"status": {"$ne": "void"}, "$or": [{"ref.order_id": oid}, {"source_id": oid}]}):
        total += sum(float(x.get("debit") or 0) - float(x.get("credit") or 0) for x in je["lines"] if x["account_code"] == kode)
    return round(total, 2)


async def _sisa_jadwal(oid: str) -> float:
    from services import payment_plan_service as plans
    await plans.recompute_for_doc("sales_order", oid)
    plan = await plans.get_active("sales_order", oid) or {}
    return round(sum(float(x["amount"]) - float(x.get("paid_amount") or 0) for x in plan.get("lines") or []), 2)


async def _uang_masuk(klien, d, oid: str, jumlah: float):
    r = await klien.post("/api/ar-receipts", headers=d["adm"], json={
        "customer_id": d["cus"], "amount": jumlah, "method": "transfer", "entity_id": KSC, "account_id": d["rek"],
        "reference_no": uid("TRF"), "allocations": [{"order_id": oid, "amount": jumlah}]})
    assert r.status_code == 200, r.text


@pytest.fixture
def kirim(db, monkeypatch):
    """Kirim tugas gudang (semua, atau barang tertentu); pemindahan roll fisik ditiru."""
    from services import shipment_service as shs

    async def _roll_keluar(order_id, product_id, warehouse_id, jumlah, roll_ids=None, **_kw):
        return {"shipped": float(jumlah), "rolls": [{"roll_id": uid("r"), "length": float(jumlah), "unit_cost": 4000,
                                                     "extended_cost": float(jumlah) * 4000}]}
    monkeypatch.setattr(shs, "ship_order_rolls", _roll_keluar)

    async def _kirim(oid: str, pid: str = "") -> None:
        async for t in db.wms_tasks.find({"order_id": oid, "status": {"$nin": ["cancelled", "dispatched"]},
                                          **({"product_id": pid} if pid else {})}, {"_id": 0}):
            await db.wms_tasks.update_one({"id": t["id"]}, {"$set": {"status": "packing", "picked_qty": t["quantity"]}})
            _t, shp = await shs.dispatch_task(await db.wms_tasks.find_one({"id": t["id"]}, {"_id": 0}), t["quantity"], "Gudang Uji")
            assert shp["gl_status"] == "posted", shp
    return _kirim


async def _atur(kunci: str, nilai) -> None:
    from services import config_resolver as resolver
    await resolver.set_value(kunci, nilai, scope_type="entity", scope_id=KSC, reason="uji G6-B", actor="uji")


async def _pulihkan(kunci: str) -> None:
    from services import config_resolver as resolver
    await resolver.clear_layer(kunci, scope_type="entity", scope_id=KSC, actor="uji", reason="pulihkan")


async def _selagi_dipegang(oid: str, kerja, sela=None):
    """Pesanan sedang dikerjakan orang lain: `kerja` dimulai, `sela` mengubah keadaan, lalu kuncinya dilepas."""
    async with kp.kunci_pesanan(oid, "uji orang lain"):
        tugas = asyncio.create_task(kerja(), context=contextvars.Context())
        await asyncio.sleep(0.6)
        if sela:
            await sela()
    return await tugas


HARGA_TURUN = lambda k: {"lines": [{"product_id": k["merah"], "price": 9000}]}   # noqa: E731 — −100.000 → −111.000 dengan PPN
NAIK = lambda k: {"lines": [{"product_id": k["merah"], "quantity": 150}]}        # noqa: E731 — +555.000


async def _menunggu(klien, d, oid: str, body: dict) -> dict:
    r = await ajukan(klien, d["h_sales"], oid, body)
    assert r.status_code == 200 and r.json()["status"] == "pending_approval", r.text
    return r.json()


# ── 1. cara penerapan ditentukan saat DISETUJUI ─────────────────────────────────────────────────────────────────────
async def test_T1_barang_terkirim_selagi_menunggu_jadi_nota_kredit(klien, db, dunia, kain, kirim):
    so = await pesan(klien, db, dunia, kain)
    amd = await _menunggu(klien, dunia, so["id"], HARGA_TURUN(kain))
    assert amd["method"] == "re_derive"
    await kirim(so["id"])
    r = await putus(klien, dunia["h_man"], amd["id"])
    assert r.status_code == 200, r.text
    simpan = await _amd(db, amd["id"])
    assert (simpan["status"], simpan["method"]) == ("applied", "credit_note"), simpan
    n, = await _nota(db, so["id"])
    assert (n["kind"], n["status"], n["gross_amount"]) == ("credit_note", "posted", 111_000)
    assert (await so_kini(db, so["id"]))["grand_total"] == so["grand_total"], "isi pesanan terkirim tidak ditulis ulang"
    assert -await _akun(db, so["id"], "4-1000") == 1_650_000
    assert await _akun(db, so["id"], "1-1200") == await _sisa_jadwal(so["id"]) == 1_831_500


@pytest.mark.parametrize("body,jenis,nilai", [(HARGA_TURUN, "credit_note", 111_000), (NAIK, "debit_note", 555_000)])
async def test_T1_faktur_terbit_selagi_menunggu(klien, db, dunia, kain, body, jenis, nilai):
    """Hasilnya sama dengan bila permintaan diajukan sesudah fakturnya terbit: selisihnya jadi nota yang menunjuk faktur."""
    from services.tax_invoice_service import issue_tax_invoice
    so = await pesan(klien, db, dunia, kain)
    amd = await _menunggu(klien, dunia, so["id"], body(kain))
    assert amd["invoice_impact"] is None
    await issue_tax_invoice(so["id"], None, None, None, "Uji")
    r = await putus(klien, dunia["h_man"], amd["id"])
    assert r.status_code == 200, r.text
    n, = await _nota(db, so["id"])
    assert (n["kind"], n["gross_amount"], n["status"]) == (jenis, nilai, "posted") and n["tax_invoice_number"]
    simpan = await _amd(db, amd["id"])
    assert simpan["invoice_impact"]["note_kind"] == jenis and "terbit otomatis" in simpan["method_label"], simpan


async def test_T1_uang_masuk_selagi_menunggu(klien, db, dunia, kain):
    so = await pesan(klien, db, dunia, kain)
    amd = await _menunggu(klien, dunia, so["id"], NAIK(kain))
    await _uang_masuk(klien, dunia, so["id"], so["grand_total"])
    assert (await so_kini(db, so["id"]))["payment_status"] == "paid"
    assert (await putus(klien, dunia["h_man"], amd["id"])).status_code == 200
    kini = await so_kini(db, so["id"])
    assert (kini["payment_status"], kini["grand_total"]) == ("partial", 2_497_500)
    assert (await _amd(db, amd["id"]))["payment_impact"]["due_after"] == 555_000


# ── 2 & 4. barang pengganti dan tambahan dinilai terhadap harganya sendiri ──────────────────────────────────────────
async def test_T2_ganti_barang_dengan_harga_lama_menunggu(klien, db, dunia, kain):
    """Barang 25.000 menggantikan barang 10.000 dengan harga dan jumlah lama: total sama, tetapi 60 % di bawah harganya."""
    mahal = await barang(db, dunia, "Sutra Mahal", 25000)
    so = await pesan(klien, db, dunia, kain)
    body = {"lines": [{"product_id": kain["merah"], "replace_with": mahal, "price": 10000}]}
    pv = (await pratinjau(klien, dunia["h_sales"], so["id"], body)).json()
    assert pv["impact"]["delta"] == 0 and pv["requires_approval"] is True, pv
    assert any("Sutra Mahal" in x and "di bawah" in x for x in pv["explain"]), pv["explain"]
    amd = await _menunggu(klien, dunia, so["id"], body)
    assert (await so_kini(db, so["id"]))["items"] == so["items"]
    assert (await putus(klien, dunia["h_man"], amd["id"])).status_code == 200
    assert mahal in {i["product_id"] for i in (await so_kini(db, so["id"]))["items"]}


@pytest.mark.parametrize("jenis", ["tambah", "ganti", "ubah"])
async def test_T4_harga_di_bawah_batas_menunggu_walau_sakelar_mati(klien, db, dunia, kain, jenis):
    so = await pesan(klien, db, dunia, kain)
    body = {"tambah": {"add_items": [{"product_id": kain["biru"], "quantity": 5, "price": 1000}]},
            "ganti": {"lines": [{"product_id": kain["merah"], "replace_with": kain["hijau"], "price": 10000}]},
            "ubah": {"lines": [{"product_id": kain["merah"], "price": 9000}]}}[jenis]
    nama = {"tambah": "Katun Biru", "ganti": "Katun Hijau", "ubah": "Katun Merah"}[jenis]
    kunci = {"amendment.perubahan_nilai_wajib_setuju": False, "amendment.approval_threshold_pct": 90}
    try:
        for k, v in kunci.items():
            await _atur(k, v)
        r = await ajukan(klien, dunia["h_sales"], so["id"], body)
        assert r.status_code == 200 and r.json()["status"] == "pending_approval", r.text
        assert any(nama in x and "di bawah" in x for x in r.json()["explain"]), r.json()["explain"]
    finally:
        for k in kunci:
            await _pulihkan(k)


# ── 3. satu kunci per pesanan ───────────────────────────────────────────────────────────────────────────────────────
@pytest.mark.parametrize("pekerjaan", ["putusan", "ajukan", "faktur", "uang", "kirim", "tugas", "batal", "tutup_sisa", "pindai"])
async def test_T3_pekerjaan_lain_menunggu_kunci_yang_sama(klien, db, dunia, kain, monkeypatch, kirim, pekerjaan):
    """Selagi seseorang mengerjakan pesanan ini, pekerjaan lain tidak membaca angka lama: menunggu, lalu 409."""
    from fastapi import HTTPException
    from services import outbound_task_state as ots, shipment_service as shs, so_close_remaining_service as scr
    from services.tax_invoice_service import issue_tax_invoice
    so = await pesan(klien, db, dunia, kain)
    if pekerjaan == "tutup_sisa":   # hanya untuk pesanan yang sudah terkirim sebagian
        await kirim(so["id"], kain["linen"])
        so = await so_kini(db, so["id"])
    monkeypatch.setitem(kp.kunci_pesanan.__wrapped__.__kwdefaults__, "tunggu", 0.0)
    amd = await _menunggu(klien, dunia, so["id"], (HARGA_TURUN if pekerjaan == "tutup_sisa" else NAIK)(kain))
    tugas = await db.wms_tasks.find_one({"order_id": so["id"], "product_id": kain["merah"]}, {"_id": 0})
    roll = await db.inventory_rolls.find_one({"reserved_ref.id": so["id"], "product_id": kain["merah"]})
    d, oid = dunia, so["id"]
    kerja = {
        "putusan": lambda: putus(klien, d["h_man"], amd["id"]),
        "ajukan": lambda: ajukan(klien, d["h_sales"], oid, {"header": {"delivery_date": _p.besok()}}),
        "faktur": lambda: issue_tax_invoice(oid, None, None, None, "Uji"),
        "uang": lambda: klien.post("/api/ar-receipts", headers=d["adm"], json={
            "customer_id": d["cus"], "amount": 1000, "method": "transfer", "entity_id": KSC, "account_id": d["rek"],
            "reference_no": uid("TRF"), "allocations": [{"order_id": oid, "amount": 1000}]}),
        "kirim": lambda: shs.dispatch_task(tugas, 100, "Gudang Uji"),
        "tugas": lambda: ots.transition(tugas["id"], "advance", "picking", actor_name="Uji"),
        "batal": lambda: klien.post(f"/api/sales-orders/{oid}/cancel", headers=d["adm"], json={"reason": "toko membatalkan"}),
        "tutup_sisa": lambda: scr.execute_close_remaining(oid, {"id": "u", "name": "Uji"}, "toko cukup sebagian"),
        "pindai": lambda: klien.post(f"/api/outbound/tasks/{tugas['id']}/scan-pick?roll_id={roll['id']}", headers=d["adm"]),
    }[pekerjaan]

    async def coba():
        try:
            r = await kerja()
        except HTTPException as exc:
            return exc.status_code, exc.detail
        return (r.status_code, r.json().get("detail")) if hasattr(r, "status_code") else (200, r)
    async with kp.kunci_pesanan(oid, "uji orang lain"):
        status, detail = await asyncio.create_task(coba(), context=contextvars.Context())
    assert status == 409 and detail["code"] == "SAGA_IN_PROGRESS" and "uji orang lain" in detail["message"], (status, detail)
    kini = await so_kini(db, oid)
    assert (kini["items"], kini["status"], kini.get("payments") or []) == (so["items"], so["status"], [])
    assert (await _amd(db, amd["id"]))["status"] == "pending_approval"
    assert (await db.wms_tasks.find_one({"id": tugas["id"]}))["status"] == tugas["status"]
    assert not await db.tax_invoices.find_one({"order_id": oid})


async def test_T3_faktur_memakai_nilai_sesudah_kunci_dipegang(klien, db, dunia, kain):
    """Koreksi berlaku selagi faktur menunggu giliran: faktur memuat nilai baru, bukan yang terbaca di awal."""
    from services.tax_invoice_service import issue_tax_invoice
    so = await pesan(klien, db, dunia, kain)
    amd = await _menunggu(klien, dunia, so["id"], NAIK(kain))
    async with kp.kunci_pesanan(so["id"], "uji"):
        tugas = asyncio.create_task(issue_tax_invoice(so["id"], None, None, None, "Uji"), context=contextvars.Context())
        await asyncio.sleep(0.4)
        assert (await putus(klien, dunia["h_man"], amd["id"])).status_code == 200
    await tugas
    f = await db.tax_invoices.find_one({"order_id": so["id"]})
    assert f["grand_total"] == (await so_kini(db, so["id"]))["grand_total"] == 2_497_500
    assert await _nota(db, so["id"]) == []


# ── 5. rute lama lewat pintu yang sama ──────────────────────────────────────────────────────────────────────────────
@pytest.mark.parametrize("perubahan,total", [({"field": "price", "to": 10050}, 1_948_050), ({"field": "quantity", "to": 150}, 2_497_500)])
async def test_T5_rute_lama_pada_pesanan_beruang_muka(klien, db, dunia, kain, perubahan, total):
    so = await pesan(klien, db, dunia, kain, dp=500_000)
    isi = {"doc_type": "sales_order", "doc_id": so["id"], "reason_code": "price_correction", "note": "uji",
           "changes": [{**perubahan, "product_id": kain["merah"]}]}
    r = await koreksi_pesanan(klien, headers=dunia["h_sales"], json=isi)
    assert r.status_code == 200 and r.json()["status"] == "pending_approval", r.text
    assert await _nota(db, so["id"]) == [] and (await so_kini(db, so["id"]))["items"] == so["items"]
    assert (await putus(klien, dunia["h_man"], r.json()["id"])).status_code == 200
    kini = await so_kini(db, so["id"])
    assert kini["grand_total"] == total and await _nota(db, so["id"]) == []
    await _p.stok_seimbang(db, kini, kain)
    await _p.piutang_seimbang(db, kini, 500_000)


# ── 6. status bayar ─────────────────────────────────────────────────────────────────────────────────────────────────
async def test_T6_status_bayar_dari_uang_terakhir(klien, db, dunia, kain):
    """Uang tercatat di antara bacaan awal dan putusan: status bayar mengikuti uang yang terakhir tercatat."""
    so = await pesan(klien, db, dunia, kain)
    amd = await _menunggu(klien, dunia, so["id"], {"lines": [{"product_id": kain["merah"], "quantity": 50}]})

    async def uang():
        await _uang_masuk(klien, dunia, so["id"], 1_387_500)
    r = await _selagi_dipegang(so["id"], lambda: putus(klien, dunia["h_man"], amd["id"]), uang)
    assert r.status_code == 200, r.text
    kini = await so_kini(db, so["id"])
    assert (kini["grand_total"], kini["payment_status"]) == (1_387_500, "paid")


# ── 7. pindai roll ──────────────────────────────────────────────────────────────────────────────────────────────────
async def test_T7_pindai_selagi_putusan_berjalan(klien, db, dunia, kain):
    """Roll yang keburu dipindai tidak kembali tersedia; permintaan jumlahnya ditutup karena barangnya sudah disiapkan."""
    so = await pesan(klien, db, dunia, kain)
    amd = await _menunggu(klien, dunia, so["id"], {"lines": [{"product_id": kain["merah"], "quantity": 50}]})
    tugas = await db.wms_tasks.find_one({"order_id": so["id"], "product_id": kain["merah"]}, {"_id": 0})
    roll = await db.inventory_rolls.find_one({"reserved_ref.id": so["id"], "product_id": kain["merah"]})

    async def pindai():
        r = await klien.post(f"/api/outbound/tasks/{tugas['id']}/scan-pick?roll_id={roll['id']}", headers=dunia["adm"])
        assert r.status_code == 200, r.text
    r = await _selagi_dipegang(so["id"], lambda: putus(klien, dunia["h_man"], amd["id"]), pindai)
    assert r.status_code in (400, 409), r.text
    kini = await db.inventory_rolls.find_one({"id": roll["id"]})
    assert kini["reserved_ref"]["id"] == so["id"] and kini["status"] != "available", kini["status"]
    assert (await db.wms_tasks.find_one({"id": tugas["id"]}))["quantity"] == 100
    simpan = await _amd(db, amd["id"])
    assert simpan["status"] == "rejected" and "sudah disiapkan" in simpan["decision_note"], simpan


# ── 8. rencana cicilan yang disusun orang ───────────────────────────────────────────────────────────────────────────
async def _cicilan(klien, d, so: dict) -> dict:
    separuh = so["grand_total"] / 2
    r = await klien.post("/api/payment-plans", headers=d["adm"], json={
        "doc_type": "sales_order", "doc_id": so["id"], "mode": "custom", "lines": [
            {"label": "Cicilan 1", "amount": separuh, "due_date": _p.besok(10)},
            {"label": "Cicilan 2", "amount": separuh, "due_date": _p.besok(40)}]})
    assert r.status_code == 200, r.text
    return r.json()


async def test_T8_cicilan_manual_ditolak_dengan_jalan_keluar(klien, db, dunia, kain):
    so = await pesan(klien, db, dunia, kain)
    amd = await _menunggu(klien, dunia, so["id"], NAIK(kain))   # rencananya dibuat selagi menunggu
    await _cicilan(klien, dunia, so)
    r = await putus(klien, dunia["h_man"], amd["id"])
    assert r.status_code == 409 and "rencana cicilan" in r.text, r.text
    assert (await putus(klien, dunia["h_man"], amd["id"], "reject")).status_code == 200
    for r in (await pratinjau(klien, dunia["h_sales"], so["id"], NAIK(kain)), await ajukan(klien, dunia["h_sales"], so["id"], NAIK(kain))):
        assert r.status_code == 409 and r.json()["detail"]["code"] == "rencana_cicilan", r.text
        assert "batalkan rencana cicilan dulu" in r.json()["detail"]["message"]
    assert (await so_kini(db, so["id"]))["grand_total"] == so["grand_total"]
    r = await ajukan(klien, dunia["h_sales"], so["id"], {"header": {"notes": "Kirim pagi"}})   # tanpa nilai tetap boleh
    assert r.status_code == 200, r.text


async def test_T8_nota_kredit_mengurangi_sisa_cicilan(klien, db, dunia, kain, kirim):
    so = await pesan(klien, db, dunia, kain)
    await _cicilan(klien, dunia, so)
    await kirim(so["id"])
    amd = await _menunggu(klien, dunia, so["id"], HARGA_TURUN(kain))
    r = await putus(klien, dunia["h_man"], amd["id"])
    assert r.status_code == 200, r.text
    assert await _sisa_jadwal(so["id"]) == await _akun(db, so["id"], "1-1200") == 1_831_500


# ── 9. jenjang nominal ──────────────────────────────────────────────────────────────────────────────────────────────
@pytest.mark.parametrize("body", [HARGA_TURUN, lambda k: {"lines": [{"product_id": k["merah"], "quantity": 50}]}])
async def test_T9_jenjang_nominal_sama_untuk_harga_dan_jumlah(klien, db, dunia, kain, body):
    so = await pesan(klien, db, dunia, kain)
    from services import approval_policy_service as aps
    await db.approval_policies.insert_many([
        {**aps._row("amendment", KSC, 1, ["manager", "admin"], max_amount=100_000, setara=False), "id": "g6b_t9_1", "version": 1},
        {**aps._row("amendment", KSC, 1, ["admin"], min_amount=100_000, sort=2, setara=False), "id": "g6b_t9_2", "version": 1}])
    try:
        amd = await _menunggu(klien, dunia, so["id"], body(kain))
        assert amd["required_role"] == "admin" and amd["approval_amount"] >= 100_000, amd
        r = await putus(klien, dunia["h_man"], amd["id"])
        assert r.status_code in (400, 403), r.text
        assert (await _amd(db, amd["id"]))["status"] == "pending_approval"
        assert (await putus(klien, dunia["adm"], amd["id"])).status_code == 200
    finally:
        await db.approval_policies.delete_many({"id": {"$in": ["g6b_t9_1", "g6b_t9_2"]}})


# ── 10. nota pada pesanan yang baru sebagian terkirim ───────────────────────────────────────────────────────────────
@pytest.mark.parametrize("dp", [0, 300_000])
async def test_T10_bagian_tertangguh_tidak_dikurangkan_dua_kali(klien, db, dunia, kain, kirim, dp):
    so = await pesan(klien, db, dunia, kain, dp=dp)
    await kirim(so["id"], kain["linen"])
    assert (await so_kini(db, so["id"]))["status"] == "partially_shipped"
    amd = await _menunggu(klien, dunia, so["id"], {"lines": [{"product_id": kain["linen"], "price": 14000}]})   # −55.500
    assert (await putus(klien, dunia["h_man"], amd["id"])).status_code == 200
    await kirim(so["id"])
    assert -await _akun(db, so["id"], "4-1000") == 1_700_000
    assert await _akun(db, so["id"], "1-1200") == await _sisa_jadwal(so["id"]) == 1_887_000 - dp


async def test_T10_nota_debit_tidak_ditagih_dua_kali(klien, db, dunia, kain, kirim):
    """Harga naik pada pesanan sebagian terkirim: bagian yang menunggu surat jalan berikutnya ditagih bersama surat jalannya."""
    so = await pesan(klien, db, dunia, kain)
    await kirim(so["id"], kain["linen"])
    # Masing-masing +55.500. Putaran 4: bagian yang sudah terkirim dihitung dari barangnya (dulu rata-rata pesanan), jadi kenaikan
    # linen yang sudah dikirim ditagih sekarang seluruhnya dan kenaikan merah menunggu surat jalannya.
    amd = await _menunggu(klien, dunia, so["id"], {"lines": [{"product_id": kain["linen"], "price": 16000},
                                                             {"product_id": kain["merah"], "price": 10500}]})
    assert (await putus(klien, dunia["h_man"], amd["id"])).status_code == 200
    assert await _akun(db, so["id"], "1-1200") == await _sisa_jadwal(so["id"]) == 832_500 + 55_500
    await kirim(so["id"])
    assert -await _akun(db, so["id"], "4-1000") == 1_850_000
    assert await _akun(db, so["id"], "1-1200") == await _sisa_jadwal(so["id"]) == 2_053_500


# ── 11. permintaan yang tidak mungkin lagi ──────────────────────────────────────────────────────────────────────────
@pytest.mark.parametrize("sebab", ["batal", "disiapkan"])
async def test_T11_permintaan_mustahil_ditutup_dengan_alasan(klien, db, dunia, kain, sebab):
    from services import outbound_task_state as ots
    so = await pesan(klien, db, dunia, kain)
    amd = await _menunggu(klien, dunia, so["id"], NAIK(kain))
    if sebab == "batal":
        r = await klien.post(f"/api/sales-orders/{so['id']}/cancel", headers=dunia["adm"], json={"reason": "toko membatalkan"})
        assert r.status_code == 200, r.text
    else:
        t = await db.wms_tasks.find_one({"order_id": so["id"], "product_id": kain["merah"]}, {"_id": 0})
        assert await ots.transition(t["id"], "advance", "picking", actor_name="Uji")
    simpan = await _amd(db, amd["id"])
    assert simpan["status"] == "rejected" and simpan["decision_note"], simpan
    assert ("batal" if sebab == "batal" else "sudah disiapkan") in simpan["decision_note"], simpan["decision_note"]
    r = await putus(klien, dunia["h_man"], amd["id"])
    assert r.status_code == 409 and "sudah ditutup" in r.json()["detail"], r.text


@pytest.mark.parametrize("menang", ["batal", "setuju"])
async def test_T11_batal_dan_setuju_bersamaan_satu_pemenang(klien, db, dunia, kain, menang):
    """Koreksi harga disetujui bersamaan dengan pesanan dibatalkan. Batal dulu → persetujuannya 409 dan nilai pesanan batal
    tidak berubah; setuju dulu → batalnya dinilai dengan nilai baru, dan tidak menulis apa pun sebelum gilirannya."""
    so = await pesan(klien, db, dunia, kain)
    await _uang_masuk(klien, dunia, so["id"], 500_000)   # sudah ada uang: pembatalannya lewat aturan persetujuan bernilai
    amd = await _menunggu(klien, dunia, so["id"], HARGA_TURUN(kain))
    jawab = {}

    async def setuju():
        jawab["setuju"] = await putus(klien, dunia["h_man"], amd["id"])

    async def batal():
        jawab["batal"] = await klien.post(f"/api/sales-orders/{so['id']}/cancel", headers=dunia["adm"],
                                          json={"reason": "toko membatalkan"})

    async def sela():
        kini = await so_kini(db, so["id"])
        assert kini.get("cancel_request") in (None, {}), "belum gilirannya, tetapi pesanannya sudah ditulisi"
        await (batal if menang == "batal" else setuju)()
    await _selagi_dipegang(so["id"], setuju if menang == "batal" else batal, sela)
    kini, simpan = await so_kini(db, so["id"]), await _amd(db, amd["id"])
    assert (jawab["batal"].status_code, kini["status"]) == (200, "cancelled"), jawab["batal"].text
    dicatat = kini["cancel_requests"][-1]["amount"]
    if menang == "batal":
        assert jawab["setuju"].status_code == 409 and "sudah ditutup" in jawab["setuju"].json()["detail"], jawab["setuju"].text
        assert simpan["status"] == "rejected" and "batal" in simpan["decision_note"], simpan
        assert (kini["grand_total"], dicatat) == (1_942_500, 1_942_500), kini["cancel_requests"]
    else:
        assert jawab["setuju"].status_code == 200 and simpan["status"] == "applied", jawab["setuju"].text
        assert (kini["grand_total"], dicatat) == (1_831_500, 1_831_500), kini["cancel_requests"]


async def test_T11_koreksi_harga_tidak_ikut_ditutup_saat_disiapkan(klien, db, dunia, kain):
    from services import outbound_task_state as ots
    so = await pesan(klien, db, dunia, kain)
    amd = await _menunggu(klien, dunia, so["id"], HARGA_TURUN(kain))
    t = await db.wms_tasks.find_one({"order_id": so["id"], "product_id": kain["merah"]}, {"_id": 0})
    assert await ots.transition(t["id"], "advance", "picking", actor_name="Uji")
    assert (await _amd(db, amd["id"]))["status"] == "pending_approval"
    assert (await putus(klien, dunia["h_man"], amd["id"])).status_code == 200


# ── 12. total Rp0 ───────────────────────────────────────────────────────────────────────────────────────────────────
async def test_T12_total_nol_ditandai(klien, db, dunia, kain):
    """Yang tersisa hanya barang yang sejak awal Rp0: boleh, tetapi penyetuju membaca bahwa pesanannya jadi Rp0."""
    so = await pesan(klien, db, dunia, kain)
    letak = next(n for n, i in enumerate(so["items"]) if i["product_id"] == kain["linen"])
    await db.sales_orders.update_one({"id": so["id"]}, {"$set": {f"items.{letak}.price": 0, f"items.{letak}.line_total": 0}})
    pv = (await pratinjau(klien, dunia["h_sales"], so["id"], {"lines": [{"product_id": kain["merah"], "remove": True}]})).json()
    assert pv["after"]["grand_total"] == 0 and pv["requires_approval"] is True
    assert any("menjadi Rp0" in x and "batalkan pesanannya" in x for x in pv["explain"]), pv["explain"]


# ── 13. faktor satuan ───────────────────────────────────────────────────────────────────────────────────────────────
async def test_T13_faktor_satuan_asli(klien, db, dunia, kain):
    """1 yard → 100 yard: jumlah gudangnya sama dengan pesanan baru 100 yard (91,44 m), bukan 100 × 0,91."""
    baru = await pesan(klien, db, dunia, kain, konfirmasi=False, items=[{"product_id": kain["merah"], "quantity": 100, "unit": "yard"}])
    so = await pesan(klien, db, dunia, kain, konfirmasi=False, items=[{"product_id": kain["merah"], "quantity": 1, "unit": "yard"}])
    amd = await _menunggu(klien, dunia, so["id"], {"lines": [{"product_id": kain["merah"], "quantity": 100}]})
    assert (await putus(klien, dunia["h_man"], amd["id"])).status_code == 200
    kini = await so_kini(db, so["id"])
    assert kini["items"][0]["base_quantity"] == baru["items"][0]["base_quantity"] == pytest.approx(91.44)
    assert kini["grand_total"] == baru["grand_total"]


# ── nilai baris sesudah diskon dan pembulatan sen harus > 0 ─────────────────────────────────────────────────────────
NOL = {
    "harga_0004": lambda k: {"lines": [{"product_id": k["merah"], "price": 0.004}]},
    "baris_dan_pesanan": lambda k: {"lines": [{"product_id": k["merah"], "discount_percent": 99.99}], "order_discount_percent": 99.99},
    "tambah_0004": lambda k: {"add_items": [{"product_id": k["biru"], "quantity": 5, "price": 0.004}]},
    "ganti_0004": lambda k: {"lines": [{"product_id": k["merah"], "replace_with": k["biru"], "price": 0.004}]},
}


@pytest.mark.parametrize("jenis", list(NOL))
async def test_N1_nilai_yang_membulat_nol_ditolak_saat_diajukan(klien, db, dunia, kain, kedua_diskon, jenis):
    so = await pesan(klien, db, dunia, kain)
    for r in (await pratinjau(klien, dunia["h_sales"], so["id"], NOL[jenis](kain)),
              await ajukan(klien, dunia["h_sales"], so["id"], NOL[jenis](kain))):
        assert r.status_code == 400 and "Rp0" in r.text, r.text
    assert (await so_kini(db, so["id"]))["items"] == so["items"]


@pytest.mark.parametrize("ubah", [{"discount_percent": 100}, {"price": 0.004}, {"discount_percent": 99.99999999}])
async def test_N2_mesin_perubahan_juga_menolak(klien, db, dunia, kain, kedua_diskon, ubah):
    """`/override` lewat pintu yang sama, dan mesinnya sendiri menolak bila dipanggil dari tempat lain."""
    so = await pesan(klien, db, dunia, kain)
    body = {"note": "uji nilai nol", "lines": [{"product_id": kain["merah"], **ubah}]}
    r = await klien.post(f"/api/sales-orders/{so['id']}/changes", headers=dunia["adm"], json=body)
    assert r.status_code in (400, 422) and (await so_kini(db, so["id"]))["items"] == so["items"], r.text


@pytest.mark.parametrize("ubah", [{"discount_percent": 100}, {"price": 0.004}])
@pytest.mark.parametrize("letak", ["baru", "pengganti"])
async def test_N3_barang_baru_dan_pengganti_dinilai_saat_disetujui(klien, db, dunia, kain, kedua_diskon, letak, ubah):
    so = await pesan(klien, db, dunia, kain)
    amd = await _menunggu(klien, dunia, so["id"], {
        "baru": {"add_items": [{"product_id": kain["biru"], "quantity": 5, "price": 9000}]},
        "pengganti": {"lines": [{"product_id": kain["merah"], "replace_with": kain["biru"], "price": 9000}]}}[letak])
    await db.doc_amendments.update_one({"id": amd["id"]}, {"$set": {
        f"payload.permintaan.add_items.0.beku.{k}": v for k, v in ubah.items()}})
    r = await putus(klien, dunia["h_man"], amd["id"])
    assert r.status_code == 400 and ("Rp0" in r.text or "belum ditetapkan" in r.text) and "Katun Biru" in r.text, r.text
    assert (await so_kini(db, so["id"]))["items"] == so["items"]


async def test_N4_pesanan_baru_memakai_ukuran_yang_sama(klien, db, dunia):
    """Harga daftar yang membulat menjadi Rp0 per satuan ditolak sebelum nomor diambil. (Diskon dari isian pesanan baru
    memang tidak dipakai: potongan hanya lewat harga khusus.)"""
    pid = await barang(db, dunia, "Kain Recehan", 0.004)
    banyak = await db.sales_orders.count_documents({})
    r = await klien.post("/api/sales-orders", headers=dunia["h_sales"], json={
        "customer_id": dunia["cus"], "shipping_address_id": dunia["adr"], "entity_id": KSC, "payment_term_code": "NET30",
        "items": [{"product_id": pid, "quantity": 100, "unit": "meter"}]})
    assert r.status_code == 400 and "Kain Recehan" in r.text and await db.sales_orders.count_documents({}) == banyak, r.text


@pytest.mark.parametrize("baris,diskon_pesanan,harap", [
    ({"price": 10000, "discount_percent": 100}, 0, 0), ({"price": 0.004}, 0, 0), ({"price": 10000, "discount_percent": 99.99}, 99.99, 0),
    ({"price": 1, "discount_percent": 99.9}, 0, 0), ({"price": 10000, "discount_percent": 99.99}, 0, 1.0), ({"price": 10000}, 0, 10000)])
def test_N4_satu_ukuran(baris, diskon_pesanan, harap):
    from services.harga_pesanan import nilai_akhir
    assert nilai_akhir({"quantity": 100, **baris}, diskon_pesanan) == harap
