"""G8-A — E-katalog, sisi sales: menyusun, memperbarui, mencabut, PDF, masa berlaku, dan barang yang boleh ditawarkan."""
from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone

import pytest

from pembantu_ekatalog import KSC, PEMASOK, isian, siapkan, token_dari

pytestmark = pytest.mark.anyio


@pytest.fixture(scope="module")
async def data(db, akun):
    return await siapkan(db, akun)


async def _buat(klien, sesi, u, kode=200, **kw):
    r = await klien.post("/api/ekatalog", headers=await sesi(u), json=isian(**kw))
    assert r.status_code == kode, r.text
    return r.json()


def _nama(j):
    return [b["nama"] for b in j["barang"]]


async def test_barang_yang_ditawarkan(klien, sesi, data):
    """Tidak ditawarkan: mutu selain A, nonaktif, bahan mentah, BS kiloan, dan barang khusus pelanggan lain."""
    h = await sesi(data["ani"])
    r = await klien.get("/api/ekatalog/barang", headers=h, params={"q": "", "page_size": 100})
    assert r.status_code == 200, r.text
    semua = {b["artikel"]: b for b in r.json()["items"]}
    assert {"ptpl_g8a_baru", "ptpl_g8a_lama"} <= set(semua)
    assert not {"ptpl_g8a_khusus", "ptpl_g8a_greige", "ptpl_g8a_mati", "prd_g8a_bs"} & set(semua)
    assert {w["nama"] for w in semua["ptpl_g8a_baru"]["warna"]} == {"HITAM", "PUTIH", "MERAH"}
    assert [w["nama"] for w in semua["ptpl_g8a_lama"]["warna"]] == ["NAVY"], "lot berbeda = satu warna"
    assert "prd_g8a_hitam_b" not in json.dumps(semua)
    r = await klien.get("/api/ekatalog/barang", headers=h, params={"q": "twill navy"})
    assert [b["artikel"] for b in r.json()["items"]] == ["ptpl_g8a_lama"]
    r = await klien.get("/api/ekatalog/barang", headers=h, params={"kategori": "Knitting", "q": "bangkok"})
    assert r.json()["total"] == 1


async def test_barang_khusus_pelanggan_hanya_untuk_pemiliknya(klien, sesi, data):
    r = await klien.get("/api/ekatalog/barang", headers=await sesi(data["budi"]),
                        params={"customer_id": "cus_g8a_lain", "q": "label"})
    assert [b["artikel"] for b in r.json()["items"]] == ["ptpl_g8a_khusus"]
    j = await _buat(klien, sesi, data["ani"], 400, barang=[{"artikel": "ptpl_g8a_khusus"}])
    assert "tidak ada barang" in j["detail"].lower()


async def test_pelanggan_harus_boleh_dibuka_sales(klien, sesi, data):
    j = await _buat(klien, sesi, data["ani"], 404, customer_id="cus_g8a_lain")
    assert "Pelanggan" in j["detail"] and "Saingan" not in j["detail"]
    r = await klien.get("/api/ekatalog/barang", headers=await sesi(data["ani"]), params={"customer_id": "cus_g8a_lain"})
    assert r.status_code == 404


async def test_harga_butuh_pelanggan(klien, sesi, data):
    j = await _buat(klien, sesi, data["ani"], 400, dengan_harga=True)
    assert "Pilih pelanggan" in j["detail"]


async def test_nomor_wa_wajib_dan_dibakukan(klien, sesi, data):
    j = await _buat(klien, sesi, data["ani"], 400, kontak_wa="")
    assert "WhatsApp" in j["detail"]
    j = await _buat(klien, sesi, data["ani"], 400, kontak_wa="12")
    assert "WhatsApp" in j["detail"]
    j = await _buat(klien, sesi, data["ani"])
    assert j["kontak_wa"] == "6281211112222"
    t = (await klien.get(f"/api/katalog/{token_dari(j)}")).text
    assert "https://wa.me/6281211112222" in t


async def test_harga_warna_seragam_dan_mulai(klien, sesi, data):
    j = await _buat(klien, sesi, data["ani"], customer_id="cus_g8a_tujuan", dengan_harga=True)
    b = {x["nama"]: x for x in j["barang"]}
    warna = {w["nama"]: w["harga"] for w in b["RAYON SALUR"]["warna"]}
    assert warna["HITAM"] == "Rp 47.500 / yard" and warna["PUTIH"] == "Rp 52.000 / yard"
    assert b["RAYON SALUR"]["harga"] == "Rp 47.500 – Rp 52.000 / yard"
    # dua lot warna yang sama dengan harga berbeda → harga termurah ditulis "mulai"
    assert b["TWILL BANGKOK"]["warna"][0]["harga"] == "mulai Rp 48.000 / kg"


