"""ADAPTASI P3 — info roll satu sumber untuk ERP dan C5 (`roll_timeline_service.roll_info`,
`docs/superpowers/specs/2026-12-20-mode-adaptasi-inventory-design.md` §6.4, bentuk §7).

    python -m pytest backend/tests_mem/test_ADP5_info_roll.py -n 0 -q
"""
import uuid
from datetime import datetime, timedelta, timezone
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


# ── Tindak lanjut tinjauan Task 5 ────────────────────────────────────────────────────────────────────────────────
async def test_sumber_mentah_tidak_bocor(db):
    """`source_document`/rujukan status yang tidak dikenali: id yang sudah teresolusi → nomornya; nomor manusia → apa
    adanya (PT lain → "dokumen PT lain"); id teknis tanpa awalan terdaftar / kode status / `ref_no` jenis tak dikenal →
    "dokumen lain" — tidak pernah id teknis. Pasangan `ref_type`/`ref_id` penulis retur dibaca."""
    import re
    from services.roll_service import dispatch_wh_transfer_rolls, reserve_rolls_for_wh_transfer
    asal, tujuan = await _gudang(db), await _gudang(db)
    roll = await _roll(db, asal)
    trf = "trf_adp5" + uuid.uuid4().hex[:8]                       # awalan `trf_` tidak ada di peta awalan
    await db.warehouse_transfers.insert_one({"id": trf, "code": "TRF-ADP5-09", "entity_id": KSC, "status": "dispatched",
                                             "source_warehouse_id": asal, "dest_warehouse_id": tujuan})
    await reserve_rolls_for_wh_transfer(roll["product_id"], asal, KSC, 50, trf, roll_ids=[roll["id"]])
    await dispatch_wh_transfer_rolls(trf)                          # source_document = id transfer mentah
    pret = _id("pret")
    await db.purchase_returns.insert_one({"id": pret, "number": "PRET-ADP5-01", "entity_id": KSC, "status": "approved"})
    base = {"product_id": roll["product_id"], "warehouse_id": asal, "owner_entity_id": KSC, "roll_id": roll["id"],
            "quantity": 0, "unit": "yard"}
    await db.inventory_movements.insert_many([
        {**base, "id": _id("mov"), "movement_type": "repair_send", "source_document": "ro_0123456789ab",
         "timestamp": "2026-12-21T01:00:00+00:00"},
        {**base, "id": _id("mov"), "movement_type": "hold", "source_document": "available",
         "timestamp": "2026-12-21T01:01:00+00:00"},
        {**base, "id": _id("mov"), "movement_type": "goods_back", "source_document": "PO-LAMA-0001",
         "timestamp": "2026-12-21T01:02:00+00:00"},
        {**base, "id": _id("mov"), "movement_type": "goods_back", "source_document": "SO-PT-LAIN-01",
         "owner_entity_id": "ent_kanda", "timestamp": "2026-12-21T01:03:00+00:00"},
        {**base, "id": _id("mov"), "movement_type": "return_out", "quantity": -1, "ref_type": "purchase_return",
         "ref_id": pret, "source_document": "PRET-ADP5-01", "timestamp": "2026-12-21T01:04:00+00:00"},
    ])
    await db.inventory_rolls.update_one({"id": roll["id"]}, {"$push": {"status_history": {
        "status": "in_transit_transfer", "from": "in_transit_transfer", "timestamp": "2026-12-21T01:05:00+00:00",
        "user": "Uji", "ref_type": "lot", "ref_id": "lot_0123456789ab", "ref_no": "LOT-PT-LAIN-77"}}})
    info = await _info(roll["id"])
    nomor = {e["title"]: e["doc_number"] for e in info["events"] if e["kind"] == "movement"}
    assert nomor["Transfer Keluar"] == "TRF-ADP5-09", nomor          # id mentah yang sudah teresolusi via status
    assert nomor["Kirim Perbaikan"] == "dokumen lain" and nomor["Tahan Stok"] == "dokumen lain", nomor
    lama = [e["doc_number"] for e in info["events"] if e["title"] == "Barang Kembali"]
    assert lama == ["PO-LAMA-0001", "dokumen PT lain"], lama
    assert nomor["Retur Keluar"] == "PRET-ADP5-01"
    assert _docs(info, "return")["PRET-ADP5-01"]["id"] == pret
    # entri status berujukan `lot` (jenis tak dikenal) — dipilih per pelaku, bukan urutan waktu (uji tak bergantung jam)
    assert [e["doc_number"] for e in info["events"] if e["kind"] == "status" and e["actor"] == "Uji"] == ["dokumen lain"]
    teks = str(info)
    assert "LOT-PT-LAIN-77" not in teks and "SO-PT-LAIN-01" not in teks and "ro_0123456789ab" not in teks
    for e in info["events"]:
        assert not re.match(r"^[a-z][a-z0-9]*_[0-9a-f]{6,}", e["doc_number"]), e


