"""G2-C (SKM-17, SKM-18) — pemeriksa data tidak menuduh data yang benar, dan tidak lolos karena berhenti membaca."""
import sys
from pathlib import Path

import pytest

pytestmark = pytest.mark.anyio
AKAR = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(AKAR / "scripts"))
SAAT = "2026-12-17T01:24:10+00:00"


def _mutasi(i: str, **lain) -> dict:
    return {"id": i, "product_id": "p1", "warehouse_id": "w1", "owner_entity_id": "ent_ksc", "movement_type": "initial_stock",
            "quantity": 20.0, "timestamp": SAAT, **lain}


async def test_SKM18_mutasi_dihitung_semua(aplikasi):
    from integrity_gudang import periksa_mutasi
    from mongomock_motor import AsyncMongoMockClient
    db = AsyncMongoMockClient()["mutasi"]   # terpisah dari data awal aplikasi, yang punya mutasinya sendiri
    await db.products.insert_one({"id": "p1"})
    await db.warehouses.insert_one({"id": "w1"})
    await db.inventory_movements.insert_many(
        [_mutasi(f"a{i}", roll_id=f"r{i}") for i in range(40)]   # satu baris satu roll: bukan stok awal ganda
        + [_mutasi("pindah", movement_type="putaway", quantity=0.0), _mutasi("potong", movement_type="sample_cut", quantity=0.0)])
    r = await periksa_mutasi(db)
    assert (r["total"], r["awal"], r["ganda"], r["yatim"], r["nol"]) == (42, 40, [], [], 0) and not sum(r["waktu"].values()), r
    await db.inventory_movements.insert_many([
        _mutasi("ganda", roll_id="r7"), _mutasi("yatim", roll_id="x1", product_id="tidak_ada"),
        _mutasi("nol", movement_type="outbound_ship", quantity=0), _mutasi("t1", movement_type="manual_issue", timestamp=""),
        _mutasi("t2", movement_type="manual_issue", timestamp="2026-12-17T01:24:10"),
        _mutasi("t3", movement_type="manual_issue", timestamp="kemarin")])
    r = await periksa_mutasi(db)
    assert len(r["ganda"]) == 1 and "r7" in r["ganda"][0] and len(r["yatim"]) == 1 and r["nol"] == 1, r
    assert r["waktu"] == {"kosong": 1, "tanpa_zona": 1, "tak_terbaca": 1}


async def test_SKM16_pemeriksa_menunjuk_kerja_pesanan_mati(aplikasi, db):
    from integrity_gudang import periksa_turunan
    await db.sales_orders.insert_many([{"id": "so1", "number": "SO-1", "status": "cancelled"}, {"id": "so2", "number": "SO-2", "status": "picked"}])
    await db.inspections.insert_many([{"id": f"i{n}", "number": f"INS-{n}", "kind": "sales_order", "ref_doc_id": f"so{n}", "status": "draft"}
                                      for n in (1, 2)])
    await db.rfid_verify_sessions.insert_one({"id": "rvs1", "kind": "loading_check", "order_id": "so1", "status": "open"})
    v = await periksa_turunan(db)
    assert len(v) == 2 and all("SO-1" in x for x in v) and any("INS-1" in x for x in v), v


async def test_SKM18_batas_baca_yang_tercapai_dicatat():
    from integrity_gudang import jaga_batas

    class Kursor:
        async def to_list(self, length=None):
            return list(range(5))
    terpotong: list = []
    di_sini = Path(__file__).resolve().parent
    Kursor.to_list = jaga_batas(Kursor.to_list, terpotong, folder=di_sini)
    assert await Kursor().to_list(6) == await Kursor().to_list(None) == [0, 1, 2, 3, 4] and not terpotong
    assert len(await Kursor().to_list(5)) == 5
    assert len(terpotong) == 1 and Path(__file__).name in terpotong[0] and "batas 5" in terpotong[0]
    terpotong.clear()   # panggilan dari luar folder skrip (layanan yang membaca per halaman) tidak dinilai
    Kursor.to_list = jaga_batas(Kursor.__dict__["to_list"], terpotong, folder=di_sini / "lain")
    await Kursor().to_list(5)
    assert terpotong == []


