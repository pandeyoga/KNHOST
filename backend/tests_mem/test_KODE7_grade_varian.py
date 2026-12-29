"""KODE Task 7 (keputusan pemilik 22 Des, P-12/P-13) — grade hanya lewat kode: ganti grade roll = PINDAH VARIAN grade,
label tanpa tulisan "Grade …" bila kodenya membawa grade (`services/grade_variant_service.py`,
`grade_service.set_roll_grade`, `rfid_label_template.grade_tertulis`).

    python -m pytest backend/tests_mem/test_KODE7_grade_varian.py -n 0 -q

Induk berkode baru dibuat lewat API (kategori `K7 Kain` = `KT`, pemasok `KSA`, PT KSC = `ST`); roll lewat
`create_inbound_roll` di gudang uji ber-rak. Grade diubah lewat layar (override, Ubah data) atau pintu layanan.
"""
import asyncio
import uuid
from typing import Any, Dict, List

import pytest

from pembantu import AKTOR_UJI
from services.book_date import tanggal_buku

pytestmark = pytest.mark.anyio

KSC = "ent_ksc"
SUP = "sup_k7_ksa"
KAT = "K7 Kain"
YY = tanggal_buku()[2:4]
ALASAN = "regrade QC ulang di gudang"


def _id(awal: str) -> str:
    return f"{awal}_k7{uuid.uuid4().hex[:8]}"


@pytest.fixture(scope="module")
async def master(db):
    await db.product_categories.insert_one({"id": "cat_k7", "code": "K7 KAIN", "name": KAT, "kode2": "KT",
                                            "base_unit": "meter", "status": "active", "sort_order": 97})
    await db.suppliers.insert_one({"id": SUP, "code": "SUP-K7001", "name": "Pemasok KSA K7", "kode_singkat": "KSA",
                                   "status": "active"})
    return True


def _warna(*labels):
    return {"key": "color", "label": "Warna", "options": [{"label": x} for x in labels]}


def _grade(*labels):
    return {"key": "grade", "label": "Grade", "options": [{"label": x, "code": x} for x in labels]}


async def _induk(klien, h, axes) -> Dict[str, Any]:
    body = {"name": f"Kain K7 {uuid.uuid4().hex[:4]}", "category": KAT, "fabric_type": "woven", "stage": "finished",
            "gramasi": 120, "lebar": 1.5, "base_unit": "meter", "base_price": 50000, "pt_pendaftar": KSC,
            "asal": "lokal", "supplier_id": SUP, "axes": axes}
    r = await klien.post("/api/product-templates", headers=h, json=body)
    assert r.status_code == 200, r.text
    tpl = r.json()
    r = await klien.post(f"/api/product-templates/{tpl['id']}/generate-variants", headers=h, json={})
    assert r.status_code == 200, r.text
    return {**tpl, "variants": {v["sku"]: v for v in r.json()["variants"]}}


async def _gudang(db) -> Dict[str, Any]:
    t = uuid.uuid4().hex[:6]
    bins = {k: f"bin_k7_{t}_{k}" for k in ("A", "B")}
    await db.warehouses.insert_one({
        "id": f"wh_k7_{t}", "code": f"K7-{t}", "name": f"Gudang Uji K7 {t}", "roles": ["storage"],
        "sharing_mode": "shared", "entity_ids": [], "active": True, "is_active": True,
        "zones": [{"id": f"zone_k7_{t}", "name": "Zona Z", "code": "Z", "racks": [
            {"id": f"rack_k7_{t}", "name": "Rak R", "code": "R",
             "bins": [{"id": bid, "code": f"{k}-{t}", "name": k} for k, bid in bins.items()]}]}]})
    return {"id": f"wh_k7_{t}", "bins": bins}


async def _roll(db, pid: str, *, panjang: float = 55.0, tag: bool = True, gudang=None, harga: float = 10000.0,
                **set_) -> Dict[str, Any]:
    from services import rfid_print_service as rps
    from services.roll_service import create_inbound_roll
    wh = gudang or await _gudang(db)
    roll = await create_inbound_roll(pid, wh["id"], KSC, panjang, lot="LOT 7", dye_lot="LOT 7", unit_cost=harga,
                                     bin_id=wh["bins"]["A"])
    p = await db.products.find_one({"id": pid}, {"_id": 0})
    if tag:
        tid = _id("rtag")
        await db.rfid_tags.insert_one({"id": tid, "epc": f"E2A0K7{uuid.uuid4().hex[:18]}".upper(), "status": "active",
                                       "roll_id": roll["id"], "product_id": pid, "sku": p["sku"],
                                       "product_name": p["name"], "owner_entity_id": KSC})
        await db.inventory_rolls.update_one({"id": roll["id"]}, {"$set": {"rfid_tag_id": tid}})
        await rps.record_label_prints([{"roll_id": roll["id"], "qty": panjang, "unit": "meter"}], kind="rfid_tag",
                                      channel="print_queue", actor_name="uji")
    if set_:
        await db.inventory_rolls.update_one({"id": roll["id"]}, {"$set": set_})
    return {**await db.inventory_rolls.find_one({"id": roll["id"]}, {"_id": 0}), "_wh": wh}


async def _override(klien, h, roll, grade):
    return await klien.post(f"/api/inventory/rolls/{roll['id']}/grade-override", headers=h,
                            json={"grade": grade, "reason": ALASAN})


async def _r(db, rid):
    return await db.inventory_rolls.find_one({"id": rid}, {"_id": 0})


async def _saldo(db, pid, wid) -> float:
    b = await db.inventory_balances.find_one({"product_id": pid, "warehouse_id": wid, "owner_entity_id": KSC},
                                             {"_id": 0}) or {}
    return float(b.get("on_hand_qty") or 0)


async def _buku_vs_roll(db, pid) -> tuple:
    """Pemeriksaan diri laporan mutasi (`movement_report_service`): Σ efek mutasi produk = Σ sisa roll fisiknya."""
    from services.movement_catalog import status_fisik
    from services.movement_report_service import efek_baris
    movs = await db.inventory_movements.find({"product_id": pid}, {"_id": 0}).to_list(None)
    rolls = await db.inventory_rolls.find({"product_id": pid, "status": {"$in": list(status_fisik())}},
                                          {"_id": 0}).to_list(None)
    return round(sum(efek_baris(m) for m in movs), 4), round(sum(float(r["length_remaining"]) for r in rolls), 4)


