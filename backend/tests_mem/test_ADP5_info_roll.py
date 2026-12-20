"""ADAPTASI P3 — info roll satu sumber untuk ERP dan C5 (`roll_timeline_service.roll_info`,
`docs/superpowers/specs/2026-12-20-mode-adaptasi-inventory-design.md` §6.4, bentuk §7).

    python -m pytest backend/tests_mem/test_ADP5_info_roll.py -n 0 -q
"""
import uuid
from typing import Any, Dict

import pytest

pytestmark = pytest.mark.anyio

KSC = "ent_ksc"
KUNCI_ROLL = {"id", "roll_no", "product_name", "sku", "lot", "dye_lot", "grade", "length_remaining", "unit", "status",
              "status_label", "warehouse_name", "bin_code", "owner_name", "epc_tail", "label_outdated"}
KUNCI_DOKUMEN = {"type", "id", "number", "label", "status"}
KUNCI_EVENT = {"at", "kind", "title", "doc_number", "qty_delta", "from", "to", "actor", "note"}


def _id(awal: str) -> str:
    return f"{awal}_adp5{uuid.uuid4().hex[:8]}"


async def _produk(db) -> str:
    pid = _id("prod")
    await db.products.insert_one({"id": pid, "sku": pid.upper(), "name": f"Kain {pid}", "base_unit": "yard",
                                  "grade": "A", "harga_pokok": 0, "status": "active"})
    return pid


async def _gudang(db) -> str:
    wid = _id("wh")
    await db.warehouses.insert_one({"id": wid, "code": wid[-6:].upper(), "name": f"Gudang Uji {wid[-6:]}",
                                    "roles": ["storage"], "sharing_mode": "shared", "entity_ids": [], "active": True,
                                    "is_active": True})
    return wid


async def _roll(db, wid: str = "", panjang: float = 50.0, entitas: str = KSC) -> Dict[str, Any]:
    from services.roll_service import create_inbound_roll
    return await create_inbound_roll(await _produk(db), wid or await _gudang(db), entitas, panjang)


async def _so(db, nomor: str) -> str:
    sid = _id("so")
    await db.sales_orders.insert_one({"id": sid, "number": nomor, "entity_id": KSC, "status": "confirmed"})
    return sid


async def _info(roll_id: str, **kw):
    from services.roll_timeline_service import roll_info
    return await roll_info(roll_id, entity_ids=kw.pop("entity_ids", [KSC]), **kw)


def _docs(info, jenis: str) -> Dict[str, Dict[str, Any]]:
    return {d["number"]: d for d in info["documents"] if d["type"] == jenis}


async def test_dokumen_semua_so(db):
    """Roll dicadangkan SO-A → dilepas → dicadangkan SO-B: kedua nomor SO ada di `documents` (bukan hanya SO aktif),
    juga SO dari mutasi reservasi lama yang menunjuk banyak roll sekaligus (`roll_id` "r1,r2")."""
    from services.roll_service import release_order_rolls, reserve_specific_rolls
    roll = await _roll(db)
    so_a, so_b, so_c = await _so(db, "SO-ADP5-A"), await _so(db, "SO-ADP5-B"), await _so(db, "SO-ADP5-C")
    await reserve_specific_rolls([{"roll_id": roll["id"]}], {"type": "sales_order", "id": so_a})
    await release_order_rolls(so_a)
    await reserve_specific_rolls([{"roll_id": roll["id"]}], {"type": "sales_order", "id": so_b})
    await db.inventory_movements.insert_one({   # pola lama `record_reservation_movements`: satu baris banyak roll
        "id": _id("mov"), "movement_type": "reservation", "quantity": 80, "product_id": roll["product_id"],
        "warehouse_id": roll["warehouse_id"], "owner_entity_id": KSC, "roll_id": f"roll_lain_adp5,{roll['id']}",
        "source_document": so_c, "timestamp": "2026-12-01T01:00:00+00:00"})
    info = await _info(roll["id"])
    so = _docs(info, "so")
    assert {"SO-ADP5-A", "SO-ADP5-B", "SO-ADP5-C"} <= set(so), info["documents"]
    assert so["SO-ADP5-A"]["id"] == so_a and so["SO-ADP5-B"]["status"] == "confirmed"
    kunci = [(d["type"], d["id"]) for d in info["documents"]]
    assert len(kunci) == len(set(kunci)), "dokumen unik per (type, id)"
    for d in info["documents"]:
        assert KUNCI_DOKUMEN <= set(d) and d["label"], d
    assert KUNCI_ROLL <= set(info["roll"]), sorted(KUNCI_ROLL - set(info["roll"]))
    assert info["roll"]["status"] == "reserved" and info["roll"]["status_label"] == "Dipesan"