@pytest.fixture
def pemeriksa(monkeypatch):
    import verify_data_integrity as v
    monkeypatch.setattr(v, "results", {"pass": 0, "fail": 0, "warn": 0})
    merah: list = []
    monkeypatch.setattr(v, "line", lambda tag, _w, msg, detail="": merah.append(f"{msg} {detail}") if tag == "FAIL" else None)
    return v, merah


async def test_SKM17_pr_yang_jadi_spk_makloon_tidak_dituduh(aplikasi, db, pemeriksa):
    v, merah = pemeriksa
    await db.makloon_orders.insert_one({"id": "mko1"})
    dasar = {"status": "converted", "items": [], "total_est_amount": 0}
    await db.purchase_requisitions.insert_one({**dasar, "id": "a", "number": "PR-1", "po_id": "", "makloon_order_ids": ["mko1"]})
    await v.layer_pr_invariants(db)
    assert merah == []
    await db.purchase_requisitions.insert_many([
        {**dasar, "id": "b", "number": "PR-2", "po_id": "po_hilang"}, {**dasar, "id": "c", "number": "PR-3"},
        {**dasar, "id": "d", "number": "PR-4", "makloon_order_ids": ["mko_hilang"]}])
    await v.layer_pr_invariants(db)
    assert len(merah) == 1 and all(n in merah[0] for n in ("PR-2", "PR-3", "PR-4")) and "PR-1" not in merah[0], merah


async def test_SKM17_amandemen_peristiwa_dan_lot_campur(aplikasi, db, pemeriksa):
    v, merah = pemeriksa
    dasar = {"status": "auto_applied", "impact": {"amount_before": 10}, "proposed_by_id": "u1", "refs": [{"rel": "amends"}], "policy_snapshot": {},
             "doc_type": "sales_order", "doc_id": "so_x"}
    await db.doc_amendments.insert_one({**dasar, "id": "1", "number": "AMD-1", "event": True, "reason_code": "fulfillment_decision",
                                        "reason_label": "Keputusan pemenuhan Admin Sales", "requires_approval": False})
    await v.layer_amendment_invariants(db)
    assert not [m for m in merah if "AMD-1" in m], merah
    await db.doc_amendments.insert_one({**dasar, "id": "2", "number": "AMD-2", "reason_code": "ngarang"})
    await v.layer_amendment_invariants(db)
    assert len([m for m in merah if "AMD-2" in m]) == 2, merah
    merah.clear()

    def so(i, campur, *alok):
        return {"id": i, "number": i, "status": "confirmed", "entity_id": "ent_ksc", "has_mixed_lot": campur,
                "items": [{"product_id": p} for p in dict(alok)],
                "allocations": [{"product_id": p, "lots": lots, "lot_mode": "mixed" if len(lots) > 1 else "single"} for p, lots in alok]}
    await db.sales_orders.insert_many([so("SO-BEDA-BARANG", False, ("a", ["L1"]), ("b", ["L2"])), so("SO-CAMPUR", True, ("a", ["L1", "L2"])),
                                       so("SO-SALAH", False, ("a", ["L1", "L2"]))])
    await v.layer_roll_invariants(db)
    campur = [m for m in merah if "has_mixed_lot" in m]
    assert len(campur) == 1 and "SO-SALAH" in campur[0] and "SO-BEDA-BARANG" not in campur[0] and "SO-CAMPUR" not in campur[0], merah


def test_SKM17_pemetaan_akun_bukan_pengaturan(aplikasi):
    import audit_config_wiring as acw
    kode = acw.code_keys({"a.py": 'x = await glm.resolve("aset.piutang_pelepasan", e)\ny = await value_of("tidak.terdaftar")'})
    assert set(kode) == {"tidak.terdaftar"}


