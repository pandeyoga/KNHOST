"""G3-E1 (RB-1) Tugas 1 — fondasi "Catat dari mutasi": pengaturan dan pilihan jenis per baris mutasi (`docs/superpowers/plans/2026-11-29-g3-e1-catat-mutasi.md`).

Keputusan pemilik O5-1 (orang kedua di atas Rp1.000.000 per PT), O5-2 (F8; tagihan biaya belum ada), O5-5 (lampiran di
atas batas). Daftar akun bawaan kosong (H4: akun tidak ditebak).
"""
import itertools

import pytest

import config_registry as registry
from services import config_resolver as resolver

pytestmark = pytest.mark.anyio
KSC, KANDA = "ent_ksc", "ent_kanda"
BA_KSC, BA_KSC2, BA_KANDA = "ba_g3e1_t1", "ba_g3e1_t1b", "ba_g3e1_t1k"
_n = itertools.count(1)
BASE = "/api/bank-reconciliation/lines"


@pytest.fixture(scope="module", autouse=True)
async def dasar(aplikasi, db):
    for bid, nama, ent in ((BA_KSC, "BCA G3E1", KSC), (BA_KSC2, "Mandiri G3E1", KSC), (BA_KANDA, "BCA Kanda G3E1", KANDA)):
        await db.bank_accounts.insert_one({"id": bid, "name": nama, "account_type": "bank", "cash_type": "bank",
                                           "bank_name": "BCA", "entity_id": ent, "is_active": True,
                                           "status": "active", "opening_balance": 0})


async def _baris(db, arah="out", nominal=250_000, ent=KSC, ba=BA_KSC) -> str:
    i = next(_n)
    lid = f"stl_g3e1t1_{i}"
    await db.bank_statement_lines.insert_one({
        "id": lid, "bank_account_id": ba, "entity_id": ent, "stmt_date": "2026-11-10", "amount": float(nominal),
        "direction": arah, "description": f"mutasi uji G3E1 {i}", "counterparty": "", "ref": "",
        "external_id": f"g3e1t1-{i}", "status": "unmatched", "allocations": [], "matched_txn_ids": [],
        "suggestions": [], "match_type": "", "created_at": "2026-11-10T03:00:00+00:00"})
    return lid


def _jenis(j):
    return {x["id"]: x for x in j["jenis"]}


async def test_G3E1_T1_U1_kunci_terdaftar_dengan_bawaan():
    bawaan = {"bank.catat_mutasi_akun_keluar": [], "bank.catat_mutasi_akun_masuk": [],
              "bank.catat_mutasi_lampiran": "di_atas_batas", "kas.batas_biaya_tanpa_tagihan": 0}
    for k, v in bawaan.items():
        e = registry.require(k)
        assert e["default"] == v, (k, e["default"])
        assert e["status"] == "active", k
        assert set(e["scopes"]) >= {"global", "entity"}, k
        assert e["consumers"], k
    assert [o["value"] for o in registry.require("bank.catat_mutasi_lampiran")["options"]] == [
        "tidak", "di_atas_batas", "selalu"]


