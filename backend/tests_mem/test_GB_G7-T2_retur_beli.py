"""G7-T2 butir 8 — retur beli yang servernya mati di tengah: disetujui (langsung, diterima pemasok, tolak QC), dikirim, barang
kembali, dibatalkan, dan retur beli dari retur jual. Tiap titik diteruskan penyapu; menekan lagi tidak menggandakan.

Dulu roll sudah berstatus "dikembalikan ke pemasok" sebelum dokumennya mencatat apa pun: mati di situ mengurangi stok tanpa nota debit,
dan melepas kuncinya lalu menyetujui lagi mengeluarkan roll lain. Versi `kill -9` + MongoDB asli: `scripts/uji_mati/gudang_roll.py`."""
from __future__ import annotations

import asyncio
import importlib
import uuid

import pytest

from core_utils import now_iso

_g7t = importlib.import_module("tests_mem.test_GB_G7T_titik_mati")
mesin, mesin_mati = _g7t.mesin, _g7t.mesin_mati
pytestmark = pytest.mark.anyio
KSC, BANK = "ent_ksc", "rek_g7rb"


@pytest.fixture(scope="module", autouse=True)
async def rekening(db):
    await db.bank_accounts.insert_one({"id": BANK, "name": "Bank G7RB", "entity_id": KSC, "account_type": "bank", "cash_type": "kas_besar",
                                       "is_active": True, "status": "active", "opening_balance": 0, "created_at": now_iso()})


async def _benih(db, *, panjang=(50.0, 50.0), po=None, ret=None, grade="A"):
    """PO 100 yd @ 10.000 + PPN 11%, dua roll tersedia, dan retur beli yang menunggu persetujuan."""
    from services.roll_service import rebuild_balance
    t = uuid.uuid4().hex[:8]
    pid, wid, lain, sup, poid, rid = f"prd_{t}", f"wh_{t}", f"wl_{t}", f"sup_{t}", f"po_{t}", f"pret_{t}"
    await db.products.insert_one({"id": pid, "sku": f"G7B-{t}", "name": "Kain Retur Beli", "base_unit": "yard", "price": 50_000.0, "status": "active",
                                  "harga_pokok": 10_000.0, "is_active": True, "created_at": now_iso()})
    for w in (wid, lain):
        await db.warehouses.insert_one({"id": w, "code": w, "name": w, "roles": ["storage"], "sharing_mode": "shared", "entity_ids": [],
                                        "active": True, "is_active": True, "zones": [], "created_at": now_iso()})
    await db.suppliers.insert_one({"id": sup, "name": f"Pabrik {t}", "code": sup, "status": "active", "is_active": True, "entity_id": KSC,
                                   "created_at": now_iso()})
    total = sum(panjang) * 10_000
    await db.purchase_orders.insert_one({
        "id": poid, "po_number": f"PO-{t}", "entity_id": KSC, "supplier_id": sup, "supplier_name": f"Pabrik {t}", "status": "completed",
        "warehouse_id": wid, "po_type": "standard", "tax_mode": "ppn", "total_amount": total, "net_subtotal": total, "dpp": total,
        "ppn_rate": 11, "ppn_amount": total * 0.11, "grand_total": total * 1.11, "amount_paid": 0.0, "returned_amount": 0.0, "timeline": [],
        "items": [{"line_id": "L1", "product_id": pid, "sku": "G7B", "product_name": "Kain Retur Beli", "quantity": sum(panjang),
                   "received_qty": sum(panjang), "price": 10_000.0, "unit": "yard"}], "created_at": now_iso(), **(po or {})})
    rolls = [{"id": f"r{i}_{t}", "roll_no": f"B{i}{t}".upper(), "product_id": pid, "warehouse_id": wid, "owner_entity_id": KSC, "unit": "yard",
              "status": "available", "grade": grade, "length": p, "length_initial": p, "length_remaining": p, "unit_cost": 10_000.0,
              "base_unit_cost": 10_000.0, "weight_kg": p / 5, "po_id": poid, "supplier_id": sup, "rfid_tag_id": None, "active_movement": None,
              "reserved_ref": None, "created_at": f"2026-12-0{i + 1}T00:00:00+00:00"} for i, p in enumerate(panjang)]
    await db.inventory_rolls.insert_many([dict(r) for r in rolls])
    await rebuild_balance(pid, wid, KSC)
    c = {"t": t, "pid": pid, "wid": wid, "lain": lain, "sup": sup, "po": poid, "ret": rid, "rolls": [r["id"] for r in rolls]}
    if ret is not None:
        qty = ret.pop("qty", sum(panjang))
        # P2-A (butir 13) — lewat pemasok selalu memilih roll: per jumlah tidak ada yang bisa ditahan, jadi sekarang ditolak.
        dipilih = c["rolls"][:next(n for n in range(1, len(panjang) + 1) if sum(panjang[:n]) >= qty)] if ret.get("supplier_flow") else []
        await db.purchase_returns.insert_one({
            "id": rid, "number": f"RB/{t}", "status": "pending_approval", "entity_id": KSC, "supplier_id": sup, "supplier_name": f"Pabrik {t}",
            "po_id": poid, "po_number": f"PO-{t}", "warehouse_id": wid, "supplier_flow": False, "supplier_status": "", "stock_adjusted": False,
            "items": [{"product_id": pid, "sku": "G7B", "product_name": "Kain Retur Beli", "quantity": qty, "unit": "yard", "price": 10_000.0,
                       "subtotal": qty * 10_000, "roll_ids": dipilih}], "total_amount": qty * 10_000, "ppn_rate": 11,
            "ppn_amount": qty * 1_100, "grand_total": qty * 11_100, "created_at": now_iso(), "status_history": [], **ret})
    return c


