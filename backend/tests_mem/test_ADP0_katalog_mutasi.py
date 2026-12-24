"""ADAPTASI P0 — katalog jenis mutasi, penulis mutasi baku, dan kontrak mode adaptasi
(`docs/superpowers/specs/2026-12-20-mode-adaptasi-inventory-design.md` §5, §6.1, §6.8 B-6/B-7, §7).

    python -m pytest backend/tests_mem/test_ADP0_katalog_mutasi.py -n 0 -q
"""
import re
import uuid
from pathlib import Path
from typing import Any, Dict

import pytest
from fastapi import HTTPException

BACKEND = Path(__file__).resolve().parents[1]
#: Jenis mutasi yang ditulis lewat variabel (tidak tertangkap pola literal `movement_type="…"`).
JENIS_DINAMIS = {
    # create_inbound_roll(acquired_via=…) — jenis mutasi = acquired_via
    "manual_inbound", "initial_registration", "subcon_receipt", "subcon_receipt_byproduct", "production_output",
    "cycle_count_found", "bs_karung",
    # qc_service mov_type · putaway_order_service · repair_order_service · stock_count_roll_service
    "qc_accept", "qc_reject_damaged", "qc_reject_return", "putaway_transfer_out", "putaway_transfer_in",
    "repair_send", "repair_cancel", "repair_loss", "repair_receive", "repair_ganti_keluar", "repair_ganti_masuk",
    "cycle_count_relocation", "cycle_count_write_off",
    # return_intake_service · return_qc2_nasib · return_service · bs_penghapusan · bs_regrade
    "return_quarantine_out", "quarantine_release", "quarantine_scrap", "bs_dihapus", "bs_jadi_kiloan",
    # stock_bucket_service (termasuk `<jenis>_rollback` dari move_rolls_by_qty) · makloon_loss_service
    "subcon_loss", "hold_rollback", "wip_start_rollback", "subcon_issue_rollback", "bucket_move_rollback",
}
ARAH = {"masuk", "keluar", "pindah", "non_fisik", None}


def _literal_di_kode() -> set:
    # `movement_type="x"` · `"movement_type": "x"` · bawaan parameter bertipe `movement_type: str = "x"`
    pola = (re.compile(r'movement_type"\s*:\s*"([a-z_]+)"'),
            re.compile(r'movement_type\s*(?::\s*\w+\s*)?=\s*"([a-z_]+)"'))
    hasil = set()
    for f in BACKEND.rglob("*.py"):
        if any(p.startswith("tests") for p in f.relative_to(BACKEND).parts[:-1]):
            continue
        teks = f.read_text(encoding="utf-8", errors="replace")
        for p in pola:
            hasil.update(p.findall(teks))
    return hasil


async def test_katalog_meliputi_semua_jenis_di_kode():
    from services.movement_catalog import MOVEMENT_TYPES
    literal = _literal_di_kode()
    assert {"initial_stock", "putaway", "reservation", "bucket_move"} <= literal   # pola menemukan sesuatu
    assert sorted(literal - set(MOVEMENT_TYPES)) == []
    assert sorted(JENIS_DINAMIS - set(MOVEMENT_TYPES)) == []
    # create_inbound_roll(acquired_via="…") di kode produksi = jenis mutasi roll yang lahir
    via = set()
    for d in ("services", "routers"):
        for f in (BACKEND / d).rglob("*.py"):
            via.update(re.findall(r'acquired_via\s*=\s*"([a-z_]+)"', f.read_text(encoding="utf-8")))
    assert via and sorted(via - set(MOVEMENT_TYPES)) == []


