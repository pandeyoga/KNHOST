"""G9-A — letak satu berkas: server atau Cloudflare. Yang paling dijaga: tidak ada jalan yang membuat berkas hilang dari
kedua tempat, termasuk bila proses mati di langkah mana pun."""
from __future__ import annotations

import asyncio
import logging

import pytest
from cryptography.fernet import Fernet

from awan_palsu import ISIAN, RAHASIA, AwanPalsu, MatiDiLangkah, ProsesMati
from services import berkas_awan as ba
from services import penyimpanan_awan as awan
from services import penyimpanan_foto as foto
from services import storage_service as st
from services.penyimpanan_jenis import SEMUA, SIMPAN_TERUS

pytestmark = pytest.mark.anyio
FOTO = b"\xff\xd8\xff" + b"isi foto barang" * 50


@pytest.fixture
async def r2(monkeypatch, tmp_path, aplikasi, db):
    """Aplikasi dengan folder unggahan sementara dan Cloudflare tiruan yang BELUM dihidupkan."""
    p = AwanPalsu()
    monkeypatch.setenv("KN_SECRETS_KEY", Fernet.generate_key().decode())
    monkeypatch.setattr(st, "STORAGE_DIR", tmp_path)
    monkeypatch.setattr(awan, "_buat_klien", lambda cfg, rahasia: p)
    for d in (awan._KLIEN, ba._PINDAI, ba._JALAN):
        d.clear()
    awan.lupakan()
    await db[ba.KOLEKSI].delete_many({})
    await db.system_settings.update_one({"scope": "integrations"}, {"$unset": {awan.FIELD: ""}})
    yield p
    p.langkah, p.mati = None, False
    await ba.tunggu_latar()
    await db.system_settings.update_one({"scope": "integrations"}, {"$unset": {awan.FIELD: ""}})
    awan.lupakan()


async def _hidupkan(**isian):
    await foto.simpan({**ISIAN, **isian}, "Uji")
    assert (await foto.uji("Uji"))["ok"]
    await foto.nyalakan(True, "Uji")


async def _baris(db, path):
    return await db[ba.KOLEKSI].find_one({"_id": path})


async def _sewa_habis(db):
    """Waktu berlalu: pekerja yang mati kehilangan baris yang dipegangnya, jeda coba lagi lewat."""
    await db[ba.KOLEKSI].update_many({}, {"$set": {"coba_lagi_pada": "2000-01-01"}})
    await db[ba.KOLEKSI].update_many({"sewa_sampai": {"$ne": ""}}, {"$set": {"sewa_sampai": "2000-01-01"}})
    ba._JALAN.clear()
    awan.lupakan()


# ════════════════ (a) tanpa kunci tidak ada yang berubah ════════════════
async def test_bawaan_mati_sama_dengan_sebelumnya(r2, db, tmp_path):
    p = st.build_path("product_media", "jpg")
    assert await st.put_object(p, FOTO, "image/jpeg") == {"path": p, "size": len(FOTO), "content_type": "image/jpeg"}
    assert (tmp_path / p).read_bytes() == FOTO
    assert [x.name for x in (tmp_path / p).parent.iterdir()] == [p.rsplit("/", 1)[-1]]   # tidak ada berkas sementara tertinggal
    assert await st.get_object(p) == (FOTO, "image/jpeg")
    assert await st.delete_object(p) is True and await st.delete_object(p) is False
    with pytest.raises(FileNotFoundError) as e:
        await st.get_object(p)
    assert str(e.value) == "Berkas tidak ditemukan di penyimpanan."   # letak berkas tidak ikut ke pesan
    assert await ba.jalankan() == {"beres": 0, "gagal": 0, "putus": False}
    assert await ba.bersihkan_terhapus(30) == {"dibuang": 0, "dikembalikan": 0, "tanpa_catatan": 0}
    assert r2.panggilan == [] and await db[ba.KOLEKSI].count_documents({}) == 0


async def test_kunci_diisi_tetapi_belum_dihidupkan_tetap_di_server(r2, db, tmp_path):
    await foto.simpan(dict(ISIAN), "Uji")
    p = st.build_path("product_media", "jpg")
    await st.put_object(p, FOTO, "image/jpeg")
    assert (tmp_path / p).is_file() and r2.panggilan == [] and await db[ba.KOLEKSI].count_documents({}) == 0