async def _lihat(db, c) -> dict:
    ret = [r async for r in db.purchase_returns.find({"$or": [{"id": c["ret"]}, {"supplier_id": c["sup"]}]}, {"_id": 0})]
    rolls = [r async for r in db.inventory_rolls.find({"id": {"$regex": c["t"]}}, {"_id": 0})]
    rolls += [r async for r in db.inventory_rolls.find({"parent_roll_id": {"$in": c["rolls"]}}, {"_id": 0})]
    ids = [r["id"] for r in rolls]
    prod = list({r["product_id"] for r in rolls} | {c["pid"]})
    po = await db.purchase_orders.find_one({"id": c["po"]}, {"_id": 0})

    def nm(x):
        return str(x or "").replace(c["wid"], "asal").replace(c["lain"], "lain")
    return {
        "retur": sorted((r["status"], r.get("supplier_status") or "", "saga_lock" in r, bool(r.get("stock_adjusted")), bool(r.get("debit_note_number")),
                         r.get("gl_status") or "", r.get("book_value"), r.get("goods_back_regraded") or 0, bool(r.get("cash_txn_id")),
                         sum(1 for e in r.get("supplier_rejected_rolls") or [] if e.get("goods_back_at")), len(r["items"])) for r in ret),
        "roll": sorted((r["status"], r["length_remaining"], r["length_initial"], r.get("grade"), r.get("unit_cost"), nm(r["warehouse_id"]),
                        r["product_id"] == c["pid"], round(r.get("weight_kg") or 0, 2), len(r.get("grade_history") or []),
                        bool(r.get("supplier_return_ref"))) for r in rolls),
        "mutasi": sorted([(m["movement_type"], nm(m["warehouse_id"]), m["quantity"]) async for m in db.inventory_movements.find({"roll_id": {"$in": ids}})]),
        "jurnal": sorted([(j["source_type"], j["total_debit"]) async for j in db.journal_entries.find(
            {"$or": [{"source_id": {"$in": [r["id"] for r in ret]}}, {"source_id": {"$regex": c["t"]}}]})]),
        "kas": sorted([(k["direction"], k["amount"], k["status"]) async for k in db.cash_transactions.find({"ref_id": {"$in": [r["id"] for r in ret]}})]),
        "nilai": sorted([(b.get("nilai_lama") or 0, b.get("gl_status") or "") async for b in db.bs_penurunan_nilai.find({"roll_id": {"$in": ids}})]),
        "saldo": sorted([(nm(b["warehouse_id"]), b.get("available_qty") or 0, b.get("on_hand_qty") or 0)
                         async for b in db.inventory_balances.find({"product_id": {"$in": prod}}) if b.get("on_hand_qty") or b.get("available_qty")]),
        "po": (po["status"], round(po.get("returned_amount") or 0, 2), [(i["received_qty"], i.get("replaced_qty") or 0, i.get("returned_qty") or 0) for i in po["items"]],
               len(po.get("timeline") or [])),
        "tugas": sorted([(x["status"], x.get("expected_qty") or 0) async for x in db.wms_tasks.find({"po_id": c["po"]})]),
        "retur_jual": [(s.get("linked_purchase_return_number") is not None, len(s.get("linked_purchase_returns") or []), "saga_lock" in s)
                       async for s in db.sales_returns.find({"id": f"sret_{c['t']}"})],
    }


