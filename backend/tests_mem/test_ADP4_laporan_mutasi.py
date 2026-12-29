"""ADAPTASI P2 — Laporan Mutasi & Kartu Stok (`docs/superpowers/specs/2026-12-20-mode-adaptasi-inventory-design.md`
§3, §5, §6.3, §6.8 B-6; rencana Task 4).

    python -m pytest backend/tests_mem/test_ADP4_laporan_mutasi.py -n 0 -q

Data dibangun lewat jalur baku (`create_inbound_roll`, `record_movement`, `place_roll`, reservasi + kirim SO yang ada);
waktu "digeser" dengan menambal jam penulis mutasi (`movement_service.now_iso`, `roll_service.now_iso`,
`book_date._sekarang`). Baris "lama" (penulis lama tanpa tanda qty / jenis asing / putaway lama) disisipkan langsung,
persis bentuk yang ada di data produksi.
"""
import io
import uuid
from datetime import datetime
from typing import Any, Dict, List

import pytest

pytestmark = pytest.mark.anyio

SUMMARY = "/api/inventory/movement-report/summary"
ROWS = "/api/inventory/movement-report/rows"
CARD = "/api/inventory/stock-card"
DES = {"dari": "2026-12-01", "sampai": "2026-12-31"}


def _jam(monkeypatch, iso: str) -> None:
    """Geser jam penulis mutasi ke `iso` (UTC ber-zona)."""
    import services.book_date as bd
    import services.movement_service as ms
    import services.roll_service as rs
    dt = datetime.fromisoformat(iso)
    monkeypatch.setattr(bd, "_sekarang", lambda: dt)
    monkeypatch.setattr(ms, "now_iso", lambda: dt.isoformat())
    monkeypatch.setattr(rs, "now_iso", lambda: dt.isoformat())


async def _produk(db) -> str:
    pid = f"prod_adp4_{uuid.uuid4().hex[:6]}"
    await db.products.insert_one({"id": pid, "sku": pid.upper(), "name": f"Kain {pid}", "base_unit": "yard",
                                  "grade": "A", "harga_pokok": 0, "status": "active"})
    return pid


async def _gudang(db) -> Dict[str, Any]:
    t = uuid.uuid4().hex[:6]
    bins = {k: f"bin_adp4_{t}_{k}" for k in ("A", "B")}
    wh = {"id": f"wh_adp4_{t}", "code": f"ADP4-{t}", "name": f"Gudang Uji ADP4 {t}", "roles": ["storage"],
          "sharing_mode": "shared", "entity_ids": [], "active": True, "is_active": True,
          "zones": [{"id": f"zone_adp4_{t}", "name": "Zona Z", "code": "Z", "racks": [
              {"id": f"rack_adp4_{t}", "name": "Rak R", "code": "R",
               "bins": [{"id": bid, "code": k, "name": k} for k, bid in bins.items()]}]}]}
    await db.warehouses.insert_one(dict(wh))
    return {"id": wh["id"], "bins": bins}


async def _roll(pid: str, wh: Dict[str, Any], qty: float, owner: str = "ent_ksc", **kw) -> Dict[str, Any]:
    from services.roll_service import create_inbound_roll
    return await create_inbound_roll(pid, wh["id"], owner, qty, lot=kw.pop("lot", "LOT ADP4"), **kw)


async def _kirim(pid: str, wh: Dict[str, Any], roll: Dict[str, Any]) -> str:
    """Jalur kirim SO yang ada: reservasi roll utuh → `ship_order_rolls` (roll → in_transit_sales, mutasi −qty)."""
    from services.roll_service import reserve_specific_rolls, ship_order_rolls
    so = f"so_adp4_{uuid.uuid4().hex[:6]}"
    await reserve_specific_rolls([{"roll_id": roll["id"], "take_qty": roll["length_remaining"]}],
                                 {"type": "sales_order", "id": so}, product_id=pid)
    await ship_order_rolls(so, pid, wh["id"], roll["length_remaining"])
    return so


async def _mutasi_lama(db, pid: str, wh: Dict[str, Any], iso: str, **f) -> str:
    """Baris penulis lama: disisipkan langsung (tanpa `book_date`, tanpa field baku)."""
    mid = f"mov_adp4_{uuid.uuid4().hex[:8]}"
    await db.inventory_movements.insert_one({"id": mid, "product_id": pid, "warehouse_id": wh["id"],
                                             "owner_entity_id": f.pop("owner", "ent_ksc"), "unit": "yard",
                                             "timestamp": iso, **f})
    return mid


async def _ringkas(klien, h, **params) -> Dict[str, Any]:
    r = await klien.get(SUMMARY, headers=h, params={**DES, **params})
    assert r.status_code == 200, r.text
    return r.json()


def _baris(data: Dict[str, Any], pid: str) -> Dict[str, Any]:
    hit = [x for x in data["rows"] if x["product_id"] == pid]
    assert len(hit) == 1, data["rows"]
    return hit[0]


def _peringatan(data: Dict[str, Any], kode: str, pid: str) -> List[Dict[str, Any]]:
    return [p for p in data["peringatan"] if p["kode"] == kode and p.get("product_id") == pid]


# ── Aturan saldo ──────────────────────────────────────────────────────────────────────────────────────────────────
async def test_saldo_awal_masuk_keluar_akhir(klien, kepala_admin, db, monkeypatch):
    pid, wh = await _produk(db), await _gudang(db)
    _jam(monkeypatch, "2026-12-01T03:00:00+00:00")
    await _roll(pid, wh, 70)
    r30 = await _roll(pid, wh, 30)
    _jam(monkeypatch, "2026-12-10T03:00:00+00:00")
    await _kirim(pid, wh, r30)
    data = await _ringkas(klien, kepala_admin, dari="2026-12-05", product_id=pid)
    assert data["periode"] == {"dari": "2026-12-05", "sampai": "2026-12-31"}
    b = _baris(data, pid)
    assert (b["saldo_awal"], b["masuk"], b["keluar"], b["saldo_akhir"]) == (100, 0, 30, 70)
    assert (b["roll_awal"], b["roll_akhir"]) == (2, 1)
    assert b["unit"] == "yard" and b["sku"] == pid.upper() and b["product_name"] == f"Kain {pid}"
    assert b["selisih_buku"] == 0 and b["dalam_perjalanan"] == 30
    assert _peringatan(data, "SELISIH_BUKU", pid) == []


