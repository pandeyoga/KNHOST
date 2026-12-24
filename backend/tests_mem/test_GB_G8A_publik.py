"""G8-A — E-katalog, sisi umum: yang diperiksa JAWABAN SERVER (halaman, foto, dan jejak), bukan tampilan layar.

Aturan yang dikunci:
* jawaban untuk umum tidak pernah memuat pemasok, harga modal, kode asli, stok berupa angka, nama/kode pelanggan mana pun,
  atau harga pelanggan lain;
* ketersediaan ditulis "Tersedia", "Perkiraan datang <bulan>", atau "Tanya ketersediaan";
* katalog tidak dikenal, dicabut, dan lewat masa berlaku dijawab sama persis;
* tidak diindeks mesin pencari, tidak disimpan perantara, dan berbatas laju;
* jejak hanya menerima barang yang memang ada di katalog itu; orang dalam yang sedang masuk aplikasi tidak dihitung.
"""
from __future__ import annotations

import io
import json
import re

import pytest

from pembantu_ekatalog import KSC, TERLARANG, isian, siapkan, token_dari

pytestmark = pytest.mark.anyio


@pytest.fixture(scope="module")
async def data(db, akun):
    return await siapkan(db, akun)


@pytest.fixture(autouse=True)
def _laju_bersih():
    from services import ekatalog_publik as pub
    pub.LAJU.kosongkan()
    yield
    pub.LAJU.kosongkan()


async def _buat(klien, sesi, u, **kw) -> dict:
    r = await klien.post("/api/ekatalog", headers=await sesi(u), json=isian(**kw))
    assert r.status_code == 200, r.text
    return r.json()


def _tanpa_acak(teks: str) -> str:
    """Token dan penanda acak dibuang dulu: hurufnya bisa kebetulan sama dengan kode yang dicari."""
    return re.sub(r"(nonce[-=]\"?|katalog/)[A-Za-z0-9_-]{12,}", r"\1", teks)


def _tanpa_rahasia(teks: str, *, kecuali=()) -> None:
    teks = _tanpa_acak(teks)
    for nama, isi in TERLARANG.items():
        if nama not in kecuali:
            assert isi.lower() not in teks.lower(), f"{nama} ({isi}) ada di jawaban umum"


async def test_halaman_tanpa_harga_tidak_memuat_rahasia(klien, sesi, data):
    j = await _buat(klien, sesi, data["ani"], customer_id="cus_g8a_tujuan")
    r = await klien.get(f"/api/katalog/{token_dari(j)}")
    assert r.status_code == 200 and "text/html" in r.headers["content-type"]
    t = r.text
    _tanpa_rahasia(t)
    _tanpa_rahasia(json.dumps(dict(r.headers)))
    assert "Koleksi Januari" in t and "RAYON SALUR" in t and "TWILL BANGKOK" in t and "HITAM" in t
    assert "Rp" not in _tanpa_acak(t), "katalog tanpa harga tidak menyebut nominal"
    assert "Tersedia" in t and "Perkiraan datang Maret 2099" in t and "Tanya ketersediaan" in t
    assert "KF-WV26000071" in t, "kode umum (tanpa asal, pemasok, mutu) tampil"


async def test_halaman_dengan_harga_memakai_harga_pelanggan_itu(klien, sesi, data):
    j = await _buat(klien, sesi, data["ani"], customer_id="cus_g8a_tujuan", dengan_harga=True)
    t = (await klien.get(f"/api/katalog/{token_dari(j)}")).text
    assert "Rp 47.500" in t, "harga khusus pelanggan tujuan"
    assert "Rp 52.000" in t, "warna tanpa harga khusus memakai harga jual biasa"
    _tanpa_rahasia(t, kecuali=("harga umum",))


async def test_isi_tersimpan_untuk_umum_juga_bersih(klien, sesi, db, data):
    """Potret yang dibaca halaman umum disusun dari daftar isian yang diizinkan, jadi bersih sejak disimpan."""
    j = await _buat(klien, sesi, data["ani"], customer_id="cus_g8a_tujuan", dengan_harga=True)
    d = await db.ekatalog.find_one({"id": j["id"]}, {"_id": 0, "publik": 1})
    _tanpa_rahasia(json.dumps(d["publik"], ensure_ascii=False), kecuali=("harga umum",))
    assert set(d["publik"]) == {"judul", "catatan", "penjual", "kontak_nama", "kontak_wa", "keadaan_per", "berlaku_sampai",
                                "dengan_harga", "catatan_harga", "barang"}
    b = d["publik"]["barang"][0]
    assert set(b) == {"kunci", "nama", "kode", "kategori", "bagian", "lebar", "gramasi", "satuan", "harga", "ada_foto",
                      "ilustrasi", "warna"}
    assert set(b["warna"][0]) == {"kunci", "nama", "hex", "kode", "stok", "harga"}