def _jalankan(db, klien, h, mesin, siapkan, aksi):
    return _g7t._tiap_titik(db, klien, h, mesin, siapkan, aksi, lambda c: _lihat(db, c))


def _jalur(langkah, isi=None):
    return lambda c: (f"/api/purchase-returns/{c['ret']}/{langkah}", isi(c) if callable(isi) else (isi or {}))


def _lalu(db, klien, h, benih, *langkah):
    async def siapkan():
        c = await benih()
        for jalur, isi in langkah:
            r = await klien.post(f"/api/purchase-returns/{c['ret']}/{jalur}", headers=h, json=isi(c) if callable(isi) else isi)
            assert r.status_code == 200, (jalur, r.text)
        return c
    return siapkan


RMA = {"supplier_flow": True, "supplier_status": "requested_supplier"}


async def test_setujui_retur_per_jumlah(klien, kepala_admin, db, mesin):
    """70 dari 100 yd: satu roll penuh dan potongan 20 dari roll kedua. Stok, nota debit, hutang PO, dan jurnalnya tepat sekali."""
    await _jalankan(db, klien, kepala_admin, mesin, lambda: _benih(db, ret={"qty": 70.0}), _jalur("approve"))


async def test_setujui_saat_stok_kurang_tidak_mengubah_apa_pun(klien, kepala_admin, db, mesin_mati):
    """Dua baris, 70 lalu 60, ada 100: baris pertama sempat memotong roll kedua, baris kedua kurang. Ditolak, dan semua roll kembali
    seperti semula, termasuk bila mati selagi mengurungkannya."""
    from services import niat

    async def benih():
        c = await _benih(db, ret={"qty": 70.0})
        baris = (await db.purchase_returns.find_one({"id": c["ret"]}))["items"][0]
        await db.purchase_returns.update_one({"id": c["ret"]}, {"$push": {"items": {**baris, "quantity": 60.0}}})
        from services.nilai_retur_beli import segarkan   # nilai yang tersimpan = nilai kedua barisnya (PP-12: yang lain dari itu 409)
        await db.purchase_returns.update_one({"id": c["ret"]}, {"$set": await segarkan(await db.purchase_returns.find_one({"id": c["ret"]}, {"_id": 0}))})
        return c
    c = await benih()
    awal = await _lihat(db, c)
    mesin_mati.update(aktif=True, n=0, k=0)
    r = await klien.post(f"/api/purchase-returns/{c['ret']}/approve", headers=kepala_admin, json={})
    mesin_mati.update(aktif=False)
    assert r.status_code == 400 and await _lihat(db, c) == awal, r.text
    rusak = []
    for k in range(1, mesin_mati["n"] + 1):
        c = await benih()
        mesin_mati.update(aktif=True, n=0, k=k)
        try:
            await klien.post(f"/api/purchase-returns/{c['ret']}/approve", headers=kepala_admin, json={})
        except BaseException:  # noqa: BLE001 — proses mati
            pass
        mesin_mati.update(aktif=False)
        await _g7t._tuakan(db)
        await niat.sapu()
        if (kini := await _lihat(db, c)) != awal:
            rusak.append((k, kini))
    assert not rusak, f"{len(rusak)} dari {mesin_mati['n']}; awal={awal}\n" + "\n".join(map(str, rusak))


async def test_pemasok_menerima_dan_mengembalikan_uang(klien, kepala_admin, db, mesin):
    siap = _lalu(db, klien, kepala_admin, lambda: _benih(db, ret={**RMA, "qty": 50.0}), ("approve", {}), ("ship-to-supplier", {}))
    await _jalankan(db, klien, kepala_admin, mesin, siap, _jalur("supplier-accept", {"outcome": "refund", "refund_account_id": BANK}))