async def _gvg(db, rid) -> List[Dict[str, Any]]:
    return await db.inventory_movements.find({"roll_id": rid, "movement_type": "ganti_varian_grade"},
                                             {"_id": 0}).sort("timestamp", 1).to_list(20)


# ═══ Pindah varian ══════════════════════════════════════════════════════════════════════════════════════════════════
async def test_regrade_A_ke_B_pindah_ke_varian_baru(klien, kepala_admin, db, master):
    """Induk berkode baru tanpa sumbu grade (`…-001-A`) → regrade B: varian `…-001-B` dibuat (nomor warna sama), roll pindah
    (saldo kedua produk, sepasang mutasi `ganti_varian_grade`, tag, lot, label ditandai, HPP sama, satu audit)."""
    from services import rfid_print_service as rps
    ind = await _induk(klien, kepala_admin, [_warna("Merah")])
    art = ind["sku_prefix"]
    assert art.startswith(f"ST-KT{YY}") and art.endswith("-L-KSA"), art
    a = ind["variants"][f"{art}-001-A"]
    roll = await _roll(db, a["id"])
    wid, lot_lama = roll["warehouse_id"], roll["lot_id"]
    assert await _saldo(db, a["id"], wid) == 55
    r = await _override(klien, kepala_admin, roll, "B")
    assert r.status_code == 200, r.text
    v = r.json()["varian"]
    assert (v["kode_lama"], v["kode_baru"], v["grade"], v["varian_dibuat"], v["label_perlu_cetak_ulang"]) == (
        f"{art}-001-A", f"{art}-001-B", "B", True, True), v
    assert f"{art}-001-B" in v["pesan"] and "Label perlu dicetak ulang" in v["pesan"], v["pesan"]
    b = await db.products.find_one({"sku": f"{art}-001-B"}, {"_id": 0})
    assert (b["template_id"], b["nomor_warna"], b["grade"], b["variant_options"], b["status"]) == (
        ind["id"], 1, "B", {"color": a["variant_options"]["color"], "grade": "B"}, "active"), b
    assert (b["supplier_id"], b["origin"], b["category"], b["lifecycle"]) == (SUP, "lokal", KAT, a["lifecycle"])
    assert b["needs_review"] is True and "periksa harga jual" in b["needs_review_reasons"][0], b   # selalu ditinjau
    tpl = await db.product_templates.find_one({"id": ind["id"]}, {"_id": 0})
    assert [o["code"] for o in next(x for x in tpl["axes"] if x["key"] == "grade")["options"]] == ["A", "B"]
    a2 = await db.products.find_one({"id": a["id"]}, {"_id": 0})
    assert a2["variant_options"]["grade"] == "A" and a2["sku"] == f"{art}-001-A", "varian lama diberi pilihan grade A"
    # roll pindah; grade & HPP
    rr = await _r(db, roll["id"])
    assert (rr["product_id"], rr["grade"], rr["unit_cost"], rr["length_remaining"]) == (b["id"], "B", 10000.0, 55)
    assert "ganti_varian_op" not in rr
    g = rr["grade_history"][-1]
    assert (g["sku_before"], g["sku_after"], g["product_id_before"]) == (f"{art}-001-A", f"{art}-001-B", a["id"])
    # lot tidak lintas produk: lot anak di produk B, genealogi ke lot asal
    lot = await db.inventory_lots.find_one({"id": rr["lot_id"]}, {"_id": 0})
    assert lot["product_id"] == b["id"] and lot["parent_lot_ids"] == [lot_lama] and lot["dye_lot"] == "LOT 7", lot
    assert rr["dye_lot"] == "LOT 7"
    # saldo kedua segmen
    assert (await _saldo(db, a["id"], wid), await _saldo(db, b["id"], wid)) == (0, 55)
    # sepasang mutasi ganti_varian_grade
    movs = await _gvg(db, roll["id"])
    assert sorted((m["product_id"], m["quantity"], m["qty_rolls"]) for m in movs) == sorted(
        [(a["id"], -55.0, -1), (b["id"], 55.0, 1)]), movs
    assert {m["source_doc_id"] for m in movs} == {v["op_id"]} and movs[0]["to_sku"] == f"{art}-001-B"
    assert await _buku_vs_roll(db, a["id"]) == (0, 0) and await _buku_vs_roll(db, b["id"]) == (55, 55)
    # tag RFID & label
    t = await db.rfid_tags.find_one({"id": rr["rfid_tag_id"]}, {"_id": 0})
    assert (t["sku"], t["product_id"]) == (f"{art}-001-B", b["id"])
    assert rr["label_cetak_ulang"]["kode_lama"] == f"{art}-001-A" and rr["label_cetak_ulang"]["kode_baru"] == b["sku"]
    hist = await rps.roll_print_history(rr)
    assert hist["label_outdated"] and "kode" in hist["label_outdated_fields"], hist
    # satu audit pindah varian (+ audit grade lama tetap)
    aud = await db.audit_logs.find({"action": "roll_varian_grade", "entity_id": roll["id"]}, {"_id": 0}).to_list(5)
    assert len(aud) == 1 and aud[0]["after"]["sku_after"] == b["sku"] and aud[0]["reason"] == ALASAN, aud
    # tanpa jurnal: akun persediaan per PT, bukan per produk
    assert await db.journal_entries.count_documents({"source_id": roll["id"]}) == 0


async def test_varian_asal_kurang_isian_tetap_pindah_ditandai_tinjau(klien, kepala_admin, db, master):
    """Varian asal data lama tanpa gramasi/lebar: varian grade baru tetap dibuat (salinan kainnya) dan ditandai perlu
    ditinjau — ganti grade di gudang tidak ditolak karena isian master yang kurang."""
    ind = await _induk(klien, kepala_admin, [_warna("Toska")])
    art = ind["sku_prefix"]
    a = ind["variants"][f"{art}-001-A"]
    await db.products.update_one({"id": a["id"]}, {"$unset": {"gramasi": "", "lebar": ""}})
    roll = await _roll(db, a["id"])
    r = await _override(klien, kepala_admin, roll, "B")
    assert r.status_code == 200, r.text
    b = await db.products.find_one({"sku": f"{art}-001-B"}, {"_id": 0})
    assert b["needs_review"] is True and any("Gramasi" in x for x in b["needs_review_reasons"]), b
    assert (await _r(db, roll["id"]))["product_id"] == b["id"]