async def test_bentuk_katalog_konsisten():
    from services.movement_catalog import MOVEMENT_TYPES
    label = [v["label"].strip().lower() for v in MOVEMENT_TYPES.values()]
    assert len(label) == len(set(label)), "label ganda membuat penyaring jenis mutasi rancu"
    for kode, v in MOVEMENT_TYPES.items():
        assert set(v) == {"label", "arah", "fisik"}, kode
        assert v["label"] and v["arah"] in ARAH, kode
        assert v["fisik"] is (v["arah"] != "non_fisik"), kode   # non_fisik ⇔ tidak masuk saldo


#: B-6 — jenis penulis yang mewakili tiap aturan saldo fisik gudang: (arah, fisik).
B6 = {
    "initial_stock": ("masuk", True), "inbound_receiving": ("masuk", True), "outbound_ship": ("keluar", True),
    "transfer_out": ("keluar", True),   # berangkat → roll transit, keluar dari saldo fisik gedung asal
    "transfer_in": ("masuk", True), "subcon_issue": ("keluar", True),   # ke mitra makloon (offsite)
    "subcon_consume": ("non_fisik", False),   # terpakai DI mitra: sudah di luar saldo gudang
    "cycle_count_adjustment": (None, True),   # ± — arah dari tanda qty
    "roll_cut": ("pindah", True), "putaway": ("pindah", True),
    "reservation": ("non_fisik", False), "release_reservation": ("non_fisik", False),
    "qc_accept": ("non_fisik", False),   # karantina → tersedia: dua-duanya fisik
    "quarantine_scrap": ("non_fisik", False), "hold": ("non_fisik", False),
    "qc_reject_return": ("keluar", True),   # karantina → retur pemasok (terminal)
    "manual_receipt": ("masuk", True), "manual_issue": ("keluar", True), "roll_correction": (None, True),
}


async def test_katalog_aturan_saldo_b6():
    from services.movement_catalog import MOVEMENT_TYPES, arah_dari
    salah = {k: (MOVEMENT_TYPES[k]["arah"], MOVEMENT_TYPES[k]["fisik"]) for k in B6
             if (MOVEMENT_TYPES[k]["arah"], MOVEMENT_TYPES[k]["fisik"]) != B6[k]}
    assert salah == {}
    assert arah_dari({"movement_type": "cycle_count_adjustment", "quantity": -4}) == "keluar"
    assert arah_dari({"movement_type": "cycle_count_adjustment", "quantity": 4}) == "masuk"


async def test_jenis_baru_ada():
    from services.movement_catalog import MOVEMENT_TYPES
    assert MOVEMENT_TYPES["manual_receipt"]["arah"] == "masuk"
    assert MOVEMENT_TYPES["manual_issue"]["arah"] == "keluar"
    assert MOVEMENT_TYPES["roll_correction"]["fisik"] is True
    assert MOVEMENT_TYPES["putaway"]["arah"] == "pindah"   # B-7: pindah rak = putaway, bukan jenis baru
    assert "bin_move" not in MOVEMENT_TYPES


async def test_reservasi_non_fisik():
    from services.movement_catalog import info
    for kode in ("reservation", "release_reservation"):
        i = info(kode)
        assert i["arah"] == "non_fisik" and i["fisik"] is False and i["dikenal"] is True, kode


async def test_jenis_tak_dikenal():
    from services.movement_catalog import arah_dari, info
    assert info("zzz") == {"label": "Mutasi lain (zzz)", "arah": None, "fisik": True, "dikenal": False}
    assert arah_dari({"movement_type": "zzz", "quantity": -2}) == "keluar"
    assert arah_dari({"movement_type": "zzz", "quantity": 3}) == "masuk"
    assert arah_dari({"movement_type": "zzz", "quantity": 0}) == "pindah"
    assert info("manual_receipt")["dikenal"] is True
    for kosong in ("", None):
        assert info(kosong) == {"label": "Mutasi tanpa jenis", "arah": None, "fisik": True, "dikenal": False}


