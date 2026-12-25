"""G1-H (tinjauan 7, F3) — harga pokok bahan yang kosong punya jalan mengisinya: "HPP perkiraan" di Master Produk.

Dulu order makloon berbahan tanpa harga pokok ditolak dengan "isi harga pokoknya di Master Produk", padahal kolomnya tidak bisa
diisi dan `PATCH /products` menjawab 200 tanpa menyimpan apa pun. Urutan sumber harganya: harga pokok nyata, harga PO atau
kontrak terakhir barang itu, HPP perkiraan, lalu data kurang. HPP perkiraan tidak pernah menjadi harga pokok.

Dunia uji: jasa Rp9.500/yard, 1 yard bahan = 1 yard jadi."""
import pytest

from core_utils import now_iso
from pembantu_g1h import KSC, buat_dunia, pesanan, uid, warna
from test_GB_G1H_persetujuan import _tiruan  # noqa: F401

pytestmark = pytest.mark.anyio


@pytest.fixture
async def d(db):
    from services.costing_service import invalidate_wac_cache
    invalidate_wac_cache()
    return await buat_dunia(db, harga_bahan=0)


async def _produk(db, pid):
    return await db.products.find_one({"id": pid}, {"_id": 0})


async def _ubah(klien, h, pid, **isi):
    from db import db
    kini = await db.products.find_one({"id": pid}, {"_id": 0}) or {}   # P1-C — isian uang wajib membawa nilai yang dilihat
    return await klien.patch(f"/api/products/{pid}", headers=h, json={"data": isi, "dilihat": {k: kini.get(k) for k in isi}})


async def _harga(db, pid):
    from services.hpp_perkiraan import biaya
    r = await biaya(pid, KSC)
    return r["sumber"], r["harga"]


async def _pr(klien, h, d, v, qty=1000):
    r = await klien.post("/api/purchase-requisitions", headers=h, json={
        "entity_id": KSC, "source": "manual", "warehouse_id": d["wh"], "reason": "stok", "submit_now": True,
        "items": [{"product_id": v, "quantity": qty, "unit": "yard", "est_price": 100, "fulfillment_mode": "makloon"}]})
    assert r.status_code == 200, r.text
    return r.json()


async def _po(db, d, harga, *, status="pending", unit="yard", quantity=100.0, dasar=100.0, dibuat="", **lain):
    doc = {"id": uid("po"), "po_number": uid("PO"), "entity_id": KSC, "status": status, "created_at": dibuat or now_iso(),
           "items": [{"product_id": d["m"], "quantity": quantity, "unit": unit, "price": harga, "quantity_base": dasar, "unit_base": "yard"}], **lain}
    await db.purchase_orders.insert_one(dict(doc))
    return doc


# ═══ 1. Mengisi ═══════════════════════════════════════════════════════════════════════════════════════════════════════
async def test_bahan_tanpa_harga_pokok_bisa_diisi_perkiraannya_lalu_ordernya_lahir(klien, kepala_admin, db, d):
    w = await warna(db, d, tarif=9500)
    pr = await _pr(klien, kepala_admin, d, w["v"])
    jalan = f"/api/purchase-requisitions/{pr['id']}/realize-makloon"
    r = await klien.post(jalan, headers=kepala_admin, json={"line_no": 1, "payload": {}})
    m, pesan = await _produk(db, d["m"]), r.json()["detail"]
    assert r.status_code == 400 and m["name"] in pesan and "HPP perkiraan" in pesan and "Master Produk" in pesan and "Admin" in pesan, r.text

    r = await _ubah(klien, kepala_admin, d["m"], hpp_perkiraan=15000)
    assert r.status_code == 200 and r.json()["hpp_perkiraan"] == 15000, r.text
    m = await _produk(db, d["m"])
    assert (m["hpp_perkiraan"], m.get("harga_pokok") or 0) == (15000, 0) and m["hpp_perkiraan_oleh"] and m["hpp_perkiraan_at"]
    log = await db.audit_logs.find_one({"action": "product_updated", "entity_id": d["m"]}, {"_id": 0}, sort=[("timestamp", -1)]) \
        or await db.audit_logs.find_one({"action": "product_updated"}, {"_id": 0})
    assert "hpp_perkiraan" in str(log)

    r = await klien.post(jalan, headers=kepala_admin, json={"line_no": 1, "payload": {}})
    assert r.status_code == 200, r.text
    mko = await db.makloon_orders.find_one({"pr_id": pr["id"]}, {"_id": 0})
    assert mko["approval_amount"] == 1000 * (15000 + 9500)
    # Hanya untuk penilaian: tidak ada jurnal, dan harga pokok barang tetap kosong.
    assert await db.journal_entries.count_documents({"lines.product_id": d["m"]}) == 0
    from services.costing_service import wac_for_product
    assert (await wac_for_product(d["m"], KSC, use_cache=False))["wac"] == 0