async def test_varian_ada_dipakai_dan_dua_regrade_serentak_satu_varian(klien, kepala_admin, db, master):
    from services import grade_service
    # (1) varian B sudah ada (sumbu grade A/B) → dipakai, tanpa varian ganda
    ind = await _induk(klien, kepala_admin, [_warna("Biru"), _grade("A", "B")])
    art = ind["sku_prefix"]
    a, b = ind["variants"][f"{art}-001-A"], ind["variants"][f"{art}-001-B"]
    wh = await _gudang(db)
    r1, r2 = await _roll(db, a["id"], gudang=wh), await _roll(db, a["id"], gudang=wh, panjang=40)
    hasil = await asyncio.gather(*[grade_service.set_roll_grade(x["id"], "B", source="qc_inspection", reason=ALASAN,
                                                                actor=AKTOR_UJI) for x in (r1, r2)])
    assert [h["varian"]["kode_baru"] for h in hasil] == [b["sku"]] * 2 and not any(
        h["varian"]["varian_dibuat"] for h in hasil)
    assert await db.products.count_documents({"template_id": ind["id"]}) == 2
    assert (await _saldo(db, a["id"], wh["id"]), await _saldo(db, b["id"], wh["id"])) == (0, 95)
    # (2) varian belum ada, dua regrade serentak → tepat SATU varian baru, kedua roll di dalamnya
    ind2 = await _induk(klien, kepala_admin, [_warna("Hijau")])
    a2 = ind2["variants"][f"{ind2['sku_prefix']}-001-A"]
    s1, s2 = await _roll(db, a2["id"], gudang=wh), await _roll(db, a2["id"], gudang=wh, panjang=30)
    hasil = await asyncio.gather(*[grade_service.set_roll_grade(x["id"], "B", source="qc_inspection", reason=ALASAN,
                                                                actor=AKTOR_UJI) for x in (s1, s2)])
    baru = await db.products.find({"template_id": ind2["id"], "grade": "B"}, {"_id": 0}).to_list(5)
    assert len(baru) == 1 and baru[0]["sku"] == f"{ind2['sku_prefix']}-001-B", baru
    assert {(await _r(db, x["id"]))["product_id"] for x in (s1, s2)} == {baru[0]["id"]}
    assert sorted(h["varian"]["varian_dibuat"] for h in hasil) == [False, True]
    assert await _saldo(db, baru[0]["id"], wh["id"]) == 85


async def test_B_ke_A_kembali_ke_varian_dan_lot_asal(klien, kepala_admin, db, master):
    ind = await _induk(klien, kepala_admin, [_warna("Kuning")])
    art = ind["sku_prefix"]
    a = ind["variants"][f"{art}-001-A"]
    roll = await _roll(db, a["id"])
    lot_asal = roll["lot_id"]
    assert (await _override(klien, kepala_admin, roll, "B")).status_code == 200
    r = await _override(klien, kepala_admin, roll, "A")
    assert r.status_code == 200, r.text
    assert r.json()["varian"]["kode_baru"] == f"{art}-001-A" and not r.json()["varian"]["label_perlu_cetak_ulang"]
    rr = await _r(db, roll["id"])
    assert (rr["product_id"], rr["grade"], rr["lot_id"]) == (a["id"], "A", lot_asal)
    assert "label_cetak_ulang" not in rr, "label yang tertempel = kode sekarang → tanda padam"
    movs = await _gvg(db, roll["id"])
    assert len(movs) == 4 and round(sum(m["quantity"] for m in movs if m["product_id"] == a["id"]), 4) == 0
    assert await _buku_vs_roll(db, a["id"]) == (55, 55)
    t = await db.rfid_tags.find_one({"id": rr["rfid_tag_id"]}, {"_id": 0})
    assert t["sku"] == f"{art}-001-A"


async def test_turun_ke_bs_pindah_ke_varian_bs(klien, kepala_admin, db, master):
    """Turunkan ke BS (layar Barang BS) → `…-001-BS`; aturan nilai BS tetap (nilai diturunkan seperti biasa)."""
    from services import bs_regrade
    ind = await _induk(klien, kepala_admin, [_warna("Coklat")])
    art = ind["sku_prefix"]
    roll = await _roll(db, ind["variants"][f"{art}-001-A"]["id"], harga=20000.0)
    kunci = _id("k")
    h = await bs_regrade.turunkan_ke_bs(roll_ids=[roll["id"]], hasil="roll", alasan="Belang parah di tengah roll",
                                        actor=AKTOR_UJI, kunci=kunci)
    rr = await _r(db, roll["id"])
    bs = await db.products.find_one({"id": rr["product_id"]}, {"_id": 0})
    assert (bs["sku"], rr["grade"]) == (f"{art}-001-BS", "BS")
    (d,) = h["penurunan"]
    assert d["sumber"] == "regrade" and d["product_id"] == bs["id"], d   # penurunan nilai tetap jalan (aturan BS)
    # kirim ulang kunci sama → tanpa pindah/mutasi ganda
    await bs_regrade.turunkan_ke_bs(roll_ids=[roll["id"]], hasil="roll", alasan="Belang parah di tengah roll",
                                    actor=AKTOR_UJI, kunci=kunci)
    assert len(await _gvg(db, roll["id"])) == 2


async def test_roll_tercadang_ditolak_tanpa_tulisan(klien, kepala_admin, db, master):
    ind = await _induk(klien, kepala_admin, [_warna("Ungu")])
    art = ind["sku_prefix"]
    a = ind["variants"][f"{art}-001-A"]
    for isian in ({"status": "reserved", "reserved_ref": {"type": "sales_order", "id": "so_k7_x"}},
                  {"length_reserved": 10.0, "length_reservations": [{"qty": 10.0, "ref": {"type": "sales_order",
                                                                                          "id": "so_k7_y"}}]}):
        roll = await _roll(db, a["id"], **isian)
        r = await _override(klien, kepala_admin, roll, "B")
        assert r.status_code == 409 and r.json()["detail"]["code"] == "GRADE_ROLL_DIPEGANG", r.text
        assert "Lepas dari pesanan itu dulu" in r.json()["detail"]["message"]      # PP-17 — kalimat yang sama di semua pintu
        rr = await _r(db, roll["id"])
        assert (rr["grade"], rr["product_id"]) == ("A", a["id"]) and not rr.get("grade_history")
    assert await db.products.count_documents({"template_id": ind["id"]}) == 1, "varian tidak dibuat"