async def test_arah_dari_katalog_dan_jenis_bertanda():
    from services.movement_catalog import arah_dari
    # arah katalog menang atas tanda qty (penulis lama menulis qty tanpa tanda, mis. kirim ke makloon)
    assert arah_dari({"movement_type": "subcon_issue", "quantity": 12}) == "keluar"
    assert arah_dari({"movement_type": "reservation", "quantity": 5}) == "non_fisik"
    # jenis ± : tanda qty, atau `direction` lama bila qty ditulis tanpa tanda
    assert arah_dari({"movement_type": "roll_correction", "quantity": -1.5}) == "keluar"
    assert arah_dari({"movement_type": "roll_correction", "quantity": 0}) == "pindah"
    assert arah_dari({"movement_type": "return_qc_adjust", "quantity": 3, "direction": "out"}) == "keluar"


async def test_status_fisik():
    from services.movement_catalog import status_fisik
    s = status_fisik()
    assert isinstance(s, tuple) and "available" in s
    assert "in_transit_sales" not in s and "delivered" not in s and "subcon" not in s


async def _produk(db, unit: str = "yard") -> str:
    pid = f"prod_adp0_{uuid.uuid4().hex[:6]}"
    await db.products.insert_one({"id": pid, "sku": pid.upper(), "name": f"Kain {pid}", "base_unit": unit,
                                  "grade": "A", "harga_pokok": 0, "status": "active"})
    return pid


async def _gudang(db) -> Dict[str, Any]:
    t = uuid.uuid4().hex[:6]
    bins = {k: f"bin_adp0_{t}_{k}" for k in ("A", "B")}
    wh = {"id": f"wh_adp0_{t}", "code": f"ADP-{t}", "name": f"Gudang Uji ADP {t}", "roles": ["storage"],
          "sharing_mode": "shared", "entity_ids": [], "active": True, "is_active": True,
          "zones": [{"id": f"zone_adp0_{t}", "name": "Zona Z", "code": "Z", "racks": [
              {"id": f"rack_adp0_{t}", "name": "Rak R", "code": "R",
               "bins": [{"id": bid, "code": k, "name": k} for k, bid in bins.items()]}]}]}
    await db.warehouses.insert_one(dict(wh))
    return {"id": wh["id"], "bins": bins}


async def test_record_movement_field_baku(db):
    from services.movement_service import record_movement
    pid = await _produk(db)
    mov = await record_movement(movement_type="manual_receipt", quantity=12.5, unit="yard", product_id=pid,
                                warehouse_id="wh_x", owner_entity_id="ent_ksc", roll_id="roll_adp0_x",
                                source_document="BMM-2612-0001", source_doc_type="manual_receipt",
                                source_doc_id="bmm_1", actor={"id": "usr_1", "name": "Uji"}, tanggal="2026-12-20")
    assert mov["actor_name"] == "Uji" and mov["actor_id"] == "usr_1"
    assert mov["source_doc_id"] == "bmm_1" and mov["adaptasi"] is False and mov["qty_rolls"] == 1
    assert mov["id"].startswith("mov") and mov["timestamp"] and mov["book_date"] == "2026-12-20"
    assert mov["from_bin_code"] == "" and mov["reason"] == ""
    simpan = await db.inventory_movements.find_one({"id": mov["id"]}, {"_id": 0})
    assert simpan == mov
    tanpa_roll = await record_movement(movement_type="reservation", quantity=1, unit="yard", product_id=pid,
                                       warehouse_id="wh_x", owner_entity_id="ent_ksc")
    assert tanpa_roll["qty_rolls"] is None and tanpa_roll["actor_name"] == ""


