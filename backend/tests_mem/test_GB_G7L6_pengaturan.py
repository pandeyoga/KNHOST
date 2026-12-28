"""G7-L6 — Pusat Pengaturan: kelompok "Pengingat & dokumen" berdiri sendiri, arti angka nol, dan tanda risiko.

Yang dijaga: kunci, izin, dan cakupannya tidak berubah; hanya rumahnya di layar yang pindah.
"""
from __future__ import annotations

import pytest

import config_registry as registry
from access_modules import VIEW_RESOURCE_OVERRIDES

pytestmark = pytest.mark.anyio

SUB_PINDAH = {"pemberitahuan", "tenggat-pengingat", "meja-kerja", "rujukan-dokumen", "tanda-tangan"}


def test_kelompok_persetujuan_hanya_soal_persetujuan():
    pers = next(g for g in registry.GROUPS if g["id"] == "persetujuan")
    ids = [s["id"] for s in pers["sections"]]
    assert not (set(ids) & SUB_PINDAH), ids
    assert ids[:2] == ["umum", "rnd"] and all(i.startswith("dua-orang-") for i in ids[2:]), ids


def test_kelompok_pengingat_dokumen_memuat_semua_yang_pindah():
    g = next(g for g in registry.GROUPS if g["id"] == "pengingat-dokumen")
    assert {s["id"] for s in g["sections"]} == SUB_PINDAH
    isi = registry.by_group("pengingat-dokumen")
    # Jumlah kunci sebelum dipindah: 14 pemberitahuan + 12 tenggat + 6 meja kerja + 6 rujukan + 2 tanda tangan.
    # Kunci baru sesudahnya: aturan tugas otomatis WorkHub (G8-B, meja kerja), dan dua antrean yang menahan barang atau uang
    # di Meja Peran (T-08, U12).
    baru = {"tugas.aturan_otomatis", "desk.antrean_menahan_barang", "desk.antrean_menahan_uang"}
    assert baru <= {e["key"] for e in isi} and len([e for e in isi if e["key"] not in baru]) == 40
    assert {e["section"] for e in isi} == SUB_PINDAH
    # Katalog lama yang masih menulis kelompok "persetujuan" dengan sub-judul yang pindah tetap sah.
    assert registry.get("tugas.tenggat_bawaan_hari")["group"] == "pengingat-dokumen"
    assert registry.resolve_group_id("notifikasi") == ("pengingat-dokumen", "pemberitahuan")
    assert registry.resolve_group_id("dokumen") == ("pengingat-dokumen", "rujukan-dokumen")


def test_layar_yang_memuat_kelompok_pindah_terbuka_bagi_izin_yang_sama():
    izin = {e["permission"][0] for e in registry.by_group("pengingat-dokumen")}
    assert izin == {"settings", "scheduler"}
    assert set(VIEW_RESOURCE_OVERRIDES["settings-cfg-documents"]) == izin
    assert set(VIEW_RESOURCE_OVERRIDES["settings-cfg-approval"]) == {
        e["permission"][0] for e in registry.by_group("persetujuan")}


def test_arti_nol_hanya_untuk_kunci_angka_yang_boleh_nol():
    assert registry.ARTI_NOL, "peta arti nol kosong"
    for key, arti in registry.ARTI_NOL.items():
        e = registry.get(key)
        assert e, f"kunci tidak dikenal: {key}"
        assert e["type"] in {"int", "money", "pct", "decimal", "duration"}, key
        assert e["min"] is None or e["min"] <= 0, (key, e["min"])
        assert arti == e["zero_label"] and 3 <= len(arti) <= 40, key
    assert registry.get("ar.default_credit_limit")["zero_label"] == "Tanpa batas"
    assert registry.get("payment.penalty_cap_pct")["zero_label"] == "Tanpa batas"
    # Angka nol yang memang berarti nol tidak diberi kalimat lain.
    assert registry.get("ar.grace_days")["zero_label"] == ""