async def test_potong_induk_anak(db):
    """Potong (keluar sebagian): anak punya dokumen `parent_roll` (nomor induk), induk punya `child_roll`; nomor dokumen
    pencadang anak (BKM) ikut tampil dari rujukannya walau koleksinya belum ada."""
    from services.roll_service import reserve_specific_rolls
    induk = await _roll(db)
    anak = (await reserve_specific_rolls([{"roll_id": induk["id"], "take_qty": 20}],
                                         {"type": "manual_issue", "id": "bkm_adp5_1", "number": "BKM-2612-0005"}))[0]
    assert anak["parent_roll_id"] == induk["id"]
    info_anak = await _info(anak["id"])
    assert set(_docs(info_anak, "parent_roll")) == {induk["roll_no"]}, info_anak["documents"]
    assert _docs(info_anak, "parent_roll")[induk["roll_no"]]["id"] == induk["id"]
    assert set(_docs(info_anak, "manual_issue")) == {"BKM-2612-0005"}
    info_induk = await _info(induk["id"])
    assert set(_docs(info_induk, "child_roll")) == {anak["roll_no"]}, info_induk["documents"]
    assert info_induk["roll"]["length_remaining"] == 30


async def test_transfer_dan_cetak(db):
    """Roll ikut TRF (pesan → kirim) dan job cetak label → dokumen `transfer` (nomor TRF) dan `print_job` (nomor PJ);
    mutasi kirim menyebut nomor TRF, bukan teks teknis `transfer_<kode>`."""
    from services.roll_service import dispatch_wh_transfer_rolls, reserve_rolls_for_wh_transfer
    asal, tujuan = await _gudang(db), await _gudang(db)
    roll = await _roll(db, asal)
    trf = _id("trn")
    await db.warehouse_transfers.insert_one({"id": trf, "code": "TRF-ADP5-01", "entity_id": KSC, "status": "dispatched",
                                             "source_warehouse_id": asal, "dest_warehouse_id": tujuan})
    await reserve_rolls_for_wh_transfer(roll["product_id"], asal, KSC, 50, trf, roll_ids=[roll["id"]])
    await dispatch_wh_transfer_rolls(trf, source_document="transfer_TRF-ADP5-01")
    await db.rfid_print_jobs.insert_one({"id": _id("rpj"), "job_number": "PJ-ADP5-01", "owner_entity_id": KSC,
                                         "warehouse_id": asal, "status": "printed", "created_at": "2026-12-02T01:00:00+00:00",
                                         "items": [{"roll_id": roll["id"]}]})
    info = await _info(roll["id"])
    assert _docs(info, "transfer")["TRF-ADP5-01"]["id"] == trf, info["documents"]
    assert _docs(info, "transfer")["TRF-ADP5-01"]["status"] == "dispatched"
    assert set(_docs(info, "print_job")) == {"PJ-ADP5-01"}
    kirim = [e for e in info["events"] if e["kind"] == "movement" and e["title"] == "Transfer Keluar"]
    assert kirim and kirim[0]["doc_number"] == "TRF-ADP5-01" and kirim[0]["qty_delta"] == -50, kirim
    assert info["roll"]["status"] == "in_transit_transfer"


