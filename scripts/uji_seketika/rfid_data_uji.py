"""DS-T19 — data uji "data seketika" RFID di DB dev, dibuat dan dibersihkan PER ID (spec §13; rencana Task 19).

Semua id/nama memuat penanda `UJI_DS_RFID`. Tidak ada dokumen nyata yang diikat ke lintasan: gudang uji sendiri (situs
Rancamalang — dicari per nama di `warehouse_sites`, gudang bersama), perangkat gerbang OUT bertanda uji (profil V2 + kunci perangkat), satu roll uji untuk job
cetak, dan — untuk lintasan OUT ber-SJ — SO + SJ + roll bertag uji. Dijalankan di kontainer backend dev (repo = /app):

    python /app/scripts/uji_seketika/rfid_data_uji.py siapkan   --data /app/.work/uji_seketika/rfid_data_uji.json
    python /app/scripts/uji_seketika/rfid_data_uji.py sj        --data ...   # SO/SJ/roll bertag uji (lintasan OUT)
    python /app/scripts/uji_seketika/rfid_data_uji.py bersihkan --data ...   # hapus per id + bukti lintasan perangkat uji
    python /app/scripts/uji_seketika/rfid_data_uji.py jejak     --data ...   # baca-saja: sisa penanda/id uji di semua koleksi

`bersihkan` hanya menghapus: dokumen ber-id tercatat, dan dokumen yang menunjuk perangkat uji / lintasan perangkat uji
(`device_id`, `passage`) / kasus lintasan itu / dokumen uji. `audit_logs` sengaja tidak dihapus (jejak, pola DS-T14).

Uji LAB reader U300 nyata (rencana 2026-12-10 kesiapan U300, Tugas 3; ERP lokal di laptop, DB dev):

    D=/app/.work/lab_u300/data.json         # berisi device key — JANGAN di-commit (.work/ diabaikan git)
    python /app/scripts/uji_seketika/rfid_data_uji.py siapkan    --data $D
    python /app/scripts/uji_seketika/rfid_data_uji.py sj         --data $D --epc <24 hex tag 1> --epc <24 hex tag 2>
    python /app/scripts/uji_seketika/rfid_data_uji.py profil-lab --data $D [--antena 1[,2]] [--daya 15[,15]]
        [--batas-daya <dBm>] [--region 63] [--grup 1] [--review-rf true|false] [--rssi-kuat -65]
        [--layanan-bawaan block|block_after_init|warn] [--cek-antena block|warn --alasan-cek-antena "..."]
        [--tag-focus true|false] [--fast-id true|false] [--oleh <email>] [--alasan "..."]
        # RFID-D M-7: aturan radio pemilik = layar ERP — region di luar tabel SDK ditolak; > 16 dBm, region selain 63,
        # warn, photo-eye/sensor/batas berubah = --alasan ≥ 10 huruf (tercatat audit & riwayat versi)
    python /app/scripts/uji_seketika/rfid_data_uji.py reset      --data $D [--alasan "..."] [--oleh <email>]  # antar-ulangan
    python /app/scripts/uji_seketika/rfid_data_uji.py bersihkan  --data $D [--paksa]
    python /app/scripts/uji_seketika/rfid_data_uji.py jejak      --data $D

* `sj --epc`: roll SJ uji memakai EPC tag NYATA (satu roll per `--epc`, 96-bit = 24 hex). EPC yang PERNAH terbit (status
  apa pun) ditolak — EPC tidak pernah dipakai ulang (`rfid_service.encode_tag`); sisa uji C5 (`UJI_HH`) dibersihkan dulu
  dengan `seed_cekmuat_uji.py clean`. `bersihkan` menghapus tag uji per roll sehingga EPC nyata bebas lagi.
* `profil-lab`: menerbitkan profil V2 TERKOMISI lewat fungsi layanan yang sama dengan API unggah profil
  (`rfid_v2_service.publish_config`: skema, identitas, parameter lintasan, validasi agent `kn-u300-v1`, versi immutable).
  `site_id`, `hardware_profile_id`, `logical_gate_id` tetap per berkas data (agent mengunci identitas antarversi);
  `config_version` baru tiap terbit. Antena = port yang BENAR-BENAR terpasang antena; daya/region = titik awal
  (K-RFID-03/05 terbuka); daya per port ≤ batas daya konduksi agent (bawaan 16 dBm, RL-02) — di atasnya hanya dengan
  `--batas-daya <dBm>` (diisi ke `radio.max_conducted_dbm`, sesuai gain antena terukur). Tanpa photo-eye/lampu
  (cadangan RF); `--grup 1` agar 1–2 tag membuka lintasan; `--review-rf
  false` hanya untuk menguji jalur HIJAU di lab (hijau tanpa photo-eye = parameter lab, bukan bukti lapangan).
  Terbitkan profil-lab SEBELUM U300 diprovision ke perangkat ini (profil awal `siapkan` sengaja belum terkomisi).
  Pilihan yang bergantung perangkat (review akhir I-2/M-10), semuanya tercatat di audit `rfid_v2_config_published`:
  `--rssi-kuat` = `rssi_default_strong_dbm` (bulat −120…0, bawaan −65; baca rentang RSSI uji meja butir 2 dulu);
  `--layanan-bawaan` = `agent_tuning.builtin_service.action` (bawaan block; block_after_init hanya bila uji meja butir 9
  membuktikan init() menutup port layanan bawaan); `--cek-antena` = `agent_tuning.antenna_connect_check` (bawaan
  block; warn = keputusan sadar bila butir 1 membuktikan status sambungan SDK tidak andal, WAJIB `--alasan-cek-antena`
  ≥ 10 huruf); `--tag-focus`/`--fast-id` = `radio.tag_focus`/`radio.fast_id` — bawaan TIDAK disentuh (null, dilewati
  RadioSetup agent); isi hanya bila butir 4 membuktikan baca-balik 0/1.
  Keluaran `siapkan`/`profil-lab` menyebut path berkas data di kontainer DAN di laptop (bind mount `.:/app`
  docker-compose.dev.yml: `/app/...` = `<root repo>/...`), tanpa mencetak device key.
* Satu identitas perangkat per sesi lab: `siapkan` menolak bila berkas data sudah ada, dan sesudah `bersihkan` MEMAKAI
  ULANG identitas lab terdahulu (perangkat, gudang, situs, device key, gate) dari `<data>.selesai-*` yang pernah
  `profil-lab` — agent mengunci device/site/gudang antarversi, jadi U300 yang sudah diprovision tidak terkunci.
  Identitas yang dipakai ulang dibuat TANPA profil awal (agent menunggu `CONFIG_REQUIRED`, tidak terkunci) sampai
  `profil-lab` diterbitkan. `bersihkan` = akhir sesi: tunggu antrean U300 terkirim semua dulu (bukti lintasan lama dihapus).
  `bersihkan` MENOLAK bila telemetry terakhir perangkat lab melaporkan antrean > 0 (`pending_event_count`/`pending_bytes`;
  profil terhapus saat antrean belum habis = agent buntu di 409 CONFIG_REQUIRED); `--paksa` hanya bila layar U300 sudah
  menunjukkan antrean 0 tetapi telemetry belum terbarui.
  `--identitas-baru` membuat identitas baru (U300 lama wajib dihapus data aplikasinya lalu diprovision ulang).
* `reset`: lepas klaim lintasan roll uji SJ ini + akui (buka) kunci gate perangkat uji — fungsi layanan yang sama dengan
  `POST /api/rfid/v2/ops/crossings/release` dan `…/gate-latch/acknowledge`, beralasan, tercatat `audit_logs`. Keputusan
  lintasan & bukti lama tidak diubah; kasus antrean periksa tetap ada (dihapus `bersihkan`). `--oleh <email>` (juga untuk
  `profil-lab`) mencatat pengguna aktif itu sebagai pelaku di audit; bawaan = label skrip.
* Roll uji (`siapkan`, `sj`) memakai produk kain reguler aktif pertama menurut id: satuan meter/yard, bukan jenis BS kiloan,
  bukan greige/benang/sisa, bukan grade BS (`PRODUK_REGULER`); satuan roll = satuan produk.
"""
import argparse
import asyncio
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
from services.rfid_v2_core import DEFAULT_MAX_CONDUCTED_DBM  # noqa: E402
# nilai yang diterima validator ERP = Config.BUILTIN_ACTIONS / AntennaGuard.mode agent (review akhir I-2)
from services.rfid_v2_core import _ANTENNA_CHECK as CEK_ANTENA, _BUILTIN_ACTIONS as LAYANAN_BAWAAN  # noqa: E402
from services.rfid_v2_common import digest  # noqa: E402
from services.epc import canonical_epc  # noqa: E402

