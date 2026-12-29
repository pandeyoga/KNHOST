"""KF-T6 serah-terima (a) — jalur baru kontrol "harus dua orang" (docs/blueprint/unit/KF-T6.md).

Butir: U1, U3 (bagian pembantu), U11, U16, U17 + bentuk katalog dan `GET /api/kontrol/aturan`. Titik lama belum
disentuh di serah-terima ini; pengalihannya diuji `test_KFT6_pengalihan.py`.
"""
from __future__ import annotations

import pytest
from fastapi import HTTPException

import config_registry as registry
from services import config_resolver as resolver

pytestmark = pytest.mark.anyio

PESAN_PO = ("Persetujuan PO harus diputuskan orang lain: Anda yang mengajukannya. Minta rekan yang berwenang. "
            "Admin dapat mengubah aturan ini di Pengaturan › Persetujuan › Kontrol dua orang.")
AWAL_DUA = {"acc_desain", "acc_sample", "po_custom", "permintaan_pembelian", "harga_khusus", "amandemen",
            "setujui_po", "po_tingkat_berikut", "tagihan_pemasok", "biaya_masuk", "kontrabon", "tagihan_kampanye",
            "retur_antar_pt", "susut_makloon", "pengecualian_retur", "klaim_desain", "registrasi_stok_awal",
            "pindah_saldo_kas",   # Kas & Bank 1 (Tugas 3) — aksi baru, rancangan mewajibkan orang kedua
            # Kas & Bank 3 `selisih_kas` dulu di sini; G2-C1 (M7 c) — satu orang sampai toleransi (bernominal)
            "pindah_uang_muka_pemasok",   # Kas & Bank 4 (Tugas 1) — pindah saldo uang muka pemasok, orang kedua
            "lapor_bayar",   # G4-B T2 — keputusan pemilik D3: pelapor tidak menerima laporannya sendiri
            "uang_muka_pemasok_langsung",   # G5-B (E7) — "dengan persetujuan": pengaju ≠ penyetuju (longgar M7 a)
            "customer_verify"}   # PLB-T9 — verifikasi toko: pemutus ≠ pengambil foto
BERNOMINAL = {"po_custom", "permintaan_pembelian", "amandemen", "setujui_po", "tagihan_pemasok", "biaya_masuk",
              "kontrabon", "tagihan_kampanye", "retur_antar_pt", "susut_makloon", "retur_penjualan",
              "retur_pembelian", "proses_gaji", "uang_muka", "lpj_uang_muka", "pengurang_piutang",
              "lewat_batas_kredit", "klaim_makloon", "nilai_pesanan", "jurnal_manual",
              "bayar_hutang",   # PK-38 (K-17)
              "uang_keluar_langsung", "setor_pajak", "uang_antar_pt",   # PP-14 — nominal = uang yang keluar
              "ubah_profil_kredit",   # CR-T1 (K-28) — nominal = plafon baru
              "cairkan_uang_muka",   # PK-24 (K-17) — nominal = nilai PD
              "asisten_uang_keluar",   # AG-T5 (K-44) — nominal = nominal kartu (total debit untuk jurnal)
              "lembar_insentif",   # KM-T3 (K-25) — nominal = total lembar insentif
              "pindah_dana",   # Kas & Bank 1 (Tugas 4) — nominal = nominal yang dipindah
              "kas_keluar_manual",   # Kas & Bank 2 (C6) — nominal = nominal kas keluar manual
              "selisih_kas",   # G2-C1 (M7 c) — nominal = |selisih opname|
              "catat_mutasi",   # G3-E1 (O5-1) — nominal = nominal mutasi bank yang dibebankan
              "lapor_bayar",   # G4-B T2 (D3) — nominal = nominal laporan bayar
              "tagihan_biaya",   # G4-C (VB-2, F6) — nominal = total tagihan biaya
              "pengeluaran_kas_kecil",   # G5-C (O7-2) — nominal = nominal pengeluaran kas kecil
              "reimbursement",   # G5-C (O7-5) — nominal = total klaim reimbursement
              "uang_muka_pemasok_langsung",   # G5-B (E7) — nominal = nominal uang muka pemasok
              "hapus_bs"}   # BSK-T10 — nominal = nilai buku barang BS yang dihapus