async def test_varian_target_nonaktif_ditolak(klien, kepala_admin, db, master):
    ind = await _induk(klien, kepala_admin, [_warna("Abu"), _grade("A", "B")])
    art = ind["sku_prefix"]
    await db.products.update_one({"sku": f"{art}-001-B"}, {"$set": {"status": "inactive"}})
    roll = await _roll(db, ind["variants"][f"{art}-001-A"]["id"])
    r = await _override(klien, kepala_admin, roll, "B")
    assert r.status_code == 409 and r.json()["detail"]["code"] == "VARIAN_GRADE_NONAKTIF", r.text
    assert (await _r(db, roll["id"]))["grade"] == "A"
    # Ubah data: ditolak SEBELUM tulisan pertama (tanpa dokumen koreksi)
    rr = await _r(db, roll["id"])
    r = await klien.post(f"/api/inventory/rolls/{roll['id']}/correct", headers=kepala_admin, json={
        "changes": {"grade": "B"}, "reason": ALASAN, "expected": {"length_remaining": rr["length_remaining"],
                                                                  "lot": "LOT 7", "grade": "A",
                                                                  "bin_id": rr.get("bin_id")}})
    assert r.status_code == 409 and r.json()["detail"]["code"] == "VARIAN_GRADE_NONAKTIF", r.text
    assert await db.roll_corrections.count_documents({"roll_id": roll["id"]}) == 0


async def test_ubah_data_grade_pindah_varian(klien, kepala_admin, db, master):
    ind = await _induk(klien, kepala_admin, [_warna("Hitam")])
    art = ind["sku_prefix"]
    roll = await _roll(db, ind["variants"][f"{art}-001-A"]["id"])
    r = await klien.post(f"/api/inventory/rolls/{roll['id']}/correct", headers=kepala_admin, json={
        "changes": {"grade": "B", "note": "dicek ulang"}, "reason": ALASAN,
        "expected": {"length_remaining": 55, "lot": "LOT 7", "grade": "A", "bin_id": roll.get("bin_id")}})
    assert r.status_code == 200, r.text
    out = r.json()
    assert out["applied"] == ["grade", "note"] and out["label_outdated"] is True and "kode" in out["label_outdated_fields"]
    assert out["varian"]["kode_baru"] == f"{art}-001-B" and f"{art}-001-B" in out["message"]
    assert "Label perlu dicetak ulang" in out["message"]
    rr = await _r(db, roll["id"])
    assert (await db.products.find_one({"id": rr["product_id"]}, {"_id": 0}))["sku"] == f"{art}-001-B"
    dok = await db.roll_corrections.find_one({"id": out["id"]}, {"_id": 0})
    assert dok["status"] == "applied" and dok["varian"]["kode_baru"] == f"{art}-001-B"
    assert "correction_op" not in rr and "ganti_varian_op" not in rr


async def test_qc_kedatangan_pindah_saat_keputusan(klien, kepala_admin, db, master):
    """Roll menunggu QC: inspeksi grade B TIDAK memindah (grade final diputus QC); keputusan QC terima → pindah
    sebelum isi ulang backorder; roll A tetap."""
    from core_utils import now_iso
    from services import grade_service, qc_service
    ind = await _induk(klien, kepala_admin, [_warna("Putih")])
    art = ind["sku_prefix"]
    a = ind["variants"][f"{art}-001-A"]
    wh = await _gudang(db)
    tid = _id("tsk")
    task = {"id": tid, "flow_type": "inbound", "source_type": "makloon_order", "status": "qc_pending",
            "owner_entity_id": KSC, "entity_id": KSC, "product_id": a["id"], "warehouse_id": wh["id"], "unit": "meter",
            "qc_plan": {"mode": "none"}, "mko_number": "MKO-K7", "created_at": now_iso()}
    await db.wms_tasks.insert_one(dict(task))
    r1 = await _roll(db, a["id"], gudang=wh, tag=False, status="quarantine", qc_task_id=tid)
    r2 = await _roll(db, a["id"], gudang=wh, tag=False, panjang=30, status="quarantine", qc_task_id=tid)
    h = await grade_service.set_roll_grade(r1["id"], "B", source="qc_inspection", reason="4-point", actor=AKTOR_UJI)
    assert h["varian"] is None and (await _r(db, r1["id"]))["product_id"] == a["id"]
    res = await qc_service.process_qc_decision(task, 85, 0, "", "", AKTOR_UJI, accept_grade="A",
                                               roll_grades={r1["id"]: "B"})
    assert res["accepted_qty"] == 85 and [v["kode_baru"] for v in res["varian_grade"]] == [f"{art}-001-B"], res
    b = await db.products.find_one({"sku": f"{art}-001-B"}, {"_id": 0})
    assert (await _r(db, r1["id"]))["product_id"] == b["id"] and (await _r(db, r2["id"]))["product_id"] == a["id"]
    assert (await _saldo(db, a["id"], wh["id"]), await _saldo(db, b["id"], wh["id"])) == (30, 55)


async def test_produk_tanpa_sumbu_grade_perilaku_lama(klien, kepala_admin, db, master):
    from services import grade_variant_service as gvs
    pid = _id("prod")
    await db.products.insert_one({"id": pid, "sku": pid.upper(), "name": f"Kain {pid}", "base_unit": "meter",
                                  "grade": "A", "harga_pokok": 0, "status": "active"})
    roll = await _roll(db, pid)
    r = await _override(klien, kepala_admin, roll, "B")
    assert r.status_code == 200 and r.json()["varian"] is None, r.text
    rr = await _r(db, roll["id"])
    assert (rr["grade"], rr["product_id"]) == ("B", pid) and await _gvg(db, roll["id"]) == []
    assert "label_cetak_ulang" not in rr
    # produk khusus & BS kiloan: kode tidak membawa grade
    assert gvs.grade_dalam_kode({"sku": "MTO-K7-0001", "template_id": "x"}, {"id": "x", "axes": [_grade("A")]}) is None
    assert gvs.grade_dalam_kode({"sku": "ST-KT26000001-L-KSA-001-B", "bs_kiloan": True}) is None
    assert gvs.grade_dalam_kode({"sku": "ST-KT26000001-L-KSA-001"}) == "A"     # kode lama tanpa akhiran (sebelum P-14)
    assert gvs.grade_dalam_kode({"sku": "ST-KT26000001-L-KSA-001-A"}) == "A"
    assert gvs.grade_dalam_kode({"sku": "ST-KT26000001-L-KSA-001-BS"}) == "BS"


