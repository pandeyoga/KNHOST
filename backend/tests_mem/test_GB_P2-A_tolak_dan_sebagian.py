"""P2-A butir 6, 10, 11 — retur beli yang ditolak, diterima pemasok sebagian, dan batal retur dari tolak QC.

6. Server mati di antara status "ditolak" dan rollnya: roll tolak QC tertinggal di luar stok tanpa jalan kembali.
10. Roll yang ditolak pemasok dicatat sebelum penerimaannya jadi: rekening yang salah meninggalkan retur yang isinya sudah berubah.
11. Retur dari tolak QC dibatalkan: rollnya kembali ke karantina, tetapi tugas QC-nya sudah selesai, jadi roll itu tidak bisa keluar."""
from __future__ import annotations

import asyncio
import importlib

import pytest

_g7t = importlib.import_module("tests_mem.test_GB_G7T_titik_mati")
_rb = importlib.import_module("tests_mem.test_GB_G7-T2_retur_beli")
mesin, rekening = _g7t.mesin, _rb.rekening
_benih, _jalur, _lalu, _tolak_qc, RMA, KSC, BANK = _rb._benih, _rb._jalur, _rb._lalu, _rb._tolak_qc, _rb.RMA, _rb.KSC, _rb.BANK
pytestmark = pytest.mark.anyio


async def _lihat(db, c):
    ret = await db.purchase_returns.find_one({"id": c["ret"]}, {"_id": 0})
    return {**await _rb._lihat(db, c), "isi": (ret["grand_total"], [(e["roll_id"][:2], bool(e["goods_back_at"])) for e in ret.get("supplier_rejected_rolls") or []],
                                               ret.get("rejected_rolls_back_damaged"), len(ret.get("status_history") or [])),
            "saldo_rusak": [b.get("damaged_qty") or 0 async for b in db.inventory_balances.find({"product_id": c["pid"]})],
            "qc": [(t["status"], t.get("qc_status"), t.get("qc_accept_qty") or 0, t.get("qc_reject_qty") or 0, len(t.get("qc_decisions") or []))
                   async for t in db.wms_tasks.find({"id": f"tsk_{c['t']}"})],
            "roll_qc": sorted([bool(r.get("qc_task_id")) async for r in db.inventory_rolls.find({"id": {"$in": c["rolls"]}})])}


async def _aksi(klien, h, c, langkah, isi=None):
    return await klien.post(f"/api/purchase-returns/{c['ret']}/{langkah}", headers=h, json=isi or {})


async def _tolak_qc_dua(db, klien, h):
    """Dua roll ditolak QC, supaya ada titik mati di antara roll pertama dan kedua."""
    c = await _benih(db)
    tid = f"tsk_{c['t']}"
    await db.wms_tasks.insert_one({
        "id": tid, "flow_type": "inbound", "source_type": "purchase_order", "status": "qc_pending", "po_id": c["po"], "po_number": f"PO-{c['t']}",
        "product_id": c["pid"], "warehouse_id": c["wid"], "entity_id": KSC, "expected_qty": 100, "received_qty": 100, "unit": "yard",
        "qc_plan": {"mode": "none"}, "supplier_name": "Pabrik", "created_at": "2026-12-25T00:00:00+00:00"})
    await db.inventory_rolls.update_many({"id": {"$in": c["rolls"]}}, {"$set": {"status": "quarantine", "qc_task_id": tid}})
    r = await klien.post(f"/api/inbound/tasks/{tid}/qc-decision", headers=h, json={
        "accept_qty": 0, "reject_qty": 100, "reject_disposition": "return", "reason": "Warna belang tidak sesuai", "return_remedy": "bill_cut",
        "return_remedy_reason": "uji pilihan pemilik"})
    assert r.status_code == 200, r.text
    c["ret"] = (await db.purchase_returns.find_one({"po_id": c["po"]}))["id"]
    return c


# ── butir 6 ─────────────────────────────────────────────────────────────────
async def test_tolak_retur_dari_qc_mati_di_tengah(klien, kepala_admin, db, mesin):
    await _g7t._tiap_titik(db, klien, kepala_admin, mesin, lambda: _tolak_qc_dua(db, klien, kepala_admin),
                           _jalur("reject", {"notes": "barangnya masih bisa dipakai"}), lambda c: _lihat(db, c))


async def test_tolak_dan_setujui_bersamaan(klien, kepala_admin, db):
    for _ in range(3):
        c = await _tolak_qc_dua(db, klien, kepala_admin)
        a, b = await asyncio.gather(_aksi(klien, kepala_admin, c, "reject", {"notes": "tidak jadi diretur"}), _aksi(klien, kepala_admin, c, "approve"))
        x = await _lihat(db, c)
        assert sorted(s == 200 for s in (a.status_code, b.status_code)) == [False, True], (a.text, b.text)
        assert (a.status_code == 200) == ([r[0] for r in x["roll"]] == ["damaged", "damaged"]) == (not x["jurnal"]), x
        assert not x["retur"][0][2]


