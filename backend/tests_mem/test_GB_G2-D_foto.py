"""G2-D butir 13 — penyimpanan foto putus: gambar acuan desain tetap ikut, halaman surat jalan tetap terhapus, dan isi
`terhapus/` ikut diperiksa saat bucket diganti walau bucket lamanya tidak terbaca."""
from __future__ import annotations

import pytest
from cryptography.fernet import Fernet

from awan_palsu import ISIAN, AwanPalsu
from core_utils import now_iso
from services import berkas_awan as ba
from services import penyimpanan_awan as awan
from services import penyimpanan_foto as foto
from services import storage_service as st

pytestmark = pytest.mark.anyio
FOTO = b"\xff\xd8\xff" + b"isi foto" * 40


@pytest.fixture
async def r2(monkeypatch, tmp_path, aplikasi, db):
    p = AwanPalsu()
    monkeypatch.setenv("KN_SECRETS_KEY", Fernet.generate_key().decode())
    monkeypatch.setattr(st, "STORAGE_DIR", tmp_path)
    monkeypatch.setattr(awan, "_buat_klien", lambda cfg, rahasia: p)
    for d in (awan._KLIEN, ba._PINDAI, ba._JALAN):
        d.clear()
    awan.lupakan()
    await db[ba.KOLEKSI].delete_many({})
    await db.system_settings.update_one({"scope": "integrations"}, {"$unset": {awan.FIELD: ""}})
    await foto.simpan(dict(ISIAN), "Uji")
    assert (await foto.uji("Uji"))["ok"]
    await foto.nyalakan(True, "Uji")
    yield p
    p.mati = False
    await ba.tunggu_latar()
    await db.system_settings.update_one({"scope": "integrations"}, {"$unset": {awan.FIELD: ""}})
    awan.lupakan()


async def test_gambar_acuan_tetap_ikut_saat_penyimpanan_putus(r2, db):
    from services import design_request_service as drs
    p = st.build_path("design_requests", "jpg")
    await st.put_object(p, FOTO, "image/jpeg")
    acuan = {"id": "file_a", "filename": "acuan.jpg", "path": p, "content_type": "image/jpeg", "size": len(FOTO)}
    hilang = {**acuan, "id": "file_b", "path": "design_requests/tidak-ada.jpg"}
    await db.design_gallery.insert_one({"id": "dg_g2d", "status": "draft", "files": [], "created_at": now_iso()})
    r2.mati = True
    awan.lupakan()
    n = await drs._propagate_references({"number": "DSG-1", "references": [acuan]}, {"name": "Uji"}, ["dg_g2d"])
    berkas = (await db.design_gallery.find_one({"id": "dg_g2d"}))["files"]
    assert n == 1 and berkas[0]["source_reference_id"] == "file_a" and berkas[0]["size"] == len(FOTO)
    r2.mati = False
    awan.lupakan()
    assert (await st.get_object(berkas[0]["path"]))[0] == FOTO           # tersambung lagi: gambarnya terbaca
    # diulang = tidak ganda; berkas yang memang hilang tidak dibuatkan baris kosong
    assert await drs._propagate_references({"number": "DSG-1", "references": [acuan, hilang]}, {"name": "Uji"}, ["dg_g2d"]) == 0


async def test_hapus_halaman_surat_jalan_tidak_gagal_karena_penyimpanan(r2, db, monkeypatch):
    from services import goods_receipt_service as grs
    grn = {"id": "grn_g2d", "entity_id": "ent_ksc", "status": "draft", "version": 1, "files": [{"page": 1, "path": "a.jpg"}, {"page": 2, "path": "b.jpg"}]}

    async def _load(*_a, **_k):
        return dict(grn)

    async def _cas(g, dari, versi, isi):
        return {**grn, **isi}

    async def _putus(path):
        raise awan.PenyimpananTakTerhubung("waktu_habis")
    monkeypatch.setattr(grs, "load", _load)
    monkeypatch.setattr(grs, "cas", _cas)
    monkeypatch.setattr(st, "delete_object", _putus)
    d = await grs.delete_file("grn_g2d", 1, 1, {"name": "Uji"}, None)
    assert [f["path"] for f in d["files"]] == ["b.jpg"] and d["files"][0]["page"] == 1


async def test_isi_terhapus_ikut_diperiksa_saat_bucket_lama_tak_terbaca(r2, db):
    """Satu foto hidup, satu foto terhapus (arsipnya di `terhapus/`). Bucket baru hanya berisi yang hidup → ditolak."""
    p, q = st.build_path("product_media", "jpg"), st.build_path("rnd_samples", "jpg")
    await st.put_object(p, FOTO, "image/jpeg")
    await st.put_object(q, FOTO + b"q", "image/jpeg")
    await st.delete_object(q)
    b = await db[ba.KOLEKSI].find_one({"_id": q})
    assert b["status"] == "dihapus" and b["ukuran"] == len(FOTO) + 1
    await foto.nyalakan(False, "Uji")
    await db.system_settings.update_one({"scope": "integrations"}, {"$set": {f"{awan.FIELD}.dimatikan_pada": "2020-01-01"}})
    awan.lupakan()
    isi = dict(r2.ember["foto-kn"])
    del r2.ember["foto-kn"]                                              # bucket lama tidak terbaca lagi
    r2.ember["foto-baru"] = {p: FOTO}
    with pytest.raises(foto.KesalahanPenyimpanan, match="belum berisi 1 dari 2 berkas"):
        await foto.simpan({"bucket": "foto-baru"}, "Uji")
    r2.ember["foto-baru"] = isi
    assert (await foto.simpan({"bucket": "foto-baru"}, "Uji"))["bucket"] == "foto-baru"
