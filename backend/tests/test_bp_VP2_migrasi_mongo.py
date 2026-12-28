"""VP-2 — alat pemindahan artikel (`services/varian_pemasok_migrasi.py`) di MongoDB ASLI, di atas data yang meniru CERUTY Gistex hasil opname 22 Des:
`CT-WV26000004-L-GST`, 29 warna, 213 roll, tanpa harga beli, ditambah kasus sulit §1.6–§1.8 spesifikasinya.

Titik mati: prosesnya dimatikan (`os._exit`) tepat SEBELUM tulisan ke-n, untuk SETIAP tulisan yang dilakukannya, lalu dijalankan ulang. HANYA untuk
database uji BUANGAN bernama `kn_uji_*` (dihapus utuh di akhir modul):

    DB_NAME=kn_uji_vp2 python -m pytest backend/tests/test_bp_VP2_migrasi_mongo.py -n 0 -q
"""
import asyncio
import json
import os
import random
import subprocess
import sys
from pathlib import Path

import pymongo
import pytest

NAMA = os.environ.get("DB_NAME", "")
if not NAMA.startswith("kn_uji_"):
    pytest.skip("hanya untuk database uji buangan kn_uji_* (dihapus sesudah uji)", allow_module_level=True)
BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))
KLIEN = pymongo.MongoClient(os.environ["MONGO_URL"])
DB = KLIEN[NAMA]
LOOP = asyncio.new_event_loop()   # klien motor `db` terikat ke loop pemakaian pertamanya
CT, KF = "ent_ct", "ent_kf"
T0 = "2026-12-22T03:00:00+00:00"
CERUTY = "tpl_ceruty"
WARNA = ["HITAM", "BW", "MOCCA", "NAVY", "MAUVE", "MARUN", "DUSTY PINK", "SAGE", "43", "17", "10 - 960", "52", "ARMY", "MILO", "LILAC", "TERRACOTTA", "ABU MUDA", "ABU TUA",
         "COKLAT TUA", "KUNYIT", "DENIM", "BIRU ELEKTRIK", "HIJAU BOTOL", "PEACH", "SALEM", "UNGU TUA", "TOSCA", "61", "CREAM"]
#: Yang tidak boleh berubah sama sekali oleh alatnya.
UTUH = ("inventory_rolls", "inventory_balances", "inventory_movements", "inventory_lots", "rfid_tags", "roll_label_prints", "rfid_print_jobs", "purchase_orders",
        "manual_receipts", "sales_orders", "journal_entries", "suppliers", "business_entities", "number_sequences", "klaim_kode_pemasok")
#: Yang ditulis alatnya, dan harus kembali persis saat dibalik.
DITULIS = ("products", "product_templates", "incentive_rates", "md_specs", "pindah_pemasok", "migrations")


def _jalan(coro):
    return LOOP.run_until_complete(coro)


def _sumbu(warna, mutu=("A",)):
    from services import catalog_rules
    return catalog_rules.normalize_axes([{"key": "color", "label": "Warna", "options": [{"label": w} for w in warna]},
                                         {"key": "grade", "label": "Grade", "options": [{"label": g, "code": g} for g in mutu]}])


def _artikel(tid, nama, kode, sup, warna, **lain):
    DB.product_templates.insert_one({
        "id": tid, "name": nama, "sku_prefix": kode, "category": "Woven", "fabric_type": "woven", "stage": "finished", "base_unit": "yard", "gramasi": 160, "lebar": 1.48,
        "base_price": 0, "status": "active", "pt_pendaftar": CT, "supplier_id": sup, "supplier": (DB.suppliers.find_one({"id": sup}) or {}).get("name", ""), "origin": "lokal",
        "axes": _sumbu(warna, lain.pop("mutu", ("A",))), "nomor_warna_terakhir": len(warna), "created_at": T0, "updated_at": T0, **lain})


