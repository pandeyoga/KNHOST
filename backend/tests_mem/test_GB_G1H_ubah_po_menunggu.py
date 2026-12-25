"""G1-H (tinjauan 6, temuan G2-B) — persetujuan PO yang belum diberikan tidak hilang karena PO-nya diubah lagi.

Dulu perubahan kedua hanya dibandingkan dengan versi terakhir: PO yang sisanya ditutup menunggu persetujuan, lalu catatannya diubah
orang yang sama, langsung "Selesai" tanpa disetujui siapa pun. Pembandingnya kini isi terakhir yang benar-benar berlaku."""
import pytest

from core_utils import now_iso
from test_GB_G1H_persetujuan import JT, _aturan
from test_latih_s2_amandemen_po import KSC, bahan, buat_po, terima_sebagian, tugas, uid  # noqa: F401 — `bahan` = fixture

pytestmark = pytest.mark.anyio


@pytest.fixture(autouse=True)
async def _batas(db, bahan):  # noqa: F811
    """PO mulai Rp50 jt perlu persetujuan; harga pemasok Rp10.000."""
    await _aturan("purchase_order", (50 * JT, None))
    await db.supplier_price_lists.delete_many({"supplier_id": bahan["sid"]})
    await _daftar_harga(db, bahan, 10_000)


async def _daftar_harga(db, bahan, harga):  # noqa: F811
    await db.supplier_price_lists.update_one({"supplier_id": bahan["sid"], "product_id": bahan["pid"]}, {"$set": {
        "id": f"spl_{bahan['pid']}", "price": harga, "unit": "yard", "min_qty": 0, "is_active": True, "status": "active",
        "entity_id": KSC, "created_at": now_iso()}}, upsert=True)


async def _terima(db, po, qty):
    await db.purchase_orders.update_one({"id": po["id"]}, {"$set": {"status": "partial", "items.0.received_qty": qty}})


async def _ubah(klien, bahan, po, **isi):  # noqa: F811
    baris = {k: isi.pop(k) for k in ("quantity", "price") if k in isi}
    if baris:
        isi["items"] = [{"product_id": bahan["pid"], "quantity": 1000, "unit": "yard", "price": 10_000, **baris}]
    from db import db
    versi = (await db.purchase_orders.find_one({"id": po["id"]})).get("version", 1)   # P1-C — layar revisi membawa versi yang dibuka
    r = await klien.post(f"/api/purchase-orders/{po['id']}/amend", headers=bahan["h_buat"], json={"reason": "Uji perubahan susulan", "expected_version": versi, **isi})
    assert r.status_code == 200, r.text
    return r.json()


async def _tetap_menunggu(db, d, sebab):
    kini = await db.purchase_orders.find_one({"id": d["id"]}, {"_id": 0})
    assert (d["status"], kini["status"], kini["approval_status"], kini["approval_required"]) == ("waiting_approval", "waiting_approval", "pending", True), kini["status"]
    assert sebab in kini["approval_reason"].split("+") and [x["status"] for x in kini["approval_chain"]][:1] == ["pending"], kini["approval_reason"]
    assert kini["approval_level_current"] == 1 and await tugas(db, d["id"]) == []


async def _berlaku(db, d, status):
    kini = await db.purchase_orders.find_one({"id": d["id"]}, {"_id": 0})
    assert (d["status"], kini["approval_status"], kini["approval_required"], kini["approval_reason"]) == (status, "not_required", False, "")


# ═══ Sisa PO ditutup ═════════════════════════════════════════════════════════════════════════════════════════════════
async def test_sisa_ditutup_lalu_catatan_diubah_tetap_menunggu(klien, kepala_admin, db, bahan):  # noqa: F811
    po = await buat_po(db, bahan)
    await _terima(db, po, 600)
    await _tetap_menunggu(db, await _ubah(klien, bahan, po, quantity=600), "qty_to_received")
    await _tetap_menunggu(db, await _ubah(klien, bahan, po, notes="Titip salam"), "qty_to_received")
    d = await _ubah(klien, bahan, po, quantity=600, notes="Ketiga")
    await _tetap_menunggu(db, d, "qty_to_received")
    assert d["approval_reason"] == "qty_to_received"   # tidak berlipat
    r = await klien.post(f"/api/purchase-orders/{po['id']}/approve", headers=kepala_admin, json={})
    assert r.status_code == 200 and r.json()["status"] == "completed", r.text


async def test_sisa_dibuka_lagi_seperti_yang_berlaku_tidak_perlu_persetujuan(klien, db, bahan):  # noqa: F811
    po = await buat_po(db, bahan)
    await _terima(db, po, 600)
    await _ubah(klien, bahan, po, quantity=600)
    await _ubah(klien, bahan, po, notes="Kedua")
    await _berlaku(db, await _ubah(klien, bahan, po, quantity=1000, notes="Pemasok sanggup lagi"), "partial")


# ═══ Nilai ═══════════════════════════════════════════════════════════════════════════════════════════════════════════
async def test_nilai_diturunkan_sedikit_tetap_menunggu(klien, db, bahan):  # noqa: F811
    po = await buat_po(db, bahan)   # berlaku Rp10 jt
    await _tetap_menunggu(db, await _ubah(klien, bahan, po, quantity=6000), "amount_threshold")
    await _tetap_menunggu(db, await _ubah(klien, bahan, po, notes="Kedua"), "amount_threshold")
    await _tetap_menunggu(db, await _ubah(klien, bahan, po, quantity=4900), "amount_threshold")   # Rp49 jt, bukan isi yang berlaku
    await _berlaku(db, await _ubah(klien, bahan, po, quantity=1000), "pending")


