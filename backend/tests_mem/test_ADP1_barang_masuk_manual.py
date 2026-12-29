"""ADAPTASI P1a — Barang Masuk Manual (BMM), backend
(`docs/superpowers/specs/2026-12-20-mode-adaptasi-inventory-design.md` §5, §6.2, §6.8 B-1/B-2/B-5/B-7, §7).

PT uji `ent_kanda`; mode adaptasi dinyalakan/dimatikan lewat API pengaturan (`PUT /api/config/values`).

    python -m pytest backend/tests_mem/test_ADP1_barang_masuk_manual.py -n 0 -q
"""
import asyncio
import logging
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any, Dict

import pytest

PT = "ent_kanda"
URL = "/api/inventory/manual-receipts"
YARD = 0.9144


async def _mode(klien, kepala_admin, aktif: bool, pt: str = PT) -> None:
    r = await klien.put("/api/config/values", headers=kepala_admin, json={"items": [{
        "key": "inventory.mode_adaptasi", "value": aktif, "scope_type": "entity", "scope_id": pt,
        "reason": "uji Barang Masuk Manual"}]})
    assert r.status_code == 200, r.text


@pytest.fixture(scope="module")
async def h(sesi):
    """Admin berdiri di PT Kanda."""
    return await sesi("admin@kainnusantara.id", entitas=PT)


async def _produk(db, *, base: str = "meter", harga_pokok: float = 0) -> str:
    pid = f"prod_adp1_{uuid.uuid4().hex[:6]}"
    await db.products.insert_one({"id": pid, "sku": pid.upper(), "name": f"Kain {pid}", "base_unit": base,
                                  "grade": "A", "harga_pokok": harga_pokok, "status": "active"})
    return pid


async def _gudang(db) -> Dict[str, Any]:
    t = uuid.uuid4().hex[:6]
    bins = {k: f"bin_adp1_{t}_{k}" for k in ("A", "B")}
    wh = {"id": f"wh_adp1_{t}", "code": f"ADP1-{t}", "name": f"Gudang Uji BMM {t}", "roles": ["storage"],
          "sharing_mode": "shared", "entity_ids": [], "active": True, "is_active": True,
          "zones": [{"id": f"zone_adp1_{t}", "name": "Zona Z", "code": "Z", "racks": [
              {"id": f"rack_adp1_{t}", "name": "Rak R", "code": "R",
               "bins": [{"id": bid, "code": k, "name": k} for k, bid in bins.items()]}]}]}
    await db.warehouses.insert_one(dict(wh))
    return {"id": wh["id"], "bins": bins}


def _isi(wh: Dict[str, Any], pid: str, **baris: Any) -> Dict[str, Any]:
    line = {"product_id": pid, "lot": "LOT 7", "grade": "A", "unit": "yard", "lengths": [55, 52.5], **baris}
    # PP-15 — tiap dokumen uji surat jalan yang berbeda: nomor yang sama dari pemasok yang sama kini ditanyakan dulu.
    return {"warehouse_id": wh["id"], "supplier_name": "CV Pemasok Uji", "supplier_dn_number": f"SJ-{uuid.uuid4().hex[:8]}",
            "note": "uji BMM", "lines": [line]}


async def _draf(klien, h, body) -> Dict[str, Any]:
    r = await klien.post(URL, headers=h, json=body)
    assert r.status_code == 200, r.text
    return r.json()


async def _rolls(db, bmm_id: str):
    return await db.inventory_rolls.find({"acquired.ref_id": bmm_id}, {"_id": 0}).sort("roll_no", 1).to_list(100)


# ── mode & izin ──────────────────────────────────────────────────────────────────────────────────────────────────
async def test_mode_mati_ditolak(klien, db, h, kepala_admin):
    await _mode(klien, kepala_admin, False)   # tidak bergantung urutan berkas
    wh, pid = await _gudang(db), await _produk(db)
    r = await klien.post(URL, headers=h, json=_isi(wh, pid))
    assert r.status_code == 403, r.text
    assert r.json()["detail"]["code"] == "MODE_ADAPTASI_MATI"
    # draf lama (dibuat saat mode masih menyala) tetap tidak bisa diposting
    await db.manual_receipts.insert_one({
        "id": "bmm_adp1_lama", "number": "BMM-2612-9999", "entity_id": PT, "warehouse_id": wh["id"],
        "date": "2026-12-01", "status": "draft", "adaptasi": True, "roll_ids": [], "error": None,
        "lines": [{"line_id": "ln_1", "product_id": pid, "lot": "LOT 7", "grade": "A", "unit": "yard",
                   "unit_cost": None, "bin_id": None, "lengths": [10]}]})
    sebelum = await db.manual_receipts.find_one({"id": "bmm_adp1_lama"}, {"_id": 0})
    r = await klien.post(f"{URL}/bmm_adp1_lama/post", headers=h)
    assert r.status_code == 403 and r.json()["detail"]["code"] == "MODE_ADAPTASI_MATI", r.text
    assert await db.inventory_rolls.count_documents({"acquired.ref_id": "bmm_adp1_lama"}) == 0
    # diperiksa SEBELUM klaim: dokumen tidak ditulis sama sekali (tidak draft → posting → draft)
    assert await db.manual_receipts.find_one({"id": "bmm_adp1_lama"}, {"_id": 0}) == sebelum
    # dokumen lama tetap bisa dibaca
    r = await klien.get(f"{URL}/bmm_adp1_lama", headers=h)
    assert r.status_code == 200 and r.json()["number"] == "BMM-2612-9999", r.text


async def test_izin_manual_in_wajib(klien, db, h, kepala_admin, akun, sesi, peran_tanpa_acuan):
    await _mode(klien, kepala_admin, True)
    wh, pid = await _gudang(db), await _produk(db)
    lihat = await sesi(await akun(await peran_tanpa_acuan({"inventory": ["view"]}), entitas=(PT,)), entitas=PT)
    r = await klien.post(URL, headers=lihat, json=_isi(wh, pid))
    assert r.status_code == 403, r.text
    d = await _draf(klien, h, _isi(wh, pid))
    assert (await klien.post(f"{URL}/{d['id']}/post", headers=lihat)).status_code == 403
    assert (await klien.put(f"{URL}/{d['id']}", headers=lihat, json=_isi(wh, pid))).status_code == 403
    assert (await klien.post(f"{URL}/{d['id']}/cancel", headers=lihat, json={})).status_code == 403
    # inventory.view cukup untuk membaca
    assert (await klien.get(f"{URL}/{d['id']}", headers=lihat)).status_code == 200
    assert (await klien.get(URL, headers=lihat)).status_code == 200
    # pemegang inventory.manual_in boleh mencatat
    boleh = await sesi(await akun(await peran_tanpa_acuan({"inventory": ["view", "manual_in"]}), entitas=(PT,)),
                       entitas=PT)
    assert (await klien.post(URL, headers=boleh, json=_isi(wh, pid))).status_code == 200


# ── posting ──────────────────────────────────────────────────────────────────────────────────────────────────────
@pytest.fixture(scope="module")
async def bmm_diposting(klien, db, h, kepala_admin) -> Dict[str, Any]:
    await _mode(klien, kepala_admin, True)
    wh, pid = await _gudang(db), await _produk(db)
    jurnal = await db.journal_entries.count_documents({})
    saldo = await db.inventory_balances.find_one({"product_id": pid, "warehouse_id": wh["id"], "owner_entity_id": PT})
    d = await _draf(klien, h, _isi(wh, pid, bin_id=wh["bins"]["A"]))
    r = await klien.post(f"{URL}/{d['id']}/post", headers=h)
    assert r.status_code == 200, r.text
    return {"doc": r.json(), "draft": d, "wh": wh, "pid": pid, "jurnal": jurnal, "saldo_awal": saldo}