async def test_reservasi_tidak_masuk_saldo(klien, kepala_admin, db, monkeypatch):
    from services.movement_service import record_movement
    from services.roll_service import record_reservation_movements, reserve_specific_rolls
    pid, wh = await _produk(db), await _gudang(db)
    _jam(monkeypatch, "2026-12-01T03:00:00+00:00")
    roll = await _roll(pid, wh, 50)
    _jam(monkeypatch, "2026-12-10T03:00:00+00:00")
    so = f"so_adp4_{uuid.uuid4().hex[:6]}"
    dipesan = await reserve_specific_rolls([{"roll_id": roll["id"], "take_qty": 50}], {"type": "sales_order", "id": so},
                                           product_id=pid)
    await record_reservation_movements(pid, dipesan, so, {})
    hanya_rsv = await _produk(db)   # produk yang HANYA punya mutasi reservasi
    await record_movement(movement_type="reservation", quantity=40, unit="yard", product_id=hanya_rsv,
                          warehouse_id=wh["id"], owner_entity_id="ent_ksc")
    data = await _ringkas(klien, kepala_admin)
    b = _baris(data, pid)
    assert (b["saldo_awal"], b["masuk"], b["keluar"], b["saldo_akhir"]) == (0, 50, 0, 50)
    assert b["selisih_buku"] == 0   # roll `reserved` tetap fisik di gudang
    nol = _baris(data, hanya_rsv)
    assert (nol["saldo_awal"], nol["masuk"], nol["keluar"], nol["saldo_akhir"]) == (0, 0, 0, 0)
    # rincian tetap menampilkan reservasinya (bukan fisik, efek saldo 0); kartu stok tidak
    r = await klien.get(ROWS, headers=kepala_admin, params={**DES, "product_id": pid})
    rsv = [x for x in r.json()["rows"] if x["movement_type"] == "reservation"]
    assert len(rsv) == 1 and rsv[0]["arah"] == "non_fisik" and rsv[0]["efek_saldo"] == 0
    k = (await klien.get(CARD, headers=kepala_admin, params={**DES, "product_id": pid})).json()
    assert [x["movement_type"] for x in k["rows"]] == ["manual_inbound"] and k["saldo_akhir"] == 50


async def test_transit_bukan_selisih(klien, kepala_admin, db, monkeypatch):
    pid, wh = await _produk(db), await _gudang(db)
    _jam(monkeypatch, "2026-12-01T03:00:00+00:00")
    roll = await _roll(pid, wh, 40)
    _jam(monkeypatch, "2026-12-02T03:00:00+00:00")
    await _kirim(pid, wh, roll)
    assert (await db.inventory_rolls.find_one({"id": roll["id"]}))["status"] == "in_transit_sales"
    data = await _ringkas(klien, kepala_admin, product_id=pid)
    b = _baris(data, pid)
    assert (b["masuk"], b["keluar"], b["saldo_akhir"]) == (40, 40, 0)
    assert b["selisih_buku"] == 0 and b["dalam_perjalanan"] == 40
    assert _peringatan(data, "SELISIH_BUKU", pid) == []


async def test_selisih_buku_terdeteksi(klien, kepala_admin, db, monkeypatch):
    pid, wh = await _produk(db), await _gudang(db)
    _jam(monkeypatch, "2026-12-01T03:00:00+00:00")
    roll = await _roll(pid, wh, 60)
    await db.inventory_rolls.update_one({"id": roll["id"]}, {"$set": {"length_remaining": 55}})   # tanpa mutasi
    data = await _ringkas(klien, kepala_admin, product_id=pid)
    b = _baris(data, pid)
    assert b["saldo_akhir"] == 60 and b["selisih_buku"] == 5   # angka tidak disembunyikan
    p = _peringatan(data, "SELISIH_BUKU", pid)
    assert len(p) == 1 and p[0]["nilai"] == 5 and "selisih 5" in p[0]["teks"]
    k = (await klien.get(CARD, headers=kepala_admin, params={**DES, "product_id": pid})).json()
    assert k["selisih_buku"] == 5 and k["saldo_akhir"] == 60


async def test_selisih_perintah_simpan_dalam_perjalanan(klien, kepala_admin, db, monkeypatch):
    """PA menulis mutasinya saat tiba: roll berangkat (transit, tanpa mutasi) tampil sebagai selisih + petunjuk."""
    from services import roll_state
    pid, wh = await _produk(db), await _gudang(db)
    _jam(monkeypatch, "2026-12-01T03:00:00+00:00")
    roll = await _roll(pid, wh, 30)
    await roll_state.transition(roll["id"], "in_transit_transfer", from_="available", reason="uji: PA berangkat")
    data = await _ringkas(klien, kepala_admin, product_id=pid)
    b = _baris(data, pid)
    assert b["selisih_buku"] == 30 and b["dalam_perjalanan"] == 30
    p = _peringatan(data, "SELISIH_BUKU", pid)
    assert len(p) == 1 and "Perintah Simpan" in p[0]["teks"]


async def test_periode_kosong(klien, kepala_admin, db, monkeypatch):
    pid, wh = await _produk(db), await _gudang(db)
    _jam(monkeypatch, "2026-12-01T03:00:00+00:00")
    await _roll(pid, wh, 25)
    per = {"dari": "2026-12-15", "sampai": "2026-12-20", "product_id": pid}
    b = _baris(await _ringkas(klien, kepala_admin, **per), pid)
    assert b["saldo_awal"] == b["saldo_akhir"] == 25 and b["masuk"] == b["keluar"] == 0
    r = await klien.get(ROWS, headers=kepala_admin, params=per)
    assert r.status_code == 200 and r.json()["rows"] == [] and r.json()["total"] == 0
    k = (await klien.get(CARD, headers=kepala_admin, params=per)).json()
    assert k["saldo_awal"] == k["saldo_akhir"] == 25 and k["rows"] == []


