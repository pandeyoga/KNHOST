"""G2-B putaran 4 — pelaku yang benar di alur makloon, tindakan sistem atas nama Sistem (dengan pemicunya), surat yang lahir
langsung jadi, dan persetujuan bertingkat."""
import uuid

import pytest
from fastapi import HTTPException

from services import doc_events
from test_GB_G2B_pelaku import (KSC, LAMA, _baris, _id, _isi, _kini, _pencatat_sehat, _riwayat,  # noqa: F401 — fixture
                                _tenang, sebagai)
from test_latih_s2_amandemen_po import bahan, buat_po  # noqa: F401 — `bahan` = fixture
from test_MK0_makloon_cepat import _filter_larik, _spk_jasa_murni, buat_spk, kirim, rantai  # noqa: F401 — `rantai` = fixture

pytestmark = pytest.mark.anyio


def _catatan(d):
    return [k["note"] for k in d["kejadian"]]


# ── 1. Makloon: kirim bahan, terima, catat jasa, batal, retur bahan ────────────────────────────────────────────────
def _satu_langkah(d):
    return [{"stage_code": "tenun", "process_type": "tenun", "makloon_id": d["mA"], "contract_id": d["kA"], "output_product_id": d["g"]}]


async def test_makloon_kirim_dan_terima_menyebut_pelakunya(klien, db, akun, sesi, rantai):  # noqa: F811
    admin, kepala = await akun("admin"), await akun("warehouse_admin")
    o = await buat_spk(klien, await sesi(admin), rantai, material=rantai["y"], qty=100, steps=_satu_langkah(rantai))
    await kirim(klien, await sesi(admin), rantai, o["id"], 1)
    with _filter_larik():
        r = await klien.post(f"/api/makloon-orders/{o['id']}/receive", headers=await sesi(kepala), json={
            "step_seq": 1, "actual_output_qty": o["steps"][0]["expected_output_qty"], "output_warehouse_id": rantai["wh"],
            "rolls": [{"lot": f"L-{o['id'][-5:]}", "length": o["steps"][0]["expected_output_qty"], "grade": "A"}]})
    assert r.status_code == 200, r.text
    await _tenang("makloon_orders", o["id"])
    d = await _riwayat("makloon_order", o["id"])
    assert _baris(d) == [("draft", "in_process", admin["name"]), ("in_process", "completed", kepala["name"])]
    assert not d["terputus"] and not any(k["lubang"] for k in d["kejadian"])


async def test_makloon_catat_jasa_menyebut_pelakunya(klien, db, akun, sesi):
    admin = await akun("admin")
    mko = await _spk_jasa_murni(db, uuid.uuid4().hex[:6])
    r = await klien.post(f"/api/makloon-orders/{mko}/record-service", headers=await sesi(admin), json={"step_seq": 1, "tariff": 1000})
    assert r.status_code == 200, r.text
    await _tenang("makloon_orders", mko)
    assert _baris(await _riwayat("makloon_order", mko)) == [("in_process", "completed", admin["name"])]


async def test_makloon_batal_menyebut_pelaku_dan_alasannya(klien, db, akun, sesi, rantai):  # noqa: F811
    admin = await akun("admin")
    h = await sesi(admin)
    o = await buat_spk(klien, h, rantai, material=rantai["y"], qty=100, steps=_satu_langkah(rantai))
    await kirim(klien, h, rantai, o["id"], 1)
    r = await klien.post(f"/api/makloon-orders/{o['id']}/cancel", headers=h, json={"reason": "mitra tutup"})
    assert r.status_code == 200, r.text
    r = await klien.post(f"/api/makloon-orders/{o['id']}/steps/1/return-material", headers=h, json={"reason": "bahan kembali"})
    assert r.status_code == 200, r.text
    await _tenang("makloon_orders", o["id"])
    d = await _riwayat("makloon_order", o["id"])
    assert _baris(d) == [("draft", "in_process", admin["name"]), ("in_process", "cancelled", admin["name"])]
    assert "mitra tutup" in _catatan(d)[-1]


# ── 2. Tindakan sistem atas nama Sistem, pemicunya di keterangan ───────────────────────────────────────────────────
async def _pesanan(**isi):
    return await _isi("sales_orders", id=_id("so"), created_at=LAMA, customer_id="c_uji", items=[], **isi)