async def test_SKM17_jadwal_otomatis_menunjuk_pesanannya(aplikasi, db):
    import inspect

    from services import billing_schedule_service as bss
    sumber = inspect.getsource(bss._sync_order)
    assert "safe_link" in sumber and sumber.index("_buat_jadwal") < sumber.index("safe_link")


async def test_SKM17_angka_pesanan_aktif_sama_dengan_daftar(klien, db, kepala_admin):
    """Beranda dulu menghitung pesanan sample yang tidak ada di daftar Pesanan."""
    h = {**kepala_admin, "X-Entity-Id": "ent_ksc"}
    dulu = (await klien.get("/api/dashboard", headers=h)).json()["metrics"]["active_orders"]
    for i, jenis in enumerate(("regular", "sample", "sample")):
        await db.sales_orders.insert_one({"id": f"so_g2c_{i}", "number": f"SO-G2C-{i}", "entity_id": "ent_ksc", "order_type": jenis,
                                          "status": "waiting_approval", "items": [], "created_at": "2026-12-01T00:00:00+00:00"})
    kini = (await klien.get("/api/dashboard", headers=h)).json()["metrics"]["active_orders"]
    j = (await klien.get("/api/sales-orders", headers=h)).json()
    daftar = [o for o in (j if isinstance(j, list) else j["items"]) if o["status"] not in ("done", "cancelled", "expired")]
    assert kini == dulu + 1 == len(daftar)


async def test_SKM17_baris_sample_belum_dipotong_bukan_backorder(aplikasi, db, pemeriksa):
    """Sample dipotong dari roll yang dipindai, tidak dicadangkan. Yang belum dipotong wajib nol; yang lain tetap dinilai."""
    v, merah = pemeriksa
    dasar = {"sku": "S1", "base_quantity": 5.0, "reserved_qty": 0.0, "backorder_qty": 0.0}

    def so(n, **baris):
        return {"id": f"so_sample{n}", "number": f"SOS-{n}", "status": "approved", "entity_id": "ent_ksc", "items": [{**dasar, **baris}]}
    await db.sales_orders.insert_one(so(1, is_sample=True, sample_cut_status="requested"))
    await db.sales_orders.insert_one(so(2, is_sample=True, sample_cut_status="cut", reserved_qty=5.0))
    await v.layer_backorder_invariants(db)
    assert merah == []
    await db.sales_orders.insert_many([so(3), so(4, is_sample=True, sample_cut_status="requested", reserved_qty=2.0),
                                       so(5, is_sample=True, sample_cut_status="cut")])
    await v.layer_backorder_invariants(db)
    assert len(merah) == 1 and all(f"SOS-{n}" in merah[0] for n in (3, 4, 5)) and "3 item" in merah[0], merah


async def test_SKM17_kontrak_payung_dinilai_dari_batas_nilainya(aplikasi, db, pemeriksa):
    v, merah = pemeriksa

    def po(n, **k):
        return {"id": f"po{n}", "po_number": f"PO-{n}", "po_type": "blanket", "status": "active", "total_amount": 500.0, "grand_total": 500.0,
                "contract_items": [{"product_id": "p1", "contract_qty": 5}], "contract_value_cap": 500.0, **k}
    await db.purchase_orders.insert_one(po(1))
    await v.layer2_db_invariants(db)
    assert not [m for m in merah if m.startswith("PO:")], merah
    await db.purchase_orders.insert_many([po(2, contract_value_cap=400.0), po(3, contract_items=[]), po(4, po_type="")])
    await v.layer2_db_invariants(db)
    total = [m for m in merah if m.startswith("PO:") and "total_amount" in m]
    assert len(total) == 1 and all(f"PO-{n}" in total[0] for n in (2, 3, 4)) and "PO-1" not in total[0], merah
