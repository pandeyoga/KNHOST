"""G1-I (X1-17) — mode adaptasi PT = "tanpa jurnal dulu" (A-1) di SEMUA pintu turun nilai BS dan opname, bukan hanya
"Ubah data roll". Dulu ganti grade, menu Barang BS, turun nilai manual, dan opname tetap menulis jurnal persediaan untuk
barang yang belum pernah dibukukan; saldo awal PT itu lalu tidak bisa diposting.

Angka hitungan tangan (langkah ulang X1): roll Kanda 51/52/53 yd × Rp20.000 → dulu jurnal turun nilai
51×20.000 + 52×20.000 + 53×20.000 = 1.020.000 + 1.040.000 + 1.060.000 = 3.120.000; kini 0 jurnal. PT berjurnal (KSC)
tidak berubah.
"""
from __future__ import annotations

import uuid
from typing import Any, Dict

import pytest

from pembantu import AKTOR_UJI
from pembantu_bsk import produk, roll, uid

pytestmark = pytest.mark.anyio

KSC, KANDA = "ent_ksc", "ent_kanda"
ALASAN = "Belang warna di tengah roll"


@pytest.fixture(scope="module")
async def adaptasi_kanda(aplikasi):
    from services import config_resolver
    await config_resolver.set_value("inventory.mode_adaptasi", True, scope_type="entity", scope_id=KANDA,
                                    reason="uji G1-I mode adaptasi", actor="uji")
    return KANDA


async def _ganti_grade(rid: str) -> None:
    from services import grade_service
    await grade_service.set_roll_grade(rid, "BS", source="manager_override", reason=ALASAN,
                                       actor={"id": "usr_admin", "name": "Admin", "role": "admin"})


async def _menu_bs(rid: str) -> None:
    from services import bs_regrade
    await bs_regrade.turunkan_ke_bs(roll_ids=[rid], hasil="roll", alasan=ALASAN, kunci=uid("k"), actor=AKTOR_UJI)


async def _nilai_manual(rid: str) -> None:
    from services import bs_regrade
    await bs_regrade.turunkan_nilai_manual(roll_ids=[rid], alasan=ALASAN, kunci=uid("k"), actor=AKTOR_UJI)


async def _jurnal_roll(db, rid: str) -> list:
    dok = await db.bs_penurunan_nilai.find({"roll_id": rid}, {"_id": 0, "id": 1}).to_list(10)
    return await db.journal_entries.find({"source_type": "bs_penurunan_mutu",
                                          "source_id": {"$in": [d["id"] for d in dok]}}, {"_id": 0}).to_list(10)


@pytest.mark.parametrize("pintu,grade,panjang", [(_ganti_grade, "A", 51), (_menu_bs, "A", 52),
                                                 (_nilai_manual, "BS", 53)])
async def test_U1_turun_nilai_tanpa_jurnal(db, adaptasi_kanda, pintu, grade, panjang):
    r = await roll(db, KANDA, grade, panjang, 20_000.0)
    await pintu(r["id"])
    rr = await db.inventory_rolls.find_one({"id": r["id"]}, {"_id": 0})
    assert (rr["grade"], rr["unit_cost"]) == ("BS", 0.0), rr
    (d,) = await db.bs_penurunan_nilai.find({"roll_id": r["id"]}, {"_id": 0}).to_list(5)
    assert (d["selisih"], d["status"], d["gl_status"], d["tanpa_jurnal"]) == (
        panjang * 20_000.0, "done", "not_required", True)
    assert await _jurnal_roll(db, r["id"]) == []
    assert rr["bs_nilai_turun_tanpa_jurnal"] is True   # bisa ditelusuri saat saldo awal


