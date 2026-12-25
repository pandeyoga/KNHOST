"""P2-A butir 4, 5, 13 — roll yang dipegang retur lewat pemasok sejak disetujui.

Dulu persetujuannya tidak menahan apa pun. Roll yang sama keluar lewat retur lain lalu "barang kembali" membuatnya tersedia lagi: 50 yd
kain yang sudah tidak ada tampil sebagai stok. Atau roll itu dipesan pelanggan, lalu dilepas dari pesanannya oleh retur pemasok."""
from __future__ import annotations

import asyncio
import importlib

import pytest

from core_utils import now_iso

_g7t = importlib.import_module("tests_mem.test_GB_G7T_titik_mati")
_rb = importlib.import_module("tests_mem.test_GB_G7-T2_retur_beli")
mesin, mesin_mati, rekening = _g7t.mesin, _g7t.mesin_mati, _rb.rekening
_benih, _jalankan, _jalur, _lalu, RMA, KSC = _rb._benih, _rb._jalankan, _rb._jalur, _rb._lalu, _rb.RMA, _rb.KSC
pytestmark = pytest.mark.anyio


async def _rma(db, *, n=1, qty=None, ret=None):
    """Retur lewat pemasok yang menunggu persetujuan, memilih `n` roll pertama."""
    c = await _benih(db, ret={**RMA, "qty": qty or 50.0 * n, **(ret or {})})
    await db.purchase_returns.update_one({"id": c["ret"]}, {"$set": {
        "items.0.roll_ids": c["rolls"][:n], "items.0.roll_qtys": {r: 50.0 for r in c["rolls"][:n]}}})
    return c


async def _retur_lain(db, c, *, rma=False, rolls=None):
    """Retur beli kedua atas roll yang sama."""
    doc = await db.purchase_returns.find_one({"id": c["ret"]}, {"_id": 0})
    doc.update({"id": f"b{c['ret']}", "number": f"RBB/{c['t']}", "status": "pending_approval", "supplier_flow": rma, "stock_adjusted": False,
                "supplier_status": "requested_supplier" if rma else "", "status_history": []})
    for k in ("saga_lock", "approved_at", "approved_by"):
        doc.pop(k, None)
    doc["items"][0]["roll_ids"] = rolls or c["rolls"][:1]
    await db.purchase_returns.insert_one(doc)
    return doc["id"]


async def _aksi(klien, h, rid, langkah, isi=None):
    return await klien.post(f"/api/purchase-returns/{rid}/{langkah}", headers=h, json=isi or {})


async def _roll(db, rid):
    return await db.inventory_rolls.find_one({"id": rid}, {"_id": 0})


async def _tersedia(db, c):
    b = await db.inventory_balances.find_one({"product_id": c["pid"], "warehouse_id": c["wid"], "owner_entity_id": KSC}) or {}
    return b.get("available_qty") or 0


async def test_disetujui_menahan_roll_dan_dibatalkan_melepasnya(klien, kepala_admin, db):
    c = await _rma(db)
    assert await _tersedia(db, c) == 100
    assert (await _aksi(klien, kepala_admin, c["ret"], "approve")).status_code == 200
    r = await _roll(db, c["rolls"][0])
    assert r["status"] == "quarantine" and r["supplier_return_ref"]["id"] == c["ret"] and await _tersedia(db, c) == 50
    b = await _aksi(klien, kepala_admin, c["ret"], "reverse", {"notes": "tidak jadi diretur"})
    assert b.status_code == 200 and b.json()["status"] == "cancelled" and not b.json().get("debit_note_number"), b.text
    r = await _roll(db, c["rolls"][0])
    assert r["status"] == "available" and not r["supplier_return_ref"] and await _tersedia(db, c) == 100
    assert not await db.journal_entries.find_one({"source_id": c["ret"]})
    b = await _retur_lain(db, c, rma=True)   # roll yang sudah dilepas bisa dipegang retur berikutnya
    assert (await _aksi(klien, kepala_admin, b, "approve")).status_code == 200
    assert (await _roll(db, c["rolls"][0]))["supplier_return_ref"]["id"] == b