def _varian(tid, nomor, warna, mutu="A", akhiran=True, **lain):
    from services import catalog_rules
    t = DB.product_templates.find_one({"id": tid}, {"_id": 0})
    p = {"id": f"prod_{tid}_{nomor}_{mutu}", "sku": f"{t['sku_prefix']}-{nomor:03d}" + (f"-{mutu}" if akhiran else ""), "name": f"{t['name']} {warna} {mutu}", "category": t["category"],
         "fabric_type": "woven", "stage": "finished", "base_unit": "yard", "grade": mutu, "color": warna, "price": 0, "harga_pokok": 0, "status": "active", "lifecycle": "produksi",
         "template_id": tid, "template_name": t["name"], "catalog_version": 2, "nomor_warna": nomor, "variant_attrs": {"color": warna, "grade": mutu}, "variant_options": {},
         "supplier_id": t["supplier_id"], "supplier": t["supplier"], "origin": "lokal", "created_at": T0, "updated_at": T0, **lain}
    catalog_rules.combination(t, p)
    DB.products.insert_one(dict(p))
    return p


def _roll(p, n, biaya=None, gudang="wh_woven", awal=0):
    acak = random.Random(f"{p['id']}{awal}")
    for i in range(awal, awal + n):
        rid, panjang = f"roll_{p['id']}_{i}", float(acak.choice([48.5, 50, 55, 58, 60, 62]))
        DB.inventory_rolls.insert_one({"id": rid, "roll_no": f"RL-{p['id'][-6:]}-{i:04d}", "product_id": p["id"], "owner_entity_id": CT, "warehouse_id": gudang, "status": "available",
                                       "length_initial": panjang, "length_remaining": panjang, "unit": "yard", "grade": p["grade"], "unit_cost": biaya, "lot": "000000", "rfid_tag_id": f"tag_{rid}"})
        DB.rfid_tags.insert_one({"id": f"tag_{rid}", "epc": f"E2{abs(hash(rid)) % 10**12:012d}", "roll_id": rid, "product_id": p["id"], "sku": p["sku"], "product_name": p["name"]})
        DB.inventory_movements.insert_one({"id": f"mov_{rid}", "product_id": p["id"], "quantity": panjang, "movement_type": "manual_receipt"})
        DB.roll_label_prints.insert_one({"roll_id": rid, "at": T0})
    DB.inventory_balances.insert_one({"id": f"bal_{p['id']}_{gudang}_{awal}", "product_id": p["id"], "warehouse_id": gudang, "owner_entity_id": CT,
                                      "on_hand_qty": sum(r["length_remaining"] for r in DB.inventory_rolls.find({"product_id": p["id"]}))})