@pytest.mark.parametrize("isi", [{"harga_pokok": 11200}, {"hpp": 11200}, {"bukan_kolom": "x"}])
async def test_isian_yang_tidak_disimpan_ditolak_dengan_sebabnya(klien, kepala_admin, db, d, isi):
    lama = await _produk(db, d["m"])
    r = await _ubah(klien, kepala_admin, d["m"], description="baru", **isi)
    assert r.status_code == 400, r.text
    if "bukan_kolom" in isi:
        assert "bukan_kolom" in r.json()["detail"]
    else:
        assert "HPP perkiraan" in r.json()["detail"] and "penerimaan" in r.json()["detail"]
    assert await _produk(db, d["m"]) == lama   # tidak ada yang tersimpan sebagian


async def test_isian_yang_sama_dengan_yang_tersimpan_bukan_perubahan(klien, kepala_admin, db, d):
    """Layar yang mengirim balik seluruh baris barang tetap bisa menyimpan."""
    m = await _produk(db, d["m"])
    r = await _ubah(klien, kepala_admin, d["m"], **{**m, "description": "baru"})
    assert r.status_code == 200, r.text
    assert (await _produk(db, d["m"]))["description"] == "baru"


async def test_hanya_pemegang_izin_harga_pokok_dan_ubah_produk(klien, kepala_admin, db, d, monkeypatch):
    import dependencies
    asli = dependencies.has_permission

    async def tanpa_hpp(user, module, action):
        return False if (module, action) == ("nominal", "harga_pokok") else await asli(user, module, action)
    monkeypatch.setattr(dependencies, "has_permission", tanpa_hpp)
    r = await _ubah(klien, kepala_admin, d["m"], hpp_perkiraan=15000)
    assert r.status_code == 403 and not (await _produk(db, d["m"])).get("hpp_perkiraan"), r.text
    assert (await _ubah(klien, kepala_admin, d["m"], description="boleh")).status_code == 200


@pytest.mark.parametrize("nilai", [-1, "abc"])
async def test_angka_perkiraan_harus_sah(klien, kepala_admin, db, d, nilai):
    r = await _ubah(klien, kepala_admin, d["m"], hpp_perkiraan=nilai)
    assert r.status_code == 400 and not (await _produk(db, d["m"])).get("hpp_perkiraan"), r.text


async def test_barang_yang_sudah_punya_harga_pokok_nyata_tidak_diisi_perkiraan(klien, kepala_admin, db, d):
    await db.products.update_one({"id": d["m"]}, {"$set": {"harga_pokok": 20000, "hpp_perkiraan": 15000}})
    r = await _ubah(klien, kepala_admin, d["m"], hpp_perkiraan=16000)
    assert r.status_code == 409 and "harga pokok nyata" in r.json()["detail"], r.text
    assert (await _ubah(klien, kepala_admin, d["m"], hpp_perkiraan=0)).status_code == 200   # menghapusnya selalu boleh
    assert not (await _produk(db, d["m"])).get("hpp_perkiraan")


