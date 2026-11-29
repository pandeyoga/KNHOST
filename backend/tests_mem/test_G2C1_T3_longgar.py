"""G2-C1 T3 — paket "longgar" M7 (a) + toleransi selisih opname M7 (c) + skrip mode lapor isian tersimpan.

Keputusan pemilik M7 (`docs/keputusan/2026-11-29_DAFTAR_PERTANYAAN_TERBUKA.md`):
- (a) longgar untuk kas keluar di atas batas, pengecualian retur (aksi yang sudah dibangun; E7, tagihan biaya, D3 belum),
  pindah saldo (sekali per PT) tetap dua orang; B8/B11 diganti.
- (c) selisih opname sampai toleransi per PT (mis. Rp5.000) dibukukan sendiri; di atas itu tetap orang kedua.
Rencana: `docs/superpowers/plans/2026-11-29-g2-c1-putus-sendiri.md` Tugas 3.

Hitungan tangan (opname): rekening Kas Kasir saldo buku Rp1.000.000. Fisik Rp997.000 → selisih −3.000 → |3.000| ≤ 5.000
→ penghitung boleh memutus sendiri. Fisik Rp1.007.000 → selisih +7.000 > 5.000 → orang kedua (juga Admin: `selisih_kas`
tetap di daftar selalu-dua-orang). Toleransi PT dinaikkan ke Rp10.000 → +7.000 boleh sendiri di PT itu saja.
"""
from __future__ import annotations

import importlib.util
import itertools
import sys
import uuid
from pathlib import Path

import pytest

from core_utils import now_iso
from pembantu import AKTOR_UJI, pt_uji
from services import config_resolver as resolver

pytestmark = pytest.mark.anyio

ROOT = Path(__file__).resolve().parents[2]
URL = "/api/cash-counts"
PESAN_ORANG_KEDUA = ("Selisih opname kas ini harus diputuskan orang lain: Anda yang menghitungnya. Minta rekan yang "
                     "berizin menyetujui kas memutuskannya. Admin dapat mengubah aturan ini di Pengaturan › "
                     "Persetujuan › Kontrol dua orang.")
_urut = itertools.count(1)


# ── Katalog: bawaan sesudah M7 ───────────────────────────────────────────────────────────────────────────────────
def test_G2C1_T3_U0_bawaan_katalog():
    import config_registry as registry
    from config_catalog_kontrol import ADMIN_TETAP_DUA_ORANG_AWAL, AKSI_BY_ID
    assert ADMIN_TETAP_DUA_ORANG_AWAL == ["susut_makloon", "klaim_desain", "registrasi_stok_awal", "pindah_saldo_kas",
                                          "selisih_kas", "pindah_uang_muka_pemasok"]
    assert registry.require("kontrol.admin_tetap_dua_orang")["default"] == ADMIN_TETAP_DUA_ORANG_AWAL
    a = AKSI_BY_ID["selisih_kas"]
    assert (a["awal"], a["punya_nominal"]) == ("1", True)
    b = registry.require("kontrol.selisih_kas.batas_nominal")
    assert (b["type"], b["default"], b["min"], b["unit"], b["scopes"]) == ("money", 5000, 0, "Rp", ["global", "entity"])
    assert "0 =" in b["help"]


# ── M7 (a): kas keluar manual & pengecualian retur — Admin boleh sendiri; pindah saldo tetap dua orang ──────────
async def test_G2C1_T3_U1_admin_kas_keluar_dan_pengecualian_retur_boleh_sendiri(db):
    from services.dual_control import periksa
    adm = await db.users.find_one({"email": "admin@kainnusantara.id"}, {"_id": 0})
    kas = await periksa("kas_keluar_manual", {"entity_id": "ent_ksc"}, adm, "ent_ksc", nominal=1_500_000,
                        pengaju=[adm["id"]])
    assert (kas["dua_orang"], kas["ditolak"], kas["alasan_sendiri"]) == (True, False, "izin_putus_sendiri")
    rex = await periksa("pengecualian_retur", {"entity_id": "ent_ksc"}, adm, "ent_ksc", pengaju=[adm["id"]])
    assert (rex["dua_orang"], rex["ditolak"], rex["alasan_sendiri"]) == (True, False, "izin_putus_sendiri")
    for aksi in ("pindah_saldo_kas", "pindah_uang_muka_pemasok"):
        res = await periksa(aksi, {"entity_id": "ent_ksc"}, adm, "ent_ksc", pengaju=[adm["id"]])
        assert (res["dua_orang"], res["ditolak"]) == (True, True), aksi