TANDA = "UJI_DS_RFID"
PT = "ent_ksc"                       # PT pemilik roll/SJ uji (pelaku A bekerja di PT ini)
SITUS_NAMA = "Rancamalang"           # situs gudang bersama semua PT — dicari per NAMA (K2: id situs acak tiap seed)
VERSI = "uji-ds-rfid-v1"
FIXTURE = Path("/app/backend/tests/fixtures/u300_contract.json")
DB = MongoClient(os.environ.get("MONGO_URL", "mongodb://mongo:27017"))[os.environ.get("DB_NAME", "test_database")]
# Koleksi bukti lintasan V2 (kunci `passage`) dan koleksi per perangkat (kunci `device_id`).
BUKTI = ("rfid_v2_events", "rfid_v2_summaries", "rfid_v2_edges", "rfid_v2_overflow", "rfid_v2_event_ids",
         "rfid_v2_crossings", "rfid_v2_gate_txn")
PER_PERANGKAT = ("rfid_v2_passages", "rfid_v2_reviews", "rfid_v2_bindings", "rfid_v2_gate_latches", "rfid_v2_health",
                 "rfid_v2_configs", "rfid_v2_claim_corrections")
PELAKU = {"id": f"skrip_{TANDA}", "name": f"Skrip uji lab U300 ({TANDA})"}
ALASAN_RESET = f"uji lab U300: ulang lintasan tag uji yang sama ({TANDA})"
HW_LAB = "kn-u300-lab"               # hardware_profile_id profil lab (tetap; agent mengunci identitas antarversi)
RSSI_KUAT = -65                      # rssi_default_strong_dbm bawaan (= rfid_v2_params.DEFAULTS, Config agent)


def sekarang() -> str:
    return datetime.now(timezone.utc).isoformat()


def lokasi_data(path: str) -> str:
    """Path berkas data di kontainer DAN di laptop (review akhir I-3). Bind mount docker-compose.dev.yml `.:/app`:
    `/app/<x>` di kontainer = `<root repo>/<x>` di laptop. Isi berkas (device key) TIDAK dicetak."""
    p = Path(os.path.abspath(path))
    try:
        rel = p.relative_to("/app")
    except ValueError:
        return (f"kontainer {p} · laptop: di luar bind mount /app — ambil dengan "
                f"`docker compose -f docker-compose.dev.yml cp backend:{p} .`")
    win = "\\".join(rel.parts)
    return f"kontainer {p} · laptop <root repo>\\{win} (Git Bash: <root repo>/{rel.as_posix()})"


def baca(path: str) -> dict:
    return json.loads(Path(path).read_text(encoding="utf-8"))


def tulis(path: str, data: dict) -> None:
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    Path(path).write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")


def situs() -> str:
    """K2 (audit U300 18 Des): id situs Rancamalang dicari per nama di `warehouse_sites` — id situs dibuat acak tiap
    seed (`warehouse_profile_service.seed_blueprint`), jadi id tertanam basi sesudah `dev_restore_demo.sh` dan gudang uji
    hilang dari tampilan bersaring lokasi kerja Rancamalang."""
    s = DB.warehouse_sites.find_one({"name": {"$regex": f"^{re.escape(SITUS_NAMA)}$", "$options": "i"}},
                                    {"_id": 0, "id": 1}, sort=[("id", 1)])
    if not s or not s.get("id"):
        raise SystemExit(f"situs '{SITUS_NAMA}' tidak ada di warehouse_sites — pulihkan data acuan dulu "
                         "(dari host: bash scripts/dev_restore_demo.sh); skrip tidak membuat situs sendiri")
    return s["id"]


# K4 (audit U300 18 Des): roll uji = kain reguler bersatuan panjang — bukan jenis BS kiloan (kg, `bs_kiloan`), bukan
# greige/benang/sisa (`stage`), bukan grade BS. Produk lama tanpa `stage`/`grade` tetap boleh (kain jadi lama).
PRODUK_REGULER = {"status": "active", "bs_kiloan": {"$ne": True}, "base_unit": {"$in": ["meter", "yard"]},
                  "stage": {"$nin": ["grey", "yarn", "remnant", "byproduct"]}, "grade": {"$nin": ["BS", "bs"]}}


def produk() -> tuple:
    """(id produk, satuan roll) — produk kain reguler aktif pertama menurut id (K4)."""
    p = DB.products.find_one(PRODUK_REGULER, {"_id": 0, "id": 1, "base_unit": 1}, sort=[("id", 1)])
    if not p:
        raise SystemExit("data acuan tanpa produk kain reguler aktif (satuan meter/yard, bukan BS kiloan/greige)")
    return p["id"], p["base_unit"]


def _identitas_lab_lama(path: str):
    """Berkas data terdahulu (sudah `bersihkan`) yang pernah `profil-lab` = identitas yang mungkin sudah diprovision U300."""
    for f in sorted(Path(path).parent.glob(Path(path).name + ".selesai-*"), key=lambda x: x.stat().st_mtime, reverse=True):
        lama = baca(str(f))
        if lama.get("lab"):
            return f, lama
    return None, None


