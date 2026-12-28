"""G3-B — kartu roll di HP gudang: satu pindai, semua tindakan yang boleh; dan jumlah pekerjaan di menu HP."""
from __future__ import annotations

import pytest

from core_utils import now_iso
from pembantu import pt_uji

pytestmark = pytest.mark.anyio

KSC, CST = "ent_ksc", "ent_uji_hcst"
WH, LAIN = "wh_uji_hp", "wh_uji_hp2"


def roll(rid: str, ent: str = KSC, **kw) -> dict:
    return {"id": rid, "roll_no": rid.upper(), "product_id": "prod_hp", "lot": "LOT-HP", "owner_entity_id": ent, "entity_id": ent,
            "warehouse_id": WH, "bin_id": "b_hp_1", "status": "available", "length_initial": 50.0, "length_remaining": 50.0,
            "length_reserved": 0.0, "unit": "yard", "unit_cost": 12345.0, "base_unit_cost": 12345.0, "created_at": now_iso(),
            "updated_at": now_iso(), **kw}


@pytest.fixture(scope="module")
async def uji(db, akun, sesi):
    await pt_uji("HCST")
    for wid in (WH, LAIN):
        await db.warehouses.insert_one({"id": wid, "name": f"Gudang {wid[-3:]}", "code": wid, "active": True, "sharing_mode": "shared",
                                        "entity_ids": [], "zones": [{"id": "z1", "name": "Zona A", "racks": [{"id": "r1", "name": "Rak 1",
                                                                     "bins": [{"id": "b_hp_1", "code": "A-01"}]}]}]})
    await db.products.insert_one({"id": "prod_hp", "sku": "HP-1", "name": "Kain HP", "base_unit": "yard", "unit": "yard", "active": True})
    await db.inventory_rolls.insert_many([
        roll("rl-bebas"), roll("rl-ptlain", CST),
        roll("rl-pesan", status="reserved", reserved_ref={"type": "sales_order", "id": "so_hp", "number": "SO-HP"}),
        roll("rl-jalan", status="in_transit_transfer", warehouse_id=LAIN, bin_id=None, transfer_ref={"id": "trf_hp"}),
        roll("rl-tahan", status="blocked", hold={"held": True, "reason": "noda di tepi kain", "prev_status": "available"}),
        roll("rl-karantina", status="quarantine")])
    await db.warehouse_transfers.insert_one({"id": "trf_hp", "code": "TRF-HP", "status": "dispatched", "entity_id": KSC,
                                             "source_warehouse_id": LAIN, "dest_warehouse_id": WH, "items": [{"product_id": "prod_hp"}]})
    await db.wms_tasks.insert_many([
        {"id": "tk_ambil", "flow_type": "outbound", "status": "created", "entity_id": KSC, "order_id": "so_hp", "order_number": "SO-HP",
         "product_id": "prod_hp", "warehouse_id": WH, "quantity": 50, "unit": "yard", "created_at": now_iso()},
        {"id": "tk_terima", "flow_type": "inbound", "status": "waiting_goods", "entity_id": CST, "po_number": "PO-HP",
         "product_id": "prod_hp", "warehouse_id": WH, "expected_qty": 240, "unit": "yard", "created_at": now_iso()},
        {"id": "tk_qc", "flow_type": "inbound", "status": "qc_pending", "entity_id": KSC, "po_number": "PO-QC",
         "product_id": "prod_hp", "warehouse_id": WH, "expected_qty": 10, "unit": "yard", "created_at": now_iso()}])
    return {"staf": await sesi(await akun("warehouse", entitas=(KSC,))), "admin": await sesi(await akun("warehouse_admin", entitas=(KSC,))),
            "sales": await sesi(await akun("sales", entitas=(KSC,)))}


async def _kartu(klien, h, code, **p):
    r = await klien.get("/api/wms/hp/kartu-roll", params={"code": code, **p}, headers=h)
    assert r.status_code == 200, r.text[:300]
    return r.json()


def _kunci(k):
    return {t["key"] for t in k["tindakan"] if t["boleh"]}


async def test_roll_bebas_punya_semua_tindakan(klien, uji):
    k = await _kartu(klien, uji["staf"], "RL-BEBAS")
    assert k["gudang"] and k["rak"] == "A-01" and k["product_name"] == "Kain HP"
    assert {"rak", "transfer", "tahan", "cetak", "riwayat", "bs"} <= _kunci(k)
    assert "lepas" not in _kunci(k) and "12345" not in str(k), "harga pokok tidak ikut"


async def test_roll_pt_lain_di_gudang_yang_sama(klien, uji):
    assert "rak" in _kunci(await _kartu(klien, uji["staf"], "RL-PTLAIN"))


async def test_roll_pesanan_menawarkan_ambil_dan_menjelaskan_yang_tertutup(klien, uji):
    k = await _kartu(klien, uji["staf"], "RL-PESAN")
    assert "ambil" in _kunci(k) and "rak" in _kunci(k)
    assert "tahan" in _kunci(k), "PP-06 (PG-924) — roll sobek di rak bisa ditahan walau sudah dipesan; pesanannya diganti roll lain"
    baik = next(t for t in k["tindakan"] if t["key"] == "perbaikan") if any(t["key"] == "perbaikan" for t in k["tindakan"]) else None
    transfer = next((t for t in k["tindakan"] if t["key"] == "transfer"), None)
    assert all("SO-HP" in t["alasan"] for t in (baik, transfer) if t and not t["boleh"])
    assert next(t for t in k["tindakan"] if t["key"] == "ambil")["ref"]["id"] == "tk_ambil"


async def test_roll_dalam_perjalanan_menawarkan_terima(klien, uji):
    k = await _kartu(klien, uji["staf"], "RL-JALAN")
    assert next(t for t in k["tindakan"] if t["key"] == "terima_transfer")["ref"]["id"] == "trf_hp"
    assert "rak" not in _kunci(k)


async def test_lepas_tahanan_hanya_yang_berizin(klien, uji):
    assert "lepas" not in _kunci(await _kartu(klien, uji["staf"], "RL-TAHAN"))
    assert "lepas" in _kunci(await _kartu(klien, uji["admin"], "RL-TAHAN"))


async def test_kode_asing_ditolak_dengan_kalimat_jelas(klien, uji):
    r = await klien.get("/api/wms/hp/kartu-roll", params={"code": "XX-TIDAK-ADA"}, headers=uji["staf"])
    assert r.status_code == 404 and "Tidak ada roll dengan nomor" in r.text


async def test_ringkas_menghitung_yang_perlu_dikerjakan(klien, uji):
    r = await klien.get("/api/wms/hp/ringkas", headers=uji["staf"])
    assert r.status_code == 200, r.text[:300]
    j = r.json()["jumlah"]
    dasar = (await klien.get("/api/wms/tasks", params={"jenis": "inbound"}, headers=uji["staf"])).json()
    tunggu = [t for t in dasar if t["status"] not in ("qc_pending", "qc_rejected", "escalated")]
    assert j["inbound"] == len(tunggu) >= 1
    assert j["outbound"] >= 1 and j["transfer"] >= 1
    assert "keluar_kas" not in j


async def test_ringkas_dan_kartu_butuh_izin_gudang(klien, uji, peran_tanpa_acuan, akun, sesi):
    peran = await peran_tanpa_acuan({"product": ["view"]})
    h = await sesi(await akun(peran))
    for jalur in ("kartu-roll?code=RL-BEBAS", "ringkas"):
        assert (await klien.get(f"/api/wms/hp/{jalur}", headers=h)).status_code == 403