async def test_perkiraan_tersamar_bagi_yang_tidak_melihat_harga_pokok():
    from core_utils import strip_cost_fields
    from services.nominal import buang_hpp
    baris = {"id": "x", "hpp_perkiraan": 15000}
    assert "hpp_perkiraan" not in strip_cost_fields(baris, "warehouse") and "hpp_perkiraan" not in buang_hpp(baris, "/api/products/x")


# ═══ 2. Urutan sumber ═════════════════════════════════════════════════════════════════════════════════════════════════
async def test_urutan_sumber_harga(db, d):
    from services.costing_service import invalidate_wac_cache
    assert await _harga(db, d["m"]) == ("", 0)
    await db.products.update_one({"id": d["m"]}, {"$set": {"hpp_perkiraan": 15000}})
    assert await _harga(db, d["m"]) == ("perkiraan", 15000)
    k = {"id": uid("ctr"), "contract_type": "purchase", "partner_id": "sup", "product_id": d["m"], "tariff_basis": "yard", "tariff_rate": 17000,
         "status": "active", "entity_id": KSC, "created_at": "2026-01-02T00:00:00+00:00"}
    await db.supplier_contracts.insert_one(k)
    assert await _harga(db, d["m"]) == ("kontrak", 17000)
    await _po(db, d, 18000, dibuat="2026-02-01T00:00:00+00:00")
    assert await _harga(db, d["m"]) == ("po", 18000)   # yang terakhir
    await _po(db, d, 16500, dibuat="2026-01-01T00:00:00+00:00")
    assert await _harga(db, d["m"]) == ("po", 18000)
    await db.products.update_one({"id": d["m"]}, {"$set": {"harga_pokok": 19000}})
    invalidate_wac_cache()
    assert await _harga(db, d["m"]) == ("hpp", 19000)


async def test_po_yang_tidak_berlaku_bukan_sumber_harga(db, d):
    for st in ("cancelled", "rejected", "waiting_approval"):
        await _po(db, d, 1, status=st)
    await _po(db, d, 1, entity_id="ent_lain")
    assert await _harga(db, d["m"]) == ("", 0)
    # Perubahan harga yang belum disetujui belum berlaku: yang dibaca isi yang terakhir disetujui.
    po = await _po(db, d, 1, status="waiting_approval")
    baris = {"sku": (await _produk(db, d["m"]))["sku"], "quantity": 91.44, "unit": "meter", "price": 20000}
    await db.purchase_orders.update_one({"id": po["id"]}, {"$set": {"amendments": [{"snapshot_before": {"status_before": "pending", "items": [baris]}}]}})
    sumber, harga = await _harga(db, d["m"])   # PO lama: hanya punya potret ringkas
    assert sumber == "po" and harga == pytest.approx(20000 * 0.9144, abs=0.01)
    await db.purchase_orders.update_one({"id": po["id"]}, {"$set": {"isi_berlaku": {"items": [
        {"product_id": d["m"], "quantity": 100, "unit": "yard", "price": 18500, "quantity_base": 100}]}}})
    assert await _harga(db, d["m"]) == ("po", 18500)


async def test_harga_po_dan_kontrak_dibaca_per_satuan_dasar(db, d):
    await _po(db, d, 20000, unit="meter", quantity=91.44, dasar=100.0)
    sumber, harga = await _harga(db, d["m"])
    assert sumber == "po" and harga == pytest.approx(20000 * 0.9144, abs=0.01)
    await db.purchase_orders.delete_many({"items.product_id": d["m"]})
    await db.supplier_contracts.insert_one({"id": uid("ctr"), "contract_type": "purchase", "partner_id": "sup", "product_id": d["m"], "tariff_basis": "meter",
                                            "tariff_rate": 20000, "status": "active", "entity_id": KSC, "created_at": now_iso()})
    sumber, harga = await _harga(db, d["m"])
    assert sumber == "kontrak" and harga == pytest.approx(20000 * 0.9144, abs=0.01)