async def test_event_status_history_dan_label(db):
    """Setiap entri `status_history` muncul sebagai event; judul mutasi = label katalog (tidak ada "Mutasi: <kode>");
    bentuk event baku (§7); event terurut waktu."""
    from services.movement_catalog import MOVEMENT_TYPES
    from services.roll_service import release_order_rolls, reserve_specific_rolls
    roll = await _roll(db)
    so = await _so(db, "SO-ADP5-E")
    await reserve_specific_rolls([{"roll_id": roll["id"]}], {"type": "sales_order", "id": so})
    await release_order_rolls(so, why="pesanan diubah")
    riwayat = (await db.inventory_rolls.find_one({"id": roll["id"]}, {"_id": 0}))["status_history"]
    assert len(riwayat) >= 2
    info = await _info(roll["id"])
    status = [e for e in info["events"] if e["kind"] == "status"]
    assert len(status) == len(riwayat), (status, riwayat)
    assert [(e["from"], e["to"]) for e in status][-2:] == [("Tersedia", "Dipesan"), ("Dipesan", "Tersedia")]
    assert status[-1]["doc_number"] == "SO-ADP5-E" and status[-1]["note"] == "pesanan diubah"
    mutasi = [e for e in info["events"] if e["kind"] == "movement"]
    assert MOVEMENT_TYPES["manual_inbound"]["label"] in [e["title"] for e in mutasi]
    assert MOVEMENT_TYPES["release_reservation"]["label"] in [e["title"] for e in mutasi]
    for e in info["events"]:
        assert set(e) == KUNCI_EVENT, e
        assert not e["title"].startswith("Mutasi:"), e
    masuk = next(e for e in mutasi if e["title"] == MOVEMENT_TYPES["manual_inbound"]["label"])
    assert masuk["qty_delta"] == 50
    lepas = next(e for e in mutasi if e["title"] == MOVEMENT_TYPES["release_reservation"]["label"])
    assert lepas["qty_delta"] is None and lepas["doc_number"] == "SO-ADP5-E"   # reservasi = bukan fisik
    from services.roll_timeline_service import _waktu
    assert [_waktu(e["at"]) for e in info["events"]] == sorted(_waktu(e["at"]) for e in info["events"])


async def test_dokumen_generik_dari_mutasi(db):
    """Dokumen jenis baru (BMM, koreksi) dibaca dari field baku mutasi (`source_doc_type`/`source_doc_id`/
    `source_document`) — muncul begitu penulisnya ada, tanpa peta per koleksi."""
    from services.movement_service import record_movement
    roll = await _roll(db)
    base = {"unit": "yard", "product_id": roll["product_id"], "warehouse_id": roll["warehouse_id"], "owner_entity_id": KSC,
            "roll_id": roll["id"], "actor": {"id": "usr_x", "name": "Siti Gudang"}}
    await record_movement(movement_type="manual_receipt", quantity=5, source_doc_type="manual_receipt",
                          source_doc_id="bmm_adp5_1", source_document="BMM-2612-0007", adaptasi=True, **base)
    await record_movement(movement_type="roll_correction", quantity=-1.5, source_doc_type="roll_correction",
                          source_doc_id="rcor_adp5_1", source_document="KOR-2612-0001", reason="salah ukur", **base)
    info = await _info(roll["id"])
    assert _docs(info, "manual_receipt")["BMM-2612-0007"]["id"] == "bmm_adp5_1", info["documents"]
    assert set(_docs(info, "roll_correction")) == {"KOR-2612-0001"}
    bmm = next(e for e in info["events"] if e["doc_number"] == "BMM-2612-0007")
    assert (bmm["title"], bmm["qty_delta"], bmm["actor"]) == ("Barang Masuk Manual", 5, "Siti Gudang")
    kor = next(e for e in info["events"] if e["doc_number"] == "KOR-2612-0001")
    assert (kor["kind"], kor["qty_delta"], kor["note"]) == ("correction", -1.5, "salah ukur")