def siapkan(path: str, identitas_baru: bool = False) -> None:
    if Path(path).exists():
        ada = (baca(path).get("device") or {}).get("id")
        raise SystemExit(f"{path} sudah berisi identitas perangkat uji {ada} — `siapkan` tidak membuat identitas kedua "
                         "(U300 yang sudah diprovision ke identitas itu akan terkunci). Ulang lintasan: `reset`; mulai "
                         "ulang data: `bersihkan` dulu (identitas lab dipakai lagi oleh `siapkan` berikutnya).")
    sumber, lama = _identitas_lab_lama(path)
    pakai_ulang = bool(lama) and not identitas_baru
    if pakai_ulang:
        t, key = lama["t"], lama["device"]["key"]
    else:
        t, key = secrets.token_hex(4), f"dk_{TANDA}_{secrets.token_hex(16)}"
    wh, dev = f"wh_{TANDA}_{t}", f"rdev_{TANDA}_{t}_out"
    if DB.rfid_devices.find_one({"id": dev}, {"_id": 1}) or DB.warehouses.find_one({"id": wh}, {"_id": 1}):
        raise SystemExit(f"identitas {dev} / {wh} masih ada di DB — jalankan `bersihkan` untuk berkas data {sumber} dulu")
    site = situs()
    roll, (prod, satuan) = f"roll_{TANDA}_{t}_cetak", produk()
    data = {"tanda": TANDA, "t": t, "pt": PT, "dibuat": sekarang(), "warehouse_id": wh, "site_id": site,
            "device": {"id": dev, "key": key, "gate": "G1", "versi": VERSI, "hw": None, "arah": "out",
                       "antena": ["1", "2", "3"]},
            "roll_cetak": roll, "sj": None, "lain": {}}
    if pakai_ulang:
        data["lab"] = {**{k: lama["lab"][k] for k in ("site_id", "hardware_profile_id", "logical_gate_id")},
                       "versi": [], "dipakai_ulang_dari": sumber.name}
    tulis(path, data)   # catat id DULU: kegagalan di tengah tetap bisa dibersihkan per id oleh `bersihkan`
    DB.warehouses.insert_one({
        "id": wh, "code": f"UJI-DS-RFID-{t}", "name": f"Uji DS RFID {t} ({TANDA})", "city": "Bandung", "site_id": site,
        "roles": ["storage"], "storage_rules": {"mode": "none", "categories": [], "grades": []},
        "gate_config": {"has_gate": False, "physical_gate": False, "confirm_mode": "handheld", "pairs": []},
        "stock_mode": "roll_tagged", "storage_form": "rack", "sharing_mode": "shared", "entity_ids": [], "zones": [],
        "active": True, "uji_tanda": TANDA, "created_at": sekarang()})
    DB.rfid_devices.insert_one({
        "id": dev, "code": f"UJI-DS-RFID-OUT-{t}", "name": f"Gate {TANDA} keluar", "type": "gate", "direction": "out",
        "warehouse_id": wh, "warehouse_name": f"Uji DS RFID {t} ({TANDA})", "location": TANDA, "enabled": True,
        "status": "offline", "test_device": True, "api_key_hash": hash_device_key(key), "uji_tanda": TANDA,
        "created_at": sekarang(), "created_by": f"Uji DS-T19 ({TANDA})"})
    if not pakai_ulang:
        _profil_awal(dev, wh, data)
    else:
        # identitas lab dipakai ulang: TANPA profil awal (belum terkomisi = U300 yang sudah diprovision terkunci);
        # agent menerima 409 CONFIG_REQUIRED (polling, bukan kunci) sampai `profil-lab` diterbitkan.
        data["device"].update(versi=None, hw=data["lab"]["hardware_profile_id"],
                              antena=(lama["lab"].get("versi") or [{}])[-1].get("antena") or ["1"])
    DB.inventory_rolls.insert_one({
        "id": roll, "roll_no": f"UJI-DS-RFID-{t}-C", "product_id": prod, "warehouse_id": wh, "owner_entity_id": PT,
        "status": "available", "length_remaining": 30.0, "length_initial": 30.0, "unit": satuan, "grade": "A",
        "lot": TANDA, "rfid_tag_id": None, "tracking_mode": "barcode", "bin_id": None, "active_movement": None,
        "reserved_ref": None, "length_reserved": 0, "length_reservations": [], "uji_tanda": TANDA,
        "created_at": sekarang()})
    tulis(path, data)
    print(json.dumps({k: v for k, v in data.items() if k != "device"} | {"device": dev}, ensure_ascii=False))
    bagian = Path(os.path.abspath(path)).parts
    if ".work" in bagian:
        git = "; .work/ diabaikan git"
    elif bagian[:2] == ("/", "app"):
        git = "; PERINGATAN: di dalam repo tetapi di luar .work/ — bisa ikut ter-commit, pakai --data /app/.work/..."
    else:
        git = ""
    print(f"Berkas data (berisi device key — rahasia, jangan di-commit{git}): {lokasi_data(path)}")
    if pakai_ulang:
        print(f"Identitas perangkat lab DIPAKAI ULANG dari {sumber.name} (perangkat, gudang, situs, device key, gate sama): "
              "U300 yang sudah diprovision tidak perlu provision ulang. Perangkat belum berprofil (agent menunggu, tidak "
              "terkunci) — jalankan `profil-lab` sekarang.")
        if data["lab"]["site_id"] != site:
            print(f"Catatan: profil tetap memakai situs identitas lab lama {data['lab']['site_id']} (agent mengunci "
                  f"identitas antarversi); gudang uji ditempatkan di situs {SITUS_NAMA} sekarang ({site}).")
    elif lama:
        print(f"Identitas BARU (lab terdahulu: {sumber.name}): U300 yang pernah diprovision ke identitas lama akan "
              "contract_block — hapus data aplikasi U300 lalu provision ulang dengan key baru.")


def _profil_awal(dev: str, wh: str, data: dict) -> None:
    """Profil awal DS-T19 (simulator/uji kering, gate G1, 3 antena) disisipkan langsung dari fixture kontrak."""
    cfg = copy.deepcopy(json.loads(FIXTURE.read_text())["DeviceConfig"])
    cfg.update(device_id=dev, warehouse_id=wh, site_id=data["site_id"], config_version=VERSI,
               limits={"max_events": 100, "max_body_bytes": 512000, "max_queue_bytes": 64000000})
    g = cfg["logical_gates"][0]
    g.update(logical_gate_id="G1", warehouse_id=wh, site_id=data["site_id"], direction="out", antenna_ids=["1", "2", "3"],
             completion_basis="document_session")
    cfg.pop("server_time", None)
    # Profil awal DS-T19 (jalur simulator/uji kering) sengaja BELUM terkomisi: U300 nyata yang terlanjur diprovision ke
    # perangkat ini berhenti di `contract_block` alih-alih memancar di 3 port. Untuk U300 nyata → `profil-lab`.
    cfg["hardware_profile"]["parameters"]["commissioned"] = False
    DB.rfid_v2_configs.insert_one({"_id": digest([dev, VERSI]), "config": cfg, "actor_id": TANDA, "at": sekarang(),
                                   "device_id": dev})
    DB.rfid_devices.update_one({"id": dev}, {"$set": {"v2_config_version": VERSI, "protocol": "v2"}})
    data["device"]["hw"] = cfg["hardware_profile_id"]


