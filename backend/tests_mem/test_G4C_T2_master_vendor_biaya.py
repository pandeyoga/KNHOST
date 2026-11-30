"""G4-C T2 (VB-1, rancangan vendor biaya §5.1, §5.9, §5.13; keputusan F2–F4, F9, M17, M45) — master pemasok non-produk.

U1  vendor tersimpan `entity_id="all"` + `vendor_kind=non_produk` walau isi permintaan menyebut PT lain; akun beban
    bawaan yang bukan beban → 400.
U3  `/suppliers` tanpa `vendor_biaya.view` tidak memuat pemasok non-produk; dengan izin → ada; `?jenis=produk` tanpa
    non-produk; rincian / 360 / scorecard pemasok non-produk tanpa izin → 404.
U4  peran Tanpa Acuan ber-`vendor_biaya.*` → semua rute 200; Manajer Kosong → 403; uji preset MD → 403.
U5  ubah jenis: PO terbuka / kontrabon terbuka menahan (409); bersih → 200 dan `entity_id="all"`; butuh
    `supplier.update` DAN `vendor_biaya.update`; tagihan lama tidak disentuh.
U6  opsi vendor kampanye memuat jenis pemasok (non-produk didahulukan; produk tetap ada).
U7  izin bawaan: Admin, Manajer, Finance (K-FIN-01) memegang `vendor_biaya.*`; MD, gudang, sales tidak.
"""
import pytest

from core_utils import now_iso
from permissions_config import DEFAULT_PERMISSIONS

KSC = "ent_ksc"


@pytest.fixture(scope="module")
async def data(db):
    await db.suppliers.insert_many([
        {"id": "sup_t2_kain", "code": "SUP-T2K", "name": "Kain Produk T2", "entity_id": KSC, "status": "active",
         "created_at": now_iso()},
        {"id": "sup_t2_po", "code": "SUP-T2P", "name": "Pemasok Ber-PO", "entity_id": KSC, "status": "active",
         "created_at": now_iso()},
        {"id": "sup_t2_cb", "code": "SUP-T2C", "name": "Pemasok Berkontrabon", "entity_id": KSC, "status": "active",
         "created_at": now_iso()},
        {"id": "sup_t2_pindah", "code": "SUP-T2X", "name": "Ekspedisi Kilat", "entity_id": KSC, "status": "active",
         "created_at": now_iso()}])
    await db.purchase_orders.insert_one({"id": "po_t2", "supplier_id": "sup_t2_po", "status": "approved",
                                         "entity_id": KSC, "created_at": now_iso()})
    await db.contra_bons.insert_one({"id": "cb_t2", "supplier_id": "sup_t2_cb", "status": "draft", "entity_id": KSC,
                                     "bills": [], "deductions": [], "created_at": now_iso()})
    await db.vendor_bills.insert_one({"id": "vb_t2_lama", "supplier_id": "sup_t2_pindah", "status": "posted",
                                      "entity_id": KSC, "grand_total": 500000, "amount_paid": 0, "po_id": "x",
                                      "bill_number": "VB-T2", "created_at": now_iso()})
    return True


async def _h(akun, sesi, peran_tanpa_acuan, izin, label):
    rid = await peran_tanpa_acuan(izin, label=label)
    return await sesi(await akun(rid))


async def test_G4C_T2_U7_izin_bawaan():
    for r in ("admin", "manager", "finance"):
        assert set(DEFAULT_PERMISSIONS[r]["vendor_biaya"]) == {"view", "create", "update", "delete"}, r
    for r in ("md", "warehouse", "sales", "sales_admin"):
        assert not DEFAULT_PERMISSIONS[r].get("vendor_biaya"), r


async def test_G4C_T2_U1_entitas_selalu_semua_pt(klien, kepala_admin, db, data):
    r = await klien.post("/api/expense-vendors", headers=kepala_admin,
                         json={"name": "toko atk sentosa", "entity_id": "ent_kanda", "goods_type": "ATK",
                               "default_expense_account_code": "6-4100"})
    assert r.status_code == 200, r.text
    v = await db.suppliers.find_one({"id": r.json()["id"]}, {"_id": 0})
    assert v["entity_id"] == "all" and v["vendor_kind"] == "non_produk" and v["code"].startswith("SUP-")
    assert v["default_expense_account_code"] == "6-4100"
    r = await klien.post("/api/expense-vendors", headers=kepala_admin,
                         json={"name": "Sewa Gedung", "default_expense_account_code": "1-1100"})
    assert r.status_code == 400 and "bukan akun beban" in r.text, r.text