async def test_potong_riwayat_induk_anak(db):
    """Ambil sebagian (tanpa mutasi di induk): induk "Dipotong → <anak> (20 yard)" −20 sehingga riwayatnya menjelaskan
    50 → 30; anak "Asal: dipotong dari <induk>" +20 (bukan asal BMM induk)."""
    from services.roll_service import reserve_specific_rolls
    induk = await _roll(db)
    anak = (await reserve_specific_rolls([{"roll_id": induk["id"], "take_qty": 20}],
                                         {"type": "manual_issue", "id": "bkm_adp5_2", "number": "BKM-2612-0006"}))[0]
    info = await _info(induk["id"])
    potong = [e for e in info["events"] if e["kind"] == "cut"]
    assert [(e["title"], e["qty_delta"], e["to"], e["doc_number"]) for e in potong] == [   # + uji pakai T2: pengambilnya
        (f"Dipotong → {anak['roll_no']} (20 yard) · BKM-2612-0006", -20, anak["roll_no"], "BKM-2612-0006")], potong
    assert sum(e["qty_delta"] or 0 for e in info["events"]) == info["roll"]["length_remaining"] == 30
    info_anak = await _info(anak["id"])
    asal = [e for e in info_anak["events"] if e["kind"] in ("cut", "acquired")]
    assert [(e["kind"], e["title"], e["qty_delta"]) for e in asal] == [
        ("cut", f"Asal: dipotong dari {induk['roll_no']}", 20)], asal


async def test_mutasi_terbaru_yang_dipakai(db, monkeypatch):
    """Batas mutasi per roll memakai yang TERBARU (bukan yang tertua), lalu ditampilkan urut naik."""
    from services import roll_timeline_service as rts
    monkeypatch.setattr(rts, "MUTASI_MAKS", 3)
    roll = await _roll(db)
    kini = datetime.now(timezone.utc)   # keenamnya harus sesudah mutasi masuk roll itu sendiri (bertanggal sekarang)
    await db.inventory_movements.insert_many([
        {"id": _id("mov"), "movement_type": "hold", "quantity": 0, "roll_id": roll["id"], "product_id": roll["product_id"],
         "owner_entity_id": KSC, "reason": f"ke-{i}", "timestamp": (kini + timedelta(days=i)).isoformat()}
        for i in range(1, 7)])
    catatan = [e["note"] for e in (await _info(roll["id"]))["events"] if e["kind"] == "movement"]
    assert catatan == ["ke-4", "ke-5", "ke-6"], catatan


