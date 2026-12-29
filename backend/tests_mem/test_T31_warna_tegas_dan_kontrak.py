"""T-31 lanjutan — warna dibandingkan lewat id Pustaka, lalu Pantone, lalu nama yang sudah dirapikan.

Kode pabrik di belakang nama ("NAVY 5A") bukan warna lain: orangnya diminta menegaskan sekali, dan jawabannya disimpan. Pemeriksaan di muka
dan ACC-nya memakai labdip yang sama; proofing tidak ditolak karena labdip lama berwarna lain. Kontrak harga lahir bersama barangnya:
pemenang yang barangnya belum ada menyimpan isinya dulu."""
import pytest

from core_utils import now_iso
from pembantu_g1h import KSC, buat_dunia, uid
from test_T31_warna_labdip_varian import _acc, _barang, _isi, _pustaka, _putus

pytestmark = pytest.mark.anyio


@pytest.fixture(scope="module")
async def d(db):
    return await buat_dunia(db)


async def _varian(db, s, label, nilai="", kode="VRN"):
    """Ganti pilihan warna spesifikasi `s` menjadi varian berlabel `label`."""
    await db.product_templates.update_one({"id": s["tpl"]}, {"$set": {"axes": [{"key": "color", "label": "Warna", "options": [
        {"code": kode, "label": label, "value": nilai}, {"code": "HTM", "label": "Hitam", "value": "HTM"}]}]}})
    await db.md_specs.update_one({"id": s["spec"]}, {"$set": {"variant_options": {"color": kode}, "variant_attrs": {"color": label}}})


async def _labdip_lama(db, d, s, warna, **isi):
    """Labdip lain di spesifikasi yang sama, yang sudah ACC."""
    snap = {"supplier_id": d["a"], "supplier_name": "Pencelup A", "partner_kind": "makloon"}
    i = uid("smp")
    await db.md_samples.insert_one({"id": i, "number": f"KSC/SMP-{i[-8:]}", "title": "Labdip lain", "entity_id": KSC, "status": "in_progress", "sample_types": ["labdip"],
                                    "spec_id": s["spec"], "unit": "yard", "timeline": [], "color_target": warna, "participants": [{**snap, "status": "invited", "rounds": 1}],
                                    "rounds": [{"id": uid("rnd"), "round_no": 1, **snap, "type_code": "labdip", "status": "assessed", "result": "acc"}],
                                    "created_at": "2099-01-01T00:00:00+00:00", **isi})
    return i


async def _kontrak(db, s):
    n = (await db.md_samples.find_one({"id": s["smp"]}, {"_id": 0}))["number"]
    return await db.supplier_contracts.find({"sample_ref": n}, {"_id": 0}).to_list(5)


# ═══ 1. Aturan pembandingnya ════════════════════════════════════════════════════════════════════════════════════════
async def test_urutan_pembanding(db):
    from services.rnd_flow_service import banding_warna
    k1, k2 = (f"19-{4000 + int(uid('p')[-3:], 16) % 900} TCX" for _ in range(2))
    a, b = await _pustaka(db, "Navy", k1), await _pustaka(db, "Navy", "18-1000 TCX" if k1 == k2 else k2)

    def t(c):
        return {"color_id": c["id"], "code": c["code"], "name": c["name"], "pantone_code": c["pantone_code"]}

    def v(label, nilai="", kode="KODE", **x):
        return {"variant_options": {"color": kode}, "color_name": label, "color_code": nilai or kode, **x}
    kasus = [
        (t(a), v("Biru laut", a["code"]), "sama"),                                       # id Pustaka sama, namanya di induk lain
        ({"name": "Biru pelanggan", "pantone_code": k1.replace("TCX", "TPX")}, v("Biru laut", a["code"]), "sama"),   # nomor Pantone sama
        ({"name": "navy", "pantone_code": "11-0601 TCX"}, v("Navy", a["code"]), "ragu"),   # nama sama, Pantone beda
        (t(b), v("NAVY", a["code"]), "ragu"),
        ({"name": "Biru-Dongker"}, v("BIRU  DONGKER"), "sama"),
        ({"name": "NAVY"}, v("NAVY 5A"), "ragu"), ({"name": "NAVY 5A"}, v("Navy"), "ragu"), ({"name": "Navy 5A"}, v("NAVY 5-A"), "ragu"),
        ({"name": "Navy"}, v("10"), "ragu"), ({"name": "Denim Blue"}, v("DENIM BLUE 11A"), "ragu"),
        ({"name": "NAVY"}, v("HITAM 1A"), "beda"), ({"name": "Biru"}, v("Biru Dongker"), "beda"), ({"name": "Biru Dongker"}, v("Hitam"), "beda"),
        ({"hex": "#101010"}, v("Hitam"), "sama"), ({"name": "Navy"}, {"variant_options": {}}, "sama"),
    ]
    salah = [(x.get("name"), y.get("color_name"), h, r) for x, y, h in kasus if (r := await banding_warna(x, y)) != h]
    assert salah == []