async def test_posting_membuat_roll_per_panjang(db, bmm_diposting):
    d, wh, pid = bmm_diposting["doc"], bmm_diposting["wh"], bmm_diposting["pid"]
    assert bmm_diposting["draft"]["status"] == "draft" and bmm_diposting["draft"]["number"] == d["number"]
    assert d["status"] == "posted" and d["number"].startswith("BMM-") and d["adaptasi"] is True
    assert d["posted_by"]["name"] and d["posted_at"] and d["error"] is None
    rolls = await _rolls(db, d["id"])
    assert [r["id"] for r in rolls] == d["roll_ids"] and d["total_rolls"] == 2
    assert [r["length_remaining"] for r in rolls] == [round(55 * YARD, 4), round(52.5 * YARD, 4)]
    assert d["total_qty"] == round(55 * YARD + 52.5 * YARD, 4)
    for r in rolls:
        assert r["status"] == "available" and r["dye_lot"] == "LOT 7" and r["lot"]
        assert r["acquired"]["via"] == "manual_receipt" and r["acquired"]["ref_id"] == d["id"]
        assert (r["owner_entity_id"], r["warehouse_id"], r["unit"]) == (PT, wh["id"], "meter")
        assert r["length_initial"] == r["length_remaining"]
        assert (r["bin_id"], r["bin_code"]) == (wh["bins"]["A"], "A")
        assert r["manual_receipt"]["number"] == d["number"] and r["manual_receipt"]["supplier_name"] == "CV Pemasok Uji"
    lot = await db.inventory_lots.find_one({"id": rolls[0]["lot_id"]}, {"_id": 0})
    assert lot and lot["product_id"] == pid   # lot ERP lahir dari kode "LOT 7" (B-2)
    movs = await db.inventory_movements.find({"source_doc_id": d["id"]}, {"_id": 0}).to_list(10)
    assert len(movs) == 2
    per_roll = {r["id"]: r for r in rolls}
    for m in movs:
        assert m["movement_type"] == "manual_receipt" and m["adaptasi"] is True and m["actor_name"]
        assert m["source_doc_type"] == "manual_receipt" and m["source_document"] == d["number"]
        assert m["quantity"] == per_roll[m["roll_id"]]["length_remaining"]
        assert (m["to_warehouse_id"], m["to_bin_id"], m["to_bin_code"]) == (wh["id"], wh["bins"]["A"], "A")
        assert m["book_date"] == d["date"]
    bal = await db.inventory_balances.find_one({"product_id": pid, "warehouse_id": wh["id"], "owner_entity_id": PT},
                                               {"_id": 0})
    assert bmm_diposting["saldo_awal"] is None and bal["on_hand_qty"] == round(55 * YARD + 52.5 * YARD, 2)
    assert bal["on_hand_roll_count"] == 2
    assert await db.journal_entries.count_documents({}) == bmm_diposting["jurnal"]   # A-1: tanpa jurnal


async def test_posting_kedua_409(klien, db, h, bmm_diposting):
    d = bmm_diposting["doc"]
    r = await klien.post(f"{URL}/{d['id']}/post", headers=h)
    assert r.status_code == 409, r.text
    assert "diposting" in r.json()["detail"]["message"]
    assert await db.inventory_rolls.count_documents({"acquired.ref_id": d["id"]}) == 2
    assert await db.inventory_movements.count_documents({"source_doc_id": d["id"]}) == 2
    # dokumen terposting tidak bisa diubah atau dibatalkan
    assert (await klien.put(f"{URL}/{d['id']}", headers=h, json=_isi(bmm_diposting["wh"], bmm_diposting["pid"]))
            ).status_code == 409
    assert (await klien.post(f"{URL}/{d['id']}/cancel", headers=h, json={})).status_code == 409


async def test_gagal_di_tengah_dikompensasi(klien, db, h, kepala_admin, monkeypatch):
    await _mode(klien, kepala_admin, True)
    from services import roll_service
    wh, pid = await _gudang(db), await _produk(db)
    d = await _draf(klien, h, _isi(wh, pid, lengths=[10, 20, 30]))
    asli, n = roll_service.create_inbound_roll, {"panggil": 0}

    async def _gagal_ketiga(*a, **kw):
        n["panggil"] += 1
        if n["panggil"] == 3:
            raise RuntimeError("uji: gangguan di tengah posting")
        return await asli(*a, **kw)
    monkeypatch.setattr(roll_service, "create_inbound_roll", _gagal_ketiga)
    r = await klien.post(f"{URL}/{d['id']}/post", headers=h)
    assert r.status_code == 500 and r.json()["detail"]["code"] == "BMM_GAGAL_DIPOSTING", r.text
    assert await db.inventory_rolls.count_documents({"acquired.ref_id": d["id"]}) == 0
    assert await db.inventory_movements.count_documents({"source_doc_id": d["id"]}) == 0
    bal = await db.inventory_balances.find_one({"product_id": pid, "warehouse_id": wh["id"], "owner_entity_id": PT})
    assert bal is None or bal["on_hand_qty"] == 0
    doc = await db.manual_receipts.find_one({"id": d["id"]}, {"_id": 0})
    assert doc["status"] == "draft" and doc["error"] and doc["roll_ids"] == []
    monkeypatch.setattr(roll_service, "create_inbound_roll", asli)
    r = await klien.post(f"{URL}/{d['id']}/post", headers=h)   # dicoba lagi sesudah gangguan → tepat 3 roll
    assert r.status_code == 200, r.text
    assert await db.inventory_rolls.count_documents({"acquired.ref_id": d["id"]}) == 3
    assert r.json()["error"] is None


def _lampau(menit: int) -> str:
    return (datetime.now(timezone.utc) - timedelta(minutes=menit)).isoformat()


async def _posting_mati(klien, db, h, monkeypatch, lengths=(10, 20, 30)) -> Dict[str, Any]:
    """Simulasi proses mati di tengah posting: 2 roll pertama lahir, proses berhenti sebelum roll ke-3 dan sebelum
    kompensasi (dokumen tertinggal `posting`); roll ke-2 kehilangan mutasinya & penandanya (mati di antara keduanya)."""
    from services import manual_receipt_service as svc
    from services import roll_service
    wh, pid = await _gudang(db), await _produk(db)
    d = await _draf(klien, h, _isi(wh, pid, unit="meter", lengths=list(lengths)))
    asli, asli_komp, n = roll_service.create_inbound_roll, svc._kompensasi, {"k": 0}

    async def _mati_ketiga(*a, **kw):
        n["k"] += 1
        if n["k"] == 3:
            raise RuntimeError("uji: proses mati")
        return await asli(*a, **kw)

    async def _tanpa_kompensasi(*a, **kw):
        raise RuntimeError("uji: proses mati sebelum kompensasi")
    monkeypatch.setattr(roll_service, "create_inbound_roll", _mati_ketiga)
    monkeypatch.setattr(svc, "_kompensasi", _tanpa_kompensasi)
    r = await klien.post(f"{URL}/{d['id']}/post", headers=h)
    monkeypatch.setattr(roll_service, "create_inbound_roll", asli)
    monkeypatch.setattr(svc, "_kompensasi", asli_komp)
    assert r.status_code == 500, r.text
    ids = [svc.roll_id_for(d["id"], d["lines"][0]["line_id"], k) for k in range(len(lengths))]
    assert await db.inventory_rolls.count_documents({"acquired.ref_id": d["id"]}) == 2
    await db.inventory_movements.delete_one({"id": f"mov_{ids[1]}"})
    await db.inventory_rolls.update_one({"id": ids[1]}, {"$unset": {"manual_receipt": "", "bin_code": "",
                                                                     "cost_missing": ""}})
    doc = await db.manual_receipts.find_one({"id": d["id"]}, {"_id": 0})
    assert doc["status"] == "posting" and doc["posting_token"] and doc["roll_ids"] == []
    return {"d": d, "ids": ids, "wh": wh, "pid": pid}