async def test_status_label_dokumen(db):
    """Setiap dokumen membawa `status_label` Indonesia dari server (C5 tidak butuh kosakata kedua); `status` tetap."""
    from services.roll_service import reserve_specific_rolls
    induk = await _roll(db)
    so = await _so(db, "SO-ADP5-L")
    await reserve_specific_rolls([{"roll_id": induk["id"], "take_qty": 10}],
                                 {"type": "manual_issue", "id": "bkm_adp5_3", "number": "BKM-2612-0007"})
    await reserve_specific_rolls([{"roll_id": induk["id"], "take_qty": 5}], {"type": "sales_order", "id": so})  # panjang
    await db.rfid_print_jobs.insert_one({"id": _id("rpj"), "job_number": "PJ-ADP5-L", "owner_entity_id": KSC,
                                         "status": "printed", "created_at": "2026-12-02T01:00:00+00:00",
                                         "items": [{"roll_id": induk["id"]}]})
    info = await _info(induk["id"])
    for d in info["documents"]:
        assert "status" in d and "status_label" in d, d
        if d["status"]:
            assert d["status_label"] and d["status_label"] != d["status"], d
    assert _docs(info, "print_job")["PJ-ADP5-L"]["status_label"] == "Tercetak"
    assert {d["status_label"] for d in info["documents"] if d["type"] == "child_roll"} == {"Dipesan"}
    assert _docs(info, "so")["SO-ADP5-L"]["status_label"] == "Terkonfirmasi"   # kata dari kamus status (G5-C); reservasi panjang (length_reservations)


async def test_petunjuk_pt_lain_tidak_bocor(db):
    """Roll pernah pindah PT: petunjuk nomor dari jejak yang asalnya tidak pasti / milik PT lain tidak ditampilkan
    (dokumennya tidak ditemukan) — label netral, dan tidak masuk daftar dokumen."""
    roll = await _roll(db)
    await db.inventory_rolls.update_one({"id": roll["id"]}, {
        "$set": {"acquired_history": [{"via": "inbound", "owner_entity_name": "Kanda", "replaced_by_transfer": "TRF-X"}]},
        "$push": {"status_history": {"status": "available", "from": "reserved", "timestamp": "2026-12-01T01:00:00+00:00",
                                     "user": "Uji", "ref_type": "manual_issue", "ref_id": "bkm_lain_adp5",
                                     "ref_no": "BKM-PTLAIN-1"}}})
    await db.inventory_movements.insert_one({
        "id": _id("mov"), "movement_type": "transfer_out", "quantity": -1, "roll_id": roll["id"],
        "product_id": roll["product_id"], "owner_entity_id": "ent_kanda", "source_document": "transfer_TRF-LAIN-9",
        "timestamp": "2026-12-01T02:00:00+00:00"})
    info = await _info(roll["id"])
    status = [e for e in info["events"] if e["kind"] == "status"]
    assert [e["doc_number"] for e in status if e["actor"] == "Uji"] == ["dokumen lain"], status
    kirim = [e for e in info["events"] if e["title"] == "Transfer Keluar"]
    assert kirim[0]["doc_number"] == "dokumen PT lain", kirim
    assert "BKM-PTLAIN-1" not in str(info) and "TRF-LAIN-9" not in str(info)
    assert not [d for d in info["documents"] if d["type"] == "manual_issue"]


async def test_info_expected_dan_aturan_koreksi(db):
    roll = await _roll(db)
    info = await _info(roll["id"])
    assert info["expected"] == {"length_remaining": 50, "lot": roll["dye_lot"], "grade": "A", "bin_id": None}
    assert info["aturan_koreksi"]["alasan_min"] == 5 and "available" in info["aturan_koreksi"]["status_boleh"]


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