def test_tanda_risiko_sdm_hanya_yang_mengubah_potongan_atau_pajak():
    sdm = registry.by_group("sdm")
    bertanda = [e["key"] for e in sdm if e["tanda_risiko"]]
    tinggi = [e for e in sdm if e["risk"] == "high"]
    assert 0 < len(bertanda) < len(tinggi) / 2, (len(bertanda), len(tinggi))
    assert {"hr.ter_enabled", "hr.pph21.ter_table"} <= set(bertanda)
    # Alasan wajib tetap mengikuti tingkat risiko, bukan tanda di layar.
    assert all(e["requires_reason"] for e in tinggi)
    # Di kelompok lain tanda mengikuti tingkat risiko tinggi.
    for e in registry.by_group("pembelian"):
        assert e["tanda_risiko"] == (e["risk"] == "high"), e["key"]


def test_kelompok_sistem_disusun_ulang():
    s = {x["id"]: x["label"] for x in next(g for g in registry.GROUPS if g["id"] == "sistem")["sections"]}
    assert {"gambar-desain", "tanya-kn-peringatan"} <= set(s)
    assert registry.get("integrations.anthropic.enabled")["section"] == "gambar-desain"
    assert registry.get("ai.anomaly_drop_pct")["section"] == "tanya-kn-peringatan"


async def test_jawaban_server_memuat_arti_nol_dan_tanda_risiko(klien, kepala_admin):
    r = await klien.get("/api/config/effective", params={"group": "pembayaran-pelanggan"}, headers=kepala_admin)
    assert r.status_code == 200, r.text
    it = next(i for i in r.json()["items"] if i["key"] == "ar.default_credit_limit")
    assert it["zero_label"] == "Tanpa batas" and it["tanda_risiko"] is True
    r = await klien.get("/api/config/effective", params={"group": "notifikasi"}, headers=kepala_admin)
    assert {i["group"] for i in r.json()["items"]} == {"pengingat-dokumen"}


async def test_beberapa_kelompok_dan_tema_sekali_ambil(klien, kepala_admin):
    r = await klien.get("/api/config/effective", params={"group": "penjualan,retur-koreksi"}, headers=kepala_admin)
    assert r.status_code == 200, r.text
    assert {i["group"] for i in r.json()["items"]} == {"penjualan", "retur-koreksi"}
    satu = await klien.get("/api/config/effective", params={"group": "penjualan"}, headers=kepala_admin)
    dua = await klien.get("/api/config/effective", params={"group": "retur-koreksi"}, headers=kepala_admin)
    assert r.json()["total"] == satu.json()["total"] + dua.json()["total"]
    # Tema: semua kunci yang memutuskan perlu-tidaknya persetujuan, dari kelompok mana pun, tanpa butir ganda.
    r = await klien.get("/api/config/effective", params={"group": "persetujuan", "tema": "persetujuan"},
                        headers=kepala_admin)
    kunci = [i["key"] for i in r.json()["items"]]
    assert len(kunci) == len(set(kunci))
    assert {"sales.require_so_validation", "approval.reminder_min_days", "contra_bon.block_pay_before_approval"} <= set(kunci)
    assert "ar.grace_days" not in kunci
    h = await klien.get("/api/config/history", params={"group": "persetujuan", "tema": "persetujuan"},
                        headers=kepala_admin)
    assert h.status_code == 200 and {x["key"] for x in h.json()["rows"]} <= set(kunci)


def test_laporan_kesehatan_dipindai_sekali_dan_isinya_sama(monkeypatch):
    """Membuka halaman Pengaturan tidak memindai ulang seluruh kode; isinya sama dengan pindai penuh."""
    from services import config_health
    contoh = registry.all_entries()[:3]
    dihitung = []
    asli = config_health.check_entry
    monkeypatch.setattr(config_health, "_LAPORAN", {})
    monkeypatch.setattr(config_health.registry, "all_entries", lambda: contoh)
    monkeypatch.setattr(config_health, "check_entry", lambda e: dihitung.append(e["key"]) or asli(e))
    satu, dua = config_health.laporan_tersimpan(), config_health.laporan_tersimpan()
    assert dihitung == [e["key"] for e in contoh], "dipindai lebih dari sekali"
    assert satu == dua == config_health.report()
    satu["tambahan"] = 1                       # pemanggil menambah isi: simpanan tidak ikut berubah
    assert "tambahan" not in config_health.laporan_tersimpan()
