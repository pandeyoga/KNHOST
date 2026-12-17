"""RQC-T8 (perbaikan review) — "Terapkan nasib" yang berhenti di tengah bisa dilanjutkan tanpa kehilangan koreksi
panjang atau potongan roll, keputusan terkunci begitu langkah dimulai, dan pembalikan penyelesaian ditolak sesudah nasib
dimulai.

Dunia sintetis per uji (`_retur_qc2`): retur qc2 `credit_settled` satu roll utuh karantina retur BERNILAI (biaya 30.000,
grade jual A, harga daftar 50.000) + baris SPK QC retur ber-grade dengan usulan qc2. Kegagalan disuntik di tengah
langkah.

Hitung tangan:
  U13 dinilai 10 yd, QC 9 → kurang 1 × 30.000 = 30.000 (tepat SATU jurnal, sesudah dilanjutkan); selisih rekonsiliasi
      persediaan PT tidak bergeser (roll −30.000, buku besar −30.000).
  U14 120 yd potong 10–20 BS, potongan baik grade B: baik 10 yd → 50.000 × 30 % = 15.000/yd → 150.000; BS 10 yd →
      45.000 dibatasi 30.000 → 300.000; baik 100 yd → 1.500.000; Σ 1.950.000 (satu penurunan nilai per potongan).
"""
import uuid
from typing import Any, Dict, Tuple

import pytest
from fastapi import HTTPException

from core_utils import now_iso
from pembantu import jurnal_dari
from pembantu_rqc import KSC, akun_jurnal, balik

ADMIN = "admin@kainnusantara.id"
STOK_A = {"fate": "stok", "grade": "A", "cut_from": None, "cut_to": None, "cut_treatment": "", "cause": "pengiriman",
          "finding": ""}
POTONG_B = {"fate": "potong", "grade": "B", "cut_from": 10.0, "cut_to": 20.0, "cut_treatment": "bs", "cause": "pemasok",
            "finding": ""}
TERKUNCI = ("Nasib roll {roll} sudah mulai diterapkan (Masuk stok) — usulan tidak bisa diubah lagi. Tekan Terapkan "
            "nasib tanpa koreksi untuk meneruskan.")
SUDAH_NASIB = "Penyelesaian tidak bisa dibalik otomatis: roll {roll} sudah diberi nasib QC. Koreksi lewat jurnal."


async def _retur_qc2(db, panjang: float, aktual: float, usulan: Dict[str, Any]) -> Tuple[str, Dict[str, Any]]:
    t = uuid.uuid4().hex[:6]
    pid, rid, rl, spk = f"prd_rqc8c_{t}", f"sret_rqc8c_{t}", f"roll_rqc8c_{t}", f"insp_rqc8c_{t}"
    await db.products.insert_one({"id": pid, "sku": f"RQC8C-{t}", "name": "Kain Uji RQC8c", "base_unit": "yard",
                                  "price": 50_000.0, "status": "active", "is_active": True, "created_at": now_iso()})
    roll = {"id": rl, "roll_no": f"RQC8C-{t}", "product_id": pid, "warehouse_id": f"wh_rqc8c_{t}",
            "owner_entity_id": KSC, "unit": "yard", "status": "quarantine", "grade": "A", "length": panjang,
            "length_initial": panjang, "length_remaining": panjang, "unit_cost": 30_000.0, "base_unit_cost": 30_000.0,
            "rfid_tag_id": None, "origin_type": "return", "return_id": rid, "created_at": now_iso(),
            "return_intake": {"return_id": rid, "source_roll_id": rl, "state": "valued", "mode": "whole",
                              "valued_qty": panjang},
            "return_history": [{"return_id": rid, "grade_before": "A", "grade_after": "A", "at": now_iso()}]}
    await db.inventory_rolls.insert_one(dict(roll))
    await db.inspections.insert_one({"id": spk, "kind": "return_customer", "ref_doc_type": "sales_return",
                                     "ref_doc_id": rid, "status": "in_progress", "created_at": now_iso(),
                                     "lines": [{"id": f"ln_{t}", "roll_id": rl, "roll_no": roll["roll_no"],
                                                "grade_after": usulan["grade"], "actual_qty": aktual, "qc2": usulan}]})
    await db.sales_returns.insert_one({
        "id": rid, "number": f"RJ/RQC8C/{t}", "flow": "qc2", "status": "credit_settled", "entity_id": KSC,
        "customer_id": "", "customer_name": "Toko Uji", "order_id": "", "inspection_id": spk, "created_at": now_iso(),
        "settlements": [{"id": f"rs_{t}", "status": "done"}],
        "roll_locations": {rl: {"stage": "arrived", "warehouse_id": roll["warehouse_id"], "is_qc_area": True}},
        "items": [{"product_id": pid, "product_name": "Kain Uji RQC8c", "quantity_returned": panjang, "unit": "yard",
                   "roll_ids": [rl], "roll_qtys": {rl: panjang}}]})
    return rid, roll


async def _admin(db) -> Dict[str, Any]:
    return await db.users.find_one({"email": ADMIN}, {"_id": 0})


async def _selisih() -> float:
    from services import gl_service as gl
    return (await gl.inventory_reconciliation([KSC]))["rows"][0]["difference"]