async def test_pesanan_khusus_terkonfirmasi_otomatis_oleh_sistem(aplikasi, sebagai, bahan, monkeypatch):  # noqa: F811
    from services import special_order_phase2 as p2
    so = await _pesanan(number="SO-OD", status="approved", allocations=[
        {"id": _id("al"), "product_id": bahan["pid"], "warehouse_id": bahan["wid"], "quantity": 10, "qty": 10, "unit": "yard"}])
    od = await _isi("special_orders", id=_id("od"), number="OD-1", status="in_production", linked_sales_order_id=so, created_at=LAMA)
    sebagai("Hendra")
    assert (await p2.on_goods_received(od)).get("tasks") == 1
    await _tenang("sales_orders", so)
    d = await _riwayat("sales_order", so)
    assert _baris(d)[0] == ("approved", "confirmed", "Sistem")
    assert "Dikonfirmasi otomatis" in _catatan(d)[1] and "dipicu oleh Hendra" in _catatan(d)[1]


async def test_kedaluwarsa_lewat_jalankan_sekarang_oleh_sistem(klien, db, akun, sesi):
    admin = await akun("admin")
    so = await _pesanan(number="SO-EXP", status="reserved", reservation_expires_at="2026-11-01T00:00:00+00:00")
    r = await klien.post("/api/scheduler/jobs/reservation_expiry/run", headers=await sesi(admin))
    assert r.status_code == 200, r.text
    await _tenang("sales_orders", so)
    d = await _riwayat("sales_order", so)
    assert _baris(d) == [("reserved", "expired", "Sistem")] and f"dipicu oleh {admin['name']}" in _catatan(d)[-1]


async def test_tugas_terjadwal_tidak_menyebut_siapa_pun(aplikasi, sebagai):
    """Jadwal yang disetel ulang di tengah permintaan admin mewarisi konteksnya; admin itu bukan pemicu tugasnya."""
    from services import scheduler_service
    so = await _pesanan(number="SO-JDW", status="reserved", reservation_expires_at="2026-11-01T00:00:00+00:00")
    sebagai("Hendra")
    await scheduler_service.run_job("reservation_expiry")
    d = await _riwayat("sales_order", so)
    assert _baris(d) == [("reserved", "expired", "Sistem")] and "dipicu" not in _catatan(d)[-1]


async def test_barang_datang_mengisi_pesanan_pending_oleh_sistem(aplikasi, db, sebagai, bahan):  # noqa: F811
    """Pending terisi sendiri saat barang tiba: bukan petugas gudang yang memindahkan pesanannya."""
    from services.backorder_service import auto_fulfill_backorders
    from services.roll_service import rebuild_balance
    so = await _pesanan(number="SO-BO", status="waiting_stock", has_backorder=True, allocations=[], backorders=[
        {"id": _id("bo"), "product_id": bahan["pid"], "backorder_qty": 10, "qty": 10, "unit": "yard", "status": "open"}])
    await db.sales_orders.update_one({"id": so}, {"$set": {"items": [
        {"product_id": bahan["pid"], "quantity": 10, "unit": "yard", "reserved_qty": 0, "backorder_qty": 10}]}})
    await db.inventory_rolls.insert_one({"id": _id("rl"), "roll_no": _id("R"), "product_id": bahan["pid"], "owner_entity_id": KSC,
                                         "warehouse_id": bahan["wid"], "status": "available", "length_remaining": 10.0,
                                         "length_initial": 10.0, "unit": "yard", "lot": "L1", "grade": "A", "created_at": LAMA})
    await rebuild_balance(bahan["pid"], bahan["wid"], KSC)
    sebagai("Eko")
    await auto_fulfill_backorders(bahan["pid"], KSC)
    d = await _riwayat("sales_order", so)
    assert _baris(d) == [("waiting_stock", "reserved", "Sistem")] and "dipicu oleh Eko" in _catatan(d)[-1]


async def test_pesanan_khusus_siap_otomatis_menyebut_sistem(aplikasi, sebagai):
    from services.special_order_service import transition_special_order_status
    od = await _isi("special_orders", id=_id("od"), number="OD-2", status="in_production", created_at=LAMA)
    sebagai("Hendra")
    await transition_special_order_status(od, "ready", "Sistem (lulus QC)")
    d = await _riwayat("special_order", od)
    assert _baris(d) == [("in_production", "ready", "Sistem (lulus QC)")] and "ipicu oleh Hendra" in _catatan(d)[-1]