def _isi():
    """CERUTY Gistex + kasus sulit: pemasok kedua di dokumen beli (campur), kode varian lama tanpa akhiran mutu, varian B dan varian nonaktif, artikel yang menjadi
    kain dasar dan bertarif insentif, pemasok grup, artikel mirip, artikel kode lama, barang khusus, pemasok kembar antar-PT, artikel bermasalah."""
    from services import product_variant_service as pvs
    KLIEN.drop_database(NAMA)
    _jalan(pvs.ensure_indexes())
    DB.business_entities.insert_many([{"id": CT, "short_name": "Cipta Sandang", "kode_produk": "CT"}, {"id": KF, "short_name": "Kanda", "kode_produk": "KF"}])
    DB.product_categories.insert_one({"id": "cat", "name": "Woven", "kode2": "WV"})
    DB.suppliers.insert_many([
        {"id": "sup_gst", "name": "Gistex", "kode_singkat": "GST", "entity_id": CT, "origin_type": "local", "npwp": "01.111.222.3-444.000"},
        {"id": "sup_gst_kf", "name": "PT. GISTEX", "kode_singkat": "", "entity_id": KF, "origin_type": "local", "npwp": ""},
        {"id": "sup_srt", "name": "Suritex", "kode_singkat": "SRT", "entity_id": CT, "origin_type": "local"},
        {"id": "sup_bag", "name": "PT. Budi Agung", "kode_singkat": "BAG", "entity_id": CT, "origin_type": "local"},
        {"id": "sup_grp_ct_kf", "name": "Kanda Fabric", "kode_singkat": "KND", "entity_id": CT, "group_entity_id": KF, "partner_kind": "entity"},
        {"id": "sup_beda", "name": "Beda Kode", "kode_singkat": "BDX", "entity_id": CT}])
    for s in DB.suppliers.find({"kode_singkat": {"$gt": ""}}):
        DB.klaim_kode_pemasok.insert_one({"_id": s["kode_singkat"], "id": f"kkp_{s['kode_singkat']}", "identitas": "grp:" + KF if s.get("group_entity_id") else s["id"]})
    _artikel(CERUTY, "CERUTY", "CT-WV26000004-L-GST", "sup_gst", WARNA, mutu=("A", "B"))
    jumlah = [1] * len(WARNA)
    acak = random.Random(7)
    for _ in range(213 - len(WARNA)):
        jumlah[acak.randrange(len(WARNA))] += 1
    for i, (w, n) in enumerate(zip(WARNA, jumlah), 1):
        _roll(_varian(CERUTY, i, w, akhiran=i != 2), n)   # 002 = kode lama tanpa akhiran mutu
    _roll(_varian(CERUTY, 1, "HITAM", "B", needs_review=True), 2, biaya=11000.0)
    _varian(CERUTY, 3, "MOCCA", "B", status="inactive")
    _artikel("tpl_ultra", "CERUTY ULTRAFINE L", "CT-WV26000003-L-SRT", "sup_srt", ["HITAM"],
             base_fabric_alts=[{"template_id": CERUTY, "name": "CERUTY", "sku_prefix": "CT-WV26000004-L-GST"}, {"template_id": "tpl_ul", "name": "CERUTY UL", "sku_prefix": "CT-WV26000002-L-BAG"}])
    _roll(_varian("tpl_ultra", 1, "HITAM"), 10, biaya=12500.0)
    _artikel("tpl_ul", "CERUTY UL", "CT-WV26000002-L-BAG", "sup_bag", ["MOCCA", "BW"], base_fabric_template_id=CERUTY, base_fabric_name="CERUTY", base_fabric_sku_prefix="CT-WV26000004-L-GST",
             base_fabric_alts=[{"template_id": CERUTY, "name": "CERUTY", "sku_prefix": "CT-WV26000004-L-GST"}])
    _roll(_varian("tpl_ul", 1, "MOCCA", base_fabric_template_id=CERUTY, base_fabric_sku_prefix="CT-WV26000004-L-GST"), 8, gudang="wh_lain")
    _artikel("tpl_grup", "RAYON KANDA", "CT-WV26000005-L-KND", "sup_grp_ct_kf", ["PUTIH"])
    _varian("tpl_grup", 1, "PUTIH")
    _artikel("tpl_kosong", "BELUM BERVARIAN", "CT-WV26000006-L-SRT", "sup_srt", ["PUTIH"])
    _artikel("tpl_beda", "KODE BEDA", "CT-WV26000007-L-BDK", "sup_beda", ["PUTIH"])
    _varian("tpl_beda", 1, "PUTIH")
    DB.product_templates.insert_one({"id": "tpl_lama", "name": "BAMBU KNIT", "sku_prefix": "KNKNT0008", "status": "active", "axes": [], "fabric_type": "knit"})
    DB.products.insert_one({"id": "prod_mto", "sku": "MTO-0001", "name": "Pesanan khusus", "template_id": "tpl_mto", "catalog_version": 1})
    DB.product_templates.insert_one({"id": "tpl_mto", "name": "Pesanan khusus", "sku_prefix": "MTO-0001", "status": "active", "axes": []})
    DB.incentive_rates.insert_many([{"id": "tarif_1", "template_id": CERUTY, "product_id": "", "target_code": "CT-WV26000004-L-GST", "rate": 500},
                                    {"id": "tarif_2", "template_id": CERUTY, "product_id": f"prod_{CERUTY}_1_A", "target_code": "CT-WV26000004-L-GST-001-A", "rate": 700}])
    DB.md_specs.insert_one({"id": "spec_1", "title": "Uji print di atas CERUTY", "base_fabric_template_id": CERUTY, "base_fabric_name": "CERUTY",
                            "base_fabric_sku_prefix": "CT-WV26000004-L-GST"})
    DB.purchase_orders.insert_many([
        {"id": "po_1", "po_number": "CST/PO-00001", "status": "completed", "supplier_id": "sup_srt", "items": [{"product_id": f"prod_{CERUTY}_5_A", "sku": "CT-WV26000004-L-GST-005-A"}]},
        {"id": "po_2", "po_number": "CST/PO-00002", "status": "cancelled", "supplier_id": "sup_srt", "items": [{"product_id": f"prod_{CERUTY}_6_A"}]},
        {"id": "po_3", "po_number": "CST/PO-00003", "status": "active", "supplier": "GISTEX", "items": [{"product_id": f"prod_{CERUTY}_7_A"}]}])
    DB.manual_receipts.insert_one({"id": "bmm_1", "number": "BMM-2612-0004", "status": "posted", "supplier_id": "sup_gst", "supplier_name": "Gistex",
                                   "lines": [{"product_id": f"prod_{CERUTY}_{i}_A"} for i in range(1, 30)]})
    DB.journal_entries.insert_one({"id": "je_1", "number": "JE-1", "status": "posted", "entity_id": CT, "total_debit": 5000.0,
                                   "lines": [{"account_code": "1-1300", "debit": 5000.0, "credit": 0}, {"account_code": "2-1150", "debit": 0, "credit": 5000.0}]})
    DB.rfid_print_jobs.insert_one({"id": "job_1", "job_number": "PRJ-1", "items": [{"status": "queued", "label": {"sku": "CT-WV26000004-L-GST-001-A"}}]})


