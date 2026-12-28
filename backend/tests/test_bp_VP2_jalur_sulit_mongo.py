"""VP-2 — jalur sulit alat pemindahan artikel, di MongoDB ASLI: yang diubah orang sesudah pemindahan, artikel yang tidak rapi, dua artikel berkode pendek sama, alat yang
mati di tengah, dan pembatalan semua artikel. Data dan pembantunya sama dengan `test_bp_VP2_migrasi_mongo.py`.

    DB_NAME=kn_uji_vp2 python -m pytest backend/tests/test_bp_VP2_jalur_sulit_mongo.py -n 0 -q
"""
import copy
import json

import pytest
from test_bp_VP2_migrasi_mongo import (CERUTY, CT, DB, DITULIS, HASIL, UTUH, _alat, _artikel, _jalan, _kembalikan, _semua, _tanpa_waktu,  # noqa: F401
                                       _varian, database_uji, folder_hasil, isi)

SEMUA = (CERUTY, "tpl_ultra", "tpl_ul", "tpl_grup", "tpl_kosong")
LAMA = {"base_fabric_template_id": "tpl_lama", "base_fabric_name": "BAMBU KNIT", "base_fabric_sku_prefix": "KNKNT0008"}
NANTI = "2026-12-29T00:00:00+00:00"


def _tpl(tid):
    return DB.product_templates.find_one({"id": tid}, {"_id": 0})


def _rencana():
    h = _alat("--rencana")
    assert h.returncode == 0, h.stderr
    from pathlib import Path
    return json.loads((Path(HASIL["folder"]) / "rencana.json").read_text())


def _hasil():
    from pathlib import Path
    return json.loads(sorted(Path(HASIL["folder"]).glob("hasil_*.json"))[-1].read_text())


def _rapi():
    from services import varian_pemasok_service as vps
    assert _jalan(vps.periksa_data()) == []
    assert not DB.product_templates.count_documents({"saga_lock": {"$exists": True}})


# ─── yang diubah orang sesudah pemindahan ─────────────────────────────────────────────────────────────────────────────

def test_yang_diganti_orang_dibiarkan_dan_disebut(isi):
    """Kain dasar, kain pengganti, tarif, dan spesifikasi yang sudah diarahkan orang ke artikel lain tidak ditimpa kode CERUTY yang lama; yang lahir sesudahnya mengikuti."""
    assert _alat("--terapkan", "--backup-ok").returncode == 0
    alts = [{"template_id": "tpl_lama", "name": "BAMBU KNIT", "sku_prefix": "KNKNT0008"}]
    DB.product_templates.update_one({"id": "tpl_ul"}, {"$set": {**LAMA, "base_fabric_alts": alts, "updated_at": NANTI}})
    DB.products.update_one({"id": "prod_tpl_ul_1_A"}, {"$set": {**LAMA, "updated_at": NANTI}})
    DB.incentive_rates.update_one({"id": "tarif_1"}, {"$set": {"template_id": "tpl_ultra", "target_code": "CT-WV26000003"}})
    DB.md_specs.update_one({"id": "spec_1"}, {"$set": LAMA})
    DB.incentive_rates.insert_one({"id": "tarif_baru", "template_id": CERUTY, "product_id": "", "target_code": "CT-WV26000004"})
    DB.product_templates.update_one({"id": "tpl_grup"}, {"$set": {"base_fabric_alts": [{"template_id": CERUTY, "sku_prefix": "CT-WV26000004"}]}})
    h = _alat("--batalkan", CERUTY, "--backup-ok")
    assert h.returncode == 0, h.stdout + h.stderr
    ul = _tpl("tpl_ul")
    assert {k: ul[k] for k in LAMA} == LAMA and ul["base_fabric_alts"] == alts
    p = DB.products.find_one({"id": "prod_tpl_ul_1_A"})
    assert {k: p[k] for k in LAMA} == LAMA
    assert DB.incentive_rates.find_one({"id": "tarif_1"})["target_code"] == "CT-WV26000003"
    assert DB.md_specs.find_one({"id": "spec_1"})["base_fabric_sku_prefix"] == "KNKNT0008"
    assert DB.incentive_rates.find_one({"id": "tarif_baru"})["target_code"] == "CT-WV26000004-L-GST"
    assert _tpl("tpl_grup")["base_fabric_alts"][0]["sku_prefix"] == "CT-WV26000004-L-GST"
    assert "dibiarkan" in h.stdout and "CERUTY UL" in h.stdout and "tarif_1" in h.stdout and "spec_1" in h.stdout, h.stdout
    # Yang tidak disentuh orang kembali.
    assert _tpl("tpl_ultra")["base_fabric_alts"][0]["sku_prefix"] == "CT-WV26000004-L-GST"