async def test_handheld_info_luar_cakupan_404(klien, hh, akun, sesi, kepala_admin, db):
    """G3-A (keputusan pemilik: petugas gudang bekerja per gudang, bukan per PT) — roll PT lain di gudang perangkatnya kini
    terbuka bagi petugas gudang; dulu 404. Yang bekerja per PT tetap 404, dan gudang lain tetap 404 untuk semuanya."""
    gudang_lain = await _roll(db)                                   # gudang di luar cakupan perangkat
    pt_lain = await _roll(db, hh["wid"], entitas="ent_kanda")       # gudang perangkat, PT lain
    r = await klien.post("/api/access/roles", headers=kepala_admin, json={
        "label": "Gudang Satu PT", "base_role": "warehouse", "description": "peran uji", "traits": {"lingkup_kerja": "pt"}})
    assert r.status_code == 200, r.text
    satu_pt = await sesi(await akun((r.json().get("role") or r.json())["id"], entitas=(KSC,)))
    per_pt = {"Authorization": satu_pt["Authorization"], "X-Device-Key": hh["key"]}
    for kepala, tertutup in ((hh["kepala"], (gudang_lain["id"], "roll_tidak_ada_adp5")),
                             (per_pt, (gudang_lain["id"], pt_lain["id"], "roll_tidak_ada_adp5"))):
        for rid in tertutup:
            r = await klien.get(f"/api/handheld/rolls/{rid}/info", headers=kepala)
            assert r.status_code == 404, (rid, r.text)
            assert r.json()["detail"]["code"] == "ROLL_NOT_FOUND"
            assert gudang_lain["roll_no"] not in r.text and pt_lain["roll_no"] not in r.text
    r = await klien.get(f"/api/handheld/rolls/{pt_lain['id']}/info", headers=hh["kepala"])
    assert r.status_code == 200 and r.json()["roll"]["id"] == pt_lain["id"], r.text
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


# ── Uji pakai T2 (21 Des): induk menyebut dokumen yang mengambil potongannya ─────────────────────────────────────────
async def test_uji_pakai_induk_menyebut_dokumen_pengambil_potongan(db):
    """Potongan yang keluar lewat BKL: Jejak/Info INDUK mencantumkan BKL itu di `documents` dan di kejadian
    "Dipotong → <anak> (qty) · BKL-…" (dari `reserved_ref` anak yang tetap tersimpan sesudah keluar). Dokumen pengambil
    milik PT lain tidak ikut daftar dokumen."""
    from services import roll_state as rs
    from services.roll_service import reserve_specific_rolls
    induk = await _roll(db)
    bkl = _id("bkl")
    await db.manual_issues.insert_one({"id": bkl, "number": "BKL-2612-0091", "entity_id": KSC, "status": "posted"})
    anak = (await reserve_specific_rolls([{"roll_id": induk["id"], "take_qty": 20}],
                                         {"type": "manual_issue", "id": bkl, "number": "BKL-2612-0091"}))[0]
    await rs.transition(anak["id"], "delivered", from_="reserved", reason="uji T2",
                        ref={"type": "manual_issue", "id": bkl, "no": "BKL-2612-0091"})
    info = await _info(induk["id"])
    bk = _docs(info, "manual_issue")
    assert set(bk) == {"BKL-2612-0091"} and bk["BKL-2612-0091"]["id"] == bkl, info["documents"]
    assert bk["BKL-2612-0091"]["status"] == "posted"
    potong = [e for e in info["events"] if e["kind"] == "cut"]
    assert [(e["title"], e["doc_number"]) for e in potong] == [
        (f"Dipotong → {anak['roll_no']} (20 yard) · BKL-2612-0091", "BKL-2612-0091")], potong
    # pengambil milik PT lain: tidak ada di dokumen induk; kejadian hanya menyebut "dokumen PT lain"
    induk2 = await _roll(db)
    lain = _id("bkl")
    await db.manual_issues.insert_one({"id": lain, "number": "KANDA-BKL-1", "entity_id": "ent_kanda", "status": "posted"})
    await reserve_specific_rolls([{"roll_id": induk2["id"], "take_qty": 10}],
                                 {"type": "manual_issue", "id": lain, "number": "KANDA-BKL-1"})
    info2 = await _info(induk2["id"])
    assert _docs(info2, "manual_issue") == {} and "KANDA-BKL-1" not in str(info2), info2["documents"]


