"""G1-G (RV-05) — umpan balik desain tersimpan untuk penilai maupun desainer, dan pemberitahuannya sampai.

    python -m pytest "backend/tests_mem/test_GB_G1-G_umpan_balik_desain.py" -n 0 -q
"""
import ast
import uuid
from pathlib import Path

import pytest

BACKEND = Path(__file__).resolve().parents[1]
PT = "ent_ksc"


@pytest.fixture(scope="module")
async def desainer(akun):
    return await akun("designer")


async def _desain(db, pemilik) -> str:
    gid = f"dsg_g1g_{uuid.uuid4().hex[:8]}"
    await db.design_gallery.insert_one({
        "id": gid, "code": gid.upper(), "title": "Motif Uji", "entity_id": PT, "status": "in_review", "version": 1,
        "design_type": "pattern", "created_by": pemilik["name"], "created_by_id": pemilik["id"], "files": [],
        "feedback": [], "timeline": [], "created_at": "2026-12-01T03:00:00+00:00"})
    return gid


async def test_penilai_mengirim_umpan_balik_dan_pemilik_diberi_tahu(klien, db, sesi, desainer):
    gid = await _desain(db, desainer)
    r = await klien.post(f"/api/design-gallery/{gid}/feedback", headers=await sesi("admin@kainnusantara.id"),
                         json={"text": "Warna dasarnya kurang gelap"})
    assert r.status_code == 200, r.text
    assert r.json()["side"] == "assessor"
    d = await db.design_gallery.find_one({"id": gid}, {"_id": 0})
    assert [f["text"] for f in d["feedback"]] == ["Warna dasarnya kurang gelap"]
    n = await db.notifications.find_one({"type": "design_lifecycle", "ref": {"$regex": f"^{gid}:"}}, {"_id": 0})
    assert n and desainer["id"] in str(n), n


async def test_desainer_membalas_umpan_balik_dan_penilai_diberi_tahu(klien, db, sesi, desainer):
    gid = await _desain(db, desainer)
    r = await klien.post(f"/api/design-gallery/{gid}/feedback", headers=await sesi(desainer),
                         json={"text": "Sudah saya gelapkan"})
    assert r.status_code == 200, r.text
    assert r.json()["side"] == "designer"
    n = await db.notifications.find({"type": "design_lifecycle", "ref": {"$regex": f"^{gid}:"}}, {"_id": 0}).to_list(20)
    assert n and all(desainer["id"] != x.get("user_id") for x in n), n


async def test_umpan_balik_kosong_ditolak_dengan_pesan(klien, db, sesi, desainer):
    gid = await _desain(db, desainer)
    r = await klien.post(f"/api/design-gallery/{gid}/feedback", headers=await sesi(desainer), json={"text": "   "})
    assert 400 <= r.status_code < 500, r.text


def _tertimpa(berkas: Path) -> list:
    """Nama yang diimpor di kepala berkas lalu ditimpa fungsi/kelas bernama sama di berkas itu."""
    pohon = ast.parse(berkas.read_text(encoding="utf-8"))
    impor = {(a.asname or a.name).split(".")[0] for n in pohon.body if isinstance(n, (ast.Import, ast.ImportFrom))
             for a in n.names}
    return [n.name for n in pohon.body if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef))
            and n.name in impor]


def test_tidak_ada_nama_impor_yang_tertimpa_fungsi_sendiri():
    """Akar RV-05: fungsi yang diimpor tertimpa fungsi lain bernama sama; pemanggilnya galat hanya saat dijalankan."""
    kena = {str(p.relative_to(BACKEND)): t for d in ("services", "routers") for p in sorted((BACKEND / d).glob("*.py"))
            if (t := _tertimpa(p))}
    assert not kena, f"Nama impor tertimpa: {kena}"
