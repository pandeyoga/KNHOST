"""G5-D (MK-5) — rumus hasil/susut makloon per tahap, per artikel, per mitra (bertanggal) + perkiraan hasil jadi.

Rencana: docs/superpowers/plans/2026-11-29-g5-d-rumus-makloon.md. Sumber: audit
docs/audit/permintaan-pemilik-2026-11-29/15_wip_makloon_rantai.md §5; keputusan O12-1…O12-4 + tambahan pemilik 3
("rumus bisa di set, beda per artikel dan supplier"). PT uji `ent_ksc`, admin seed.

Fixture dokumen (produk, mitra, kontrak, roll, langkah diterima) disisipkan langsung = fixture; aturan, SPK, rencana,
pratinjau, perkiraan dijalankan lewat API = alur.
"""
import pytest

from g5d_bantu import KSC, KSC2, aturan, buat_rantai, hari


@pytest.fixture(scope="module")
async def rantai(db):
    return await buat_rantai(db)


# ═══ Task 1 — tabel Aturan Hasil bertanggal ═════════════════════════════════════════════════════════════════════════

async def test_G5D_T1_U1_versi_berlaku_menurut_tanggal(klien, kepala_admin, rantai):
    """Celup: 4 % sejak hari ini, 5 % sejak +10 hari → dibaca 4 hari ini, 5 pada +10; daftar "berlaku" memuat 4 dan versi
    mendatang 5 (bertanda mendatang)."""
    from services import makloon_hasil_service as mh
    d = rantai
    await aturan(klien, kepala_admin, stage_code="celup", artikel_id=d["tplV"], susut_pct=4)
    await aturan(klien, kepala_admin, stage_code="celup", artikel_id=d["tplV"], susut_pct=5, berlaku_dari=hari(10))
    kini = await mh.aturan_berlaku(KSC, "celup", d["tplV"], "", hari())
    nanti = await mh.aturan_berlaku(KSC, "celup", d["tplV"], "", hari(10))
    assert kini["artikel_tahap"]["susut_pct"] == 4 and nanti["artikel_tahap"]["susut_pct"] == 5
    assert "tahap" not in kini and "mitra_artikel" not in kini
    r = await klien.get("/api/makloon-hasil/aturan", headers=kepala_admin,
                        params={"stage_code": "celup", "artikel_id": d["tplV"]})
    assert r.status_code == 200, r.text
    rows = r.json()["items"]
    assert [(x["susut_pct"], x["status_berlaku"]) for x in rows] == [(4, "berlaku"), (5, "mendatang")]
    assert rows[0]["tingkat"] == "artikel_tahap" and rows[0]["artikel_nama"].startswith("Jadi Lurik")


async def test_G5D_T1_U2_tidak_bisa_berlaku_mundur(klien, kepala_admin, rantai):
    r = await klien.post("/api/makloon-hasil/aturan", headers=kepala_admin,
                         json={"stage_code": "celup", "susut_pct": 3, "berlaku_dari": hari(-1)})
    assert r.status_code == 400, r.text
    assert "mundur" in r.json()["detail"]


async def test_G5D_T1_U3_batal_hanya_versi_mendatang(klien, kepala_admin, rantai):
    """Versi +5 hari dibatalkan (alasan wajib) → tidak terbaca pada +5; versi yang sudah berlaku → 409."""
    from services import makloon_hasil_service as mh
    d = rantai
    berlaku = await aturan(klien, kepala_admin, stage_code="celup", makloon_id=d["mC"], susut_pct=6)
    nanti = await aturan(klien, kepala_admin, stage_code="celup", makloon_id=d["mC"], susut_pct=7,
                         berlaku_dari=hari(5))
    r = await klien.post(f"/api/makloon-hasil/aturan/{nanti['id']}/batal", headers=kepala_admin, json={"alasan": ""})
    assert r.status_code == 400, r.text
    r = await klien.post(f"/api/makloon-hasil/aturan/{nanti['id']}/batal", headers=kepala_admin,
                         json={"alasan": "salah ketik angka"})
    assert r.status_code == 200, r.text
    assert (await mh.aturan_berlaku(KSC, "celup", "", d["mC"], hari(5)))["mitra_tahap"]["susut_pct"] == 6
    r = await klien.post(f"/api/makloon-hasil/aturan/{berlaku['id']}/batal", headers=kepala_admin,
                         json={"alasan": "coba batal"})
    assert r.status_code == 409, r.text
    assert "versi baru" in r.json()["detail"]