async def test_ditekan_orang_tetap_atas_nama_orangnya(aplikasi, sebagai):
    from services.special_order_service import transition_special_order_status
    od = await _isi("special_orders", id=_id("od"), number="OD-3", status="ready", created_at=LAMA)
    sebagai("Rina")
    await transition_special_order_status(od, "shipped", "rina@uji.id")
    d = await _riwayat("special_order", od)
    assert _baris(d) == [("ready", "shipped", "Rina")] and not _catatan(d)[-1]


# ── 3. Surat yang lahir langsung jadi ──────────────────────────────────────────────────────────────────────────────
async def test_kwitansi_baru_tercatat_dibuat(klien, db, akun, sesi, monkeypatch):
    fin = await akun("finance")
    h = await sesi(await akun("admin"))
    cus = await _isi("customers", id=_id("cus"), name="Toko Uji Kwitansi", status="active")
    r = await klien.post("/api/bank-accounts", headers=h, json={
        "account_type": "bank", "bank_name": "BCA", "purposes": ["penerimaan_pelanggan"], "payment_method_codes": ["transfer"],
        "name": f"BCA {cus[-5:]}", "account_number": f"74{uuid.uuid4().int % 10**8}", "holder_name": "PT Uji",
        "default_receiving_methods": ["transfer"], "entity_id": KSC})
    assert r.status_code == 200, r.text
    isi = {"customer_id": cus, "amount": 1000, "method": "transfer", "entity_id": KSC, "reference_no": _id("TRF"), "allocations": []}

    async def _gagal(*a, **k):
        raise HTTPException(status_code=409, detail="kas gagal")
    with monkeypatch.context() as m:   # kwitansi yang gagal lahir tidak meninggalkan catatan
        m.setattr("services.ar_receipt_service._post_cash_in", _gagal)
        assert (await klien.post("/api/ar-receipts", headers=await sesi(fin), json=isi)).status_code == 409
    batal = await db.ar_receipt_failures.find_one({"customer_id": cus}, {"_id": 0, "id": 1})
    assert batal and not await db.doc_events.count_documents({"doc_id": batal["id"]})
    r = await klien.post("/api/ar-receipts", headers=await sesi(fin), json=isi)
    assert r.status_code == 200, r.text
    rid = (r.json().get("receipt") or r.json())["id"]
    k = await db.doc_events.find_one({"doc_type": "ar_receipt", "doc_id": rid}, {"_id": 0})
    assert (k["event"], k["status_ke"], k["actor"]["name"]) == ("dibuat", "posted", fin["name"])
    # berhari-hari kemudian, sesudah kwitansinya disentuh proses lain
    await db.ar_receipts.update_one({"id": rid}, {"$set": {"updated_at": _kini(3600)}})
    d = await _riwayat("ar_receipt", rid)
    assert not d["terputus"] and [x["event"] for x in d["kejadian"]] == ["dibuat"] and d["kejadian"][0]["label_ke"] == "Terposting"


async def test_surat_jalan_baru_tercatat_dibuat(aplikasi, db, sebagai, monkeypatch):
    from services import shipment_service as sj

    async def _berangkat(*a, **k):
        return {"shipped": 5, "rolls": []}

    async def _selesai(*a, **k):
        return None
    monkeypatch.setattr(sj, "ship_order_rolls", _berangkat)
    monkeypatch.setattr(sj, "sesudah_kirim", _selesai)
    shp = _id("shp")
    t = {"id": _id("wt"), "flow_type": "outbound", "entity_id": KSC, "status": "staging", "order_id": "so_x", "product_id": "p",
         "warehouse_id": "w", "quantity": 5, "picked_qty": 5, "created_at": LAMA, "updated_at": LAMA, "saga_lock": {
             "action": "dispatch", "started_at": _kini(), "token": "t1", "niat": {
                 "qty": 5, "actor": "Eko", "shipment_id": shp, "shipment_no": _id("SJ"), "batch_id": "", "ship_to": {}, "waktu": _kini()}}}
    await db.wms_tasks.insert_one(dict(t))
    sebagai("Eko")
    await sj._jalankan_kirim(t)
    k = await db.doc_events.find_one({"doc_type": "shipment", "doc_id": shp}, {"_id": 0})
    assert (k["event"], k["status_ke"], k["actor"]) == ("dibuat", "dispatched", {"id": "user_eko", "name": "Eko"})
    d = await _riwayat("shipment", shp)
    assert not d["terputus"] and len(d["kejadian"]) == 1