async def test_jenis_tak_dikenal(klien, kepala_admin, db, monkeypatch):
    pid, wh = await _produk(db), await _gudang(db)
    _jam(monkeypatch, "2026-12-01T03:00:00+00:00")
    await _roll(pid, wh, 20)
    await _mutasi_lama(db, pid, wh, "2026-12-03T03:00:00+00:00", movement_type="zzz", quantity=-5)
    data = await _ringkas(klien, kepala_admin, product_id=pid)
    b = _baris(data, pid)
    assert (b["masuk"], b["keluar"], b["saldo_akhir"]) == (20, 5, 15)
    p = _peringatan(data, "JENIS_TAK_DIKENAL", pid)
    assert len(p) == 1 and "zzz" in p[0]["teks"]
    rows = (await klien.get(ROWS, headers=kepala_admin, params={**DES, "product_id": pid})).json()["rows"]
    z = next(x for x in rows if x["movement_type"] == "zzz")
    assert (z["label"], z["arah"], z["quantity"]) == ("Mutasi lain (zzz)", "keluar", -5)
    k = (await klien.get(CARD, headers=kepala_admin, params={**DES, "product_id": pid})).json()
    assert [p["kode"] for p in k["peringatan"]].count("JENIS_TAK_DIKENAL") == 1 and k["saldo_akhir"] == 15


async def test_keluar_lama_tanpa_tanda(klien, kepala_admin, db, monkeypatch):
    """Penulis lama menulis qty keluar TANPA tanda minus (mis. kirim ke makloon): tanda dari arah katalog."""
    pid, wh = await _produk(db), await _gudang(db)
    _jam(monkeypatch, "2026-12-01T03:00:00+00:00")
    await _roll(pid, wh, 50)
    await _mutasi_lama(db, pid, wh, "2026-12-04T03:00:00+00:00", movement_type="subcon_issue", quantity=12)
    b = _baris(await _ringkas(klien, kepala_admin, product_id=pid), pid)
    assert (b["masuk"], b["keluar"], b["saldo_akhir"]) == (50, 12, 38)
    rows = (await klien.get(ROWS, headers=kepala_admin, params={**DES, "product_id": pid})).json()["rows"]
    s = next(x for x in rows if x["movement_type"] == "subcon_issue")
    assert (s["arah"], s["quantity"], s["efek_saldo"]) == ("keluar", -12, -12)
    k = (await klien.get(CARD, headers=kepala_admin, params={**DES, "product_id": pid})).json()
    assert [x["saldo_berjalan"] for x in k["rows"]] == [50, 38] and k["saldo_akhir"] == 38


async def test_tanda_mongo_sama_dengan_katalog(db):
    """Satu aturan tanda: ekspresi agregasi laporan == `movement_catalog.arah_dari` (+ label == `info`)."""
    from services import movement_report_service as svc
    from services.movement_catalog import arah_dari, info
    kasus = [{"movement_type": "manual_receipt", "quantity": 3}, {"movement_type": "outbound_ship", "quantity": -4},
             {"movement_type": "subcon_issue", "quantity": 12}, {"movement_type": "reservation", "quantity": 5},
             {"movement_type": "putaway", "quantity": 0}, {"movement_type": "roll_correction", "quantity": -1.5},
             {"movement_type": "roll_correction", "quantity": 2}, {"movement_type": "roll_correction", "quantity": 0},
             {"movement_type": "return_qc_adjust", "quantity": 3, "direction": "out"},
             {"movement_type": "return_qc_adjust", "quantity": 3, "direction": "IN"},
             {"movement_type": "zzz", "quantity": -2}, {"movement_type": "zzz", "quantity": 7},
             {"type": "transfer_in", "quantity": 9}, {"movement_type": "", "quantity": -1}, {"quantity": None},
             # qty bukan angka (data rusak): 0, laporan tidak gagal
             {"movement_type": "zzz", "quantity": "abc"}, {"movement_type": "manual_receipt", "quantity": "5"},
             {"movement_type": "outbound_ship", "quantity": True}, {"movement_type": "roll_correction"}]
    coll = db[f"adp4_uji_{uuid.uuid4().hex[:6]}"]
    await coll.insert_many([{"_k": i, **k} for i, k in enumerate(kasus)])
    hasil = await coll.aggregate([*svc.tahap_arah(), *svc.tahap_tampil(), {"$sort": {"_k": 1}}]).to_list(100)
    assert len(hasil) == len(kasus)
    for k, h in zip(kasus, hasil):
        assert (h["arah"], h["efek_saldo"]) == (svc.arah_baris(k), svc.efek_baris(k)), k   # cermin Python
        if isinstance(k.get("quantity"), (int, float)) and not isinstance(k.get("quantity"), bool):
            assert h["arah"] == arah_dari(k), k   # = katalog untuk qty angka
        assert h["label_jenis"] == info(k.get("movement_type") or k.get("type") or "")["label"], k
        assert h["kode_jenis"] == (k.get("movement_type") or k.get("type") or ""), k
    assert [svc.efek_baris(k) for k in kasus[-4:]] == [0, 0, 0, 0]


# ── Kartu stok ─────────────────────────────────────────────────────────────────────────────────────────────────
async def test_kartu_stok_saldo_berjalan(klien, kepala_admin, db, monkeypatch):
    from services.location_service import putaway_roll
    from services.movement_service import record_movement
    pid, wh = await _produk(db), await _gudang(db)
    _jam(monkeypatch, "2026-12-01T03:00:00+00:00")
    a = await _roll(pid, wh, 100)
    _jam(monkeypatch, "2026-12-03T03:00:00+00:00")
    b = await _roll(pid, wh, 20)
    _jam(monkeypatch, "2026-12-04T03:00:00+00:00")
    await putaway_roll(a["id"], wh["bins"]["A"], actor={"id": "usr_1", "name": "Uji"})
    _jam(monkeypatch, "2026-12-05T03:00:00+00:00")
    await _kirim(pid, wh, b)
    _jam(monkeypatch, "2026-12-06T03:00:00+00:00")
    await record_movement(movement_type="reservation", quantity=10, unit="yard", product_id=pid,
                          warehouse_id=wh["id"], owner_entity_id="ent_ksc", roll_id=a["id"])
    r = await klien.get(CARD, headers=kepala_admin, params={"dari": "2026-12-02", "sampai": "2026-12-31",
                                                            "product_id": pid, "warehouse_id": wh["id"]})
    assert r.status_code == 200, r.text
    k = r.json()
    assert k["saldo_awal"] == 100 and k["saldo_akhir"] == 100 and k["selisih_buku"] == 0
    assert [x["movement_type"] for x in k["rows"]] == ["manual_inbound", "putaway", "outbound_ship"]
    assert [x["saldo_berjalan"] for x in k["rows"]] == [120, 120, 100]
    waktu = [x["timestamp"] for x in k["rows"]]
    assert waktu == sorted(waktu) and [x["tanggal"] for x in k["rows"]] == ["2026-12-03", "2026-12-04", "2026-12-05"]
    assert k["rows"][1]["dari"] == "" and k["rows"][1]["ke"] == "A" and k["rows"][1]["pelaku"] == "Uji"
    assert (await klien.get(CARD, headers=kepala_admin, params=DES)).status_code == 400   # produk wajib


