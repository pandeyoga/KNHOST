"""G3-E2 T8 — data layar Aset Tetap: `GET /fixed-assets/meta` memuat pilihan metode, aturan bulan pertama, dan status
penyusutan otomatis PT yang dipilih (layar menampilkan nilai yang DIPAKAI mesin, `02` §4 L6)."""
from _aset_g3e2 import KANDA, KSC, URL, cabut_pengaturan, simpan_pengaturan


async def test_G3E2_T8_meta_metode_bulan_pertama_otomatis(klien, kepala_admin):
    await simpan_pengaturan(klien, kepala_admin, "aset.penyusutan_otomatis", True, "entity", KSC)
    await simpan_pengaturan(klien, kepala_admin, "aset.tanggal_penyusutan_otomatis", 3, "entity", KSC)
    await simpan_pengaturan(klien, kepala_admin, "aset.bulan_pertama", "batas_tanggal", "entity", KSC)
    try:
        ksc = (await klien.get(f"{URL}/meta", headers=kepala_admin, params={"entity_id": KSC})).json()
        kanda = (await klien.get(f"{URL}/meta", headers=kepala_admin, params={"entity_id": KANDA})).json()
    finally:
        await cabut_pengaturan(klien, kepala_admin, "aset.bulan_pertama", KSC)
        await cabut_pengaturan(klien, kepala_admin, "aset.tanggal_penyusutan_otomatis", KSC)
        await cabut_pengaturan(klien, kepala_admin, "aset.penyusutan_otomatis", KSC)
    assert [m["value"] for m in ksc["methods"]] == ["straight_line", "declining_balance", "double_declining",
                                                    "sum_of_years", "units_of_production"]
    assert ksc["methods"][2]["label"] == "Saldo menurun ganda"
    assert ksc["auto"] == {"enabled": True, "day": 3} and kanda["auto"] == {"enabled": False, "day": 1}
    assert ksc["first_month"] == {"rule": "batas_tanggal", "cutoff_day": 15}
    assert kanda["first_month"] == {"rule": "bulan_perolehan", "cutoff_day": 15}
    pm = next(c for c in ksc["categories"] if c["name"] == "Peralatan & Mesin")
    assert (pm["method"], pm["method_label"], pm["life_months"], pm["asset_account"]) == (
        "straight_line", "Garis lurus", 60, "1-2100")