@pytest.mark.parametrize("urut", [SEMUA, SEMUA[::-1], ("tpl_ul", CERUTY, "tpl_kosong", "tpl_ultra", "tpl_grup")])
def test_dibatalkan_satu_per_satu_dalam_urutan_apa_pun(isi, urut):
    assert _alat("--terapkan", "--backup-ok").returncode == 0
    for tid in urut:
        h = _alat("--batalkan", tid, "--backup-ok")
        assert h.returncode == 0, h.stdout + h.stderr
    assert _semua() == isi


def test_dibatalkan_semua_sekaligus(isi):
    assert _alat("--terapkan", "--backup-ok").returncode == 0
    tanda = DB.migrations.find_one({"id": "pindah_pemasok_varian"})
    assert tanda and tanda["artikel"] == 5, "keadaannya tertulis di basis data"
    assert _alat("--batalkan-semua").returncode == 2, "tanpa --backup-ok ditolak"
    h = _alat("--batalkan-semua", "--backup-ok")
    assert h.returncode == 0 and "aman" in h.stdout.lower(), h.stdout + h.stderr
    assert _semua() == isi and not DB.migrations.count_documents({"id": "pindah_pemasok_varian"})


def test_dibatalkan_semua_menyebut_yang_tidak_bisa(isi):
    from services import varian_pemasok_service as vps
    assert _alat("--terapkan", "--backup-ok").returncode == 0
    DB.system_settings.insert_one({"scope": CT, "katalog": {"pemasok_kedua": True}})
    _jalan(vps.pastikan(CERUTY, "MAUVE", "A", "sup_srt", actor={"id": "u", "name": "Uji", "role": "admin"}, entity_id=CT))
    h = _alat("--batalkan-semua", "--backup-ok")
    assert h.returncode == 1 and "Suritex" in h.stdout and "belum aman" in h.stdout.lower(), h.stdout + h.stderr
    assert [t["id"] for t in DB.product_templates.find({"pemasok": {"$exists": True}})] == [CERUTY], "yang lain tetap dikembalikan"
    assert DB.migrations.find_one({"id": "pindah_pemasok_varian"})["artikel"] == 1
    _rapi()


# ─── dua artikel yang memendek menjadi kode yang sama ─────────────────────────────────────────────────────────────────

def _dua_kembar():
    _artikel("tpl_k1", "KEMBAR SATU", "CT-WV26000013-L-GST", "sup_gst", ["PUTIH"])
    _varian("tpl_k1", 1, "PUTIH")
    _artikel("tpl_k2", "KEMBAR DUA", "CT-WV26000013-L-SRT", "sup_srt", ["PUTIH"])
    _varian("tpl_k2", 1, "PUTIH")
    return {k: DB[k].find_one({f: v}) for k, f, v in (("product_templates", "id", "tpl_k1"), ("products", "template_id", "tpl_k1"))}