async def test_kirim_ke_pemasok(klien, kepala_admin, db, mesin):
    async def benih():
        c = await _benih(db, ret=dict(RMA))
        await db.purchase_returns.update_one({"id": c["ret"]}, {"$set": {"items.0.roll_ids": c["rolls"]}})
        return c
    await _jalankan(db, klien, kepala_admin, mesin, _lalu(db, klien, kepala_admin, benih, ("approve", {})), _jalur("ship-to-supplier"))


@pytest.mark.parametrize("mutu", ["B", "BS"])
async def test_barang_kembali_ke_gudang_lain(klien, kepala_admin, db, mesin, mutu):
    """Ditolak pemasok, kembali ke gudang lain; satu roll turun mutu (BS menurunkan nilainya sekali)."""
    async def benih():
        c = await _benih(db, ret=dict(RMA))
        await db.purchase_returns.update_one({"id": c["ret"]}, {"$set": {"items.0.roll_ids": c["rolls"]}})
        return c
    siap = _lalu(db, klien, kepala_admin, benih, ("approve", {}), ("ship-to-supplier", {}), ("supplier-reject", {"reason": "uji"}))
    await _jalankan(db, klien, kepala_admin, mesin, siap, _jalur(
        "goods-back", lambda c: {"warehouse_id": c["lain"], "regrade": [{"roll_id": c["rolls"][0], "grade": mutu}]}))


async def test_sebagian_ditolak_pemasok_lalu_kembali(klien, kepala_admin, db, mesin):
    async def benih():
        c = await _benih(db, ret=dict(RMA))
        await db.purchase_returns.update_one({"id": c["ret"]}, {"$set": {
            "items.0.roll_ids": c["rolls"], "items.0.roll_qtys": {r: 50.0 for r in c["rolls"]}}})
        return c
    siap = _lalu(db, klien, kepala_admin, benih, ("approve", {}), ("ship-to-supplier", {}), ("supplier-accept", lambda c: {
        "outcome": "ap_credit", "rejected_rolls": [{"roll_id": c["rolls"][1], "reason": "bukan cacat pabrik"}]}))
    await _jalankan(db, klien, kepala_admin, mesin, siap, _jalur("supplier-rejected-goods-back"))


@pytest.mark.parametrize("hasil", ["ap_credit", "refund"])
async def test_batalkan_retur_beli(klien, kepala_admin, db, mesin, hasil):
    siap = _lalu(db, klien, kepala_admin, lambda: _benih(db, ret={**RMA, "qty": 70.0}), ("approve", {}), ("ship-to-supplier", {}),
                 ("supplier-accept", {"outcome": hasil, "refund_account_id": BANK if hasil == "refund" else ""}))
    await _jalankan(db, klien, kepala_admin, mesin, siap, _jalur("reverse", {"notes": "uji batal"}))


# ── tolak QC: ganti barang atau potong tagihan ──────────────────────────────
@pytest.mark.parametrize("langkah,pembuku,penanda", [("approve", "post_purchase_return", "gl_status"), ("reverse", "reverse_document", "batal_gl_status")])
async def test_jurnal_satu_kali_walau_semua_mengulang(klien, kepala_admin, db, monkeypatch, langkah, pembuku, penanda):
    """Jurnalnya sudah terbit, lalu sambungannya putus: returnya bertanda gagal. Penyapu, tombol Ulang di Posting Gagal, tombol Lanjutkan
    di Kunci Saga (dua orang), dan orang yang menekan lagi sama-sama mengulang; jurnal, stok, dan hutangnya tetap satu kali."""
    from services import gl_service, niat
    siapkan = _lalu(db, klien, kepala_admin, lambda: _benih(db, ret={"qty": 70.0}), *([("approve", {})] if langkah == "reverse" else []))
    aksi = _jalur(langkah, {"reason": "uji ulang", "notes": "uji ulang"})

    async def tekan(c):
        jalur, isi = aksi(c)
        return await klien.post(jalur, headers=kepala_admin, json=isi)
    c = await siapkan()
    r = await tekan(c)
    assert r.status_code == 200, r.text
    utuh = await _lihat(db, c)
    assert len(utuh["jurnal"]) == (2 if langkah == "reverse" else 1), utuh["jurnal"]

    c, asli = await siapkan(), getattr(gl_service, pembuku)

    async def terbit_lalu_putus(*a, **kw):
        assert await asli(*a, **kw)
        raise RuntimeError("sambungan putus")
    with monkeypatch.context() as mp:
        mp.setattr(gl_service, pembuku, terbit_lalu_putus)
        await asyncio.gather(tekan(c), return_exceptions=True)
    assert (await db.purchase_returns.find_one({"id": c["ret"]}))[penanda] == "failed"
    assert (await _lihat(db, c))["jurnal"] == utuh["jurnal"]
    await _g7t._tuakan(db)
    lanjut = f"/api/saga-locks/purchase_returns/{c['ret']}/resume"
    await asyncio.gather(niat.sapu(), klien.post(f"/api/finance/posting-failures/purchase_return/{c['ret']}/retry", headers=kepala_admin),
                         *(klien.post(lanjut, headers=kepala_admin, json={}) for _ in "12"), tekan(c), niat.sapu(), return_exceptions=True)
    await tekan(c)
    assert await _lihat(db, c) == utuh
    assert (await db.purchase_returns.find_one({"id": c["ret"]}))[penanda] == "posted"


