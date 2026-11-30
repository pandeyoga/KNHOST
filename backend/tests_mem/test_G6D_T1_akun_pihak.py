"""G6-D T1 (kartu pihak Bagian 4, E8; rancangan §6 "Akun pihak", gap c1 butir 13 / 08-DP-K10, KF-05) — AKUN PIHAK.

Atribut registri `party=` (jenis pihak) + `party_wajib` pada kebutuhan akun di `gl_mapping_registry`; pembaca
`gl_mapping_service.party_accounts(PT)` = kode bawaan ∪ akun pemetaan efektif (PT → grup → bawaan) ∪ riwayat pemetaan
grup/PT itu (pola `control_accounts`, PK-36). Wajib: piutang, piutang denda, uang muka pelanggan (titipan), saldo kredit
(pelanggan); hutang usaha, uang muka pemasok, hutang biaya, uang muka & jaminan vendor biaya (pemasok — DP-K10).
Opsional (dicap bila terpetakan, tidak dihitung "tanpa pihak"): 1-1400 (pemasok sebelum pindah saldo | karyawan PD),
hutang reimburse & piutang kekurangan kas (karyawan).

Persiapan: FIXTURE akun 2-1101 di PT `ent_kanda` + pemetaan `pembelian.hutang` PT itu lewat `set_mapping`.

    python -m pytest backend/tests_mem/test_G6D_T1_akun_pihak.py -n 0 -q -p no:cacheprovider
"""
import pytest

from pembantu import AKTOR_UJI

pytestmark = pytest.mark.anyio

KSC, KANDA = "ent_ksc", "ent_kanda"
WAJIB_PELANGGAN = ("1-1200", "1-1270", "2-1400", "2-1450")
WAJIB_PEMASOK = ("2-1100", "1-1410", "2-1120", "1-1420")


async def test_G6D_T1_U1_akun_pihak_bawaan(aplikasi):
    from services import gl_mapping_registry as reg
    from services import gl_mapping_service as glm
    assert reg.PARTY_TYPES == ("pelanggan", "pemasok", "karyawan")
    akun = await glm.party_accounts(KSC)
    for kode in WAJIB_PELANGGAN:
        assert akun[kode]["types"] == ("pelanggan",) and akun[kode]["wajib"] is True, (kode, akun.get(kode))
    for kode in WAJIB_PEMASOK:
        assert akun[kode]["types"] == ("pemasok",) and akun[kode]["wajib"] is True, (kode, akun.get(kode))
    assert akun["1-1200"]["key"] == "penjualan.piutang" and akun["2-1120"]["key"] == "hutang.biaya"
    # opsional: 1-1400 dipakai uang muka pemasok (PT belum pindah saldo) dan PD karyawan
    assert akun["1-1400"] == {"types": ("pemasok", "karyawan"), "wajib": False, "key": "kas_bank.uang_muka_karyawan"}
    for kode in ("2-1650", "1-1290"):
        assert akun[kode]["types"] == ("karyawan",) and akun[kode]["wajib"] is False, (kode, akun.get(kode))
    for kode in ("4-1000", "1-1300", "1-1250", "2-1250", "1-1100"):   # pendapatan, persediaan, antar-PT, kas: bukan
        assert kode not in akun, kode
    # registri: delapan kunci wajib, jenisnya dari daftar baku
    wajib = sorted(e["key"] for e in reg.ENTRIES if e.get("party_wajib"))
    assert wajib == sorted(["penjualan.piutang", "penjualan.piutang_denda", "penjualan.uang_muka_pelanggan",
                            "retur.store_credit", "pembelian.hutang", "hutang.uang_muka_pemasok", "hutang.biaya",
                            "hutang.uang_muka_vendor_biaya"])
    assert all(set(e.get("party") or ()) <= set(reg.PARTY_TYPES) for e in reg.ENTRIES)


async def test_G6D_T1_U2_pemetaan_dan_riwayat_per_PT(aplikasi):
    from schemas_finance import GLAccountCreate
    from services import gl_mapping_service as glm
    from services import gl_service as gl
    await gl.seed_default_coa()
    await gl.create_account(GLAccountCreate(code="2-1101", name="Hutang Usaha Kanda G6D", type="liability",
                                            parent_code="2-1000"), entity_id=KANDA)
    await glm.set_mapping("pembelian.hutang", KANDA, "2-1101", "uji G6-D akun pihak", AKTOR_UJI)
    kanda = await glm.party_accounts(KANDA)
    assert kanda["2-1101"] == {"types": ("pemasok",), "wajib": True, "key": "pembelian.hutang"}
    assert kanda["2-1100"]["wajib"] is True            # akun lama tetap berpihak: saldo lamanya masih di sana
    assert "2-1101" not in await glm.party_accounts(KSC)   # pemetaan PT lain tidak ikut
    await glm.reset_mapping("pembelian.hutang", KANDA, "uji G6-D pulihkan", AKTOR_UJI)
    assert (await glm.party_accounts(KANDA))["2-1101"]["wajib"] is True   # riwayat pemetaan tetap terhitung


async def test_G6D_T1_U3_wajib_menang_atas_opsional(aplikasi):
    """Satu kode dipakai kebutuhan wajib dan opsional (mis. PT memetakan uang muka pemasok ke kode yang juga dipakai
    kebutuhan opsional di riwayat) → wajib."""
    from services import gl_mapping_service as glm
    akun = await glm.party_accounts(None)   # lapisan grup
    assert akun["1-1410"]["wajib"] is True and akun["1-1400"]["wajib"] is False
    assert glm.gabung_pihak({"types": ("karyawan",), "wajib": False, "key": "x"},
                            {"types": ("pemasok",), "wajib": True, "key": "y"}) == {
        "types": ("pemasok",), "wajib": True, "key": "y"}