def _semua(koleksi=UTUH + DITULIS):
    return {k: sorted(({x: v for x, v in d.items()} for d in DB[k].find({})), key=lambda d: str(d["_id"])) for k in koleksi}


def _tanpa_waktu(d):
    """Dua jalan yang sama menulis waktu dan nomor jalan yang berbeda; isinya harus sama."""
    if isinstance(d, dict):
        return {k: _tanpa_waktu(v) for k, v in d.items() if k not in ("updated_at", "at", "selesai", "batch", "sejak")}
    return [_tanpa_waktu(x) for x in d] if isinstance(d, list) else d


HASIL = {}


@pytest.fixture(autouse=True)
def folder_hasil(tmp_path):
    """Berkas rincian alatnya ditulis ke folder uji, bukan ke pohon repo."""
    HASIL["folder"] = str(tmp_path)


def _alat(*perintah, mati=0):
    if "--keluaran" not in perintah:
        perintah = (*perintah, "--keluaran", HASIL["folder"])
    env = {**os.environ, "DB_NAME": NAMA, "KN_UJI_MATI_SEBELUM_TULIS": str(mati)}
    kode = ("import os, sys; sys.path.insert(0, %r); from pymongo import monitoring as m\n"
            "n, batas = [0], int(os.environ['KN_UJI_MATI_SEBELUM_TULIS'])\n"
            "class L(m.CommandListener):\n"
            "    def started(self, e):\n"
            "        if e.command_name in ('update', 'insert', 'delete', 'findAndModify'):\n"
            "            n[0] += 1\n"
            "            if batas and n[0] == batas: os._exit(9)\n"
            "    def succeeded(self, e): pass\n"
            "    def failed(self, e): pass\n"
            "m.register(L())\n"
            "import runpy; from scripts import varian_pemasok as v; k = v.main(sys.argv[1:]); print('TULISAN', n[0]); sys.exit(k)" % str(BACKEND))
    return subprocess.run([sys.executable, "-c", kode, *perintah], cwd=BACKEND, env=env, capture_output=True, text=True, timeout=300)


@pytest.fixture(scope="module", autouse=True)
def database_uji():
    yield
    KLIEN.drop_database(NAMA)


@pytest.fixture
def isi():
    _isi()
    return _semua()


def _kembalikan(awal):
    for k in set(DB.list_collection_names()) - set(awal):
        if not k.startswith("system."):
            DB[k].delete_many({})
    for k, rows in awal.items():
        DB[k].delete_many({})
        if rows:
            DB[k].insert_many(rows)


# ─── rencana ─────────────────────────────────────────────────────────────────────────────────────────────────────────

