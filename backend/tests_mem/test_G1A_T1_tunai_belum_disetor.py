"""G1-A T1 — 10-CC-01 / keputusan M3 ("Kamis"): tunai yang masih di tangan sales (titipan PM-T4 yang belum disetor)
tidak membuka tahan bayar CBD/DP; tahan dibuka saat setorannya diterima kasir/Finance.

Rencana `docs/superpowers/plans/2026-11-29-g1-a-uang-cepat.md` Task 1. Sumber `docs/audit/permintaan-pemilik-2026-11-29/
10_gap_penjualan_piutang.md` CC-01.

Persiapan (ALUR lewat API kecuali disebut FIXTURE):
  * rekening `ent_ksc`: **A** transfer (instruksi bayar pesanan) dan **K** kas kecil — `POST /api/bank-accounts`;
  * pelanggan, produk Rp 10.000/m, gudang, roll 100 m per pesanan = FIXTURE;
  * `pembayaran.sales_terima_tunai = titipan` untuk `ent_ksc` (`PUT /api/config/values`);
  * pesanan CBD 100 m dibuat Admin lewat API (tanpa PPN), sales pemilik ditulis langsung (FIXTURE), lalu "Periksa & lepas"
    → `approved` + `pay_hold` + `release.requested`;
  * akun `sales` (tanpa `cash.create`) satu per uji; akun `finance` (penerima setoran, `cash_holding.approve`).

Hitung tangan:
  100 m × Rp 10.000 = Rp 1.000.000 · CBD (DP 100 %) → wajib 1.000.000.
  U1/U2: sales mencatat tunai 1.000.000 → kwitansi + titipan TTP 1.000.000 `dipegang`; `paid_total` 1.000.000
         (piutang turun), tetapi tunai belum disetor 1.000.000 → dibayar menurut gerbang = 1.000.000 − 1.000.000 = 0
         → kurang 1.000.000 → tetap tertahan.
  U4:    setor 1.000.000 → ditolak → tetap tertahan; setor lagi 1.000.000 → diterima ke K → titipan `disetor` → dibayar
         1.000.000 → tahan dibuka → "Periksa & lepas" sudah ditekan → `confirmed`.
  U6:    `sisa_wajib_sebelum_gudang` = wajib − tercatat = 1.000.000 − 1.000.000 = 0 → None (pelanggan tidak ditagih lagi).
"""
from __future__ import annotations

import itertools
import uuid
from datetime import datetime, timedelta, timezone

import pytest

from core_utils import now_iso

pytestmark = pytest.mark.anyio

KSC = "ent_ksc"
TANPA_PPN = {"tax_override": "non_ppn", "tax_override_reason": "uji G1A tanpa PPN"}
K_MODE = "pembayaran.sales_terima_tunai"
K_DASAR = "finance.tahan_kirim_dasar_bayar"
K_DIHITUNG = "finance.tunai_belum_disetor_dihitung"
_n = itertools.count(1)


def _id(awal: str) -> str:
    return f"{awal}_g1a1_{uuid.uuid4().hex[:8]}"


async def _rekening(klien, h, **isi) -> str:
    body = {"account_type": "bank", "bank_name": "BCA", "purposes": ["penerimaan_pelanggan"],
            "payment_method_codes": ["transfer"], "default_receiving_methods": ["transfer"],
            "holder_name": "PT Kain Suka Cita", "entity_id": KSC, **isi}
    r = await klien.post("/api/bank-accounts", headers=h, json=body)
    assert r.status_code == 200, r.text
    return r.json()["id"]


async def _setel(klien, h, key, value, ent=KSC):
    r = await klien.put("/api/config/values", headers=h, json={"items": [{
        "key": key, "value": value, "scope_type": "entity", "scope_id": ent, "reason": "uji G1A T1"}]})
    assert r.status_code == 200, r.text


