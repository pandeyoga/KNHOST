"""Perbaikan tinjauan akhir G5 (kursi makloon M-6, G5-D) — `makloon.urutan_sumber_hasil` hanya mengatur URUTAN tingkat
sumber angka hasil (rancangan G5-D: tujuh tingkat, bawaan = permutasi lengkap); daftar tanpa tingkat kontrak, atau kosong,
dulu diterima dan kontrak mitra diabaikan diam-diam (O12-1 "kontrak mitra menimpa" padam tanpa pesan).

Probe peninjau `probe-kkm/test_probe_kkm.py::test_P2` diangkat:
* simpan — daftar yang tidak memuat SEMUA tingkat ditolak berkalimat (registri: `lengkap=True`, berlaku umum untuk daftar
  berurutan yang hanya mengatur urutan); urutan lain yang lengkap tetap boleh (contoh bantuan: aturan artikel di atas kontrak);
* baca — nilai tak lengkap yang terlanjur tersimpan (sebelum perbaikan) dilengkapi: tingkat yang hilang ditambahkan di
  akhir menurut urutan bawaan, jadi kontrak tidak pernah hilang diam-diam; pemilih murni memakai aturan yang sama.
Tingkat `tahap` di atas `resep` (M-8) TIDAK diubah — pertanyaan pemilik.
"""
import pytest

pytestmark = pytest.mark.anyio
KUNCI = "makloon.urutan_sumber_hasil"
KSC = "ent_ksc"
KONTRAK = {"contract_number": "KTR-1", "shrinkage_pct": 5, "yield_factor": 0, "byproduct_pct": 0}


def test_M6_P2_simpan_tanpa_tingkat_kontrak_atau_kosong_ditolak():
    import config_registry as registry
    entry = registry.require(KUNCI)
    assert entry["lengkap"] is True and entry["ordered"] is True
    for nilai in (["tahap", "resep"], [], ["kontrak_artikel", "mitra_artikel", "mitra_tahap", "artikel_tahap", "tahap",
                                           "resep"]):
        with pytest.raises(ValueError) as e:
            registry.coerce(entry, nilai)
        assert "hanya mengatur urutan" in str(e.value) and "Kontrak mitra" in str(e.value), str(e.value)
    # permutasi lengkap lain tetap sah (contoh teks bantuan: aturan hasil artikel di atas kontrak)
    baru = ["kontrak_artikel", "mitra_artikel", "artikel_tahap", "kontrak", "mitra_tahap", "tahap", "resep"]
    assert registry.coerce(entry, baru) == baru
    assert registry.coerce(entry, entry["default"]) == entry["default"]


def test_M6_lengkap_hanya_untuk_daftar_pilihan_berurutan():
    import config_registry as registry
    with pytest.raises(ValueError):
        registry.E("uji.g5fix.lengkap_salah", group="pembelian", section="makloon-hasil", type="list", items="options",
                   options=({"value": "a", "label": "A"},), default=["a"], label="x", help="x", impact="x",
                   consumers=("uji",), lengkap=True)
    assert registry.get("uji.g5fix.lengkap_salah") is None
    tanpa = [e["key"] for e in registry.all_entries() if e.get("lengkap") and not (e["items"] == "options" and e["ordered"])]
    assert tanpa == []


async def test_M6_simpan_lewat_api_ditolak_400(klien, kepala_admin):
    r = await klien.get("/api/config/effective", headers=kepala_admin, params={"group": "pembelian"})
    assert r.status_code == 200, r.text
    by = {it["key"]: it for it in r.json()["items"]}
    assert by[KUNCI]["lengkap"] is True and by[KUNCI]["ordered"] is True   # layar: tanpa tombol hapus
    r = await klien.put("/api/config/values", headers=kepala_admin, json={"items": [{
        "key": KUNCI, "value": ["tahap", "resep"], "scope_type": "entity", "scope_id": KSC,
        "reason": "uji G5-fix M-6: buang kontrak"}]})
    assert r.status_code == 400 and "hanya mengatur urutan" in r.text, r.text


async def test_M6_baca_nilai_tak_lengkap_dilengkapi_kontrak_tidak_hilang(klien, kepala_admin, db):
    from services import config_resolver as resolver
    from services import makloon_order_service as mos
    baru = ["tahap", "resep", "kontrak_artikel", "mitra_artikel", "kontrak", "mitra_tahap", "artikel_tahap"]
    r = await klien.put("/api/config/values", headers=kepala_admin, json={"items": [{
        "key": KUNCI, "value": baru, "scope_type": "entity", "scope_id": KSC, "reason": "uji G5-fix M-6 baca"}]})
    assert r.status_code == 200, r.text
    # nilai tak lengkap yang terlanjur tersimpan sebelum perbaikan (ditimpa langsung, melewati pemeriksa simpan)
    res = await db.config_values.update_many({"key": KUNCI, "scope_type": "entity", "scope_id": KSC},
                                             {"$set": {"value": ["tahap", "resep"]}})
    assert res.modified_count >= 1
    try:
        urutan = await mos.urutan_sumber_hasil(KSC)
    finally:
        await resolver.clear_layer(KUNCI, scope_type="entity", scope_id=KSC, actor="uji", reason="uji G5-fix M-6 selesai")
    assert urutan == ["tahap", "resep", "kontrak_artikel", "mitra_artikel", "kontrak", "mitra_tahap", "artikel_tahap"]
    assert await mos.urutan_sumber_hasil(KSC) == list(mos.SUMBER_HASIL)


def test_M6_P2_pemilih_murni_tidak_membuang_kontrak():
    from services.makloon_order_service import resolve_shrink_yield
    bawaan = resolve_shrink_yield({}, {}, KONTRAK, {"default_shrinkage_pct": 3})
    assert (bawaan["shrink"], bawaan["shrink_src"]) == (5.0, "kontrak KTR-1")
    for urutan in (["tahap", "resep"], []):
        par = resolve_shrink_yield({}, {}, KONTRAK, {"default_shrinkage_pct": 3}, aturan={}, urutan=urutan)
        assert (par["shrink"], par["shrink_src"]) == (5.0, "kontrak KTR-1"), (urutan, par)
    # urutan lengkap yang disengaja tetap dihormati: resep di atas kontrak → resep menang
    par = resolve_shrink_yield({}, {"waste_pct": 2}, KONTRAK, {"default_shrinkage_pct": 3}, aturan={},
                               urutan=["resep", "kontrak_artikel", "mitra_artikel", "kontrak", "mitra_tahap",
                                       "artikel_tahap", "tahap"])
    assert (par["shrink"], par["shrink_src"]) == (2.0, "resep proses")