def test_dua_artikel_berkode_pendek_sama_dilewati_utuh(isi):
    _dua_kembar()
    sebelum = _semua()
    a = {x["id"]: x for x in _rencana()["artikel"]}
    assert a["tpl_k1"]["masalah"] == a["tpl_k2"]["masalah"] == ["KODE_PENDEK_BENTROK"]
    assert "KEMBAR DUA" in a["tpl_k1"]["ket"][0] and "KEMBAR SATU" in a["tpl_k2"]["ket"][0]
    h = _alat("--terapkan", "--backup-ok")
    assert h.returncode == 0 and '"dipindahkan": 5' in h.stdout, h.stdout + h.stderr
    kini = _semua()
    for k in ("product_templates", "products"):
        utuh = lambda rows: [d for d in rows if (d.get("template_id") or d["id"]) in ("tpl_k1", "tpl_k2")]  # noqa: E731
        assert utuh(kini[k]) == utuh(sebelum[k])
    assert _alat("--terapkan", "--backup-ok", "--artikel", "tpl_k2").returncode == 0 and _tpl("tpl_k2")["sku_prefix"] == "CT-WV26000013-L-SRT"
    _rapi()


def test_kode_pendek_terpakai_di_tengah_dikembalikan(isi):
    """Kembarannya baru dipindahkan orang lain sesudah rencananya dibaca: indeks uniknya menolak, dan artikel ini kembali utuh, tidak terkunci."""
    from services import varian_pemasok_migrasi as vpm
    m = _jalan(vpm._muat_master())
    _dua_kembar()
    DB.product_templates.update_one({"id": "tpl_k2"}, {"$set": {"sku_prefix": "CT-WV26000013", "kode_baru": True}})
    sebelum = _semua()
    with pytest.raises(ValueError, match="CT-WV26000013"):
        _jalan(vpm.pindahkan("tpl_k1", m=m))
    kini = _semua()
    assert kini == sebelum and "saga_lock" not in _tpl("tpl_k1")


# ─── satu artikel tidak rapi tidak mengganggu yang lain ───────────────────────────────────────────────────────────────

KOTOR = {
    "tpl_spasi": ({"sku_prefix": " CT-WV26000018-L-GST "}, {}),
    "tpl_vspasi": ({}, {"sku": "CT-WV26000019-L-GST-001-A "}),
    "tpl_mutu": ({}, {"grade": "B"}),
    "tpl_nowarna": ({}, {"variant_options": {"grade": "A"}, "variant_attrs": {"grade": "A"}, "color": ""}),
    "tpl_nomor": ({}, {"sku": "CT-WV26000019-L-GST-01-A"}),
}


def _kotor():
    for i, (tid, (t, p)) in enumerate(KOTOR.items()):
        _artikel(tid, tid.upper(), f"CT-WV2600002{i}-L-GST", "sup_gst", ["PUTIH"])
        v = _varian(tid, 1, "PUTIH")
        DB.product_templates.update_one({"id": tid}, {"$set": {k: x.replace("26000018", f"2600002{i}") for k, x in t.items()}})
        DB.products.update_one({"id": v["id"]}, {"$set": {k: x.replace("26000019", f"2600002{i}") if k == "sku" else x for k, x in p.items()}})


def test_artikel_tidak_rapi_dilewati_yang_lain_tetap_jalan(isi):
    _kotor()
    sebelum = _semua()
    r = _rencana()
    a = {x["id"]: x for x in r["artikel"]}
    for tid in KOTOR:
        assert a[tid]["masalah"], (tid, "disebut di rencana")
    h = _alat("--terapkan", "--backup-ok")
    assert h.returncode == 0 and '"dipindahkan": 5' in h.stdout and "STOK ATAU NILAI BEDA" not in h.stdout, h.stdout + h.stderr
    kini = _semua()
    for k in ("product_templates", "products"):
        utuh = lambda rows: [d for d in rows if (d.get("template_id") or d["id"]) in KOTOR]  # noqa: E731
        assert utuh(kini[k]) == utuh(sebelum[k])
    assert {x["id"] for x in _hasil()["dilewati"]} >= set(KOTOR)
    _rapi()