async def test_pengaturan_tidak_terbaca_tidak_menggagalkan_unggahan(r2, monkeypatch, tmp_path):
    async def _rusak(segar=False):
        raise RuntimeError("basis data sibuk")
    monkeypatch.setattr(awan, "pengaturan", _rusak)
    p = st.build_path("product_media", "jpg")
    await st.put_object(p, FOTO, "image/jpeg")
    assert (await st.get_object(p))[0] == FOTO and (tmp_path / p).is_file()


# ════════════════ simpan, baca, hapus ════════════════
async def test_hidup_foto_baru_ke_cloudflare_dan_jenis_lain_tetap(r2, db, tmp_path):
    await _hidupkan(jenis=["foto_barang"])
    p, desain, bukti = st.build_path("product_media", "jpg"), st.build_path("design_gallery", "png"), "vendor_bills/vb1/a.pdf"
    for x in (p, desain, bukti, "antah/berantah.jpg"):
        r = await st.put_object(x, FOTO, "image/jpeg")
        assert r == {"path": x, "size": len(FOTO), "content_type": "image/jpeg"}
        assert (await st.get_object(x))[0] == FOTO
    assert r2.isi(p) == FOTO and not (tmp_path / p).exists()
    assert list(r2.ember["foto-kn"]) == [p]
    assert all((tmp_path / x).is_file() for x in (desain, bukti, "antah/berantah.jpg"))
    b = await _baris(db, p)
    assert (b["status"], b["asal"], b["ukuran"], b["di_server"]) == ("terkirim", "langsung", len(FOTO), False)
    assert await st.get_object(p) == (FOTO, "image/jpeg")


async def test_hapus_masuk_terhapus_lalu_dibuang_sesudah_masa_simpan(r2, db):
    await _hidupkan()
    p = st.build_path("product_media", "jpg")
    await st.put_object(p, FOTO, "image/jpeg")
    assert await st.delete_object(p) is True
    assert r2.isi(p) is None and r2.isi("terhapus/" + p) == FOTO
    assert (await st.get_object(p))[0] == FOTO                    # masih bisa dikembalikan
    assert (await ba.bersihkan_terhapus(30))["dibuang"] == 0      # belum lewat masa simpan
    await db[ba.KOLEKSI].update_one({"_id": p}, {"$set": {"dihapus_pada": "2020-01-01T00:00:00+00:00"}})
    assert (await ba.bersihkan_terhapus(30))["dibuang"] == 1
    assert r2.ember["foto-kn"] == {} and await _baris(db, p) is None
    with pytest.raises(FileNotFoundError):
        await st.get_object(p)


async def test_bukti_uang_yang_dihapus_tidak_pernah_dibuang_otomatis(r2, db, tmp_path):
    assert set(SIMPAN_TERUS) == {"bukti_uang", "laporan_bayar", "persetujuan"}
    await _hidupkan()
    bukti = ["petty_expenses/pkk1/a.jpg", "kn7/payment_reports/b.jpg", "kn7/so_approvals/so1/apr1/c.jpg", "doc_amendments/am1/d.jpg"]
    pribadi = ["kn7/visit/v1/e.jpg", "kn7/customer-verification/c1/f.jpg"]
    for p in bukti + pribadi:
        await st.put_object(p, FOTO, "image/jpeg")
        assert r2.isi(p) == FOTO and not (tmp_path / p).exists()
        assert await st.delete_object(p) is True
    await db[ba.KOLEKSI].update_many({}, {"$set": {"dihapus_pada": "2020-01-01T00:00:00+00:00"}})
    assert (await ba.bersihkan_terhapus(14))["dibuang"] == len(pribadi)
    assert set(r2.ember["foto-kn"]) == {"terhapus/" + p for p in bukti}


