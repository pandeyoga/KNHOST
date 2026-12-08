"""DS-T19 — data uji "data seketika" RFID di DB dev, dibuat dan dibersihkan PER ID (spec §13; rencana Task 19).

Semua id/nama memuat penanda `UJI_DS_RFID`. Tidak ada dokumen nyata yang diikat ke lintasan: gudang uji sendiri (situs
Rancamalang, gudang bersama), perangkat gerbang OUT bertanda uji (profil V2 + kunci perangkat), satu roll uji untuk job
cetak, dan — untuk lintasan OUT ber-SJ — SO + SJ + roll bertag uji. Dijalankan di kontainer backend dev (repo = /app):

    python /app/scripts/uji_seketika/rfid_data_uji.py siapkan   --data /app/.work/uji_seketika/rfid_data_uji.json
    python /app/scripts/uji_seketika/rfid_data_uji.py sj        --data ...   # SO/SJ/roll bertag uji (lintasan OUT)
    python /app/scripts/uji_seketika/rfid_data_uji.py bersihkan --data ...   # hapus per id + bukti lintasan perangkat uji
    python /app/scripts/uji_seketika/rfid_data_uji.py jejak     --data ...   # baca-saja: sisa penanda/id uji di semua koleksi

`bersihkan` hanya menghapus: dokumen ber-id tercatat, dan dokumen yang menunjuk perangkat uji / lintasan perangkat uji
(`device_id`, `passage`) / kasus lintasan itu / dokumen uji. `audit_logs` sengaja tidak dihapus (jejak, pola DS-T14).
"""
import argparse
import copy
import json
import os
import re
import secrets
import sys
from datetime import datetime, timezone
from pathlib import Path

from pymongo import MongoClient

sys.path.insert(0, "/app/backend")
from services.rfid_ingest_service import hash_device_key  # noqa: E402
from services.rfid_v2_common import digest  # noqa: E402

TANDA = "UJI_DS_RFID"
PT = "ent_ksc"                       # PT pemilik roll/SJ uji (pelaku A bekerja di PT ini)
SITUS = "site_c54ddeed285c"          # Rancamalang — gudang bersama semua PT
VERSI = "uji-ds-rfid-v1"
FIXTURE = Path("/app/backend/tests/fixtures/u300_contract.json")
DB = MongoClient(os.environ.get("MONGO_URL", "mongodb://mongo:27017"))[os.environ.get("DB_NAME", "test_database")]
# Koleksi bukti lintasan V2 (kunci `passage`) dan koleksi per perangkat (kunci `device_id`).
BUKTI = ("rfid_v2_events", "rfid_v2_summaries", "rfid_v2_edges", "rfid_v2_overflow", "rfid_v2_event_ids",
         "rfid_v2_crossings", "rfid_v2_gate_txn")
PER_PERANGKAT = ("rfid_v2_passages", "rfid_v2_reviews", "rfid_v2_bindings", "rfid_v2_gate_latches", "rfid_v2_health",
                 "rfid_v2_configs", "rfid_v2_claim_corrections")


def sekarang() -> str:
    return datetime.now(timezone.utc).isoformat()


def baca(path: str) -> dict:
    return json.loads(Path(path).read_text(encoding="utf-8"))


def tulis(path: str, data: dict) -> None:
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    Path(path).write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")


def produk() -> str:
    p = DB.products.find_one({"status": "active"}, {"_id": 0, "id": 1}, sort=[("id", 1)])
    if not p:
        raise SystemExit("data acuan tanpa produk aktif")
    return p["id"]


