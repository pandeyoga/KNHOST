"""G2-D putaran 3 — impor tidak menimpa yang tidak disebut berkasnya (`services/impor_master.py`).

Kaidah semua impor ke data yang sudah ada: kolom yang tidak ada ATAU kosong = tidak diubah; nilai bawaan hanya untuk data
baru; angka 0 yang diketik tetap ditulis; pratinjau menyebut lama → baru; ekspor → impor balik tanpa ubahan = tidak ada yang
berubah."""
from __future__ import annotations

import csv
import io
import typing

import openpyxl
import pytest

import dependencies
from core_utils import now_iso
from pembantu_plg import pelanggan

pytestmark = pytest.mark.anyio
KSC = "ent_ksc"
DASAR = {"category": "Kain Katun", "variant": "Premium", "color": "Biru Laut", "motif": "Kotak", "grade": "B", "supplier": "PT Tenun Impor", "base_unit": "yard",
         "price": 60_000.0, "harga_pokok": 41_000.0, "gramasi": 180.0, "lebar": 1.5, "stage": "finished", "fabric_type": "woven", "yarn_count": "", "yarn_count_system": "",
         "image": "/foto/imp.jpg", "status": "active", "uom_conversions": [{"unit": "roll", "factor": 50}], "batch_lot_rolls": [{"lot": "L1", "rolls": 2}],
         "lifecycle": "produksi", "description": "lama", "reorder_point": 100}
KOLOM = ("name", "category", "variant", "color", "motif", "grade", "supplier", "base_unit", "price", "image", "stage", "fabric_type", "yarn_count", "yarn_count_system",
         "gramasi", "lebar", "status")


async def _produk(db, kode: str, **isi) -> dict:
    """Satu artikel berkode lama + satu SKU-nya."""
    t = {"created_at": "2026-12-01T00:00:00+00:00", "updated_at": "2026-12-01T00:00:00+00:00"}
    p = {**DASAR, "id": f"prod_{kode.lower()}", "sku": kode, "name": f"Kain {kode}", "template_id": f"ptpl_{kode.lower()}", **isi}
    p.setdefault("variant_attrs", {"color": p["color"], "grade": p["grade"]})
    await db.product_templates.insert_one({"id": p["template_id"], "name": f"Artikel {kode}", "sku_prefix": f"A{kode}", "axes": [], "status": "active",
                                           "base_unit": p["base_unit"], "fabric_type": p["fabric_type"], "stage": p["stage"], **t})
    await db.products.insert_one({**p, **t})
    return await db.products.find_one({"id": p["id"]}, {"_id": 0})


def _csv(baris: typing.List[dict]) -> bytes:
    out = io.StringIO()
    w = csv.DictWriter(out, fieldnames=list(baris[0]))
    w.writeheader()
    w.writerows(baris)
    return out.getvalue().encode()


def _xlsx(baris: typing.List[dict]) -> bytes:
    wb = openpyxl.Workbook()
    wb.active.append(list(baris[0]))
    for b in baris:
        wb.active.append(list(b.values()))
    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()


async def _impor(klien, hdr, isi, *, jenis="products", coba=False, nama="b.csv") -> dict:
    isi = isi if isinstance(isi, bytes) else _csv(isi)
    r = await klien.post(f"/api/master-data/import-{jenis}", headers=hdr, params={"dry_run": coba}, files={"file": (nama, isi, "text/csv")})
    assert r.status_code == 200, r.text
    return r.json()


async def _semua(db, koleksi: str) -> dict:
    return {str(d.get("id") or d["_id"]): {k: v for k, v in d.items() if k != "_id"} async for d in db[koleksi].find({})}


@pytest.fixture
def gudang_berizin(monkeypatch):
    """Peran gudang memegang semua izin; harga tetap tertutup karena sifat perannya."""
    from services import field_visibility as fv
    asli = dependencies.permission_matrix

    async def matriks():
        m = dict(await asli())
        semua: typing.Dict[str, typing.List[str]] = {}
        for izin in m.values():
            for sumber, aksi in izin.items():
                semua[sumber] = sorted({*semua.get(sumber, []), *aksi} - {"*"})
        m["warehouse"] = semua
        return m
    monkeypatch.setattr(dependencies, "permission_matrix", matriks)
    fv.invalidate()
    yield
    fv.invalidate()