def test_artikel_yang_baru_ketahuan_tidak_rapi_dikembalikan_sendiri(isi, monkeypatch):
    """Diubah orang di antara rencana dan pemindahannya: hanya artikel itu yang kembali, dan sebabnya bukan "stok beda"."""
    from services import varian_pemasok_migrasi as vpm
    asli = vpm._langkah_b

    async def _dirusak(tpl, batch):
        t = await asli(tpl, batch)
        if tpl["id"] == "tpl_ultra":
            DB.products.update_one({"id": "prod_tpl_ultra_1_A"}, {"$set": {"grade": "B"}})
        return t
    monkeypatch.setattr(vpm, "_langkah_b", _dirusak)
    h = _jalan(vpm.terapkan(backup_ok=True))
    assert h["ringkasan"]["dipindahkan"] == 4 and not h["kembali"] and not h["berubah_di_luar"], h["ringkasan"]
    assert [g["id"] for g in h["gagal"]] == ["tpl_ultra"] and "tidak rapi" in h["gagal"][0]["sebab"] and "stok" not in h["gagal"][0]["sebab"].lower()
    assert _tpl("tpl_ultra")["sku_prefix"] == "CT-WV26000003-L-SRT" and "saga_lock" not in _tpl("tpl_ultra")


# ─── kantor tetap bekerja selagi alatnya berjalan ─────────────────────────────────────────────────────────────────────

def _banyak(n):
    for i in range(n):
        _artikel(f"tpl_b{i:02d}", f"KAIN {i}", f"CT-WV260001{i:02d}-L-GST", "sup_gst", ["PUTIH"])
        _varian(f"tpl_b{i:02d}", 1, "PUTIH")


@pytest.mark.parametrize("tersentuh", [False, True])
def test_pesanan_masuk_di_tengah_hanya_menahan_artikel_yang_tersentuh(isi, monkeypatch, tersentuh):
    """Satu pesanan masuk selagi puluhan artikel dipindahkan. Kainnya sudah selesai dipindahkan → tidak ada yang kembali; sedang dipindahkan → hanya
    artikel itu yang kembali. Yang lain selesai, dan perubahan di luarnya disebut."""
    from services import varian_pemasok_migrasi as vpm
    _banyak(24)
    asli, pemicu = vpm._langkah_b, CERUTY if tersentuh else "tpl_b12"   # tpl_b12 dikerjakan jauh sesudah CERUTY

    async def _ada_pesanan(tpl, batch):
        t = await asli(tpl, batch)
        if tpl["id"] == pemicu:
            DB.sales_orders.insert_one({"id": "so_tengah", "number": "CST/SO-1", "status": "reserved", "items": [{"product_id": f"prod_{CERUTY}_1_A", "quantity": 10}]})
            DB.inventory_balances.update_one({"product_id": f"prod_{CERUTY}_1_A"}, {"$set": {"reserved_qty": 10}})
        return t
    monkeypatch.setattr(vpm, "_langkah_b", _ada_pesanan)
    h = _jalan(vpm.terapkan(backup_ok=True))
    assert h["ringkasan"]["dipindahkan"] == 29 - tersentuh and [x["id"] for x in h["kembali"]] == [CERUTY] * tersentuh, h["ringkasan"]
    assert any("sales_orders" in x for x in h["berubah_di_luar"]) and [x["id"] for x in h["tertinggal"]] == [CERUTY] * tersentuh + ["tpl_beda"]
    assert (_tpl(CERUTY)["sku_prefix"] == "CT-WV26000004-L-GST") == tersentuh and DB.sales_orders.find_one({"id": "so_tengah"})["status"] == "reserved"
    _rapi()
    if tersentuh:   # jalan berikutnya hanya mengerjakan yang tertinggal
        monkeypatch.setattr(vpm, "_langkah_b", asli)
        h = _jalan(vpm.terapkan(backup_ok=True))
        assert h["ringkasan"]["dipindahkan"] == 1 and not h["kembali"] and not h["berubah_di_luar"], h["ringkasan"]


# ─── mati di tengah ───────────────────────────────────────────────────────────────────────────────────────────────────