def siapkan(path: str) -> None:
    if Path(path).exists():
        raise SystemExit(f"{path} sudah ada — jalankan `bersihkan` dulu (data uji sebelumnya belum dibersihkan)")
    t = secrets.token_hex(4)
    wh, dev, key = f"wh_{TANDA}_{t}", f"rdev_{TANDA}_{t}_out", f"dk_{TANDA}_{secrets.token_hex(16)}"
    DB.warehouses.insert_one({
        "id": wh, "code": f"UJI-DS-RFID-{t}", "name": f"Uji DS RFID {t} ({TANDA})", "city": "Bandung", "site_id": SITUS,
        "roles": ["storage"], "storage_rules": {"mode": "none", "categories": [], "grades": []},
        "gate_config": {"has_gate": False, "physical_gate": False, "confirm_mode": "handheld", "pairs": []},
        "stock_mode": "roll_tagged", "storage_form": "rack", "sharing_mode": "shared", "entity_ids": [], "zones": [],
        "active": True, "uji_tanda": TANDA, "created_at": sekarang()})
    DB.rfid_devices.insert_one({
        "id": dev, "code": f"UJI-DS-RFID-OUT-{t}", "name": f"Gate {TANDA} keluar", "type": "gate", "direction": "out",
        "warehouse_id": wh, "warehouse_name": f"Uji DS RFID {t} ({TANDA})", "location": TANDA, "enabled": True,
        "status": "offline", "test_device": True, "api_key_hash": hash_device_key(key), "uji_tanda": TANDA,
        "created_at": sekarang(), "created_by": f"Uji DS-T19 ({TANDA})"})
    cfg = copy.deepcopy(json.loads(FIXTURE.read_text())["DeviceConfig"])
    cfg.update(device_id=dev, warehouse_id=wh, site_id=SITUS, config_version=VERSI,
               limits={"max_events": 100, "max_body_bytes": 512000, "max_queue_bytes": 64000000})
    g = cfg["logical_gates"][0]
    g.update(logical_gate_id="G1", warehouse_id=wh, site_id=SITUS, direction="out", antenna_ids=["1", "2", "3"],
             completion_basis="document_session")
    cfg.pop("server_time", None)
    DB.rfid_v2_configs.insert_one({"_id": digest([dev, VERSI]), "config": cfg, "actor_id": TANDA, "at": sekarang(),
                                   "device_id": dev})
    DB.rfid_devices.update_one({"id": dev}, {"$set": {"v2_config_version": VERSI, "protocol": "v2"}})
    roll = f"roll_{TANDA}_{t}_cetak"
    DB.inventory_rolls.insert_one({
        "id": roll, "roll_no": f"UJI-DS-RFID-{t}-C", "product_id": produk(), "warehouse_id": wh, "owner_entity_id": PT,
        "status": "available", "length_remaining": 30.0, "length_initial": 30.0, "unit": "meter", "grade": "A",
        "lot": TANDA, "rfid_tag_id": None, "tracking_mode": "barcode", "bin_id": None, "active_movement": None,
        "reserved_ref": None, "length_reserved": 0, "length_reservations": [], "uji_tanda": TANDA,
        "created_at": sekarang()})
    data = {"tanda": TANDA, "t": t, "pt": PT, "dibuat": sekarang(), "warehouse_id": wh, "site_id": SITUS,
            "device": {"id": dev, "key": key, "gate": "G1", "versi": VERSI, "hw": cfg["hardware_profile_id"],
                       "arah": "out", "antena": ["1", "2", "3"]},
            "roll_cetak": roll, "sj": None, "lain": {}}
    tulis(path, data)
    print(json.dumps({k: v for k, v in data.items() if k != "device"} | {"device": dev}, ensure_ascii=False))


def buat_sj(path: str) -> None:
    data = baca(path)
    if data.get("sj"):
        raise SystemExit("SJ uji sudah ada")
    t, wh = data["t"], data["warehouse_id"]
    so, sj = f"so_{TANDA}_{t}", f"shp_{TANDA}_{t}"
    rolls, tags, epcs = [], [], []
    for i in (1, 2):
        rid, tid, epc = f"roll_{TANDA}_{t}_sj{i}", f"tag_{TANDA}_{t}_sj{i}", f"E2A1{t.upper()}{i:012X}"
        rolls.append(rid), tags.append(tid), epcs.append(epc)
        DB.rfid_tags.insert_one({"id": tid, "epc": epc, "roll_id": rid, "status": "active", "warehouse_id": wh,
                                 "owner_entity_id": PT, "uji_tanda": TANDA, "created_at": sekarang()})
        DB.inventory_rolls.insert_one({
            "id": rid, "roll_no": f"UJI-DS-RFID-{t}-S{i}", "product_id": produk(), "warehouse_id": wh,
            "owner_entity_id": PT, "status": "in_transit_sales", "length_remaining": 30.0, "length_initial": 30.0,
            "unit": "meter", "grade": "A", "lot": TANDA, "rfid_tag_id": tid, "tracking_mode": "rfid", "bin_id": None,
            "active_movement": None, "length_reserved": 0, "length_reservations": [],
            "reserved_ref": {"type": "sales_order", "id": so}, "uji_tanda": TANDA, "created_at": sekarang(),
            "journey": {"stage": "tag_verified", "verified_tag_id": tid, "routing": "store", "updated_at": sekarang()}})
    DB.sales_orders.insert_one({"id": so, "number": f"UJI-DS-RFID-SO-{t}", "order_number": f"UJI-DS-RFID-SO-{t}",
                                "status": "in_progress", "entity_id": PT, "notes": TANDA, "uji_tanda": TANDA,
                                "created_at": sekarang()})
    DB.shipments.insert_one({"id": sj, "shipment_no": f"SJ-UJI-DS-RFID-{t}", "order_id": so, "warehouse_id": wh,
                             "status": "dispatched", "entity_id": PT, "notes": TANDA, "uji_tanda": TANDA,
                             "created_at": sekarang(), "rolls": [{"roll_id": r} for r in rolls]})
    data["sj"] = {"so": so, "sj": sj, "rolls": rolls, "tags": tags, "epcs": epcs}
    tulis(path, data)
    print(json.dumps(data["sj"]))


