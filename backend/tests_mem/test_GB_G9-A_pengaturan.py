"""G9-A — pengaturan "Penyimpanan foto": uji sambungan dulu, ganti bucket hanya bila isinya ikut, kunci rahasia tidak pernah
keluar di jawaban, jejak audit, atau log."""
from __future__ import annotations

import logging

import pytest
from cryptography.fernet import Fernet

from awan_palsu import ISIAN, RAHASIA, AwanPalsu
from services import berkas_awan as ba
from services import penyimpanan_awan as awan
from services import storage_service as st

pytestmark = pytest.mark.anyio
URL = "/api/admin/integrations/penyimpanan-foto"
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
    await db.audit_logs.delete_many({})
    await db.system_settings.update_one({"scope": "integrations"}, {"$unset": {awan.FIELD: ""}})
    yield p
    p.mati = False
    await ba.tunggu_latar()
    await db.system_settings.update_one({"scope": "integrations"}, {"$unset": {awan.FIELD: ""}})
    awan.lupakan()


async def _hidupkan(klien, h):
    assert (await klien.put(URL, headers=h, json=ISIAN)).status_code == 200
    r = await klien.post(f"{URL}/uji", headers=h)
    assert r.status_code == 200 and r.json()["ok"], r.text
    r = await klien.post(f"{URL}/aktif", headers=h, json={"aktif": True})
    assert r.status_code == 200 and r.json()["aktif"] is True, r.text


async def _lewat_semenit(db):
    await db.system_settings.update_one({"scope": "integrations"}, {"$set": {f"{awan.FIELD}.dimatikan_pada": "2020-01-01"}})
    awan.lupakan()


async def test_izin_dan_mode_semua_pt(klien, sesi, akun, kepala_admin, r2):
    h = await sesi(await akun("sales"))
    for metode, jalan, isi in (("GET", "", None), ("PUT", "", {}), ("POST", "/uji", None), ("POST", "/aktif", {"aktif": True}),
                               ("POST", "/pindahkan", None), ("POST", "/kosongkan", None)):
        r = await klien.request(metode, URL + jalan, headers=h, json=isi)
        assert r.status_code == 403, (metode, jalan, r.text)
    r = await klien.put(URL, headers={**kepala_admin, "X-Entity-Id": "all"}, json=ISIAN)
    assert r.status_code == 200, r.text                            # pengaturan seluruh aplikasi, tidak menuntut memilih satu PT


async def test_bawaan(klien, kepala_admin, r2):
    j = (await klien.get(URL, headers=kepala_admin)).json()
    assert (j["aktif"], j["lengkap"], j["punya_rahasia"], j["lama_simpan_hari"]) == (False, False, False, 30)
    pilih = {x["id"] for x in j["jenis"] if x["dipilih"]}
    assert "foto_barang" in pilih and not pilih & {"kunjungan", "bukti_uang", "persetujuan", "verifikasi_toko"}
    assert r2.panggilan == []


@pytest.mark.parametrize("isi", [{"account_id": "abc"}, {"account_id": "https://x.r2.cloudflarestorage.com"}, {"bucket": "Foto KN"},
                                 {"bucket": "a"}, {"access_key_id": "ada spasi"}, {"secret_access_key": "pendek"},
                                 {"jenis": ["kunjungan"]}, {"jenis": ["karangan"]}, {}])
async def test_isian_tidak_sah(klien, kepala_admin, r2, isi):
    r = await klien.put(URL, headers=kepala_admin, json=isi)
    assert r.status_code == 400 and isinstance(r.json()["detail"], str), r.text


async def test_tidak_bisa_hidup_sebelum_uji_lulus(klien, kepala_admin, r2, db):
    r = await klien.post(f"{URL}/aktif", headers=kepala_admin, json={"aktif": True})
    assert r.status_code == 400
    await klien.put(URL, headers=kepala_admin, json=ISIAN)
    r = await klien.post(f"{URL}/aktif", headers=kepala_admin, json={"aktif": True})
    assert r.status_code == 409 and "Uji sambungan" in r.json()["detail"]
    r2.tolak_kunci = True
    j = (await klien.post(f"{URL}/uji", headers=kepala_admin)).json()
    assert j["ok"] is False and "menolak kuncinya" in j["sebab"] and j["langkah"] == [{"nama": "Menyimpan berkas", "ok": False}]
    r2.tolak_kunci = False
    j = (await klien.post(f"{URL}/uji", headers=kepala_admin)).json()
    assert j["ok"] is True and [x["nama"] for x in j["langkah"]] == ["Menyimpan berkas", "Membaca berkas", "Menyalin berkas",
                                                                   "Menghapus berkas"]
    assert r2.ember["foto-kn"] == {}                               # berkas uji dibersihkan
    await klien.put(URL, headers=kepala_admin, json={"bucket": "foto-baru"})
    r = await klien.post(f"{URL}/aktif", headers=kepala_admin, json={"aktif": True})
    assert r.status_code == 409                                    # ganti bucket: uji lagi
    await klien.put(URL, headers=kepala_admin, json={"bucket": "tidak-ada"})
    j = (await klien.post(f"{URL}/uji", headers=kepala_admin)).json()
    assert j["ok"] is False and "tidak ditemukan" in j["sebab"]