def test_mati_di_tengah_bisa_langsung_dibatalkan(isi):
    """Dimatikan sebelum setiap tulisan, lalu `--batalkan --ambil-alih`: kembali persis, tanpa meneruskannya dulu."""
    tid = "tpl_ul"
    DB.incentive_rates.insert_one({"id": "tarif_ul", "template_id": tid, "product_id": "", "target_code": "CT-WV26000002-L-BAG"})
    _varian(tid, 2, "BW")
    awal = _semua()
    h = _alat("--terapkan", "--backup-ok", "--artikel", tid)
    banyak = int(h.stdout.rsplit("TULISAN", 1)[1])
    for n in range(1, banyak + 1):
        _kembalikan(awal)
        assert _alat("--terapkan", "--backup-ok", "--artikel", tid, mati=n).returncode == 9, n
        h = _alat("--batalkan", tid, "--backup-ok", "--ambil-alih")
        assert h.returncode == 0, (n, h.stdout, h.stderr)
        assert _semua() == awal, n
        assert "saga_lock" not in _tpl(tid), n


def test_pesan_sesudah_mati_menyebut_langkahnya(isi):
    from services import niat
    assert _alat("--terapkan", "--backup-ok", "--artikel", CERUTY, mati=20).returncode == 9
    for perintah in (("--batalkan", CERUTY), ("--terapkan", "--artikel", CERUTY)):
        h = _alat(*perintah, "--backup-ok")
        teks = h.stdout + h.stderr
        assert h.returncode in (1, 3) and "Kunci Saga" not in teks, teks
        assert f"--terapkan --artikel {CERUTY} --backup-ok --ambil-alih" in teks and f"--batalkan {CERUTY} --backup-ok --ambil-alih" in teks, teks
    # Kunci Saga: artikel setengah jalan tidak boleh dilepas begitu saja, tetapi yang belum tertulis apa pun boleh.
    assert "setengah" in _jalan(niat.alasan_jangan_lepas("product_templates", CERUTY))
    assert _alat("--batalkan", CERUTY, "--backup-ok", "--ambil-alih").returncode == 0 and _semua() == isi
    DB.product_templates.update_one({"id": CERUTY}, {"$set": {"saga_lock": {"action": "pindah_pemasok_varian", "token": "x", "started_at": NANTI, "niat": {"langkah": "AB"}}}})
    assert _jalan(niat.alasan_jangan_lepas("product_templates", CERUTY)) == ""


def test_yang_setengah_jalan_tidak_pernah_terlepas(isi):
    """Pembatalannya ditolak (pilihan variannya terlanjur dirusak): artikelnya tetap terkunci, bukan terlepas dalam keadaan separuh."""
    from services import niat
    assert _alat("--terapkan", "--backup-ok", "--artikel", CERUTY, mati=20).returncode == 9
    p = DB.products.find_one({"template_id": CERUTY, "variant_options.supplier": {"$exists": True}})
    rusak = {"variant_options": {"supplier": "sup_gst", "grade": "A"}, "variant_attrs": {"grade": "A"}, "color": ""}
    DB.products.update_one({"id": p["id"]}, {"$set": rusak})
    for perintah in (("--batalkan", CERUTY), ("--batalkan-semua",)):
        h = _alat(*perintah, "--backup-ok", "--ambil-alih")
        assert h.returncode in (1, 3) and p["sku"] in h.stdout + h.stderr, h.stdout + h.stderr
        assert "saga_lock" in _tpl(CERUTY) and "setengah" in _jalan(niat.alasan_jangan_lepas("product_templates", CERUTY))
    DB.products.update_one({"id": p["id"]}, {"$set": {k: p[k] for k in rusak}})
    assert _alat("--batalkan", CERUTY, "--backup-ok", "--ambil-alih").returncode == 0 and _semua() == isi