async def test_hapus_berkas_yang_masih_di_server_diarsipkan_dulu(r2, db, tmp_path):
    lama = await _isi_lama(tmp_path, 3)
    await _hidupkan()
    a, b, c = lama
    assert await st.delete_object(a) is True
    assert r2.ember["foto-kn"] == {"terhapus/" + a: lama[a]} and not (tmp_path / a).exists()
    r2.mati = True                                                 # putus: berkas server menunggu sampai arsipnya terbukti ada
    assert await st.delete_object(b) is True and (tmp_path / b).is_file()
    r2.mati = False
    await _sewa_habis(db)
    await ba.jalankan()
    assert r2.isi("terhapus/" + b) == lama[b] and not (tmp_path / b).exists()
    jenis = [j for j in SEMUA if j != ba.jenis_dari(c).id]         # jenis yang dikeluarkan pemilik: tidak dikirim ke mana pun
    await foto.simpan({"jenis": jenis}, "Uji")
    assert await st.delete_object(c) is True
    assert not (tmp_path / c).exists() and r2.isi("terhapus/" + c) is None


async def test_unggahan_baru_di_path_yang_sedang_dihapus_tidak_ikut_terhapus(r2, db, tmp_path):
    await _hidupkan()
    p, baru = "vendor_bills/v1/att1.jpg", FOTO + b"baru"
    await st.put_object(p, FOTO, "image/jpeg")
    asli = awan.salin

    async def _salin_lambat(cfg, dari, ke):
        hasil = await asli(cfg, dari, ke)
        awan.salin = asli
        await st.put_object(p, baru, "image/jpeg")
        return hasil
    awan.salin = _salin_lambat
    try:
        await st.delete_object(p)
    finally:
        awan.salin = asli
    assert (await st.get_object(p))[0] == baru
    await _sewa_habis(db)
    await ba.jalankan()
    assert r2.isi(p) == baru and (await st.get_object(p))[0] == baru


async def test_terhapus_dikembalikan_bila_catatan_berkata_masih_dipakai(r2, db):
    """Basis data dipulihkan dari cadangan sebelum foto dihapus: fotonya kembali, tidak ikut terbuang."""
    await _hidupkan()
    p = st.build_path("product_media", "jpg")
    await st.put_object(p, FOTO, "image/jpeg")
    cadangan = await _baris(db, p)
    await st.delete_object(p)
    await db[ba.KOLEKSI].replace_one({"_id": p}, {**cadangan, "dihapus_pada": "2020-01-01"})
    r2.ember["foto-kn"]["terhapus/kn7/product_media/asing.jpg"] = b"tanpa catatan"
    r = await ba.bersihkan_terhapus(30)
    assert (r["dikembalikan"], r["dibuang"], r["tanpa_catatan"]) == (1, 0, 1)
    assert r2.isi(p) == FOTO and r2.isi("terhapus/kn7/product_media/asing.jpg") == b"tanpa catatan"


async def test_cloudflare_putus_baca_503_unggah_dan_hapus_tetap_jalan(r2, db, tmp_path):
    await _hidupkan()
    lama = st.build_path("product_media", "jpg")
    await st.put_object(lama, FOTO, "image/jpeg")
    r2.mati = True
    with pytest.raises(awan.PenyimpananTakTerhubung) as e:
        await st.get_object(lama)
    assert e.value.status_code == 503
    assert str(e.value) == e.value.detail == "Penyimpanan foto sedang tidak bisa dihubungi. Coba lagi sebentar lagi."
    sebelum = len(r2.panggilan)
    baru = st.build_path("product_media", "jpg")
    r = await st.put_object(baru, FOTO + b"2", "image/jpeg")
    assert r == {"path": baru, "size": len(FOTO) + 1, "content_type": "image/jpeg"}
    assert (await st.get_object(baru))[0] == FOTO + b"2" and (tmp_path / baru).is_file()
    assert len(r2.panggilan) == sebelum                            # sesudah gagal sambung, tidak menunggu lagi
    b = await _baris(db, baru)
    assert (b["status"], b["asal"], b["di_server"]) == ("menunggu", "gagal_kirim", True)
    assert await st.delete_object(lama) is True                    # niat hapus tercatat, tidak melempar galat
    assert (await _baris(db, lama))["status"] == "hapus"
    r2.mati = False
    await _sewa_habis(db)
    assert (await ba.jalankan())["putus"] is False
    assert r2.isi(baru) == FOTO + b"2" and not (tmp_path / baru).exists()   # yang terpaksa di server dikosongkan sesudah cocok
    assert r2.isi(lama) is None and r2.isi("terhapus/" + lama) == FOTO
    assert (await st.get_object(baru))[0] == FOTO + b"2"