async def test_posting_terputus_diambil_alih(klien, db, h, kepala_admin, monkeypatch):
    await _mode(klien, kepala_admin, True)
    t = await _posting_mati(klien, db, h, monkeypatch)
    d, ids = t["d"], t["ids"]
    # keadaan macet terlihat di dokumen
    g = (await klien.get(f"{URL}/{d['id']}", headers=h)).json()
    assert g["status"] == "posting" and "diposting ulang sesudah 10 menit" in g["petunjuk_posting"]
    # masih segar (belum lewat KLAIM_BASI_MENIT) → tetap 409, tidak diambil alih
    r = await klien.post(f"{URL}/{d['id']}/post", headers=h)
    assert r.status_code == 409 and r.json()["detail"]["code"] == "SUDAH_DIPOSTING", r.text
    assert (await klien.post(f"{URL}/{d['id']}/cancel", headers=h, json={})).status_code == 409
    assert await db.inventory_rolls.count_documents({"acquired.ref_id": d["id"]}) == 2
    # basi → posting berikutnya mengambil alih: roll lama dipakai lagi, mutasi hilang ditulis, roll ke-3 dibuat
    await db.manual_receipts.update_one({"id": d["id"]}, {"$set": {"posting_beat_at": _lampau(11),
                                                                   "posting_started_at": _lampau(12)}})
    r = await klien.post(f"{URL}/{d['id']}/post", headers=h)
    assert r.status_code == 200, r.text
    p = r.json()
    assert p["status"] == "posted" and p["roll_ids"] == ids and p["total_rolls"] == 3 and p["petunjuk_posting"] == ""
    assert await db.inventory_rolls.count_documents({"acquired.ref_id": d["id"]}) == 3
    movs = await db.inventory_movements.find({"source_doc_id": d["id"]}, {"_id": 0}).to_list(10)
    assert sorted(m["id"] for m in movs) == sorted(f"mov_{i}" for i in ids)
    assert all(m["movement_type"] == "manual_receipt" and m["adaptasi"] is True and m["actor_name"] for m in movs)
    r2 = await db.inventory_rolls.find_one({"id": ids[1]}, {"_id": 0})
    assert r2["manual_receipt"]["number"] == d["number"] and r2["cost_missing"] is True
    bal = await db.inventory_balances.find_one({"product_id": t["pid"], "warehouse_id": t["wh"]["id"],
                                                "owner_entity_id": PT}, {"_id": 0})
    assert bal["on_hand_qty"] == 60 and bal["on_hand_roll_count"] == 3
    doc = await db.manual_receipts.find_one({"id": d["id"]}, {"_id": 0})
    assert "posting_token" not in doc and doc["posting_reclaimed"]["by"]["name"]


async def test_kompensasi_menyisakan_roll_terpakai(klien, db, h, kepala_admin, monkeypatch):
    await _mode(klien, kepala_admin, True)
    t = await _posting_mati(klien, db, h, monkeypatch)
    d, ids = t["d"], t["ids"]
    # roll pertama keburu dipakai (dicadangkan) sebelum posting yang mati diurus
    await db.inventory_rolls.update_one({"id": ids[0]}, {"$set": {
        "status": "reserved", "reserved_ref": {"type": "sales_order", "id": "so_adp1_x", "number": "SO-UJI-1"}}})
    no1 = (await db.inventory_rolls.find_one({"id": ids[0]}))["roll_no"]
    await db.manual_receipts.update_one({"id": d["id"]}, {"$set": {"posting_beat_at": _lampau(30)}})
    r = await klien.post(f"{URL}/{d['id']}/cancel", headers=h, json={"reason": "salah input"})
    assert r.status_code == 409 and r.json()["detail"]["code"] == "ROLL_SUDAH_DIPAKAI", r.text
    assert no1 in r.json()["detail"]["message"]
    assert await db.inventory_rolls.find_one({"id": ids[0]}) is not None           # roll terpakai tidak dihapus
    assert await db.inventory_rolls.find_one({"id": ids[1]}) is None               # roll yang belum tersentuh dihapus
    doc = await db.manual_receipts.find_one({"id": d["id"]}, {"_id": 0})
    assert doc["status"] == "posting" and doc["posting_failed"] is True and no1 in doc["error"]
    assert doc["rolls_tertahan"] == [ids[0]]
    g = (await klien.get(f"{URL}/{d['id']}", headers=h)).json()
    assert "Posting lagi" in g["petunjuk_posting"]
    # posting gagal-kompensasi boleh langsung diambil alih → selesai dengan tepat 3 roll
    r = await klien.post(f"{URL}/{d['id']}/post", headers=h)
    assert r.status_code == 200, r.text
    assert r.json()["roll_ids"] == ids
    assert await db.inventory_rolls.count_documents({"acquired.ref_id": d["id"]}) == 3
    assert await db.inventory_movements.count_documents({"source_doc_id": d["id"]}) == 3
    assert (await db.inventory_rolls.find_one({"id": ids[0]}))["status"] == "reserved"   # tidak ditimpa


async def _jadi_gagal(klien, db, h, monkeypatch) -> Dict[str, Any]:
    """Posting mati (2 dari 3 roll) + roll pertama keburu dicadangkan → batal atas posting basi → `posting_failed`."""
    t = await _posting_mati(klien, db, h, monkeypatch)
    d, ids = t["d"], t["ids"]
    await db.inventory_rolls.update_one({"id": ids[0]}, {"$set": {
        "status": "reserved", "reserved_ref": {"type": "sales_order", "id": "so_adp1_y", "number": "SO-UJI-2"}}})
    await db.manual_receipts.update_one({"id": d["id"]}, {"$set": {"posting_beat_at": _lampau(30)}})
    r = await klien.post(f"{URL}/{d['id']}/cancel", headers=h, json={})
    assert r.status_code == 409 and r.json()["detail"]["code"] == "ROLL_SUDAH_DIPAKAI", r.text
    assert (await db.manual_receipts.find_one({"id": d["id"]}))["posting_failed"] is True
    return t


async def _mutasi_yatim(db, bmm_id: str) -> int:
    movs = await db.inventory_movements.find({"source_doc_id": bmm_id}, {"_id": 0, "roll_id": 1}).to_list(50)
    ada = {r["id"] async for r in db.inventory_rolls.find({"id": {"$in": [m["roll_id"] for m in movs]}}, {"id": 1})}
    return sum(1 for m in movs if m["roll_id"] not in ada)


async def test_ambil_alih_gagal_dilindungi_detak(klien, db, h, kepala_admin, monkeypatch):
    """Posting `posting_failed` yang SEDANG diselesaikan pemanggil A tidak bisa diambil alih pemanggil B (post/cancel →
    409): pengambilalihan mencabut `posting_failed`, A hanya dilindungi detaknya. A selesai dengan tepat 3 roll & 3 mutasi,
    tanpa mutasi yatim."""
    from services import roll_service
    await _mode(klien, kepala_admin, True)
    t = await _jadi_gagal(klien, db, h, monkeypatch)
    d = t["d"]
    asli, n = roll_service.create_inbound_roll, {"k": 0}
    berhenti, lanjut = asyncio.Event(), asyncio.Event()

    async def _jeda(*a, **kw):
        out = await asli(*a, **kw)
        n["k"] += 1
        if n["k"] == 2:   # A berhenti di tengah putaran roll
            berhenti.set()
            await lanjut.wait()
        return out
    monkeypatch.setattr(roll_service, "create_inbound_roll", _jeda)
    ta = asyncio.create_task(klien.post(f"{URL}/{d['id']}/post", headers=h))
    try:
        await asyncio.wait_for(berhenti.wait(), 30)
        doc = await db.manual_receipts.find_one({"id": d["id"]}, {"_id": 0})
        assert doc["posting_failed"] is False and "rolls_tertahan" not in doc and doc["posting_reclaimed"]["failed"]
        rb = await klien.post(f"{URL}/{d['id']}/post", headers=h)
        assert rb.status_code == 409 and rb.json()["detail"]["code"] == "SUDAH_DIPOSTING", rb.text
        rc = await klien.post(f"{URL}/{d['id']}/cancel", headers=h, json={})
        assert rc.status_code == 409, rc.text
    finally:
        lanjut.set()
        ra = await asyncio.wait_for(ta, 30)
    monkeypatch.setattr(roll_service, "create_inbound_roll", asli)
    assert ra.status_code == 200, ra.text
    assert ra.json()["status"] == "posted" and ra.json()["roll_ids"] == t["ids"]
    assert await db.inventory_rolls.count_documents({"acquired.ref_id": d["id"]}) == 3
    assert await db.inventory_movements.count_documents({"source_doc_id": d["id"]}) == 3
    assert await _mutasi_yatim(db, d["id"]) == 0


