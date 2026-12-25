"""G6-A — catatan divisi, harga pemenang, dan nama pemasok di sample hanya dibaca yang berhak.

Semua rute baca aplikasi disapu sebagai sales pemegang tokonya, sales lain, dan gudang (ketiganya boleh membuka sample), lalu
cetakan dan unduhannya. Jawaban rute tulis disapu di `test_GB_G6-A_pintu_tulis.py`. Yang menegakkannya satu tempat:
`services/penyaji_sample.py`, dipanggil `redaksi_respons` untuk semua jawaban."""
import pathlib
import re

import pytest

from pembantu_g6a_sample import (CATATAN, PEMASOK, PEMASOK2, PEMBACA, dunia_sample, penanda, sapu_baca, simpanan_uji)
from pembantu_rqc import larik_bertapis

pytestmark = pytest.mark.anyio


@pytest.fixture(autouse=True, scope="module")
def simpanan(tmp_path_factory):
    mp = pytest.MonkeyPatch()
    simpanan_uji(mp, tmp_path_factory)
    with larik_bertapis():
        yield
    mp.undo()


@pytest.fixture(scope="module")
async def d(simpanan, db, klien, akun, sesi, kepala_admin):
    return await dunia_sample(db, klien, akun, sesi, kepala_admin)


async def _sample(klien, d, sid: str, siapa: str = "sales") -> dict:
    r = await klien.get(f"/api/rnd/samples/{sid}", headers=d[f"h_{siapa}"])
    assert r.status_code == 200, r.text
    return r.json()


@pytest.mark.parametrize("siapa", PEMBACA)
async def test_semua_rute_baca_tanpa_catatan_dalam_harga_dan_pemasok(klien, d, siapa):
    terbaca, bocor = await sapu_baca(klien, d, siapa)
    assert {"/api/rnd/samples", "/api/rnd/samples/{sample_id}", "/api/rnd/specs/{spec_id}", "/api/special-orders/{order_id}",
            "/api/color-library/{color_id}/links", "/api/products/{product_id}"} <= terbaca
    assert len(terbaca) > 60, f"hanya {len(terbaca)} rute terbaca"
    assert not bocor, "\n".join(f"{u}: {k}" for u, k in bocor.items())


# ─── Pemasok disamarkan, pesertanya tetap bisa dibedakan ────────────────────
async def test_dua_pemasok_satu_sample_tetap_terpisah(klien, d):
    s = await _sample(klien, d, d["jalan"])
    assert [(p["supplier_id"], p["supplier_name"]) for p in s["participants"]] == [("mitra-a", "Pemasok A"), ("mitra-b", "Pemasok B")]
    assert [(r["supplier_id"], r["round_no"], r["supplier_name"]) for r in s["rounds"]] == [
        ("mitra-a", 1, "Pemasok A"), ("mitra-b", 1, "Pemasok B"), ("mitra-a", 2, "Pemasok A")]
    assert s["rounds"][1]["note"] == "Contoh dari Pemasok B sudah cocok"
    diputus = await _sample(klien, d, d["diputus"])
    assert diputus["decision"]["supplier_id"] == diputus["participants"][0]["supplier_id"] == "mitra-a"
    ulang = await _sample(klien, d, d["ulang2"])
    assert ulang["revalidation"]["supplier_name"] == "Pemasok A" and ulang["revalidation"]["reason"] == "Uji ulang atas keputusan PIC"
    baris = next(x for x in (await klien.get("/api/rnd/samples", headers=d["h_sales"])).json()["items"] if x["id"] == d["jalan"])
    assert [p["supplier_id"] for p in baris["participants"]] == ["mitra-a", "mitra-b"]