@pytest.fixture(scope="module")
async def siap(klien, db, kepala_admin, akun, sesi):
    A = await _rekening(klien, kepala_admin, name="BCA Penerimaan G1A", account_number="111-222-3331",
                        show_on_documents=True)
    K = await _rekening(klien, kepala_admin, name="Kas Kecil G1A", account_type="cash", bank_name="",
                        payment_method_codes=["cash"], default_receiving_methods=["cash"])
    cus, adr, prd = _id("cus"), _id("adr"), _id("prd")
    await db.customers.insert_one({"id": cus, "name": "Toko G1A", "entity_id": KSC, "status": "active",
                                   "addresses": [{"id": adr, "label": "Utama", "city": "Bandung",
                                                  "address": "Jl. Uji 1", "recipient_name": "Bu Uji",
                                                  "phone": "081200000101"}]})
    await db.products.insert_one({"id": prd, "sku": "G1A-KAIN", "name": "Kain G1A", "price": 10000,
                                  "base_unit": "meter", "status": "active", "lifecycle": "produksi", "category": "uji"})
    await db.warehouses.insert_one({"id": "wh_g1a1", "name": "Gudang G1A", "entity_id": KSC, "city": "Bandung"})
    await _setel(klien, kepala_admin, K_MODE, "titipan")
    fin = await akun("finance")
    return {"h": kepala_admin, "A": A, "K": K, "cus": cus, "adr": adr, "prd": prd, "fin": fin,
            "h_fin": await sesi(fin)}


async def _so(db, oid: str) -> dict:
    return await db.sales_orders.find_one({"id": oid}, {"_id": 0})


async def _pesan(klien, db, siap, sales: dict, term: str = "CBD") -> dict:
    await db.inventory_rolls.insert_one({
        "id": _id("roll"), "roll_no": f"R-G1A-{next(_n)}", "product_id": siap["prd"], "owner_entity_id": KSC,
        "warehouse_id": "wh_g1a1", "status": "available", "active_movement": None, "length_remaining": 100.0,
        "lot": "L-G1A", "created_at": now_iso()})
    body = {"customer_id": siap["cus"], "shipping_address_id": siap["adr"], "entity_id": KSC,
            "payment_term_code": term, "payment_method_code": "transfer", "receiving_account_id": siap["A"],
            "items": [{"product_id": siap["prd"], "quantity": 100, "unit": "meter"}], **TANPA_PPN}
    r = await klien.post("/api/sales-orders", headers=siap["h"], json=body)
    assert r.status_code == 200, r.text
    so = r.json()
    assert so["grand_total"] == 1_000_000, so["grand_total"]
    await db.sales_orders.update_one({"id": so["id"]}, {"$set": {"sales_id": sales["id"]}})   # FIXTURE
    r = await klien.post(f"/api/sales-orders/{so['id']}/review-release", headers=siap["h"], json={"note": "uji"})
    assert r.status_code == 200, r.text
    cur = await _so(db, so["id"])
    assert cur["status"] == "approved" and cur["pay_hold"], cur.get("status")
    return cur


async def _sales(akun, sesi):
    u = await akun("sales")
    return u, await sesi(u)


async def _tunai(klien, siap, h, oid: str, nominal: float = 1_000_000):
    """ALUR: sales mencatat tunai (tanpa rekening) → titipan PM-T4."""
    r = await klien.post("/api/ar-receipts", headers=h, json={
        "customer_id": siap["cus"], "entity_id": KSC, "amount": nominal, "method": "cash",
        "allocations": [{"order_id": oid, "amount": nominal}], "mismatch_note": "Pelanggan bayar tunai ke sales"})
    assert r.status_code == 200, r.text
    j = r.json()
    assert j.get("cash_holding_id"), j   # titipan, bukan kas
    return j


async def _gerbang(db, oid: str) -> dict:
    from services import dispatch_payment_gate as gate
    return await gate.evaluate(await _so(db, oid))