async def test_induk_lama_bersumbu_grade(klien, kepala_admin, db, master):
    """Induk format lama bersumbu grade: varian grade yang ada dipakai. Belum ada → TIDAK ditolak (ruling pengendali):
    perilaku lama — grade per roll, roll tetap di variannya, label tetap menulis grade non-A (kodenya membawa A)."""
    from services import catalog_rules
    tid = _id("ptpl")
    await db.product_templates.insert_one({
        "id": tid, "name": "Kain Lama K7", "sku_prefix": "KNK7LAMA", "category": KAT, "fabric_type": "woven",
        "stage": "finished", "base_unit": "meter", "base_price": 40000, "gramasi": 100, "lebar": 1.5,
        "axes": catalog_rules.normalize_axes([_warna("Merah", "Biru"), _grade("A", "B")]), "status": "active"})
    r = await klien.post(f"/api/product-templates/{tid}/generate-variants", headers=kepala_admin, json={})
    assert r.status_code == 200, r.text
    vs = {v["sku"]: v for v in r.json()["variants"]}
    roll = await _roll(db, vs["KNK7LAMA-MERAH-A"]["id"])
    r = await _override(klien, kepala_admin, roll, "B")
    assert r.status_code == 200 and r.json()["varian"]["kode_baru"] == "KNK7LAMA-MERAH-B", r.text
    assert (await _r(db, roll["id"]))["product_id"] == vs["KNK7LAMA-MERAH-B"]["id"]
    await db.products.delete_one({"sku": "KNK7LAMA-BIRU-B"})
    roll2 = await _roll(db, vs["KNK7LAMA-BIRU-A"]["id"])
    r = await _override(klien, kepala_admin, roll2, "B")
    assert r.status_code == 200 and r.json()["varian"] is None, r.text
    rr = await _r(db, roll2["id"])
    assert (rr["grade"], rr["product_id"]) == ("B", vs["KNK7LAMA-BIRU-A"]["id"]) and await _gvg(db, roll2["id"]) == []
    assert "label_cetak_ulang" not in rr
    snap, _, teks, qr = await _label(rr)
    assert snap["grade_kode"] == "A" and "Grade B" in teks and any(t.endswith("Grade B") for t in qr), (teks, qr)
    # Ubah data juga tidak ditolak (perilaku lama)
    r = await klien.post(f"/api/inventory/rolls/{roll2['id']}/correct", headers=kepala_admin, json={
        "changes": {"grade": "A"}, "reason": ALASAN, "expected": {"length_remaining": 55, "lot": "LOT 7", "grade": "B",
                                                                  "bin_id": rr.get("bin_id")}})
    assert r.status_code == 200 and r.json()["varian"] is None, r.text
    # PP-17 (PG-336) — roll yang DICADANGKAN ditolak juga tanpa varian target: pesanannya memesan mutu semula
    r3 = await _roll(db, vs["KNK7LAMA-BIRU-A"]["id"], status="reserved", reserved_ref={"type": "sales_order", "id": "so_k7_lama"})
    r = await _override(klien, kepala_admin, r3, "B")
    assert r.status_code == 409 and r.json()["detail"]["code"] == "GRADE_ROLL_DIPEGANG" and (await _r(db, r3["id"]))["grade"] == "A", r.text
    # tinjauan butir 1 — berstatus di luar gudang tanpa varian target: tidak ditolak, tetap di variannya
    for isian in ({"status": "wip"},):
        r3 = await _roll(db, vs["KNK7LAMA-BIRU-A"]["id"], **isian)
        r = await _override(klien, kepala_admin, r3, "B")
        assert r.status_code == 200 and r.json()["varian"] is None, (isian, r.text)
        x = await _r(db, r3["id"])
        assert (x["grade"], x["product_id"], x["status"]) == ("B", vs["KNK7LAMA-BIRU-A"]["id"], isian["status"])
        _, _, teks, qr = await _label(x)
        assert "Grade B" in teks and any(t.endswith("Grade B") for t in qr), (teks, qr)
    # warna saudara wajib sama: varian lama tanpa kode pilihan warna tidak "menemukan" MERAH-B
    await db.products.update_one({"id": vs["KNK7LAMA-BIRU-A"]["id"]}, {"$unset": {"variant_options.color": ""}})
    r4 = await _roll(db, vs["KNK7LAMA-BIRU-A"]["id"])
    r = await _override(klien, kepala_admin, r4, "B")
    assert r.status_code == 200 and r.json()["varian"] is None, r.text
    assert (await _r(db, r4["id"]))["product_id"] == vs["KNK7LAMA-BIRU-A"]["id"]


async def test_idempoten_dan_lanjut_sesudah_terhenti(klien, kepala_admin, db, master, monkeypatch):
    from services import grade_service, grade_variant_service as gvs
    from services import roll_service
    ind = await _induk(klien, kepala_admin, [_warna("Jingga")])
    art = ind["sku_prefix"]
    roll = await _roll(db, ind["variants"][f"{art}-001-A"]["id"])
    # grade sama → tanpa pergerakan
    await grade_service.set_roll_grade(roll["id"], "B", source="qc_inspection", reason=ALASAN, actor=AKTOR_UJI)
    h = await grade_service.set_roll_grade(roll["id"], "B", source="qc_inspection", reason=ALASAN, actor=AKTOR_UJI)
    assert h["varian"] is None and len(await _gvg(db, roll["id"])) == 2
    assert await gvs.pindah_varian_grade(roll["id"], actor=AKTOR_UJI) is None
    # proses mati sesudah tulisan roll (saldo gagal dibangun) → penanda tertinggal → diulang: diteruskan, tanpa ganda
    asli, n = roll_service.rebuild_balance, {"x": 0}

    async def _gagal(*a, **k):
        n["x"] += 1
        if n["x"] == 1:
            raise RuntimeError("putus")
        return await asli(*a, **k)
    monkeypatch.setattr(roll_service, "rebuild_balance", _gagal)
    with pytest.raises(Exception) as exc:
        await grade_service.set_roll_grade(roll["id"], "A", source="qc_inspection", reason=ALASAN, actor=AKTOR_UJI)
    assert getattr(exc.value, "status_code", 0) == 500 and exc.value.detail["code"] == "VARIAN_GRADE_TERTUNDA"
    rr = await _r(db, roll["id"])
    a = ind["variants"][f"{art}-001-A"]
    assert (rr["grade"], rr["product_id"]) == ("A", a["id"]) and rr.get("ganti_varian_op"), "grade+produk atomik"
    hasil = await gvs.pindah_varian_grade(roll["id"], actor=AKTOR_UJI)
    assert hasil is None
    rr = await _r(db, roll["id"])
    assert "ganti_varian_op" not in rr and len(await _gvg(db, roll["id"])) == 4
    assert await _buku_vs_roll(db, a["id"]) == (55, 55)
    assert await db.audit_logs.count_documents({"action": "roll_varian_grade", "entity_id": roll["id"]}) == 2