def epc_nyata(raw_epcs: list) -> list:
    """EPC tag nyata dari argumen: 24 hex (96-bit), unik, BELUM PERNAH terbit (status apa pun — EPC tidak dipakai ulang)."""
    epcs = []
    for raw in raw_epcs:
        try:
            epc = canonical_epc(raw)
        except ValueError as exc:
            raise SystemExit(f"--epc {raw!r}: {exc} Tag 128-bit/lainnya tidak didukung gate (karantina INVALID_EPC).")
        if epc in epcs:
            raise SystemExit(f"--epc {epc} disebut dua kali")
        epcs.append(epc)
    if not 1 <= len(epcs) <= 10:
        raise SystemExit("--epc wajib 1–10 tag")
    for epc in epcs:
        prev = DB.rfid_tags.find_one({"epc": {"$regex": f"^{epc}$", "$options": "i"}},
                                     {"_id": 0, "id": 1, "status": 1, "roll_id": 1, "roll_no": 1})
        if not prev:
            continue
        ident = str(prev.get("id") or "")
        if "UJI_HH" in ident:
            saran = ("sisa data uji cek muat C5 — jalankan dulu (di kontainer backend): "
                     "python /app/scripts/uji_seketika/seed_cekmuat_uji.py clean")
        elif TANDA in ident:
            saran = f"sisa data uji {TANDA} lain — jalankan `bersihkan` dengan berkas data uji itu"
        else:
            saran = "tag ini milik data lain (bukan data uji) — pakai tag lain; data itu tidak disentuh skrip ini"
        raise SystemExit(f"EPC {epc} sudah pernah terbit (tag {ident or '?'}, status {prev.get('status')}, roll "
                         f"{prev.get('roll_no') or prev.get('roll_id')}) — EPC tidak boleh dipakai ulang. {saran}.")
    return epcs


def buat_sj(path: str, raw_epcs: list = None) -> None:
    data = baca(path)
    if data.get("sj"):
        raise SystemExit("SJ uji sudah ada (atau pembuatannya terputus) — `reset` untuk mengulang lintasan, `bersihkan` "
                         "untuk mulai ulang")
    t, wh = data["t"], data["warehouse_id"]
    nyata = epc_nyata(raw_epcs) if raw_epcs else None
    prod, satuan = produk()
    so, sj = f"so_{TANDA}_{t}", f"shp_{TANDA}_{t}"
    n = len(nyata) if nyata else 2
    rolls = [f"roll_{TANDA}_{t}_sj{i}" for i in range(1, n + 1)]
    tags = [f"tag_{TANDA}_{t}_sj{i}" for i in range(1, n + 1)]
    epcs = nyata or [f"E2A1{t.upper()}{i:012X}" for i in range(1, n + 1)]
    # catat id DULU (review T3 M4): kegagalan di tengah tidak meninggalkan tag ber-EPC nyata yang tak tercatat
    data["sj"] = {"so": so, "sj": sj, "rolls": rolls, "tags": tags, "epcs": epcs, "epc_nyata": bool(nyata),
                  "lengkap": False}
    tulis(path, data)
    for i, (rid, tid, epc) in enumerate(zip(rolls, tags, epcs), start=1):
        DB.rfid_tags.insert_one({"id": tid, "epc": epc, "roll_id": rid, "status": "active", "warehouse_id": wh,
                                 "owner_entity_id": PT, "uji_tanda": TANDA, "epc_nyata": bool(nyata),
                                 "created_at": sekarang()})
        DB.inventory_rolls.insert_one({
            "id": rid, "roll_no": f"UJI-DS-RFID-{t}-S{i}", "product_id": prod, "warehouse_id": wh,
            "owner_entity_id": PT, "status": "in_transit_sales", "length_remaining": 30.0, "length_initial": 30.0,
            "unit": satuan, "grade": "A", "lot": TANDA, "rfid_tag_id": tid, "tracking_mode": "rfid", "bin_id": None,
            "active_movement": None, "length_reserved": 0, "length_reservations": [],
            "reserved_ref": {"type": "sales_order", "id": so}, "uji_tanda": TANDA, "created_at": sekarang(),
            "journey": {"stage": "tag_verified", "verified_tag_id": tid, "routing": "store", "updated_at": sekarang()}})
    DB.sales_orders.insert_one({"id": so, "number": f"UJI-DS-RFID-SO-{t}", "order_number": f"UJI-DS-RFID-SO-{t}",
                                "status": "in_progress", "entity_id": PT, "notes": TANDA, "uji_tanda": TANDA,
                                "created_at": sekarang()})
    DB.shipments.insert_one({"id": sj, "shipment_no": f"SJ-UJI-DS-RFID-{t}", "order_id": so, "warehouse_id": wh,
                             "status": "dispatched", "entity_id": PT, "notes": TANDA, "uji_tanda": TANDA,
                             "created_at": sekarang(), "rolls": [{"roll_id": r} for r in rolls]})
    data["sj"]["lengkap"] = True
    tulis(path, data)
    print(json.dumps(data["sj"]))


def _daftar(teks: str, label: str) -> list:
    out = [x.strip() for x in str(teks).split(",") if x.strip()]
    if not out:
        raise SystemExit(f"{label} kosong")
    return out