async def test_penanda_sama_untuk_pemasok_lain_di_sample_lain(klien, d, db):
    """Kunci hanya urutan di sample itu: pemasok yang sama bisa berhuruf lain di sample lain, jadi tidak menunjuk siapa pun."""
    from pembantu_g6a_sample import peserta, ronde, tulis_sample
    sid = await tulis_sample(db, d, participants=[peserta(d["sup2"], PEMASOK2)], rounds=[ronde(d["sup2"], 1, PEMASOK2)])
    s = await _sample(klien, d, sid)
    assert s["participants"][0]["supplier_id"] == "mitra-a" and s["rounds"][0]["supplier_name"] == "Pemasok A"
    asli = await _sample(klien, d, sid, "gudang")   # gudang boleh melihat pemasok
    assert asli["participants"][0]["supplier_id"] == d["sup2"] and asli["rounds"][0]["supplier_name"] == PEMASOK2


async def test_surat_dicetak_menurut_pemasok_yang_dipilih(klien, d):
    async def surat(kunci, siapa="sales"):
        r = await klien.get(f"/api/pdf/render/md_sample_work_order/{d['jalan']}?format=html&supplier_id={kunci}", headers=d[f"h_{siapa}"])
        assert r.status_code == 200, r.text
        return r.text

    # Kunci "Pemasok A/B" dari layar sales diperiksa lewat pembaca yang boleh melihat nama; surat untuk sales sendiri boleh tanpa nama (G2-D).
    satu, dua = await surat("mitra-a", "gudang"), await surat("mitra-b", "gudang")
    assert PEMASOK in satu and PEMASOK2 not in satu
    assert PEMASOK2 in dua and PEMASOK not in dua
    assert PEMASOK2 in await surat(d["sup2"], "gudang")
    assert PEMASOK2 not in await surat("mitra-a") and PEMASOK not in await surat("mitra-b")


async def test_kunci_netral_diterima_saat_menulis(klien, d, db, akun, sesi, peran_tanpa_acuan):
    """Peran yang mengerjakan sample tanpa hak melihat pemasok memilih "Pemasok B"; yang tersimpan tetap pemasok aslinya."""
    h = await sesi(await akun(await peran_tanpa_acuan({"rnd": ["view", "submit", "assess", "decide"]})))
    r = await klien.post(f"/api/rnd/samples/{d['jalan']}/rounds", headers=h, json={"supplier_id": "mitra-b", "type_code": "labdip"})
    assert r.status_code == 200, r.text
    assert [x["supplier_id"] for x in r.json()["rounds"]][-1] == "mitra-b"
    baru = (await db.md_samples.find_one({"id": d["jalan"]}, {"_id": 0, "rounds": 1}))["rounds"][-1]
    assert (baru["supplier_id"], baru["supplier_name"], baru["round_no"]) == (d["sup2"], PEMASOK2, 2)
    uji = await klien.get(f"/api/rnd/samples/{d['jalan']}/required-tests?supplier_id=mitra-a", headers=h)
    assert uji.status_code == 200 and uji.json() == (await klien.get(
        f"/api/rnd/samples/{d['jalan']}/required-tests?supplier_id={d['sup']}", headers=d["h_admin"])).json()


async def test_versi_warna_per_pemasok_bernomor_sama_di_semua_daftar(klien, d):
    async def versi(url, ambil):
        r = await klien.get(url, headers=d["h_sales"])
        assert r.status_code == 200, r.text
        return {v["supplier_color_name"]: (v["supplier_id"], v["supplier_name"]) for v in ambil(r.json())}

    harap = {"Blue 77": ("mitra-1", "Pemasok 1"), "Navy 9": ("mitra-2", "Pemasok 2")}
    assert await versi(f"/api/color-library/{d['warna']}/links", lambda j: j["supplier_variants"]) == harap
    assert await versi("/api/color-library/supplier-variants", lambda j: [v for v in j if v["color_id"] == d["warna"]]) == harap
    # Di data barang, warna menurut pemasok tidak dikirim sama sekali (aturan G5-D).
    assert "supplier_colors" not in (await klien.get(f"/api/products/{d['produk']}", headers=d["h_sales"])).json()