async def test_bucket_hilang_atau_kunci_ditolak_bukan_tidak_ditemukan(r2, db):
    await _hidupkan()
    p = st.build_path("product_media", "jpg")
    await st.put_object(p, FOTO, "image/jpeg")
    isi = r2.ember.pop("foto-kn")
    with pytest.raises(awan.PenyimpananTakTerhubung):
        await st.get_object(p)
    await st.delete_object(p)
    assert (await _baris(db, p))["status"] == "hapus"              # bucket hilang tidak dibaca sebagai "sudah terhapus"
    r2.ember["foto-kn"] = isi
    r2.tolak_kunci = True
    with pytest.raises(awan.PenyimpananTakTerhubung):
        await st.get_object(p)


async def test_path_keluar_folder_ditolak_juga_di_jalur_cloudflare(r2):
    await _hidupkan()
    for p in ("../rahasia.env", "kn7/product_media/../../../etc/passwd"):
        for kerja in (st.put_object(p, FOTO, "image/jpeg"), st.get_object(p), st.delete_object(p)):
            with pytest.raises(ValueError):
                await kerja
    with pytest.raises(ValueError):                                # nama berkas tidak bisa menunjuk folder jenis lain
        await st.put_object("sales_returns/r1/../../vendor_bills/v1/a.pdf", FOTO, "image/jpeg")
    assert r2.ember["foto-kn"] == {}


# ════════════════ pindahkan foto lama & kosongkan ════════════════
async def _isi_lama(tmp_path, n=7):
    out = {}
    for i in range(n):
        p = st.build_path(("product_media", "rnd_samples", "design_gallery")[i % 3], "jpg")
        out[p] = FOTO + str(i).encode()
        (tmp_path / p).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / p).write_bytes(out[p])
    tetap = tmp_path / "exports/laporan.xlsx"                      # bukan foto: tidak pernah ikut
    tetap.parent.mkdir(parents=True)
    tetap.write_bytes(b"PK-laporan")
    return out


async def test_pindahkan_lalu_kosongkan(r2, db, tmp_path):
    async def _belum():
        return sum(x.get("belum_pindah", 0) for x in (await foto.lihat())["jenis"])
    lama = await _isi_lama(tmp_path)
    await _hidupkan()
    assert await _belum() == 7
    assert await foto.pindahkan() == 7
    assert await _belum() == 0                                     # sudah tercatat di antrean
    await ba.tunggu_latar()
    assert r2.ember["foto-kn"] == lama                             # isinya sama persis, berkas Pusat Export tidak ikut
    assert all((tmp_path / p).read_bytes() == d for p, d in lama.items())   # langkah ini tidak menghapus apa pun
    v = await foto.lihat()
    assert (v["pemindahan"]["terkirim"], v["pemindahan"]["menunggu"], v["pemindahan"]["di_server"]) == (7, 0, 7)
    assert await foto.pindahkan() == 0                             # diulang: tidak ada yang dikirim dua kali
    await ba.tunggu_latar()
    assert r2.panggilan.count("put_object") == 7 + 1               # +1 dari uji sambungan
    assert await foto.kosongkan() == 7
    await ba.tunggu_latar()
    assert not any((tmp_path / p).exists() for p in lama) and (tmp_path / "exports/laporan.xlsx").is_file()
    for p, d in lama.items():
        assert (await st.get_object(p))[0] == d
    v = await foto.lihat()
    assert v["pemindahan"]["di_server"] == 0 and v["gagal"] == [] and await _belum() == 0