async def test_ambil_alih_membetulkan_mutasi_yatim_dan_basi(klien, db, h, kepala_admin, monkeypatch):
    """Posting tertinggal dengan mutasi `mov_<roll>` basi (qty tidak cocok) dan mutasi yatim (rollnya sudah tidak ada):
    pengambilalihan mengganti yang basi dan menyapu yang yatim."""
    await _mode(klien, kepala_admin, True)
    t = await _posting_mati(klien, db, h, monkeypatch)
    d, ids = t["d"], t["ids"]
    await db.inventory_movements.update_one({"id": f"mov_{ids[0]}"}, {"$set": {"quantity": 999.0}})   # basi
    await db.inventory_movements.insert_one({"id": "mov_roll_adp1_yatim", "movement_type": "manual_receipt",
                                             "source_doc_id": d["id"], "roll_id": "roll_adp1_yatim", "quantity": 5})
    await db.manual_receipts.update_one({"id": d["id"]}, {"$set": {"posting_beat_at": _lampau(15)}})
    r = await klien.post(f"{URL}/{d['id']}/post", headers=h)
    assert r.status_code == 200, r.text
    movs = {m["id"]: m async for m in db.inventory_movements.find({"source_doc_id": d["id"]}, {"_id": 0})}
    assert sorted(movs) == sorted(f"mov_{i}" for i in ids)
    assert movs[f"mov_{ids[0]}"]["quantity"] == 10 and movs[f"mov_{ids[0]}"]["actor_name"]


async def test_kompensasi_tertahan_diberitahukan_ke_pemanggil(klien, db, h, kepala_admin, monkeypatch):
    """Posting yang diambil alih lalu gagal sementara ada roll terpakai: jawaban menyebut roll yang dibiarkan."""
    from services import roll_service
    await _mode(klien, kepala_admin, True)
    t = await _jadi_gagal(klien, db, h, monkeypatch)
    d = t["d"]
    no1 = (await db.inventory_rolls.find_one({"id": t["ids"][0]}))["roll_no"]
    asli = roll_service.create_inbound_roll

    async def _rusak(*a, **kw):
        raise RuntimeError("uji: gangguan saat menyelesaikan")
    monkeypatch.setattr(roll_service, "create_inbound_roll", _rusak)
    r = await klien.post(f"{URL}/{d['id']}/post", headers=h)
    monkeypatch.setattr(roll_service, "create_inbound_roll", asli)
    assert r.status_code == 500 and r.json()["detail"]["code"] == "POSTING_TERHENTI", r.text
    assert no1 in r.json()["detail"]["message"] and "Posting lagi" in r.json()["detail"]["message"]
    assert (await db.manual_receipts.find_one({"id": d["id"]}))["posting_failed"] is True
    assert (await klien.post(f"{URL}/{d['id']}/post", headers=h)).status_code == 200


async def test_tugas_dibatalkan_sungguhan_tetap_dikompensasi(db, h, klien, kepala_admin, monkeypatch):
    """`task.cancel()` sungguhan di tengah putaran roll, lalu dibatalkan LAGI saat kompensasi berjalan: kompensasi
    (tugas terpisah di balik shield, dirujuk kuat) tetap selesai."""
    from services import manual_receipt_service as svc
    from services import roll_service
    await _mode(klien, kepala_admin, True)
    wh, pid = await _gudang(db), await _produk(db)
    d = await _draf(klien, h, _isi(wh, pid, lengths=[10, 20, 30]))
    asli, asli_hitung, n = roll_service.create_inbound_roll, svc._hitung_ulang, {"k": 0}
    berhenti, komp_mulai, komp_lanjut = asyncio.Event(), asyncio.Event(), asyncio.Event()

    async def _gantung_ketiga(*a, **kw):
        n["k"] += 1
        if n["k"] == 3:
            berhenti.set()
            await asyncio.Event().wait()   # menggantung sampai dibatalkan
        return await asli(*a, **kw)

    async def _hitung_tertahan(*a, **kw):
        komp_mulai.set()
        await komp_lanjut.wait()
        return await asli_hitung(*a, **kw)
    monkeypatch.setattr(roll_service, "create_inbound_roll", _gantung_ketiga)
    monkeypatch.setattr(svc, "_hitung_ulang", _hitung_tertahan)
    admin = await db.users.find_one({"email": "admin@kainnusantara.id"}, {"_id": 0})
    tugas = asyncio.create_task(svc.post(d["id"], admin))
    await asyncio.wait_for(berhenti.wait(), 30)
    tugas.cancel()                                   # klien putus / server berhenti
    await asyncio.wait_for(komp_mulai.wait(), 30)
    tugas.cancel()                                   # dibatalkan lagi saat kompensasi berjalan
    with pytest.raises(asyncio.CancelledError):
        await tugas
    assert svc._TUGAS_LATAR, "tugas kompensasi harus tetap dirujuk"
    komp_lanjut.set()
    await asyncio.wait_for(asyncio.gather(*list(svc._TUGAS_LATAR)), 30)
    monkeypatch.setattr(roll_service, "create_inbound_roll", asli)
    monkeypatch.setattr(svc, "_hitung_ulang", asli_hitung)
    assert await db.inventory_rolls.count_documents({"acquired.ref_id": d["id"]}) == 0
    assert await db.inventory_movements.count_documents({"source_doc_id": d["id"]}) == 0
    doc = await db.manual_receipts.find_one({"id": d["id"]}, {"_id": 0})
    assert doc["status"] == "draft" and doc["error"] and "posting_token" not in doc
    assert (await klien.post(f"{URL}/{d['id']}/post", headers=h)).status_code == 200


async def _potong(db, rid: str, ambil: float) -> Dict[str, Any]:
    """Tiru `roll_service._split_roll` + `insert_child_roll` (alokasi sebagian SO): `length_initial` & `length_remaining`
    induk turun, anak `reserved` menyalin roll (termasuk `acquired`) + `parent_roll_id`; induk tanpa mutasi baru."""
    induk = await db.inventory_rolls.find_one({"id": rid}, {"_id": 0})
    await db.inventory_rolls.update_one({"id": rid}, {"$set": {
        "length_remaining": round(induk["length_remaining"] - ambil, 2),
        "length_initial": round(induk["length_initial"] - ambil, 2)}})
    anak = {**induk, "id": f"roll_adp1a_{uuid.uuid4().hex[:8]}", "roll_no": f"{induk['roll_no']}-A",
            "length_initial": ambil, "length_remaining": ambil, "status": "reserved",
            "reserved_ref": {"type": "sales_order", "id": "so_adp1_potong"}, "parent_roll_id": rid, "root_roll_id": rid}
    await db.inventory_rolls.insert_one(dict(anak))
    return anak


async def _jumlah_fisik(db, bmm_id: str) -> float:
    return round(sum([float(r["length_remaining"]) async for r in db.inventory_rolls.find(
        {"acquired.ref_id": bmm_id}, {"_id": 0, "length_remaining": 1})]), 4)