async def test_G5D_T1_U4_izin_bukan_nama_peran(klien, akun, sesi, peran_tanpa_acuan, peran_manajer_kosong, rantai):
    tulis = await peran_tanpa_acuan({"makloon": ["configure"]}, label="Atur Hasil G5D")
    baca = await peran_tanpa_acuan({"makloon_order": ["view"]}, label="Lihat SPK G5D")
    ht = await sesi(await akun(tulis))
    hb = await sesi(await akun(baca))
    hm = await sesi(await akun(await peran_manajer_kosong()))
    isi = {"stage_code": "tenun", "susut_pct": 2.5}
    r = await klien.post("/api/makloon-hasil/aturan", headers=ht, json=isi)
    assert r.status_code == 200, r.text
    assert r.json()["entity_id"] == KSC and r.json()["created_by"]
    assert (await klien.get("/api/makloon-hasil/aturan", headers=hb)).status_code == 200
    assert (await klien.post("/api/makloon-hasil/aturan", headers=hb, json=isi)).status_code == 403
    assert (await klien.get("/api/makloon-hasil/aturan", headers=hm)).status_code == 403
    assert (await klien.post("/api/makloon-hasil/aturan", headers=hm, json=isi)).status_code == 403


KASUS_U5 = [
    ({"stage_code": "tidak_ada", "susut_pct": 3}, "Tahapan Proses"),
    ({"stage_code": "screen", "susut_pct": 3}, "tidak mengubah kain"),
    ({"stage_code": "celup", "susut_pct": 101}, "0 sampai 100"),
    ({"stage_code": "celup"}, "Susut wajib"),
    ({"stage_code": "celup", "susut_pct": 3, "sisa_pct": -1}, "0 sampai 100"),
    ({"stage_code": "celup", "susut_pct": 3, "yield_factor": 0.9}, "alasan"),
]


async def test_G5D_T1_U5_validasi_isian(klien, kepala_admin, rantai):
    for isi, kata in KASUS_U5:
        r = await klien.post("/api/makloon-hasil/aturan", headers=kepala_admin, json=isi)
        assert r.status_code == 400, (isi, r.text)
        assert kata in r.json()["detail"], (isi, r.json()["detail"])


async def test_G5D_T1_U5b_validasi_artikel_dan_mitra(klien, kepala_admin, rantai):
    d = rantai
    r = await klien.post("/api/makloon-hasil/aturan", headers=kepala_admin,
                         json={"stage_code": "tenun", "artikel_id": "tpl_tidak_ada", "susut_pct": 3})
    assert r.status_code == 400 and "Artikel" in r.json()["detail"]
    # Tenun menghasilkan greige; artikel jadi bukan hasil tahap itu.
    r = await klien.post("/api/makloon-hasil/aturan", headers=kepala_admin,
                         json={"stage_code": "tenun", "artikel_id": d["tplV"], "susut_pct": 3})
    assert r.status_code == 400 and "Greige" in r.json()["detail"], r.text
    # Pencelup tidak mengerjakan tenun.
    r = await klien.post("/api/makloon-hasil/aturan", headers=kepala_admin,
                         json={"stage_code": "tenun", "makloon_id": d["mC"], "susut_pct": 3})
    assert r.status_code == 400 and "tidak mengerjakan" in r.json()["detail"], r.text
    # PT dari sesi: entity_id di isi permintaan diabaikan.
    j = await aturan(klien, kepala_admin, stage_code="tenun", artikel_id=d["tplG"], susut_pct=3, entity_id=KSC2)
    assert j["entity_id"] == KSC


async def test_G5D_T1_U6_akhiri_aturan_sejak_tanggal(klien, kepala_admin, rantai):
    from services import makloon_hasil_service as mh
    d = rantai
    await aturan(klien, kepala_admin, stage_code="pfd", artikel_id=d["tplP"], makloon_id=d["mB"], susut_pct=1.5)
    await aturan(klien, kepala_admin, stage_code="pfd", artikel_id=d["tplP"], makloon_id=d["mB"], aktif=False,
                 berlaku_dari=hari(3))
    assert (await mh.aturan_berlaku(KSC, "pfd", d["tplP"], d["mB"], hari(2)))["mitra_artikel"]["susut_pct"] == 1.5
    assert "mitra_artikel" not in await mh.aturan_berlaku(KSC, "pfd", d["tplP"], d["mB"], hari(3))
    r = await klien.get("/api/makloon-hasil/aturan/riwayat", headers=kepala_admin,
                        params={"stage_code": "pfd", "artikel_id": d["tplP"], "makloon_id": d["mB"]})
    assert r.status_code == 200, r.text
    assert [x["aktif"] for x in r.json()["items"]] == [False, True]