# ═══ Harga di atas daftar harga pemasok ══════════════════════════════════════════════════════════════════════════════
@pytest.mark.parametrize("susulan", ["catatan", "daftar harga ikut dinaikkan", "harga diturunkan sampai batas"])
async def test_harga_menyimpang_tetap_menunggu(klien, db, bahan, susulan):  # noqa: F811
    po = await buat_po(db, bahan)
    await _tetap_menunggu(db, await _ubah(klien, bahan, po, price=13_000), "price_deviation")
    if susulan == "daftar harga ikut dinaikkan":
        await _daftar_harga(db, bahan, 13_000)
    d = await _ubah(klien, bahan, po, price=10_900) if susulan.startswith("harga") else await _ubah(klien, bahan, po, notes="Kedua")
    await _tetap_menunggu(db, d, "price_deviation")
    await _daftar_harga(db, bahan, 10_000)
    await _berlaku(db, await _ubah(klien, bahan, po, price=10_000), "pending")


# ═══ Pemasok diganti ═════════════════════════════════════════════════════════════════════════════════════════════════
@pytest.mark.parametrize("lewat", ["pemasok tanpa daftar harga", "nama pemasok diketik"])
async def test_ganti_pemasok_tidak_menghapus_persetujuan(klien, db, bahan, lewat):  # noqa: F811
    lain = uid("sup")
    await db.suppliers.insert_one({"id": lain, "name": "Pemasok Lain S2", "is_active": True, "status": "active", "entity_id": KSC})
    po = await buat_po(db, bahan)
    await _ubah(klien, bahan, po, price=13_000)
    ganti = {"supplier_id": lain} if lewat.startswith("pemasok") else {"supplier_name": "Toko Sebelah"}
    await _tetap_menunggu(db, await _ubah(klien, bahan, po, price=13_000, **ganti), "price_deviation")
    await _tetap_menunggu(db, await _ubah(klien, bahan, po, price=10_000), "price_deviation")   # harganya kembali, pemasoknya belum
    await _berlaku(db, await _ubah(klien, bahan, po, price=10_000, supplier_id=bahan["sid"]), "pending")


# ═══ PO yang belum pernah disetujui ══════════════════════════════════════════════════════════════════════════════════
@pytest.mark.parametrize("sebab", ["blanket_overcall", "amount_threshold"])
async def test_po_baru_belum_disetujui_tetap_menunggu(klien, kepala_admin, db, bahan, sebab):  # noqa: F811
    po = await buat_po(db, bahan)
    await db.purchase_orders.update_one({"id": po["id"]}, {"$set": {
        "status": "waiting_approval", "approval_status": "pending", "approval_required": True, "approval_reason": sebab, "approval_chain": [
            {"level": 1, "label": "Persetujuan", "status": "pending", "required_role": "manager", "policy_kind": "purchase_order.deviasi_harga"}],
        "approval_level_current": 1, "approval_levels_total": 1}})
    await _tetap_menunggu(db, await _ubah(klien, bahan, po, notes="Kedua"), sebab)
    await _tetap_menunggu(db, await _ubah(klien, bahan, po, quantity=900), sebab)
    r = await klien.post(f"/api/purchase-orders/{po['id']}/approve", headers=kepala_admin, json={})
    assert r.status_code == 200 and r.json()["status"] == "pending", r.text
    await _berlaku(db, await _ubah(klien, bahan, po, notes="Sesudah disetujui"), "pending")   # yang berlaku: 900 yang disetujui


# ═══ Data lama dan barang yang datang di tengah ══════════════════════════════════════════════════════════════════════
async def test_potret_lama_tanpa_id_pemasok_dicocokkan_dari_namanya(klien, db, bahan):  # noqa: F811
    po = await buat_po(db, bahan)
    await _terima(db, po, 600)
    await _ubah(klien, bahan, po, quantity=600)
    await db.purchase_orders.update_one({"id": po["id"]}, {"$unset": {"amendments.0.snapshot_before.supplier_id": ""}})
    await _tetap_menunggu(db, await _ubah(klien, bahan, po, notes="Kedua"), "qty_to_received")
    await _berlaku(db, await _ubah(klien, bahan, po, quantity=1000), "partial")


async def test_barang_datang_selagi_menunggu_tidak_melewati_persetujuan(klien, kepala_admin, db, bahan):  # noqa: F811
    """Barang yang sudah dihitung gudang saat PO-nya diubah tetap bisa diselesaikan; jumlahnya tercatat, statusnya tidak berpindah."""
    po = await buat_po(db, bahan)
    await _terima(db, po, 600)
    await _ubah(klien, bahan, po, quantity=600)
    await db.purchase_orders.update_one({"id": po["id"]}, {"$set": {"items.0.received_qty": 0}})
    await terima_sebagian(klien, kepala_admin, db, bahan, po, 600)
    kini = await db.purchase_orders.find_one({"id": po["id"]})
    assert (kini["status"], kini["approval_status"], kini["items"][0]["received_qty"]) == ("waiting_approval", "pending", 600)
    r = await klien.post(f"/api/purchase-orders/{po['id']}/approve", headers=kepala_admin, json={})
    assert r.status_code == 200 and r.json()["status"] == "completed", r.text