def test_rencana_hanya_membaca(isi, tmp_path):
    h = _alat("--rencana", "--keluaran", str(tmp_path))
    assert h.returncode == 0 and "TULISAN 0" in h.stdout, h.stdout + h.stderr
    assert _semua() == isi, "rencana tidak menulis apa pun"
    r = json.loads((tmp_path / "rencana.json").read_text())
    a = {x["id"]: x for x in r["artikel"]}
    assert (a[CERUTY]["kode"], a[CERUTY]["kode_pendek"], len(a[CERUTY]["varian"]), a[CERUTY]["jumlah_roll"], a[CERUTY]["masalah"]) == \
        ("CT-WV26000004-L-GST", "CT-WV26000004", 31, 215, [])
    assert a["tpl_beda"]["masalah"] == ["KODE_SINGKAT_BEDA"]
    assert r["ringkasan"]["artikel_kode_format_lama"] == 2 and "tpl_lama" not in a
    # Barang campur: hanya PO yang sah dan pemasoknya beda; PO batal dan nama yang diketik sama tidak dihitung.
    assert [c["id"] for c in r["campur"]] == [f"prod_{CERUTY}_5_A"] and "Suritex" in r["campur"][0]["pernah_dari"]
    # Perusahaan yang sama di dua PT, dari nama walau tulisannya beda.
    assert {k["id"] for k in r["pemasok_kembar"]} == {"sup_gst", "sup_gst_kf"}
    # Kain mirip hanya didaftar, putusannya kosong (V3).
    pasangan = {frozenset((m["id_1"], m["id_2"])) for m in r["artikel_mirip"]}
    assert {frozenset((CERUTY, "tpl_ultra")), frozenset((CERUTY, "tpl_ul"))} <= pasangan and all(m["putusan_md"] == "" for m in r["artikel_mirip"])
    from openpyxl import load_workbook
    wb = load_workbook(tmp_path / "rencana.xlsx")
    assert wb.sheetnames == ["Ringkasan", "Artikel", "Varian", "Kode format lama", "Pemasok antar-PT", "Barang campur", "Artikel mirip"]


# ─── dijalankan, diulang, dibalik ────────────────────────────────────────────────────────────────────────────────────

def test_dijalankan_dua_kali_sama_lalu_dibalik_persis(isi, tmp_path):
    from services import varian_pemasok_service as vps
    assert _alat("--terapkan").returncode == 2, "tanpa --backup-ok ditolak"
    assert _alat("--hitung", str(tmp_path / "sebelum.json")).returncode == 0
    h = _alat("--terapkan", "--backup-ok", "--keluaran", str(tmp_path))
    assert h.returncode == 0, h.stdout + h.stderr
    kini = _semua()
    assert {k: kini[k] for k in UTUH} == {k: isi[k] for k in UTUH}, "stok, tag, label, dokumen, dan jurnal tidak disentuh"
    assert _alat("--banding", str(tmp_path / "sebelum.json")).returncode == 0
    t = DB.product_templates.find_one({"id": CERUTY})
    assert (t["sku_prefix"], t["kode_lama"], t["kode_baru"]) == ("CT-WV26000004", ["CT-WV26000004-L-GST"], True)
    assert not {"supplier_id", "supplier", "origin", "saga_lock"} & set(t)
    assert [(e["identitas"], e["kode"], e["asal"], e["nomor"]) for e in t["pemasok"]] == [("sup_gst", "GST", "lokal", 1)]
    lama = {p["id"]: p for p in isi["products"]}
    for p in DB.products.find({"template_id": CERUTY}):
        asal = lama[p["id"]]
        assert (p["sku"], p["name"], p["price"], p["variant_label"], p["variant_attrs"]) == tuple(asal[k] for k in ("sku", "name", "price", "variant_label", "variant_attrs"))
        assert p["variant_options"] == {**asal["variant_options"], "supplier": "sup_gst"} and p["variant_key"] != asal["variant_key"]
        assert p["versi_pemasok"] == 1 and p["kelompok_jual"] == f"{CERUTY}:{p['nomor_warna']:03d}"
        assert bool(p.get("pemasok_campur")) == (p["id"] == f"prod_{CERUTY}_5_A")
    # Salinan kode artikel di tempat lain.
    ul = DB.product_templates.find_one({"id": "tpl_ul"})
    assert ul["base_fabric_sku_prefix"] == "CT-WV26000004" == ul["base_fabric_alts"][0]["sku_prefix"] == DB.products.find_one({"id": "prod_tpl_ul_1_A"})["base_fabric_sku_prefix"]
    assert [x["target_code"] for x in DB.incentive_rates.find({}).sort("id", 1)] == ["CT-WV26000004", "CT-WV26000004-L-GST-001-A"]
    assert DB.product_templates.find_one({"id": "tpl_grup"})["pemasok"][0]["identitas"] == f"grp:{KF}"
    assert DB.product_templates.find_one({"id": "tpl_beda"})["sku_prefix"] == "CT-WV26000007-L-BDK", "yang bermasalah dilewati utuh"
    assert _jalan(vps.periksa_data()) == []
    # Diulang: tidak ada yang berubah.
    h = _alat("--terapkan", "--backup-ok", "--keluaran", str(tmp_path))
    assert h.returncode == 0 and '"dipindahkan": 0' in h.stdout, h.stdout
    assert _semua() == kini
    # Dibalik: persis seperti semula, termasuk waktu ubahnya.
    for tid in (CERUTY, "tpl_ultra", "tpl_ul", "tpl_grup", "tpl_kosong"):
        h = _alat("--batalkan", tid, "--backup-ok")
        assert h.returncode == 0, h.stdout + h.stderr
    assert _semua() == isi