def _hapus(coll: str, q: dict, catat: dict) -> None:
    n = DB[coll].delete_many(q).deleted_count
    if n:
        catat[coll] = catat.get(coll, 0) + n


def bersihkan(path: str) -> None:
    data = baca(path)
    dev, wh = data["device"]["id"], data["warehouse_id"]
    catat: dict = {}
    pids = [p["_id"] for p in DB.rfid_v2_passages.find({"device_id": dev}, {"_id": 1})]
    kasus = [c["_id"] for c in DB.rfid_v2_reviews.find({"$or": [{"device_id": dev}, {"warehouse_id": wh}]}, {"_id": 1})]
    for c in BUKTI:
        _hapus(c, {"passage": {"$in": pids}}, catat)
    sj = data.get("sj") or {}
    roll_ids = [data["roll_cetak"], *sj.get("rolls", [])]
    _hapus("rfid_v2_crossings", {"roll_id": {"$in": roll_ids}}, catat)
    if sj:
        _hapus("rfid_v2_doc_sessions", {"source_ref.source_id": sj["sj"]}, catat)
        _hapus("rfid_v2_reviews", {"sources.source_id": sj["sj"]}, catat)
    for c in PER_PERANGKAT:
        _hapus(c, {"device_id": dev}, catat)
    _hapus("rfid_v2_reviews", {"_id": {"$in": kasus}}, catat)
    # notifikasi kasus lintasan (`rfid_review:<kasus>:<peran>`) & kesehatan reader (`rfid_health:<perangkat>:…`)
    refs = [re.compile("^rfid_review:" + re.escape(k) + ":") for k in kasus] + [re.compile("^rfid_health:" + re.escape(dev) + ":")]
    for r in refs:
        _hapus("notifications", {"ref": r}, catat)
    jobs = [j["id"] for j in DB.rfid_print_jobs.find({"$or": [{"warehouse_id": wh}, {"items.roll_id": {"$in": roll_ids}}]},
                                                     {"_id": 0, "id": 1})]
    _hapus("rfid_print_jobs", {"id": {"$in": jobs}}, catat)
    _hapus("rfid_tag_events", {"roll_id": {"$in": roll_ids}}, catat)
    _hapus("rfid_tags", {"roll_id": {"$in": roll_ids}}, catat)
    _hapus("inventory_rolls", {"id": {"$in": roll_ids}}, catat)
    if sj:
        _hapus("shipments", {"id": sj["sj"]}, catat)
        _hapus("sales_orders", {"id": sj["so"]}, catat)
    _hapus("rfid_devices", {"id": dev}, catat)
    _hapus("warehouses", {"id": wh}, catat)
    data["dibersihkan"] = {"at": sekarang(), "lintasan": pids, "kasus": kasus, "job_cetak": jobs, "dihapus": catat}
    tulis(path, data)
    Path(path).rename(path + f".selesai-{data['t']}")
    print(json.dumps(data["dibersihkan"], ensure_ascii=False))


def jejak(path: str) -> None:
    """Baca-saja: dokumen yang masih memuat penanda/id uji di SEMUA koleksi (audit_logs dihitung terpisah)."""
    if not Path(path).exists():   # sesudah `bersihkan`: berkas data terbaru yang sudah ditandai selesai
        path = str(max(Path(path).parent.glob(Path(path).name + ".selesai-*"), key=lambda x: x.stat().st_mtime))
    data = baca(path)
    bersih = data.get("dibersihkan") or {}
    cari = [TANDA, data["device"]["id"], *(data.get("lain", {}).get("ids") or []), *(bersih.get("lintasan") or []),
            *(bersih.get("kasus") or []), *(bersih.get("job_cetak") or [])]
    hasil = {}
    for c in sorted(DB.list_collection_names()):
        n = 0
        for d in DB[c].find({}):   # dokumen utuh: rujukan di kolom mana pun ikut tertangkap
            s = json.dumps(d, default=str)
            if any(x and x in s for x in cari):
                n += 1
        if n:
            hasil[c] = n
    print(json.dumps({"cari": cari, "sisa": hasil}, ensure_ascii=False))


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    p.add_argument("aksi", choices=["siapkan", "sj", "bersihkan", "jejak"])
    p.add_argument("--data", default="/app/.work/uji_seketika/rfid_data_uji.json")
    a = p.parse_args()
    {"siapkan": siapkan, "sj": buat_sj, "bersihkan": bersihkan, "jejak": jejak}[a.aksi](a.data)


if __name__ == "__main__":
    main()