# ═══ 2. Ditegaskan sekali ═══════════════════════════════════════════════════════════════════════════════════════════
async def test_akhiran_kode_pabrik_ditegaskan_sekali(klien, kepala_admin, db, d):
    s = await _isi(db, d, {"name": "NAVY", "hex": "#1F2A44"})
    await _varian(db, s, "NAVY 5A")
    r = await _putus(klien, kepala_admin, s, d)
    assert r.status_code == 409 and r.json()["detail"]["code"] == "WARNA_PERLU_DITEGASKAN", r.text
    assert "NAVY" in r.json()["detail"]["message"] and "NAVY 5A" in r.json()["detail"]["message"]
    smp = await db.md_samples.find_one({"id": s["smp"]}, {"_id": 0})
    assert smp["status"] == "in_progress" and "saga_lock" not in smp and await _kontrak(db, s) == []
    rinci = (await klien.get(f"/api/rnd/samples/{s['smp']}", headers=kepala_admin)).json()["master_data"]["kode_sku"]
    assert "NAVY 5A" in rinci["warna_ragu"] and not rinci.get("warna_beda")                                       # layarnya bertanya sebelum ditekan
    r = await klien.post(f"/api/rnd/samples/{s['smp']}/decide", headers=kepala_admin, json={
        "supplier_id": d["a"], "reason_code": "mutu_terbaik", "price": 9000, "approve_spec": True, "override_reason": "uji warna tanpa uji wajib", "warna_sama": True})
    assert r.status_code == 200 and r.json()["decision"]["product_id"], r.text
    spec = await db.md_specs.find_one({"id": s["spec"]}, {"_id": 0})
    assert spec["warna_ditegaskan"]["varian"] == "VRN" and spec["warna_ditegaskan"]["by"] and any("ditegaskan" in t["note"].lower() or "ditegaskan" in str(t).lower() for t in spec["timeline"])


async def test_penegasan_tidak_ditanya_lagi_tetapi_berlaku_untuk_varian_itu_saja(klien, kepala_admin, db, d):
    s = await _isi(db, d, {"name": "NAVY", "hex": "#1F2A44"})
    await _varian(db, s, "NAVY 5A")
    assert (await _putus(klien, kepala_admin, s, d, acc=False)).status_code == 200
    assert (await _acc(klien, kepala_admin, s)).status_code == 409
    from services.rnd_flow_service import catat_tegas
    warna = (await db.md_samples.find_one({"id": s["smp"]}, {"_id": 0}))["color_target"]
    await db.md_specs.update_one({"id": s["spec"]}, {"$set": {"warna_ditegaskan": catat_tegas(warna, {"variant_options": {"color": "VRN"}}, "Budi")}})
    rinci = (await klien.get(f"/api/rnd/specs/{s['spec']}", headers=kepala_admin)).json()["kode_sku"]
    assert not rinci.get("warna_ragu") and not rinci.get("warna_beda")
    await _varian(db, s, "NAVY 6A", kode="VR6")
    assert (await _acc(klien, kepala_admin, s)).status_code == 409                                                # varian lain: ditanya lagi
    await _varian(db, s, "NAVY 5A")
    assert (await _acc(klien, kepala_admin, s)).status_code == 200