async def _jumlah_mutasi(db, bmm_id: str) -> float:
    return round(sum([float(m["quantity"]) async for m in db.inventory_movements.find(
        {"source_doc_id": bmm_id}, {"_id": 0, "quantity": 1})]), 4)


async def test_lanjut_mutasi_tetap_rencana_sesudah_dipotong(klien, db, h, kepala_admin, monkeypatch):
    """Roll yang dipotong (alokasi sebagian) selama dokumen tertahan `posting`: pengambilalihan menilai & menulis mutasi
    dari RENCANA baris (10), bukan `length_initial` roll yang sudah turun (6)."""
    await _mode(klien, kepala_admin, True)
    t = await _posting_mati(klien, db, h, monkeypatch)
    d, ids = t["d"], t["ids"]
    await _potong(db, ids[0], 4)
    await db.manual_receipts.update_one({"id": d["id"]}, {"$set": {"posting_beat_at": _lampau(15)}})
    r = await klien.post(f"{URL}/{d['id']}/post", headers=h)
    assert r.status_code == 200, r.text
    movs = {m["id"]: m async for m in db.inventory_movements.find({"source_doc_id": d["id"]}, {"_id": 0})}
    assert sorted(movs) == sorted(f"mov_{i}" for i in ids)
    assert [movs[f"mov_{i}"]["quantity"] for i in ids] == [10, 20, 30]   # mov_R tetap 10 (rencana)
    assert (await db.inventory_rolls.find_one({"id": ids[0]}))["length_remaining"] == 6
    assert await _jumlah_fisik(db, d["id"]) == 60 == await _jumlah_mutasi(db, d["id"])   # 6 + 4 (anak) + 20 + 30


async def test_kompensasi_menahan_induk_yang_dipotong(klien, db, h, kepala_admin, monkeypatch):
    """Induk yang sudah dipotong tetap `available` dengan panjang awal = sisa dan tanpa mutasi baru — kompensasi
    mengenalinya (panjang ≠ rencana, dirujuk anak) dan TIDAK menghapusnya; lanjutan posting tidak menghitung ganda."""
    await _mode(klien, kepala_admin, True)
    t = await _posting_mati(klien, db, h, monkeypatch)
    d, ids = t["d"], t["ids"]
    anak = await _potong(db, ids[0], 4)
    await db.manual_receipts.update_one({"id": d["id"]}, {"$set": {"posting_beat_at": _lampau(15)}})
    r = await klien.post(f"{URL}/{d['id']}/cancel", headers=h, json={})
    assert r.status_code == 409 and r.json()["detail"]["code"] == "ROLL_SUDAH_DIPAKAI", r.text
    induk = await db.inventory_rolls.find_one({"id": ids[0]}, {"_id": 0})
    assert induk is not None and induk["length_remaining"] == 6                     # sisa di rak tidak dihapus
    doc = await db.manual_receipts.find_one({"id": d["id"]}, {"_id": 0})
    assert ids[0] in doc["rolls_tertahan"] and anak["id"] in doc["rolls_tertahan"] and doc["posting_failed"] is True
    assert await db.inventory_rolls.find_one({"id": ids[1]}) is None                # yang utuh tetap dihapus
    r = await klien.post(f"{URL}/{d['id']}/post", headers=h)
    assert r.status_code == 200, r.text
    assert (await db.inventory_rolls.find_one({"id": ids[0]}))["length_remaining"] == 6   # tidak lahir lagi 10 m
    assert await db.inventory_rolls.count_documents({"acquired.ref_id": d["id"]}) == 4
    assert await _jumlah_fisik(db, d["id"]) == 60 == await _jumlah_mutasi(db, d["id"])   # tanpa hitung ganda potongan


async def test_kompensasi_diabaikan_jawaban_diambil_alih(klien, db, h, kepala_admin, monkeypatch):
    """Kompensasi yang mendapati tokennya hilang di tengah (diambil alih proses lain) berhenti; jawaban `post` menyebut
    diambil alih — bukan "roll sudah dihapus lagi dan dokumen kembali draf"."""
    from services import manual_receipt_service as svc
    from services import roll_service
    await _mode(klien, kepala_admin, True)
    wh, pid = await _gudang(db), await _produk(db)
    d = await _draf(klien, h, _isi(wh, pid, unit="meter", lengths=[10, 20, 30]))
    asli, asli_milik, n = roll_service.create_inbound_roll, svc._masih_milik, {"k": 0, "komp": 0, "rusak": False}

    async def _rusak_ketiga(*a, **kw):
        n["k"] += 1
        if n["k"] == 3:
            n["rusak"] = True
            raise RuntimeError("uji: gangguan")
        return await asli(*a, **kw)

    async def _milik(receipt_id, tok):
        if n["rusak"]:
            n["komp"] += 1
            if n["komp"] == 3:   # awal kompensasi, roll 1 → lalu proses lain mengambil alih sebelum roll 2
                await db.manual_receipts.update_one({"id": receipt_id}, {"$set": {"posting_token": "pst_proses_lain"}})
        return await asli_milik(receipt_id, tok)
    monkeypatch.setattr(roll_service, "create_inbound_roll", _rusak_ketiga)
    monkeypatch.setattr(svc, "_masih_milik", _milik)
    r = await klien.post(f"{URL}/{d['id']}/post", headers=h)
    monkeypatch.setattr(roll_service, "create_inbound_roll", asli)
    monkeypatch.setattr(svc, "_masih_milik", asli_milik)
    assert r.status_code == 409 and r.json()["detail"]["code"] == "POSTING_DIAMBIL_ALIH", r.text
    assert "dihapus lagi" not in r.json()["detail"]["message"] and "diambil alih" in r.json()["detail"]["message"]
    doc = await db.manual_receipts.find_one({"id": d["id"]}, {"_id": 0})
    assert doc["status"] == "posting" and doc["posting_token"] == "pst_proses_lain"   # milik proses lain, tidak disentuh
    assert await db.inventory_rolls.count_documents({"acquired.ref_id": d["id"]}) == 1   # berhenti di tengah


async def test_galat_kompensasi_sesudah_batal_dicatat(db, h, klien, kepala_admin, monkeypatch, caplog):
    """Penunggu kompensasi sudah dibatalkan, lalu kompensasinya gagal: galatnya tetap dicatat (logger.error lewat
    callback selesai), tidak hilang diam-diam."""
    from services import manual_receipt_service as svc
    from services import roll_service
    await _mode(klien, kepala_admin, True)
    caplog.set_level(logging.ERROR, logger="services.manual_receipt_service")
    wh, pid = await _gudang(db), await _produk(db)
    d = await _draf(klien, h, _isi(wh, pid, lengths=[10, 20, 30]))
    asli, asli_hitung, n = roll_service.create_inbound_roll, svc._hitung_ulang, {"k": 0}
    berhenti, komp_mulai, komp_lanjut = asyncio.Event(), asyncio.Event(), asyncio.Event()

    async def _gantung_ketiga(*a, **kw):
        n["k"] += 1
        if n["k"] == 3:
            berhenti.set()
            await asyncio.Event().wait()
        return await asli(*a, **kw)

    async def _hitung_rusak(*a, **kw):
        komp_mulai.set()
        await komp_lanjut.wait()
        raise RuntimeError("uji: kompensasi rusak")
    monkeypatch.setattr(roll_service, "create_inbound_roll", _gantung_ketiga)
    monkeypatch.setattr(svc, "_hitung_ulang", _hitung_rusak)
    admin = await db.users.find_one({"email": "admin@kainnusantara.id"}, {"_id": 0})
    tugas = asyncio.create_task(svc.post(d["id"], admin))
    await asyncio.wait_for(berhenti.wait(), 30)
    tugas.cancel()
    await asyncio.wait_for(komp_mulai.wait(), 30)
    tugas.cancel()
    with pytest.raises(asyncio.CancelledError):
        await tugas
    latar = list(svc._TUGAS_LATAR)
    komp_lanjut.set()
    await asyncio.wait_for(asyncio.gather(*latar, return_exceptions=True), 30)
    await asyncio.sleep(0)
    monkeypatch.setattr(roll_service, "create_inbound_roll", asli)
    monkeypatch.setattr(svc, "_hitung_ulang", asli_hitung)
    catat = [x.getMessage() for x in caplog.records if x.levelno >= logging.ERROR]
    assert any("kompensasi posting gagal" in m and "kompensasi rusak" in m for m in catat), catat
    assert not svc._TUGAS_LATAR or all(x not in svc._TUGAS_LATAR for x in latar)