async def test_jawaban_sama_untuk_semua_katalog_yang_tidak_berlaku(klien, sesi, db, data):
    h = await sesi(data["ani"])
    dicabut, lewat = await _buat(klien, sesi, data["ani"]), await _buat(klien, sesi, data["ani"])
    r = await klien.post(f"/api/ekatalog/{dicabut['id']}/cabut", headers=h)
    assert r.status_code == 200 and r.json()["status"] == "dicabut", r.text
    await db.ekatalog.update_one({"id": lewat["id"]}, {"$set": {"berlaku_sampai": "2026-01-01T00:00:00+00:00"}})
    jawab = [await klien.get(f"/api/katalog/{t}") for t in (token_dari(dicabut), token_dari(lewat), "A" * 43, "x")]
    assert {r.status_code for r in jawab} == {404}
    assert len({r.text.replace(r.text.split('nonce="')[1].split('"')[0], "") for r in jawab}) == 1, "teksnya sama persis"
    assert "sudah tidak berlaku" in jawab[0].text and "Koleksi Januari" not in jawab[0].text
    for t in (token_dari(dicabut), token_dari(lewat)):
        assert (await klien.get(f"/api/katalog/{t}/foto/b1")).status_code == 404
        assert (await klien.post(f"/api/katalog/{t}/jejak", json={"p": "a" * 16, "buka": True})).status_code == 404


async def test_tidak_diindeks_dan_tidak_disimpan_perantara(klien, sesi, data):
    j = await _buat(klien, sesi, data["ani"])
    r = await klien.get(f"/api/katalog/{token_dari(j)}")
    assert "noindex" in r.headers["x-robots-tag"] and "nofollow" in r.headers["x-robots-tag"]
    assert '<meta name="robots" content="noindex' in r.text
    assert "no-store" in r.headers["cache-control"]
    assert r.headers["referrer-policy"] == "no-referrer"
    csp = r.headers["content-security-policy"]
    assert "default-src 'none'" in csp and "unsafe-inline" not in csp and "frame-ancestors 'none'" in csp
    assert (await klien.get("/api/katalog/" + "A" * 43)).headers["x-robots-tag"].startswith("noindex")


async def test_teks_isian_tidak_menjadi_perintah_halaman(klien, sesi, data):
    j = await _buat(klien, sesi, data["ani"], judul='<script>alert(1)</script>', catatan='"><img src=x onerror=alert(2)>',
                    kontak_nama="Ani</script><script>alert(3)</script>")
    t = (await klien.get(f"/api/katalog/{token_dari(j)}")).text
    assert "<script>alert" not in t and "<img src=x" not in t and "&lt;script&gt;alert(1)" in t


async def test_kode_asli_di_judul_dan_catatan_ikut_disamarkan(klien, sesi, data):
    j = await _buat(klien, sesi, data["ani"], judul="Promo KF-WV26000071-L-RHS-001-A",
                    catatan="Lihat juga KNWVN0071-I-NAVY-XA-ZQ-XA")
    t = (await klien.get(f"/api/katalog/{token_dari(j)}")).text
    _tanpa_rahasia(t)


async def test_batas_laju(klien, sesi, db, data):
    j = await _buat(klien, sesi, data["ani"])
    from services import ekatalog_publik as pub
    pub.LAJU.kosongkan()
    kode = [(await klien.get(f"/api/katalog/{token_dari(j)}")).status_code for _ in range(61)]
    assert kode[:60] == [200] * 60 and kode[60] == 429
    r = await klien.get("/api/katalog/" + "B" * 43)
    assert r.status_code == 429 and int(r.headers["retry-after"]) >= 1, "batas dihitung per pengunjung, bukan per katalog"


async def test_batas_laju_satu_katalog_dari_banyak_alamat(klien, sesi, data, monkeypatch):
    """Banyak alamat berbeda membuka satu katalog bersama-sama: tetap ada batasnya, dan katalog lain tidak ikut tertahan."""
    j, lain = await _buat(klien, sesi, data["ani"]), await _buat(klien, sesi, data["ani"])
    from services import ekatalog_publik as pub

    async def dua():
        return 2
    monkeypatch.setattr(pub, "batas_laju", dua)
    pub.LAJU.kosongkan()

    async def buka(k, n):
        return (await klien.get(f"/api/katalog/{token_dari(k)}", headers={"X-Forwarded-For": f"203.0.113.{n}, 10.0.0.2"})).status_code
    assert [await buka(j, n) for n in range(41)] == [200] * 40 + [429]
    assert await buka(lain, 200) == 200