async def test_isi_rusak_di_jalan_berkas_server_tidak_dihapus(r2, db, tmp_path):
    lama = await _isi_lama(tmp_path, 1)
    p, d = next(iter(lama.items()))
    await _hidupkan()
    r2.rusak = True
    await foto.pindahkan()
    await ba.tunggu_latar()
    b = await _baris(db, p)
    assert (b["status"], b["percobaan"], b["galat"]) == ("menunggu", 1, ba.SEBAB_TIDAK_SAMA)
    assert await foto.kosongkan() == 0 and (tmp_path / p).read_bytes() == d
    assert (await foto.lihat())["gagal"][0]["sebab"] == ba.SEBAB_TIDAK_SAMA
    r2.rusak = False
    await _sewa_habis(db)
    await ba.jalankan()
    assert r2.isi(p) == d and (await _baris(db, p))["status"] == "terkirim"


async def test_pengosongan_menolak_bila_di_cloudflare_hilang_atau_berubah(r2, db, tmp_path):
    lama = await _isi_lama(tmp_path, 3)
    await _hidupkan()
    await foto.pindahkan()
    await ba.tunggu_latar()
    hilang, berubah, bagus = lama
    del r2.ember["foto-kn"][hilang]
    (tmp_path / berubah).write_bytes(b"diganti di server")
    asli_jalankan = ba.jalankan_di_latar
    ba.jalankan_di_latar = lambda: None
    try:
        await foto.kosongkan()
    finally:
        ba.jalankan_di_latar = asli_jalankan
    for baris in [await ba._klaim({"_id": x}) for x in lama]:
        await ba._proses(await awan.pengaturan(), baris)
    assert (tmp_path / hilang).read_bytes() == lama[hilang] and (await _baris(db, hilang))["status"] == "menunggu"
    assert (tmp_path / berubah).read_bytes() == b"diganti di server" and r2.isi(berubah) == lama[berubah]
    assert (await _baris(db, berubah))["galat"] == ba.SEBAB_BERUBAH
    assert not (tmp_path / bagus).exists()
    await ba.jalankan()                                            # yang hilang dikirim ulang, baru dikosongkan
    assert r2.isi(hilang) == lama[hilang]


async def test_cloudflare_mati_di_tengah_lalu_dilanjutkan(r2, db, tmp_path):
    lama = await _isi_lama(tmp_path, 9)
    await _hidupkan()
    hitung = {"n": 0}

    def _mati_sesudah_empat(nama, kerja):
        if nama == "put_object":
            hitung["n"] += 1
            r2.mati = hitung["n"] > 4
        return kerja()
    r2.langkah = _mati_sesudah_empat
    await foto.pindahkan()
    await ba.tunggu_latar()
    v = await foto.lihat()
    sudah = v["pemindahan"]["terkirim"]
    assert sudah <= 4 and v["pemindahan"]["menunggu"] == 9 - sudah
    assert not [b async for b in db[ba.KOLEKSI].find({"percobaan": {"$gt": 0}})]   # putus bukan salah berkasnya
    r2.langkah, r2.mati = None, False
    await _sewa_habis(db)
    r = await foto.tugas_kirim()
    assert r["created"] == 9 - sudah and r2.ember["foto-kn"] == lama


async def test_dua_pekerja_tidak_mengirim_berkas_yang_sama(r2, db, tmp_path):
    lama = await _isi_lama(tmp_path, 12)
    await _hidupkan()
    await ba.isi_antrean(list(SEMUA))

    async def _proses_lain():
        ba._JALAN.clear()                                          # tanda "sedang berjalan" hanya berlaku per proses
        return await ba.jalankan()
    hasil = await asyncio.gather(_proses_lain(), _proses_lain(), _proses_lain())
    assert sum(h["beres"] for h in hasil) == 12 and r2.panggilan.count("put_object") == 12 + 1
    assert r2.ember["foto-kn"] == lama


async def test_path_dipakai_lagi_versi_lama_disimpan_dulu(r2, db, tmp_path):
    await _hidupkan()
    p = "sales_returns/r1/tetap.jpg"
    await st.put_object(p, FOTO, "image/jpeg")
    await st.put_object(p, b"\xff\xd8\xffversi baru", "image/jpeg")
    assert (await st.get_object(p))[0] == b"\xff\xd8\xffversi baru"
    await ba.jalankan()
    assert r2.isi(p) == b"\xff\xd8\xffversi baru" and r2.isi("terhapus/" + p) == FOTO and not (tmp_path / p).exists()