# ─── Produk ──────────────────────────────────────────────────────────────────────────────────────────────────────────
@pytest.mark.parametrize("cara", ["kolom tidak ada", "kolom kosong"])
async def test_produk_yang_ada_kolom_kosong_tidak_diubah(klien, kepala_admin, db, cara):
    kode = "IMPK-" + ("1" if "tidak ada" in cara else "2")
    lama = await _produk(db, kode)
    baris = {"sku": kode, **({} if "tidak ada" in cara else {k: "" for k in KOLOM})}
    coba = await _impor(klien, kepala_admin, [baris], coba=True)
    hasil = await _impor(klien, kepala_admin, [baris])
    assert await db.products.find_one({"id": lama["id"]}, {"_id": 0}) == lama, "tidak satu pun isian berubah, termasuk waktu ubahnya"
    for h in (coba, hasil):
        assert (h["created"], h["tidak_berubah"], h["harga_berubah"], h["perubahan"], h["errors"]) == (0, 1, 0, [], [])


HARGA_DILEWATI = "diganti lewat Harga per PT, satu PT atau semua PT"   # A13 (28 Des 2026): impor barang hanya mengisi harga barang baru


async def test_hanya_kolom_berisi_yang_ditulis_dan_pratinjau_menyebutnya(klien, kepala_admin, db):
    lama = await _produk(db, "IMPH-1")
    diam = await _produk(db, "IMPH-2")
    baris = [{"sku": "IMPH-1", "name": "", "price": "65.500", "motif": "Garis", "color": "Biru Laut"}, {"sku": "IMPH-2", "name": "", "price": "60000", "motif": "", "color": ""}]
    coba = await _impor(klien, kepala_admin, baris, coba=True)
    assert await db.products.find_one({"id": lama["id"]}, {"_id": 0}) == lama, "pratinjau tidak menulis"
    assert coba["perubahan"] == [{"baris": 2, "kode": "IMPH-1", "nama": "Kain IMPH-1", "ubah": [
        {"kolom": "motif", "label": "Motif", "lama": "Kotak", "baru": "Garis"}]}]
    assert (coba["harga_berubah"], coba["tidak_berubah"], coba["berubah"]) == (0, 1, 1)
    assert coba["diabaikan"] == [{"baris": 2, "kode": "IMPH-1", "kolom": "Harga jual", "alasan": HARGA_DILEWATI}], "disebut, bukan dilewati diam-diam"
    hasil = await _impor(klien, kepala_admin, baris)
    assert hasil["perubahan"] == coba["perubahan"] and hasil["harga_berubah"] == 0
    baru = await db.products.find_one({"id": lama["id"]}, {"_id": 0})
    assert {k for k in {*baru, *lama} if baru.get(k) != lama.get(k)} - {"updated_at", "needs_review", "needs_review_reasons", "variant_key", "variant_label", "variant_options",
                                                                         "catalog_version", "template_name"} == {"motif"}
    assert await db.products.find_one({"id": diam["id"]}, {"_id": 0}) == diam


@pytest.mark.parametrize("bentuk", ["csv", "xlsx"])
async def test_harga_barang_yang_ada_tidak_diganti_impor_barang(klien, kepala_admin, db, bentuk):
    lama = await _produk(db, f"IMPN-{bentuk}".upper())
    baris = [{"sku": lama["sku"], "price": 0}]
    hasil = await _impor(klien, kepala_admin, _csv(baris) if bentuk == "csv" else _xlsx(baris), nama=f"b.{bentuk}")
    assert (await db.products.find_one({"id": lama["id"]}))["price"] == 60_000 and hasil["harga_berubah"] == 0, hasil
    assert [d["kolom"] for d in hasil["diabaikan"]] == ["Harga jual"], hasil


async def test_harga_satu_cara_baca(klien, kepala_admin, db):
    """Harga barang baru; harga barang yang sudah ada dibaca pintu Harga per PT (`test_GB_G2-D_tanggal_harga.py`)."""
    from routers.admin import _validate_and_enrich_product
    await _produk(db, "IMPU-1")
    for tulis, jadi in (("126.540", 126_540), ("Rp 1.265.400", 1_265_400), ("126540.00", 126_540), ("126.540,50", 126_540.5), ("60000.125", 60_000.125), (126.125, 126.125)):
        prod, galat = _validate_and_enrich_product({"sku": "", "name": "Baru", "price": tulis}, 0)
        assert not galat and prod["price"] == jadi, (tulis, galat)
    for salah in ("abc", "-5", "inf", "nan"):
        assert "Harga" in (await _impor(klien, kepala_admin, [{"sku": "IMPU-1", "price": salah}]))["errors"][0]