def profil_lab_cfg(data: dict, versi: str, antena: list, daya: dict, region: int, grup: int, review: bool,
                   batas: int = None, layanan: str = "block", cek_antena: str = "block", tag_focus: bool = None,
                   fast_id: bool = None, rssi_kuat: int = RSSI_KUAT) -> dict:
    """Profil lab terkomisi (Lampiran A review sisi ERP 10 Des): cadangan RF tanpa photo-eye, tanpa lampu.

    `tag_focus`/`fast_id` None = JSON null = tidak disentuh (`RadioSetup.apply` agent melewati kunci null) — getter SDK
    mengembalikan int native mentah yang belum terbukti 0/1 (uji meja butir 4; review akhir I-2)."""
    lab, wh = data["lab"], data["warehouse_id"]
    posisi = {a: ("atas" if i == 0 else "lainnya") for i, a in enumerate(antena)}
    return {
        "schema_version": 2, "device_id": data["device"]["id"], "device_type": "fixed_reader",
        "site_id": lab["site_id"], "warehouse_id": wh, "enabled": True, "config_version": versi,
        "server_time": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "hardware_profile_id": lab["hardware_profile_id"],
        "hardware_profile": {
            "model_label": "Chainway U300", "firmware_version": "lab (belum diukur, K-RFID-03)", "sdk_name": "DeviceAPI",
            "sdk_version": "20251103", "profile_revision": "1", "capabilities": [],
            "parameters": {
                "agent_profile": "kn-u300-v1", "commissioned": True, "antenna_positions": posisi,
                "radio": {"apply": True, "region_code": region, "antenna_power_dbm": daya,
                          **({"max_conducted_dbm": batas} if batas is not None else {}),
                          "gen2": {"query_session": 0, "query_target": 0}, "tag_focus": tag_focus,
                          "fast_id": fast_id, "rf_link": None, "filter": None},
                "agent_tuning": {"gpi_poll_ms": 20, "min_clear_ms": 200, "between_timeout_ms": 5000,
                                 "sensor_stuck_ms": 12000, "sensor_recovery_sequences": 2, "b_before_a_limit": 1,
                                 "ring_buffer_ms": 10000, "read_queue_capacity": 20000, "background_min_reads": 3,
                                 "background_min_span_ms": 2000, "background_jump_db": 10, "background_warmup_ms": 5000,
                                 "checkpoint_ms": 1000, "upload_budget_ms": 3000, "antenna_index_base": 1,
                                 "yellow_hold_ms": 5000, "buzzer_ms": 3000, "antenna_connect_check": cek_antena,
                                 "builtin_service": {"ports": [9160, 9260], "action": layanan}},
                "lab_uji": TANDA}},
        "limits": {"max_events": 100, "max_body_bytes": 512000, "max_queue_bytes": 64000000},
        "policies": {"telemetry_interval_seconds": 30, "retry_initial_seconds": 2, "retry_max_seconds": 60,
                     "capture_offline_allowed": True, "gate_decision_validity_seconds": 5,
                     "passage_idle_close_milliseconds": 3000, "printer_lease_seconds": 60,
                     "printer_max_started_items": 1, "queue_full_action": "stop_capture_and_alarm"},
        "logical_gates": [{
            "logical_gate_id": lab["logical_gate_id"], "direction": data["device"]["arah"], "antenna_ids": antena,
            "sensor_bindings": {}, "site_id": lab["site_id"], "warehouse_id": wh, "completion_basis": "document_session",
            "enabled": True, "indicators": {"enabled": False},
            "passage_parameters": {
                "calibration_status": "initial", "pre_buffer_ms": 3000, "tail_ms": 1500, "min_block_ms": 50,
                "entry_timeout_ms": 10000, "max_passage_ms": 30000, "stable_interval_ms": 3000, "bucket_ms": 250,
                "rf_fallback_group_size": grup, "rf_fallback_window_ms": 1500, "rssi_strong_dbm": {},
                "rssi_default_strong_dbm": rssi_kuat, "background_retention_s": 86400, "auto_match": True,
                "manual_binding_ttl_s": 14400, "rf_fallback_review": review}}],
    }


def pelaku(email: str) -> dict:
    """`--oleh <email>`: pengguna aktif sebagai pelaku audit (bukan sekadar label skrip); kosong = label skrip."""
    if not email:
        return dict(PELAKU)
    u = DB.users.find_one({"email": {"$regex": f"^{re.escape(email.strip())}$", "$options": "i"}, "status": "active"},
                          {"_id": 0, "id": 1, "name": 1, "role": 1, "email": 1})
    if not u:
        raise SystemExit(f"--oleh {email}: pengguna aktif dengan email itu tidak ada")
    return {"id": u["id"], "name": f"{u.get('name') or u['email']} (lewat skrip uji lab U300)", "role": u.get("role"),
            "email": u["email"]}


def _jadikan_pelaku(oleh: dict) -> None:
    """Pelaku untuk `audit()` (actor_id/peran), sama dengan yang diisi `current_user` pada request API."""
    if oleh["id"] != PELAKU["id"]:
        from request_context import set_actor
        set_actor({"id": oleh["id"], "role": oleh.get("role"), "name": oleh["name"]})


def pilih_alasan(rev: dict, alasan: str = None, alasan_cek: str = None) -> str:
    """Review ulang N-7 — `--alasan-cek-antena` hanya menjelaskan `ANTENNA_CHECK_WARN`. Peringatan lain (daya > 16 dBm,
    region, photo-eye/sensor, batas daya, apply, …) wajib `--alasan` sendiri, supaya audit mencatat alasan yang benar."""
    umum = (alasan or "").strip()
    lain = [w.get("code") for w in rev.get("warnings") or [] if w.get("code") != "ANTENNA_CHECK_WARN"]
    if lain and not umum:
        raise SystemExit("profil ditolak ERP (400): REASON_REQUIRED — --alasan \"...\" wajib (≥ 10 huruf, tercatat audit) "
                         "untuk peringatan: " + ", ".join(lain)
                         + " — --alasan-cek-antena hanya menjelaskan cek sambungan antena.")
    return umum or (alasan_cek or "").strip()


def alasan_terbit(rev: dict, alasan: str = None, alasan_cek: str = None) -> str:
    """Review N2-7 — pelanggaran aturan radio (region di luar tabel SDK, dBm > 30) dilaporkan LEBIH DULU lewat
    `require_reason` (400 kode aslinya); pemilihan alasan (`pilih_alasan`, bisa SystemExit REASON_REQUIRED) hanya bila
    profil bebas galat."""
    from services import rfid_v2_radio as radio
    return radio.require_reason(rev, pilih_alasan(rev, alasan, alasan_cek) if not rev.get("errors") else alasan)


async def _terbit(dev_id: str, cfg: dict, catatan: dict, oleh: dict, alasan: str = None, alasan_cek: str = None) -> dict:
    """Terbit lewat aturan yang sama dengan layar ERP (RFID-D M-7, review A–D): pemeriksaan profil, aturan radio pemilik
    (`rfid_v2_radio.review` terhadap versi aktif: region di luar tabel SDK DITOLAK; > 16 dBm, region selain 63, `warn`,
    photo-eye/sensor/batas berubah = `--alasan` ≥ 10 huruf), versi dasar (`expect_version`), riwayat bersumber."""
    from fastapi import HTTPException
    from db import db
    from dependencies import audit
    from services import rfid_v2_radio as radio
    from services import rfid_v2_service as svc
    dev = await db.rfid_devices.find_one({"id": dev_id}, {"_id": 0, "api_key_hash": 0, "api_key": 0})
    if not dev:
        raise SystemExit(f"perangkat {dev_id} tidak ada — jalankan `siapkan` dulu")
    try:
        svc.check_config(dev, cfg)
        lama = await radio.stored_config(dev, dev.get("v2_config_version"))
        rev = radio.review(cfg, lama)
        alasan = alasan_terbit(rev, alasan, alasan_cek)
        res = await svc.publish_config(dev, cfg, oleh, meta={"actor_name": oleh.get("name"), "reason": alasan or None,
                                                             "source": "profil_lab",
                                                             "based_on": dev.get("v2_config_version")},
                                       expect_version=dev.get("v2_config_version"))
    except HTTPException as exc:
        raise SystemExit(f"profil ditolak ERP ({exc.status_code}): {json.dumps(exc.detail, ensure_ascii=False)}")
    _jadikan_pelaku(oleh)
    await audit(oleh["name"], "rfid_v2_config_published", "rfid_device", dev_id,
                {"config_version": cfg["config_version"], **catatan, "warnings": [w["code"] for w in rev["warnings"]],
                 "eirp": rev["ports"]},
                reason=f"profil lab U300 ({TANDA})" + (f": {alasan}" if alasan else ""))
    return res