def test_belum_aman_selama_sakelarnya_menyala(isi):
    """Artikel baru akan lahir berkode pendek lagi begitu dibuat: sakelarnya dimatikan dulu."""
    assert _alat("--terapkan", "--backup-ok", "--artikel", CERUTY).returncode == 0
    DB.system_settings.insert_one({"scope": CT, "katalog": {"pemasok_kedua": True}})
    h = _alat("--batalkan-semua", "--backup-ok")
    assert h.returncode == 1 and "BELUM AMAN" in h.stdout and "Cipta Sandang" in h.stdout, h.stdout
    DB.system_settings.delete_many({})
    assert _alat("--batalkan-semua", "--backup-ok").returncode == 0 and _semua() == isi


def test_pembatalan_yang_mati_diteruskan_lewat_perintahnya_sendiri(isi):
    assert _alat("--terapkan", "--backup-ok", "--artikel", CERUTY).returncode == 0
    assert _alat("--batalkan", CERUTY, "--backup-ok", mati=15).returncode == 9
    h = _alat("--terapkan", "--backup-ok", "--artikel", CERUTY, "--ambil-alih")
    assert h.returncode == 1 and f"--batalkan {CERUTY} --backup-ok --ambil-alih" in h.stdout, h.stdout + h.stderr
    assert _alat("--batalkan", CERUTY, "--backup-ok", "--ambil-alih").returncode == 0 and _semua() == isi


# ─── gudang bekerja, spesifikasi, dan yang di luar rencana ────────────────────────────────────────────────────────────

def test_pembatalan_selesai_walau_gudang_bekerja(isi, monkeypatch, capsys):
    """Roll terjual selagi dibatalkan: artikelnya memang sudah kembali, jadi bukan gagal dan tidak terkunci; perubahannya disebut."""
    from scripts import varian_pemasok as alat
    from services import varian_pemasok_migrasi as vpm
    assert _alat("--terapkan", "--backup-ok", "--artikel", CERUTY).returncode == 0
    asli = vpm._balik

    async def _terjual(tpl, langkah):
        DB.inventory_rolls.update_one({"id": f"roll_prod_{CERUTY}_1_A_0"}, {"$set": {"length_remaining": 1.0}})
        return await asli(tpl, langkah)
    monkeypatch.setattr(vpm, "_balik", _terjual)
    monkeypatch.setattr(alat.asyncio, "run", _jalan)
    assert alat.main(["--batalkan", CERUTY, "--backup-ok"]) == 0
    teks = "".join(capsys.readouterr())
    assert "Gagal" not in teks and "roll per barang" in teks, teks
    assert "saga_lock" not in _tpl(CERUTY) and _semua(DITULIS) == {k: isi[k] for k in DITULIS}


def test_spesifikasi_ikut_dan_kode_format_lama_disebut(isi):
    assert DB.md_specs.find_one({"id": "spec_1"})["base_fabric_sku_prefix"] == "CT-WV26000004-L-GST"
    r = _rencana()
    assert {(x["nama"], x["kode"]) for x in r["format_lama"]} == {("BAMBU KNIT", "KNKNT0008"), ("Pesanan khusus", "MTO-0001")}
    assert _alat("--terapkan", "--backup-ok", "--artikel", CERUTY).returncode == 0
    assert DB.md_specs.find_one({"id": "spec_1"})["base_fabric_sku_prefix"] == "CT-WV26000004"
    assert _alat("--batalkan", CERUTY, "--backup-ok").returncode == 0
    assert _semua() == isi


def test_alat_ganti_kode_memakai_kode_bersama(isi):
    """"GST" menunjuk satu perusahaan sesudah barisnya di buku PT lain disamakan."""
    from services import kode_migrasi_service as kms
    assert _alat("--tautkan", "sup_gst", "sup_gst_kf", "--backup-ok").returncode == 0
    assert [s["id"] for s in _jalan(kms._muat_master()).cari_pemasok("GST", CT)] == ["sup_gst"]
    assert [s["id"] for s in _jalan(kms._muat_master()).cari_pemasok("GST", "")] in (["sup_gst"], ["sup_gst_kf"])