async def test_jejak_dicatat_dan_dibaca_sales(klien, sesi, db, data):
    j = await _buat(klien, sesi, data["ani"], customer_id="cus_g8a_tujuan")
    tok, h = token_dari(j), await sesi(data["ani"])
    await klien.get(f"/api/katalog/{tok}")
    d = (await klien.get(f"/api/ekatalog/{j['id']}", headers=h)).json()
    assert d["dibuka"]["kali"] == 0, "pratinjau tautan (tanpa penanda layar) tidak dihitung"
    w = d["barang"][0]["warna"][0]["kunci"]
    r = await klien.post(f"/api/katalog/{tok}/jejak", json={"p": "pengunjung-satu-01", "buka": True, "dilihat": ["b1", "zz"],
                                                         "dipilih": [w, "palsu"], "tanya": True})
    assert r.status_code == 204 and r.content == b""
    await klien.post(f"/api/katalog/{tok}/jejak", json={"p": "pengunjung-satu-01", "buka": False, "dilihat": ["b2"]})
    await klien.post(f"/api/katalog/{tok}/jejak", json={"p": "pengunjung-satu-01", "buka": True})
    await klien.post(f"/api/katalog/{tok}/jejak", json={"p": "pengunjung-dua-002", "buka": True})
    d = (await klien.get(f"/api/ekatalog/{j['id']}", headers=h)).json()
    assert d["dibuka"]["kali"] == 3 and d["dibuka"]["pengunjung"] == 2 and d["dibuka"]["terakhir"]
    barang = {b["kunci"]: b for b in d["barang"]}
    assert barang["b1"]["dilihat"] == 1 and barang["b2"]["dilihat"] == 1 and barang["b1"]["dipilih"] == 1
    k = {x["kali"]: x for x in d["kunjungan"]}[2]
    assert len(k["dilihat"]) == 2 and k["dipilih"] == ["RAYON SALUR HITAM"] and k["tanya"] is True
    mentah = json.dumps(await db.ekatalog_kunjungan.find({}, {"_id": 0}).to_list(10), default=str)
    assert "palsu" not in mentah and "zz" not in mentah and "127.0.0.1" not in mentah, "tanpa barang asing, tanpa alamat jaringan"


async def test_jejak_menolak_isian_aneh(klien, sesi, data):
    j = await _buat(klien, sesi, data["ani"])
    tok = token_dari(j)
    for badan in (b"bukan json", b"[]", b'{"p": 5}', b'{"p": "a b"}', b'{"p": "' + b"a" * 20 + b'", "dilihat": {"$gt": ""}}',
                  b'{"p": "' + b"a" * 20 + b'", "dilihat": ["' + b"b" * 20_000 + b'"]}'):
        r = await klien.post(f"/api/katalog/{tok}/jejak", content=badan, headers={"content-type": "application/json"})
        assert r.status_code in (400, 413), (badan[:30], r.status_code)


async def test_orang_dalam_tidak_dihitung(klien, sesi, data):
    j = await _buat(klien, sesi, data["ani"])
    h = await sesi(data["ani"])
    token_sesi = h["Authorization"].split()[1]
    r = await klien.post(f"/api/katalog/{token_dari(j)}/jejak", json={"p": "orang-dalam-0001", "buka": True},
                         headers={"cookie": f"session_token={token_sesi}"})
    assert r.status_code == 204
    d = (await klien.get(f"/api/ekatalog/{j['id']}", headers=h)).json()
    assert d["dibuka"]["kali"] == 0


async def test_foto_hanya_yang_disetujui_dan_diperkecil(klien, sesi, db, data):
    from PIL import Image
    from services import storage_service as st
    buf = io.BytesIO()
    Image.new("RGB", (1600, 1200), (90, 20, 20)).save(buf, format="JPEG", exif=b"Exif\x00\x00rahasia-kamera")
    jalan = st.build_path("product_media", "jpg")
    await st.put_object(jalan, buf.getvalue(), "image/jpeg")
    media = [{"id": "m_draf", "path": "kn7/product_media/draf.jpg", "status": "draft", "sort_order": 0},
             {"id": "m_ok", "path": jalan, "status": "approved", "sort_order": 1, "filename": "foto dari pemasok.jpg"}]
    await db.products.update_one({"id": "prd_g8a_hitam"}, {"$set": {"media": media, "cover_media_id": "m_ok"}})
    try:
        j = await _buat(klien, sesi, data["ani"])
        tok = token_dari(j)
        t = (await klien.get(f"/api/katalog/{tok}")).text
        assert f"/api/katalog/{tok}/foto/b1" in t and jalan not in t and "foto dari pemasok" not in t
        r = await klien.get(f"/api/katalog/{tok}/foto/b1")
        assert r.status_code == 200 and r.headers["content-type"] == "image/jpeg"
        im = Image.open(io.BytesIO(r.content))
        assert max(im.size) <= 800 and b"rahasia-kamera" not in r.content
        assert "noindex" in r.headers["x-robots-tag"]
        assert (await klien.get(f"/api/katalog/{tok}/foto/b2")).status_code == 404
        assert (await klien.get(f"/api/katalog/{tok}/foto/..%2f..%2fetc")).status_code == 404
    finally:
        st._abs_path(jalan).unlink(missing_ok=True)
        await db.products.update_one({"id": "prd_g8a_hitam"}, {"$set": {"media": [], "cover_media_id": ""}})


async def test_rute_umum_hanya_tiga(aplikasi):
    umum = {(m, r.path) for r in aplikasi.routes if getattr(r, "path", "").startswith("/api/katalog")
            for m in (r.methods or ()) if m not in ("HEAD", "OPTIONS")}
    assert umum == {("GET", "/api/katalog/{token}"), ("GET", "/api/katalog/{token}/foto/{kunci}"),
                    ("POST", "/api/katalog/{token}/jejak")}
    assert KSC