# ── butir 10 ────────────────────────────────────────────────────────────────
async def _dikirim(db, klien, h):
    async def benih():
        c = await _benih(db, ret=dict(RMA))
        await db.purchase_returns.update_one({"id": c["ret"]}, {"$set": {"items.0.roll_qtys": {r: 50.0 for r in c["rolls"]}}})
        return c
    return await _lalu(db, klien, h, benih, ("approve", {}), ("ship-to-supplier", {}))()


def _sebagian(**isi):
    return lambda c: {"outcome": "ap_credit", "rejected_rolls": [{"roll_id": c["rolls"][1], "reason": "tidak cacat"}], **isi}


async def test_terima_sebagian_mati_di_tengah(klien, kepala_admin, db, mesin):
    await _g7t._tiap_titik(db, klien, kepala_admin, mesin, lambda: _dikirim(db, klien, kepala_admin), _jalur("supplier-accept", _sebagian()),
                           lambda c: _lihat(db, c))


async def test_rekening_salah_tidak_mengubah_isi_retur(klien, kepala_admin, db):
    c = await _dikirim(db, klien, kepala_admin)
    awal = await _lihat(db, c)
    r = await _aksi(klien, kepala_admin, c, "supplier-accept", _sebagian(outcome="refund", refund_account_id="rek_tidak_ada")(c))
    assert r.status_code in (400, 404, 409) and await _lihat(db, c) == awal, r.text
    r = await _aksi(klien, kepala_admin, c, "supplier-accept", _sebagian(outcome="refund", refund_account_id=BANK)(c))
    x = await _lihat(db, c)
    assert r.status_code == 200 and x["isi"][:2] == (555_000, [("r1", False)]), r.text
    assert sorted(b[0] for b in x["roll"]) == ["quarantine", "returned_supplier"] and [k[1] for k in x["kas"]] == [555_000]


async def test_retur_lama_yang_tolakannya_sudah_tercatat_bisa_dilanjutkan(klien, kepala_admin, db):
    """Peninggalan kesalahan lama: tolakannya sudah tercatat, penerimaannya belum. Isian yang sama harus bisa dikirim lagi."""
    c = await _dikirim(db, klien, kepala_admin)
    baris = (await db.purchase_returns.find_one({"id": c["ret"]}))["items"][0]
    await db.purchase_returns.update_one({"id": c["ret"]}, {"$set": {
        "items": [{**baris, "roll_ids": c["rolls"][:1], "quantity": 50.0, "subtotal": 500_000}], "total_amount": 500_000, "ppn_amount": 55_000,
        "grand_total": 555_000, "supplier_rejected_rolls": [{"roll_id": c["rolls"][1], "roll_no": "x", "qty": 50, "unit": "yard", "reason": "tidak cacat",
                                                             "by": "A", "at": "2026-12-25T00:00:00+00:00", "goods_back_at": "", "goods_back_by": ""}]}})
    r = await _aksi(klien, kepala_admin, c, "supplier-accept", _sebagian()(c))
    x = await _lihat(db, c)
    assert r.status_code == 200 and x["isi"][:2] == (555_000, [("r1", False)]), r.text


async def test_dua_orang_mencatat_terima_sebagian_bersamaan(klien, kepala_admin, db):
    for _ in range(3):
        c = await _dikirim(db, klien, kepala_admin)
        lain = {"outcome": "ap_credit", "rejected_rolls": [{"roll_id": c["rolls"][0], "reason": "tidak cacat"}]}
        a, b = await asyncio.gather(_aksi(klien, kepala_admin, c, "supplier-accept", _sebagian()(c)), _aksi(klien, kepala_admin, c, "supplier-accept", lain))
        x = await _lihat(db, c)
        assert sorted(s == 200 for s in (a.status_code, b.status_code)) == [False, True], (a.text, b.text)
        assert x["isi"][0] == 555_000 and len(x["isi"][1]) == 1 and x["jurnal"] == [("purchase_return", 500_000)], x