async def test_ganti_kunci_saat_dipakai_diuji_dulu(klien, kepala_admin, r2):
    await _hidupkan(klien, kepala_admin)
    p = st.build_path("product_media", "jpg")
    await st.put_object(p, FOTO, "image/jpeg")
    r2.tolak_kunci = True
    r = await klien.put(URL, headers=kepala_admin, json={"secret_access_key": "kunci-salah-0002"})
    assert r.status_code == 409 and "belum disimpan" in r.json()["detail"]
    r2.tolak_kunci = False
    awan.lupakan()
    assert (await st.get_object(p))[0] == FOTO                     # kunci lama tetap dipakai
    r = await klien.put(URL, headers=kepala_admin, json={"secret_access_key": "kunci-baru-0003"})
    assert r.status_code == 200 and r.json()["aktif"] is True and r.json()["teruji_pada"]


async def test_ganti_bucket_hanya_bila_isinya_ikut(klien, kepala_admin, r2, db):
    await _hidupkan(klien, kepala_admin)
    p, q = st.build_path("product_media", "jpg"), st.build_path("rnd_samples", "jpg")
    await st.put_object(p, FOTO, "image/jpeg")
    await st.put_object(q, FOTO + b"q", "image/jpeg")
    await st.delete_object(q)
    ganti = {"bucket": "foto-baru"}
    r = await klien.put(URL, headers=kepala_admin, json=ganti)
    assert r.status_code == 409 and "Matikan dulu" in r.json()["detail"]
    await klien.post(f"{URL}/aktif", headers=kepala_admin, json={"aktif": False})
    r = await klien.put(URL, headers=kepala_admin, json=ganti)
    assert r.status_code == 409 and "Tunggu satu menit" in r.json()["detail"]
    await _lewat_semenit(db)
    r = await klien.put(URL, headers=kepala_admin, json=ganti)
    assert r.status_code == 409 and "belum berisi 2 dari 2 berkas" in r.json()["detail"]
    r2.ember["foto-baru"] = {**r2.ember["foto-kn"], p: FOTO[:-1] + b"?"}   # ukuran sama, isi beda
    r = await klien.put(URL, headers=kepala_admin, json=ganti)
    assert r.status_code == 409 and "belum berisi 1 dari 2 berkas" in r.json()["detail"]
    r2.ember["foto-baru"][p] = FOTO
    r = await klien.put(URL, headers=kepala_admin, json=ganti)
    assert r.status_code == 200 and r.json()["bucket"] == "foto-baru", r.text
    assert (await st.get_object(p))[0] == FOTO
    # Bucket lama sudah dibuang di Cloudflare: catatan aplikasi menjadi acuannya.
    del r2.ember["foto-baru"]
    await _lewat_semenit(db)
    r2.ember["foto-kn"] = {}
    r = await klien.put(URL, headers=kepala_admin, json={"bucket": "foto-kn"})
    assert r.status_code == 409 and "belum berisi" in r.json()["detail"]


async def test_dimatikan_foto_baru_ke_server_yang_lama_tetap_terbaca(klien, kepala_admin, r2, tmp_path, db):
    await _hidupkan(klien, kepala_admin)
    p = st.build_path("product_media", "jpg")
    await st.put_object(p, FOTO, "image/jpeg")
    r = await klien.put(URL, headers=kepala_admin, json={"hapus_kunci": True})
    assert r.status_code == 409 and "Matikan dulu" in r.json()["detail"]
    await klien.post(f"{URL}/aktif", headers=kepala_admin, json={"aktif": False})
    baru = st.build_path("product_media", "jpg")
    await st.put_object(baru, FOTO, "image/jpeg")
    assert (tmp_path / baru).is_file() and r2.isi(baru) is None
    assert (await st.get_object(p))[0] == FOTO
    for jalan in ("/pindahkan", "/kosongkan"):
        assert (await klien.post(URL + jalan, headers=kepala_admin)).status_code == 409
    await _lewat_semenit(db)
    r = await klien.put(URL, headers=kepala_admin, json={"hapus_kunci": True})
    assert r.status_code == 409 and "masih ada 1 berkas" in r.json()["detail"]
    r2.mati = True
    r = await klien.put(URL, headers=kepala_admin, json={"hapus_kunci": True})
    assert r.status_code == 409 and "belum bisa diperiksa" in r.json()["detail"]
    r2.mati = False
    r2.ember["foto-kn"].clear()
    r = await klien.put(URL, headers=kepala_admin, json={"hapus_kunci": True})
    assert r.status_code == 200 and r.json()["punya_rahasia"] is False and r.json()["pernah_hidup"] is False


