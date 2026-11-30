"""Perbaikan tinjauan akhir G4 (kursi uang) I-3 — "Catat dari mutasi" (G3-E1) sesudah tagihan biaya lahir (G4-C).

Dulu pilihan "Tagihan biaya (pemasok tercatat)" mati "Belum tersedia … menyusul" dan penolakan batas F8 (biaya di atas
`kas.batas_biaya_tanpa_tagihan`, keputusan O5-2) menyuruh Admin MENAIKKAN batas — kontrol pemilik dianjurkan dilemahkan,
padahal jalurnya sudah ada: buat/pilih Tagihan Biaya lalu bayar dari mutasi itu (Bayar pemasok dengan `bank_line_id`,
klaim `match_lock` G3 U-I2). Sekarang:
  * pilihan `tagihan_biaya` = ARAHAN ke Bayar pemasok (tidak dicatat di pintu ini): tersedia bila `tagihan_biaya.aktif`
    PT mutasi dan izin `expense_bill.view` + `expense_bill.pay`; selain itu mati dengan alasan yang benar;
  * kalimat F8 menunjuk Tagihan Biaya (atau menyalakannya bila PT belum memakai), tidak pernah "naikkan batas";
  * bantuan & dampak pengaturan F8 tidak lagi menyebut tagihan biaya belum ada;
  * jalur yang ditunjuk benar-benar jalan bagi peran KHUSUS tagihan biaya (tanpa izin tagihan usaha).

PT uji sendiri (`ent_uji_g4fi3`) supaya pengaturan per PT tidak bocor. Mutasi keluar Rp 3.000.000, batas F8 Rp 1.000.000.
"""
import itertools

import pytest

import config_registry as registry
from core_utils import now_iso
from pembantu import pt_uji
from services import config_resolver as resolver

BA = "ba_g4fi3"
BASE = "/api/bank-reconciliation/lines"
_n = itertools.count(1)


@pytest.fixture(scope="module")
async def pt(aplikasi, db, kepala_admin):
    eid = await pt_uji("G4FI3")
    await db.bank_accounts.insert_one({"id": BA, "name": "BCA G4 I3", "account_type": "bank", "cash_type": "bank",
                                       "bank_name": "BCA", "entity_id": eid, "is_active": True, "status": "active",
                                       "opening_balance": 0})
    for k, v in (("bank.catat_mutasi_akun_keluar", ["6-4100"]), ("bank.catat_mutasi_lampiran", "tidak"),
                 ("kas.batas_biaya_tanpa_tagihan", 1_000_000)):
        await resolver.set_value(k, v, scope_type="entity", scope_id=eid, actor="uji", reason="uji G4-fix I-3")
    return {"id": eid, "h": {**kepala_admin, "X-Entity-Id": eid}}


async def _baris(db, ent, nominal=3_000_000) -> str:
    lid = f"stl_g4fi3_{next(_n)}"
    await db.bank_statement_lines.insert_one({
        "id": lid, "bank_account_id": BA, "entity_id": ent, "stmt_date": now_iso()[:10], "amount": float(nominal),
        "direction": "out", "description": "sewa gudang", "status": "unmatched", "allocations": [],
        "matched_txn_ids": [], "suggestions": [], "created_at": now_iso()})
    return lid


async def _pilihan(klien, h, lid):
    r = await klien.get(f"{BASE}/{lid}/catat-pilihan", headers=h)
    assert r.status_code == 200, r.text
    return {x["id"]: x for x in r.json()["jenis"]}


async def _aktif(eid, nyala):
    await resolver.set_value("tagihan_biaya.aktif", nyala, scope_type="entity", scope_id=eid, actor="uji",
                             reason="uji G4-fix I-3")


def _tanpa_kata_lama(teks):
    t = teks.lower()
    assert "belum tersedia" not in t and "menyusul" not in t and "menaikkan" not in t and "dinaikkan" not in t, teks


async def test_G4fix_I3_pt_belum_memakai_tagihan_biaya(klien, db, pt):
    await _aktif(pt["id"], False)
    lid = await _baris(db, pt["id"])
    tb = (await _pilihan(klien, pt["h"], lid))["tagihan_biaya"]
    assert tb["tersedia"] is False and "belum dipakai" in tb["alasan"], tb
    _tanpa_kata_lama(tb["alasan"])
    r = await klien.post(f"{BASE}/{lid}/catat", headers=pt["h"],
                         json={"jenis": "biaya", "account_code": "6-4100", "description": "sewa gudang"})
    assert r.status_code == 409, r.text
    d = r.json()["detail"]
    assert "tagihan biaya" in d and "menyalakannya" in d, d
    _tanpa_kata_lama(d)


