"""G5-D — berkas unduhan dan cetakan memuat kode dan nama barang seperti TERLIHAT pembacanya, sama dengan layarnya.
Penyamarannya satu pintu (`services/samar_berkas.py`), jadi unduhan baru ikut tanpa menambah apa pun."""
import csv
import inspect
import io

import pytest
from openpyxl import Workbook, load_workbook

from core_utils import now_iso
from pembantu_plg import pelanggan, pesanan
from tests_mem.pembantu_berkas import isi_teks

pytestmark = pytest.mark.anyio   # uji berparameter butuh tandanya sejak berkas dibaca
KSC = "ent_ksc"
SKU, NAMA = "KF-WV21000088-I-QWP-004-BS", "Kain Unduh Navy BS"
TAMPAK = "KF-WV21000088-•-•••-004-••"
RAHASIA = ("QWP", SKU, NAMA)
XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
NOV = "periode=bebas&dari=2026-11-01&sampai=2026-11-30"
IZIN = {"order": ["view"], "product": ["view"], "pricelist": ["view"], "customer": ["view"], "document": ["view", "print"],
        "sales_dashboard": ["view", "export"], "data_export": ["export", "view"], "marketing": ["view"], "color": ["view"]}


@pytest.fixture(scope="module")
async def isi(aplikasi, db, akun):
    s = await akun("sales")
    await db.products.insert_one({"id": "prod_g5dk", "sku": SKU, "name": NAMA, "grade": "BS", "base_unit": "yard", "status": "active", "price": 10,
                                  "category": "Woven", "variant_attrs": {"grade": "BS", "origin": "I"}, "created_at": now_iso()})
    t = await pelanggan(db, nama="Toko Unduh BS", sales_id=s["id"])
    so = await pesanan(db, t, total=500_000, created_at="2026-11-04", items=[
        {"product_id": "prod_g5dk", "sku": SKU, "product_name": NAMA, "line_code": "woven", "quantity": 5, "base_quantity": 5, "unit": "yard",
         "base_unit": "yard", "price": 100_000, "line_total": 500_000}])
    await db.generated_documents.insert_one({"id": "doc_g5dk", "document_type": "surat_jalan", "source_id": so["id"], "created_at": now_iso(),
                                             "html": f"<h1>Surat</h1><table><tr><td>{SKU}</td><td>{NAMA}</td><td>Toko Unduh BS</td></tr></table>"})
    from services import analytics_facts
    await analytics_facts.rebuild_facts()
    yield {"so": so, "toko": t}
    await db.products.delete_many({"id": "prod_g5dk"})
    await db.generated_documents.delete_many({"id": "doc_g5dk"})


@pytest.fixture(scope="module")
async def pembaca(isi, akun, sesi, peran_tanpa_acuan):
    """Peran buatan sendiri tanpa hak melihat mutu, asal, dan pemasok barang."""
    return {**await sesi(await akun(await peran_tanpa_acuan(IZIN))), "X-Entity-Id": KSC}


def _bocor(badan):
    teks = isi_teks(badan)
    return [k for k in RAHASIA if k in teks]


def _pengirim_berkas(app):
    """Rute baca yang fungsinya mengirim berkas, tanpa isian wajib di alamatnya."""
    for r in app.routes:
        if "GET" in (getattr(r, "methods", None) or ()) and r.path.startswith("/api/") and "{" not in r.path:
            sumber = inspect.getsource(r.endpoint)
            if any(k in sumber for k in ("Response(content=", "FileResponse(", "HTMLResponse(", "Response(isi", "kirim_berkas(")):
                yield r.path


async def test_semua_rute_pengirim_berkas_seperti_terlihat(isi, aplikasi, klien, pembaca):
    rute = sorted(set(_pengirim_berkas(aplikasi)))
    assert "/api/pricelist/export" in rute and "/api/penjualan/unduh" in rute and len(rute) >= 15
    salah, terbuka = [], []
    for jalur in rute:
        if jalur == "/api/penjualan/unduh":
            continue
        r = await klien.get(jalur, headers=pembaca, params={"entity_id": KSC})
        if r.status_code == 200 and "json" not in r.headers.get("content-type", ""):
            terbuka.append(jalur)
            salah += [(jalur, k) for k in _bocor(r.content)]
    assert "/api/pricelist/export" in terbuka and not salah, salah


