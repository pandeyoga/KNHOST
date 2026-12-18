"""U300-K6 · K2/K3/K4 (audit kesiapan U300 18 Des) — skrip lab `scripts/uji_seketika/rfid_data_uji.py`:

* K2 — situs Rancamalang dicari per NAMA (`warehouse_sites`), bukan id tertanam (id situs acak tiap seed);
* K3 — `bersihkan` menolak bila telemetry terakhir perangkat lab melaporkan antrean > 0 (jumlah ditampilkan), `--paksa`
  tetap membersihkan dan mencatatnya;
* K4 — roll uji memakai produk kain reguler (satuan meter/yard; bukan BS kiloan, greige, grade BS).

Skrip memakai pymongo SINKRON (`DB`); di sini `DB` modul diganti `mongomock.MongoClient` dalam memori — tidak ada
MongoDB asli yang disentuh (impor skrip hanya membuat klien malas ke `MONGO_URL` palsu `boot_app`).

    python -m pytest backend/tests_mem/test_U300K6_skrip_lab.py -n 0 -q
"""
from __future__ import annotations

import importlib.util
import json
from pathlib import Path

import mongomock
import pytest

pytestmark = pytest.mark.anyio

SKRIP = Path(__file__).resolve().parents[2] / "scripts" / "uji_seketika" / "rfid_data_uji.py"


@pytest.fixture
def skrip(monkeypatch):
    spec = importlib.util.spec_from_file_location("rfid_data_uji_u300k6", SKRIP)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    monkeypatch.setattr(m, "DB", mongomock.MongoClient()["lab_u300k6"])
    return m


async def test_K2_situs_rancamalang_dicari_per_nama(skrip):
    with pytest.raises(SystemExit) as e:
        skrip.situs()
    assert "Rancamalang" in str(e.value) and "dev_restore_demo" in str(e.value)
    skrip.DB.warehouse_sites.insert_many([{"id": "site_srg", "name": "Soreang"}, {"id": "site_acak123", "name": "Rancamalang"}])
    assert skrip.situs() == "site_acak123"
    assert not hasattr(skrip, "SITUS")   # id tertanam lama sudah tidak ada


async def test_K4_produk_roll_uji_kain_reguler(skrip):
    skrip.DB.products.insert_many([
        {"id": "prod_a_bs", "status": "active", "bs_kiloan": True, "base_unit": "kg", "grade": "BS", "stage": "remnant"},
        {"id": "prod_b_greige", "status": "active", "base_unit": "yard", "stage": "grey"},
        {"id": "prod_c_kg", "status": "active", "base_unit": "kg"},
        {"id": "prod_d_nonaktif", "status": "inactive", "base_unit": "meter"},
        {"id": "prod_e_gradebs", "status": "active", "base_unit": "meter", "grade": "BS"},
        {"id": "prod_f_yard", "status": "active", "base_unit": "yard", "stage": "finished", "grade": "A"},
        {"id": "prod_g_meter", "status": "active", "base_unit": "meter"},
    ])
    assert skrip.produk() == ("prod_f_yard", "yard")   # pertama menurut id yang lolos saringan; satuan ikut produk
    skrip.DB.products.delete_many({"id": {"$in": ["prod_f_yard", "prod_g_meter"]}})
    with pytest.raises(SystemExit) as e:
        skrip.produk()
    assert "kain reguler" in str(e.value)


async def test_K3_antrean_u300_dari_telemetry(skrip):
    assert skrip.antrean_u300(None)["pending_event_count"] == 0 and skrip.tolak_bersihkan(skrip.antrean_u300({})) == ""
    nol = skrip.antrean_u300({"v2_telemetry": {"pending_event_count": 0, "pending_bytes": 0}, "v2_telemetry_at": "t0"})
    assert skrip.tolak_bersihkan(nol) == ""
    ada = skrip.antrean_u300({"v2_telemetry": {"pending_event_count": 7, "pending_bytes": 2048,
                                               "oldest_pending_at": "2026-12-18T03:00:00Z"}, "v2_telemetry_at": "t1"})
    alasan = skrip.tolak_bersihkan(ada)
    assert "7 event" in alasan and "2048 byte" in alasan and "--paksa" in alasan and "CONFIG_REQUIRED" in alasan
    draf = skrip.antrean_u300({"v2_telemetry": {"pending_event_count": 0, "pending_bytes": 512}})
    assert skrip.tolak_bersihkan(draf) != ""   # draf lintasan terbuka (pending_bytes) juga belum selesai


def _data_lab(tmp_path: Path, skrip) -> Path:
    t = "k6t3"
    dev, wh = f"rdev_{skrip.TANDA}_{t}_out", f"wh_{skrip.TANDA}_{t}"
    path = tmp_path / "data.json"
    path.write_text(json.dumps({"tanda": skrip.TANDA, "t": t, "pt": skrip.PT, "warehouse_id": wh, "site_id": "site_x",
                                "device": {"id": dev, "key": "dk_x", "gate": "G1", "arah": "out"},
                                "roll_cetak": f"roll_{skrip.TANDA}_{t}_cetak", "sj": None, "lain": {}}), encoding="utf-8")
    skrip.DB.rfid_devices.insert_one({"id": dev, "uji_tanda": skrip.TANDA, "warehouse_id": wh,
                                      "v2_telemetry": {"pending_event_count": 3, "pending_bytes": 900},
                                      "v2_telemetry_at": "2026-12-18T04:00:00Z"})
    skrip.DB.rfid_v2_configs.insert_one({"_id": "cfg1", "device_id": dev})
    return path


async def test_K3_bersihkan_menolak_saat_antrean_belum_habis(skrip, tmp_path):
    path = _data_lab(tmp_path, skrip)
    with pytest.raises(SystemExit) as e:
        skrip.bersihkan(str(path))
    assert "3 event" in str(e.value) and "--paksa" in str(e.value)
    # ditolak SEBELUM menghapus apa pun: profil & perangkat masih ada, berkas data belum ditandai selesai
    assert skrip.DB.rfid_v2_configs.count_documents({}) == 1 and skrip.DB.rfid_devices.count_documents({}) == 1
    assert path.exists() and not list(tmp_path.glob("data.json.selesai-*"))


async def test_K3_bersihkan_paksa_tetap_membersihkan_dan_mencatat(skrip, tmp_path, capsys):
    path = _data_lab(tmp_path, skrip)
    skrip.bersihkan(str(path), paksa=True)
    assert "PERINGATAN --paksa" in capsys.readouterr().out
    assert skrip.DB.rfid_v2_configs.count_documents({}) == 0 and skrip.DB.rfid_devices.count_documents({}) == 0
    [selesai] = list(tmp_path.glob("data.json.selesai-*"))
    catatan = json.loads(selesai.read_text(encoding="utf-8"))["dibersihkan"]
    assert catatan["paksa"] is True and catatan["antrean_u300"]["pending_event_count"] == 3


async def test_K3_bersihkan_antrean_nol_tanpa_paksa(skrip, tmp_path):
    path = _data_lab(tmp_path, skrip)
    skrip.DB.rfid_devices.update_one({}, {"$set": {"v2_telemetry": {"pending_event_count": 0, "pending_bytes": 0}}})
    skrip.bersihkan(str(path))
    [selesai] = list(tmp_path.glob("data.json.selesai-*"))
    assert json.loads(selesai.read_text(encoding="utf-8"))["dibersihkan"]["paksa"] is False