async def test_kueri_berkelompok_tanpa_n_plus_1(db, monkeypatch):
    """Nomor dokumen diambil SATU kueri per koleksi, tidak bertambah dengan jumlah SO/mutasi."""
    import mongomock_motor
    from services.roll_service import release_order_rolls, reserve_specific_rolls
    roll = await _roll(db)
    for i in range(4):
        so = await _so(db, f"SO-ADP5-N{i}")
        await reserve_specific_rolls([{"roll_id": roll["id"]}], {"type": "sales_order", "id": so})
        await release_order_rolls(so)
    asli, hitung = mongomock_motor.AsyncMongoMockCollection.find, {}

    def _find(self, *a, **k):
        hitung[self.name] = hitung.get(self.name, 0) + 1
        return asli(self, *a, **k)
    monkeypatch.setattr(mongomock_motor.AsyncMongoMockCollection, "find", _find)
    info = await _info(roll["id"])
    assert {f"SO-ADP5-N{i}" for i in range(4)} <= set(_docs(info, "so"))
    assert hitung.get("sales_orders") == 1 and hitung.get("inventory_movements") == 1, hitung
    assert max(hitung.values()) == 1, hitung


async def test_di_luar_cakupan_none(db):
    roll = await _roll(db, entitas="ent_kanda")
    assert await _info(roll["id"]) is None, "PT lain"
    assert await _info("roll_tidak_ada_adp5") is None
    assert await _info(roll["id"], entity_ids=["ent_kanda"], warehouse_ids=["wh_lain"]) is None, "gudang lain"
    assert (await _info(roll["id"], entity_ids=["ent_kanda"], warehouse_ids=[roll["warehouse_id"]]))["roll"]["id"] == roll["id"]


# ── Handheld C5 ─────────────────────────────────────────────────────────────────────────────────────────────────
@pytest.fixture(scope="module")
async def hh(klien, kepala_admin, akun, sesi, db):
    """Perangkat C5 bercakupan satu gudang + operator gudang PT KSC."""
    wid = await _gudang(db)
    r = await klien.post("/api/handheld/devices", headers=kepala_admin,
                         json={"name": "C5 Uji ADP5", "warehouse_id": wid, "code": "C5-ADP5", "scope_level": "warehouse"})
    assert r.status_code == 200, r.text
    operator = await akun("warehouse", entitas=(KSC,))
    kepala = {"Authorization": (await sesi(operator))["Authorization"], "X-Device-Key": r.json()["api_key"]}
    return {"kepala": kepala, "wid": wid, "key": r.json()["api_key"]}


async def test_handheld_info_tanpa_log_scan(klien, hh, db):
    """`GET /api/handheld/rolls/{id}/info` = isi yang sama dengan ERP + izin aksi; tidak mencatat pindai."""
    roll = await _roll(db, hh["wid"])
    tag = _id("rtag")
    await db.rfid_tags.insert_one({"id": tag, "epc": "E2A0ADP5000000000000ABCD1234", "status": "active",
                                   "roll_id": roll["id"], "encoded_at": "2026-12-03T01:00:00+00:00"})
    await db.inventory_rolls.update_one({"id": roll["id"]}, {"$set": {"rfid_tag_id": tag}})
    scans, reads = await db.roll_scans.count_documents({}), await db.rfid_reads.count_documents({})
    r = await klien.get(f"/api/handheld/rolls/{roll['id']}/info", headers=hh["kepala"])
    assert r.status_code == 200, r.text
    out = r.json()
    assert out["roll"]["id"] == roll["id"] and out["roll"]["epc_tail"] == "ABCD1234"
    assert "epc" not in out["roll"], "C5 tidak menampilkan kode teknis tag"
    assert (out["can_correct"], out["can_reprint"]) == (True, True), "peran gudang: inventory.correct_roll + wms.print"
    assert KUNCI_ROLL <= set(out["roll"]) and isinstance(out["documents"], list) and out["events"]
    assert (await db.roll_scans.count_documents({}), await db.rfid_reads.count_documents({})) == (scans, reads)
    assert not (await db.inventory_rolls.find_one({"id": roll["id"]}, {"_id": 0})).get("last_scan")
    erp = await _info(roll["id"])
    assert {d["number"] for d in out["documents"]} == {d["number"] for d in erp["documents"]}


