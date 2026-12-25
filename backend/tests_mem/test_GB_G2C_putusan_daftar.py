"""G2-C putaran 2 (SKM-15) — putusan yang tersimpan di dalam dokumen (daftar persetujuan, klaim, permintaan izin) dan tulisan lama yang
belum bersyarat: yang pertama menang, yang kedua mendapat penjelasan dan tidak menimpa apa pun.

"Orang lain lebih dulu" ditiru `sela`: tepat sebelum tulisan pertama ke dokumen itu, isinya diubah orang lain. Dua permintaan yang
sungguh bersamaan dibuktikan di MongoDB asli (laporan G2-C)."""
import pytest
from fastapi import HTTPException

from core_utils import now_iso
from pembantu import AKTOR_UJI

pytestmark = pytest.mark.anyio
E = "ent_ksc"
AKTOR = {**AKTOR_UJI, "role": "admin"}
TULIS = ("update_one", "find_one_and_update", "replace_one", "find_one_and_replace")


@pytest.fixture
def sela(monkeypatch, db):
    """`sela(koleksi, id, {"$set": …})` — tulisan pertama ke dokumen itu didahului ubahan orang lain, tepat satu kali."""
    kelas = type(db.users)
    asli = {n: getattr(kelas, n) for n in TULIS}

    def pasang(koleksi, i, ubah):
        sudah = []

        def bungkus(nama):
            async def tulis(diri, saring, *a, **k):
                if diri.name == koleksi and saring.get("id") == i and not sudah:
                    sudah.append(nama)
                    await asli["update_one"](diri, {"id": i}, ubah)
                return await asli[nama](diri, saring, *a, **k)
            return tulis
        for n in TULIS:
            monkeypatch.setattr(kelas, n, bungkus(n))
        return sudah
    return pasang


def _dok(i, **k):
    return {"id": i, "entity_id": E, "number": i, "created_at": now_iso(), "updated_at": now_iso(), **k}


def _entri(i, jenis="nilai", status="pending", **k):
    return {"id": i, "type": jenis, "status": status, "reason": "uji", "amount": 1000.0, "requested_by": "Orang Lain",
            "requested_by_id": "usr_lain", "decided_by": None, "evidence": [], **k}


async def _pesanan(db, i, *entri, **k):
    await db.sales_orders.insert_one(_dok(i, **{
        "so_number": i, "status": "waiting_approval", "customer_id": "", "customer_name": "Uji", "items": [], "allocations": [],
        "payments": [], "timeline": [], "grand_total": 1000.0, "created_by": "Orang Lain", "created_by_id": "usr_lain",
        "pending_approvals": list(entri), **k}))
    return i


async def _so(db, i):
    d = await db.sales_orders.find_one({"id": i}, {"_id": 0})
    assert "saga_lock" not in d, "kunci pesanan tertinggal"
    return d


def _pesan(r):
    d = r.json()["detail"]
    return d["message"] if isinstance(d, dict) else d


# ── P1: "Setujui pesanan" lawan putusan lain ─────────────────────────────────────────────────────────────────────────
async def test_P1_setujui_pesanan_tidak_menimpa_penolakan(klien, db, kepala_admin, sela):
    i = await _pesanan(db, "so_p1_tolak", _entri("a1"))
    sudah = sela("sales_orders", i, {"$set": {"pending_approvals.0.status": "rejected", "pending_approvals.0.decided_by": "Manajer"}})
    r = await klien.post(f"/api/sales-orders/{i}/approve", json={}, headers=kepala_admin)
    assert sudah and r.status_code == 409 and "Muat ulang" in _pesan(r), r.text
    d = await _so(db, i)
    assert d["status"] == "waiting_approval" and d["pending_approvals"][0]["status"] == "rejected"
    assert d["pending_approvals"][0]["decided_by"] == "Manajer"
    assert not await db.audit_logs.count_documents({"entity_id": i, "action": "order_approved"})
    # Sesudah dimuat ulang pun tidak naik: ada permintaan yang ditolak.
    r = await klien.post(f"/api/sales-orders/{i}/approve", json={}, headers=kepala_admin)
    assert r.status_code == 409 and "DITOLAK" in _pesan(r)