# PK-38 — aksi ke-36 `bayar_hutang` (bayar kontrabon; bawaan satu orang, bernominal) → 36 aksi, 21 bernominal,
# 59 kunci `kontrol.*`. Batas pengurang piutang: bawaan Rp 1.000.000, maksimum Rp 1.000.000.000 (K-11).
# PM-T1 — aksi ke-37 `ubah_rekening` (ubah/buat rekening kas-bank; bawaan satu orang, TANPA nominal) → 37 aksi,
# 21 bernominal, 60 kunci `kontrol.*`.
# CR-T1 — aksi ke-38 `ubah_profil_kredit` (putus pengajuan perubahan kredit; bawaan satu orang, bernominal) → 38 aksi,
# 22 bernominal, 62 kunci `kontrol.*`.
# PK-24 — aksi ke-39 `cairkan_uang_muka` (cairkan PD; bawaan satu orang, bernominal) → 39 aksi, 23 bernominal,
# 64 kunci `kontrol.*`.
# AG-T5 — aksi ke-40 `asisten_uang_keluar` (kartu asisten uang keluar & jurnal; bawaan satu orang, bernominal) →
# 40 aksi, 24 bernominal, 66 kunci `kontrol.*`.
# KM-T3 — aksi ke-41 `lembar_insentif` (pengesahan lembar insentif; bawaan satu orang, bernominal) → 41 aksi,
# 25 bernominal, 68 kunci `kontrol.*`.
# Kas & Bank 1 (Tugas 3) — aksi ke-42 `pindah_saldo_kas` (setujui pindah saldo kas per PT; bawaan DUA orang, TANPA
# nominal) → 42 aksi, 25 bernominal, 69 kunci `kontrol.*`.
# Kas & Bank 1 (Tugas 4) — aksi ke-43 `pindah_dana` (setujui Pindah Dana antar rekening; bawaan satu orang, bernominal)
# → 43 aksi, 26 bernominal, 71 kunci `kontrol.*`.
# Kas & Bank 2 (C6) — aksi ke-44 `kas_keluar_manual` (kas keluar manual di atas batas; bawaan satu orang, bernominal,
# batas bawaan Rp 1.000.000) → 44 aksi, 27 bernominal, 73 kunci `kontrol.*`.
# Kas & Bank 3 (Tugas 1) — aksi ke-45 `selisih_kas` (setujui selisih opname kas; bawaan DUA orang, TANPA nominal, juga
# Admin) → 45 aksi, 27 bernominal, 74 kunci `kontrol.*`. Tugas 3 memasang titiknya (`cash_count_service.setujui`):
# `config_catalog_kontrol._BELUM_DIPASANG` kini kosong, kuncinya aktif dan bisa diubah seperti aksi lain.
# Kas & Bank 4 (Tugas 1) — aksi ke-46 `pindah_uang_muka_pemasok` (setujui pindah saldo uang muka pemasok per PT; bawaan
# DUA orang, TANPA nominal, juga Admin) → 46 aksi, 27 bernominal, 75 kunci `kontrol.*`. Tugas 3 memasang titiknya
# (`supplier_advance_cutover_service.setujui`): `_BELUM_DIPASANG` kosong lagi, kuncinya aktif.
# G2-C1 (O0-1) — kunci ke-76 `kontrol.satu_pemegang_boleh_sendiri` (satu-satunya pemegang izin boleh memutus sendiri).
# G3-E1 `catat_mutasi`; G4-B T2 (D3) `lapor_bayar`; G4-C (VB-2, F6) `tagihan_biaya`; G5-C (KK-1, O7-2/O7-5)
# `pengeluaran_kas_kecil` + `reimbursement` → 51 aksi, 33 bernominal; G5-B (E7) `uang_muka_pemasok_langsung`
# (kelompok B, bawaan DUA orang, bernominal, batas 0) → 52 aksi, 34 bernominal.
# PLB-T9 — aksi ke-53 `customer_verify` (verifikasi toko; kelompok B, bawaan DUA orang, TANPA nominal) → 53 aksi, 34
# bernominal, +1 kunci `kontrol.customer_verify.min_orang` → 91 kunci `kontrol.*`/pendamping.
# BSK-T10 — aksi ke-54 `hapus_bs` (penghapusan barang BS; kelompok C, bawaan SATU orang, bernominal) → 54 aksi, 35
# bernominal, +2 kunci `kontrol.hapus_bs.min_orang`/`batas_nominal` → 93 kunci `kontrol.*`/pendamping.
# ADAPTASI P0 — aksi ke-55 `barang_keluar_manual` (posting Barang Keluar Manual; kelompok C, bawaan SATU orang, TANPA
# nominal; titik pasangnya dibangun tugas posting BKM — sementara `_BELUM_DIPASANG`) → 55 aksi, +1 kunci → 94.
N_AKSI = 58   # Kas & Bank 4 — ke-46 `pindah_uang_muka_pemasok`; G3-E1, G4-B T2, G4-C, G5-C × 2, G5-B, PLB-T9, BSK-T10, ADP0
# G2-C1 (M7 c) — `selisih_kas` bernominal → kunci ke-77 `kontrol.selisih_kas.batas_nominal` (toleransi Rp 5.000).
N_KUNCI = 103   # G2-C1 + 2; G2-D batas harian; G3-E1 + 2; G4-B T2 + 2; G4-C + 2 (`kontrol.tagihan_biaya.*`);
#                G5-C + 4 (`kontrol.pengeluaran_kas_kecil.*`, `kontrol.reimbursement.*`); G5-B + 2
#                (`kontrol.uang_muka_pemasok_langsung.*`); PLB-T9 + 1; BSK-T10 + 2 (`kontrol.hapus_bs.*`); ADP0 + 1
# PP-14 — aksi ke-56 s.d. 58 `uang_keluar_langsung`, `setor_pajak`, `uang_antar_pt` (kelompok C, bawaan SATU orang, bernominal, batas 0) → +6 kunci;
# `kontrol.batas_dihitung`, `kontrol.pengubah_po_dihitung`, dan `kontrol.rekening_baru_hari` → +3 kunci.
BATAS_KHUSUS = {"pengurang_piutang": (1000000, 1000000000),
                "kas_keluar_manual": (1000000, 1000000000000),   # Kas & Bank 2 (C6) — batas bawaan Rp 1.000.000
                "selisih_kas": (5000, 1000000000),   # G2-C1 (M7 c) — toleransi selisih opname Rp 5.000
                "catat_mutasi": (1000000, 1000000000000),   # G3-E1 (O5-1) — sama dengan kas keluar manual
                "tagihan_biaya": (1000000, 1000000000000),   # G4-C (F6) — batas bawaan Rp 1.000.000
                "pengeluaran_kas_kecil": (1000000, 1000000000000)}   # G5-C (O7-2) — bawaan Rp 1.000.000 per lokasi


