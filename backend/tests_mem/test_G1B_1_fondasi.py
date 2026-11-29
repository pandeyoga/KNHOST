"""G1-B (TAX-S) Tugas 1 — fondasi Setor pajak: kunci Pemetaan Akun `pajak.*` TANPA bawaan (H4) dan daftar jenis setoran
sebagai pengaturan tabel `tax.setor_pajak_jenis` (`docs/superpowers/plans/2026-11-29-g1-b-setor-pajak.md`).

Semua alur lewat API (`/api/gl/account-mappings`, `/api/config/values`) dengan sesi admin seed; pembaca layanan
`tax_remittance_service.daftar_jenis` dipanggil langsung untuk lapisan PT.
"""
import pytest

pytestmark = pytest.mark.anyio   # parametrize + anyio (pola KF-T8)

KSC, KANDA = "ent_ksc", "ent_kanda"
KUNCI = "tax.setor_pajak_jenis"
PAJAK = ("pajak.hutang_ppn", "pajak.hutang_pph23", "pajak.hutang_pph4_2", "pajak.hutang_lain")
BAWAAN = [("ppn", "PPN", "pajak.hutang_ppn"), ("pph23", "PPh 23", "pajak.hutang_pph23"),
          ("pph4_2", "PPh 4(2)", "pajak.hutang_pph4_2")]


def _baris(*jenis):
    return [{"aktif": a, "kode": k, "nama": n, "akun": ak} for (k, n, ak, a) in jenis]


async def _tulis(klien, h, nilai, *, scope="global", scope_id="", alasan="uji G1-B fondasi"):
    return await klien.put("/api/config/values", headers=h, json={"items": [{
        "key": KUNCI, "value": nilai, "scope_type": scope, "scope_id": scope_id, "reason": alasan}]})


async def _pulihkan(klien, h):
    await klien.post("/api/config/values/clear", headers=h, json={
        "key": KUNCI, "scope_type": "entity", "scope_id": KANDA, "reason": "pulihkan sesudah uji G1-B"})
    await klien.post("/api/config/values/reset", headers=h, json={"key": KUNCI, "reason": "pulihkan sesudah uji G1-B"})


async def test_G1B_T1_U1_kunci_pemetaan_pajak_tanpa_bawaan(klien, kepala_admin):
    """Empat kebutuhan akun modul Pajak terdaftar dengan bawaan kosong → status "belum diatur" di PT mana pun."""
    r = await klien.get("/api/gl/account-mappings", headers=kepala_admin, params={"entity_id": KSC})
    assert r.status_code == 200, r.text
    j = r.json()
    assert {"id": "pajak", "label": "Pajak"} in j["modules"]
    baris = {x["key"]: x for x in j["rows"]}
    for k in PAJAK:
        assert k in baris, k
        assert baris[k]["module"] == "pajak"
        assert baris[k]["default"] == "" and baris[k]["account_code"] == "" and baris[k]["status"] == "unset", baris[k]
        assert baris[k]["allowed_types"] == ["liability"] and baris[k]["required"] is False   # tidak menahan kesiapan PT


async def test_G1B_T1_U2_pemetaan_pajak_hanya_akun_kewajiban(klien, kepala_admin):
    """Akun beban ditolak (kebutuhan ini hanya menerima Kewajiban); 2-1300 Hutang Pajak Lainnya diterima per PT."""
    r = await klien.put("/api/gl/account-mappings/pajak.hutang_pph23", headers=kepala_admin, json={
        "entity_id": KSC, "account_code": "6-4000", "reason": "uji salah jenis akun"})
    assert r.status_code == 400 and "Kewajiban" in r.json()["detail"], r.text
    r = await klien.put("/api/gl/account-mappings/pajak.hutang_pph23", headers=kepala_admin, json={
        "entity_id": KSC, "account_code": "2-1300", "reason": "uji pemetaan PPh 23"})
    assert r.status_code == 200, r.text
    from services import gl_mapping_service as glm
    assert await glm.account_for("pajak.hutang_pph23", KSC) == "2-1300"
    assert await glm.account_for("pajak.hutang_pph23", KANDA) == ""   # PT lain tetap kosong (tidak ditebak)
    r = await klien.post("/api/gl/account-mappings/pajak.hutang_pph23/reset", headers=kepala_admin, json={
        "entity_id": KSC, "reason": "pulihkan sesudah uji"})
    assert r.status_code == 200, r.text