async def test_harga_khusus_berjumlah_minimum_ditulis_dengan_syaratnya(klien, sesi, db, data):
    await db.price_approvals.insert_one(
        {"id": "pa_g8a", "entity_id": KSC, "customer_id": "cus_g8a_tujuan", "product_id": "prd_g8a_putih", "status": "approved",
         "scope": "standing", "requested_price": 45_000, "min_quantity": 500, "decided_at": "2026-12-02T00:00:00+00:00"})
    try:
        j = await _buat(klien, sesi, data["ani"], customer_id="cus_g8a_tujuan", dengan_harga=True)
        w = {w["nama"]: w["harga"] for b in j["barang"] for w in b["warna"]}
        assert w["PUTIH"] == "Rp 52.000 / yard (Rp 45.000 untuk minimal 500 yard)"
    finally:
        await db.price_approvals.delete_one({"id": "pa_g8a"})


async def test_keterangan_ppn_mengikuti_pt(klien, sesi, data):
    j = await _buat(klien, sesi, data["ani"], customer_id="cus_g8a_tujuan", dengan_harga=True)
    t = (await klien.get(f"/api/katalog/{token_dari(j)}")).text
    assert "Harga belum termasuk PPN" in t


async def test_bagian_dan_kategori(klien, sesi, db, data):
    h = await sesi(data["ani"])
    p = (await klien.get("/api/ekatalog/pilihan", headers=h)).json()
    assert p["berlaku_hari"] == 30 and p["kontak"] == {"nama": "Ani Sales", "wa": "6281211112222"} and p["boleh_harga"] is True
    assert "Knitting" in {k["kode"] for k in p["kategori"]} and {b["kode"] for b in p["bagian"]} == {"unggulan", "terlaris"}
    await db.products.update_one({"id": "prd_g8a_hitam"}, {"$set": {"is_featured": True, "featured_rank": 1}})
    try:
        j = await _buat(klien, sesi, data["ani"], barang=[], bagian=["unggulan"], kategori=["Knitting"])
        assert j["barang"][0]["nama"] == "RAYON SALUR" and j["barang"][0]["bagian"] == "Produk unggulan"
        assert "TWILL BANGKOK" in _nama(j)
        await _buat(klien, sesi, data["ani"], 400, barang=[], bagian=["rahasia"])
        await _buat(klien, sesi, data["ani"], 400, barang=[], bagian=[], kategori=[])
    finally:
        await db.products.update_one({"id": "prd_g8a_hitam"}, {"$set": {"is_featured": False}})


async def test_pilih_sebagian_warna(klien, sesi, data):
    j = await _buat(klien, sesi, data["ani"], barang=[{"artikel": "ptpl_g8a_baru", "warna": ["prd_g8a_putih"]}])
    assert [w["nama"] for w in j["barang"][0]["warna"]] == ["PUTIH"]


async def test_batas_jumlah_barang(klien, sesi, data, monkeypatch):
    from services import ekatalog_service as svc

    async def _maks(entity_id):
        return 1
    monkeypatch.setattr(svc, "maks_artikel", _maks)
    j = await _buat(klien, sesi, data["ani"], 400)
    assert "paling banyak 1" in j["detail"]


async def test_masa_berlaku_dari_pengaturan(klien, sesi, kepala_admin, data):
    from services.book_date import WIB
    j = await _buat(klien, sesi, data["ani"])
    sampai = datetime.fromisoformat(j["berlaku_sampai"]).astimezone(WIB)
    assert sampai.date() == (datetime.now(timezone.utc).astimezone(WIB) + timedelta(days=30)).date()
    r = await klien.put("/api/config/values", headers=kepala_admin, json={"items": [{
        "key": "ekatalog.berlaku_hari", "value": 7, "scope_type": "entity", "scope_id": KSC, "reason": "uji masa berlaku"}]})
    assert r.status_code == 200, r.text
    j = await _buat(klien, sesi, data["ani"])
    sampai = datetime.fromisoformat(j["berlaku_sampai"]).astimezone(WIB)
    assert sampai.date() == (datetime.now(timezone.utc).astimezone(WIB) + timedelta(days=7)).date()