async def test_P1_T11_setujui_dua_kali_tetap_200(klien, db, kepala_admin):
    i = await _pesanan(db, "so_p1_dua", _entri("a1"))
    for _ in range(2):
        r = await klien.post(f"/api/sales-orders/{i}/approve", json={}, headers=kepala_admin)
        assert r.status_code == 200 and r.json()["status"] == "approved", r.text
    assert (await _so(db, i))["pending_approvals"][0]["status"] == "approved"
    assert await db.audit_logs.count_documents({"entity_id": i, "action": "order_approved"}) == 1


async def test_P1_menunggu_kunci_pesanan(klien, db, kepala_admin, monkeypatch):
    """Urutan kunci `kunci_pesanan` dulu, baru klaim: pesanan yang sedang dikerjakan orang lain tidak ikut disentuh."""
    from services import kunci_pesanan as kp
    monkeypatch.setattr(kp, "TUNGGU", 0.2)
    i = await _pesanan(db, "so_p1_kunci", _entri("a1"))
    async with kp.kunci_pesanan(i, "koreksi harga"):
        d = await db.order_work_locks.find_one({"id": i}) or await db.order_work_locks.find_one({"_id": i})
        assert d
    assert (await klien.post(f"/api/sales-orders/{i}/approve", json={}, headers=kepala_admin)).status_code == 200


async def test_daftar_persetujuan_hanya_ditulis_pemegang_kunci(db, aplikasi):
    from routers.so_approvals import _persist_pending
    from services import atomic_claim
    i = await _pesanan(db, "so_pegang", _entri("a1"))
    with pytest.raises(HTTPException) as e:
        await _persist_pending(i, [_entri("a1", status="approved")], "bukan_token")
    assert e.value.status_code == 409 and (await _so(db, i))["pending_approvals"][0]["status"] == "pending"
    token = (await atomic_claim.claim("sales_orders", i, "uji"))["saga_lock"]["token"]
    assert (await _persist_pending(i, [_entri("a1", status="approved")], token))["pending_approvals"][0]["status"] == "approved"


async def test_bukti_persetujuan_tidak_menghapus_putusan(klien, db, kepala_admin, sela, monkeypatch):
    from services import storage_service
    async def simpan(path, data, *_a, **_k):
        return {"path": path, "size": len(data)}
    monkeypatch.setattr(storage_service, "put_object", simpan)
    i = await _pesanan(db, "so_bukti", _entri("a1"))
    sudah = sela("sales_orders", i, {"$set": {"pending_approvals.0.status": "approved"}})
    png = b"\x89PNG\r\n\x1a\n" + b"0" * 64
    r = await klien.post(f"/api/sales-orders/{i}/approvals/a1/evidence", headers=kepala_admin,
                         files={"file": ("bukti.png", png, "image/png")})
    assert sudah and r.status_code == 200, r.text
    e = (await _so(db, i))["pending_approvals"][0]
    assert e["status"] == "approved" and len(e["evidence"]) == 1


async def test_lanjut_harga_normal_kalah_dari_putusan_lain(db, aplikasi, sela):
    from services import so_release_service
    i = await _pesanan(db, "so_normal", _entri("a1", "special_price", "rejected"))
    sela("sales_orders", i, {"$push": {"pending_approvals": _entri("a2", "special_price")}})
    with pytest.raises(HTTPException) as e:
        await so_release_service.continue_normal_price(i, "a1", AKTOR)
    assert e.value.status_code == 409
    d = await _so(db, i)
    assert d["status"] == "waiting_approval" and [p["status"] for p in d["pending_approvals"]] == ["rejected", "pending"]
    i = await _pesanan(db, "so_normal2", _entri("a1", "special_price", "rejected"))   # sendirian: berhasil, kuncinya dilepas
    await so_release_service.continue_normal_price(i, "a1", AKTOR)
    assert (await _so(db, i))["status"] == "approved"


async def test_pembatalan_tidak_menimpa_putusan_yang_baru_masuk(db, aplikasi, sela):
    from services.sales_order_helpers import so_transition
    i = await _pesanan(db, "so_batal", _entri("a1"))
    sela("sales_orders", i, {"$set": {"pending_approvals.0.status": "approved"}})
    with pytest.raises(HTTPException) as e:
        await so_transition(i, ["waiting_approval"], "cancelled", "Uji", "order_cancelled", {"reason": "uji"})
    assert e.value.status_code == 409
    d = await _so(db, i)
    assert d["status"] == "waiting_approval" and d["pending_approvals"][0]["status"] == "approved"
    await so_transition(i, ["waiting_approval"], "cancelled", "Uji", "order_cancelled", {"reason": "uji"})
    assert (await _so(db, i))["status"] == "cancelled"