def test_langkah_a_saja_lalu_b(isi):
    from services import varian_pemasok_migrasi as vpm
    assert _alat("--terapkan", "--backup-ok", "--langkah", "A", "--artikel", CERUTY).returncode == 0
    t = DB.product_templates.find_one({"id": CERUTY})
    assert t["sku_prefix"] == "CT-WV26000004-L-GST" and t["pemasok"] and vpm.tahap(t) == "A"
    # Di antara A dan B: pemasok lain tidak bisa masuk, karena kodenya masih memuat pemasok pertama.
    from services import varian_pemasok_service as vps
    with pytest.raises(Exception) as e:
        _jalan(vps.pilih(t, supplier_id="sup_srt"))
    assert e.value.detail["code"] == "ARTIKEL_KODE_PANJANG"
    assert _alat("--terapkan", "--backup-ok", "--langkah", "B", "--artikel", CERUTY).returncode == 0
    assert DB.product_templates.find_one({"id": CERUTY})["sku_prefix"] == "CT-WV26000004"
    assert _alat("--batalkan", CERUTY, "--backup-ok", "--langkah", "A").returncode == 3, "A tidak bisa dibalik selagi kodenya pendek"
    assert _alat("--batalkan", CERUTY, "--backup-ok").returncode == 0
    assert _semua() == isi


def test_mati_di_setiap_tulisan_lalu_dilanjutkan(isi, tmp_path):
    """Artikel kecil yang memuat semua jenis tulisannya (varian, kain dasar, tarif): dimatikan sebelum tulisan ke-1, ke-2, … sampai terakhir."""
    tid = "tpl_ul"
    DB.incentive_rates.insert_one({"id": "tarif_ul", "template_id": tid, "product_id": "", "target_code": "CT-WV26000002-L-BAG"})
    DB.product_templates.update_one({"id": "tpl_ultra"}, {"$set": {"base_fabric_template_id": tid, "base_fabric_sku_prefix": "CT-WV26000002-L-BAG",
                                                                   "base_fabric_alts": [{"template_id": tid, "sku_prefix": "CT-WV26000002-L-BAG"}]}})
    _varian(tid, 2, "BW")
    awal = _semua()
    for perintah, mulai in ((("--terapkan", "--backup-ok", "--artikel", tid, "--keluaran", str(tmp_path)), awal), (("--batalkan", tid, "--backup-ok"), None)):
        if mulai is None:
            mulai = _semua()
        h = _alat(*perintah)
        assert h.returncode == 0, h.stdout + h.stderr
        banyak = int(h.stdout.rsplit("TULISAN", 1)[1])
        utuh = _tanpa_waktu(_semua())
        assert banyak >= 8, banyak
        for n in range(1, banyak + 1):
            _kembalikan(mulai)
            h = _alat(*perintah, mati=n)
            assert h.returncode == 9, (n, h.stdout, h.stderr)
            tengah = _semua(UTUH)
            assert tengah == {k: mulai[k] for k in UTUH}, n
            h = _alat(*perintah, "--ambil-alih")
            assert h.returncode == 0, (perintah[0], n, h.stdout, h.stderr)
            assert _tanpa_waktu(_semua()) == utuh, (perintah[0], n)
            assert not DB.product_templates.count_documents({"saga_lock": {"$exists": True}}), n