async def test_G4fix_I3_pt_memakai_tagihan_biaya_diarahkan_ke_bayar_pemasok(klien, db, pt):
    await _aktif(pt["id"], True)
    lid = await _baris(db, pt["id"])
    tb = (await _pilihan(klien, pt["h"], lid))["tagihan_biaya"]
    assert tb["tersedia"] is True and tb["golongan"] == "arahan", tb
    assert tb["arahan"] == {"aksi": "bayar_pemasok", "ledger": "biaya"}
    _tanpa_kata_lama(tb["keterangan"])
    n = await db.cash_transactions.count_documents({})
    r = await klien.post(f"{BASE}/{lid}/catat", headers=pt["h"],
                         json={"jenis": "biaya", "account_code": "6-4100", "description": "sewa gudang"})
    assert r.status_code == 409, r.text
    d = r.json()["detail"]
    assert "Keuangan › Hutang › Tagihan" in d and "Bayar pemasok" in d, d
    _tanpa_kata_lama(d)
    # Pintu catat tidak mencatat tagihan biaya sendiri: 400 berarahan, tanpa tulisan.
    r = await klien.post(f"{BASE}/{lid}/catat", headers=pt["h"], json={"jenis": "tagihan_biaya"})
    assert r.status_code == 400 and "Bayar pemasok" in r.json()["detail"], r.text
    assert await db.cash_transactions.count_documents({}) == n
    assert (await db.bank_statement_lines.find_one({"id": lid}, {"_id": 0}))["status"] == "unmatched"


async def test_G4fix_I3_tanpa_izin_bayar_tagihan_biaya_mati(klien, db, pt, akun, sesi, peran_tanpa_acuan):
    await _aktif(pt["id"], True)
    lid = await _baris(db, pt["id"])
    rid = await peran_tanpa_acuan({"cash": ["view", "create"], "bank_line": ["post"], "expense_bill": ["view"]},
                                  label="I3 catat tanpa bayar")
    h = await sesi(await akun(rid, entitas=(pt["id"],)), entitas=pt["id"])
    tb = (await _pilihan(klien, h, lid))["tagihan_biaya"]
    assert tb["tersedia"] is False and tb["alasan"], tb
    assert "Tagihan Biaya" in tb["alasan"], tb["alasan"]


async def test_G4fix_I3_jalur_yang_ditunjuk_jalan_bagi_peran_khusus_tagihan_biaya(klien, db, pt, akun, sesi,
                                                                                     peran_tanpa_acuan, kepala_admin):
    """Peran tanpa izin tagihan usaha: buat tagihan biaya Rp 3.000.000 lalu bayar dari mutasi (`bank_line_id`) →
    kas lahir, mutasi tertaut, tagihan lunas."""
    await _aktif(pt["id"], True)
    lid = await _baris(db, pt["id"])
    rid = await peran_tanpa_acuan({"expense_bill": ["view", "create", "update", "pay"], "cash": ["view"]},
                                  label="I3 tagihan biaya saja")
    u = await akun(rid, entitas=(pt["id"],))
    h = await sesi(u, entitas=pt["id"])
    vid = (await klien.post("/api/expense-vendors", headers=kepala_admin, json={"name": "Sewa Gudang I3"})).json()["id"]
    r = await klien.post("/api/expense-bills", headers=h, json={
        "vendor_id": vid, "supplier_invoice_no": "INV-I3-1", "bill_date": now_iso()[:10], "tax_mode": "non_ppn",
        "lines": [{"description": "Sewa gudang", "expense_account_code": "6-4100", "amount": 3_000_000}]})
    assert r.status_code == 200, r.text
    bid = r.json()["id"]
    await db.vendor_bills.update_one({"id": bid}, {"$set": {"status": "posted", "updated_at": now_iso()}})
    from services import gl_service as gl
    await gl.post_vendor_bill(await db.vendor_bills.find_one({"id": bid}, {"_id": 0}))
    # Daftar pemilih (`ReconPayablePicker`): tagihan biaya PT mutasi terlihat bagi peran ini.
    r = await klien.get("/api/vendor-bills", headers=h, params={"status": "posted", "entity_id": pt["id"],
                                                                "ledger": "biaya"})
    assert r.status_code == 200 and [b["id"] for b in r.json()] == [bid], r.text
    r = await klien.post(f"/api/vendor-bills/{bid}/pay", headers={**h, "Idempotency-Key": "g4fi3-bayar-1"}, json={
        "amount": 3_000_000, "paid_at": now_iso()[:10], "bank_account_id": BA, "method": "transfer",
        "bank_line_id": lid})
    assert r.status_code == 200, r.text
    ln = await db.bank_statement_lines.find_one({"id": lid}, {"_id": 0})
    b = await db.vendor_bills.find_one({"id": bid}, {"_id": 0})
    assert ln["status"] == "matched" and (b["status"], b["amount_paid"]) == ("paid", 3_000_000), \
        (ln["status"], b["status"], b["amount_paid"])


def test_G4fix_I3_bantuan_pengaturan_f8_tidak_menyuruh_menaikkan_batas():
    e = registry.require("kas.batas_biaya_tanpa_tagihan")
    for teks in (e["help"], e["impact"], e.get("example") or ""):
        _tanpa_kata_lama(teks)
    assert "tagihan biaya" in e["impact"].lower()