# ── Tinjauan akhir I2: BMM/BKL/koreksi roll terdaftar di peta dokumen → nomor + tautan ──────────────────────────────
async def test_I2_dokumen_adaptasi_bertautan_dari_peta(db):
    from services import doc_refs_service as refs
    from services import rfid_print_plan as plan
    from services import roll_timeline_service as rts
    from services.roll_service import reserve_specific_rolls
    bmm, bkl, kor = _id("bmm"), _id("bkl"), _id("rcor")
    await db.manual_receipts.insert_one({"id": bmm, "number": "BMM-2612-0901", "entity_id": KSC, "status": "posted"})
    await db.manual_issues.insert_one({"id": bkl, "number": "BKL-2612-0901", "entity_id": KSC, "status": "posted"})
    roll = await _roll(db)
    await db.inventory_rolls.update_one({"id": roll["id"]}, {"$set": {"acquired": {"via": "manual_receipt", "ref_id": bmm}}})
    await db.roll_corrections.insert_one({"id": kor, "number": "KOR-X-1", "entity_id": KSC, "status": "applied",
                                          "roll_id": roll["id"]})
    await db.inventory_movements.insert_one({
        "id": _id("mov"), "movement_type": "roll_correction", "quantity": 0, "product_id": roll["product_id"],
        "warehouse_id": roll["warehouse_id"], "owner_entity_id": KSC, "roll_id": roll["id"], "source_doc_type":
        "roll_correction", "source_doc_id": kor, "source_document": "KOR-X-1", "timestamp": "2026-12-21T01:00:00+00:00"})
    await reserve_specific_rolls([{"roll_id": roll["id"], "take_qty": 10}],
                                 {"type": "manual_issue", "id": bkl, "number": "BKL-2612-0901"})
    info = await _info(roll["id"])
    d = {x["type"]: x for x in info["documents"]}
    assert d["manual_receipt"]["link"] == {"view": "operations", "tab": "bmm", "focus_type": "manual_receipt",
                                           "focus_id": bmm, "number": "BMM-2612-0901"}, d
    assert d["manual_receipt"]["label"] == refs.DOC_TYPES["manual_receipt"]["label"] == "Barang Masuk Manual"
    assert d["manual_issue"]["link"]["tab"] == "bkl" and d["manual_issue"]["number"] == "BKL-2612-0901"
    assert d["roll_correction"]["link"] == {"view": "stock-rolls", "tab": "", "focus_type": "inventory_roll",   # STOK-1 — bagian Roll di Stok Barang

                                            "focus_id": roll["id"], "number": "KOR-X-1"}
    # satu sumber: tidak ada label/field cadangan untuk jenis yang terdaftar
    for k in ("manual_receipt", "manual_issue", "roll_correction"):
        assert rts._SUMBER[k][2] == k and rts._SUMBER[k][3] == "" and rts._SUMBER[k][4] == ()
    assert plan.SOURCE_NOUN["manual_receipt"] == refs.DOC_TYPES["manual_receipt"]["label"]
    assert (await plan.source_labels([f"manual_receipt:{bmm}"]))[f"manual_receipt:{bmm}"] == "BMM-2612-0901"


async def test_I2_laporan_mutasi_dokumen_bertautan(klien, kepala_admin, db):
    from services.movement_service import record_movement
    roll = await _roll(db)
    bmm = _id("bmm")
    await db.manual_receipts.insert_one({"id": bmm, "number": "BMM-2612-0902", "entity_id": KSC, "status": "posted"})
    await record_movement(movement_type="manual_receipt", quantity=5, unit="yard", product_id=roll["product_id"],
                          warehouse_id=roll["warehouse_id"], owner_entity_id=KSC, roll_id=roll["id"],
                          source_document="BMM-2612-0902", source_doc_type="manual_receipt", source_doc_id=bmm)
    from services.book_date import tanggal_buku
    hari = tanggal_buku(None)
    rows = (await klien.get("/api/inventory/movement-report/rows", headers=kepala_admin, params={
        "dari": hari[:8] + "01", "sampai": hari, "product_id": roll["product_id"]})).json()["rows"]
    bm = next(x for x in rows if x["dokumen"] == "BMM-2612-0902")
    assert (bm["dokumen_link"]["view"], bm["dokumen_link"]["tab"], bm["dokumen_link"]["focus_type"],
            bm["dokumen_link"]["focus_id"]) == ("operations", "bmm", "manual_receipt", bmm), bm