def profil_lab(path: str, a) -> None:
    data = baca(path)
    antena = _daftar(a.antena, "--antena")
    if len(set(antena)) != len(antena):
        raise SystemExit("--antena berisi port kembar")
    try:
        dayas = [int(x) for x in _daftar(a.daya, "--daya")]
    except ValueError:
        raise SystemExit("--daya wajib bilangan bulat dBm (satu nilai untuk semua port, atau satu per port)")
    if len(dayas) == 1:
        dayas = dayas * len(antena)
    if len(dayas) != len(antena):
        raise SystemExit("--daya: satu nilai untuk semua port, atau tepat satu nilai per port --antena")
    batas = a.batas_daya if a.batas_daya is not None else DEFAULT_MAX_CONDUCTED_DBM
    if not 0 <= batas <= 30:   # RFID-D: plafon pemilik 30 dBm (ERP menolak di atasnya)
        raise SystemExit("--batas-daya wajib 0–30 dBm (batas pemilik)")
    lewat = [f"port {ant} {d} dBm" for ant, d in zip(antena, dayas) if d > batas]
    if lewat:
        raise SystemExit(f"--daya di atas batas daya konduksi {batas} dBm ({'--batas-daya' if a.batas_daya is not None else 'bawaan agent'}"
                         f"): {', '.join(lewat)}. ±400 mW EIRP ≈ 26 dBm dikurangi gain antena (12 dBi → ±15–16 dBm). Turunkan "
                         "--daya, atau isi --batas-daya sesuai gain antena terukur.")
    review = _ya_tidak(a.review_rf, "--review-rf")
    if review is None:
        raise SystemExit("--review-rf wajib true atau false")
    rssi = str(a.rssi_kuat).strip().replace("−", "-")   # tanda minus tipografis dari dokumen → '-'
    if not re.fullmatch(r"[+-]?[0-9]{1,3}", rssi) or not -120 <= int(rssi) <= 0:
        raise SystemExit(f"--rssi-kuat {a.rssi_kuat!r}: wajib bilangan bulat dBm −120…0 (mis. --rssi-kuat -70; bawaan "
                         f"{RSSI_KUAT}). Ambil dari rentang RSSI tag di depan antena (uji meja butir 2).")
    rssi = int(rssi)
    layanan = str(a.layanan_bawaan).strip()
    if layanan not in LAYANAN_BAWAAN:
        raise SystemExit(f"--layanan-bawaan wajib {'|'.join(LAYANAN_BAWAAN)} (bawaan block; block_after_init hanya bila "
                         "uji meja butir 9 membuktikan init() menutup port layanan bawaan)")
    cek = str(a.cek_antena).strip()
    if cek not in CEK_ANTENA:
        raise SystemExit(f"--cek-antena wajib {'|'.join(CEK_ANTENA)} (bawaan block)")
    alasan_cek = (a.alasan_cek_antena or "").strip()
    if cek == "warn" and len(alasan_cek) < 10:
        raise SystemExit("--cek-antena warn wajib disertai --alasan-cek-antena \"...\" (≥ 10 huruf, tercatat audit): "
                         "keputusan sadar bahwa status sambungan antena dari SDK tidak andal (uji meja butir 1). Agent "
                         "tetap memancar walau port profil tidak terdeteksi tersambung — antena/terminator 50 Ω WAJIB "
                         "terpasang di setiap port --antena.")
    if cek != "warn" and alasan_cek:
        raise SystemExit("--alasan-cek-antena hanya dipakai bersama --cek-antena warn")
    tag_focus, fast_id = _ya_tidak(a.tag_focus, "--tag-focus"), _ya_tidak(a.fast_id, "--fast-id")
    lab = data.setdefault("lab", {"site_id": data["site_id"], "hardware_profile_id": HW_LAB,
                                  "logical_gate_id": data["device"]["gate"], "versi": []})
    versi = f"lab-{data['t']}-{datetime.now(timezone.utc).strftime('%Y%m%d%H%M%S')}-{len(lab['versi']) + 1}"
    daya = dict(zip(antena, dayas))
    cfg = profil_lab_cfg(data, versi, antena, daya, a.region, a.grup, review, a.batas_daya, layanan=layanan,
                         cek_antena=cek, tag_focus=tag_focus, fast_id=fast_id, rssi_kuat=rssi)
    tak_disentuh = "tidak disentuh (null)"
    catatan = {"antena": antena, "daya_dbm": daya, "region_code": a.region, "rf_fallback_group_size": a.grup,
               "rf_fallback_review": review, "batas_daya_dbm": batas,
               "batas_daya_sumber": "profil" if a.batas_daya is not None else "bawaan agent",
               "rssi_kuat_dbm": rssi, "layanan_bawaan": layanan, "cek_antena": cek,
               **({"alasan_cek_antena": alasan_cek} if cek == "warn" else {}),
               "tag_focus": tak_disentuh if tag_focus is None else tag_focus,
               "fast_id": tak_disentuh if fast_id is None else fast_id}
    res = asyncio.run(_terbit(data["device"]["id"], cfg, catatan, pelaku(a.oleh), alasan=a.alasan,
                              alasan_cek=alasan_cek if cek == "warn" else None))
    lab["versi"].append({"versi": versi, "at": sekarang(), **catatan})
    # perangkat kini menjalankan profil lab: rfid_lintasan.py (uji kering) memakai versi/antena yang sama
    data["device"].update(versi=versi, hw=lab["hardware_profile_id"], antena=antena)
    tulis(path, data)
    print(json.dumps({"terbit": res, "device_id": data["device"]["id"], "logical_gate_id": lab["logical_gate_id"],
                      "site_id": lab["site_id"], "hardware_profile_id": lab["hardware_profile_id"],
                      "arah": data["device"]["arah"], **catatan}, ensure_ascii=False))
    if cek == "warn":
        print(f"PERINGATAN: cek sambungan antena = warn — agent TETAP memancar walau port {','.join(antena)} tidak "
              "terdeteksi tersambung. Pastikan antena/terminator 50 Ω terpasang di setiap port itu.")
    if layanan == "warn":
        print("PERINGATAN: layanan UHF bawaan = warn — port layanan bawaan yang terbuka hanya dicatat; capture tetap "
              "dimulai (dua pengendali modul UHF mungkin berebut). Pakai hanya bila butir 9 sudah dipahami.")
    print(f"Provision U300: gate = {lab['logical_gate_id']} · device key = kunci `device.key` di berkas data "
          "(rahasia; jangan di-commit) · ubah apa pun = jalankan profil-lab lagi (versi baru).")
    print(f"Berkas data: {lokasi_data(path)}")


def _ya_tidak(nilai, label: str):
    """true/ya → True, false/tidak → False, kosong (opsi tidak diisi) → None; selain itu berhenti dengan pesan."""
    if nilai is None or str(nilai).strip() == "":
        return None
    v = str(nilai).strip().lower()
    if v not in ("true", "false", "ya", "tidak"):
        raise SystemExit(f"{label} wajib true atau false")
    return v in ("true", "ya")