async def test_masih_seperti(aplikasi, db):
    from services.so_approvals import masih_seperti
    i = await _pesanan(db, "so_seperti", _entri("a1"), _entri("a2", "credit", "approved"))
    d = await _so(db, i)
    async def cocok():
        return await db.sales_orders.count_documents({"id": i, **masih_seperti(d)})
    assert await cocok() == 1
    await db.sales_orders.update_one({"id": i}, {"$push": {"pending_approvals": _entri("a3")}})
    assert await cocok() == 0, "entri baru harus terlihat"
    await db.sales_orders.update_one({"id": i}, {"$set": {"pending_approvals": [_entri("a1", status="rejected"), d["pending_approvals"][1]]}})
    assert await cocok() == 0, "entri yang diputus harus terlihat"
    assert masih_seperti({}) == {}


# ── Bayar sample & setor pajak: satu peristiwa, satu catatan ─────────────────────────────────────────────────────────
async def test_bayar_sample_satu_catatan_dan_tidak_menimpa(klien, db, kepala_admin, sela):
    isi = dict(is_sample=True, order_type="sample", sample_billing="paid", sample_payment_status="pending")
    i = await _pesanan(db, "so_sample", _entri("a1", "pembayaran_sampel"), **isi)
    r = await klien.post(f"/api/sample-orders/{i}/approve-payment", json={"note": "lunas"}, headers=kepala_admin)
    assert r.status_code == 200 and r.json()["status"] == "approved", r.text
    catatan = await db.audit_logs.find({"entity_id": i, "action": "sample_payment_approved"}).to_list(5)
    assert len(catatan) == 1 and "lunas" in str(catatan[0])
    assert (await _so(db, i))["pending_approvals"][0]["status"] == "approved"
    # F-15 — tagihan berubah sesudah dipotong: disetujui ulang tanpa mengubah tahap pesanan.
    await db.sales_orders.update_one({"id": i}, {"$set": {"status": "confirmed", "sample_payment_status": "reapproval_required", "grand_total": 1500.0}})
    r = await klien.post(f"/api/sample-orders/{i}/approve-payment", json={"note": "lunas lagi"}, headers=kepala_admin)
    assert r.status_code == 200 and (r.json()["status"], r.json()["sample_payment_approved_amount"]) == ("confirmed", 1500.0), r.text
    i = await _pesanan(db, "so_sample2", _entri("a1", "pembayaran_sampel"), **isi)
    sela("sales_orders", i, {"$set": {"pending_approvals.0.status": "rejected"}})
    r = await klien.post(f"/api/sample-orders/{i}/approve-payment", json={"note": "lunas"}, headers=kepala_admin)
    assert r.status_code == 409 and (await _so(db, i))["pending_approvals"][0]["status"] == "rejected"


async def test_setor_pajak_satu_catatan(db, aplikasi, monkeypatch):
    from services import cash_ledger, tax_remittance_service as trs
    await db.tax_remittances.insert_one(_dok("stp_audit", status="memposting", jenis="ppn", masa="2026-10", nominal=1000.0,
                                             posted_by="Uji", account_id="x", contra_account_code="2-1200", cash_txn_id="kas_audit"))
    await db.cash_transactions.insert_one(_dok("kas_audit", gl_status="posted", ref_type="tax_remittance", ref_id="stp_audit"))
    async def kas(*_a, **_k):
        return await db.cash_transactions.find_one({"id": "kas_audit"}, {"_id": 0})
    for nama in ("create_cash", "ensure_posted"):
        monkeypatch.setattr(cash_ledger, nama, kas)
    for _ in range(2):
        assert (await trs.selesaikan_posting("stp_audit"))["status"] == "diposting"
    assert await db.audit_logs.count_documents({"entity_id": "stp_audit", "action": "tax_remittance_posted"}) == 1