async def test_status_tidak_berubah_lewat_impor(klien, kepala_admin, db):
    lama = await _produk(db, "IMPS-1", status="archived")
    hasil = await _impor(klien, kepala_admin, [{"sku": "IMPS-1", "price": "61000", "status": "active"}])
    baru = await db.products.find_one({"id": lama["id"]})
    assert (baru["status"], baru["price"]) == ("archived", 60_000)
    assert hasil["diabaikan"] == [{"baris": 2, "kode": "IMPS-1", "kolom": "Status", "alasan": "tidak bisa diganti lewat impor"},
                                  {"baris": 2, "kode": "IMPS-1", "kolom": "Harga jual", "alasan": HARGA_DILEWATI}]


async def test_pratinjau_menolak_yang_sama_dengan_impor(klien, kepala_admin, db):
    await _produk(db, "IMPT-1", spec_id="spec_x")
    await _produk(db, "IMPT-2")
    baris = [{"sku": "IMPT-1", "price": "1", "base_unit": ""}, {"sku": "IMPT-2", "price": "", "base_unit": "kg"}, {"sku": "TIDAK-ADA", "price": "2", "base_unit": ""},
             {"sku": "IMPT-2", "price": "x", "base_unit": ""}]
    coba, hasil = await _impor(klien, kepala_admin, baris, coba=True), await _impor(klien, kepala_admin, baris)
    assert coba["errors"] == hasil["errors"] and len(hasil["errors"]) == 3, (coba["errors"], hasil["errors"])
    assert coba["berubah"] == hasil["berubah"] == 0


async def test_produk_baru_tetap_mendapat_nilai_bawaan():
    from routers.admin import _validate_and_enrich_product
    prod, galat = _validate_and_enrich_product({"sku": "", "name": "Baru", "price": None}, 0)
    assert not galat and (prod["category"], prod["color"], prod["grade"], prod["base_unit"], prod["status"], prod["price"]) == ("Kain", "Natural", "A", "meter", "active", 0)
    assert "Nama" in _validate_and_enrich_product({"sku": "", "name": ""}, 0)[1]


async def test_yang_tidak_melihat_harga_tidak_bisa_mengimpornya(klien, db, akun, sesi, gudang_berizin):
    hdr = await sesi(await akun("warehouse"))
    lama = await _produk(db, "IMPG-1")
    for isi in ("", "••••", "Rp ••••"):
        hasil = await _impor(klien, hdr, [{"sku": "IMPG-1", "price": isi, "motif": ""}])
        assert not hasil["errors"] and hasil["tidak_berubah"] == 1, hasil
    for coba in (True, False):
        hasil = await _impor(klien, hdr, [{"sku": "IMPG-1", "price": "1", "motif": "Garis"}], coba=coba)
        assert "tidak tampil untuk akun Anda" in hasil["errors"][0] and "60" not in hasil["errors"][0]
    assert await db.products.find_one({"id": lama["id"]}, {"_id": 0}) == lama
    await _impor(klien, hdr, [{"sku": "IMPG-1", "price": "", "motif": "Garis"}])
    baru = await db.products.find_one({"id": lama["id"]})
    assert (baru["motif"], baru["price"], baru["grade"]) == ("Garis", 60_000, "B")


# ─── Ekspor → impor balik tanpa ubahan ───────────────────────────────────────────────────────────────────────────────
@pytest.mark.parametrize("siapa", ["admin", "gudang"])
@pytest.mark.parametrize("ekspor", ["export-products", "export-yarn"])
async def test_ekspor_produk_diimpor_balik_tidak_mengubah_apa_pun(klien, db, akun, sesi, kepala_admin, gudang_berizin, ekspor, siapa):
    akhir = f"{ekspor[7:8]}{siapa[0]}".upper()
    await _produk(db, f"IMPB-{akhir}1", name="+Kain =2 warna", price=13_680.125)
    await _produk(db, f"IMPB-{akhir}2", status="archived", grade="C", price=None, motif=None)
    await _produk(db, f"IMPB-{akhir}3", stage="yarn", fabric_type="", yarn_count="30s", yarn_count_system="Ne", base_unit="kg", category="Benang")
    lama = await _semua(db, "products")
    hdr = kepala_admin if siapa == "admin" else await sesi(await akun("warehouse"))
    r = await klien.get(f"/api/master-data/{ekspor}", headers=hdr)
    assert r.status_code == 200 and f"IMPB-{akhir}3" in r.text, r.text[:300]
    hasil = await _impor(klien, hdr, r.content)
    assert await _semua(db, "products") == lama
    assert hasil["errors"] == [] and hasil["berubah"] == 0 and hasil["tidak_berubah"] == hasil["total"] > 0, hasil