async def test_record_movement_tanda_qty(db):
    """Penulis baru wajib bertanda: masuk ≥ 0, keluar ≤ 0; pindah/non_fisik/dua arah bebas. Tolak = tanpa tulisan."""
    from services.movement_service import record_movement
    baku = {"unit": "yard", "product_id": "p_tanda", "warehouse_id": "w", "owner_entity_id": "ent_ksc"}
    sebelum = await db.inventory_movements.count_documents({})
    for jenis, qty in (("manual_receipt", -1), ("manual_issue", 2.5), ("outbound_ship", 1)):
        with pytest.raises(ValueError):
            await record_movement(movement_type=jenis, quantity=qty, **baku)
    assert await db.inventory_movements.count_documents({}) == sebelum
    for jenis, qty in (("manual_receipt", 0), ("manual_receipt", 3), ("manual_issue", -2.5), ("manual_issue", 0),
                       ("roll_correction", -1), ("roll_correction", 1), ("putaway", 0), ("reservation", 4),
                       ("subcon_issue", -3)):
        assert (await record_movement(movement_type=jenis, quantity=qty, **baku))["quantity"] == qty, jenis


async def test_record_movement_tolak_jenis_asing(db):
    from services.movement_service import record_movement
    sebelum = await db.inventory_movements.count_documents({})
    with pytest.raises(ValueError):
        await record_movement(movement_type="bin_move", quantity=0, unit="yard", product_id="p",
                              warehouse_id="w", owner_entity_id="ent_ksc")
    assert await db.inventory_movements.count_documents({}) == sebelum


async def test_create_inbound_roll_bawaan_tetap(db):
    """Tanpa parameter baru: jenis mutasi = `acquired_via` (bawaan lama `manual_inbound`), tepat satu mutasi."""
    from services.roll_service import create_inbound_roll
    pid = await _produk(db)
    wh = await _gudang(db)
    roll = await create_inbound_roll(pid, wh["id"], "ent_ksc", 40, lot="LOT ADP0")
    movs = await db.inventory_movements.find({"roll_id": roll["id"]}, {"_id": 0}).to_list(10)
    assert len(movs) == 1
    m = movs[0]
    assert m["movement_type"] == "manual_inbound" and m["quantity"] == 40 and m["qty_rolls"] == 1
    assert m["source_document"] == "" and m["adaptasi"] is False and m["lot"] == roll["lot"]
    roll2 = await create_inbound_roll(pid, wh["id"], "ent_ksc", 10, acquired_via="cycle_count_found", ref_id="cc_1")
    m2 = await db.inventory_movements.find({"roll_id": roll2["id"]}, {"_id": 0}).to_list(10)
    assert [(x["movement_type"], x["source_document"]) for x in m2] == [("cycle_count_found", "cc_1")]
    # roll ber-id tetap: panggilan ulang tidak menulis roll/mutasi kedua
    rid = f"roll_adp0_{uuid.uuid4().hex[:6]}"
    a = await create_inbound_roll(pid, wh["id"], "ent_ksc", 5, roll_id=rid)
    b = await create_inbound_roll(pid, wh["id"], "ent_ksc", 5, roll_id=rid)
    assert a["id"] == b["id"] == rid
    assert [x["id"] for x in await db.inventory_movements.find({"roll_id": rid}).to_list(10)] == [f"mov_{rid}"]


async def test_create_inbound_roll_meta(db):
    from services.roll_service import create_inbound_roll
    pid = await _produk(db)
    wh = await _gudang(db)
    roll = await create_inbound_roll(
        pid, wh["id"], "ent_ksc", 52.5, lot="LOT 7", acquired_via="manual_receipt", ref_id="bmm_1",
        movement_type="manual_receipt",
        movement_meta={"source_doc_id": "bmm_1", "adaptasi": True, "source_document": "BMM-2612-0001",
                       "source_doc_type": "manual_receipt", "actor": {"id": "usr_1", "name": "Uji"},
                       "reason": "barang datang"})
    movs = await db.inventory_movements.find({"roll_id": roll["id"]}, {"_id": 0}).to_list(10)
    assert len(movs) == 1
    m = movs[0]
    assert m["movement_type"] == "manual_receipt" and m["adaptasi"] is True
    assert (m["source_doc_id"], m["source_doc_type"], m["source_document"]) == (
        "bmm_1", "manual_receipt", "BMM-2612-0001")
    assert (m["actor_name"], m["reason"]) == ("Uji", "barang datang")
    assert roll["acquired"]["via"] == "manual_receipt" and roll["acquired"]["ref_id"] == "bmm_1"
    sebelum = await db.inventory_rolls.count_documents({})
    with pytest.raises(ValueError):   # kunci meta asing ditolak sebelum roll lahir
        await create_inbound_roll(pid, wh["id"], "ent_ksc", 1, movement_meta={"by": "x"})
    with pytest.raises(ValueError):   # roll baru tidak bisa lahir lewat mutasi keluar (tanpa roll yatim)
        await create_inbound_roll(pid, wh["id"], "ent_ksc", 1, movement_type="manual_issue")
    assert await db.inventory_rolls.count_documents({}) == sebelum