# ── Klaim makloon & desain ───────────────────────────────────────────────────────────────────────────────────────────
async def _makloon(db, i, klaim):
    await db.vendor_bills.insert_one(_dok(f"bill_{i}", status="posted", grand_total=500_000.0, net_amount=500_000.0, amount_paid=0.0))
    await db.makloon_orders.insert_one(_dok(i, mko_number=i, status="partially_received", timeline=[], steps=[{
        "seq": 1, "status": "received", "makloon_id": "mk", "service_bill_id": f"bill_{i}", "input_qty": 100, "expected_output_qty": 95,
        "actual_output_qty": 90, "output_unit": "yard", "claim": {"history": [], "reason": "kurang", "action": "potong_bon",
                                                                  "amount": 100_000.0, "status": "pending_approval", **klaim}}]))
    return i


@pytest.mark.parametrize("aksi", ["approve", "reject"])
async def test_klaim_makloon_hanya_diputus_sekali(klien, db, kepala_admin, sela, aksi):
    i = await _makloon(db, f"mko_{aksi}", {})
    jurnal = await db.journal_entries.count_documents({})
    sela("makloon_orders", i, {"$set": {"steps.0.claim.status": "approved", "steps.0.claim.approved_by": "Orang Lain"}})
    r = await klien.post(f"/api/makloon-orders/{i}/claim/{aksi}", json={"step_seq": 1, "note": "uji", "reason": "uji putusan"},
                         headers=kepala_admin)
    assert r.status_code == 409 and "makloon" in _pesan(r).lower(), r.text
    o = await db.makloon_orders.find_one({"id": i}, {"_id": 0})
    assert o["steps"][0]["claim"]["status"] == "approved" and o["steps"][0]["claim"]["approved_by"] == "Orang Lain" and "saga_lock" not in o
    assert (await db.vendor_bills.find_one({"id": f"bill_{i}"}))["grand_total"] == 500_000.0
    assert await db.journal_entries.count_documents({}) == jurnal


async def test_klaim_makloon_dilepas_sesudah_disimpan_atau_gagal(db, aplikasi, monkeypatch):
    from services import makloon_claim_service as mcs
    i = await _makloon(db, "mko_lepas", {})
    await mcs.reject_claim(i, 1, reason="bukti kurang", actor="Uji")
    o = await db.makloon_orders.find_one({"id": i}, {"_id": 0})
    assert "saga_lock" not in o and o["steps"][0]["claim"]["status"] == "open"
    def gagal(_o):
        raise RuntimeError("uji")
    monkeypatch.setattr(mcs, "summarize", gagal)
    with pytest.raises(RuntimeError):
        await mcs.propose_claim(i, 1, action="tagih_ganti", amount=1000, reason="kurang lagi")
    o = await db.makloon_orders.find_one({"id": i}, {"_id": 0})
    assert "saga_lock" not in o and o["steps"][0]["claim"]["status"] == "open"


async def test_klaim_desain_diputus_dan_diajukan_sekali(db, aplikasi, sela):
    from services import design_ownership_service as dos
    await db.customers.insert_many([_dok("cust_a", name="Toko A"), _dok("cust_b", name="Toko B")])
    klaim = {"id": "k1", "customer_id": "cust_a", "status": "pending", "by_id": "usr_lain", "by": "Lain"}
    await db.design_gallery.insert_one(_dok("ds1", code="DS1", title="Uji", ownership="white", claims=[klaim]))
    sela("design_gallery", "ds1", {"$set": {"claims.0.status": "rejected"}})
    with pytest.raises(dos.OwnershipError, match="baru saja diputus"):
        await dos.decide_claim("ds1", "k1", True, AKTOR)
    d = await db.design_gallery.find_one({"id": "ds1"})
    assert d["claims"][0]["status"] == "rejected" and d["ownership"] == "white"
    await db.design_gallery.insert_one(_dok("ds2", code="DS2", title="Uji", ownership="white", claims=[]))
    sela("design_gallery", "ds2", {"$push": {"claims": klaim}})
    with pytest.raises(dos.OwnershipError, match="baru saja"):
        await dos.claim("ds2", "cust_b", AKTOR, "motif langganan")
    assert len((await db.design_gallery.find_one({"id": "ds2"}))["claims"]) == 1