async def test_pelanggan(klien, db, kepala_admin, akun):
    s1 = await akun("sales", entitas=(KSC,))
    a = await pelanggan(db, nama="Toko Impor Balik", sales_id=s1["id"], phone="+62 815-1100-0077", email="a@b.id", npwp="", code="CUST-90777")
    await pelanggan(db, nama="=Toko Kedua", sales_id=s1["id"], phone="6281511000078", code="CUST-90778")
    lama = await _semua(db, "customers")
    r = await klien.get("/api/master-data/export-customers", headers=kepala_admin)
    hasil = await _impor(klien, kepala_admin, r.content, jenis="customers")
    assert await _semua(db, "customers") == lama
    assert hasil["errors"] == [] and hasil["berubah"] == 0 and hasil["tidak_berubah"] == hasil["total"], hasil
    await pelanggan(db, nama="Toko PT Lain", sales_id=s1["id"], phone="6281511000079", code="CUST-90779", ent="ent_kanda")
    h = await _impor(klien, kepala_admin, [{"code": "CUST-90779", "name": "Toko PT Lain", "email": "x@b.id"}], jenis="customers")
    assert len(h["errors"]) == 1 and "PT lain" in h["errors"][0] and (await db.customers.find_one({"code": "CUST-90779"})).get("email") != "x@b.id", h
    baris = [{"code": "CUST-90777", "name": "Toko Impor Balik", "email": "baru@b.id", "phone": "", "city": "Surabaya"}]
    coba = await _impor(klien, kepala_admin, baris, jenis="customers", coba=True)
    assert coba["perubahan"] == [{"baris": 2, "kode": "CUST-90777", "nama": "Toko Impor Balik", "ubah": [{"kolom": "email", "label": "Email", "lama": "a@b.id", "baru": "baru@b.id"}]}]
    assert [x["kolom"] for x in coba["diabaikan"]] == ["Kota"]
    await _impor(klien, kepala_admin, baris, jenis="customers")
    baru = await db.customers.find_one({"id": a["id"]})
    assert baru["email"] == "baru@b.id" and baru["phone"] and baru["pic_name"] == a["pic_name"]


async def test_gudang(klien, db, kepala_admin):
    await db.warehouses.insert_one({"id": "wh_imp", "code": "IMP-W", "name": "Gudang Impor", "city": "Bekasi", "active": False, "zones": [], "created_at": now_iso()})
    lama = await _semua(db, "warehouses")
    r = await klien.get("/api/master-data/export-warehouses", headers=kepala_admin)
    hasil = await _impor(klien, kepala_admin, r.content, jenis="warehouses")
    assert await _semua(db, "warehouses") == lama and hasil["berubah"] == 0 and hasil["tidak_berubah"] == hasil["total"] and not hasil["errors"], hasil
    for baris in ({"code": "IMP-W", "name": "Gudang Impor"}, {"code": "IMP-W", "name": "", "city": ""}):
        assert (await _impor(klien, kepala_admin, [baris], jenis="warehouses"))["tidak_berubah"] == 1
    assert (await db.warehouses.find_one({"id": "wh_imp"}))["city"] == "Bekasi"
    baris = [{"code": "IMP-W", "name": "Gudang Impor Dua", "city": ""}, {"code": "IMP-X", "name": "", "city": "Solo"}]
    coba = await _impor(klien, kepala_admin, baris, jenis="warehouses", coba=True)
    assert coba["perubahan"][0]["ubah"] == [{"kolom": "name", "label": "Nama", "lama": "Gudang Impor", "baru": "Gudang Impor Dua"}] and len(coba["errors"]) == 1
    await _impor(klien, kepala_admin, baris, jenis="warehouses")
    assert (await db.warehouses.find_one({"id": "wh_imp"}))["name"] == "Gudang Impor Dua" and not await db.warehouses.find_one({"code": "IMP-X"})