async def test_place_roll_asal_tujuan(db):
    from services.location_service import putaway_roll
    from services.roll_service import create_inbound_roll
    pid = await _produk(db)
    wh = await _gudang(db)
    roll = await create_inbound_roll(pid, wh["id"], "ent_ksc", 30, lot="LOT ADP0")
    await putaway_roll(roll["id"], wh["bins"]["A"], actor={"id": "usr_1", "name": "Uji"})
    res = await putaway_roll(roll["id"], "B", actor={"id": "usr_1", "name": "Uji"})
    assert res["bin_code"] == "B"
    movs = await db.inventory_movements.find({"roll_id": roll["id"], "movement_type": "putaway"},
                                             {"_id": 0}).sort("timestamp", 1).to_list(10)
    assert len(movs) == 2
    m = movs[-1]
    assert (m["from_bin_code"], m["to_bin_code"]) == ("A", "B")
    assert (m["from_bin_id"], m["to_bin_id"]) == (wh["bins"]["A"], wh["bins"]["B"])
    assert m["source_document"] == f"putaway:{wh['bins']['A']}->{wh['bins']['B']}"   # bentuk lama tetap
    assert m["quantity"] == 0 and m["actor_name"] == "Uji" and m["by"] == "Uji"
    assert (movs[0]["from_bin_code"], movs[0]["source_document"]) == ("", f"putaway:-->{wh['bins']['A']}")


async def test_place_roll_alasan(db):
    from services import placement_rules as pr
    from services.location_service import place_roll
    from services.roll_service import create_inbound_roll
    pid = await _produk(db)
    wh = await _gudang(db)
    roll = await create_inbound_roll(pid, wh["id"], "ent_ksc", 8)
    wdoc = await db.warehouses.find_one({"id": wh["id"]}, {"_id": 0})
    await place_roll(roll, wdoc, pr.resolve_bin(wdoc, "A"), reason="koreksi rak")   # aktor opsional
    m = await db.inventory_movements.find_one({"roll_id": roll["id"], "movement_type": "putaway"}, {"_id": 0})
    assert m["reason"] == "koreksi rak" and m["to_bin_code"] == "A" and m["by"] == "System"


async def test_endpoint_katalog(klien, kepala_admin, peran_tanpa_acuan, peran_manajer_kosong, akun, sesi):
    r = await klien.get("/api/inventory/movement-types", headers=kepala_admin)
    assert r.status_code == 200, r.text
    j = r.json()
    jenis = {t["code"]: t for t in j["types"]}
    assert jenis["manual_receipt"]["label"].strip() and jenis["manual_receipt"]["arah"] == "masuk"
    assert set(jenis["reservation"]) == {"code", "label", "arah", "fisik", "tampil_filter"}
    assert jenis["reservation"]["fisik"] is False and jenis["reservation"]["tampil_filter"] is True
    # jenis data lama / skrip uji: tetap berlabel (baris lama), tidak ditawarkan di penyaring layar
    assert {k for k, t in jenis.items() if not t["tampil_filter"]} == {
        "outbound_dispatch", "cycle_count_adjust", "initial", "poc_seed"}
    assert jenis["poc_seed"]["label"] == "Data Uji POC"
    assert "available" in j["status_fisik"] and "in_transit_sales" not in j["status_fisik"]
    boleh = await sesi(await akun(await peran_tanpa_acuan({"inventory": ["view"]})))
    assert (await klien.get("/api/inventory/movement-types", headers=boleh)).status_code == 200
    kosong = await sesi(await akun(await peran_manajer_kosong()))
    assert (await klien.get("/api/inventory/movement-types", headers=kosong)).status_code == 403