# ═══ U13 — koreksi panjang yang berhenti sesudah panjang roll ditulis → dilanjutkan, satu jurnal, rekon tetap ════════
async def test_RQC8_U13_koreksi_panjang_dilanjutkan(klien, sesi, db, monkeypatch):
    from services import return_qc2_nasib as nasib
    rid, roll = await _retur_qc2(db, 10.0, 9.0, STOK_A)
    admin, awal = await _admin(db), await _selisih()
    asli, sisa = nasib._rebuild, {"n": 1}

    async def _gagal_sekali(r):
        if sisa["n"]:
            sisa["n"] -= 1
            raise RuntimeError("uji: saldo gudang gagal dibangun")
        return await asli(r)
    monkeypatch.setattr(nasib, "_rebuild", _gagal_sekali)
    with pytest.raises(HTTPException) as ei:
        await nasib.apply_fate(rid, roll["id"], admin)
    assert ei.value.status_code == 409 and "berhenti di tengah" in ei.value.detail, ei.value.detail
    f = await db.return_roll_fates.find_one({"id": f"{rid}:{roll['id']}"}, {"_id": 0})
    harap = ("failed", "started", 10, 30_000)
    assert (f["status"], f["steps"]["adjust"], f["qty_valued"], f["adjust_amount"]) == harap, f
    assert (await db.inventory_rolls.find_one({"id": roll["id"]}, {"_id": 0}))["length_remaining"] == 9
    # keputusan terkunci begitu langkah dimulai: koreksi usulan ditolak tanpa tulisan
    with pytest.raises(HTTPException) as ei:
        await nasib.apply_fate(rid, roll["id"], admin, override={"fate": "buang"})
    assert ei.value.status_code == 409 and ei.value.detail == TERKUNCI.format(roll=roll["roll_no"]), ei.value.detail
    # pembalikan penyelesaian ditolak walau nasib belum `done`
    r = await balik(klien, await sesi(ADMIN), rid)
    assert r.status_code == 409 and r.json()["detail"] == {
        "code": "PEMBALIKAN_SUDAH_ADA_NASIB", "message": SUDAH_NASIB.format(roll=roll["roll_no"])}, r.text
    f = await nasib.apply_fate(rid, roll["id"], admin)   # dilanjutkan: potret qty dinilai tetap 10
    assert (f["status"], f["steps"]["adjust"], f["qty_valued"], f["adjust_amount"], f["adjust_gl_status"]) == (
        "done", "done", 10, 30_000, "posted"), f
    [je] = await jurnal_dari("return_qc_qty_adjust", f["id"])
    assert akun_jurnal(je) == {"5-9500": (30_000, 0), "1-1300": (0, 30_000)}, je
    assert await db.inventory_movements.count_documents({"fate_id": f["id"], "movement_type": "return_qc_adjust"}) == 1
    assert (await db.inventory_rolls.find_one({"id": roll["id"]}, {"_id": 0}))["status"] == "available"
    assert await _selisih() == awal


# ═══ U14 — potong yang berhenti di penurunan nilai → potongan utuh, dilanjutkan, satu penurunan per potongan ═════════
async def test_RQC8_U14_potong_dilanjutkan(db, paksa_jurnal_gagal):
    from services import return_qc2_nasib as nasib
    rid, roll = await _retur_qc2(db, 120.0, 120.0, POTONG_B)
    admin = await _admin(db)
    async with paksa_jurnal_gagal("sisip", entity_id=KSC, source_type="return_grade_impairment") as gagal:
        with pytest.raises(HTTPException) as ei:
            await nasib.apply_fate(rid, roll["id"], admin)
    assert len(gagal) == 1 and ei.value.status_code == 409, ei.value.detail
    f = await db.return_roll_fates.find_one({"id": f"{rid}:{roll['id']}"}, {"_id": 0})
    assert (f["status"], f["steps"]["split"]) == ("failed", "started"), f
    [e] = (await db.sales_returns.find_one({"id": rid}, {"_id": 0}))["cutloss"]
    potong = e["split"]["pieces"]   # semua potongan sudah tertulis sebelum nilai potongan
    assert e["split"]["status"] == "done" and [p["qty"] for p in potong] == [10, 10, 100], e["split"]
    panjang = [(await db.inventory_rolls.find_one({"id": p["roll_id"]}, {"_id": 0}))["length_remaining"]
               for p in potong]
    assert panjang == [10, 10, 100], panjang
    f = await nasib.apply_fate(rid, roll["id"], admin)   # dilanjutkan: nilai potongan saja, tanpa pecah ulang
    assert (f["status"], f["steps"]["split"], f["impairment_amount"]) == ("done", "done", 1_950_000), f
    hasil = [(p["grade"], p["status"], p["impairment_amount"]) for p in f["split"]["pieces"]]
    assert hasil == [("B", "available", 150_000), ("BS", "available", 300_000), ("B", "available", 1_500_000)], hasil
    for p, biaya in zip(f["split"]["pieces"], (15_000, 0, 15_000)):
        assert (await db.inventory_rolls.find_one({"id": p["roll_id"]}, {"_id": 0}))["unit_cost"] == biaya, p
        assert len(await jurnal_dari("return_grade_impairment", f"{rid}:{p['roll_id']}")) == 1, p
    assert await db.return_grade_impairments.count_documents({"return_id": rid}) == 3
    assert await db.inventory_rolls.count_documents({"cutloss_piece.return_id": rid}) == 3