# ── Tulisan lama yang kini bersyarat ─────────────────────────────────────────────────────────────────────────────────
async def test_izin_warna_diajukan_sekali(db, aplikasi, sela):
    from services import color_lock_service as cls
    await db.customers.insert_one(_dok("cust_t", name="Tujuan"))
    await db.color_library.insert_one(_dok("w1", code="W1", name="Merah", exclusive_customer_id="pemilik", use_requests=[]))
    sela("color_library", "w1", {"$push": {"use_requests": {"id": "r0", "target_customer_id": "cust_t", "status": "pending"}}})
    notif = await db.notifications.count_documents({})
    with pytest.raises(cls.ColorLockError, match="baru saja diajukan"):
        await cls.create_request("w1", {"target_customer_id": "cust_t", "reason": "pesanan besar"}, AKTOR, E)
    assert len((await db.color_library.find_one({"id": "w1"}))["use_requests"]) == 1
    assert await db.notifications.count_documents({}) == notif
    await cls.create_request("w1", {"target_customer_id": "", "reason": "produk umum"}, AKTOR, E)   # tujuan lain tetap boleh
    assert len((await db.color_library.find_one({"id": "w1"}))["use_requests"]) == 2


async def test_status_lot_dari_yang_dibaca(db, aplikasi, sela):
    from services import lot_service as ls
    for i in ("lot1", "lot2"):
        await db.inventory_lots.insert_one(_dok(i, lot_number=i, lot_status="available", status_history=[]))
    sela("inventory_lots", "lot1", {"$set": {"lot_status": "hold"}})
    with pytest.raises(HTTPException) as e:
        await ls.set_status("lot1", "rework", "uji", "Uji")
    assert e.value.status_code == 409 and (await db.inventory_lots.find_one({"id": "lot1"}))["lot_status"] == "hold"
    sela("inventory_lots", "lot2", {"$set": {"lot_status": "hold"}})
    with pytest.raises(HTTPException):   # layar masih menampilkan status lama
        await ls.set_status("lot1", "rework", "uji", "Uji", dari="available")
    d = await ls.set_status("lot2", "rework", "uji", "Uji", ulang=2)   # langkah akhir rework: dicatat atas keadaan terbaru
    assert d["lot_status"] == "rework" and d["status_history"][-1]["status_before"] == "hold"


async def test_jadwal_unggahan_digeser_dari_yang_terlihat(klien, db, kepala_admin, sela):
    post = dict(title="Uji", caption="isi", status="scheduled", platforms=["instagram"], content_type="foto", publish_at="2027-01-05T09:00", history=[])
    await db.mkt_posts.insert_many([_dok("p1", **post), _dok("p2", **post)])
    r = await klien.post("/api/marketing/posts/p1/reschedule", json={"publish_at": "2027-01-06T09:00"}, headers=kepala_admin)
    assert r.status_code == 200, r.text
    d = await db.mkt_posts.find_one({"id": "p1"})
    assert d["publish_at"] == "2027-01-06T09:00" and len(d["history"]) == 1 and "jadwal digeser" in d["history"][0]["note"]
    sela("mkt_posts", "p2", {"$set": {"publish_at": "2027-02-01T10:00"}})
    r = await klien.post("/api/marketing/posts/p2/reschedule", json={"publish_at": "2027-01-06T09:00"}, headers=kepala_admin)
    d = await db.mkt_posts.find_one({"id": "p2"})
    assert r.status_code == 409 and d["publish_at"] == "2027-02-01T10:00" and not d["history"], r.text
    r = await klien.post("/api/marketing/posts/p2/reschedule", headers=kepala_admin,
                         json={"publish_at": "2027-01-06T09:00", "dari": "2027-01-05T09:00"})   # layar masih menampilkan jadwal lama
    assert r.status_code == 409 and "2027-02-01 10:00" in _pesan(r), r.text


async def test_unggahan_yang_sudah_tayang_tidak_berubah_isi(klien, db, kepala_admin, sela):
    await db.mkt_posts.insert_one(_dok("p3", title="Uji", caption="lama", status="scheduled", platforms=["instagram"], content_type="foto",
                                       publish_at="2027-01-05T09:00", history=[]))
    sela("mkt_posts", "p3", {"$set": {"status": "published"}})
    r = await klien.patch("/api/marketing/posts/p3", json={"title": "Uji", "caption": "baru"}, headers=kepala_admin)
    d = await db.mkt_posts.find_one({"id": "p3"})
    assert r.status_code == 409 and (d["status"], d["caption"]) == ("published", "lama"), r.text