# ── Rincian ───────────────────────────────────────────────────────────────────────────────────────────────────────
async def test_rows_pelaku_dan_asal_tujuan(klien, kepala_admin, db, monkeypatch):
    from services.location_service import putaway_roll
    from services.movement_service import record_movement
    pid, wh = await _produk(db), await _gudang(db)
    _jam(monkeypatch, "2026-12-01T03:00:00+00:00")
    roll = await _roll(pid, wh, 10)
    await putaway_roll(roll["id"], wh["bins"]["A"], actor={"id": "usr_1", "name": "Uji"})
    await putaway_roll(roll["id"], wh["bins"]["B"], actor={"id": "usr_2", "name": "Rina"})
    lama = await _mutasi_lama(db, pid, wh, "2026-12-02T03:00:00+00:00", movement_type="putaway", quantity=0,
                              source_document="putaway:A->B", by="Gita")
    lama_id = await _mutasi_lama(db, pid, wh, "2026-12-02T04:00:00+00:00", movement_type="putaway", quantity=0,
                                 source_document=f"putaway:{wh['bins']['B']}->{wh['bins']['A']}",
                                 created_by_name="Budi")
    _jam(monkeypatch, "2026-12-03T03:00:00+00:00")
    baru = await record_movement(movement_type="manual_receipt", quantity=5, unit="yard", product_id=pid,
                                 warehouse_id=wh["id"], owner_entity_id="ent_ksc", source_document="BMM-2612-0009",
                                 actor={"id": "usr_9", "name": "Uji Pelaku"})
    wh2 = await _gudang(db)
    pindah_gudang = await record_movement(
        movement_type="transfer_out", quantity=-2, unit="yard", product_id=pid, warehouse_id=wh["id"],
        owner_entity_id="ent_ksc", from_warehouse_id=wh["id"], to_warehouse_id=wh2["id"], from_bin_code="A",
        from_lot="L1", to_lot="L1")
    r = await klien.get(ROWS, headers=kepala_admin, params={**DES, "product_id": pid})
    assert r.status_code == 200, r.text
    rows = {x["id"]: x for x in r.json()["rows"]}
    nama = {w["id"]: w["name"] for w in await db.warehouses.find({"id": {"$in": [wh["id"], wh2["id"]]}}).to_list(5)}
    assert rows[pindah_gudang["id"]]["dari"] == f"{nama[wh['id']]} · A · Lot L1"
    assert rows[pindah_gudang["id"]]["ke"] == f"{nama[wh2['id']]} · Lot L1"
    assert (rows[lama]["dari"], rows[lama]["ke"], rows[lama]["pelaku"]) == ("A", "B", "Gita")
    assert rows[lama]["dokumen"] == ""   # "putaway:…" bukan nomor dokumen
    # putaway lama menyimpan id rak → layar menerjemahkan ke kode rak gudangnya
    assert (rows[lama_id]["dari"], rows[lama_id]["ke"], rows[lama_id]["pelaku"]) == ("B", "A", "Budi")
    assert rows[baru["id"]]["pelaku"] == "Uji Pelaku" and rows[baru["id"]]["dokumen"] == "BMM-2612-0009"
    pindah = [x for x in r.json()["rows"] if x["movement_type"] == "putaway" and x["pelaku"] == "Rina"]
    assert len(pindah) == 1 and (pindah[0]["dari"], pindah[0]["ke"]) == ("A", "B")
    masuk = next(x for x in r.json()["rows"] if x["movement_type"] == "manual_inbound")
    assert masuk["roll_no"] == roll["roll_no"] and masuk["lot"] == roll["lot"] and masuk["tanggal"] == "2026-12-01"
    assert set(rows[baru["id"]]) >= {"timestamp", "tanggal", "movement_type", "label", "arah", "dokumen",
                                      "dokumen_link", "roll_id", "roll_no", "lot", "quantity", "unit", "dari", "ke",
                                      "pelaku"}


async def test_rows_berhalaman_dan_tautan(klien, kepala_admin, db, monkeypatch):
    pid, wh = await _produk(db), await _gudang(db)
    for i in range(3):
        _jam(monkeypatch, f"2026-12-0{i + 1}T03:00:00+00:00")
        await _roll(pid, wh, 10 + i)
    _jam(monkeypatch, "2026-12-05T03:00:00+00:00")
    await db.sales_orders.insert_one({"id": "so_adp4_tautan", "number": "SO-ADP4-01", "entity_id": "ent_ksc"})
    await _mutasi_lama(db, pid, wh, "2026-12-05T03:00:00+00:00", movement_type="release_reservation", quantity=1,
                       source_document="so_adp4_tautan")
    p = {**DES, "product_id": pid, "limit": 2}
    r1 = (await klien.get(ROWS, headers=kepala_admin, params={**p, "skip": 0})).json()
    r2 = (await klien.get(ROWS, headers=kepala_admin, params={**p, "skip": 2})).json()
    assert r1["total"] == r2["total"] == 4 and len(r1["rows"]) == 2 and len(r2["rows"]) == 2
    ids = [x["id"] for x in r1["rows"] + r2["rows"]]
    assert len(set(ids)) == 4   # tanpa baris ganda/hilang antar halaman
    waktu = [x["timestamp"] for x in r1["rows"] + r2["rows"]]
    assert waktu == sorted(waktu, reverse=True)   # terbaru dulu
    so = r1["rows"][0]
    assert so["dokumen"] == "SO-ADP4-01"
    assert so["dokumen_link"]["doc_type"] == "sales_order" and so["dokumen_link"]["doc_id"] == "so_adp4_tautan"
    cari = (await klien.get(ROWS, headers=kepala_admin, params={**DES, "product_id": pid, "cari": "ADP4-01"})).json()
    assert [x["id"] for x in cari["rows"]] == [so["id"]]   # cari nomor SO menemukan baris ber-id teknis
    assert (await klien.get(ROWS, headers=kepala_admin, params={**p, "limit": 999})).json()["limit"] == 200
    masuk = (await klien.get(ROWS, headers=kepala_admin, params={**DES, "product_id": pid, "arah": "masuk"})).json()
    assert masuk["total"] == 3 and {x["arah"] for x in masuk["rows"]} == {"masuk"}