async def test_barang_pemasok(klien, db, kepala_admin, akun, sesi, gudang_berizin):
    from services import supplier_item_service as sis
    p = await _produk(db, "IMPP-1")
    await db.suppliers.insert_one({"id": "sup_imp", "code": "SUP-90771", "name": "PT Impor", "entity_id": KSC, "status": "active"})
    await db.supplier_items.insert_one({"id": "si_imp", "supplier_id": "sup_imp", "supplier_name": "PT Impor", "entity_id": "", "supplier_sku": "TX-1", "supplier_item_name": "Katun TX",
                                        "supplier_color": "Navy", "supplier_color_code": "N1", "internal_color_code": "KN-N", "product_id": p["id"], "sku": p["sku"], "product_name": p["name"],
                                        "base_unit": "yard", "supplier_uom": "roll", "conv_factor": 50.0, "last_price": 68_000.0, "currency": "USD", "moq": 10.0, "lead_time_days": 7,
                                        "expected_grade": "A", "barcode": "899", "notes": "lama", "status": "active", "review_status": "ok", "usage_count": 3})
    lama = await _semua(db, "supplier_items")

    async def impor(hdr, teks, coba=False):
        r = await klien.post("/api/supplier-items/import", headers=hdr, json={"supplier_id": "sup_imp", "csv_text": teks, "dry_run": coba})
        assert r.status_code == 200, r.text
        return r.json()
    for teks in ("supplier_sku\nTX-1", "supplier_sku;sku;last_price;moq;conv_factor;notes\nTX-1;IMPP-1;;;;"):
        hasil = await impor(kepala_admin, teks)
        assert await _semua(db, "supplier_items") == lama and hasil["tidak_berubah"] == 1 and not hasil["errors"], hasil
    coba = await impor(kepala_admin, "supplier_sku,last_price,moq\nTX-1,70000,0", True)
    assert coba["harga_berubah"] == 1 and [(x["kolom"], x["lama"], x["baru"]) for x in coba["perubahan"][0]["ubah"]] == [("last_price", 68_000.0, 70_000.0), ("moq", 10.0, 0.0)]
    assert await _semua(db, "supplier_items") == lama
    hdr = await sesi(await akun("warehouse"))
    for coba_ in (True, False):
        hasil = await impor(hdr, "supplier_sku,last_price\nTX-1,1", coba_)
        assert hasil["invalid"] == 1 and "tidak tampil untuk akun Anda" in hasil["errors"][0]["error"]
    assert not (await impor(hdr, "supplier_sku,last_price,notes\nTX-1,,baru"))["errors"]
    baru = await db.supplier_items.find_one({"id": "si_imp"}, {"_id": 0})
    assert {k for k in baru if baru[k] != lama["si_imp"].get(k)} == {"notes", "updated_at", "updated_by"}
    contoh = sis.parse_csv_text(sis.csv_template())[0]
    assert contoh["conv_factor"] == "1.89" and contoh["last_price"] == "68000" and contoh["currency"] == "IDR", contoh