# ── U1 — dasar terverifikasi: tunai di tangan sales bukan uang terverifikasi ──────────────────────────────────────────
async def test_G1A_T1_U1_terverifikasi_tunai_belum_disetor_tetap_tertahan(klien, db, siap, akun, sesi):
    await _setel(klien, siap["h"], K_DASAR, "terverifikasi")
    try:
        sls, h = await _sales(akun, sesi)
        so = await _pesan(klien, db, siap, sls)
        kw = await _tunai(klien, siap, h, so["id"])
        assert kw["released_order_ids"] == []
        cur = await _so(db, so["id"])
        assert cur["status"] == "approved" and cur["pay_hold"], cur["status"]
        assert cur["paid_total"] == 1_000_000                       # piutang turun seperti biasa
        st = await _gerbang(db, so["id"])
        assert (st["blocked"], st["basis"], st["paid"], st["paid_titipan_pending"]) == (
            True, "terverifikasi", 0.0, 1_000_000.0), st
        # pagar surat jalan juga menahan
        from fastapi import HTTPException
        from services import dispatch_payment_gate as gate
        with pytest.raises(HTTPException) as ei:
            await gate.guard(so["id"])
        assert ei.value.status_code == 409
    finally:
        await _setel(klien, siap["h"], K_DASAR, "tercatat")


# ── U2 — dasar tercatat: M3 berlaku lewat pengaturan baru (bawaan "tidak dihitung") ─────────────────────────────────
async def test_G1A_T1_U2_tercatat_bawaan_tertahan_pengaturan_ya_dilepas(klien, db, siap, akun, sesi):
    from services.config_resolver import value_of
    assert await value_of(K_DIHITUNG, {"entity_id": KSC}) is False      # bawaan registri = keputusan M3
    sls, h = await _sales(akun, sesi)
    so = await _pesan(klien, db, siap, sls)
    await _tunai(klien, siap, h, so["id"])
    st = await _gerbang(db, so["id"])
    assert (st["blocked"], st["basis"], st["paid"], st["paid_recorded"]) == (True, "tercatat", 0.0, 1_000_000.0), st
    assert (await _so(db, so["id"]))["pay_hold"]
    # PT ini memilih "tunai belum disetor dihitung terbayar" → gerbang tidak lagi menahan; PT lain tidak berubah
    await _setel(klien, siap["h"], K_DIHITUNG, True)
    try:
        st = await _gerbang(db, so["id"])
        assert (st["blocked"], st["paid"]) == (False, 1_000_000.0), st
        assert await value_of(K_DIHITUNG, {"entity_id": "ent_kanda"}) is False
    finally:
        await _setel(klien, siap["h"], K_DIHITUNG, False)


async def test_G1A_T1_U2b_terverifikasi_tidak_pernah_menghitung_tunai_belum_disetor(klien, db, siap, akun, sesi):
    """Pengaturan "dihitung" hanya untuk dasar tercatat; dasar terverifikasi selalu menunggu setoran (CC-01)."""
    await _setel(klien, siap["h"], K_DASAR, "terverifikasi")
    await _setel(klien, siap["h"], K_DIHITUNG, True)
    try:
        sls, h = await _sales(akun, sesi)
        so = await _pesan(klien, db, siap, sls)
        await _tunai(klien, siap, h, so["id"])
        st = await _gerbang(db, so["id"])
        assert (st["blocked"], st["paid"]) == (True, 0.0), st
    finally:
        await _setel(klien, siap["h"], K_DIHITUNG, False)
        await _setel(klien, siap["h"], K_DASAR, "tercatat")


# ── U3 — kalimat tahan ────────────────────────────────────────────────────────────────────────────────────────────
async def test_G1A_T1_U3_pesan_menyebut_tunai_di_tangan_sales(klien, db, siap, akun, sesi):
    sls, h = await _sales(akun, sesi)
    so = await _pesan(klien, db, siap, sls)
    await _tunai(klien, siap, h, so["id"], 400_000)
    st = await _gerbang(db, so["id"])
    assert st["blocked"] and st["paid_titipan_pending"] == 400_000
    assert "Rp 400.000 masih di tangan sales" in st["message"], st["message"]
    assert "setoran" in st["message"].lower()