async def test_perbarui_isi_tautan_tetap(klien, sesi, db, data):
    h = await sesi(data["ani"])
    j = await _buat(klien, sesi, data["ani"])
    kunci = {b["nama"]: b["kunci"] for b in j["barang"]}
    await klien.post(f"/api/katalog/{token_dari(j)}/jejak", json={"p": "pengunjung-lama-1", "buka": True,
                                                              "dilihat": [kunci["TWILL BANGKOK"]]})
    await db.ekatalog.update_one({"id": j["id"]}, {"$set": {"berlaku_sampai": "2026-01-01T00:00:00+00:00"}})
    await db.products.update_one({"id": "prd_g8a_hitam"}, {"$set": {"status": "inactive"}})
    try:
        r = await klien.post(f"/api/ekatalog/{j['id']}/perbarui", headers=h)
        assert r.status_code == 200, r.text
        k = r.json()
        assert k["tautan"] == j["tautan"] and k["status"] == "aktif"
        assert "HITAM" not in {w["nama"] for b in k["barang"] for w in b["warna"]}
        assert {b["nama"]: b["kunci"] for b in k["barang"]}["TWILL BANGKOK"] == kunci["TWILL BANGKOK"], "jejak lama tetap sah"
        assert {b["nama"]: b["dilihat"] for b in k["barang"]}["TWILL BANGKOK"] == 1
        assert (await klien.get(f"/api/katalog/{token_dari(j)}")).status_code == 200
    finally:
        await db.products.update_one({"id": "prd_g8a_hitam"}, {"$set": {"status": "active"}})


async def test_dicabut_tidak_bisa_dihidupkan_lagi(klien, sesi, db, data):
    h = await sesi(data["ani"])
    j = await _buat(klien, sesi, data["ani"])
    for _ in range(2):
        r = await klien.post(f"/api/ekatalog/{j['id']}/cabut", headers=h)
        assert r.status_code == 200 and r.json()["status"] == "dicabut"
    r = await klien.post(f"/api/ekatalog/{j['id']}/perbarui", headers=h)
    assert r.status_code == 409 and "dicabut" in r.json()["detail"]
    assert await db.audit_logs.count_documents({"entity_type": "ekatalog", "entity_id": j["id"], "action": "ekatalog_dicabut"}) == 1
    log = json.dumps(await db.audit_logs.find({"entity_type": "ekatalog"}, {"_id": 0}).to_list(50), default=str)
    assert token_dari(j) not in log, "tautan tidak ikut tertulis di jejak audit"


async def test_token_acak_dan_unik(klien, sesi, data):
    tok = {token_dari(await _buat(klien, sesi, data["ani"])) for _ in range(5)}
    assert len(tok) == 5 and all(len(t) >= 43 for t in tok)


async def test_sales_hanya_melihat_katalognya(klien, sesi, akun, data):
    j = await _buat(klien, sesi, data["ani"], judul="Punya Ani")
    hb = await sesi(data["budi"])
    daftar = (await klien.get("/api/ekatalog", headers=hb)).json()
    assert j["id"] not in {x["id"] for x in daftar["items"]}
    for m, p in (("GET", ""), ("GET", "/pdf"), ("POST", "/perbarui"), ("POST", "/cabut")):
        assert (await klien.request(m, f"/api/ekatalog/{j['id']}{p}", headers=hb)).status_code == 404, p
    manajer = await sesi(await akun("manager"))
    assert j["id"] in {x["id"] for x in (await klien.get("/api/ekatalog", headers=manajer, params={"page_size": 100})).json()["items"]}


async def test_katalog_pt_lain_tidak_terbuka(klien, sesi, akun, data):
    j = await _buat(klien, sesi, data["ani"])
    kanda = await sesi(await akun("manager", entitas=("ent_kanda",)), entitas="ent_kanda")
    assert (await klien.get(f"/api/ekatalog/{j['id']}", headers=kanda)).status_code == 404
    assert (await klien.get("/api/ekatalog", headers=kanda)).json()["total"] == 0


async def test_daftar_berhalaman_dan_saringan(klien, sesi, db, data):
    h = await sesi(data["ani"])
    j = await _buat(klien, sesi, data["ani"], judul="Khusus Saringan")
    r = (await klien.get("/api/ekatalog", headers=h, params={"q": "saringan", "status": "aktif"})).json()
    assert r["total"] == 1 and r["items"][0]["id"] == j["id"]
    assert set(r) >= {"items", "total", "page", "page_size"} and "barang" not in r["items"][0]
    await db.ekatalog.update_one({"id": j["id"]}, {"$set": {"berlaku_sampai": "2026-01-01T00:00:00+00:00"}})
    for status, n in (("aktif", 0), ("kedaluwarsa", 1), ("dicabut", 0)):
        assert (await klien.get("/api/ekatalog", headers=h, params={"q": "saringan", "status": status})).json()["total"] == n, status