def _kontrol():
    from config_catalog_kontrol import KONTROL_AKSI
    return KONTROL_AKSI


def _belum_dipasang() -> set:
    """Kas & Bank 3 — aksi terdaftar yang titik pasangnya belum dibangun (kunci tidak dipakai, tidak bisa diubah)."""
    from config_catalog_kontrol import _BELUM_DIPASANG
    return set(_BELUM_DIPASANG)


def _item(key, value, scope_type="entity", scope_id="ent_ksc", reason="uji KF-T6"):
    return {"key": key, "value": value, "scope_type": scope_type, "scope_id": scope_id, "reason": reason}


async def _cabut(klien, h, key, scope_id):
    r = await klien.post("/api/config/values/clear", headers=h,
                         json={"key": key, "scope_type": "entity", "scope_id": scope_id, "reason": "uji KF-T6"})
    assert r.status_code == 200, r.text


async def test_katalog_35_aksi_20_bernominal():
    aksi = [a["aksi"] for a in _kontrol()]
    assert len(aksi) == len(set(aksi)) == N_AKSI
    assert {a["aksi"] for a in _kontrol() if a["awal"] == "2"} == AWAL_DUA
    assert {a["aksi"] for a in _kontrol() if a["punya_nominal"]} == BERNOMINAL
    for a in aksi:
        e = registry.require(f"kontrol.{a}.min_orang")
        assert (e["type"], e["group"], e["scopes"], e["risk"], e["requires_reason"], e["permission"]) == (
            "enum", "persetujuan", ["global", "entity"], "high", True, ["settings", "manage"])
        assert [o["value"] for o in e["options"]] == ["1", "2"]
        assert e["default"] == ("2" if a in AWAL_DUA else "1")
        assert "services/dual_control.py:butuh_orang_kedua" in e["consumers"]
        b = registry.get(f"kontrol.{a}.batas_nominal")
        assert (b is not None) == (a in BERNOMINAL), a
        if b:
            awal, maks = BATAS_KHUSUS.get(a, (0, 1000000000000))
            assert (b["type"], b["default"], b["min"], b["max"], b["unit"]) == ("money", awal, 0, maks, "Rp")
    assert registry.require("kontrol.admin_boleh_sendiri")["default"] is True
    # G2-C1 (keputusan pemilik M7 a: "longgar untuk kas keluar, pengecualian retur … B8/B11 diganti") —
    # `pengecualian_retur` dan `kas_keluar_manual` keluar dari daftar selalu-dua-orang.
    assert registry.require("kontrol.admin_tetap_dua_orang")["default"] == [
        "susut_makloon", "klaim_desain", "registrasi_stok_awal",
        "pindah_saldo_kas",   # Kas & Bank 1 (ketetapan R9) — pindah saldo sekali per PT tetap dua orang (M7 a)
        "selisih_kas",   # Kas & Bank 3 (spesifikasi §7 butir 5) — di atas toleransi (M7 c)
        "pindah_uang_muka_pemasok"]   # Kas & Bank 4 (spesifikasi §5.4) — tetap dua orang (M7 a)
    assert len([k for k in registry.keys() if k.startswith("kontrol.")]) == N_KUNCI