async def _tolak_qc(db, klien, h, pilihan):
    c = await _benih(db, panjang=(50.0,))
    tid = f"tsk_{c['t']}"
    await db.wms_tasks.insert_one({
        "id": tid, "flow_type": "inbound", "source_type": "purchase_order", "status": "qc_pending", "po_id": c["po"], "po_number": f"PO-{c['t']}",
        "product_id": c["pid"], "warehouse_id": c["wid"], "entity_id": KSC, "expected_qty": 50, "received_qty": 50, "unit": "yard",
        "qc_plan": {"mode": "none"}, "supplier_name": "Pabrik", "created_at": now_iso()})
    await db.inventory_rolls.update_one({"id": c["rolls"][0]}, {"$set": {"status": "quarantine", "qc_task_id": tid}})
    r = await klien.post(f"/api/inbound/tasks/{tid}/qc-decision", headers=h, json={
        "accept_qty": 0, "reject_qty": 50, "reject_disposition": "return", "reason": "Warna belang tidak sesuai", "return_remedy": pilihan,
        "return_remedy_reason": "uji pilihan pemilik"})
    assert r.status_code == 200, r.text
    c["ret"] = (await db.purchase_returns.find_one({"po_id": c["po"]}))["id"]
    return c


@pytest.mark.parametrize("pilihan", ["replace", "bill_cut"])
async def test_setujui_retur_tolak_qc(klien, kepala_admin, db, mesin, pilihan):
    """Jumlah PO dan hutangnya berubah sekali: barang pengganti ditunggu 50 yd, atau tagihan dipotong 50 yd."""
    await _jalankan(db, klien, kepala_admin, mesin, lambda: _tolak_qc(db, klien, kepala_admin, pilihan), _jalur("approve"))


@pytest.mark.parametrize("pilihan", ["replace", "bill_cut"])
async def test_batalkan_retur_tolak_qc(klien, kepala_admin, db, mesin, pilihan):
    siap = _lalu(db, klien, kepala_admin, lambda: _tolak_qc(db, klien, kepala_admin, pilihan), ("approve", {}))
    await _jalankan(db, klien, kepala_admin, mesin, siap, _jalur("reverse", {"notes": "uji batal"}))


async def test_retur_beli_dari_retur_jual(klien, kepala_admin, db, mesin):
    """Dua roll dari dua PO: dua retur beli, tertaut ke retur jualnya, tidak kembar."""
    async def siapkan():
        c = await _benih(db)
        await db.purchase_orders.insert_one({**await db.purchase_orders.find_one({"id": c["po"]}, {"_id": 0}), "id": f"po2_{c['t']}", "po_number": f"PO2-{c['t']}"})
        for i, rid in enumerate(c["rolls"]):
            await db.inventory_rolls.update_one({"id": rid}, {"$set": {
                "status": "quarantine", "return_id": f"sret_{c['t']}", "origin_type": "return", "po_id": c["po"] if i else f"po2_{c['t']}"}})
        await db.sales_returns.insert_one({"id": f"sret_{c['t']}", "number": f"RJ/{c['t']}", "status": "settled", "entity_id": KSC, "order_id": "",
                                           "customer_name": "Toko Uji", "items": [], "created_at": now_iso()})
        return c
    await _jalankan(db, klien, kepala_admin, mesin, siapkan, lambda c: (
        f"/api/sales-returns/sret_{c['t']}/create-purchase-return", {"reason": "cacat", "bypass_import_policy": True}))