async def test_roll_karantina_dilepas_kembali_ke_karantina(klien, kepala_admin, db):
    """Roll hasil retur jual memang sudah karantina sebelum diretur ke pemasok: batalnya tidak menjadikannya tersedia."""
    c = await _rma(db)
    await db.inventory_rolls.update_one({"id": c["rolls"][0]}, {"$set": {"status": "quarantine"}})
    assert (await _aksi(klien, kepala_admin, c["ret"], "approve")).status_code == 200
    assert (await _roll(db, c["rolls"][0]))["supplier_return_ref"]["id"] == c["ret"]
    assert (await _aksi(klien, kepala_admin, c["ret"], "reverse", {"notes": "tidak jadi diretur"})).status_code == 200
    r = await _roll(db, c["rolls"][0])
    assert r["status"] == "quarantine" and not r["supplier_return_ref"]


@pytest.mark.parametrize("rma", [False, True])
async def test_roll_yang_sudah_dipegang_tidak_bisa_diretur_lagi(klien, kepala_admin, db, rma):
    c = await _rma(db)
    b = await _retur_lain(db, c, rma=rma)
    assert (await _aksi(klien, kepala_admin, c["ret"], "approve")).status_code == 200
    r = await _aksi(klien, kepala_admin, b, "approve")
    no = (await _roll(db, c["rolls"][0]))["roll_no"]
    assert r.status_code == 400 and no in r.text and f"RB/{c['t']}" in r.text, r.text
    x = await db.purchase_returns.find_one({"id": b})
    assert x["status"] == "pending_approval" and "saga_lock" not in x and not x["stock_adjusted"]
    assert (await _roll(db, c["rolls"][0]))["supplier_return_ref"]["id"] == c["ret"]


async def test_satu_roll_tidak_bisa_ditahan_semuanya_dilepas(klien, kepala_admin, db):
    c = await _rma(db, n=2)
    await db.sales_orders.insert_one({"id": f"so_{c['t']}", "number": f"SO-{c['t']}", "status": "reserved", "items": [], "entity_id": KSC})
    await db.inventory_rolls.update_one({"id": c["rolls"][1]}, {"$set": {"status": "reserved", "reserved_ref": {"type": "sales_order", "id": f"so_{c['t']}"}}})
    r = await _aksi(klien, kepala_admin, c["ret"], "approve")
    assert r.status_code == 400 and (await _roll(db, c["rolls"][1]))["roll_no"] in r.text and f"SO-{c['t']}" in r.text, r.text
    satu = await _roll(db, c["rolls"][0])
    assert satu["status"] == "available" and not satu.get("supplier_return_ref")
    assert (await db.purchase_returns.find_one({"id": c["ret"]}))["status"] == "pending_approval"


async def _lama(db, *, kirim=False):
    """Retur yang disetujui (atau dikirim) sebelum aturan ini: rollnya belum ditahan."""
    c = await _rma(db)
    await db.purchase_returns.update_one({"id": c["ret"]}, {"$set": {
        "status": "approved", "approved_at": now_iso(), "approved_by": "Admin", "supplier_status": "shipped_supplier" if kirim else "requested_supplier"}})
    return c


async def test_retur_lama_ditahan_saat_dikirim(klien, kepala_admin, db):
    c = await _lama(db)
    assert (await _aksi(klien, kepala_admin, c["ret"], "ship-to-supplier")).status_code == 200
    r = await _roll(db, c["rolls"][0])
    assert r["status"] == "quarantine" and r["supplier_return_ref"]["id"] == c["ret"]


async def test_retur_lama_rollnya_dipesan_pelanggan_ditolak_lalu_bisa_dibatalkan(klien, kepala_admin, db):
    c = await _lama(db)
    await db.sales_orders.insert_one({"id": f"so_{c['t']}", "number": f"SO-{c['t']}", "status": "reserved", "items": [], "entity_id": KSC})
    pesanan = {"status": "reserved", "reserved_ref": {"type": "sales_order", "id": f"so_{c['t']}"}}
    await db.inventory_rolls.update_one({"id": c["rolls"][0]}, {"$set": pesanan})
    r = await _aksi(klien, kepala_admin, c["ret"], "ship-to-supplier")
    x = await db.purchase_returns.find_one({"id": c["ret"]})
    assert r.status_code == 400 and f"SO-{c['t']}" in r.text and x["supplier_status"] == "requested_supplier" and "saga_lock" not in x, r.text
    assert (await _aksi(klien, kepala_admin, c["ret"], "reverse", {"notes": "rollnya dipakai pesanan"})).status_code == 200
    r = await _roll(db, c["rolls"][0])
    assert {k: r[k] for k in pesanan} == pesanan