async def test_dihapus_selagi_dikirim_tidak_muncul_lagi(r2, db, tmp_path):
    lama = await _isi_lama(tmp_path, 1)
    p = next(iter(lama))
    await _hidupkan()
    await ba.isi_antrean(list(SEMUA))
    cfg, baris = await awan.pengaturan(), await ba._klaim({"_id": p})
    asli = awan.taruh

    async def _taruh_lambat(cfg, kunci, data, jenis):
        awan.taruh = asli
        await st.delete_object(kunci)                              # pengguna menghapus tepat sebelum kirimannya mendarat
        await asli(cfg, kunci, data, jenis)
    awan.taruh = _taruh_lambat
    try:
        await ba._proses(cfg, baris)
    finally:
        awan.taruh = asli
    await ba.jalankan()
    assert r2.isi(p) is None and r2.isi("terhapus/" + p) == lama[p] and not (tmp_path / p).exists()


# ════════════════ (b) proses mati di langkah mana pun ════════════════
def _bungkus(monkeypatch, r2, mesin):
    """Setiap langkah yang mengubah sesuatu (Cloudflare, disk, catatan) lewat `mesin`."""
    r2.langkah = mesin
    for modul, nama in ((st, "_put_sync"), (st, "_delete_sync"), (ba, "_hapus_lokal_bila_sama")):
        asli = getattr(modul, nama)
        monkeypatch.setattr(modul, nama, lambda *a, _asli=asli, _n=nama: mesin(_n, lambda: _asli(*a)))
    tutup = ba._tutup

    async def _tutup(baris, isi):
        mesin("catat", lambda: None)
        return await tutup(baris, isi)
    monkeypatch.setattr(ba, "_tutup", _tutup)


async def _skenario(nama, r2, db, tmp_path):
    """Siapkan keadaan awal; kembalikan (path, isi, kerja yang akan diputus)."""
    lama = await _isi_lama(tmp_path, 1)
    p, d = next(iter(lama.items()))
    await _hidupkan()
    if nama == "unggah":
        baru = st.build_path("product_media", "jpg")
        return baru, FOTO + b"u", lambda: st.put_object(baru, FOTO + b"u", "image/jpeg")
    if nama == "unggah_putus":
        baru = "sales_returns/r9/ulang.jpg"                        # path terpakai: lewat server, arsip versi lama, kosongkan
        await st.put_object(baru, FOTO, "image/jpeg")

        async def _dua_langkah():
            await st.put_object(baru, FOTO + b"u", "image/jpeg")
            await ba.jalankan(pekerja=1)
        return baru, FOTO + b"u", _dua_langkah
    if nama == "hapus_di_server":                                  # belum pernah dikirim: arsipnya dibuat dari server
        return p, d, lambda: st.delete_object(p)
    await ba.isi_antrean(list(SEMUA))
    if nama == "pindah":
        return p, d, lambda: ba.jalankan(pekerja=1)
    await ba.jalankan(pekerja=1)
    await ba.minta_kosongkan(list(SEMUA))
    if nama == "kosongkan":
        return p, d, lambda: ba.jalankan(pekerja=1)
    await ba.jalankan(pekerja=1)
    return p, d, lambda: st.delete_object(p)


@pytest.mark.parametrize("sesudah", [False, True])
@pytest.mark.parametrize("nama", ["unggah", "unggah_putus", "pindah", "kosongkan", "hapus", "hapus_di_server"])
async def test_mati_di_langkah_mana_pun_berkas_tidak_hilang(r2, db, tmp_path, nama, sesudah, monkeypatch):
    await _telusuri(r2, db, tmp_path, nama, sesudah, monkeypatch)