async def test_tagihan_antar_pt_ditahan_selama_anulir_gaji(db, aplikasi):
    from services import interco_charge_service as ics
    run = {"id": "run_tahan"}
    dasar = dict(source={"run_id": "run_tahan"}, status="open", settle_status="none", outstanding=10.0, settlements=[])
    await db.interco_charges.insert_many([_dok("ic1", to_entity_id="ent_a", **dasar),
                                         _dok("ic2", to_entity_id="ent_b", **{**dasar, "settle_status": "settling"})])
    with pytest.raises(ics.ChargeError):
        await ics.tahan_void(run)
    assert [c["settle_status"] async for c in db.interco_charges.find({"source.run_id": "run_tahan"}).sort("id", 1)] == ["none", "settling"]
    await db.interco_charges.update_one({"id": "ic2"}, {"$set": {"settle_status": "none"}})
    await ics.tahan_void(run)
    await ics.tahan_void(run)   # diteruskan sesudah terhenti: aman diulang
    assert await db.interco_charges.count_documents({"source.run_id": "run_tahan", "settle_status": "void"}) == 2
    await ics.tahan_void(run, False)
    assert await db.interco_charges.count_documents({"source.run_id": "run_tahan", "settle_status": "none"}) == 2


async def test_pesanan_khusus_tingkat_terakhir_satu_tulisan(db, aplikasi, sela):
    from services.special_order_service import approve_special_order
    await db.special_orders.insert_many([_dok(i, status="pending_approval", approval_level_current=2, approval_chain=[{"level": 1}])
                                         for i in ("od1", "od2")])
    ikut = {"approval_chain": [{"level": 1}, {"level": 2}], "approval_level_current": 0, "approval_status": "approved"}
    d = await approve_special_order("od1", "uji@uji.id", ikut=ikut, jenjang=2)
    assert d["status"] == "confirmed" and d["approval_status"] == "approved" and len(d["approval_chain"]) == 2
    sela("special_orders", "od2", {"$set": {"approval_level_current": 3}})
    with pytest.raises(HTTPException) as e:
        await approve_special_order("od2", "uji@uji.id", ikut=ikut, jenjang=2)
    d = await db.special_orders.find_one({"id": "od2"})
    assert e.value.status_code == 409 and (d["status"], d["approval_level_current"], len(d["approval_chain"])) == ("pending_approval", 3, 1)


# ── Butir kecil peninjau ─────────────────────────────────────────────────────────────────────────────────────────────
async def test_sample_batal_tidak_dibatalkan_lagi(klien, db, kepala_admin):
    await db.md_samples.insert_one(_dok("smp_batal", status="sent", rounds=[], participants=[], sample_types=["labdip"], timeline=[]))
    r = await klien.post("/api/rnd/samples/smp_batal/cancel", json={"reason": "alasan pertama"}, headers=kepala_admin)
    assert r.status_code == 200, r.text
    r = await klien.post("/api/rnd/samples/smp_batal/cancel", json={"reason": "alasan kedua"}, headers=kepala_admin)
    assert r.status_code == 409 and "alasan pertama" in _pesan(r)
    d = await db.md_samples.find_one({"id": "smp_batal"})
    assert d["cancel_reason"] == "alasan pertama" and len([t for t in d["timeline"] if t.get("event") == "cancelled"]) == 1


async def test_hitung_ulang_sample_tidak_menghidupkan_yang_batal(db, aplikasi, sela):
    from services import rnd_sample_service as smp
    ronde = {"id": "r1", "supplier_id": "s1", "type_code": "labdip", "round_no": 1, "status": "submitted", "cost": 5}
    await db.md_samples.insert_one(_dok("smp_hitung", status="sent", rounds=[ronde], participants=[{"supplier_id": "s1"}],
                                        sample_types=["labdip"], timeline=[]))
    sela("md_samples", "smp_hitung", {"$set": {"status": "cancelled", "updated_at": "2099-01-01T00:00:00+00:00"}})
    await smp._recalc("smp_hitung")
    d = await db.md_samples.find_one({"id": "smp_hitung"})
    assert d["status"] == "cancelled" and d["cost_total"] == 5 and d["participants"][0]["rounds"] == 1