@pytest.mark.parametrize("jenis,koleksi,status,label,pembuat", [
    ("ar_receipt", "ar_receipts", "posted", "Terposting", {"created_by": "user_x1", "created_by_name": "Sari"}),
    ("shipment", "shipments", "dispatched", "Dikirim", {"created_by": "Sari"}),
    ("input_tax_invoice", "tax_invoices_in", "recorded", "Tercatat", {"created_by": "Sari"})])
async def test_surat_lama_yang_lahir_langsung_jadi(aplikasi, jenis, koleksi, status, label, pembuat):
    i = await _isi(koleksi, id=_id("lm"), number=_id("N"), shipment_no=_id("SJ"), status=status, created_at=LAMA, **pembuat)
    d = await _riwayat(jenis, i)
    assert not d["terputus"]
    assert [(k["event"], k["label_ke"], k["actor_name"], k["at"]) for k in d["kejadian"]] == [("dibuat", label, "Sari", LAMA)]


async def test_kwitansi_lama_yang_dianulir_tetap_dikatakan_tidak_tercatat(aplikasi):
    i = await _isi("ar_receipts", id=_id("lm"), number=_id("N"), status="void", created_at=LAMA, created_by_name="Sari")
    d = await _riwayat("ar_receipt", i)
    assert d["terputus"] and d["kejadian"][0]["label_ke"] == "Terposting"


# ── 4. Persetujuan bertingkat dan tugas terima ─────────────────────────────────────────────────────────────────────
async def _po_menunggu(db, bahan):  # noqa: F811
    po = await buat_po(db, bahan)
    await db.purchase_orders.update_one({"id": po["id"]}, {"$set": {
        "status": "waiting_approval", "created_at": LAMA, "updated_at": LAMA, "required_approval_role": "manager",
        "approval_level_current": 1, "approval_chain": [
            {"level": 1, "label": "Manajer", "required_role": "manager", "status": "pending"},
            {"level": 2, "label": "Direksi", "required_role": "admin", "status": "pending"}]}})
    return po


async def test_persetujuan_po_tingkat_satu_masuk_riwayat(klien, db, akun, sesi, bahan):  # noqa: F811
    satu, dua = await akun("manager"), await akun("admin")
    po = await _po_menunggu(db, bahan)
    for orang in (satu, dua):
        r = await klien.post(f"/api/purchase-orders/{po['id']}/approve", headers=await sesi(orang), json={})
        assert r.status_code == 200, r.text
    d = await _riwayat("purchase_order", po["id"])
    assert [(k["event"], k["actor_name"]) for k in d["kejadian"]] == [
        ("dibuat", bahan["pembuat"]["name"]), ("disetujui_tingkat", satu["name"]), ("status", dua["name"])]
    k = d["kejadian"][1]
    assert k["event_label"] == "Disetujui satu tingkat" and k["note"] == "Tingkat 1 (Manajer). Berikutnya Direksi"
    assert not d["terputus"] and not any(x["lubang"] for x in d["kejadian"])
    t = await db.wms_tasks.find_one({"po_id": po["id"]}, {"_id": 0})
    r = await _riwayat("grn", t["id"])
    assert [(k["event"], k["status_ke"], k["actor_name"]) for k in r["kejadian"]] == [("dibuat", "waiting_goods", dua["name"])]


async def test_kejadian_dibuat_hanya_satu_walau_diulang(aplikasi, db):
    """Pekerjaan terhenti yang diteruskan mencatat lagi surat yang sama."""
    dok = {"id": _id("shp"), "shipment_no": "SJ-9", "status": "dispatched", "created_at": LAMA, "entity_id": KSC}
    for _ in range(2):
        await doc_events.catat_dibuat("shipments", dok, "Eko")
    baris = await db.doc_events.find({"doc_id": dok["id"]}, {"_id": 0}).to_list(5)
    assert [(b["at"], b["actor"]["name"]) for b in baris] == [(LAMA, "Eko")]