async def test_dibatalkan_di_tengah_tetap_dikompensasi(db, h, klien, kepala_admin, monkeypatch):
    """CancelledError (klien putus, server berhenti/dimuat ulang) = BaseException: kompensasi tetap jalan."""
    from services import manual_receipt_service as svc
    from services import roll_service
    await _mode(klien, kepala_admin, True)
    wh, pid = await _gudang(db), await _produk(db)
    d = await _draf(klien, h, _isi(wh, pid, lengths=[10, 20, 30]))
    asli, n = roll_service.create_inbound_roll, {"k": 0}

    async def _batal_ketiga(*a, **kw):
        n["k"] += 1
        if n["k"] == 3:
            raise asyncio.CancelledError()
        return await asli(*a, **kw)
    monkeypatch.setattr(roll_service, "create_inbound_roll", _batal_ketiga)
    admin = await db.users.find_one({"email": "admin@kainnusantara.id"}, {"_id": 0})
    with pytest.raises(asyncio.CancelledError):
        await svc.post(d["id"], admin)
    monkeypatch.setattr(roll_service, "create_inbound_roll", asli)
    assert await db.inventory_rolls.count_documents({"acquired.ref_id": d["id"]}) == 0
    assert await db.inventory_movements.count_documents({"source_doc_id": d["id"]}) == 0
    doc = await db.manual_receipts.find_one({"id": d["id"]}, {"_id": 0})
    assert doc["status"] == "draft" and doc["error"] and "posting_token" not in doc
    assert (await klien.post(f"{URL}/{d['id']}/post", headers=h)).status_code == 200


async def test_zona_beku_ditolak(klien, db, h, kepala_admin):
    await _mode(klien, kepala_admin, True)
    wh, pid = await _gudang(db), await _produk(db)
    await db.cycle_count_sessions.insert_one({
        "id": f"cc_adp1_{uuid.uuid4().hex[:8]}", "mode": "registration", "status": "counting", "name": "REG uji beku",
        "warehouse_id": wh["id"], "warehouse_name": "Gudang Uji BMM",
        "freeze": {"active": True, "mode": "zone", "warehouse_id": wh["id"], "bin_ids": [wh["bins"]["A"]],
                   "label": "Z-R-A"}})
    d = await _draf(klien, h, _isi(wh, pid, bin_id=wh["bins"]["A"]))
    r = await klien.post(f"{URL}/{d['id']}/post", headers=h)
    assert r.status_code == 409, r.text
    assert r.json()["detail"]["code"] == "REGISTRATION_FREEZE" and "dibekukan" in r.json()["detail"]["message"]
    assert await db.inventory_rolls.count_documents({"acquired.ref_id": d["id"]}) == 0
    doc = await db.manual_receipts.find_one({"id": d["id"]}, {"_id": 0})
    assert doc["status"] == "draft" and doc["error"] is None   # ditolak sebelum klaim: dokumen tidak ditulis
    # rak lain di gudang yang sama tidak beku → boleh
    r = await klien.put(f"{URL}/{d['id']}", headers=h, json=_isi(wh, pid, bin_id=wh["bins"]["B"]))
    assert r.status_code == 200, r.text
    assert (await klien.post(f"{URL}/{d['id']}/post", headers=h)).status_code == 200


async def test_gedung_pendaftaran_tetap_boleh(klien, db, h, kepala_admin):
    await _mode(klien, kepala_admin, True)
    wh, pid = await _gudang(db), await _produk(db)
    await db.cycle_count_sessions.insert_one({
        "id": f"cc_adp1_{uuid.uuid4().hex[:8]}", "mode": "registration", "status": "approved", "name": "REG uji selesai",
        "warehouse_id": wh["id"], "freeze": {"active": False, "mode": "warehouse", "warehouse_id": wh["id"]}})
    # "Tambah Stok" (stok awal manual) tertutup untuk gedung berpendaftaran (FIX-3a) …
    r = await klien.post("/api/inventory/initial-stock", headers=h, json={
        "product_id": pid, "warehouse_id": wh["id"], "lot": "LOT 7", "quantity": 10})
    assert r.status_code == 410, r.text
    # … BMM (barang datang baru) tidak
    d = await _draf(klien, h, _isi(wh, pid, bin_id=wh["bins"]["A"]))
    r = await klien.post(f"{URL}/{d['id']}/post", headers=h)
    assert r.status_code == 200, r.text
    assert r.json()["status"] == "posted" and r.json()["total_rolls"] == 2


# ── HPP (B-5) ────────────────────────────────────────────────────────────────────────────────────────────────────
async def test_hpp_kosong_pakai_master(klien, db, h, kepala_admin):
    await _mode(klien, kepala_admin, True)
    wh, pid = await _gudang(db), await _produk(db, harga_pokok=12500)
    d = await _draf(klien, h, _isi(wh, pid))
    p = (await klien.post(f"{URL}/{d['id']}/post", headers=h)).json()
    for r in await _rolls(db, p["id"]):
        assert r["unit_cost"] == 12500 and r["cost_missing"] is False
    # HPP diisi per satuan baris (yard) → dikonversi ke satuan dasar; NILAI roll tetap = panjang yard × HPP/yard
    d = await _draf(klien, h, _isi(wh, pid, unit_cost=10000, lengths=[55]))
    p = (await klien.post(f"{URL}/{d['id']}/post", headers=h)).json()
    (r,) = await _rolls(db, p["id"])
    assert r["unit_cost"] == round(10000 * 55 / round(55 * YARD, 4), 4) and r["cost_missing"] is False
    assert abs(r["length_remaining"] * r["unit_cost"] - 550000) < 1


async def test_hpp_master_kosong_cost_missing(klien, db, h, kepala_admin):
    await _mode(klien, kepala_admin, True)
    wh, pid = await _gudang(db), await _produk(db, harga_pokok=0)
    d = await _draf(klien, h, _isi(wh, pid, lengths=[30]))
    p = (await klien.post(f"{URL}/{d['id']}/post", headers=h)).json()
    (r,) = await _rolls(db, p["id"])
    assert r["unit_cost"] is None and r["cost_missing"] is True
    # GUDANG-1 (U08) — rollnya muncul di Buku Besar › Harga Pokok Stok, dan Keuangan mengisinya di sana (tanpa jurnal: mode adaptasi)
    hpk = "/api/finance/harga-pokok"
    daftar = (await klien.get(hpk, headers=h, params={"page_size": 200})).json()
    baris = next(x for x in daftar["items"] if pid in x["product_ids"])
    assert (baris["roll"], baris["asal"], daftar["dijurnal"]) == (1, ["Barang Masuk Manual"], False)
    isi = {"kelompok": [{"product_ids": [pid], "satuan": baris["satuan"], "nama": "Kain", "harga": 15000}], "dilihat_pada": daftar["dilihat_pada"]}
    res = await klien.post(hpk, headers={**h, "Idempotency-Key": f"adp1-{uuid.uuid4().hex}"}, json=isi)
    assert res.status_code == 200 and res.json()["roll"] == 1, res.text
    r2 = await db.inventory_rolls.find_one({"id": r["id"]}, {"_id": 0})
    assert r2["unit_cost"] == 15000 and r2["cost_missing"] is False
    isi["kelompok"][0]["harga"] = 16000   # sudah terisi: tidak ditimpa
    res = await klien.post(hpk, headers={**h, "Idempotency-Key": f"adp1-{uuid.uuid4().hex}"}, json=isi)
    assert res.json()["roll"] == 0 and (await db.inventory_rolls.find_one({"id": r["id"]}))["unit_cost"] == 15000, res.text