# ── U4 — setoran ditolak: tetap tertahan; setoran diterima: tahan dibuka + lepas otomatis ──────────────────────────
async def test_G1A_T1_U4_setoran_diterima_membuka_tahan(klien, db, siap, akun, sesi):
    sls, h = await _sales(akun, sesi)
    so = await _pesan(klien, db, siap, sls)
    await _tunai(klien, siap, h, so["id"])
    r = await klien.post("/api/cash-deposits", headers=h, json={"amount": 1_000_000, "note": "setor uji"})
    assert r.status_code == 200, r.text
    dep = r.json()
    r = await klien.post(f"/api/cash-deposits/{dep['id']}/reject", headers=siap["h_fin"],
                         json={"reason": "uang belum diserahkan"})
    assert r.status_code == 200, r.text
    cur = await _so(db, so["id"])
    assert cur["status"] == "approved" and cur["pay_hold"], cur["status"]      # ditolak: tidak membuka apa pun
    r = await klien.post("/api/cash-deposits", headers=h, json={"amount": 1_000_000, "note": "setor uji 2"})
    assert r.status_code == 200, r.text
    dep = r.json()
    r = await klien.post(f"/api/cash-deposits/{dep['id']}/receive", headers=siap["h_fin"],
                         json={"account_id": siap["K"]})
    assert r.status_code == 200, r.text
    assert r.json()["status"] == "diterima"
    cur = await _so(db, so["id"])
    assert "pay_hold" not in cur and cur["status"] == "confirmed", (cur["status"], cur.get("pay_hold"))
    jejak = await db.audit_logs.find_one({"action": "pay_hold_cleared", "entity_id": so["id"]}, {"_id": 0}) \
        or await db.audit_logs.find_one({"action": "pay_hold_cleared", "target_id": so["id"]}, {"_id": 0})
    assert jejak and "setoran" in str(jejak.get("details") or jejak.get("detail") or jejak), jejak


async def test_G1A_T1_U4b_setoran_sebagian_tetap_tertahan(klien, db, siap, akun, sesi):
    """Titipan dihitung hanya bila disetor PENUH (rekomendasi CC-01: `deposited_amount ≥ amount`)."""
    sls, h = await _sales(akun, sesi)
    so = await _pesan(klien, db, siap, sls)
    await _tunai(klien, siap, h, so["id"])
    dep = (await klien.post("/api/cash-deposits", headers=h, json={"amount": 600_000, "note": "sebagian"})).json()
    r = await klien.post(f"/api/cash-deposits/{dep['id']}/receive", headers=siap["h_fin"], json={"account_id": siap["K"]})
    assert r.status_code == 200, r.text
    cur = await _so(db, so["id"])
    assert cur["status"] == "approved" and cur["pay_hold"]
    st = await _gerbang(db, so["id"])
    assert st["blocked"] and st["paid_titipan_pending"] == 1_000_000, st


# ── U5 — penyapu batas bayar: kurangnya hanya tunai titipan → tidak dikedaluwarsakan ───────────────────────────────
async def test_G1A_T1_U5_lewat_batas_menunggu_setoran_tidak_kedaluwarsa(klien, db, siap, akun, sesi):
    from services import inventory_service as inv
    from services import pay_hold_service as phs
    sls, h = await _sales(akun, sesi)
    so = await _pesan(klien, db, siap, sls)
    await _tunai(klien, siap, h, so["id"])
    lewat = (datetime.now(timezone.utc) - timedelta(hours=2)).isoformat()
    await db.sales_orders.update_one({"id": so["id"]}, {"$set": {"pay_hold.due_at": lewat}})   # FIXTURE batas lewat
    assert await phs.nasib_lewat_batas(await _so(db, so["id"])) == phs.NASIB_TUNGGU_SETOR
    await inv.expire_old_reservations()
    cur = await _so(db, so["id"])
    assert cur["status"] == "approved" and cur["pay_hold"], cur["status"]
    notif = await db.notifications.find({"ref": {"$regex": f"^lapor_lewat:{so['id']}"}}, {"_id": 0}).to_list(5)
    assert notif and "di tangan sales" in notif[0]["body"], notif