async def test_status_adaptasi(klien, kepala_admin, sesi, akun, peran_tanpa_acuan, peran_manajer_kosong):
    h_kanda = await sesi("admin@kainnusantara.id", entitas="ent_kanda")
    r = await klien.get("/api/inventory/adaptasi/status", headers=h_kanda)
    assert r.status_code == 200, r.text
    j = r.json()
    assert j["aktif"] is False and j["entity_id"] == "ent_kanda"
    assert j["izin"] == {"manual_in": True, "manual_out": True, "correct_roll": True}
    r = await klien.put("/api/config/values", headers=kepala_admin, json={"items": [{
        "key": "inventory.mode_adaptasi", "value": True, "scope_type": "entity", "scope_id": "ent_kanda",
        "reason": "uji mode adaptasi Kanda"}]})
    assert r.status_code == 200, r.text
    j = (await klien.get("/api/inventory/adaptasi/status", headers=h_kanda)).json()
    assert j["aktif"] is True
    assert [t["kode"] for t in j["tujuan_keluar"]] == ["dijual_luar", "sampel", "internal", "rusak", "lainnya"]
    lain = next(t for t in j["tujuan_keluar"] if t["kode"] == "lainnya")
    assert (lain["status_akhir"], lain["keterangan_wajib"]) == ("delivered", True)
    # PT lain tidak ikut menyala
    assert (await klien.get("/api/inventory/adaptasi/status", headers=kepala_admin)).json()["aktif"] is False
    # izin dibaca per pengguna: sales (inventory.view saja) → semua False
    j = (await klien.get("/api/inventory/adaptasi/status", headers=await sesi("sales@kainnusantara.id"))).json()
    assert j["izin"] == {"manual_in": False, "manual_out": False, "correct_roll": False}
    pemasok = await sesi(await akun(await peran_tanpa_acuan({"inventory": ["view", "manual_in"]})))
    r = await klien.get("/api/inventory/adaptasi/status", headers=pemasok)
    assert r.status_code == 200 and r.json()["izin"] == {"manual_in": True, "manual_out": False,
                                                         "correct_roll": False}, r.text
    kosong = await sesi(await akun(await peran_manajer_kosong()))
    assert (await klien.get("/api/inventory/adaptasi/status", headers=kosong)).status_code == 403


async def test_izin_baru_terdaftar():
    from access_modules import ACTION_LABEL
    from permissions_config import DEFAULT_PERMISSIONS
    baru = ("manual_in", "manual_out", "correct_roll")
    for peran in ("admin", "manager", "finance", "warehouse", "warehouse_admin"):   # pemegang inventory.update + admin
        assert set(baru) <= set(DEFAULT_PERMISSIONS[peran]["inventory"]), peran
    for peran, izin in DEFAULT_PERMISSIONS.items():
        if "update" not in (izin.get("inventory") or []) and peran != "admin":
            assert not set(baru) & set(izin.get("inventory") or []), peran
    assert not set(baru) & set(DEFAULT_PERMISSIONS["sales"].get("inventory") or [])
    for a in baru:
        assert ACTION_LABEL[f"inventory.{a}"]