async def test_cakupan_pt(klien, kepala_admin, sesi, db, monkeypatch):
    pid, wh = await _produk(db), await _gudang(db)
    _jam(monkeypatch, "2026-12-01T03:00:00+00:00")
    await _roll(pid, wh, 11, owner="ent_ksc")
    await _roll(pid, wh, 7, owner="ent_kanda")
    h_kanda = await sesi("admin@kainnusantara.id", entitas="ent_kanda")
    assert _baris(await _ringkas(klien, h_kanda, product_id=pid), pid)["saldo_akhir"] == 7
    assert _baris(await _ringkas(klien, kepala_admin, product_id=pid), pid)["saldo_akhir"] == 11
    rows = (await klien.get(ROWS, headers=h_kanda, params={**DES, "product_id": pid})).json()["rows"]
    assert [x["quantity"] for x in rows] == [7]
    k = (await klien.get(CARD, headers=h_kanda, params={**DES, "product_id": pid})).json()
    assert k["saldo_akhir"] == 7 and [x["quantity"] for x in k["rows"]] == [7]


async def test_per_gudang_dan_lot(klien, kepala_admin, db, monkeypatch):
    pid, wh1, wh2 = await _produk(db), await _gudang(db), await _gudang(db)
    _jam(monkeypatch, "2026-12-01T03:00:00+00:00")
    x1 = await _roll(pid, wh1, 10, lot="LOT X")
    x2 = await _roll(pid, wh2, 4, lot="LOT X")
    y = await _roll(pid, wh2, 6, lot="LOT Y")
    assert x1["lot"] == x2["lot"] != y["lot"]   # kode lot sama → lot ERP sama (lot_service)
    g = await _ringkas(klien, kepala_admin, product_id=pid, per="gudang")
    assert sorted((x["warehouse_id"], x["saldo_akhir"]) for x in g["rows"]) == sorted([(wh1["id"], 10), (wh2["id"], 10)])
    assert all(x["warehouse_name"].startswith("Gudang Uji ADP4") for x in g["rows"])
    assert all("lot" not in x for x in g["rows"])
    lot = await _ringkas(klien, kepala_admin, product_id=pid, per="lot")
    assert sorted((x["lot"], x["saldo_akhir"]) for x in lot["rows"]) == sorted([(x1["lot"], 14), (y["lot"], 6)])
    assert all("warehouse_id" not in x for x in lot["rows"])
    assert _baris(await _ringkas(klien, kepala_admin, product_id=pid, lot=y["lot"]), pid)["saldo_akhir"] == 6


async def test_validasi_dan_izin(klien, kepala_admin, akun, sesi, peran_tanpa_acuan, peran_manajer_kosong, db):
    for bad in ({"dari": "2026-12-31", "sampai": "2026-12-01"}, {"dari": "31-12-2026"}, {"per": "rak"},
                {"arah": "naik"}):
        r = await klien.get(SUMMARY, headers=kepala_admin, params={**DES, **bad})
        assert r.status_code == 400, (bad, r.text)
    boleh = await sesi(await akun(await peran_tanpa_acuan({"inventory": ["view"], "field_visibility": ["rak"]}, label="ADP4 Lihat Stok")))
    tanpa_rak = await sesi(await akun(await peran_tanpa_acuan({"inventory": ["view"]}, label="ADP4 Tanpa Rak")))   # STOK-1 — isinya gudang, rak, dan dokumennya
    kosong = await sesi(await akun(await peran_manajer_kosong()))
    pid = await _produk(db)
    for url in (SUMMARY, ROWS, CARD):
        assert (await klien.get(url, headers=boleh, params={**DES, "product_id": pid})).status_code == 200, url
        assert (await klien.get(url, headers=kosong, params={**DES, "product_id": pid})).status_code == 403, url
        assert (await klien.get(url, headers=tanpa_rak, params={**DES, "product_id": pid})).status_code == 403, url
    bawaan = (await klien.get(SUMMARY, headers=kepala_admin)).json()["periode"]   # bawaan: bulan berjalan WIB
    from services.book_date import tanggal_buku
    hari_ini = tanggal_buku(None)
    assert bawaan == {"dari": hari_ini[:8] + "01", "sampai": hari_ini}


async def test_indeks_laporan_tersedia(db):
    """Kunci `{owner_entity_id, timestamp}` dan `{product_id, warehouse_id, timestamp}` sudah ada (arah urut tidak
    berpengaruh untuk satu kunci urut) — tanpa kembaran; tanggal buku per PT = `ix_adp_mov_book` (dibuat saat boot)."""
    from indexes import ADP_INDEXES, INDEX_SPECS
    kunci = {tuple(f for f, _a in spec) for spec in INDEX_SPECS["inventory_movements"]}
    assert ("owner_entity_id", "timestamp") in kunci and ("product_id", "warehouse_id", "timestamp") in kunci
    assert not any("book_date" in k for k in kunci)   # belum ada index setara sebelum ADP_INDEXES
    # `ADP_INDEXES` juga memuat indeks dokumen BMM/BKL (P1) — yang dijaga di sini hanya milik `inventory_movements`.
    # G1-I — `ix_g1i_mov_adaptasi` bukan kembaran: hanya memuat mutasi bertanda adaptasi, supaya "PT ini punya mutasi
    # adaptasi?" tidak memindai semua mutasi PT yang tidak pernah adaptasi.
    milik = {i["name"]: i for i in ADP_INDEXES if i["collection"] == "inventory_movements"}
    assert milik.pop("ix_g1i_mov_adaptasi")["partial"] == {"adaptasi": True}
    assert [(i["name"], i["keys"]) for i in milik.values()] == [
        ("ix_adp_mov_book", [("owner_entity_id", 1), ("book_date", 1)])]
    assert "ix_adp_mov_book" in await db.inventory_movements.index_information()