async def _reset(data: dict, alasan: str, oleh: dict) -> dict:
    from db import db
    from dependencies import audit
    from services import gate_review_actions as act
    from services import rfid_v2_latch as latch
    from services import rfid_v2_service as svc
    dev_id, sj = data["device"]["id"], data["sj"]
    arah = data["device"]["arah"]
    dev = await db.rfid_devices.find_one({"id": dev_id}, {"_id": 0, "api_key_hash": 0, "api_key": 0})
    if not dev:
        raise SystemExit(f"perangkat {dev_id} tidak ada")
    ref = {"source_type": "shipment", "source_id": sj["sj"]}
    _jadikan_pelaku(oleh)
    klaim = {}
    for rid in sj["rolls"]:   # = POST /api/rfid/v2/ops/crossings/release (layanan + audit yang sama dengan router)
        out = await act.release_claim(ref, arah, rid, alasan, oleh, strict=False)
        klaim[rid] = bool(out.get("released"))
        if out.get("released"):
            await audit(oleh["name"], "rfid_v2_claim_released", "shipment", sj["sj"],
                        {"roll_id": rid, "direction": arah, "passage": out["correction"]["claim"].get("passage")},
                        reason=alasan[:200], scope_entity_id=data["pt"])
    kunci = None
    if dev.get("v2_config_version"):   # = POST …/gate-latch/acknowledge
        cfg = await svc.config(dev)
        gate_id = cfg["logical_gates"][0]["logical_gate_id"]
        aktif = await latch.active(dev_id, gate_id)
        if aktif:
            await latch.acknowledge_gate(dev, gate_id, aktif["latch_id"], alasan, oleh)
            await audit(oleh["name"], "rfid_v2_gate_latch_released", "rfid_device", dev_id,
                        {"latch_id": aktif["latch_id"]}, reason=alasan[:200])
            kunci = {"gate": gate_id, "latch_id": aktif["latch_id"], "reason_codes": aktif.get("reason_codes")}
    return {"klaim_dilepas": klaim, "kunci_gate_dibuka": kunci, "alasan": alasan, "oleh": oleh["name"]}


def reset(path: str, alasan: str, email: str = "") -> None:
    data = baca(path)
    if not data.get("sj") or data["sj"].get("lengkap") is False:
        raise SystemExit("belum ada SJ uji yang lengkap — jalankan `sj` dulu (atau `bersihkan` bila pembuatannya terputus)")
    if len((alasan or "").strip()) < 10:
        raise SystemExit("--alasan minimal 10 huruf")
    print(json.dumps(asyncio.run(_reset(data, alasan.strip(), pelaku(email))), ensure_ascii=False))


def _hapus(coll: str, q: dict, catat: dict) -> None:
    n = DB[coll].delete_many(q).deleted_count
    if n:
        catat[coll] = catat.get(coll, 0) + n


def antrean_u300(perangkat: dict) -> dict:
    """K3 (audit U300 18 Des): antrean agent menurut telemetry TERAKHIR perangkat (`rfid_devices.v2_telemetry`, skema
    Telemetry 2.1: `pending_event_count` = event belum di-ACK ERP, `pending_bytes` termasuk draf lintasan terbuka)."""
    tel = (perangkat or {}).get("v2_telemetry") or {}
    return {"pending_event_count": int(tel.get("pending_event_count") or 0), "pending_bytes": int(tel.get("pending_bytes") or 0),
            "oldest_pending_at": tel.get("oldest_pending_at"), "telemetry_at": (perangkat or {}).get("v2_telemetry_at")}


def tolak_bersihkan(antrean: dict) -> str:
    """Alasan menolak `bersihkan` ("" = boleh). Profil `rfid_v2_configs` yang dihapus saat antrean U300 belum habis =
    jalan buntu: batch lama membawa versi profil yang sudah tidak ada → 409 CONFIG_REQUIRED berulang, lintasan baru tidak
    pernah terkirim, profil baru tidak pernah diterapkan."""
    n, b = antrean["pending_event_count"], antrean["pending_bytes"]
    if n <= 0 and b <= 0:
        return ""
    return (f"bersihkan DITOLAK: telemetry terakhir U300 ({antrean['telemetry_at'] or 'waktu tidak tercatat'}) melaporkan "
            f"antrean belum terkirim — {n} event, {b} byte (tertua {antrean['oldest_pending_at'] or '—'}). Menghapus profil "
            "sekarang membuat agent mengulang batch lama dengan versi profil yang sudah dihapus (409 CONFIG_REQUIRED) tanpa "
            "akhir. Biarkan layanan U300 berjalan tersambung ke ERP sampai antrean 0 (telemetry ±30 dtk sekali), lalu "
            "Hentikan layanan dan ulangi `bersihkan`. Antrean di layar U300 sudah 0 tetapi telemetry belum terbarui → "
            "`bersihkan --paksa`. Sudah terlanjur buntu → runbook LAB_U300_LOKAL §5 (adb shell pm clear …).")