async def test_pengaturan_dan_kontrol_terdaftar():
    import config_registry as reg
    m = reg.require("inventory.mode_adaptasi")
    assert (m["type"], m["default"], m["group"]) == ("bool", False, "stok") and "entity" in m["scopes"]
    assert "Semua PT" in m["help"] and "SETIAP PT" in m["help"]   # nilai lapisan grup = semua PT tanpa jurnal
    t = reg.require("inventory.tujuan_keluar_manual")
    assert t["default"] == [
        {"kode": "dijual_luar", "label": "Dijual di luar sistem", "status_akhir": "delivered", "keterangan_wajib": False},
        {"kode": "sampel", "label": "Sampel ke pelanggan", "status_akhir": "delivered", "keterangan_wajib": False},
        {"kode": "internal", "label": "Pemakaian internal", "status_akhir": "consumed", "keterangan_wajib": False},
        {"kode": "rusak", "label": "Rusak/dibuang", "status_akhir": "consumed", "keterangan_wajib": False},
        {"kode": "lainnya", "label": "Lainnya", "status_akhir": "delivered", "keterangan_wajib": True}]
    k = reg.require("kontrol.barang_keluar_manual.min_orang")
    assert k["default"] == "1"
    from config_catalog_kontrol import AKSI_BY_ID
    assert AKSI_BY_ID["barang_keluar_manual"]["izin"] == (("inventory", "manual_out"),)


async def test_wajib_aktif_403(aplikasi):
    from services import adaptasi_service
    assert await adaptasi_service.mode_aktif("ent_ksc") is False
    assert await adaptasi_service.mode_aktif("") is False
    with pytest.raises(HTTPException) as e:
        await adaptasi_service.wajib_aktif("ent_ksc")
    assert e.value.status_code == 403
    assert e.value.detail == {"code": "MODE_ADAPTASI_MATI", "message": "Mode adaptasi tidak aktif untuk PT ini"}


async def test_tujuan_keluar_gagal_tertutup(aplikasi, monkeypatch):
    """Pengaturan tujuan tak terbaca / rusak → 503, bukan bawaan registri (tujuan yang dihapus tidak muncul lagi)."""
    from services import adaptasi_service, config_resolver
    assert [t["kode"] for t in await adaptasi_service.tujuan_keluar("ent_ksc")][0] == "dijual_luar"

    async def _rusak(*_a, **_k):
        raise RuntimeError("penyimpanan pengaturan rusak")
    monkeypatch.setattr(config_resolver, "value_of", _rusak)
    with pytest.raises(HTTPException) as e:
        await adaptasi_service.tujuan_keluar("ent_ksc")
    assert e.value.status_code == 503 and e.value.detail["code"] == "TUJUAN_KELUAR_TAK_TERBACA"
    assert await adaptasi_service.mode_aktif("ent_ksc") is False   # mode juga gagal tertutup

    async def _bukan_daftar(*_a, **_k):
        return "bukan daftar"
    monkeypatch.setattr(config_resolver, "value_of", _bukan_daftar)
    with pytest.raises(HTTPException) as e:
        await adaptasi_service.tujuan_keluar("ent_ksc")
    assert e.value.status_code == 503