async def test_G2C1_T3_U2_admin_pengecualian_retur_http(klien, db, sesi):
    from services.dual_control import OUTCOME_IZIN
    adm = await db.users.find_one({"email": "admin@kainnusantara.id"}, {"_id": 0})
    exc = {"id": f"rex_g2c1_{uuid.uuid4().hex[:8]}", "kind": "window", "label": "Batas waktu", "reason": "uji",
           "attachment_ids": [], "status": "pending", "requested_by": adm["name"], "requested_by_id": adm["id"],
           "requested_at": now_iso()}
    ret = {"id": f"sr_g2c1_{uuid.uuid4().hex[:8]}", "number": f"RJ-G2C1-{uuid.uuid4().hex[:5]}",
           "entity_id": "ent_ksc", "status": "pending_approval", "items": [], "exceptions": [exc],
           "created_at": now_iso()}
    await db.sales_returns.insert_one(dict(ret))
    r = await klien.post(f"/api/sales-returns/{ret['id']}/exceptions/{exc['id']}/decide",
                         headers=await sesi(adm), json={"approve": True, "note": "ok"})
    assert r.status_code == 200, r.text
    log = await db.approval_matrix_log.find_one({"stage": "pengecualian_retur", "actor_id": adm["id"]}, {"_id": 0})
    assert log and log["outcome"] == OUTCOME_IZIN and log["action"] == "approve"


# ── M7 (c): toleransi selisih opname per PT ─────────────────────────────────────────────────────────────────────
async def _rekening(eid: str, nama: str, jenis_kas: str, awal: float) -> str:
    from schemas_finance import BankAccountCreate
    from services import bank_service
    acc = await bank_service.create_account(
        BankAccountCreate(name=nama, account_type="cash", cash_type=jenis_kas, entity_id=eid, opening_balance=awal),
        AKTOR_UJI)
    return acc["id"]


async def _pt_opname(akun, sesi, peran_tanpa_acuan):
    from services.entity_lifecycle_service import invalidate_status_cache
    kode = f"G2C1OP{next(_urut)}"
    eid = await pt_uji(kode)
    invalidate_status_cache()
    rek = await _rekening(eid, f"Kas Kasir {kode}", "kas_kasir", 1_000_000)
    rid = await peran_tanpa_acuan({"cash": ["view", "create", "approve"]}, label=f"Kasir Opname {kode}")
    hitung = await akun(rid, entitas=(eid,))
    rekan = await akun(rid, entitas=(eid,))
    return {"id": eid, "rek": rek, "h": await sesi(hitung, entitas=eid), "h_rekan": await sesi(rekan, entitas=eid)}


async def _opname(klien, pt, fisik):
    r = await klien.post(URL, headers=pt["h"], json={"account_id": pt["rek"], "jumlah_fisik": fisik,
                                                     "catatan": "uji G2C1"})
    assert r.status_code == 200 and r.json()["status"] == "menunggu_persetujuan", r.text
    return r.json()


async def test_G2C1_T3_U3_selisih_kecil_dibukukan_sendiri_besar_orang_kedua(klien, akun, sesi, peran_tanpa_acuan):
    pt = await _pt_opname(akun, sesi, peran_tanpa_acuan)
    kecil = await _opname(klien, pt, 997_000)                               # selisih −3.000 ≤ 5.000
    rinci = (await klien.get(f"{URL}/{kecil['id']}", headers=pt["h"])).json()
    assert rinci["kontrol"]["ditolak"] is False, rinci["kontrol"]
    r = await klien.post(f"{URL}/{kecil['id']}/approve", headers=pt["h"], json={"perlakuan": "selisih_kas"})
    assert r.status_code == 200 and r.json()["status"] == "disetujui", r.text
    besar = await _opname(klien, pt, 1_007_000)                             # selisih +7.000 > 5.000
    r = await klien.post(f"{URL}/{besar['id']}/approve", headers=pt["h"], json={"perlakuan": "selisih_kas"})
    assert (r.status_code, r.json()["detail"]) == (403, PESAN_ORANG_KEDUA), r.text
    r = await klien.post(f"{URL}/{besar['id']}/approve", headers=pt["h_rekan"], json={"perlakuan": "selisih_kas"})
    assert r.status_code == 200, r.text