@pytest.mark.parametrize("dipakai", ["retur lain", "pesanan"])
async def test_barang_kembali_tidak_menyentuh_roll_yang_tidak_dipegang(klien, kepala_admin, db, dipakai):
    """Retur lama yang terlanjur dikirim: rollnya sudah keluar lewat retur lain, atau milik pesanan pelanggan."""
    c = await _lama(db, kirim=True)
    if dipakai == "pesanan":
        await db.inventory_rolls.update_one({"id": c["rolls"][0]}, {"$set": {"status": "reserved", "reserved_ref": {"type": "sales_order", "id": "so_x"}}})
    else:
        assert (await _aksi(klien, kepala_admin, await _retur_lain(db, c), "approve")).status_code == 200
    awal = await _roll(db, c["rolls"][0])
    assert (await _aksi(klien, kepala_admin, c["ret"], "supplier-reject", {"reason": "ditolak pemasok"})).status_code == 200
    r = await _aksi(klien, kepala_admin, c["ret"], "goods-back")
    assert r.status_code == 200 and awal["roll_no"] in r.json()["goods_back_notes"], r.text
    akhir = await _roll(db, c["rolls"][0])
    assert akhir["status"] == awal["status"] != "available" and akhir.get("reserved_ref") == awal.get("reserved_ref")
    assert not await db.inventory_movements.find_one({"roll_id": c["rolls"][0], "movement_type": "goods_back"})


async def test_barang_kembali_dari_kiriman_lama_atas_roll_karantina(klien, kepala_admin, db):
    """Retur lama tidak menandai roll karantina hasil retur jual; barangnya tetap harus bisa kembali."""
    c = await _lama(db, kirim=True)
    await db.inventory_rolls.update_one({"id": c["rolls"][0]}, {"$set": {"status": "quarantine"}})
    assert (await _aksi(klien, kepala_admin, c["ret"], "supplier-reject", {"reason": "ditolak pemasok"})).status_code == 200
    assert (await _aksi(klien, kepala_admin, c["ret"], "goods-back")).status_code == 200
    assert (await _roll(db, c["rolls"][0]))["status"] == "available"


async def test_pintu_lain_tidak_bisa_memindahkan_roll_yang_dipegang(klien, kepala_admin, db):
    """Satu tempat untuk semua pintu: `roll_state.transition`. Penanda dari retur yang sudah selesai tidak menghalangi."""
    from services import retur_beli_roll as rbr
    from services import roll_state as rs
    c = await _rma(db)
    assert (await _aksi(klien, kepala_admin, c["ret"], "approve")).status_code == 200
    rid = c["rolls"][0]
    for ke in ("available", "damaged", "consumed", "wip"):
        assert await rs.transition(rid, ke, from_="quarantine", reason="pintu lain", ref={"type": "uji", "id": "x"}) == 0
    with pytest.raises(ValueError, match=f"RB/{c['t']}"):
        await rbr.tolak_bila_dipegang([await _roll(db, rid)])
    await db.purchase_returns.update_one({"id": c["ret"]}, {"$set": {"supplier_status": "goods_back"}})   # penanda lama tertinggal
    assert await rs.transition(rid, "available", from_="quarantine", reason="lepas karantina", ref={"type": "uji", "id": "x"}) == 1


async def test_keputusan_qc_atas_roll_yang_dipegang_ditolak_sebelum_ada_yang_tertulis(klien, kepala_admin, db):
    c = await _rma(db)
    tid = f"tsk_{c['t']}"
    await db.wms_tasks.insert_one({"id": tid, "flow_type": "inbound", "source_type": "purchase_order", "status": "qc_pending", "po_id": c["po"],
                                   "product_id": c["pid"], "warehouse_id": c["wid"], "entity_id": KSC, "received_qty": 100, "unit": "yard",
                                   "qc_plan": {"mode": "none"}, "created_at": now_iso()})
    await db.inventory_rolls.update_many({"id": {"$in": c["rolls"]}}, {"$set": {"status": "quarantine", "qc_task_id": tid}})
    assert (await _aksi(klien, kepala_admin, c["ret"], "approve")).status_code == 200
    r = await klien.post(f"/api/inbound/tasks/{tid}/qc-decision", headers=kepala_admin, json={"accept_qty": 100, "reject_qty": 0, "accept_grade": "A"})
    t = await db.wms_tasks.find_one({"id": tid})
    assert r.status_code == 400 and f"RB/{c['t']}" in r.text and t["status"] == "qc_pending" and "saga_lock" not in t, r.text
    assert (await _roll(db, c["rolls"][1]))["status"] == "quarantine"