async def test_U01_bawaan(aplikasi):
    from services.dual_control import butuh_orang_kedua
    assert await butuh_orang_kedua("setujui_po", "ent_ksc") is True
    assert await butuh_orang_kedua("transfer_gudang", "ent_ksc") is False
    assert await butuh_orang_kedua("buka_periode", "ent_ksc") is False
    with pytest.raises(KeyError):
        await butuh_orang_kedua("aksi_tak_ada", "ent_ksc")


async def test_pelaku_sama():
    from services.dual_control import pelaku_sama
    aktor = {"id": "usr_a", "name": "Rina", "email": "rina@uji.id"}
    assert pelaku_sama({}, aktor, ["usr_a"]) is True
    assert pelaku_sama({}, aktor, ["RINA"]) is True
    assert pelaku_sama({}, aktor, ["rina@uji.id"]) is True
    assert pelaku_sama({}, aktor, ["usr_b", "", None]) is False
    assert pelaku_sama({}, aktor, []) is False
    assert pelaku_sama({"created_by_id": "usr_a"}, aktor) is True          # tanpa `pengaju`: kolom baku dokumen
    assert pelaku_sama({"created_by_id": "usr_b"}, aktor) is False


async def test_U03_batas_nominal_pembantu(aplikasi, akun):
    from services.dual_control import butuh_orang_kedua, tolak_bila_pelaku_sama
    mgr = await akun("manager")
    await resolver.set_value("kontrol.uang_muka.batas_nominal", 5000000, scope_type="global",
                             reason="uji KF-T6 U3", actor="uji")
    try:
        assert await butuh_orang_kedua("uang_muka", "ent_ksc", 4000000) is False
        assert await butuh_orang_kedua("uang_muka", "ent_ksc", 5000000) is False
        assert await butuh_orang_kedua("uang_muka", "ent_ksc", 6000000) is True
        dok = {"id": "ca_uji", "entity_id": "ent_ksc", "created_by": mgr["name"]}
        hasil = await tolak_bila_pelaku_sama("uang_muka", dok, mgr, "ent_ksc", nominal=4000000,
                                             pengaju=[mgr["id"]])
        assert hasil == {"dua_orang": False, "sendiri": True, "admin_sendiri": False}
        with pytest.raises(HTTPException) as e:
            await tolak_bila_pelaku_sama("uang_muka", dok, mgr, "ent_ksc", nominal=6000000, pengaju=[mgr["id"]])
        assert e.value.status_code == 403
        assert e.value.detail.startswith("Uang muka / kasbon harus diputuskan orang lain")
    finally:
        await resolver.set_value("kontrol.uang_muka.batas_nominal", 0, scope_type="global",
                                 reason="uji KF-T6 U3 pulihkan", actor="uji")