async def test_status_kontrak_diputus_dari_yang_terlihat(klien, db, kepala_admin, sela):
    k = dict(contract_number="KTR-1", contract_type="purchase", status="active", partner_id="s1", partner_name="Pemasok", notes="",
             tariff_basis="kg", tariff_qty_source="output", tariff_rate=1000.0, product_id="", aux_fees=[])
    await db.supplier_contracts.insert_many([_dok("ktr1", **k), _dok("ktr2", **k)])

    async def putus(i, **isi):
        return await klien.post(f"/api/supplier-contracts/{i}/status", json=isi, headers=kepala_admin)
    assert (await putus("ktr1", status="terminated", reason="harga naik", dari="active")).status_code == 200
    r = await putus("ktr1", status="terminated", reason="alasan lain", dari="active")       # putusan kedua, layar lama
    assert r.status_code == 409 and "dihentikan" in _pesan(r)
    assert (await putus("ktr1", status="terminated", reason="alasan lain")).status_code == 409
    d = await db.supplier_contracts.find_one({"id": "ktr1"})
    assert (d["status"], d["status_reason"]) == ("terminated", "harga naik")
    assert (await putus("ktr1", status="expired", reason="x", dari="active")).status_code == 409   # putusan berlawanan yang rapat
    assert (await putus("ktr1", status="active", reason="dipakai lagi", dari="terminated")).status_code == 200
    # Mengubah isi kontrak (dokumen ditulis utuh) tidak menghidupkan kontrak yang sementara itu dihentikan.
    sela("supplier_contracts", "ktr2", {"$set": {"status": "terminated"}})
    r = await klien.patch("/api/supplier-contracts/ktr2", json={"notes": "baru"}, headers=kepala_admin)
    d = await db.supplier_contracts.find_one({"id": "ktr2"})
    assert r.status_code == 409 and (d["status"], d["notes"]) == ("terminated", ""), r.text


async def test_denda_lama_tanpa_kolom_terbayar_bisa_dibayar(klien, db, kepala_admin):
    await db.bank_accounts.insert_one(_dok("ba_denda", name="BCA", account_type="bank", cash_type="bank", bank_name="BCA", is_active=True,
                                           status="active", opening_balance=0))
    await db.penalties.insert_one(_dok("den_lama", status="issued", amount=10_000.0, payments=[], customer_id="c1"))
    r = await klien.post("/api/penalties/den_lama/pay", headers=kepala_admin,
                         json={"amount": 10_000, "method": "transfer", "account_id": "ba_denda"})
    assert r.status_code == 200, r.text
    d = await db.penalties.find_one({"id": "den_lama"})
    assert d["status"] == "paid" and d["paid_amount"] == 10_000 and [p["status"] for p in d["payments"]] == ["done"]


async def test_status_asing_lama_yang_ikut_dikirim_tidak_menolak_simpan(klien, db, kepala_admin):
    await db.incentive_rates.insert_one(_dok("tarif_lama", entity_id=E, category="Katun", rate_key="kat:x", per_unit_amount=100.0,
                                             status="arsip_lama"))
    r = await klien.patch("/api/incentive-rates/tarif_lama", headers=kepala_admin, json={"data": {"per_unit_amount": 150, "status": "arsip_lama"}})
    assert r.status_code == 200, r.text
    d = await db.incentive_rates.find_one({"id": "tarif_lama"})
    assert (d["per_unit_amount"], d["status"]) == (150, "arsip_lama")
    r = await klien.patch("/api/incentive-rates/tarif_lama", headers=kepala_admin, json={"data": {"status": "asing_baru"}})
    assert r.status_code == 400
    from services.product_template_service import update_template
    await db.product_templates.insert_one(_dok("tpl_lama", name="Induk", sku_prefix="ZZ", fabric_type="woven", stage="finished", base_unit="meter",
                                               gramasi=150, lebar=1.5, status="arsip_lama", axes=[]))
    await db.products.insert_one(_dok("prd_lama", template_id="tpl_lama", sku="ZZ-1", name="Varian", status="active"))
    d = await update_template("tpl_lama", {"description": "baru", "status": "arsip_lama"})
    assert (d["description"], d["status"]) == ("baru", "arsip_lama")
    with pytest.raises(ValueError):
        await update_template("tpl_lama", {"status": "archived"})