async def test_xlsx(klien, kepala_admin, db, monkeypatch):
    from openpyxl import load_workbook
    pid, wh = await _produk(db), await _gudang(db)
    _jam(monkeypatch, "2026-12-01T03:00:00+00:00")
    await _roll(pid, wh, 9)
    r = await klien.get(SUMMARY, headers=kepala_admin, params={**DES, "product_id": pid, "format": "xlsx"})
    assert r.status_code == 200, r.text
    assert r.headers["content-type"].startswith(
        "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
    assert ".xlsx" in r.headers.get("content-disposition", "")
    ws = load_workbook(io.BytesIO(r.content)).active
    sel = [c for row in ws.iter_rows(values_only=True) for c in row if c is not None]
    assert "Saldo awal" in sel and pid.upper() in sel and 9 in sel


async def _pratinjau(klien, h, pid, dari, sampai, kolom, **x):
    r = await klien.post("/api/export-center/preview", headers=h, json={
        "dataset": "inventory_movements", "columns": kolom,
        "filter": {"op": "and", "items": [{"field": "product_id", "cmp": "eq", "value": pid}]},
        "date_field": x.pop("date_field", "tanggal_buku"), "date_from": dari, "date_to": sampai,
        "sort": [{"key": "timestamp", "dir": "asc"}], "limit": 50, **x})
    assert r.status_code == 200, r.text
    return r.json()["rows"]


async def test_ekspor_dataset_berlabel(klien, kepala_admin, db, monkeypatch):
    """Pusat Export dataset mutasi: jenis berlabel, qty bertanda, asal/tujuan TERBACA (kode rak, nama gudang), nomor
    roll, dokumen bernomor manusia, pelaku — nilai yang sama dengan rincian layar, tanpa id teknis."""
    pid, wh = await _produk(db), await _gudang(db)
    _jam(monkeypatch, "2026-12-01T03:00:00+00:00")
    roll = await _roll(pid, wh, 8)
    await _mutasi_lama(db, pid, wh, "2026-12-02T03:00:00+00:00", movement_type="putaway", quantity=0,
                       source_document=f"putaway:{wh['bins']['A']}->{wh['bins']['B']}", by="Gita", roll_id=roll["id"])
    await db.sales_orders.insert_one({"id": "so_adp4_ekspor", "number": "SO-ADP4-EKS", "entity_id": "ent_ksc"})
    await _mutasi_lama(db, pid, wh, "2026-12-02T04:00:00+00:00", movement_type="subcon_issue", quantity=3,
                       source_document="so_adp4_ekspor")
    kolom = ["timestamp", "tanggal_buku", "jenis", "dokumen", "sku", "produk", "roll_no", "qty_bertanda", "dari", "ke",
             "pelaku", "gudang"]
    rows = await _pratinjau(klien, kepala_admin, pid, "2026-12-01", "2026-12-31", kolom)
    assert [(x["jenis"], x["qty_bertanda"]) for x in rows] == [
        ("Penerimaan Manual (Tugas Gudang)", 8), ("Penempatan Rak", 0), ("Kirim ke Makloon", -3)]
    assert (rows[1]["dari"], rows[1]["ke"], rows[1]["pelaku"], rows[1]["roll_no"]) == ("A", "B", "Gita", roll["roll_no"])
    assert rows[1]["dokumen"] is None and rows[2]["dokumen"] == "SO-ADP4-EKS"   # "putaway:…" bukan dokumen
    assert {x["sku"] for x in rows} == {pid.upper()} and rows[0]["gudang"].startswith("Gudang Uji ADP4")
    assert [x["tanggal_buku"] for x in rows] == ["2026-12-01", "2026-12-02", "2026-12-02"]
    teks = " ".join(str(v) for x in rows for v in x.values())
    assert "bin_adp4_" not in teks and "so_adp4_" not in teks and "wh_adp4_" not in teks   # tanpa id teknis
    layar = (await klien.get(ROWS, headers=kepala_admin, params={**DES, "product_id": pid})).json()["rows"]
    pindah = next(x for x in layar if x["movement_type"] == "putaway")
    assert (pindah["dari"], pindah["ke"], pindah["roll_no"]) == (rows[1]["dari"], rows[1]["ke"], rows[1]["roll_no"])
    r = await klien.post("/api/export-center/preview", headers=kepala_admin, json={
        "dataset": "inventory_movements", "columns": ["timestamp", "dari"],
        "filter": {"op": "and", "items": [{"field": "dari", "cmp": "eq", "value": "A"}]}, "limit": 5})
    assert r.status_code == 422 and r.json()["detail"]["code"] == "FILTER_HOOK"


async def test_ekspor_basis_tanggal_buku_sama_dengan_layar(klien, kepala_admin, db, monkeypatch):
    """Dokumen bertanggal mundur: `book_date` Des, `timestamp` Jan → masuk unduhan & layar Des, tidak di Jan."""
    from services.movement_service import record_movement
    pid, wh = await _produk(db), await _gudang(db)
    _jam(monkeypatch, "2027-01-05T03:00:00+00:00")
    mov = await record_movement(movement_type="manual_receipt", quantity=7, unit="yard", product_id=pid,
                                warehouse_id=wh["id"], owner_entity_id="ent_ksc", tanggal="2026-12-20")
    assert (mov["book_date"], mov["timestamp"][:10]) == ("2026-12-20", "2027-01-05")
    jan = {"dari": "2027-01-01", "sampai": "2027-01-31", "product_id": pid}
    des = await _pratinjau(klien, kepala_admin, pid, "2026-12-01", "2026-12-31", ["timestamp", "tanggal_buku"])
    assert [x["tanggal_buku"] for x in des] == ["2026-12-20"]
    assert await _pratinjau(klien, kepala_admin, pid, "2027-01-01", "2027-01-31", ["timestamp"]) == []
    layar = (await klien.get(ROWS, headers=kepala_admin, params={**DES, "product_id": pid})).json()
    assert [x["id"] for x in layar["rows"]] == [mov["id"]] and layar["rows"][0]["tanggal"] == "2026-12-20"
    assert (await klien.get(ROWS, headers=kepala_admin, params=jan)).json()["rows"] == []
    assert _baris(await _ringkas(klien, kepala_admin, product_id=pid), pid)["masuk"] == 7
    assert _baris(await _ringkas(klien, kepala_admin, **jan), pid)["masuk"] == 0
    # basis "Waktu mutasi" tetap ada (stempel sistem) — sengaja dipilih, bukan bawaan
    assert len(await _pratinjau(klien, kepala_admin, pid, "2027-01-01", "2027-01-31", ["timestamp"],
                                date_field="timestamp")) == 1


async def test_batas_hari_wib(klien, kepala_admin, db, monkeypatch):
    """Batas hari WIB inklusif — baris ber-`book_date` dan baris lama (hanya `timestamp`) sama: 00.30 WIB hari pertama
    & 23.30 WIB hari terakhir masuk; 23.30 WIB sehari sebelum & 00.30 WIB sehari sesudah tidak."""
    from services.movement_service import record_movement
    pid, wh = await _produk(db), await _gudang(db)
    # 23.30 WIB = 16.30 UTC hari yang sama; 00.30 WIB = 17.30 UTC hari sebelumnya
    jam = {"luar_awal": ("2026-11-30T16:30:00+00:00", 1), "dalam_awal": ("2026-11-30T17:30:00+00:00", 10),
           "dalam_akhir": ("2026-12-31T16:30:00+00:00", 100), "luar_akhir": ("2026-12-31T17:30:00+00:00", 1000)}
    for nama, (iso, qty) in jam.items():
        _jam(monkeypatch, iso)
        baru = await record_movement(movement_type="manual_receipt", quantity=qty, unit="yard", product_id=pid,
                                     warehouse_id=wh["id"], owner_entity_id="ent_ksc")
        assert baru["book_date"] == {"luar_awal": "2026-11-30", "dalam_awal": "2026-12-01",
                                     "dalam_akhir": "2026-12-31", "luar_akhir": "2027-01-01"}[nama]
        await _mutasi_lama(db, pid, wh, iso, movement_type="manual_inbound", quantity=qty * 2)
    b = _baris(await _ringkas(klien, kepala_admin, product_id=pid), pid)
    assert (b["saldo_awal"], b["masuk"]) == (1 + 2, 110 + 220)
    rows = (await klien.get(ROWS, headers=kepala_admin, params={**DES, "product_id": pid})).json()["rows"]
    assert sorted(x["quantity"] for x in rows) == [10, 20, 100, 200]
    assert {x["tanggal"] for x in rows} == {"2026-12-01", "2026-12-31"}
    k = (await klien.get(CARD, headers=kepala_admin, params={**DES, "product_id": pid})).json()
    assert (k["saldo_awal"], k["saldo_akhir"]) == (3, 333) and len(k["rows"]) == 4
    eks = await _pratinjau(klien, kepala_admin, pid, "2026-12-01", "2026-12-31", ["timestamp", "qty_bertanda"])
    assert sorted(x["qty_bertanda"] for x in eks) == [10, 20, 100, 200]


async def test_stempel_tanpa_zona_dibaca_utc(klien, kepala_admin, db, monkeypatch):
    """Stempel lama tanpa zona = UTC di penyaring periode DAN di tanggal tampil (20.00 UTC 31 Des = 1 Jan WIB)."""
    pid, wh = await _produk(db), await _gudang(db)
    mid = await _mutasi_lama(db, pid, wh, "2026-12-31T20:00:00", movement_type="manual_inbound", quantity=4)
    assert (await klien.get(ROWS, headers=kepala_admin, params={**DES, "product_id": pid})).json()["rows"] == []
    jan = (await klien.get(ROWS, headers=kepala_admin, params={"dari": "2027-01-01", "sampai": "2027-01-31",
                                                               "product_id": pid})).json()["rows"]
    assert [(x["id"], x["tanggal"], x["timestamp"]) for x in jan] == [(mid, "2027-01-01", "2026-12-31T20:00:00+00:00")]


async def test_qty_bukan_angka_tidak_menggagalkan(klien, kepala_admin, db, monkeypatch):
    pid, wh = await _produk(db), await _gudang(db)
    _jam(monkeypatch, "2026-12-01T03:00:00+00:00")
    await _roll(pid, wh, 6)
    await _mutasi_lama(db, pid, wh, "2026-12-02T03:00:00+00:00", movement_type="manual_inbound", quantity="12,5")
    await _mutasi_lama(db, pid, wh, "2026-12-02T04:00:00+00:00", movement_type="cycle_count_adjustment", quantity=None)
    b = _baris(await _ringkas(klien, kepala_admin, product_id=pid), pid)
    assert b["masuk"] == 6 and b["saldo_akhir"] == 6
    rows = (await klien.get(ROWS, headers=kepala_admin, params={**DES, "product_id": pid})).json()["rows"]
    assert sorted(x["quantity"] for x in rows) == [0, 0, 6]
    assert (await klien.get(CARD, headers=kepala_admin, params={**DES, "product_id": pid})).status_code == 200


async def test_jumlah_roll_id_dipisah_koma(klien, kepala_admin, db, monkeypatch):
    """`roll_id` berisi beberapa id (pola reservasi lama) dibelah per roll — juga untuk jumlah roll ringkasan."""
    pid, wh = await _produk(db), await _gudang(db)
    await _mutasi_lama(db, pid, wh, "2026-12-02T03:00:00+00:00", movement_type="manual_inbound", quantity=20,
                       roll_id="roll_adp4_ka,roll_adp4_kb")
    b = _baris(await _ringkas(klien, kepala_admin, product_id=pid), pid)
    assert (b["masuk"], b["roll_akhir"]) == (20, 2)


async def test_saring_jenis_lama_dan_cari_berpagar(klien, kepala_admin, db, monkeypatch):
    """Saringan jenis membaca `type` lama (sama dengan tanda & label); cari nomor roll hanya di PT konteks dan memberi
    peringatan bila terpotong batas (bukan diam-diam)."""
    from services import movement_report_service as svc
    pid, wh = await _produk(db), await _gudang(db)
    mid = await _mutasi_lama(db, pid, wh, "2026-12-03T03:00:00+00:00", type="transfer_in", quantity=9)
    rows = (await klien.get(ROWS, headers=kepala_admin, params={**DES, "product_id": pid, "jenis": "transfer_in"})).json()
    assert [x["id"] for x in rows["rows"]] == [mid] and rows["rows"][0]["label"] == "Transfer Masuk"
    t = uuid.uuid4().hex[:4].upper()
    await db.inventory_rolls.insert_many(
        [{"id": f"roll_adp4_c{t}{i}", "roll_no": f"CR{t}-{i:04d}", "owner_entity_id": "ent_ksc", "warehouse_id": wh["id"],
          "product_id": pid, "status": "consumed", "length_remaining": 0} for i in range(svc.BATAS_CARI_ROLL)]
        + [{"id": f"roll_adp4_k{t}{i}", "roll_no": f"CR{t}-K{i}", "owner_entity_id": "ent_kanda",
            "warehouse_id": wh["id"], "product_id": pid, "status": "consumed", "length_remaining": 0} for i in range(3)])
    await _mutasi_lama(db, pid, wh, "2026-12-04T03:00:00+00:00", movement_type="manual_inbound", quantity=1,
                       roll_id=f"roll_adp4_k{t}0", owner="ent_kanda")
    p = {**DES, "product_id": pid, "cari": f"CR{t}"}
    r = (await klien.get(ROWS, headers=kepala_admin, params=p)).json()
    assert r["rows"] == [] and r["peringatan"] == []   # roll PT lain tidak ikut dihitung batas maupun hasil
    await db.inventory_rolls.insert_one({"id": f"roll_adp4_c{t}x", "roll_no": f"CR{t}-9999", "owner_entity_id": "ent_ksc",
                                         "warehouse_id": wh["id"], "product_id": pid, "status": "consumed"})
    r = (await klien.get(ROWS, headers=kepala_admin, params=p)).json()
    assert [w["kode"] for w in r["peringatan"]] == ["CARI_TERPOTONG"]
    s = (await klien.get(SUMMARY, headers=kepala_admin, params=p)).json()
    assert "CARI_TERPOTONG" in [w["kode"] for w in s["peringatan"]]


# ── Uji pakai T1 (21 Des): lot yang dikenal staf ("LOT 9" label/Excel = `dye_lot`) vs kode lot ERP ──────────────────
async def test_uji_pakai_saring_lot_teks_label(klien, kepala_admin, db, monkeypatch):
    """Staf mengetik lot label/Excel ("LOT 9"); mutasi & roll menyimpan kode lot ERP. Saringan lot menerima keduanya
    (ringkasan, rincian, kartu stok), baris membawa `lot_label`, layar menerima `lot_kode` untuk Unduh — dan Pusat
    Export dengan kode itu memberi baris yang sama dengan layar, berkolom `lot_label`."""
    pid, wh = await _produk(db), await _gudang(db)
    kode = f"KSC/LOT-ADP4-{uuid.uuid4().hex[:4]}"
    await db.inventory_lots.insert_one({"id": f"lot_adp4_{uuid.uuid4().hex[:6]}", "lot_number": kode, "dye_lot": "LOT 9",
                                        "entity_id": "ent_ksc", "owner_entity_id": "ent_ksc", "product_id": pid})
    _jam(monkeypatch, "2026-12-03T03:00:00+00:00")
    r1 = await _roll(pid, wh, 40, lot=kode)
    await _roll(pid, wh, 25, lot="LOT LAIN")
    _jam(monkeypatch, "2026-12-04T03:00:00+00:00")
    await _kirim(pid, wh, r1)
    for teks in ("LOT 9", "lot 9", kode):
        rows = (await klien.get(ROWS, headers=kepala_admin, params={**DES, "product_id": pid, "lot": teks})).json()
        assert {x["lot"] for x in rows["rows"]} == {kode}, (teks, rows["rows"])
        assert len(rows["rows"]) == 2 and {x["lot_label"] for x in rows["rows"]} == {"LOT 9"}
        assert rows["lot_kode"][0] == teks and kode in rows["lot_kode"]
        s = await _ringkas(klien, kepala_admin, product_id=pid, lot=teks)
        b = _baris(s, pid)
        assert (b["saldo_awal"], b["masuk"], b["keluar"], b["saldo_akhir"]) == (0, 40, 40, 0), b
    per_lot = await _ringkas(klien, kepala_admin, product_id=pid, per="lot")
    # "LOT LAIN" dibentuk master lot baru oleh penerimaan (kode ERP otomatis) → label = teks yang diketik saat terima
    assert {x["lot_label"] for x in per_lot["rows"]} == {"LOT 9", "LOT LAIN"}
    assert next(x["lot"] for x in per_lot["rows"] if x["lot_label"] == "LOT 9") == kode
    kartu = (await klien.get(CARD, headers=kepala_admin, params={**DES, "product_id": pid, "lot": kode})).json()
    assert kartu["lot_label"] == "LOT 9" and len(kartu["rows"]) == 2
    assert {x["lot_label"] for x in kartu["rows"]} == {"LOT 9"}
    kartu_teks = (await klien.get(CARD, headers=kepala_admin, params={**DES, "product_id": pid, "lot": "LOT 9"})).json()
    assert len(kartu_teks["rows"]) == 2 and kode in kartu_teks["lot_kode"]
    # Unduh = kode lot yang sama dengan layar (`lotFilter` layar) → baris sama + kolom lot label
    r = await klien.post("/api/export-center/preview", headers=kepala_admin, json={
        "dataset": "inventory_movements", "columns": ["timestamp", "lot", "lot_label", "qty_bertanda"],
        "filter": {"op": "and", "items": [{"field": "product_id", "cmp": "eq", "value": pid},
                                          {"field": "lot", "cmp": "in", "value": rows["lot_kode"]}]},
        "date_field": "tanggal_buku", "date_from": "2026-12-01", "date_to": "2026-12-31",
        "sort": [{"key": "timestamp", "dir": "asc"}], "limit": 50})
    assert r.status_code == 200, r.text
    ek = r.json()["rows"]
    assert [(x["lot"], x["lot_label"], x["qty_bertanda"]) for x in ek] == [(kode, "LOT 9", 40), (kode, "LOT 9", -40)]


async def test_uji_pakai_lot_pt_lain_tidak_ikut(klien, kepala_admin, db, monkeypatch):
    """Master lot PT lain dengan teks label sama tidak menambah kode lot (cakupan PT `inventory_lots`)."""
    pid, wh = await _produk(db), await _gudang(db)
    await db.inventory_lots.insert_one({"id": f"lot_adp4_{uuid.uuid4().hex[:6]}", "lot_number": "KANDA/LOT-X-1",
                                        "dye_lot": "LOT 77", "entity_id": "ent_kanda", "owner_entity_id": "ent_kanda",
                                        "product_id": pid})
    _jam(monkeypatch, "2026-12-03T03:00:00+00:00")
    await _roll(pid, wh, 5, lot="LOT 77")
    h = {**kepala_admin, "X-Entity-Id": "ent_ksc"}
    rows = (await klien.get(ROWS, headers=h, params={**DES, "product_id": pid, "lot": "LOT 77"})).json()
    assert "KANDA/LOT-X-1" not in rows["lot_kode"] and len(rows["rows"]) == 1
    assert rows["rows"][0]["lot_label"] == "LOT 77"   # master lot KSC (dibentuk saat terima), bukan milik Kanda