async def test_pembantu_admin_dan_pesan(aplikasi, db, akun):
    from services.dual_control import tolak_bila_pelaku_sama
    adm = await db.users.find_one({"email": "admin@kainnusantara.id"}, {"_id": 0})
    mgr = await akun("manager")
    dok = {"id": "po_uji_pembantu", "entity_id": "ent_ksc", "created_by_id": mgr["id"]}
    with pytest.raises(HTTPException) as e:
        await tolak_bila_pelaku_sama("setujui_po", dok, mgr, "ent_ksc", pengaju=[mgr["id"]])
    assert (e.value.status_code, e.value.detail) == (403, PESAN_PO)
    # G2-C1 — Admin memutus sendiri lewat IZIN `putus_sendiri.setujui_po` (bawaan), dicatat dengan kalimat jejak baru.
    from services.dual_control import OUTCOME_IZIN
    sebelum = await db.approval_matrix_log.count_documents({"outcome": OUTCOME_IZIN})
    dok_adm = {**dok, "created_by_id": adm["id"]}
    hasil = await tolak_bila_pelaku_sama("setujui_po", dok_adm, adm, "ent_ksc", pengaju=[adm["id"]])
    assert hasil == {"dua_orang": True, "sendiri": True, "admin_sendiri": True}
    assert await db.approval_matrix_log.count_documents({"outcome": OUTCOME_IZIN}) == sebelum + 1
    with pytest.raises(HTTPException):   # aksi di kontrol.admin_tetap_dua_orang (G2-C1: pengecualian retur keluar, M7 a)
        await tolak_bila_pelaku_sama("susut_makloon", dok_adm, adm, "ent_ksc", pengaju=[adm["id"]])
    with pytest.raises(HTTPException):   # titik yang hanya bisa dijalankan Admin
        await tolak_bila_pelaku_sama("setujui_po", dok_adm, adm, "ent_ksc", pengaju=[adm["id"]],
                                     kecualikan_admin=False)
    assert (await tolak_bila_pelaku_sama("setujui_po", dok, adm, "ent_ksc", pengaju=[mgr["id"]]))["sendiri"] is False