def test_penyapu_meneruskan_yang_mati(isi):
    """Tanpa menjalankan alatnya lagi: penyapu pekerjaan terhenti menyelesaikannya."""
    from services import niat
    assert _alat("--terapkan", "--backup-ok", "--artikel", CERUTY, mati=12).returncode == 9
    t = DB.product_templates.find_one({"id": CERUTY})
    assert t["saga_lock"]["action"] == "pindah_pemasok_varian" and t["saga_lock"]["niat"]["langkah"] == "AB"
    DB.product_templates.update_one({"id": CERUTY}, {"$set": {"saga_lock.started_at": "2026-12-22T03:00:00+00:00"}})   # sudah lama terhenti
    _jalan(niat.lanjutkan_kunci("product_templates", CERUTY))
    t = DB.product_templates.find_one({"id": CERUTY})
    assert t["sku_prefix"] == "CT-WV26000004" and "saga_lock" not in t
    assert DB.products.count_documents({"template_id": CERUTY, "variant_options.supplier": "sup_gst"}) == 31


def test_stok_berubah_di_tengah_dibalik_sendiri(isi, monkeypatch):
    """INV-VP-02: satu roll terjual tepat di tengah pemindahan → berhenti, dan artikelnya kembali seperti semula."""
    from services import kode_migrasi_service as kms
    from services import varian_pemasok_migrasi as vpm
    asli = kms._salinan_induk

    async def _terjual(tid, kode):
        DB.inventory_rolls.update_one({"id": f"roll_prod_{CERUTY}_1_A_0"}, {"$set": {"length_remaining": 1.0}})
        return await asli(tid, kode)
    monkeypatch.setattr(kms, "_salinan_induk", _terjual)
    h = _jalan(vpm.terapkan([CERUTY], backup_ok=True))
    assert h["ringkasan"]["dipindahkan"] == 0 and [x["id"] for x in h["kembali"]] == [CERUTY] and "roll per barang" in h["kembali"][0]["sebab"], h
    kini = _semua(DITULIS)
    assert kini == {k: isi[k] for k in DITULIS}


# ─── sesudah dipindahkan ─────────────────────────────────────────────────────────────────────────────────────────────

def test_dibalik_ditolak_bila_sudah_ada_pemasok_kedua(isi):
    from services import varian_pemasok_service as vps
    assert _alat("--terapkan", "--backup-ok", "--artikel", CERUTY).returncode == 0
    aktor = {"id": "u", "name": "Uji", "role": "admin"}
    with pytest.raises(Exception) as e:   # sakelar bawaannya mati
        _jalan(vps.pastikan(CERUTY, "MAUVE", "A", "sup_srt", actor=aktor, entity_id=CT))
    assert e.value.detail["code"] == "PEMASOK_KEDUA_BELUM_DIBUKA"
    DB.system_settings.insert_one({"scope": CT, "katalog": {"pemasok_kedua": True}})
    baru = _jalan(vps.pastikan(CERUTY, "MAUVE", "A", "sup_srt", actor=aktor, entity_id=CT))["produk"]
    assert baru["sku"] == "CT-WV26000004-L-SRT-005-A" and baru["kelompok_jual"] == f"{CERUTY}:005"
    sebelum = _semua()
    h = _alat("--batalkan", CERUTY, "--backup-ok")
    assert h.returncode == 3 and "Suritex" in h.stderr, h.stderr
    assert _semua() == sebelum