async def test_G1B_T1_U3_jenis_bawaan_tiga_baris(aplikasi):
    from services import tax_remittance_service as svc
    jenis = await svc.daftar_jenis(KSC)
    assert [(j["kode"], j["nama"], j["akun_key"]) for j in jenis] == BAWAAN
    assert jenis[0]["akun_label"] == "Hutang PPN (setor PPN)"


async def test_G1B_T1_U4_tambah_jenis_global_dan_lapisan_pt(klien, kepala_admin):
    """Global: tambah PPh 25 (akun Hutang pajak lainnya) → terbaca di dua PT. Lapisan PT ent_kanda: PPN dimatikan →
    hanya ent_kanda yang berubah; `semua=True` tetap memuat baris nonaktif."""
    from services import tax_remittance_service as svc
    tiga = [(k, n, a, True) for k, n, a in BAWAAN]
    try:
        r = await _tulis(klien, kepala_admin, _baris(*tiga, ("pph25", "PPh 25", "pajak.hutang_lain", True)))
        assert r.status_code == 200, r.text
        for eid in (KSC, KANDA):
            assert [j["kode"] for j in await svc.daftar_jenis(eid)] == ["ppn", "pph23", "pph4_2", "pph25"]
        tanpa_ppn = [("ppn", "PPN", "pajak.hutang_ppn", False)] + tiga[1:]
        r = await _tulis(klien, kepala_admin, _baris(*tanpa_ppn), scope="entity", scope_id=KANDA)
        assert r.status_code == 200, r.text
        assert [j["kode"] for j in await svc.daftar_jenis(KANDA)] == ["pph23", "pph4_2"]
        assert [j["kode"] for j in await svc.daftar_jenis(KANDA, semua=True)] == ["ppn", "pph23", "pph4_2"]
        assert [j["kode"] for j in await svc.daftar_jenis(KSC)] == ["ppn", "pph23", "pph4_2", "pph25"]
        with pytest.raises(svc.SetorPajakError, match="Pilihan: PPh 23, PPh 4\\(2\\)"):
            await svc.jenis_dari_kode(KANDA, "ppn")
        assert (await svc.jenis_dari_kode(KSC, "PPN"))["akun_key"] == "pajak.hutang_ppn"
    finally:
        await _pulihkan(klien, kepala_admin)
    assert [(j["kode"], j["nama"], j["akun_key"]) for j in await svc.daftar_jenis(KANDA)] == BAWAAN


@pytest.mark.parametrize("nilai, pesan", [
    ([], "paling sedikit satu jenis"),
    ([{"aktif": True, "kode": "PPN!", "nama": "PPN", "akun": "pajak.hutang_ppn"}], "kode harus"),
    ([{"aktif": True, "kode": "ppn", "nama": "", "akun": "pajak.hutang_ppn"}], "nama wajib"),
    ([{"aktif": True, "kode": "ppn", "nama": "PPN", "akun": "penjualan.ppn_keluaran"}], "tidak dikenal"),
    ([{"aktif": True, "kode": "ppn", "nama": "PPN", "akun": "pajak.hutang_ppn"},
      {"aktif": True, "kode": "ppn", "nama": "PPN lain", "akun": "pajak.hutang_ppn"}], "dua kali"),
    ([{"aktif": "ya", "kode": "ppn", "nama": "PPN", "akun": "pajak.hutang_ppn"}], "Ya atau Tidak"),
])
async def test_G1B_T1_U5_isi_tak_sah_ditolak(klien, kepala_admin, nilai, pesan):
    r = await _tulis(klien, kepala_admin, nilai)
    assert r.status_code == 400, r.text
    assert pesan in r.json()["detail"], r.text


async def test_G1B_T1_U6_wajib_alasan(klien, kepala_admin):
    r = await klien.put("/api/config/values", headers=kepala_admin, json={"items": [{
        "key": KUNCI, "value": _baris(*[(k, n, a, True) for k, n, a in BAWAAN]), "scope_type": "global",
        "scope_id": "", "reason": ""}]})
    assert r.status_code == 400, r.text