async def test_riwayat_labdip_menyebut_huruf_yang_sama_dengan_rinciannya(klien, d):
    r = await klien.get("/api/rnd/labdip-history", params={"color_id": d["warna"]}, headers=d["h_sales"])
    assert r.status_code == 200, r.text
    riwayat = {(x["supplier_name"], x["round_no"]) for x in r.json()["items"] if x["sample_id"] == d["jalan"]}
    assert riwayat == {(x["supplier_name"], x["round_no"]) for x in (await _sample(klien, d, d["jalan"]))["rounds"]}
    assert {("Pemasok A", 1), ("Pemasok B", 1), ("Pemasok A", 2)} <= riwayat


async def test_kartu_warna_pelanggan_mengikuti_hak_pencetaknya(klien, d, db, monkeypatch):
    from services import cetak_pdf
    await db.color_library.update_one({"id": d["warna"]}, {"$set": {"exclusive_customer_id": d["cus"]["id"], "exclusive_customer_name": d["cus"]["name"]}})
    cetak = []

    async def _pdf(html):
        cetak.append(html)
        return b"%PDF-uji"
    monkeypatch.setattr(cetak_pdf, "buat", _pdf)
    for siapa in ("sales", "gudang"):
        r = await klien.get(f"/api/color-library/customer-colors/{d['cus']['id']}/card", headers=d[f"h_{siapa}"])
        assert r.status_code == 200, r.text
    await db.color_library.update_one({"id": d["warna"]}, {"$unset": {"exclusive_customer_id": "", "exclusive_customer_name": ""}})
    assert "Pemasok 1</b>: Blue 77" in cetak[0] and not penanda(cetak[0], PEMASOK, PEMASOK2)
    assert f"{PEMASOK}</b>: Blue 77" in cetak[1]


async def test_cari_nama_pemasok_hanya_untuk_yang_boleh_melihatnya(klien, d):
    async def cari(siapa, q):
        r = await klien.get("/api/rnd/samples", params={"q": q}, headers=d[f"h_{siapa}"])
        assert r.status_code == 200, r.text
        return r.json()["count"]

    assert await cari("sales", PEMASOK2) == 0 and await cari("gudang", PEMASOK2) > 0 and await cari("sales", "Sample penanda") > 0


# ─── Penyaringnya satu, di mana pun sample itu diletakkan ───────────────────
def test_penyaring_mengenali_sample_di_kedalaman_mana_pun():
    from services.penyaji_sample import Hak, saring_jawaban
    s = {"id": "smp1", "sample_types": ["labdip"], "participants": [{"supplier_id": "s1", "supplier_name": "Tenunan Jaya"}],
         "rounds": [{"round_no": 1, "supplier_id": "s1", "supplier_name": "Tenunan Jaya", "cost": 5, "over_limit_reason": "rahasia"}],
         "decision": {"decided_by": "MD", "supplier_id": "s1", "supplier_name": "Tenunan Jaya", "price": 7, "note": "rahasia"}}
    isi = {"a": [{"b": {"apa_pun": s}}], "customer_name": "Tenunan Jaya"}
    out = saring_jawaban(isi, Hak())
    dalam = out["a"][0]["b"]["apa_pun"]
    assert dalam["rounds"] == [{"round_no": 1, "supplier_id": "mitra-a", "supplier_name": "Pemasok A"}]
    assert dalam["decision"] == {"decided_by": "MD", "supplier_id": "mitra-a", "supplier_name": "Pemasok A"}
    assert out["customer_name"] == "Tenunan Jaya"          # nama pelanggan yang kebetulan sama bukan urusan sample
    assert saring_jawaban(isi, Hak(True, True, True)) == isi and s["decision"]["price"] == 7   # aslinya tidak berubah