async def test_aturan_endpoint(klien, kepala_admin):
    r = await klien.get("/api/kontrol/aturan", headers=kepala_admin, params={"entity_id": "ent_ksc"})
    assert r.status_code == 200, r.text
    j = r.json()
    assert len(j["rows"]) == N_AKSI and j["can_edit"] is True
    assert j["admin_boleh_sendiri"] is True
    # G2-C1 (M7 a) — tanpa `pengecualian_retur` dan `kas_keluar_manual`.
    assert j["admin_tetap_dua_orang"] == ["susut_makloon", "klaim_desain", "registrasi_stok_awal",
                                          "pindah_saldo_kas",   # Kas & Bank 1 (ketetapan R9)
                                          "selisih_kas",   # Kas & Bank 3 (spesifikasi §7 butir 5)
                                          "pindah_uang_muka_pemasok"]   # Kas & Bank 4 (spesifikasi §5.4)
    po = next(x for x in j["rows"] if x["aksi"] == "setujui_po")
    assert {k: po[k] for k in ("label", "kelompok", "punya_nominal", "min_orang", "batas_nominal", "sumber")} == {
        "label": "Persetujuan PO", "kelompok": "B", "punya_nominal": True, "min_orang": "2", "batas_nominal": 0.0,
        "sumber": "default"}
    tr = next(x for x in j["rows"] if x["aksi"] == "transfer_gudang")
    assert (tr["min_orang"], tr["batas_nominal"], tr["kelompok"]) == ("1", None, "C")
    r = await klien.get("/api/kontrol/aturan", headers=kepala_admin)
    assert r.status_code == 200 and r.json()["entity_id"] == ""


async def test_U11_tim_kecil_satu_pt(klien, kepala_admin):
    from services.dual_control import butuh_orang_kedua
    dipasang = [a for a in _kontrol() if a["aksi"] not in _belum_dipasang()]
    items = [_item(f"kontrol.{a['aksi']}.min_orang", "1", reason="Tim kecil — semua cukup satu orang")
             for a in dipasang]
    r = await klien.put("/api/config/values", headers=kepala_admin, json={"items": items})
    assert r.status_code == 200, r.text
    assert r.json()["count"] == N_AKSI - len(_belum_dipasang())
    try:
        for a in dipasang:
            assert await butuh_orang_kedua(a["aksi"], "ent_ksc") is False, a["aksi"]
        for aksi in _belum_dipasang():   # Kas & Bank 3 — bawaannya tetap terbaca (ADP0: barang keluar manual = "1")
            awal_dua = next(a for a in _kontrol() if a["aksi"] == aksi)["awal"] == "2"
            assert await butuh_orang_kedua(aksi, "ent_ksc") is awal_dua, aksi
        assert await butuh_orang_kedua("setujui_po", "ent_kanda") is True
        j = (await klien.get("/api/kontrol/aturan", headers=kepala_admin, params={"entity_id": "ent_ksc"})).json()
        assert {(x["min_orang"], x["sumber"]) for x in j["rows"] if x["aksi"] not in _belum_dipasang()} == {
            ("1", "entity")}
        j2 = (await klien.get("/api/kontrol/aturan", headers=kepala_admin, params={"entity_id": "ent_kanda"})).json()
        assert next(x for x in j2["rows"] if x["aksi"] == "setujui_po")["min_orang"] == "2"
    finally:
        for a in dipasang:
            await _cabut(klien, kepala_admin, f"kontrol.{a['aksi']}.min_orang", "ent_ksc")
    assert await butuh_orang_kedua("setujui_po", "ent_ksc") is True


async def test_U16_sopir_ditolak(klien, akun, sesi, peran_sopir):
    u = await akun(peran_sopir)
    h = await sesi(u)
    r = await klien.get("/api/kontrol/aturan", headers=h)
    assert r.status_code == 403, r.text
    assert "kontrol dua orang" in r.json()["detail"] and "settings.view" not in r.json()["detail"]
    r = await klien.put("/api/config/values", headers=h,
                        json={"items": [_item("kontrol.setujui_po.min_orang", "1")]})
    assert r.status_code == 403, r.text