async def test_potong_contoh_atas_roll_yang_dipegang_ditolak(klien, kepala_admin, db):
    """Kain yang akan kembali ke pemasok tidak dipotong lagi: jumlah yang diterimanya nanti jadi kurang dari yang diretur."""
    from fastapi import HTTPException
    from services import mdq_cut_service as potong
    c = await _rma(db)
    assert (await _aksi(klien, kepala_admin, c["ret"], "approve")).status_code == 200
    ins = f"ins{c['t']}"
    await db.inspections.insert_one({"id": ins, "number": ins, "kind": "po_receipt", "status": "in_progress", "entity_id": KSC,
                                     "lines": [{"id": "l1", "roll_id": c["rolls"][0]}]})
    with pytest.raises(HTTPException) as e:
        await potong.cut(ins, "l1", actor={"name": "Uji"})
    assert e.value.status_code == 409 and "retur" in e.value.detail, e.value.detail
    assert (await _roll(db, c["rolls"][0]))["length_remaining"] == 50 and not await db.mdq_cuts.count_documents({"inspection_id": ins})
    assert (await _aksi(klien, kepala_admin, c["ret"], "reverse", {"notes": "tidak jadi diretur"})).status_code == 200
    assert (await potong.cut(ins, "l1", actor={"name": "Uji"}))["status"] == "posted"   # sudah dilepas: boleh lagi


async def test_buang_bs_atas_roll_yang_dipegang_ditolak(klien, kepala_admin, db, monkeypatch):
    """Tanpa pemeriksaan ini jurnal hapus-bukunya terbit walau rollnya sedang di pemasok. Tahap keputusannya dianggap sudah benar."""
    from services import return_disposition_service as rds

    async def terpilih(*_):
        return []
    monkeypatch.setattr(rds, "_pick", terpilih)
    c = await _rma(db)
    ret = {"id": f"sret_{c['t']}", "number": f"RJ/{c['t']}", "status": "settled", "entity_id": KSC, "items": [], "created_at": now_iso(),
           "attachments": [{"id": "f1", "content_type": "image/jpeg"}]}
    await db.sales_returns.insert_one(dict(ret))
    await db.inventory_rolls.update_one({"id": c["rolls"][0]}, {"$set": {"status": "quarantine", "return_id": ret["id"], "origin_type": "return"}})
    assert (await _aksi(klien, kepala_admin, c["ret"], "approve")).status_code == 200
    with pytest.raises(ValueError, match=f"RB/{c['t']}"):
        await rds.decide_supplier(ret, [c["rolls"][0]], "dispose", "kain sobek parah", ["f1"], "Penguji")
    assert not await db.journal_entries.find_one({"source_id": c["rolls"][0]}) and not (await _roll(db, c["rolls"][0])).get("disposition")


@pytest.mark.parametrize("pihak", ["mutu", "gudang"])
async def test_ditahan_pihak_lain_selagi_dipegang_retur(klien, kepala_admin, db, pihak):
    """Tahanannya tetap tercatat, returnya tetap jalan, dan begitu returnya batal rollnya tertahan, bukan tersedia."""
    from services import roll_hold_service as rh
    c = await _rma(db)
    assert (await _aksi(klien, kepala_admin, c["ret"], "approve")).status_code == 200
    rid = c["rolls"][0]
    if pihak == "mutu":
        await rh.tulis_mutu(rid, {"color": "tidak_sesuai"}, {"held": True, "reason": "Warna belang"}, {"name": "Penguji"})
    else:
        await rh.hold_roll(await _roll(db, rid), "Kena air hujan", {"name": "Penguji"})
    r = await _roll(db, rid)
    assert r["status"] == "quarantine" and r["tahanan_aktif"] == [rh.MD if pihak == "mutu" else rh.GUDANG] and r["supplier_return_ref"]["id"] == c["ret"]
    assert (await _aksi(klien, kepala_admin, c["ret"], "reverse", {"notes": "tidak jadi diretur"})).status_code == 200
    r = await _roll(db, rid)
    assert r["status"] == "blocked" and not r["supplier_return_ref"]


async def test_daftar_pilihan_roll_tanpa_yang_dipakai_retur_lain(klien, kepala_admin, db):
    c = await _lama(db)   # belum ditahan, tetapi returnya sudah disetujui
    r = await klien.get(f"/api/purchase-returns/source-rolls?product_id={c['pid']}", headers=kepala_admin)
    assert [x["roll_id"] for x in r.json()["rolls"]] == [c["rolls"][1]] and r.json()["total_returnable"] == 50, r.text