async def test_G3E1_T1_U3_pilihan_baris_keluar(klien, db, kepala_admin):
    lid = await _baris(db, "out")
    r = await klien.get(f"{BASE}/{lid}/catat-pilihan", headers=kepala_admin)
    assert r.status_code == 200, r.text
    j = r.json()
    jn = _jenis(j)
    # G6-C (RB-2) — + `tagihan_biaya_baru` (buat tagihan biaya dari mutasi lalu bayar dari mutasi yang sama).
    assert set(jn) == {"biaya_bank", "biaya", "prive", "pindah_dana", "setor_pajak", "setor_gaji", "tagihan_biaya",
                       "tagihan_biaya_baru"}
    # Perbaikan G4 (I-3) — tagihan biaya = arahan ke Bayar pemasok; PT seed belum menyalakan `tagihan_biaya.aktif`.
    assert jn["tagihan_biaya"]["tersedia"] is False and "belum dipakai" in jn["tagihan_biaya"]["alasan"].lower()
    assert jn["tagihan_biaya_baru"]["tersedia"] is False and "belum dipakai" in \
        jn["tagihan_biaya_baru"]["alasan"].lower()
    # daftar akun bawaan kosong → Biaya tidak tersedia, berpesan (H4: akun tidak ditebak)
    assert jn["biaya"]["tersedia"] is False and "daftar akun" in jn["biaya"]["alasan"].lower(), jn["biaya"]
    assert jn["biaya_bank"]["tersedia"] is True and jn["biaya_bank"]["akun"][0]["code"]
    # prive tanpa pemetaan `ekuitas.prive` → tidak tersedia berpesan
    assert jn["prive"]["tersedia"] is False and "prive" in jn["prive"]["alasan"].lower()
    # pindah dana: rekening lawan = rekening lain PT ini (bukan rekening baris, bukan PT lain)
    rek = {x["id"] for x in jn["pindah_dana"]["rekening"]}
    assert BA_KSC2 in rek and BA_KSC not in rek and BA_KANDA not in rek
    assert j["batas"]["f8"] == 0
    assert j["line"]["id"] == lid and j["line"]["amount"] == 250_000


async def test_G3E1_T1_U4_daftar_akun_per_pt_disaring(klien, db, kepala_admin):
    k = "bank.catat_mutasi_akun_keluar"
    await resolver.set_value(k, ["6-3000", "1-1200", "9-9999", "2-1700"], scope_type="entity", scope_id=KSC,
                             actor="uji", reason="uji G3-E1 daftar akun")
    try:
        lid = await _baris(db, "out")
        jn = _jenis((await klien.get(f"{BASE}/{lid}/catat-pilihan", headers=kepala_admin)).json())
        assert jn["biaya"]["tersedia"] is True, jn["biaya"]
        # 1-1200 akun kontrol piutang (P10), 9-9999 tidak ada, 2-1700 bukan akun beban → disaring
        assert [a["code"] for a in jn["biaya"]["akun"]] == ["6-3000"]
        assert jn["biaya"]["akun"][0]["name"] == "Beban Utilitas"
        # PT lain tidak ikut
        lk = await _baris(db, "out", ent=KANDA, ba=BA_KANDA)
        jk = _jenis((await klien.get(f"{BASE}/{lk}/catat-pilihan", headers=kepala_admin,
                                     params={"entity_id": KANDA})).json())
        assert jk["biaya"]["tersedia"] is False
    finally:
        await resolver.clear_layer(k, scope_type="entity", scope_id=KSC, actor="uji", reason="pulihkan uji G3-E1")


async def test_G3E1_T1_U5_pilihan_baris_masuk(klien, db, kepala_admin):
    lid = await _baris(db, "in", 15_000)
    jn = _jenis((await klien.get(f"{BASE}/{lid}/catat-pilihan", headers=kepala_admin)).json())
    assert set(jn) == {"bunga", "pendapatan", "pindah_dana"}
    assert jn["bunga"]["tersedia"] is True
    assert jn["pendapatan"]["tersedia"] is False and "daftar akun" in jn["pendapatan"]["alasan"].lower()


async def test_G3E1_T1_U6_baris_sudah_cocok_tidak_punya_pilihan(klien, db, kepala_admin):
    lid = await _baris(db, "out")
    await db.bank_statement_lines.update_one({"id": lid}, {"$set": {"status": "matched"}})
    r = await klien.get(f"{BASE}/{lid}/catat-pilihan", headers=kepala_admin)
    assert r.status_code == 200, r.text
    j = r.json()
    assert all(x["tersedia"] is False for x in j["jenis"]), j["jenis"]
    assert "sudah" in j["alasan_baris"].lower()


async def test_G3E1_T1_U7_baris_pt_lain_ditolak(klien, db, akun, sesi):
    lk = await _baris(db, "out", ent=KANDA, ba=BA_KANDA)
    h = await sesi(await akun("finance", entitas=(KSC,)))
    r = await klien.get(f"{BASE}/{lk}/catat-pilihan", headers=h)
    assert r.status_code == 403, r.text