# ── butir 11 ────────────────────────────────────────────────────────────────
@pytest.mark.parametrize("pilihan", ["replace", "bill_cut"])
async def test_batal_retur_tolak_qc_membuka_lagi_qc(klien, kepala_admin, db, pilihan):
    c = await _tolak_qc(db, klien, kepala_admin, pilihan)
    tid = f"tsk_{c['t']}"
    assert (await _aksi(klien, kepala_admin, c, "approve")).status_code == 200
    assert (await _aksi(klien, kepala_admin, c, "reverse", {"notes": "keliru pilih"})).status_code == 200
    antre = (await klien.get("/api/inbound/qc/queue", headers=kepala_admin)).json()
    assert [(t["quarantine_qty"], t["qc_status"]) for t in antre if t["id"] == tid] == [(50, "pending")], [t["id"] for t in antre]
    r = await klien.post(f"/api/inbound/tasks/{tid}/qc-decision", headers=kepala_admin, json={
        "accept_qty": 50, "reject_qty": 0, "accept_grade": "B", "reason": "Masih layak jual"})
    assert r.status_code == 200, r.text
    x = await _lihat(db, c)
    assert x["qc"] == [("completed", "passed", 50, 0, 2)] and [(b[0], b[1]) for b in x["roll"]] == [("available", 50)], x
    assert x["po"][2] == [(50, 0, 0)] and x["po"][1] == 0


async def test_batal_retur_qc_hanya_mencabut_putusan_retur_itu(klien, kepala_admin, db):
    """60 dari 100 diterima, 40 ditolak dan diretur; returnya dibatalkan, lalu 40 itu ditolak lagi sebagai barang rusak."""
    c = await _benih(db)
    tid = f"tsk_{c['t']}"
    await db.wms_tasks.insert_one({
        "id": tid, "flow_type": "inbound", "source_type": "purchase_order", "status": "qc_pending", "po_id": c["po"], "po_number": f"PO-{c['t']}",
        "product_id": c["pid"], "warehouse_id": c["wid"], "entity_id": KSC, "expected_qty": 100, "received_qty": 100, "unit": "yard",
        "qc_plan": {"mode": "none"}, "supplier_name": "Pabrik", "created_at": "2026-12-25T00:00:00+00:00"})
    await db.inventory_rolls.update_many({"id": {"$in": c["rolls"]}}, {"$set": {"status": "quarantine", "qc_task_id": tid}})
    putus = f"/api/inbound/tasks/{tid}/qc-decision"
    r = await klien.post(putus, headers=kepala_admin, json={"accept_qty": 60, "reject_qty": 40, "reject_disposition": "return", "accept_grade": "A",
                                                            "reason": "Warna belang tidak sesuai", "return_remedy": "bill_cut", "return_remedy_reason": "uji pilihan"})
    assert r.status_code == 200, r.text
    c["ret"] = (await db.purchase_returns.find_one({"po_id": c["po"]}))["id"]
    assert (await _aksi(klien, kepala_admin, c, "approve")).status_code == 200
    assert (await _aksi(klien, kepala_admin, c, "reverse", {"notes": "keliru pilih"})).status_code == 200
    t = await db.wms_tasks.find_one({"id": tid})
    assert (t["status"], t["qc_accept_qty"], t["qc_reject_qty"]) == ("qc_pending", 60, 0)
    assert t["qc_decisions"][0]["retur_dibatalkan"]["id"] == c["ret"] and t["qc_decisions"][0]["retur_dibatalkan"]["qty"] == 40
    r = await klien.post(putus, headers=kepala_admin, json={"accept_qty": 0, "reject_qty": 40, "reject_disposition": "damaged", "reason": "Sobek di tengah"})
    assert r.status_code == 200, r.text
    t = await db.wms_tasks.find_one({"id": tid})
    assert (t["status"], t["qc_status"], t["qc_accept_qty"], t["qc_reject_qty"]) == ("completed", "partial", 60, 40)
    rolls = await db.inventory_rolls.find({"$or": [{"id": {"$in": c["rolls"]}}, {"parent_roll_id": {"$in": c["rolls"]}}]}).to_list(10)
    assert sum(r["length_remaining"] for r in rolls if r["status"] == "available") == 60
    assert sum(r["length_remaining"] for r in rolls if r["status"] == "damaged") == 40


async def test_batal_retur_tolak_qc_mati_di_tengah(klien, kepala_admin, db, mesin):
    siap = _lalu(db, klien, kepala_admin, lambda: _tolak_qc(db, klien, kepala_admin, "bill_cut"), ("approve", {}))
    await _g7t._tiap_titik(db, klien, kepala_admin, mesin, siap, _jalur("reverse", {"notes": "uji batal"}), lambda c: _lihat(db, c))


async def test_batal_ditolak_selagi_qc_diproses(klien, kepala_admin, db):
    c = await _lalu(db, klien, kepala_admin, lambda: _tolak_qc(db, klien, kepala_admin, "bill_cut"), ("approve", {}))()
    awal = await _lihat(db, c)
    await db.wms_tasks.update_one({"id": f"tsk_{c['t']}"}, {"$set": {"saga_lock": {"action": "qc_decision", "token": "x", "started_at": "2026-12-25T00:00:00+00:00"}}})
    r = await _aksi(klien, kepala_admin, c, "reverse", {"notes": "uji batal"})
    assert r.status_code == 400 and "sedang diproses" in r.text and await _lihat(db, c) == awal