# ── mode dimatikan sesudah draf ──────────────────────────────────────────────────────────────────────────────────
async def test_mode_dimatikan_setelah_draft(klien, db, h, kepala_admin):
    await _mode(klien, kepala_admin, True)
    wh, pid = await _gudang(db), await _produk(db)
    d = await _draf(klien, h, _isi(wh, pid))
    await _mode(klien, kepala_admin, False)
    try:
        r = await klien.post(f"{URL}/{d['id']}/post", headers=h)
        assert r.status_code == 403 and r.json()["detail"]["code"] == "MODE_ADAPTASI_MATI", r.text
        assert await db.inventory_rolls.count_documents({"acquired.ref_id": d["id"]}) == 0
        assert (await db.manual_receipts.find_one({"id": d["id"]}))["status"] == "draft"
        assert (await klien.put(f"{URL}/{d['id']}", headers=h, json=_isi(wh, pid))).status_code == 403
        assert (await klien.post(f"{URL}/{d['id']}/cancel", headers=h, json={})).status_code == 403
        assert (await klien.get(f"{URL}/{d['id']}", headers=h)).status_code == 200
    finally:
        await _mode(klien, kepala_admin, True)
    assert (await klien.post(f"{URL}/{d['id']}/post", headers=h)).status_code == 200


# ── cetak label (sumber `manual_receipt:<id>`) ───────────────────────────────────────────────────────────────────
async def test_preview_cetak_sumber_bmm(klien, h, bmm_diposting):
    d = bmm_diposting["doc"]
    r = await klien.post("/api/rfid/print-jobs/preview", headers=h, json={"source": f"manual_receipt:{d['id']}"})
    assert r.status_code == 200, r.text
    p = r.json()
    assert [x["roll_id"] for x in p["rows"]] == d["roll_ids"]
    assert p["source_label"] == d["number"] and p["doc_rolls"] == 2 and p["print_count"] == 2
    assert all(x["lot"] == "LOT 7" for x in p["rows"])   # label mencetak lot persis (dye_lot, B-2)
    r = await klien.post("/api/rfid/print-jobs/preview", headers=h, json={"source": "manual_receipt:bmm_tidak_ada"})
    assert r.status_code == 200 and r.json()["can_create"] is False
    # uji pakai T3 — rincian BMM: roll baru "belum dicetak"; sesudah job cetak dibuat → "menunggu cetak (PJ…)", BUKAN
    # "sudah ada tag" (tag sudah terbentuk tetapi label masih antre) — keputusan cetak yang sama dengan rencana cetak
    sebelum = (await klien.get(f"{URL}/{d['id']}", headers=h)).json()
    assert {x["label_state"] for x in sebelum["rolls"]} == {"none"}, sebelum["rolls"]
    c = await klien.post("/api/rfid/print-jobs", headers=h, json={
        "roll_ids": d["roll_ids"], "kind": "rfid_tag", "source": f"manual_receipt:{d['id']}"})
    assert c.status_code == 200, c.text
    sesudah = (await klien.get(f"{URL}/{d['id']}", headers=h)).json()
    assert all(x["rfid_tag_id"] for x in sesudah["rolls"]), sesudah["rolls"]
    assert [(x["label_state"], x["label_job"]) for x in sesudah["rolls"]] == [("queued", c.json()["job_number"])] * 2
    # posting melahirkan roll belum bertag → daftar Tulis Tag C5 & web ikut seketika (topik `rfid`)
    from services.live_topics import topics_for
    assert topics_for("/api/inventory/manual-receipts/bmm_0123456789ab/post") == ["inventory", "rfid"]
    assert "rfid" not in topics_for("/api/inventory/manual-receipts/bmm_0123456789ab")


# ── draf: ubah, batal, validasi, daftar ──────────────────────────────────────────────────────────────────────────
async def test_draf_ubah_dan_batal(klien, db, h, kepala_admin):
    await _mode(klien, kepala_admin, True)
    wh, pid = await _gudang(db), await _produk(db)
    d = await _draf(klien, h, {"warehouse_id": wh["id"], "lines": []})   # draf boleh tanpa baris
    assert d["status"] == "draft" and d["total_rolls"] == 0 and d["entity_id"] == PT and d["petunjuk"]
    r = await klien.post(f"{URL}/{d['id']}/post", headers=h)
    assert r.status_code == 400, r.text   # posting butuh ≥ 1 roll
    r = await klien.put(f"{URL}/{d['id']}", headers=h, json=_isi(wh, pid, lengths=["52,5", "10"]))
    assert r.status_code == 200, r.text
    u = r.json()
    assert u["lines"][0]["lengths"] == [52.5, 10] and u["total_rolls"] == 2 and u["lines"][0]["line_id"]
    assert u["lines"][0]["product_name"] and u["warehouse_name"]
    r = await klien.post(f"{URL}/{d['id']}/cancel", headers=h, json={"reason": "salah gudang"})
    assert r.status_code == 200 and r.json()["status"] == "cancelled", r.text
    assert (await klien.post(f"{URL}/{d['id']}/post", headers=h)).status_code == 409
    assert (await klien.put(f"{URL}/{d['id']}", headers=h, json=_isi(wh, pid))).status_code == 409
    assert (await klien.post(f"{URL}/{d['id']}/cancel", headers=h, json={})).status_code == 409


async def test_hpp_tersembunyi_dan_kirim_ulang(klien, db, h, kepala_admin, akun, sesi, peran_tanpa_acuan):
    """HPP baris hanya tampil bagi pemegang izin lihat HPP; draf yang diubah tanpa izin itu tidak menghapus HPP-nya.
    Kirim ulang ber-Idempotency-Key = satu draf."""
    await _mode(klien, kepala_admin, True)
    wh, pid = await _gudang(db), await _produk(db)
    gudang = await sesi(await akun(await peran_tanpa_acuan({"inventory": ["view", "manual_in"]}), entitas=(PT,)),
                        entitas=PT)
    # tanpa izin lihat HPP: isian HPP ditolak (layar menyembunyikannya); kosong boleh (HPP master)
    r = await klien.post(URL, headers=gudang, json=_isi(wh, pid, unit_cost=9000))
    assert r.status_code == 403 and r.json()["detail"]["code"] == "HPP_TANPA_IZIN", r.text
    d = await _draf(klien, gudang, _isi(wh, pid))
    assert "unit_cost" not in d["lines"][0]
    r = await klien.put(f"{URL}/{d['id']}", headers=h, json={**_isi(wh, pid, unit_cost=9000),
                                                              "lines": [{**_isi(wh, pid, unit_cost=9000)["lines"][0],
                                                                         "line_id": d["lines"][0]["line_id"]}]})
    assert r.status_code == 200, r.text   # pemegang izin HPP mengisinya
    assert (await db.manual_receipts.find_one({"id": d["id"]}))["lines"][0]["unit_cost"] == 9000
    r = await klien.put(f"{URL}/{d['id']}", headers=gudang, json=_isi(wh, pid, unit_cost=8000))
    assert r.status_code == 403 and r.json()["detail"]["code"] == "HPP_TANPA_IZIN", r.text
    body = _isi(wh, pid, lengths=[40])
    body["lines"][0]["line_id"] = d["lines"][0]["line_id"]
    r = await klien.put(f"{URL}/{d['id']}", headers=gudang, json=body)
    assert r.status_code == 200, r.text
    doc = await db.manual_receipts.find_one({"id": d["id"]})
    assert doc["lines"][0]["unit_cost"] == 9000 and doc["lines"][0]["lengths"] == [40]
    assert (await klien.get(f"{URL}/{d['id']}", headers=h)).json()["lines"][0]["unit_cost"] == 9000
    kunci = {**h, "Idempotency-Key": f"adp1-{uuid.uuid4().hex}"}
    isi = _isi(wh, pid)
    a = await klien.post(URL, headers=kunci, json=isi)
    b = await klien.post(URL, headers=kunci, json=isi)
    assert a.status_code == b.status_code == 200 and a.json()["id"] == b.json()["id"]
    assert await db.manual_receipts.count_documents({"id": a.json()["id"]}) == 1