async def test_lewat_pemasok_tanpa_pilihan_roll_ditolak(klien, kepala_admin, db):
    """Butir 13 — per jumlah tidak ada roll yang bisa ditahan, dikirim, atau kembali."""
    c = await _benih(db)
    isi = {"supplier_id": c["sup"], "po_id": c["po"], "warehouse_id": c["wid"], "entity_id": KSC, "submit_now": True, "reason": "cacat uji",
           "supplier_flow": True, "items": [{"product_id": c["pid"], "quantity": 60, "unit": "yard", "price": 10_000, "reason": "cacat"}]}
    r = await klien.post("/api/purchase-returns", headers=kepala_admin, json=isi)
    assert r.status_code == 400 and "Pilih rollnya" in r.text, r.text
    r = await klien.post("/api/purchase-returns", headers=kepala_admin, json={**isi, "supplier_flow": False})
    assert r.status_code == 200, r.text   # retur langsung per jumlah tetap boleh
    lama = await _benih(db, ret={**RMA, "qty": 60.0})   # yang sudah menunggu persetujuan dari sebelum aturan ini
    await db.purchase_returns.update_one({"id": lama["ret"]}, {"$set": {"items.0.roll_ids": []}})
    r = await _aksi(klien, kepala_admin, lama["ret"], "approve")
    assert r.status_code == 400 and "Pilih rollnya" in r.text
    assert (await db.purchase_returns.find_one({"id": lama["ret"]}))["status"] == "pending_approval"


async def test_dua_retur_atas_roll_yang_sama_disetujui_bersamaan(klien, kepala_admin, db):
    for _ in range(3):
        c = await _rma(db)
        b = await _retur_lain(db, c, rma=True)
        a, z = await asyncio.gather(_aksi(klien, kepala_admin, c["ret"], "approve"), _aksi(klien, kepala_admin, b, "approve"))
        assert sorted((a.status_code, z.status_code)) == [200, 400], (a.text, z.text)
        r = await _roll(db, c["rolls"][0])
        menang = await db.purchase_returns.find_one({"id": r["supplier_return_ref"]["id"]})
        assert r["status"] == "quarantine" and menang["status"] == "approved" and await _tersedia(db, c) == 50


@pytest.mark.parametrize("langkah", ["approve", "reverse"])
async def test_setujui_dan_batal_mati_di_tengah(klien, kepala_admin, db, mesin, langkah):
    siap = _lalu(db, klien, kepala_admin, lambda: _rma(db, n=2), *([("approve", {})] if langkah == "reverse" else []))
    await _jalankan(db, klien, kepala_admin, mesin, siap, _jalur(langkah, {"notes": "tidak jadi diretur"}))


async def test_setujui_yang_ditolak_mati_di_tengah(klien, kepala_admin, db, mesin_mati):
    """Roll kedua milik pesanan. Mati di titik mana pun lalu diteruskan: roll pertama bebas lagi dan returnya masih menunggu."""
    from services import niat

    async def benih():
        c = await _rma(db, n=2)
        await db.inventory_rolls.update_one({"id": c["rolls"][1]}, {"$set": {"status": "reserved", "reserved_ref": {"type": "sales_order", "id": "so_y"}}})
        return c
    c = await benih()
    mesin_mati.update(aktif=True, n=0, k=0)
    r = await _aksi(klien, kepala_admin, c["ret"], "approve")
    mesin_mati.update(aktif=False)
    assert r.status_code == 400
    for k in range(1, mesin_mati["n"] + 1):
        c = await benih()
        mesin_mati.update(aktif=True, n=0, k=k)
        try:
            await _aksi(klien, kepala_admin, c["ret"], "approve")
        except BaseException:  # noqa: BLE001 — proses "mati"
            pass
        mesin_mati.update(aktif=False)
        await db.purchase_returns.update_one({"id": c["ret"], "saga_lock": {"$exists": True}}, {"$set": {"saga_lock.started_at": "2026-01-01T00:00:00+00:00"}})
        await niat.sapu()
        satu, x = await _roll(db, c["rolls"][0]), await db.purchase_returns.find_one({"id": c["ret"]})
        if "saga_lock" in x:   # belum sempat diteruskan penyapu karena umurnya: tombol Lanjutkan
            await klien.post(f"/api/saga-locks/purchase_returns/{c['ret']}/resume", headers=kepala_admin, json={})
            satu, x = await _roll(db, c["rolls"][0]), await db.purchase_returns.find_one({"id": c["ret"]})
        assert (satu["status"], bool(satu.get("supplier_return_ref")), x["status"], "saga_lock" in x) == ("available", False, "pending_approval", False), k