async def test_pdf_dari_potret_yang_sama(klien, sesi, data, monkeypatch):
    from services import cetak_pdf
    lihat = {}

    async def _pdf(html):
        lihat["html"] = html
        return b"%PDF-uji"
    monkeypatch.setattr(cetak_pdf, "buat", _pdf)
    j = await _buat(klien, sesi, data["ani"], customer_id="cus_g8a_tujuan")
    r = await klien.get(f"/api/ekatalog/{j['id']}/pdf", headers=await sesi(data["ani"]))
    assert r.status_code == 200 and r.headers["content-type"] == "application/pdf" and r.content.startswith(b"%PDF")
    h = lihat["html"]
    for rahasia in (PEMASOK, "31777", "31.777", "RHS", "4321", "Toko Tujuan", "Toko Saingan", "prd_g8a", "WI7071", "Rp "):
        assert rahasia not in h, rahasia
    assert "RAYON SALUR" in h and "Perkiraan datang Maret 2099" in h


async def test_perkiraan_datang(monkeypatch):
    from services import ekatalog_barang as eb
    hari = "2026-12-23"
    assert eb.teks_stok(5, [], hari) == "Tersedia"
    assert eb.teks_stok(0, ["2027-01-10", "2026-12-28"], hari) == "Perkiraan datang Desember"
    assert eb.teks_stok(0, ["2027-01-10"], hari) == "Perkiraan datang Januari 2027"
    assert eb.teks_stok(0, ["2026-12-01"], hari) == "Perkiraan datang Desember", "bulan berjalan belum lewat"
    assert eb.teks_stok(0, ["2026-11-01", ""], hari) == "Tanya ketersediaan", "janji yang sudah lewat tidak diulang ke pelanggan"
    assert eb.teks_stok(-3, [], hari) == "Tanya ketersediaan"


# ─── unduhan daftar ─────────────────────────────────────────────────────────────────────────────────────────────────

async def test_unduhan_daftar_sama_dengan_layar_dan_tanpa_tautan(klien, sesi, data):
    """Unduhan Excel daftar e-katalog: hanya katalog milik pelaku, saringan status server yang sama, tanpa token/tautan."""
    aktif = await _buat(klien, sesi, data["ani"], judul="Milik Ani")
    lama = await _buat(klien, sesi, data["ani"], judul="Ani dicabut")
    await _buat(klien, sesi, data["budi"], judul="Milik Budi")
    h = await sesi(data["ani"])
    assert (await klien.post(f"/api/ekatalog/{lama['id']}/cabut", headers=h)).status_code == 200
    from services.export_registry import DATASETS
    ds = next(d for d in DATASETS if d["id"] == "ekatalog")
    assert not [c for c in ds["columns"] if "token" in c["path"] or c["path"].startswith(("publik", "dalam"))]

    async def unduh(**kw):
        r = await klien.post("/api/export-center/preview", headers=h, json={"dataset": "ekatalog", "columns": ["judul"], "limit": 200, **kw})
        assert r.status_code == 200, r.text
        return {x["judul"] for x in r.json()["rows"]}
    semua = await unduh()
    assert {"Milik Ani", "Ani dicabut"} <= semua and "Milik Budi" not in semua
    dicabut = await unduh(screen_filter="ekatalog_status:dicabut")
    assert "Ani dicabut" in dicabut and "Milik Ani" not in dicabut
    assert aktif["status"] == "aktif"


async def test_nomor_wa_diingat_dari_katalog_terakhir(klien, sesi, db, data):
    """Akun tanpa nomor telepon: form berikutnya sudah terisi nomor yang dipakai sales itu sendiri di katalog terakhirnya."""
    u = data["budi"]
    await db.users.update_one({"id": u["id"]}, {"$unset": {"phone": ""}})
    await _buat(klien, sesi, u, kontak_wa="0813 2222 3333")
    r = await klien.get("/api/ekatalog/pilihan", headers=await sesi(u))
    assert r.status_code == 200 and r.json()["kontak"]["wa"].endswith("81322223333")
    r = await klien.get("/api/ekatalog/pilihan", headers=await sesi(data["ani"]))
    assert not r.json()["kontak"]["wa"].endswith("81322223333"), "nomor sales lain tidak ikut"