async def test_handheld_izin_aksi_ikut_izin(klien, hh, akun, sesi, peran_tanpa_acuan, db):
    roll = await _roll(db, hh["wid"])
    peran = await peran_tanpa_acuan({"wms": ["view"]})
    lihat = await akun(peran, entitas=(KSC,))
    kepala = {"Authorization": (await sesi(lihat))["Authorization"], "X-Device-Key": hh["key"]}
    r = await klien.get(f"/api/handheld/rolls/{roll['id']}/info", headers=kepala)
    assert r.status_code == 200, r.text
    assert (r.json()["can_correct"], r.json()["can_reprint"]) == (False, False)
    tanpa = await akun(await peran_tanpa_acuan({"inventory": ["view"]}), entitas=(KSC,))
    r = await klien.get(f"/api/handheld/rolls/{roll['id']}/info",
                        headers={"Authorization": (await sesi(tanpa))["Authorization"], "X-Device-Key": hh["key"]})
    assert r.status_code == 403, "izin wms.view wajib"


async def test_handheld_info_luar_cakupan_404(klien, hh, db):
    gudang_lain = await _roll(db)                                   # gudang di luar cakupan perangkat
    pt_lain = await _roll(db, hh["wid"], entitas="ent_kanda")       # gudang perangkat, PT lain
    for rid in (gudang_lain["id"], pt_lain["id"], "roll_tidak_ada_adp5"):
        r = await klien.get(f"/api/handheld/rolls/{rid}/info", headers=hh["kepala"])
        assert r.status_code == 404, (rid, r.text)
        assert r.json()["detail"]["code"] == "ROLL_NOT_FOUND"
        assert gudang_lain["roll_no"] not in r.text and pt_lain["roll_no"] not in r.text
    r = await klien.get(f"/api/handheld/rolls/{gudang_lain['id']}/info", headers={"X-Device-Key": hh["key"]})
    assert r.status_code == 401, "login operator wajib"


# ── ERP ─────────────────────────────────────────────────────────────────────────────────────────────────────────
async def test_erp_cakupan_gudang(klien, kepala_admin, akun, sesi, db, monkeypatch):
    """`GET /inventory/rolls/{id}/journey-timeline` = `roll_info` bercakupan PT **dan** gudang (lokasi kerja)."""
    from services import location_scope

    async def _nyala():
        return True
    monkeypatch.setattr(location_scope, "enforced", _nyala)
    roll = await _roll(db)
    lain = await _gudang(db)
    petugas = await akun("warehouse", entitas=(KSC,))
    await db.users.update_one({"id": petugas["id"]}, {"$set": {"location_warehouse_ids": [lain]}})
    h = await sesi(await db.users.find_one({"id": petugas["id"]}, {"_id": 0}))
    r = await klien.get(f"/api/inventory/rolls/{roll['id']}/journey-timeline", headers=h)
    assert r.status_code == 404, r.text
    assert roll["roll_no"] not in r.text
    await db.users.update_one({"id": petugas["id"]}, {"$set": {"location_warehouse_ids": [lain, roll["warehouse_id"]]}})
    h = await sesi(await db.users.find_one({"id": petugas["id"]}, {"_id": 0}))
    r = await klien.get(f"/api/inventory/rolls/{roll['id']}/journey-timeline", headers=h)
    assert r.status_code == 200, r.text
    out = r.json()
    assert set(out) >= {"roll", "documents", "events", "can_correct", "can_reprint"}
    assert KUNCI_ROLL <= set(out["roll"]) and out["roll"]["warehouse_name"].startswith("Gudang Uji")
    pt_lain = await _roll(db, entitas="ent_kanda")
    r = await klien.get(f"/api/inventory/rolls/{pt_lain['id']}/journey-timeline", headers=kepala_admin)
    assert r.status_code == 404 and pt_lain["roll_no"] not in r.text