def test_rute_tidak_menyaring_sendiri():
    """Penyaringan per rute mudah terlupa di rute berikutnya; satu-satunya pemanggilnya `redaksi_respons`."""
    akar = pathlib.Path(__file__).resolve().parents[1]
    pemanggil = {p.name for m in ("routers", "services") for p in (akar / m).glob("*.py")
                 if re.search(r"penyaji(_sample)?\.(saring|sajikan)|import .*\b(saring_jawaban|sajikan)\b", p.read_text())}
    assert pemanggil == {"redaksi_respons.py"}


async def test_unduhan_daftar_sample_tanpa_catatan_dalam(klien, d):
    async def kumpulan(siapa):
        r = await klien.get("/api/export-center/datasets", headers=d[f"h_{siapa}"])
        assert r.status_code == 200, r.text
        return {x["id"]: [c["key"] for c in x["columns"]] for x in r.json()["datasets"]}

    assert "md_samples" not in await kumpulan("gudang")
    for siapa in ("sales", "sales2"):
        isi = {"dataset": "md_samples", "columns": (await kumpulan(siapa))["md_samples"]}
        r = await klien.post("/api/export-center/preview", headers=d[f"h_{siapa}"], json=isi)
        assert r.status_code == 200 and len(r.json()["rows"]) >= 4 and not penanda(r.text, PEMASOK, PEMASOK2), r.text


async def test_riwayat_menampilkan_sebab_umum_tanpa_catatan_bebasnya(klien, d):
    async def riwayat(sid, h):
        r = await klien.get(f"/api/rnd/samples/{sid}", headers=h)
        assert r.status_code == 200, r.text
        return next(t for t in r.json()["timeline"] if t["event"] == "perkiraan")

    assert (await riwayat(d["jalan"], d["h_sales"]))["note"].endswith(" — Bahan sample belum siap")
    assert (await riwayat(d["lama1"], d["h_sales"]))["note"] == "9 Januari 2027 (sebelumnya 5 Januari 2027)"
    assert (await riwayat(d["lama2"], d["h_sales"]))["note"] == "9 Januari 2027 — Bahan sample belum siap"
    dalam = await riwayat(d["jalan"], d["h_md"])
    assert CATATAN not in dalam["note"] and CATATAN in dalam["catatan_internal"]
    assert CATATAN in (await riwayat(d["lama1"], d["h_md"]))["note"]


async def test_penilai_tetap_membaca_catatan_dan_harga(klien, d):
    r = (await klien.get(f"/api/rnd/samples/{d['diputus']}", headers=d["h_md"])).json()
    assert r["decision"]["price"] == 913713 and CATATAN in r["decision"]["note"] and r["cost_total"] > 0
    baris = next(x for x in (await klien.get("/api/rnd/samples", headers=d["h_md"])).json()["items"] if x["id"] == d["jalan"])
    assert CATATAN in baris["perkiraan_alasan"] and baris["rounds"][0]["cost"] == 913713


async def test_hak_baca_mengikuti_izin_bukan_nama_peran(klien, d, akun, sesi, peran_tanpa_acuan):
    lihat = await sesi(await akun(await peran_tanpa_acuan({"rnd": ["view"]})))
    nilai = await sesi(await akun(await peran_tanpa_acuan({"rnd": ["view", "assess"]})))
    biaya = await sesi(await akun(await peran_tanpa_acuan({"rnd": ["view"], "od_pricing": ["view_cost"], "nominal": ["harga_pokok"]})))
    isi = {}
    for nama, h in (("lihat", lihat), ("nilai", nilai), ("biaya", biaya)):
        r = await klien.get(f"/api/rnd/samples/{d['diputus']}", headers=h)
        assert r.status_code == 200, r.text
        isi[nama] = r.json()
    assert "note" not in isi["lihat"]["decision"] and "price" not in isi["lihat"]["decision"] and "cost_total" not in isi["lihat"]
    assert CATATAN in isi["nilai"]["decision"]["note"] and "price" not in isi["nilai"]["decision"]
    assert "note" not in isi["biaya"]["decision"] and isi["biaya"]["decision"]["price"] == 913713