async def test_G4C_T2_U3_saringan_baca(klien, kepala_admin, akun, sesi, peran_tanpa_acuan, db, data):
    vid = (await klien.post("/api/expense-vendors", headers=kepala_admin, json={"name": "Listrik Kota"})).json()["id"]
    h_beli = await _h(akun, sesi, peran_tanpa_acuan, {"supplier": ["view"]}, "Pembelian Saja T2")
    h_fin = await _h(akun, sesi, peran_tanpa_acuan, {"supplier": ["view"], "vendor_biaya": ["view"]}, "Keuangan T2")
    ids = {s["id"] for s in (await klien.get("/api/suppliers", headers=h_beli)).json()}
    assert "sup_t2_kain" in ids and vid not in ids
    # R1 (T2d) — bawaan = pemasok produk (pemilih pembelian); layar Keuangan meminta `jenis=semua`
    ids = {s["id"] for s in (await klien.get("/api/suppliers?jenis=semua", headers=h_fin)).json()}
    assert {"sup_t2_kain", vid} <= ids
    ids = {s["id"] for s in (await klien.get("/api/suppliers?jenis=produk", headers=h_fin)).json()}
    assert vid not in ids and "sup_t2_kain" in ids
    rows = (await klien.get("/api/suppliers?jenis=non_produk", headers=h_fin)).json()
    assert rows and {r["vendor_kind"] for r in rows} == {"non_produk"} and vid in {r["id"] for r in rows}
    assert (await klien.get("/api/suppliers?jenis=non_produk", headers=h_beli)).json() == []
    for path in (f"/api/suppliers/{vid}", f"/api/suppliers/{vid}/360", f"/api/suppliers/{vid}/scorecard"):
        assert (await klien.get(path, headers=h_beli)).status_code == 404, path
    assert (await klien.get(f"/api/suppliers/{vid}", headers=h_fin)).status_code == 200


async def test_G4C_T2_U4_tiga_peran_baku(klien, akun, sesi, peran_tanpa_acuan, peran_manajer_kosong, data):
    h = await _h(akun, sesi, peran_tanpa_acuan, {"vendor_biaya": ["view", "create", "update", "delete"]}, "Staf Biaya")
    r = await klien.post("/api/expense-vendors", headers=h, json={"name": "Kurir Cepat"})
    assert r.status_code == 200, r.text
    vid = r.json()["id"]
    assert (await klien.get("/api/expense-vendors", headers=h)).status_code == 200
    assert (await klien.get("/api/expense-vendors?page=1&page_size=10", headers=h)).json()["total"] >= 1
    assert (await klien.patch(f"/api/expense-vendors/{vid}", headers=h, json={"goods_type": "Kurir"})).status_code == 200
    assert (await klien.delete(f"/api/expense-vendors/{vid}", headers=h)).json()["status"] == "inactive"
    h0 = await sesi(await akun(await peran_manajer_kosong()))
    hmd = await sesi(await akun("md"))   # uji preset
    for hh in (h0, hmd):
        assert (await klien.get("/api/expense-vendors", headers=hh)).status_code == 403
        assert (await klien.post("/api/expense-vendors", headers=hh, json={"name": "X"})).status_code == 403
        assert (await klien.patch(f"/api/expense-vendors/{vid}", headers=hh, json={"notes": "x"})).status_code == 403
        assert (await klien.delete(f"/api/expense-vendors/{vid}", headers=hh)).status_code == 403


async def test_G4C_T2_U5_ubah_jenis(klien, kepala_admin, akun, sesi, peran_tanpa_acuan, db, data):
    for sid, kata in (("sup_t2_po", "PO masih berjalan"), ("sup_t2_cb", "kontrabon belum selesai")):
        r = await klien.post(f"/api/suppliers/{sid}/vendor-kind", headers=kepala_admin,
                             json={"vendor_kind": "non_produk", "reason": "vendor jasa"})
        assert r.status_code == 409 and kata in r.text, r.text
    p = (await klien.get("/api/suppliers/sup_t2_po/vendor-kind/preview", headers=kepala_admin)).json()
    assert p["ke"] == "non_produk" and p["penahan"][0]["jenis"] in ("po", "kontrabon")
    hanya_pemasok = await _h(akun, sesi, peran_tanpa_acuan, {"supplier": ["view", "update"]}, "Ubah Pemasok T2")
    hanya_biaya = await _h(akun, sesi, peran_tanpa_acuan, {"vendor_biaya": ["view", "update"]}, "Ubah Biaya T2")
    for hh in (hanya_pemasok, hanya_biaya):
        r = await klien.post("/api/suppliers/sup_t2_pindah/vendor-kind", headers=hh,
                             json={"vendor_kind": "non_produk", "reason": "vendor jasa"})
        assert r.status_code == 403, r.text
    r = await klien.post("/api/suppliers/sup_t2_pindah/vendor-kind", headers=kepala_admin,
                         json={"vendor_kind": "non_produk", "reason": "ekspedisi = pemasok biaya"})
    assert r.status_code == 200, r.text
    v = await db.suppliers.find_one({"id": "sup_t2_pindah"}, {"_id": 0})
    assert v["vendor_kind"] == "non_produk" and v["entity_id"] == "all" and v["kind_changed_by"]
    lama = await db.vendor_bills.find_one({"id": "vb_t2_lama"}, {"_id": 0})
    assert "ap_ledger" not in lama   # tagihan lama tetap di akun potretnya (M21)


async def test_G4C_T2_U6_opsi_vendor_kampanye(klien, kepala_admin, data):
    # R1 (keputusan lead) — sesuai rancangan: non-produk + produk yang pernah ditagih kampanye (uji lengkap di
    # test_G4C_R1_L_keputusan_lead); pemasok kain biasa tidak ditawarkan.
    rows = (await klien.get("/api/marketing/vendor-options", headers=kepala_admin)).json()
    assert {r["vendor_kind"] for r in rows} == {"non_produk"} and "sup_t2_kain" not in {r["id"] for r in rows}
