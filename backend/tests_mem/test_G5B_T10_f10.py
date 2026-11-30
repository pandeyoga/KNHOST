"""G5-B T10 (F10; rancangan vendor biaya §6, §8 VB-4 U4; 09-DP-07, konflik 2) — skrip usulan jenis vendor (lapor saja) +
skrip terapkan (bawaan uji-kering), penahan ubah jenis: sisa uang muka/UMP per PT & jenis hutang, voucher biaya masuk.

Fixture disisipkan langsung (dicatat sebagai fixture): pemasok `sup_f10_atk` (nama "ATK", tanpa PO), `sup_f10_campur`
("Jasa Cetak" + satu PO), `sup_f10_benang` (PO, tanpa kata biaya), `sup_f10_um` ("Sewa" + UMP dibayar — penahan);
UMP dibuat lewat API.
"""
import csv
import importlib.util
from pathlib import Path

import pytest

from core_utils import now_iso

ROOT = Path(__file__).resolve().parents[2]
KSC = "ent_ksc"


def _modul(nama):
    spec = importlib.util.spec_from_file_location(f"g5b_{nama}", ROOT / "scripts" / "vendor_biaya" / f"{nama}.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


async def _sidik(db):
    return {c: await db[c].count_documents({}) for c in sorted(await db.list_collection_names())}


@pytest.fixture(scope="module")
async def siap(klien, kepala_admin, db):
    for sid, nama, gt in (("sup_f10_atk", "Toko ATK Sumber Rejeki", ""), ("sup_f10_campur", "Jasa Cetak Mandiri", ""),
                          ("sup_f10_benang", "Pabrik Benang Jaya", "benang"), ("sup_f10_um", "Sewa Ruko Pak Budi", "")):
        await db.suppliers.insert_one({"id": sid, "code": sid.upper(), "name": nama, "entity_id": KSC,
                                       "status": "active", "goods_type": gt})
    await db.purchase_orders.insert_many([
        {"id": "po_f10_1", "supplier_id": "sup_f10_campur", "entity_id": KSC, "status": "closed"},
        {"id": "po_f10_2", "supplier_id": "sup_f10_benang", "entity_id": KSC, "status": "approved"}])
    await db.bank_accounts.insert_one({"id": "rek_f10", "name": "Bank F10", "entity_id": KSC, "account_type": "bank",
                                       "cash_type": "kas_besar", "is_active": True, "opening_balance": 0})
    r = await klien.post("/api/supplier-prepayments", headers=kepala_admin, json={
        "pihak_id": "sup_f10_um", "amount": 300_000, "alasan": "DP sewa sebelum diubah jenis"})
    uid = r.json()["id"]
    await klien.post(f"/api/supplier-prepayments/{uid}/submit", headers=kepala_admin)
    await klien.post(f"/api/supplier-prepayments/{uid}/approve", headers=kepala_admin)
    r = await klien.post(f"/api/supplier-prepayments/{uid}/pay", headers=kepala_admin,
                         json={"account_id": "rek_f10", "txn_date": now_iso()[:10]})
    assert r.status_code == 200, r.text
    return {"ump": uid}


async def test_G5B_T10_U1_usulan_lapor_saja(db, siap):
    mod = _modul("usulan_jenis_vendor")
    sebelum = await _sidik(db)
    rows = {r["supplier_id"]: r for r in await mod.cari(db)}
    assert await _sidik(db) == sebelum                                    # tidak menulis apa pun
    assert (rows["sup_f10_atk"]["usulan"], rows["sup_f10_atk"]["kata_kunci"]) == ("non_produk", "atk")
    assert rows["sup_f10_campur"]["usulan"] == "periksa" and rows["sup_f10_campur"]["po"] == 1
    assert rows["sup_f10_benang"]["usulan"] == "tetap_produk"
    assert rows["sup_f10_um"]["usulan"] == "non_produk" and "uang muka" in rows["sup_f10_um"]["penahan"]
    assert rows["sup_f10_atk"]["penahan"] == ""


async def test_G5B_T10_U2_terapkan_uji_kering_lalu_apply_menolak_berpenahan(db, siap, tmp_path):
    mod = _modul("terapkan_jenis_vendor")
    berkas = tmp_path / "usulan_disetujui.csv"
    with open(berkas, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=["supplier_id", "nama", "jenis_baru"])
        w.writeheader()
        w.writerows([{"supplier_id": "sup_f10_atk", "nama": "ATK", "jenis_baru": "non_produk"},
                     {"supplier_id": "sup_f10_um", "nama": "Sewa", "jenis_baru": "non_produk"},
                     {"supplier_id": "sup_f10_benang", "nama": "Benang", "jenis_baru": ""}])
    baris = mod.baca_csv(str(berkas))
    sebelum = await _sidik(db)
    kering = {h["supplier_id"]: h["hasil"] for h in await mod.proses(baris, apply=False, db=db)}
    assert kering == {"sup_f10_atk": "siap", "sup_f10_um": "ditolak", "sup_f10_benang": "dilewati"}
    assert await _sidik(db) == sebelum                                    # uji-kering = tanpa tulisan
    hasil = {h["supplier_id"]: h for h in await mod.proses(baris, apply=True, oleh="Uji", alasan="uji F10 G5-B",
                                                            db=db)}
    assert hasil["sup_f10_atk"]["hasil"] == "diterapkan"
    assert hasil["sup_f10_um"]["hasil"] == "ditolak" and "uang muka" in hasil["sup_f10_um"]["sebab"]
    sup = await db.suppliers.find_one({"id": "sup_f10_atk"}, {"_id": 0})
    assert (sup["vendor_kind"], sup["entity_id"], sup["kind_changed_by"]) == ("non_produk", "all", "Uji")
    assert (await db.suppliers.find_one({"id": "sup_f10_um"}, {"_id": 0})).get("vendor_kind") != "non_produk"
    assert await db.audit_logs.find_one({"entity_id": "sup_f10_atk", "action": "supplier_kind_changed"})
    # tagihan, kas, jurnal tidak disentuh oleh --apply
    for c in ("vendor_bills", "cash_transactions", "journal_entries"):
        assert await db[c].count_documents({}) == sebelum.get(c, 0), c


async def test_G5B_T10_U3_penahan_ubah_jenis_dua_arah_dan_ump_belum_dibayar(klien, kepala_admin, db, siap):
    from services import expense_vendor_service as evs
    from services import vendor_kind as vk
    sup = await db.suppliers.find_one({"id": "sup_f10_um"}, {"_id": 0})
    jenis = {p["jenis"] for p in await evs.penahan_ubah_jenis(sup, vk.NON_PRODUK)}
    assert "uang_muka" in jenis
    await db.suppliers.insert_one({"id": "sup_f10_draf", "code": "SUP-F10D", "name": "Pemasok Draf UMP",
                                   "entity_id": KSC, "status": "active"})
    await klien.post("/api/supplier-prepayments", headers=kepala_admin, json={
        "pihak_id": "sup_f10_draf", "amount": 100_000, "alasan": "draf uang muka belum dibayar"})
    sup2 = await db.suppliers.find_one({"id": "sup_f10_draf"}, {"_id": 0})
    assert "uang_muka_pemasok" in {p["jenis"] for p in await evs.penahan_ubah_jenis(sup2, vk.NON_PRODUK)}
    # voucher biaya masuk terbuka atas nama pemasok menahan ubah jenis ke non-produk (09-DP-07), tidak ke produk
    await db.landed_cost_vouchers.insert_one({"id": "lcv_f10", "provider_name": "Toko ATK Sumber Rejeki",
                                              "status": "applied", "entity_id": KSC})
    atk = await db.suppliers.find_one({"id": "sup_f10_atk"}, {"_id": 0})
    assert "biaya_masuk" not in {p["jenis"] for p in await evs.penahan_ubah_jenis(atk, vk.PRODUK)}
    await db.suppliers.update_one({"id": "sup_f10_atk"}, {"$set": {"vendor_kind": "produk"}})
    atk = await db.suppliers.find_one({"id": "sup_f10_atk"}, {"_id": 0})
    assert "biaya_masuk" in {p["jenis"] for p in await evs.penahan_ubah_jenis(atk, vk.NON_PRODUK)}