async def test_G1A_T1_U5b_pemberitahuan_ke_penerima_setoran_dan_sales_pemegang(klien, db, siap, akun, sesi,
                                                                                peran_tanpa_acuan):
    """Perbaikan putaran 1 — "lewat batas bayar, tunai belum disetor" dialamatkan ke yang bisa bertindak: pemegang
    `cash_holding.approve` (penerima setoran) dan sales pemegang tunainya — bukan pemegang `payment_report.decide`
    saja. Peran kustom yang hanya memutus laporan bayar tidak diberi tahu."""
    from services import notification_service as ns
    hanya_lapor = await akun(await peran_tanpa_acuan({"payment_report": ["decide"]}, label="G1A lapor saja"))
    terima = await akun(await peran_tanpa_acuan({"cash_holding": ["view", "approve"]}, label="G1A terima setoran"))
    sls, h = await _sales(akun, sesi)
    so = await _pesan(klien, db, siap, sls)
    await _tunai(klien, siap, h, so["id"])
    await ns.notify_pay_overdue_pending(await _so(db, so["id"]), sebab="tunggu_setor",
                                        batas_iso=(datetime.now(timezone.utc) - timedelta(hours=1)).isoformat())
    penerima = {n["recipient_user"] async for n in db.notifications.find(
        {"ref": {"$regex": f"^lapor_lewat:{so['id']}#"}}, {"_id": 0, "recipient_user": 1})}
    assert {terima["id"], sls["id"], siap["fin"]["id"]} <= penerima, penerima
    assert hanya_lapor["id"] not in penerima, penerima


# ── U7 — gagal-tertutup: kwitansi titipan yang catatan titipannya hilang tidak dihitung terbayar ─────────────────────
async def test_G1A_T1_U7_kwitansi_titipan_tanpa_dokumen_titipan_tidak_dihitung(klien, db, siap, akun, sesi):
    sls, h = await _sales(akun, sesi)
    so = await _pesan(klien, db, siap, sls)
    kw = await _tunai(klien, siap, h, so["id"])
    await db.cash_holdings.delete_one({"id": kw["cash_holding_id"]})   # FIXTURE: proses mati sebelum titipan lahir
    st = await _gerbang(db, so["id"])
    assert (st["blocked"], st["paid"], st["paid_titipan_pending"]) == (True, 0.0, 1_000_000.0), st


# ── U6 — harapan bayar (form kwitansi / penilaian selisih) tetap memakai uang tercatat ─────────────────────────────
async def test_G1A_T1_U6_sisa_wajib_tidak_menagih_dua_kali(klien, db, siap, akun, sesi):
    from services import pay_hold_service as phs
    sls, h = await _sales(akun, sesi)
    so = await _pesan(klien, db, siap, sls)
    await _tunai(klien, siap, h, so["id"])
    assert await phs.sisa_wajib_sebelum_gudang(await _so(db, so["id"])) is None


# ── Pengaturan baru: putaran tulis/baca/tolak (02 §2.4 butir 1) ─────────────────────────────────────────────────────
async def test_G1A_T1_pengaturan_terdaftar_dan_tervalidasi(klien, siap):
    import config_registry
    e = config_registry.require(K_DIHITUNG)
    assert (e["type"], e["default"], tuple(e["permission"])) == ("bool", False, ("cash", "configure")), e
    r = await klien.put("/api/config/values", headers=siap["h"], json={"items": [{
        "key": K_DIHITUNG, "value": "bukan-bool", "scope_type": "entity", "scope_id": KSC, "reason": "uji"}]})
    assert r.status_code == 400, r.text