async def test_G2C1_T3_U4_toleransi_per_pt(klien, akun, sesi, peran_tanpa_acuan):
    a = await _pt_opname(akun, sesi, peran_tanpa_acuan)
    b = await _pt_opname(akun, sesi, peran_tanpa_acuan)
    await resolver.set_value("kontrol.selisih_kas.batas_nominal", 10000, scope_type="entity", scope_id=a["id"],
                             reason="uji G2-C1 toleransi PT", actor="uji")
    da = await _opname(klien, a, 1_007_000)
    db_ = await _opname(klien, b, 1_007_000)
    r = await klien.post(f"{URL}/{da['id']}/approve", headers=a["h"], json={"perlakuan": "selisih_kas"})
    assert r.status_code == 200, r.text                                     # PT A: 7.000 ≤ 10.000
    r = await klien.post(f"{URL}/{db_['id']}/approve", headers=b["h"], json={"perlakuan": "selisih_kas"})
    assert (r.status_code, r.json()["detail"]) == (403, PESAN_ORANG_KEDUA), r.text   # PT B tetap bawaan 5.000


async def test_G2C1_T3_U5_admin_selisih_di_atas_toleransi_tetap_orang_kedua(klien, db, akun, sesi, peran_tanpa_acuan):
    pt = await _pt_opname(akun, sesi, peran_tanpa_acuan)
    ha = await sesi("admin@kainnusantara.id", entitas=pt["id"])
    r = await klien.post(URL, headers=ha, json={"account_id": pt["rek"], "jumlah_fisik": 1_007_000})
    assert r.status_code == 200, r.text
    r = await klien.post(f"{URL}/{r.json()['id']}/approve", headers=ha, json={"perlakuan": "selisih_kas"})
    assert (r.status_code, r.json()["detail"]) == (403, PESAN_ORANG_KEDUA), r.text


# ── Skrip mode lapor isian tersimpan (H3: tidak menulis) ─────────────────────────────────────────────────────────
def _skrip():
    p = ROOT / "scripts" / "blueprint" / "lapor_kontrol_longgar.py"
    spec = importlib.util.spec_from_file_location("lapor_kontrol_longgar_uji", p)
    mod = importlib.util.module_from_spec(spec)
    sys.path.insert(0, str(ROOT / "backend"))
    spec.loader.exec_module(mod)
    return mod


async def test_G2C1_T3_U6_skrip_lapor_tidak_menulis(db):
    mod = _skrip()
    lama = ["susut_makloon", "pengecualian_retur", "klaim_desain", "registrasi_stok_awal", "pindah_saldo_kas",
            "kas_keluar_manual", "selisih_kas", "pindah_uang_muka_pemasok"]
    await resolver.set_value("kontrol.admin_tetap_dua_orang", lama, scope_type="global", reason="uji G2-C1 isian VPS",
                             actor="uji")
    await resolver.set_value("kontrol.admin_tetap_dua_orang", ["kas_keluar_manual", "susut_makloon"],
                             scope_type="entity", scope_id="ent_kanda", reason="uji G2-C1 isian VPS", actor="uji")
    try:
        n0 = await db.config_values.count_documents({})
        laporan = await mod.lapor()
        assert await db.config_values.count_documents({}) == n0              # mode lapor tidak menulis apa pun
        baris = {(x["scope_type"], x["scope_id"]): x for x in laporan["baris"]}
        g = baris[("global", "")]
        assert g["dikeluarkan"] == ["pengecualian_retur", "kas_keluar_manual"]
        assert g["sesudah"] == ["susut_makloon", "klaim_desain", "registrasi_stok_awal", "pindah_saldo_kas",
                                "selisih_kas", "pindah_uang_muka_pemasok"]
        k = baris[("entity", "ent_kanda")]
        assert (k["dikeluarkan"], k["sesudah"]) == (["kas_keluar_manual"], ["susut_makloon"])
        assert laporan["ditulis"] == 0
    finally:
        await resolver.set_value("kontrol.admin_tetap_dua_orang",
                                 __import__("config_registry").require("kontrol.admin_tetap_dua_orang")["default"],
                                 scope_type="global", reason="uji G2-C1 pulihkan", actor="uji")
        await resolver.clear_layer("kontrol.admin_tetap_dua_orang", scope_type="entity", scope_id="ent_kanda",
                                   actor="uji", reason="uji G2-C1 pulihkan")