async def test_menyimpan_spesifikasi_yang_ragu_tidak_ditolak(klien, kepala_admin, db, d):
    c = await _pustaka(db, "Navy")
    s = await _isi(db, d, {"color_id": c["id"], "code": c["code"], "name": c["name"], "hex": c["hex"]})
    await _varian(db, s, "NAVY 5A")
    r = await klien.patch(f"/api/rnd/specs/{s['spec']}", headers=kepala_admin, json={"notes": "varian pabrik"})
    assert r.status_code == 200, r.text


# ═══ 3. Labdip acuannya satu ════════════════════════════════════════════════════════════════════════════════════════
async def test_di_muka_dan_acc_memakai_labdip_yang_sedang_diputus(klien, kepala_admin, db, d):
    """Ada labdip lain yang lebih baru dan berwarna lain: dulu pemeriksaan di muka lolos, ACC-nya gagal, dan kontraknya telanjur lahir."""
    s = await _isi(db, d, {"name": "Navy", "hex": "#1F2A44"}, varian="NVYX")
    await _labdip_lama(db, d, s, {"name": "Merah Marun", "hex": "#700000"})
    r = await _putus(klien, kepala_admin, s, d)
    assert r.status_code == 200 and not r.json()["decision"].get("master_error"), r.text
    (p,), (k,) = await _barang(db, s), await _kontrak(db, s)
    assert k["product_id"] == p["id"] and r.json()["decision"]["contract_id"] == k["id"]


async def test_acc_belakangan_memakai_labdip_yang_menang(klien, kepala_admin, db, d):
    s = await _isi(db, d, {"name": "Navy", "hex": "#1F2A44"}, varian="NVYX")
    await _labdip_lama(db, d, s, {"name": "Merah Marun", "hex": "#700000"})
    assert (await _putus(klien, kepala_admin, s, d, acc=False)).status_code == 200
    assert (await _acc(klien, kepala_admin, s)).status_code == 200


@pytest.mark.parametrize("terpisah", [False, True])
async def test_proofing_tidak_ditolak_karena_labdip_lama_warna_lain(klien, kepala_admin, db, d, terpisah):
    s = await _isi(db, d, {"name": "Hitam", "hex": "#101010"}, jenis=("proofing",))
    await _labdip_lama(db, d, s, {"name": "Biru Dongker", "hex": "#1F2A44"}, status="decided", decision={"decided_at": "2026-01-01T00:00:00+00:00"},
                       created_at="2026-01-01T00:00:00+00:00")
    r = await _putus(klien, kepala_admin, s, d, acc=not terpisah)
    assert r.status_code == 200, r.text
    if terpisah:
        assert (await _acc(klien, kepala_admin, s)).status_code == 200
    assert len(await _barang(db, s)) == 1


async def test_proofing_tetap_dijaga_warna_targetnya_sendiri(klien, kepala_admin, db, d):
    s = await _isi(db, d, {"name": "Merah Marun", "hex": "#700000"}, jenis=("proofing",))                         # variannya Hitam
    await _labdip_lama(db, d, s, {"name": "Biru Dongker", "hex": "#1F2A44"})
    r = await _putus(klien, kepala_admin, s, d)
    assert r.status_code == 400 and "Merah Marun" in r.json()["detail"] and "Biru" not in r.json()["detail"], r.text


# ═══ 4. Kontrak lahir bersama barangnya ═════════════════════════════════════════════════════════════════════════════
async def test_pemenang_tanpa_barang_menyimpan_isi_kontraknya_dulu(klien, kepala_admin, db, d):
    s = await _isi(db, d, {"name": "Navy", "hex": "#1F2A44"}, varian="NVYX")
    r = await _putus(klien, kepala_admin, s, d, acc=False)
    assert r.status_code == 200, r.text
    dec = r.json()["decision"]
    assert await _kontrak(db, s) == [] and not dec["contract_id"] and dec["price"] == 9000 and "contract_pending" in dec
    assert (await _acc(klien, kepala_admin, s)).status_code == 200
    (p,), (k,) = await _barang(db, s), await _kontrak(db, s)
    dec = (await db.md_samples.find_one({"id": s["smp"]}, {"_id": 0}))["decision"]
    assert (k["product_id"], k["tariff_rate"], dec["contract_id"], dec["contract_number"], dec["product_id"]) == (p["id"], 9000, k["id"], k["contract_number"], p["id"])
    assert "contract_pending" not in dec