# ═══ Label ══════════════════════════════════════════════════════════════════════════════════════════════════════════
async def _label(roll) -> tuple:
    from services import rfid_label_template as tpl
    from services import rfid_print_service as rps
    prods, pts = await rps.label_context([roll])
    p = prods.get(roll["product_id"]) or {}
    snap = rps._snapshot(roll, p.get("name") or "", p.get("sku") or "", "E2" + "0" * 14 + "12345678", p,
                         pts.get(roll.get("owner_entity_id"), ""))
    lay = tpl.layout(snap, tpl.normalize_profile(None))
    teks = [e["text"] for e in lay["elements"] if e["type"] == "text"]
    qr = [ln["text"] for ln in rps.qr_label_lines(roll, "", snap)]
    return snap, lay, teks, qr


async def test_label_grade_lewat_kode(klien, kepala_admin, db, master):
    from services import rfid_label_template as tpl
    assert tpl.TEMPLATE_VERSION >= 6
    ind = await _induk(klien, kepala_admin, [_warna("Merah Bata")])
    art = ind["sku_prefix"]
    roll = await _roll(db, ind["variants"][f"{art}-001-A"]["id"])
    # grade A: tidak pernah ada teks grade
    snap, lay, teks, qr = await _label(await _r(db, roll["id"]))
    assert not any("Grade" in t for t in teks + qr), (teks, qr)
    warna = next(e for e in lay["elements"] if e.get("role") == "color")
    assert warna["width"] == lay["width_dots"] - warna["x"] - 8, "baris warna memakai lebar penuh (tanpa grade)"
    # varian berkode baru grade B: kode tercetak …-001-B, tanpa "Grade"
    assert (await _override(klien, kepala_admin, roll, "B")).status_code == 200
    snap, lay, teks, qr = await _label(await _r(db, roll["id"]))
    assert snap["grade_kode"] == "B" and not any("Grade" in t for t in teks + qr), (teks, qr)
    assert any(t.endswith(f"{art}-001-B") for t in teks), teks
    # roll grade B di varian A (mis. menunggu QC) → kode membawa grade LAIN → grade tetap ditulis (label tidak menipu)
    r2 = await _roll(db, ind["variants"][f"{art}-001-A"]["id"], status="quarantine", qc_task_id="tsk_k7_lbl")
    await db.inventory_rolls.update_one({"id": r2["id"]}, {"$set": {"grade": "B"}})
    _, _, teks, qr = await _label(await _r(db, r2["id"]))
    assert "Grade B" in teks and any(t.endswith("Grade B") for t in qr), (teks, qr)
    # produk tanpa sumbu grade, grade B → "Grade B" tetap
    pid = _id("prod")
    await db.products.insert_one({"id": pid, "sku": pid.upper(), "name": f"Kain {pid}", "base_unit": "meter",
                                  "grade": "A", "harga_pokok": 0, "status": "active"})
    r3 = await _roll(db, pid)
    await db.inventory_rolls.update_one({"id": r3["id"]}, {"$set": {"grade": "B"}})
    snap, _, teks, qr = await _label(await _r(db, r3["id"]))
    assert snap["grade_kode"] == "" and "Grade B" in teks and any(t.endswith("Grade B") for t in qr), (teks, qr)
    # snapshot lama (tanpa grade_kode): akhiran kode format baru dibaca dari SKU
    assert tpl.grade_tertulis({"grade": "B", "sku": f"{art}-001-B"}) == ""
    assert tpl.grade_tertulis({"grade": "B", "sku": "KNLAMA-01"}) == "B"
    assert tpl.grade_tertulis({"grade": "A", "sku": "KNLAMA-01"}) == ""


# ═══ Ruling pengendali (22 Des) — laporan mutasi, jalur retur & roll lahir ber-grade ═════════════════════════════════
SUMMARY = "/api/inventory/movement-report/summary"
ROWS = "/api/inventory/movement-report/rows"


async def test_laporan_mutasi_total_gudang_tetap(klien, kepala_admin, db, master):
    """Pindah varian = SATU peristiwa "Ganti varian grade": tidak dihitung masuk/keluar gudang (kolom `ganti_varian`
    sendiri, Σ satu gudang = 0); saldo per produk tetap cocok (selisih buku 0); saringan arah masuk/keluar tidak memuatnya."""
    ind = await _induk(klien, kepala_admin, [_warna("Salem")])
    art = ind["sku_prefix"]
    a = ind["variants"][f"{art}-001-A"]
    wh = await _gudang(db)
    roll = await _roll(db, a["id"], gudang=wh)
    await _roll(db, a["id"], gudang=wh, panjang=30)
    par = {"per": "gudang", "warehouse_id": wh["id"]}

    async def ringkas():
        r = await klien.get(SUMMARY, headers=kepala_admin, params=par)
        assert r.status_code == 200, r.text
        return r.json()["rows"]

    def total(rows):
        return {k: round(sum(x.get(k) or 0 for x in rows), 4)
                for k in ("saldo_awal", "masuk", "keluar", "pindah", "ganti_varian", "saldo_akhir")}
    sebelum = total(await ringkas())
    assert (sebelum["masuk"], sebelum["saldo_akhir"]) == (85, 85), sebelum
    assert (await _override(klien, kepala_admin, roll, "B")).status_code == 200
    rows = await ringkas()
    assert total(rows) == sebelum, (total(rows), sebelum)                  # total gudang tidak berubah
    per = {x["sku"]: x for x in rows}
    ra, rb = per[f"{art}-001-A"], per[f"{art}-001-B"]
    assert (ra["masuk"], ra["keluar"], ra["ganti_varian"], ra["saldo_akhir"]) == (85, 0, -55, 30), ra
    assert (rb["masuk"], rb["keluar"], rb["ganti_varian"], rb["saldo_akhir"]) == (0, 0, 55, 55), rb
    assert ra["selisih_buku"] == 0 and rb["selisih_buku"] == 0
    # rincian: dua baris SATU peristiwa (dokumen sama), ditandai `ganti_varian`, asal → tujuan = kode lama → baru
    r = await klien.get(ROWS, headers=kepala_admin, params={"warehouse_id": wh["id"], "jenis": "ganti_varian_grade"})
    gv = r.json()["rows"]
    assert len(gv) == 2 and all(x["ganti_varian"] for x in gv) and len({x["dokumen"] for x in gv}) == 1, gv
    assert all(x["dari"].startswith(f"{art}-001-A") and x["ke"].startswith(f"{art}-001-B") for x in gv), gv
    for arah in ("masuk", "keluar"):
        r = await klien.get(ROWS, headers=kepala_admin, params={"warehouse_id": wh["id"], "arah": arah})
        assert not any(x["movement_type"] == "ganti_varian_grade" for x in r.json()["rows"]), arah
    # kartu stok produk B: saldo akhir = awal + masuk − keluar + ganti varian
    r = await klien.get("/api/inventory/stock-card", headers=kepala_admin,
                        params={"product_id": rb["product_id"], "warehouse_id": wh["id"]})
    k = r.json()
    assert (k["saldo_akhir"], k["ganti_varian"], k["selisih_buku"]) == (55, 55, 0), k