async def test_status_tujuan_tak_terbaca_hanya_bila_mode_aktif(klien, kepala_admin, sesi, monkeypatch):
    """Tinjauan P1c 7 — pengaturan tujuan tak terbaca: PT bermode MATI tetap 200 (`aktif: false`, `tujuan_keluar: []`;
    layar gudang tidak memajang galat ke setiap pemegang `inventory.view`); 503 `TUJUAN_KELUAR_TAK_TERBACA` hanya bila
    mode adaptasi PT itu menyala (gagal tertutup tetap berlaku untuk PT yang memakai Barang Keluar Manual)."""
    from services import adaptasi_service, config_resolver
    asli = config_resolver.value_of
    rusak = {"aktif": False}

    async def _tujuan_rusak(key, *a, **k):
        if rusak["aktif"] and key == adaptasi_service.KUNCI_TUJUAN:
            raise RuntimeError("penyimpanan pengaturan rusak")
        return await asli(key, *a, **k)
    monkeypatch.setattr(config_resolver, "value_of", _tujuan_rusak)

    async def _mode(nilai: bool) -> None:
        r = await klien.put("/api/config/values", headers=kepala_admin, json={"items": [{
            "key": "inventory.mode_adaptasi", "value": nilai, "scope_type": "entity", "scope_id": "ent_kanda",
            "reason": "uji status tujuan tak terbaca"}]})
        assert r.status_code == 200, r.text

    h = await sesi("admin@kainnusantara.id", entitas="ent_kanda")
    await _mode(False)
    rusak["aktif"] = True
    r = await klien.get("/api/inventory/adaptasi/status", headers=h)
    assert r.status_code == 200, r.text
    assert (r.json()["aktif"], r.json()["tujuan_keluar"]) == (False, [])
    rusak["aktif"] = False
    await _mode(True)
    rusak["aktif"] = True
    r = await klien.get("/api/inventory/adaptasi/status", headers=h)
    assert r.status_code == 503, r.text
    assert r.json()["detail"]["code"] == "TUJUAN_KELUAR_TAK_TERBACA"
    rusak["aktif"] = False
    j = (await klien.get("/api/inventory/adaptasi/status", headers=h)).json()
    assert j["aktif"] is True and [t["kode"] for t in j["tujuan_keluar"]][0] == "dijual_luar"


async def test_riwayat_roll_label_katalog(klien, kepala_admin, db):
    """Riwayat roll memakai label katalog; jenis lama tak dikenal (ditulis langsung, bukan lewat penulis baku)
    tampil "Mutasi lain (<kode>)"."""
    from services.movement_catalog import MOVEMENT_TYPES
    from services.roll_service import create_inbound_roll
    pid = await _produk(db)
    wh = await _gudang(db)
    roll = await create_inbound_roll(pid, wh["id"], "ent_ksc", 20)
    await db.inventory_movements.insert_one({"id": "mov_adp0_lama", "movement_type": "zzz_lama", "quantity": -1,
                                             "roll_id": roll["id"], "timestamp": "2099-01-01T00:00:00+00:00"})
    r = await klien.get(f"/api/inventory/rolls/{roll['id']}/journey-timeline", headers=kepala_admin)
    assert r.status_code == 200, r.text
    label = [e["title"] for e in r.json()["events"] if e["kind"] == "movement"]
    assert MOVEMENT_TYPES["manual_inbound"]["label"] in label
    assert "Mutasi lain (zzz_lama)" in label


async def test_m5_mode_adaptasi_hanya_per_pt(klien, kepala_admin):
    """Tinjauan akhir m5 — `inventory.mode_adaptasi` hanya bercakupan PT: nilai "Semua PT" ditolak (tidak tersimpan),
    nilai per PT tetap bisa; teks bantuan tetap memperingatkan."""
    import config_registry as reg
    m = reg.require("inventory.mode_adaptasi")
    assert list(m["scopes"]) == ["entity"] and "SETIAP PT" in m["help"]
    r = await klien.put("/api/config/values", headers=kepala_admin, json={"items": [{
        "key": "inventory.mode_adaptasi", "value": True, "scope_type": "global", "scope_id": "",
        "reason": "uji m5 semua PT"}]})
    assert r.status_code in (400, 422), r.text
    from services import adaptasi_service
    assert await adaptasi_service.mode_aktif("ent_ksc") is False
    r = await klien.put("/api/config/values", headers=kepala_admin, json={"items": [{
        "key": "inventory.mode_adaptasi", "value": False, "scope_type": "entity", "scope_id": "ent_ksc",
        "reason": "uji m5 per PT"}]})
    assert r.status_code == 200, r.text