@pytest.mark.parametrize("pintu,grade", [(_ganti_grade, "A"), (_menu_bs, "A"), (_nilai_manual, "BS")])
async def test_U2_pt_biasa_tetap_berjurnal(db, adaptasi_kanda, pintu, grade):
    r = await roll(db, KSC, grade, 51, 20_000.0)
    await pintu(r["id"])
    (je,) = await _jurnal_roll(db, r["id"])
    assert {(b["account_code"], b["debit"], b["credit"]) for b in je["lines"]} == {
        ("5-9600", 1_020_000.0, 0.0), ("1-1300", 0.0, 1_020_000.0)}


async def test_U3_mode_tak_terbaca_tidak_diam_diam_berjurnal(db, adaptasi_kanda, monkeypatch):
    from fastapi import HTTPException
    from services import adaptasi_service

    async def _rusak(entity_id):
        raise HTTPException(status_code=503, detail="Pengaturan mode adaptasi belum terbaca.")
    r = await roll(db, KANDA, "A", 10, 20_000.0)
    monkeypatch.setattr(adaptasi_service, "mode_aktif_ketat", _rusak)
    with pytest.raises(HTTPException) as e:
        await _menu_bs(r["id"])
    assert e.value.status_code == 503
    rr = await db.inventory_rolls.find_one({"id": r["id"]}, {"_id": 0})
    assert (rr["grade"], rr["unit_cost"]) == ("A", 20_000.0) and await _jurnal_roll(db, r["id"]) == []


# ═══ Opname ══════════════════════════════════════════════════════════════════════════════════════════════════════════
async def _gudang(db, ent: str) -> Dict[str, Any]:
    t = uuid.uuid4().hex[:6]
    wh = {"id": f"wh_g1i_{t}", "code": f"GI-{t}", "name": f"Gudang Uji G1-I {t}", "roles": ["storage"],
          "sharing_mode": "shared", "entity_ids": [], "active": True, "is_active": True,
          "zones": [{"id": f"zone_g1i_{t}", "name": "Zona", "code": "Z", "racks": [
              {"id": f"rack_g1i_{t}", "name": "Rak", "code": "R",
               "bins": [{"id": f"bin_g1i_{t}", "code": f"A-{t}", "name": "A"}]}]}]}
    await db.warehouses.insert_one(dict(wh))
    return {"id": wh["id"], "bin": f"bin_g1i_{t}", "kode": f"A-{t}"}


async def _ok(r) -> Dict[str, Any]:
    assert r.status_code == 200, r.text
    return r.json()


async def _opname_roll(db, klien, h, ent: str) -> Dict[str, Any]:
    """Opname per roll lewat API: roll 50 yd terukur 48 (−2), roll 30 yd hilang, satu roll tak dikenal 10 yd; Rp20.000."""
    g = await _gudang(db, ent)
    pid = await produk(db, "Kain Opname G1-I")
    lain = {"product_id": pid, "warehouse_id": g["id"], "bin_id": g["bin"], "bin_code": g["kode"]}
    kurang, hilang = await roll(db, ent, "A", 50, 20_000.0, **lain), await roll(db, ent, "A", 30, 20_000.0, **lain)
    s = await _ok(await klien.post("/api/cycle-count/sessions", headers=h, json={"warehouse_id": g["id"],
                                                                                "name": "Opname G1-I"}))
    url = f"/api/cycle-count/sessions/{s['id']}"
    await _ok(await klien.post(f"{url}/roll-scope", headers=h, json={"node_id": ""}))
    await _ok(await klien.post(f"{url}/roll-scans", headers=h, json={"code": kurang["roll_no"], "bin_id": g["bin"],
                                                                     "measured_qty": 48}))
    asing = await _ok(await klien.post(f"{url}/roll-scans", headers=h, json={
        "code": f"ASING-{uid('x')}", "bin_id": g["bin"], "measured_qty": 10}))
    await _ok(await klien.post(f"{url}/roll-missing-recount", headers=h, json={"roll_id": hilang["id"]}))
    akhir = await _ok(await klien.post(f"{url}/roll-finalize", headers=h, json={
        "reason": "Opname selesai dihitung", "zero_cost_reason": "biaya acuan dicek",
        "new_rolls": [{"scan_id": asing["scan"]["id"], "product_id": pid, "owner_entity_id": ent, "qty": 10}]}))
    return {"sesi": s["id"], "kurang": kurang["id"], "hilang": hilang["id"], "akhir": akhir, "gudang": g["id"]}


