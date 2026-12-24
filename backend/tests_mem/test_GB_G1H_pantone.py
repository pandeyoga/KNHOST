"""G1-H (X1-06) — kode Pantone warna Pustaka diubah di Pustaka Warna, bukan di permintaan sample.

Dulu perubahan di sample diterima tanpa berbekas: labdip tetap tertahan "kode Pantone WAJIB jelas"."""
import pytest

from core_utils import now_iso
from pembantu_g1h import KSC, uid

pytestmark = pytest.mark.anyio


async def _sample(db, warna):
    smp = uid("smp")
    await db.md_samples.insert_one({"id": smp, "number": f"KSC/SMP-{smp[-4:]}", "title": "Labdip uji", "entity_id": KSC, "status": "draft",
                                    "sample_types": ["labdip"], "unit": "yard", "color_target": warna, "timeline": [], "created_at": now_iso()})
    return smp


async def _warna_pustaka(db, pantone=""):
    c = {"id": uid("col"), "code": f"KN-{uid('x')[-5:].upper()}", "name": "Hijau Uji", "hex": "#2E7D32", "status": "active", "pantone_code": pantone}
    await db.color_library.insert_one(dict(c))
    return c


async def test_pantone_warna_pustaka_tidak_diubah_dari_sample(klien, kepala_admin, db):
    c = await _warna_pustaka(db)
    lama = {"color_id": c["id"], "code": c["code"], "name": c["name"], "hex": c["hex"], "pantone_code": ""}
    smp = await _sample(db, lama)
    for isi in ({"color_id": c["id"], "pantone_code": "17-5641 TCX"}, {"code": c["code"], "pantone_code": "17-5641 TCX"},
                {"pantone_code": "17-5641 TCX"}):
        r = await klien.patch(f"/api/rnd/samples/{smp}", headers=kepala_admin, json={"color_target": isi})
        assert r.status_code == 400 and "Pustaka Warna" in r.json()["detail"] and c["code"] in r.json()["detail"], r.text
        assert (await db.md_samples.find_one({"id": smp}, {"_id": 0}))["color_target"] == lama
    # Setelah Pustaka Warna dilengkapi, memilih ulang warna yang sama (dengan Pantone yang sama) tetap diterima.
    await db.color_library.update_one({"id": c["id"]}, {"$set": {"pantone_code": "17-5641 TCX"}})
    r = await klien.patch(f"/api/rnd/samples/{smp}", headers=kepala_admin,
                          json={"color_target": {"color_id": c["id"], "pantone_code": "17-5641 tcx"}})
    assert r.status_code == 200, r.text
    assert (await db.md_samples.find_one({"id": smp}, {"_id": 0}))["color_target"]["pantone_code"] == "17-5641 TCX"


async def test_warna_baru_tetap_bisa_diisi_pantonenya(klien, kepala_admin, db):
    smp = await _sample(db, {"color_id": "", "code": "", "name": "Jingga Uji", "hex": "#E65100", "pantone_code": "", "new_color": True})
    r = await klien.patch(f"/api/rnd/samples/{smp}", headers=kepala_admin, json={"color_target": {"pantone_code": "16-1359 TCX"}})
    assert r.status_code == 200, r.text
    ct = (await db.md_samples.find_one({"id": smp}, {"_id": 0}))["color_target"]
    assert (ct["name"], ct["hex"], ct["pantone_code"]) == ("Jingga Uji", "#E65100", "16-1359 TCX")


async def test_salinan_lama_yang_dikirim_ulang_tidak_ditolak(klien, kepala_admin, db):
    """Layar yang mengirim ulang warna tersimpan (Pantone Pustaka sudah berubah sejak itu) bukan perubahan Pantone."""
    c = await _warna_pustaka(db, "17-5641 TCX")
    lama = {"color_id": c["id"], "code": c["code"], "name": c["name"], "hex": c["hex"], "pantone_code": "18-0000 TCX"}
    smp = await _sample(db, lama)
    r = await klien.patch(f"/api/rnd/samples/{smp}", headers=kepala_admin, json={"title": "Judul baru", "color_target": lama})
    assert r.status_code == 200, r.text
    assert (await db.md_samples.find_one({"id": smp}, {"_id": 0}))["color_target"]["pantone_code"] == "17-5641 TCX"


async def test_spesifikasi_memakai_aturan_yang_sama(klien, kepala_admin, db):
    c = await _warna_pustaka(db)
    sid = uid("spec")
    await db.md_specs.insert_one({"id": sid, "number": f"KSC/SPEC-{sid[-4:]}", "title": "Uji", "status": "draft", "entity_id": KSC, "timeline": [],
                                  "target": {}, "color_target": {"color_id": c["id"], "code": c["code"]}, "created_at": now_iso()})
    r = await klien.patch(f"/api/rnd/specs/{sid}", headers=kepala_admin,
                          json={"color_target": {"color_id": c["id"], "pantone_code": "17-5641 TCX"}})
    assert r.status_code == 400 and "Pustaka Warna" in r.json()["detail"], r.text