async def test_jalur_retur_lepas_karantina_pindah_varian(klien, kepala_admin, db, master):
    """Retur jual: roll karantina dilepas dengan grade B → varian `…-001-B` (sebelum pengarahan)."""
    from core_utils import now_iso
    ind = await _induk(klien, kepala_admin, [_warna("Krem")])
    art = ind["sku_prefix"]
    sr = _id("sr")
    await db.sales_returns.insert_one({"id": sr, "number": f"RJ/K7/{sr[-6:]}", "entity_id": KSC,
                                       "status": "refund_settled", "order_id": "", "items": [], "attachments": [],
                                       "created_at": now_iso()})
    roll = await _roll(db, ind["variants"][f"{art}-001-A"]["id"], status="quarantine", origin_type="return",
                       return_id=sr, qc_status="pending_release")
    buang = await _roll(db, ind["variants"][f"{art}-001-A"]["id"], status="quarantine", origin_type="return",
                        return_id=sr, qc_status="pending_release")
    r = await klien.post(f"/api/sales-returns/{sr}/quarantine/release", headers=kepala_admin,
                         json={"decisions": [{"roll_id": roll["id"], "action": "release", "grade": "B"},
                                             {"roll_id": buang["id"], "action": "scrap", "grade": "B"}]})
    assert r.status_code == 200, r.text
    x = await _r(db, buang["id"])   # di-scrap (rusak, dihapus-buku) → tidak dipindah
    assert (x["status"], x["product_id"]) == ("damaged", ind["variants"][f"{art}-001-A"]["id"]) and await _gvg(db, x["id"]) == []
    rr = await _r(db, roll["id"])
    b = await db.products.find_one({"sku": f"{art}-001-B"}, {"_id": 0})
    assert (rr["status"], rr["grade"], rr["product_id"]) == ("available", "B", b["id"]), rr
    assert len(await _gvg(db, roll["id"])) == 2 and rr["label_cetak_ulang"]["kode_baru"] == b["sku"]


async def test_roll_lahir_ber_grade_bmm_pindah_varian(klien, kepala_admin, db, master):
    """Barang Masuk Manual: baris grade BS pada `…-001-A` → roll lahir BS lalu pindah ke `…-001-BS` sesudah posting."""
    r = await klien.put("/api/config/values", headers=kepala_admin, json={"items": [{
        "key": "inventory.mode_adaptasi", "value": True, "scope_type": "entity", "scope_id": KSC,
        "reason": "uji KODE7 roll lahir ber-grade"}]})
    assert r.status_code == 200, r.text
    try:
        ind = await _induk(klien, kepala_admin, [_warna("Nila")])
        art = ind["sku_prefix"]
        wh = await _gudang(db)
        body = {"warehouse_id": wh["id"], "supplier_name": "CV Pemasok Uji", "supplier_dn_number": "SJ-K7",
                "note": "uji KODE7", "lines": [{"product_id": ind["variants"][f"{art}-001-A"]["id"], "lot": "LOT 7",
                                                "grade": "BS", "unit": "meter", "lengths": [20, 15]}]}
        r = await klien.post("/api/inventory/manual-receipts", headers=kepala_admin, json=body)
        assert r.status_code == 200, r.text
        r = await klien.post(f"/api/inventory/manual-receipts/{r.json()['id']}/post", headers=kepala_admin)
        assert r.status_code == 200, r.text
        bs = await db.products.find_one({"sku": f"{art}-001-BS"}, {"_id": 0})
        rolls = await db.inventory_rolls.find({"acquired.ref_id": r.json()["id"]}, {"_id": 0}).to_list(5)
        assert len(rolls) == 2 and {(x["grade"], x["product_id"]) for x in rolls} == {("BS", bs["id"])}, rolls
        assert await _saldo(db, bs["id"], wh["id"]) == 35
        assert await _buku_vs_roll(db, bs["id"]) == (35, 35)
    finally:
        await klien.put("/api/config/values", headers=kepala_admin, json={"items": [{
            "key": "inventory.mode_adaptasi", "value": False, "scope_type": "entity", "scope_id": KSC,
            "reason": "uji KODE7 selesai"}]})