async def _jurnal_sesi(db, sid: str) -> list:
    return await db.journal_entries.find({"source_type": "cycle_count_variance", "source_id": {"$regex": f"^{sid}:"}},
                                         {"_id": 0}).to_list(20)


async def test_U4_opname_per_roll_tanpa_jurnal(db, klien, sesi, adaptasi_kanda):
    h = await sesi("admin@kainnusantara.id", entitas=KANDA)
    o = await _opname_roll(db, klien, h, KANDA)
    # Stok tetap terkoreksi: 50 → 48, roll hilang keluar, roll temuan 10 yd masuk = 58 yd.
    rolls = await db.inventory_rolls.find({"warehouse_id": o["gudang"]}, {"_id": 0}).to_list(10)
    assert {r["id"]: r["length_remaining"] for r in rolls}[o["kurang"]] == 48
    assert next(r for r in rolls if r["id"] == o["hilang"])["status"] == "consumed"
    assert sum(r["length_remaining"] for r in rolls) == 58
    assert await _jurnal_sesi(db, o["sesi"]) == []
    mutasi = await db.inventory_movements.find({"warehouse_id": o["gudang"]}, {"_id": 0}).to_list(20)
    assert sorted(m["quantity"] for m in mutasi) == [-30, -2, 10] and all(m["adaptasi"] is True for m in mutasi), mutasi
    dok = await db.cycle_count_sessions.find_one({"id": o["sesi"]}, {"_id": 0, "roll_count": 1})
    hasil = [x["adjustment"] for x in dok["roll_count"]["scans"]] + list(dok["roll_count"]["missing_adjustments"].values())
    assert len(hasil) == 3 and all(a["tanpa_jurnal"] is True and a["journal_id"] is None for a in hasil), hasil


async def test_U5_opname_per_roll_pt_biasa_berjurnal(db, klien, sesi, adaptasi_kanda):
    o = await _opname_roll(db, klien, await sesi("admin@kainnusantara.id", entitas=KSC), KSC)
    # −2 yd = 40.000; hilang 30 yd = 600.000; temuan 10 yd × 20.000 = 200.000.
    assert sorted(j["total_debit"] for j in await _jurnal_sesi(db, o["sesi"])) == [40_000.0, 200_000.0, 600_000.0]
    mutasi = await db.inventory_movements.find({"warehouse_id": o["gudang"]}, {"_id": 0}).to_list(20)
    assert not any(m.get("adaptasi") for m in mutasi)


@pytest.mark.parametrize("ent,jurnal", [(KANDA, 0), (KSC, 2)])
async def test_U6_opname_per_baris(db, adaptasi_kanda, ent, jurnal):
    from services import stock_count_service as scs
    r = await roll(db, ent, "A", 50, 20_000.0)
    s = {"id": uid("cc"), "warehouse_id": r["warehouse_id"], "name": "Opname baris"}
    for kunci, diff in (("kurang", -5.0), ("lebih", 3.0)):
        adj = await scs.apply_line(s, {"id": kunci, "product_id": r["product_id"], "owner_entity_id": ent, "bin_id": ""},
                                   diff, "uji", "")
        assert adj["status"] == "applied" and bool(adj.get("tanpa_jurnal")) is (jurnal == 0), adj
        assert bool(adj["journal_id"]) is (jurnal > 0)
    sisa = await db.inventory_rolls.find({"product_id": r["product_id"]}, {"_id": 0}).to_list(5)
    assert sum(x["length_remaining"] for x in sisa) == 48     # 50 − 5 + 3
    assert len(await _jurnal_sesi(db, s["id"])) == jurnal