async def _telusuri(r2, db, tmp_path, nama, sesudah, monkeypatch):
    p, d, kerja = await _skenario(nama, r2, db, tmp_path)
    awal_disk = {x: x.read_bytes() for x in tmp_path.rglob("*") if x.is_file()}
    awal_awan, awal_baris = dict(r2.ember["foto-kn"]), await db[ba.KOLEKSI].find({}).to_list(100)

    async def _pulihkan():
        r2.langkah = None
        for x in list(tmp_path.rglob("*")):
            if x.is_file():
                x.unlink()
        for x, isi in awal_disk.items():
            x.write_bytes(isi)
        r2.ember["foto-kn"] = dict(awal_awan)
        await db[ba.KOLEKSI].delete_many({})
        if awal_baris:
            await db[ba.KOLEKSI].insert_many([dict(b) for b in awal_baris])
        ba._JALAN.clear()
        awan.lupakan()

    def _di_mana():
        return [n for n, isi in (("server", (tmp_path / p).read_bytes() if (tmp_path / p).is_file() else None),
                                 ("cloudflare", r2.isi(p)), ("terhapus", r2.isi("terhapus/" + p))) if isi == d]
    with monkeypatch.context() as m:
        hitung = MatiDiLangkah()
        _bungkus(m, r2, hitung)
        await kerja()
    langkah = len(hitung.nama)
    assert langkah >= 2, hitung.nama
    for n in range(langkah):
        await _pulihkan()
        mati = False
        with monkeypatch.context() as m:
            _bungkus(m, r2, MatiDiLangkah(n, sesudah))
            try:
                await kerja()
            except ProsesMati:
                mati = True
        r2.langkah = None
        ket = f"{nama}: mati {'sesudah' if sesudah else 'sebelum'} langkah {n} ({hitung.nama[n]})"
        assert mati, ket
        # Unggahan yang mati sebelum tersimpan di mana pun memang belum pernah dijawab berhasil ke pengguna.
        tersimpan = bool(_di_mana())
        if not nama.startswith("unggah"):
            assert tersimpan, ket
        await _sewa_habis(db)
        for _ in range(3):
            assert (await ba.jalankan(pekerja=1))["gagal"] == 0, ket
        if tersimpan:
            assert _di_mana(), ket + " → hilang sesudah dilanjutkan"
            assert (await st.get_object(p))[0] == d, ket
        if nama.startswith("hapus"):
            assert _di_mana() == ["terhapus"], ket
        assert await db[ba.KOLEKSI].count_documents({"status": {"$in": ["menunggu", "hapus"]}}) == 0, ket


async def test_penelusuran_di_atas_bisa_memerah(r2, db, tmp_path, monkeypatch):
    """Dua kerusakan sengaja: menghapus tanpa menyalin dulu, dan mengosongkan server tanpa mencocokkan isi Cloudflare."""
    async def _tidak_menyalin(cfg, dari, ke):
        return await awan.kepala(cfg, dari)

    async def _selalu_sama(*a):
        return True
    with monkeypatch.context() as m:
        m.setattr(awan, "salin", _tidak_menyalin)
        with pytest.raises(AssertionError, match="hapus: mati"):
            await _telusuri(r2, db, tmp_path, "hapus", True, monkeypatch)
    p, d = "kn7/product_media/hilang.jpg", FOTO
    await st.put_object(p, d, "image/jpeg")
    (tmp_path / p).parent.mkdir(parents=True, exist_ok=True)
    (tmp_path / p).write_bytes(d)
    await db[ba.KOLEKSI].update_one({"_id": p}, {"$set": {"di_server": True, "kosongkan": True}})
    r2.ember["foto-kn"].pop(p)
    with monkeypatch.context() as m:
        m.setattr(awan, "sama", _selalu_sama)
        await ba.jalankan()
    assert not (tmp_path / p).exists()        # tanpa pencocokan berkasnya memang hilang; pencocokan itulah penjaganya


async def test_rahasia_tidak_masuk_log(r2, caplog):
    caplog.set_level(logging.DEBUG)
    await _hidupkan()
    r2.tolak_kunci = True
    with pytest.raises(awan.PenyimpananTakTerhubung):
        await st.get_object("kn7/product_media/x.jpg")
    r2.tolak_kunci, r2.mati = False, True
    with pytest.raises(awan.PenyimpananTakTerhubung):
        await st.get_object("kn7/product_media/x.jpg")
    assert "Cloudflare gagal" in caplog.text and RAHASIA not in caplog.text