def test_label_kode_terpotong_grade_tetap_terbaca():
    """Tinjauan butir 2 — grade tidak boleh hilang dari label: "Grade X" hanya disembunyikan bila kode yang TERCETAK
    membawanya. Kode format baru dicetak UTUH tanpa kode lama (pemilik 22 Des); bila tetap tidak muat dipotong di TENGAH
    (ekor `-002-B` tetap). Kode lama yang tidak tercetak (QR 58×40 "PT · kode lama") → "Grade B" tetap ditulis."""
    from services import rfid_label_template as tpl
    from services import rfid_print_service as rps
    sku = "KF-WV26000001-L-ABC-002-B"
    snap = {**tpl.sample_snapshot(), "sku": sku, "grade": "B", "grade_kode": "B", "pt_code": "KANDA",
            "legacy_sku": "KI0193", "origin_text": "LOKAL"}
    for dpi in (203, 300):
        el = {e["role"]: e for e in tpl.layout(snap, tpl.normalize_profile({"dpi": dpi}))["elements"]
              if e["type"] == "text"}
        assert el["codes"]["text"] == f"KANDA \u00b7 {sku}" and not el["codes"]["cut"], el["codes"]   # tanpa kode lama
        assert "grade" not in el and "origin" not in el, el
        assert not any("KI0193" in e["text"] for e in el.values())
    c = tpl.label_content(snap)
    assert tpl.grade_tampil(c, "KANDA \u00b7 KF-WV26000001-L-ABC-0..") == "B"   # terpotong di ujung (tanpa ekor)
    assert tpl.grade_tampil(c, "") == "B" and tpl.grade_tampil(c, "KSC \u00b7 " + sku) == ""
    assert tpl.grade_tampil(tpl.label_content({**snap, "grade": "A", "grade_kode": "A", "sku": sku[:-2]}), "") == ""
    assert tpl.potong_kode(sku, 20) == ("KF-WV2600000..-002-B", True)        # potong tengah, ekor warna+grade tetap
    assert tpl.potong_kode("KNKNT0005-I-10XX-XA-XX-XX", 12) == ("KNKNT0005-..", True)   # kode lama: di ujung
    roll = {"roll_no": "RL-1", "length_remaining": 52.5, "unit": "yard", "grade": "B"}
    qr = {ln["role"]: ln for ln in rps.qr_label_lines(roll, "", snap)}
    assert qr["codes"]["text"] == sku and not qr["codes"]["cut"], qr["codes"]   # "PT · kode" tak muat → kode utuh saja
    assert "Grade" not in qr["qty"]["text"] and "KI0193" not in qr["codes"]["text"], qr
    for bs in ("KF-WV26000001-L-ABC-002-BS", "KF-WV26000001-L-ABC-002-A12"):   # 26–27 huruf: huruf rapat, tetap utuh
        q2 = {ln["role"]: ln for ln in rps.qr_label_lines(roll, "", {**snap, "sku": bs, "grade_kode": bs[24:]})}
        assert q2["codes"]["text"] == bs and not q2["codes"]["cut"] and q2["codes"]["w"] >= 14, q2["codes"]
    # kode LAMA dengan kode lama + PT → QR mencetak "PT · kode lama" (tanpa SKU) → grade tetap ditulis
    lama = {**tpl.sample_snapshot(), "grade": "B", "pt_code": "KSC", "legacy_sku": "WP7243"}
    q3 = {ln["role"]: ln["text"] for ln in rps.qr_label_lines(roll, "", lama)}
    assert q3["codes"] == "KSC \u00b7 WP7243" and q3["qty"].endswith("Grade B"), q3
    r3 = [e["text"] for e in tpl.layout(lama, tpl.normalize_profile(None))["elements"] if e["type"] == "text"]
    assert any(t.startswith("KSC \u00b7 WP7243 \u00b7 KNPRT0085") for t in r3) and "Grade B" in r3, r3


async def test_label_produk_diganti_kode_tanpa_kode_lama(klien, kepala_admin, db, master):
    """Pemilik 22 Des — produk yang sudah diganti kodenya (kode baru + `legacy_sku`): label RFID, QR, dan peramban
    mencetak kode baru UTUH tanpa kode lama; karena kode tercetak utuh, grade & asal tidak ditulis terpisah."""
    ind = await _induk(klien, kepala_admin, [_warna("Gading"), _grade("A", "B")])
    art = ind["sku_prefix"]
    b = ind["variants"][f"{art}-001-B"]
    await db.products.update_one({"id": b["id"]}, {"$set": {"legacy_sku": "WP9999"}})
    roll = await _roll(db, b["id"])
    snap, lay, teks, qr = await _label(await _r(db, roll["id"]))
    assert snap["legacy_sku"] == "WP9999" and snap["grade"] == "B" and snap["origin_text"] == "LOKAL"
    kode = next(e for e in lay["elements"] if e.get("role") == "codes")
    assert kode["text"].endswith(b["sku"]) and not kode["cut"] and "WP9999" not in kode["text"], kode
    assert not any(x in t for t in teks for x in ("WP9999", "Grade", "LOKAL")), teks
    assert b["sku"] in qr and not any(x in t for t in qr for x in ("WP9999", "Grade", "LOKAL")), qr


def test_ekspor_dan_excel_laporan_mutasi():
    """Pusat Export membawa kode asal/tujuan pindah varian; kolom Excel baru di AKHIR (kolom lama tidak bergeser)."""
    from services import movement_report_service as svc
    assert svc.FIELD_EKSPOR[-2:] == ("from_sku", "to_sku")
    assert [k for k, _ in svc._KOLOM_XLSX][-2:] == ["selisih_buku", "ganti_varian"]



async def test_label_asal_lewat_kode(klien, kepala_admin, db, master):
    """Pemilik 22 Des ("lokal hanya di kode saja, jangan ada di printnya"): kode format baru membawa asal (segmen L/I) →
    LOKAL/IMPORT tidak dicetak (RFID 70×22 kanan baris judul; ruangnya dipakai judul). QR 58×40 dan label peramban tidak
    pernah mencetak asal. Kode format lama → teks asal tetap."""
    from services import rfid_label_template as tpl
    from services import rfid_print_service as rps
    assert tpl.TEMPLATE_VERSION == 7
    prof = tpl.normalize_profile(None)
    roll = {"roll_no": "RL-1", "length_remaining": 52.5, "unit": "yard", "grade": "A"}
    for sku, asal in (("KF-WV26000001-L-ABC-002", "LOKAL"), ("KF-WV26000001-I-ABC-002-B", "IMPORT")):
        snap = {**tpl.sample_snapshot(), "sku": sku, "origin_text": asal, "grade": "A"}
        lay = tpl.layout(snap, prof)
        el = {e["role"]: e for e in lay["elements"] if e["type"] == "text"}
        assert "origin" not in el and not any(x in e["text"] for e in el.values() for x in ("LOKAL", "IMPOR")), el
        assert el["title"]["width"] == lay["width_dots"] - el["title"]["x"] - 8, "judul memakai lebar penuh"
        qr = [ln["text"] for ln in rps.qr_label_lines(roll, "", snap)]
        assert not any(x in t for t in qr for x in ("LOKAL", "IMPOR")), qr
    lama = {e["role"]: e for e in tpl.layout(tpl.sample_snapshot(), prof)["elements"] if e["type"] == "text"}
    assert lama["origin"]["text"] == "LOKAL", lama                      # kode lama (tanpa segmen asal) → tetap
    # ujung ke ujung: roll varian berkode baru (induk asal lokal) → snapshot tetap menyimpan asal, label tidak mencetaknya
    ind = await _induk(klien, kepala_admin, [_warna("Lumut")])
    snap, lay, teks, _ = await _label(await _roll(db, ind["variants"][f"{ind['sku_prefix']}-001-A"]["id"]))
    assert snap["origin_text"] == "LOKAL" and "LOKAL" not in teks, teks