async def test_kunci_rahasia_tidak_pernah_keluar(klien, kepala_admin, r2, db, caplog, tmp_path):
    caplog.set_level(logging.DEBUG)
    (tmp_path / "kn7/product_media").mkdir(parents=True)
    (tmp_path / "kn7/product_media/lama.jpg").write_bytes(FOTO)
    jawaban = []

    async def _kirim(metode, jalan="", **k):
        r = await klien.request(metode, URL + jalan, headers=kepala_admin, **k)
        jawaban.append(r.text)
        return r
    await _kirim("PUT", json=ISIAN)
    await _kirim("PUT", json={"secret_access_key": "x " + RAHASIA})
    assert (await _kirim("PUT", json={"secret_access_key": [RAHASIA]})).status_code == 400
    r2.tolak_kunci = True
    await _kirim("POST", "/uji")
    r2.tolak_kunci = False
    await _kirim("POST", "/uji")
    await _kirim("POST", "/aktif", json={"aktif": True})
    await _kirim("POST", "/pindahkan")
    await ba.tunggu_latar()
    r2.mati = True
    await _kirim("POST", "/uji")
    r2.mati = False
    awan.lupakan()
    await _kirim("POST", "/kosongkan")
    await ba.tunggu_latar()
    await _kirim("POST", "/aktif", json={"aktif": False})
    await _kirim("GET")
    jawaban.append((await klien.get("/api/admin/integrations", headers=kepala_admin)).text)
    doc = await db.system_settings.find_one({"scope": "integrations"})
    terbungkus = doc[awan.FIELD]["secret_access_key"]
    assert terbungkus.startswith("enc:v1:") and RAHASIA not in str(doc)
    jejak = await db.audit_logs.find({"action": {"$regex": "^penyimpanan_foto"}}).to_list(100)
    assert {x["action"] for x in jejak} == {
        "penyimpanan_foto_disimpan", "penyimpanan_foto_diuji", "penyimpanan_foto_dihidupkan", "penyimpanan_foto_dimatikan",
        "penyimpanan_foto_dipindahkan", "penyimpanan_foto_server_dikosongkan"}
    for nama, teks in (("jawaban", " ".join(jawaban)), ("audit", str(await db.audit_logs.find({}).to_list(1000))),
                       ("log", caplog.text)):
        assert RAHASIA not in teks and terbungkus not in teks, nama
    assert not (tmp_path / "kn7/product_media/lama.jpg").exists() and r2.isi("kn7/product_media/lama.jpg") == FOTO


async def test_diubah_dua_orang_bersamaan(klien, kepala_admin, r2):
    from services import penyimpanan_foto as foto
    await klien.put(URL, headers=kepala_admin, json=ISIAN)
    rev = (await awan.pengaturan(segar=True))["rev"]
    await klien.put(URL, headers=kepala_admin, json={"bucket": "foto-baru"})
    with pytest.raises(foto.KesalahanPenyimpanan) as e:
        await foto._simpan(rev, {"teruji_pada": "sekarang"}, "Uji")   # uji atas bucket lama tidak boleh meluluskan yang baru
    assert e.value.status == 409


async def test_foto_barang_503_304_dan_ditarik(klien, kepala_admin, r2, db):
    await _hidupkan(klien, kepala_admin)
    prd = await db.products.find_one({}, {"_id": 0, "id": 1})
    jalan = st.build_path("product_media", "jpg")
    await st.put_object(jalan, FOTO, "image/jpeg")
    m = {"id": "media_g9a", "path": jalan, "status": "approved", "sort_order": 0, "filename": "a.jpg"}
    await db.products.update_one({"id": prd["id"]}, {"$set": {"media": [m]}})
    u = f"/api/products/{prd['id']}/media/media_g9a/content"
    r = await klien.get(u, headers=kepala_admin)
    assert r.status_code == 200 and r.content == FOTO and r.headers["cache-control"] == "private, max-age=300"
    sebelum = len(r2.panggilan)
    r304 = await klien.get(u, headers={**kepala_admin, "If-None-Match": r.headers["etag"]})
    assert r304.status_code == 304 and not r304.content and len(r2.panggilan) == sebelum
    r2.mati = True
    r = await klien.get(u, headers=kepala_admin)
    assert r.status_code == 503 and r.json()["detail"] == awan.PESAN_PUTUS
    r2.mati = False
    awan.lupakan()
    await db.products.update_one({"id": prd["id"]}, {"$set": {"media.0.deleted": True}})
    r = await klien.get(u, headers={**kepala_admin, "If-None-Match": '"media_g9a"'})
    assert r.status_code == 404                                    # foto yang dihapus tidak dijawab "masih sama"
    await db.products.update_one({"id": prd["id"]}, {"$set": {"media": []}})


async def test_tugas_penjadwal_terdaftar_dan_diam_saat_mati(r2):
    from services import scheduler_service as sch
    tugas = {j["id"]: j for j in sch.JOBS}
    r = await tugas["foto_awan_kirim"]["fn"]()
    assert (r["created"], r["gagal"], r["semua_gagal"]) == (0, 0, "")
    assert (await tugas["foto_terhapus_buang"]["fn"]())["created"] == 0
    assert r2.panggilan == []