async def test_U16b_lihat_saja_tidak_bisa_ubah(klien, akun, sesi, peran_tanpa_acuan):
    rid = await peran_tanpa_acuan({"settings": ["view"]}, label="Lihat Pengaturan KF-T6")
    h = await sesi(await akun(rid))
    r = await klien.get("/api/kontrol/aturan", headers=h, params={"entity_id": "ent_ksc"})
    assert r.status_code == 200, r.text
    assert r.json()["can_edit"] is False


def _lain(e, v):
    if e["type"] == "enum":
        return next(o["value"] for o in e["options"] if o["value"] != str(v))   # PP-14 — pilihan apa pun, tidak hanya "1"/"2"
    if e["type"] == "money":
        return float(v or 0) + 1000000
    if e["type"] == "int":
        return int(v or 0) + 5
    if e["type"] == "bool":
        return not bool(v)
    if e["type"] == "list":
        return ["setujui_po"] if v != ["setujui_po"] else []
    raise AssertionError(e["type"])


_TAK_SAH = {"enum": "3", "int": -1, "money": -1, "bool": "bukan-bool", "list": "bukan-daftar"}


async def test_U17_putaran_semua_kunci_kontrol(klien, kepala_admin):
    kunci = [k for k in registry.keys() if k.startswith("kontrol.")]
    assert len(kunci) == N_KUNCI
    belum = {k for k in kunci if registry.require(k)["status"] == "not_used"}
    assert belum == {f"kontrol.{a}.min_orang" for a in _belum_dipasang()}   # Kas & Bank 3 — tanpa nominal
    for key in sorted(belum):   # terdaftar, tetapi tidak bisa diubah sampai titik pasangnya dibangun
        r = await klien.put("/api/config/values", headers=kepala_admin, json={"items": [_item(key, "1", "global", "")]})
        assert r.status_code == 400 and "tidak dipakai sistem saat ini" in r.json()["detail"], (key, r.text)
    for key in [k for k in kunci if k not in belum]:
        e = registry.require(key)
        awal = await resolver.value_of(key)
        v1 = _lain(e, awal)
        r = await klien.put("/api/config/values", headers=kepala_admin,
                            json={"items": [_item(key, v1, "global", "")]})
        assert r.status_code == 200, (key, r.text)
        assert await resolver.value_of(key) == v1, key
        v2 = _lain(e, v1) if e["type"] != "money" else float(v1) + 1000000
        r = await klien.put("/api/config/values", headers=kepala_admin,
                            json={"items": [_item(key, v2, "entity", "ent_kanda")]})
        assert r.status_code == 200, (key, r.text)
        assert await resolver.value_of(key, {"entity_id": "ent_kanda"}) == v2, key
        assert await resolver.value_of(key, {"entity_id": "ent_ksc"}) == v1, key
        r = await klien.put("/api/config/values", headers=kepala_admin,
                            json={"items": [_item(key, _TAK_SAH[e["type"]], "global", "")]})
        assert r.status_code == 400, (key, r.text)
        r = await klien.put("/api/config/values", headers=kepala_admin,
                            json={"items": [_item(key, v1, "global", "", reason="")]})
        assert r.status_code == 400 and "alasan" in r.json()["detail"].lower(), (key, r.text)
        await _cabut(klien, kepala_admin, key, "ent_kanda")
        r = await klien.put("/api/config/values", headers=kepala_admin,
                            json={"items": [_item(key, awal, "global", "")]})
        assert r.status_code == 200, (key, r.text)
        assert await resolver.value_of(key, {"entity_id": "ent_kanda"}) == awal, key
    r = await klien.put("/api/config/values", headers=kepala_admin,
                        json={"items": [_item("kontrol.setujui_po.batas_nominal", 1000000000001, "global", "")]})
    assert r.status_code == 400, r.text