async def test_syarat_kontrak_yang_menunggu_tidak_memuat_pemasok_atau_harga(klien, kepala_admin, db, d, akun, sesi):
    s = await _isi(db, d, {"name": "Navy", "hex": "#1F2A44"}, varian="NVYX")
    assert (await _putus(klien, kepala_admin, s, d, acc=False)).status_code == 200
    tunggu = (await db.md_samples.find_one({"id": s["smp"]}, {"_id": 0}))["decision"]["contract_pending"]
    assert set(tunggu) == {"moq", "lead_time_days", "valid_to", "borongan"}
    r = await klien.get(f"/api/rnd/samples/{s['smp']}", headers=await sesi(await akun("sales")))
    assert r.status_code in (200, 403) and "contract_pending" not in r.text and "9000" not in r.text, r.text[:300]


@pytest.mark.parametrize("galat", ["rnd", "http"])
async def test_acc_yang_gagal_di_tengah_tidak_meninggalkan_kontrak(klien, kepala_admin, db, d, monkeypatch, galat):
    """Lolos pemeriksaan di muka, lalu keadaannya berubah: pemenangnya tetap tersimpan, kontraknya menunggu barangnya."""
    from fastapi import HTTPException
    from services import rnd_spec_service as specs
    s = await _isi(db, d, {"name": "Navy", "hex": "#1F2A44"}, varian="NVYX")

    async def gagal(*_a, **_k):
        raise specs.WarnaBeda("berubah") if galat == "rnd" else HTTPException(409, "kode sudah dipakai")
    with monkeypatch.context() as m:
        m.setattr(specs, "approve_spec", gagal)
        r = await _putus(klien, kepala_admin, s, d)
    assert r.status_code == 200 and r.json()["decision"]["master_error"], r.text
    assert await _kontrak(db, s) == [] and await _barang(db, s) == []
    assert (await _acc(klien, kepala_admin, s)).status_code == 200
    (p,), (k,) = await _barang(db, s), await _kontrak(db, s)
    assert k["product_id"] == p["id"]


async def test_kontrak_yang_pasti_ditolak_diketahui_sebelum_barangnya_lahir(klien, kepala_admin, db, d, monkeypatch):
    from services import contract_service as cs
    s = await _isi(db, d, {"name": "Navy", "hex": "#1F2A44"}, varian="NVYX")
    asli = cs._validate_core

    def tolak(doc):
        if doc.get("sample_ref"):
            raise cs.ContractError("Masa berlaku kontrak tidak valid.")
        return asli(doc)
    monkeypatch.setattr(cs, "_validate_core", tolak)
    r = await _putus(klien, kepala_admin, s, d)
    assert r.status_code == 400 and "Masa berlaku" in r.json()["detail"], r.text
    smp = await db.md_samples.find_one({"id": s["smp"]}, {"_id": 0})
    assert smp["status"] == "in_progress" and "saga_lock" not in smp and await _barang(db, s) == []


async def test_diulang_tidak_melahirkan_kontrak_kedua(klien, kepala_admin, db, d):
    """Mati sesudah kontraknya tertulis, sebelum tercatat di keputusannya."""
    from services import rnd_sample_service as rss
    s = await _isi(db, d, {"name": "Navy", "hex": "#1F2A44"}, varian="NVYX")
    assert (await _putus(klien, kepala_admin, s, d, acc=False)).status_code == 200
    smp = await db.md_samples.find_one({"id": s["smp"]}, {"_id": 0})
    dec = dict(smp["decision"])
    pid = uid("prd")
    await db.products.insert_one({"id": pid, "sku": pid, "name": "Uji", "base_unit": "yard", "status": "active", "created_at": now_iso()})
    for _ in range(2):
        await rss._lahirkan_kontrak(smp, dict(dec), pid, "Uji")
    assert len(await _kontrak(db, s)) == 1