@pytest.mark.parametrize("untuk", ["pt", "pelanggan"])
async def test_harga_khusus(klien, db, kepala_admin, akun, untuk):
    p = await _produk(db, f"IMPQ-{untuk}".upper())
    koleksi, dasar = ("entity_prices", "pricelist") if untuk == "pt" else ("customer_prices", "customer-prices")
    cus = await pelanggan(db, nama="Toko Harga", sales_id=(await akun("sales", entitas=(KSC,)))["id"]) if untuk != "pt" else {"id": ""}
    pakai = {"customer_id": cus["id"]} if cus["id"] else {}
    await db[koleksi].insert_one({"id": f"hrg_{untuk}", "entity_id": KSC, "product_id": p["id"], "sku": p["sku"], "sell_price": 70_500.0, "valid_from": "2026-12-01T00:00:00+00:00",
                                  "valid_until": "2027-06-30T23:59:59+00:00", "status": "active", "is_listed": True, "note": "kontrak", "currency": "IDR", "created_at": now_iso(), **pakai})
    lama = await _semua(db, koleksi)
    r = await klien.get(f"/api/{dasar}/export", headers=kepala_admin, params={"entity_id": KSC, **pakai})
    assert r.status_code == 200 and p["sku"] in r.text, r.text[:200]

    async def impor(teks):
        r = await klien.post(f"/api/{dasar}/import", headers=kepala_admin, json={"entity_id": KSC, "csv_text": teks, **pakai})
        assert r.status_code == 200, r.text
        return r.json()
    hasil = await impor(r.content.decode("utf-8-sig"))
    assert await _semua(db, koleksi) == lama, "harga yang sama tidak membuat catatan baru dan tidak menutup yang berjalan"
    assert (hasil["applied"], hasil["tidak_berubah"], hasil["errors"]) == (0, 1, [])
    baris = f"{p['sku']};71000" if untuk == "pt" else f"{p['sku']};;71000"
    hasil = await impor(baris)
    baru = [d for k, d in (await _semua(db, koleksi)).items() if k not in lama]
    assert hasil["applied"] == 1 and [(d["sell_price"], d["valid_until"][:10]) for d in baru] == [(71_000, "2027-06-30")], "batas akhir yang kosong di berkas = tidak diubah"
    assert hasil["perubahan"][0]["ubah"][0] == {"kolom": "sell_price", "label": "Harga jual", "lama": 70_500.0, "baru": 71_000.0}


async def test_absensi_catatan_mesin_sebagian_tidak_menghapus_jam_pulang(klien, db, kepala_admin):
    await db.hr_employees.insert_one({"id": "emp_imp", "name": "Andi", "entity_id": KSC, "status": "active", "device_user_id": "771", "code": "K771"})

    async def impor(*jam):
        teks = "user_id,timestamp\n" + "\n".join(f"771,2026-12-21 {j}:00" for j in jam)
        r = await klien.post("/api/hr/attendance/import", headers=kepala_admin, json={"csv_text": teks, "entity_id": KSC})
        assert r.status_code == 200 and r.json()["imported"] == 1, r.text
        return await db.hr_attendance.find_one({"employee_id": "emp_imp", "date": "2026-12-21"}, {"_id": 0})
    satu = await impor("08:00", "17:00")
    await db.hr_attendance.update_one({"id": satu["id"]}, {"$set": {"note": "izin keluar siang", "photo_url": "/f.jpg"}})
    for jam in (("08:00",), ("17:00",), ("08:00", "17:00")):
        dua = await impor(*jam)
        assert (dua["clock_in"], dua["clock_out"], dua["work_min"]) == (satu["clock_in"], satu["clock_out"], satu["work_min"]), jam
        assert (dua["note"], dua["photo_url"]) == ("izin keluar siang", "/f.jpg")


async def test_tarif_insentif_diunggah_balik_semuanya_sama(klien, db, kepala_admin):
    t = {"created_at": now_iso(), "status": "active"}
    await db.product_templates.insert_one({"id": "tpl_imp", "name": "Artikel Tarif", "category": "Batik", "sku_prefix": "TRF-IMP", **t})
    await db.products.insert_one({"id": "prd_imp_trf", "sku": "TRF-IMP-1", "name": "Varian Tarif", "category": "Batik", "template_id": "tpl_imp", "base_unit": "meter", **t})
    for isi in ({"template_id": "tpl_imp", "per_unit_amount": 1_234.5, "margin_cap_pct": 12.5}, {"product_id": "prd_imp_trf", "per_unit_amount": 900, "margin_cap_pct": None}):
        r = await klien.post("/api/incentive-rates", headers=kepala_admin, json={"entity_id": KSC, **isi})
        assert r.status_code == 200, r.text
    lama = await _semua(db, "incentive_rates")
    r = await klien.get("/api/incentive-rates/export", headers=kepala_admin, params={"entity_id": KSC})
    assert r.status_code == 200, r.text[:200]
    r = await klien.post("/api/incentive-rates/import/preview", headers=kepala_admin, data={"entity_id": KSC}, files={"file": ("tarif.xlsx", r.content)})
    assert r.status_code == 200, r.text
    baris = {b.get("product_id") or b.get("template_id"): b["status"] for b in r.json()["rows"]}
    assert baris["tpl_imp"] == baris["prd_imp_trf"] == "sama" and not set(baris.values()) & {"baru", "ubah", "galat"}, r.json()
    assert await _semua(db, "incentive_rates") == lama