def test_dibalik_sesudah_ada_varian_baru_dari_pemasok_yang_sama(isi):
    """Barang tetap bertambah sesudah pemindahan: varian baru Gistex ikut disesuaikan ke bentuk lama, dan bentuknya sama dengan yang lahir di kode lama."""
    from services import product_template_service as pts
    aktor = {"id": "u", "name": "Uji", "role": "admin"}
    assert _alat("--terapkan", "--backup-ok", "--artikel", CERUTY).returncode == 0
    t = DB.product_templates.find_one({"id": CERUTY}, {"_id": 0})
    _jalan(pts.update_template(CERUTY, {"axes": [{**t["axes"][0], "options": [*t["axes"][0]["options"], {"label": "WARNA BARU"}]}, t["axes"][1]]}))
    t = DB.product_templates.find_one({"id": CERUTY}, {"_id": 0})
    h = _jalan(pts.generate_variants(CERUTY, {"axes": [{**t["axes"][0], "options": t["axes"][0]["options"][-1:]}, {**t["axes"][1], "options": t["axes"][1]["options"][:1]}]}, actor=aktor))
    assert h["variants"][0]["sku"] == "CT-WV26000004-L-GST-030-A" and h["variants"][0]["supplier_id"] == "sup_gst"
    DB.products.update_one({"id": f"prod_{CERUTY}_4_A"}, {"$set": {"price": 25000, "updated_at": "2026-12-29T00:00:00+00:00"}})   # diubah sesudahnya
    assert _alat("--batalkan", CERUTY, "--backup-ok").returncode == 0
    t = DB.product_templates.find_one({"id": CERUTY})
    assert t["sku_prefix"] == "CT-WV26000004-L-GST" and t["supplier_id"] == "sup_gst" and "pemasok" not in t and not DB.pindah_pemasok.count_documents({})
    p = DB.products.find_one({"sku": "CT-WV26000004-L-GST-030-A"})
    assert "supplier" not in p["variant_options"] and not {"kelompok_jual", "versi_pemasok"} & set(p) and p["supplier_id"] == "sup_gst"
    diubah = DB.products.find_one({"id": f"prod_{CERUTY}_4_A"})
    lama = next(x for x in isi["products"] if x["id"] == diubah["id"])
    assert diubah["price"] == 25000 and {k: v for k, v in diubah.items() if k not in ("price", "updated_at")} == {k: v for k, v in lama.items() if k not in ("price", "updated_at")}


def test_dua_jalan_bersamaan(isi):
    """Dua orang menjalankan alatnya bersamaan: tiap artikel dikerjakan sekali, tidak ada yang rusak."""
    env = {**os.environ, "DB_NAME": NAMA}
    p = [subprocess.Popen([sys.executable, "scripts/varian_pemasok.py", "--terapkan", "--backup-ok", "--keluaran", HASIL["folder"]], cwd=BACKEND, env=env, stdout=subprocess.PIPE,
                          stderr=subprocess.STDOUT, text=True) for _ in range(2)]
    keluaran = [x.communicate(timeout=300)[0] for x in p]
    assert all(x.returncode in (0, 1) for x in p), keluaran
    _alat("--terapkan", "--backup-ok")
    from services import varian_pemasok_service as vps
    assert _jalan(vps.periksa_data()) == []
    assert DB.product_templates.count_documents({"kode_baru": True}) == 5 and not DB.product_templates.count_documents({"saga_lock": {"$exists": True}})
    kini = _semua(UTUH)
    assert kini == {k: isi[k] for k in UTUH}


# ─── satu perusahaan di buku dua PT ──────────────────────────────────────────────────────────────────────────────────

def test_pemasok_antar_pt_memakai_satu_identitas(isi):
    from services import kode_produk_service as kps
    h = _alat("--tautkan", "sup_gst", "sup_gst_kf", "--backup-ok")
    assert h.returncode == 0, h.stdout + h.stderr
    s = DB.suppliers.find_one({"id": "sup_gst_kf"})
    assert (s["identitas_bersama"], s["kode_singkat"]) == ("sup_gst", "GST") and kps.identitas_pemasok(s) == "sup_gst"
    assert _alat("--tautkan", "sup_gst", "sup_gst_kf", "--backup-ok").returncode == 0, "aman diulang"
    assert _alat("--terapkan", "--backup-ok", "--artikel", CERUTY).returncode == 0
    # Gistex dari buku Kanda = pemasok yang sama: tidak menjadi varian kedua.
    t = DB.product_templates.find_one({"id": CERUTY}, {"_id": 0})
    from services import varian_pemasok_service as vps
    assert _jalan(vps.pilih(t, supplier_id="sup_gst_kf"))["nomor"] == 1
    # Yang kodenya sudah dipakai barang tidak bisa diganti identitasnya.
    h = _alat("--tautkan", "sup_gst_kf", "sup_srt", "--backup-ok")
    assert h.returncode == 1 and "sudah dipakai" in h.stderr, h.stderr
    h = _alat("--lepaskan", "sup_gst_kf", "--backup-ok")
    assert h.returncode == 0, h.stderr
    s = DB.suppliers.find_one({"id": "sup_gst_kf"})
    assert "identitas_bersama" not in s and s["kode_singkat"] == ""