async def test_unduhan_daftar_harga_kode_dan_nama_tersamar(isi, klien, pembaca, kepala_admin):
    r = await klien.get("/api/pricelist/export", headers=pembaca, params={"entity_id": KSC})
    baris = next(b for b in csv.reader(io.StringIO(r.content.decode("utf-8-sig")), delimiter=";") if b[0].startswith("KF-WV21000088"))
    assert baris[:3] == [TAMPAK, "Kain Unduh Navy", "10.00"]
    assert r.content.startswith(b"\xef\xbb\xbf") and int(r.headers["content-length"]) == len(r.content)
    utuh = await klien.get("/api/pricelist/export", headers={**kepala_admin, "X-Entity-Id": KSC}, params={"entity_id": KSC})
    assert SKU in utuh.text and NAMA in utuh.text   # yang boleh melihat kode utuh tidak berubah


@pytest.mark.parametrize("belah", ["barang", "pelanggan", "kategori", "sales"])
async def test_unduhan_dasbor_penjualan_seperti_terlihat(isi, klien, pembaca, belah):
    r = await klien.get(f"/api/penjualan/unduh?{NOV}&format=xlsx&belah={belah}", headers=pembaca)
    assert r.status_code == 200, r.text
    assert not _bocor(r.content)
    wb = load_workbook(io.BytesIO(r.content))   # tetap berkas Excel yang utuh
    if belah == "barang":
        semua = {str(c) for ws in wb for b in ws.iter_rows(values_only=True) for c in b if c is not None}
        assert any(TAMPAK in c for c in semua), semua


async def test_pdf_dibuat_dari_isi_yang_sudah_disamarkan(isi, klien, pembaca, kepala_admin, monkeypatch):
    from services import cetak_pdf
    dibuat = []
    monkeypatch.setattr(cetak_pdf, "_kerjakan", lambda html, _batas: (dibuat.append(html), b"%PDF-1.4 uji")[1])
    for h, harap in ((pembaca, False), (kepala_admin, True)):
        r = await klien.get(f"/api/penjualan/unduh?{NOV}&format=pdf&belah=barang", headers={**h, "X-Entity-Id": KSC})
        assert r.status_code == 200 and r.content.startswith(b"%PDF"), r.text
        assert bool(_bocor(dibuat.pop())) is harap


async def test_dokumen_tersimpan_cara_lama_tidak_terbuka_lagi(isi, klien, pembaca, kepala_admin):
    """PP-02 — cetakan tersimpan mesin lama tidak punya tombol; alamatnya ditutup dan isinya tidak ikut terkirim."""
    for h in (pembaca, kepala_admin):
        r = await klien.get("/api/documents/doc_g5dk/print", headers=h)
        assert r.status_code == 410 and "Pusat Dokumen" in r.json()["detail"], r.text
        assert SKU not in r.text and not _bocor(r.text)


async def test_pintu_berkas_menjaga_bentuk_berkasnya(isi):
    from services import samar_berkas as sb
    sembunyi = {"grade", "lot", "origin", "supplier"}
    teks = f'\ufeffNo;Kode;Barang;Mutu;Catatan\r\n1;{SKU};{NAMA};BS;"dua; {SKU}\r\nbaris"\r\n2;P-1;Kain Lain BS;B;=A1\r\n'
    keluar = (await sb.samarkan(teks.encode(), "text/csv; charset=utf-8", sembunyi)).decode()
    assert keluar == f'\ufeffNo;Kode;Barang;Mutu;Catatan\r\n1;{TAMPAK};Kain Unduh Navy;••;"dua; {TAMPAK}\r\nbaris"\r\n2;P-1;Kain Lain BS;••;=A1\r\n'
    wb = Workbook()
    wb.active.append(["Kode", "Barang & isi", "Grade", "Jumlah"])
    wb.active.append([SKU, NAMA, "BS", 12.5])
    wb.active["F1"] = f"Catatan <{SKU}>"
    wb.active["A1"].hyperlink = "https://contoh.invalid/a"
    b = io.BytesIO()
    wb.save(b)
    hasil = load_workbook(io.BytesIO(await sb.samarkan(b.getvalue(), XLSX, sembunyi))).active
    assert [c.value for c in hasil[2]][:4] == [TAMPAK, "Kain Unduh Navy", "••", 12.5]
    assert hasil["F1"].value == f"Catatan <{TAMPAK}>" and hasil["B1"].value == "Barang & isi"
    assert await sb.samarkan(b.getvalue(), XLSX, set()) == b.getvalue()


async def test_penyamaran_gagal_berkasnya_ditahan(isi, klien, pembaca, monkeypatch):
    from services import samar_berkas as sb

    async def rusak(*_a, **_k):
        raise RuntimeError("uji")
    monkeypatch.setattr(sb, "samarkan", rusak)
    r = await klien.get("/api/pricelist/export", headers=pembaca, params={"entity_id": KSC})
    assert r.status_code == 500 and SKU not in r.text and "disamarkan" in r.json()["detail"]