# ═══ 3. Perkiraan laba pesanan khusus ═════════════════════════════════════════════════════════════════════════════════
async def test_laba_dari_perkiraan_diberi_tanda_dan_tidak_menjadi_harga_pokok(klien, kepala_admin, db, d):
    from services.costing_service import invalidate_wac_cache
    w = await warna(db, d, tarif=9500)
    od = await pesanan(db, d, w, kunci=False)
    alamat = f"/api/special-orders/{od['id']}/pricing"
    p = (await klien.get(alamat, headers=kepala_admin)).json()
    assert p["cost_incomplete"] is True and p["cost_missing_product_id"] == d["m"] and not p["cost_estimated"]
    await db.products.update_one({"id": d["m"]}, {"$set": {"hpp_perkiraan": 15000}})
    p = (await klien.get(alamat, headers=kepala_admin)).json()
    assert (p["cost_price"], p["cost_incomplete"], p["cost_estimated"]) == (24500, False, True) and "perkiraan" in p["cost_note"]
    r = await klien.post(f"/api/special-orders/{od['id']}/lock-price", headers=kepala_admin, json={"unit_price": 40000})
    assert r.status_code == 200, r.text
    assert not (await _produk(db, w["v"])).get("harga_pokok")   # biaya perkiraan tidak jadi harga pokok SKU
    # Harga pokok nyata datang: perkiraannya berhenti dipakai, dan biaya pesanannya dihitung lagi.
    from services import od_biaya_service as odb
    await db.products.update_one({"id": d["m"]}, {"$set": {"harga_pokok": 20000}})
    invalidate_wac_cache()
    await odb.samakan_dengan_jalur(od["id"], od["items"][0]["id"], "makloon", {"name": "Uji", "email": "uji"})
    kini = (await db.special_orders.find_one({"id": od["id"]}, {"_id": 0}))["pricing"]
    assert (kini["cost_price"], bool(kini.get("cost_estimated"))) == (29500, False)
    assert (await _produk(db, w["v"]))["harga_pokok"] == 29500


async def test_panel_pesanan_menunjuk_barang_yang_perlu_diisi(klien, kepala_admin, db, d):
    w = await warna(db, d, tarif=9500)
    od = await pesanan(db, d, w)
    n = (await klien.get(f"/api/special-orders/{od['id']}/fulfillment", headers=kepala_admin)).json()["items"][0]
    assert n["bahan_tanpa_hpp"]["product_id"] == d["m"] and n["bahan_tanpa_hpp"]["template_id"] == d["tplm"]
    pr = await _pr(klien, kepala_admin, d, w["v"])
    r = await klien.get(f"/api/purchase-requisitions/{pr['id']}/makloon-prefill", headers=kepala_admin, params={"line_no": 1})
    assert r.status_code == 200 and r.json()["bahan_tanpa_hpp"]["product_id"] == d["m"], r.text
    await db.products.update_one({"id": d["m"]}, {"$set": {"hpp_perkiraan": 15000}})
    n = (await klien.get(f"/api/special-orders/{od['id']}/fulfillment", headers=kepala_admin)).json()["items"][0]
    assert not n["data_kurang"] and not n["bahan_tanpa_hpp"]


async def test_info_harga_pokok_untuk_formulir(klien, kepala_admin, db, d):
    await db.products.update_one({"id": d["m"]}, {"$set": {"hpp_perkiraan": 15000}})
    r = await klien.get(f"/api/products/{d['m']}/hpp-perkiraan", headers=kepala_admin)
    assert r.status_code == 200, r.text
    x = r.json()
    assert (x["hpp"], x["hpp_perkiraan"], x["sumber"], x["harga"], x["boleh_isi"]) == (0, 15000, "perkiraan", 15000, True)
    await _po(db, d, 18000)
    x = (await klien.get(f"/api/products/{d['m']}/hpp-perkiraan", headers=kepala_admin)).json()
    assert (x["sumber"], x["harga"], x["boleh_isi"]) == ("po", 18000, True) and "belum dipakai" in x["keterangan"]