async def test_grade_baris_dan_bawaan_master(klien, db, h, kepala_admin):
    await _mode(klien, kepala_admin, True)
    wh, pid = await _gudang(db), await _produk(db)
    await db.products.update_one({"id": pid}, {"$set": {"grade": "B"}})
    d = await _draf(klien, h, _isi(wh, pid, grade="", lengths=[12]))
    assert d["lines"][0]["grade"] == "B"   # kosong = grade master
    body = _isi(wh, pid, grade="A1", lengths=[12])
    r = await klien.put(f"{URL}/{d['id']}", headers=h, json=body)
    assert r.status_code == 200 and r.json()["lines"][0]["grade"] == "A1", r.text
    p = (await klien.post(f"{URL}/{d['id']}/post", headers=h)).json()
    (roll,) = await _rolls(db, p["id"])
    assert roll["grade"] == "A1"   # grade baris dipakai, bukan grade master


async def test_validasi_draf(klien, db, h, kepala_admin):
    await _mode(klien, kepala_admin, True)
    wh, pid = await _gudang(db), await _produk(db)
    kasus = [
        (_isi(wh, pid, unit="hasta"), 400, "Satuan"),
        (_isi(wh, pid, bin_id="bin_tidak_ada"), 400, "Rak"),
        (_isi(wh, pid, lengths=[0]), 400, "Panjang"),
        (_isi(wh, pid, lengths=[-5]), 400, "Panjang"),
        (_isi(wh, pid, lot="   "), 400, "Lot"),
        (_isi(wh, "prod_tidak_ada"), 400, "Produk"),
        (_isi(wh, pid, grade="ZZ"), 400, "Grade"),
        ({**_isi(wh, pid), "supplier_id": "sup_tidak_ada"}, 400, "Pemasok"),
        ({**_isi(wh, pid), "date": "2999-01-01"}, 400, "Tanggal"),
        ({**_isi(wh, pid), "warehouse_id": "wh_tidak_ada"}, 404, "Gudang"),
    ]
    for body, kode, kata in kasus:
        r = await klien.post(URL, headers=h, json=body)
        assert r.status_code == kode, (body, r.text)
        assert kata.lower() in r.text.lower(), (kata, r.text)
    # gudang khusus PT lain ditolak
    lain = await _gudang(db)
    await db.warehouses.update_one({"id": lain["id"]}, {"$set": {"sharing_mode": "dedicated", "entity_ids": ["ent_ksc"]}})
    assert (await klien.post(URL, headers=h, json=_isi(lain, pid))).status_code == 403


async def test_periode_tertutup_ditolak(klien, db, h, kepala_admin):
    from services.book_date import tanggal_buku
    from tests_mem.pembantu import tutup_periode
    await _mode(klien, kepala_admin, True)
    wh, pid = await _gudang(db), await _produk(db)
    hari = tanggal_buku()
    tahun, bulan = int(hari[:4]), int(hari[5:7])
    lalu = f"{tahun - 1}-12" if bulan == 1 else f"{tahun}-{bulan - 1:02d}"
    d = await _draf(klien, h, {**_isi(wh, pid), "date": f"{lalu}-15"})
    assert d["number"].startswith(f"BMM-{lalu[2:4]}{lalu[5:7]}-")   # sisipan YYMM = bulan tanggal dokumen
    tutup = await tutup_periode(PT, lalu)
    try:
        r = await klien.post(f"{URL}/{d['id']}/post", headers=h)
        assert r.status_code == 409, r.text
        assert await db.inventory_rolls.count_documents({"acquired.ref_id": d["id"]}) == 0
    finally:
        await db.period_closings.delete_one({"id": tutup["id"]})


async def test_daftar_dan_isolasi_pt(klien, db, h, kepala_admin, bmm_diposting):
    d = bmm_diposting["doc"]
    r = await klien.get(URL, headers=h, params={"status": "posted", "warehouse_id": d["warehouse_id"]})
    assert r.status_code == 200, r.text
    j = r.json()
    assert [x["id"] for x in j["items"]] == [d["id"]] and j["total"] == 1 and j["petunjuk"]
    assert "lines" not in j["items"][0] and j["items"][0]["total_rolls"] == 2
    j = (await klien.get(URL, headers=h, params={"dari": d["date"], "sampai": d["date"], "limit": 1})).json()
    assert len(j["items"]) == 1 and j["total"] >= 2 and j["truncated"] is True
    j = (await klien.get(URL, headers=h, params={"sampai": "2000-01-01"})).json()
    assert j["items"] == [] and j["total"] == 0
    # PT lain tidak melihat dan tidak bisa membuka dokumen Kanda
    assert d["id"] not in [x["id"] for x in (await klien.get(URL, headers=kepala_admin)).json()["items"]]
    assert (await klien.get(f"{URL}/{d['id']}", headers=kepala_admin)).status_code == 404
    r = await klien.get(f"{URL}/{d['id']}", headers=h)
    assert r.status_code == 200 and r.json()["petunjuk"] and r.json()["status_label"]


async def test_daftar_nama_gudang_sekali_per_halaman(klien, h, monkeypatch, bmm_diposting):
    from services import manual_receipt_service as svc
    asli, n = svc._nama_gudang, {"k": 0}

    async def _hitung(ids):
        n["k"] += 1
        return await asli(ids)
    monkeypatch.setattr(svc, "_nama_gudang", _hitung)
    j = (await klien.get(URL, headers=h, params={"limit": 50})).json()
    assert len(j["items"]) >= 3 and n["k"] == 1   # bukan satu kueri gudang per baris
    assert all(x["warehouse_name"] for x in j["items"])


# ── B-5: pemantau selisih persediaan & daftar periksa tutup buku ─────────────────────────────────────────────────
async def test_drift_info_mode_adaptasi(klien, db, h, kepala_admin, bmm_diposting):
    from services import inventory_drift_watch
    from services.book_date import tanggal_buku
    await _mode(klien, kepala_admin, True)
    teks = "Mode adaptasi — persediaan belum dibukukan"
    r = await klien.get("/api/finance/closing/checklist", headers=h,
                        params={"period_type": "month", "period_key": tanggal_buku()[:7]})
    assert r.status_code == 200, r.text
    it = next(x for x in r.json()["items"] if x["key"] == "stok_cocok")
    assert it["status"] == "info" and it["detail"].startswith(teks), it
    hasil = await inventory_drift_watch.scan()
    assert PT not in {x["entity_id"] for x in hasil["rows"]}
    assert any(x["entity_id"] == PT and x["info"].startswith(teks) for x in hasil["info"])
    assert await db.notifications.count_documents({"ref": f"inventory_drift:{PT}"}) == 0
    # pembanding: mode mati → butir kembali membandingkan angka (roll ber-HPP tanpa jurnal = selisih)
    await _mode(klien, kepala_admin, False)
    try:
        it = next(x for x in (await klien.get("/api/finance/closing/checklist", headers=h, params={
            "period_type": "month", "period_key": tanggal_buku()[:7]})).json()["items"] if x["key"] == "stok_cocok")
        assert it["status"] in ("ok", "warning") and not it["detail"].startswith(teks)
        hasil = await inventory_drift_watch.scan()
        assert PT in {x["entity_id"] for x in hasil["rows"]}
    finally:
        await _mode(klien, kepala_admin, True)