def bersihkan(path: str, paksa: bool = False) -> None:
    data = baca(path)
    dev, wh = data["device"]["id"], data["warehouse_id"]
    antrean = antrean_u300(DB.rfid_devices.find_one({"id": dev}, {"_id": 0, "v2_telemetry": 1, "v2_telemetry_at": 1}))
    alasan = tolak_bersihkan(antrean)
    if alasan and not paksa:
        raise SystemExit(alasan)
    if alasan:
        print(f"PERINGATAN --paksa: telemetry terakhir U300 melaporkan {antrean['pending_event_count']} event / "
              f"{antrean['pending_bytes']} byte belum terkirim — tetap dibersihkan (operator menyatakan antrean U300 = 0).")
    catat: dict = {}
    pids = [p["_id"] for p in DB.rfid_v2_passages.find({"device_id": dev}, {"_id": 1})]
    kasus = [c["_id"] for c in DB.rfid_v2_reviews.find({"$or": [{"device_id": dev}, {"warehouse_id": wh}]}, {"_id": 1})]
    for c in BUKTI:
        _hapus(c, {"passage": {"$in": pids}}, catat)
    sj = data.get("sj") or {}
    roll_ids = [data["roll_cetak"], *sj.get("rolls", [])]
    _hapus("rfid_v2_crossings", {"roll_id": {"$in": roll_ids}}, catat)
    _hapus("rfid_v2_claim_corrections", {"roll_id": {"$in": roll_ids}}, catat)   # catatan `reset` (lepas klaim)
    if sj:
        _hapus("rfid_v2_doc_sessions", {"source_ref.source_id": sj["sj"]}, catat)
        _hapus("rfid_v2_reviews", {"sources.source_id": sj["sj"]}, catat)
    for c in PER_PERANGKAT:
        _hapus(c, {"device_id": dev}, catat)
    _hapus("rfid_v2_reviews", {"_id": {"$in": kasus}}, catat)
    # notifikasi kasus lintasan (`rfid_review:<kasus>:<peran>`) & kesehatan reader (`rfid_health:<perangkat>:…`)
    refs = ([re.compile("^rfid_review:" + re.escape(k) + ":") for k in kasus]
            + [re.compile("^rfid_rescan:" + re.escape(k) + ":") for k in kasus]   # "Pindai ulang" antrean periksa
            + [re.compile("^rfid_health:" + re.escape(dev) + ":")])
    for r in refs:
        _hapus("notifications", {"ref": r}, catat)
    jobs = [j["id"] for j in DB.rfid_print_jobs.find({"$or": [{"warehouse_id": wh}, {"items.roll_id": {"$in": roll_ids}}]},
                                                     {"_id": 0, "id": 1})]
    _hapus("rfid_print_jobs", {"id": {"$in": jobs}}, catat)
    _hapus("rfid_tag_events", {"roll_id": {"$in": roll_ids}}, catat)
    # dokumen buatan skrip: id DAN penanda `uji_tanda` (review T3 fix1 minor 2) — dokumen asing berid sama tidak tersentuh.
    # Pengecualian tag (review sinkron I-A): tag pada roll uji (id `roll_UJI_DS_RFID_…`, unik milik skrip) dihapus TANPA
    # syarat penanda — alur cetak/encode ERP membuat tag tanpa penanda pada `roll_cetak`; EPC-nya harus bebas lagi.
    milik = {"uji_tanda": TANDA}
    roll_uji = [r for r in roll_ids if str(r).startswith(f"roll_{TANDA}_")]
    _hapus("rfid_tags", {"$or": [{"roll_id": {"$in": roll_uji}}, {**milik, "id": {"$in": sj.get("tags", [])}}]}, catat)
    _hapus("inventory_rolls", {**milik, "id": {"$in": roll_ids}}, catat)
    if sj:
        _hapus("shipments", {**milik, "id": sj["sj"]}, catat)
        _hapus("sales_orders", {**milik, "id": sj["so"]}, catat)
    _hapus("rfid_devices", {**milik, "id": dev}, catat)
    _hapus("warehouses", {**milik, "id": wh}, catat)
    data["dibersihkan"] = {"at": sekarang(), "lintasan": pids, "kasus": kasus, "job_cetak": jobs, "dihapus": catat,
                           "antrean_u300": antrean, "paksa": bool(alasan and paksa)}
    tulis(path, data)
    tujuan, n = Path(path + f".selesai-{data['t']}"), 1
    while tujuan.exists():   # identitas lab dipakai ulang → t sama; catatan pembersihan lama tidak ditimpa
        n += 1
        tujuan = Path(path + f".selesai-{data['t']}-{n}")
    Path(path).rename(tujuan)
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
    epcs = (data.get("sj") or {}).get("epcs") or []
    terbit = DB.rfid_tags.count_documents({"epc": {"$in": epcs}}) if epcs else 0   # EPC nyata bebas lagi?
    print(json.dumps({"cari": cari, "sisa": hasil, "epc_uji_masih_terbit": terbit}, ensure_ascii=False))


def parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    p.add_argument("aksi", choices=["siapkan", "sj", "profil-lab", "reset", "bersihkan", "jejak"])
    p.add_argument("--data", default="/app/.work/uji_seketika/rfid_data_uji.json")
    p.add_argument("--epc", action="append", default=[], help="sj: EPC tag nyata 24 hex (ulang per tag)")
    p.add_argument("--antena", default="1", help="profil-lab: port antena terpasang, mis. 1 atau 1,2")
    p.add_argument("--daya", default="15", help="profil-lab: dBm konduksi (satu untuk semua port, atau satu per port)")
    p.add_argument("--batas-daya", type=int, default=None,
                   help=f"profil-lab: radio.max_conducted_dbm 0–30 (kosong = bawaan agent {DEFAULT_MAX_CONDUCTED_DBM} dBm)")
    p.add_argument("--region", type=int, default=63, help="profil-lab: kode region (63 = Indonesia 920–923 MHz)")
    p.add_argument("--grup", type=int, default=1, help="profil-lab: rf_fallback_group_size")
    p.add_argument("--review-rf", default="true", help="profil-lab: rf_fallback_review true|false")
    p.add_argument("--rssi-kuat", default=str(RSSI_KUAT),
                   help=f"profil-lab: rssi_default_strong_dbm, bulat −120…0 (bawaan {RSSI_KUAT}; dari uji meja butir 2)")
    p.add_argument("--layanan-bawaan", default="block",
                   help="profil-lab: agent_tuning.builtin_service.action block|block_after_init|warn (bawaan block; "
                        "block_after_init hanya bila uji meja butir 9 membuktikan init() menutup port bawaan)")
    p.add_argument("--cek-antena", default="block",
                   help="profil-lab: agent_tuning.antenna_connect_check block|warn (bawaan block; warn wajib "
                        "--alasan-cek-antena, keputusan dari uji meja butir 1)")
    p.add_argument("--alasan-cek-antena", default="", help="profil-lab: alasan --cek-antena warn (≥ 10 huruf, tercatat audit)")
    p.add_argument("--tag-focus", default=None,
                   help="profil-lab: radio.tag_focus true|false; kosong = tidak disentuh (null) — isi hanya bila uji meja "
                        "butir 4 membuktikan baca-balik 0/1")
    p.add_argument("--fast-id", default=None,
                   help="profil-lab: radio.fast_id true|false; kosong = tidak disentuh (null) — idem butir 4")
    p.add_argument("--alasan", default=None,
                   help=f"reset: alasan (≥ 10 huruf, tercatat audit; kosong = \"{ALASAN_RESET}\") · profil-lab: alasan "
                        "setelan radio di luar batas aman (> 16 dBm, region selain 63, warn, photo-eye/batas berubah; "
                        "≥ 10 huruf, tercatat audit) — tanpa bawaan")
    p.add_argument("--oleh", default="", help="reset/profil-lab: email pengguna aktif yang dicatat sebagai pelaku audit")
    p.add_argument("--identitas-baru", action="store_true",
                   help="siapkan: jangan pakai ulang identitas lab terdahulu (U300 lama wajib provision ulang)")
    p.add_argument("--paksa", action="store_true",
                   help="bersihkan: tetap hapus walau telemetry terakhir U300 melaporkan antrean belum kosong (hanya bila "
                        "layar U300 sudah menunjukkan antrean 0)")
    return p


def main() -> None:
    a = parser().parse_args()
    if a.aksi == "sj":
        buat_sj(a.data, a.epc)
    elif a.aksi == "profil-lab":
        profil_lab(a.data, a)
    elif a.aksi == "reset":
        reset(a.data, a.alasan or ALASAN_RESET, a.oleh)
    elif a.aksi == "siapkan":
        siapkan(a.data, a.identitas_baru)
    elif a.aksi == "bersihkan":
        bersihkan(a.data, a.paksa)
    else:
        jejak(a.data)


if __name__ == "__main__":
    main()
