"""G2-D putaran 4 — tanggal dan rupiah di berkas harga dibaca satu cara (`services/baca_tanggal.py`, `services/csv_money.py`).

Berkas yang disimpan ulang dari Excel menulis tanggal `17/12/2026`: dulu disimpan apa adanya, jadi harga barunya tidak pernah
menang atau tidak pernah berakhir padahal layar menulis "diterapkan". Sekarang dibaca, atau ditolak dengan nomor barisnya."""
from __future__ import annotations

import csv
import io
import sys
from datetime import date, timedelta
from pathlib import Path

import pytest

from core_utils import now_iso
from pembantu_plg import pelanggan
from services import customer_price_service as cps, price_approval_service as pas, pricelist_service as pls
from services.book_date import hari_ini

pytestmark = pytest.mark.anyio
KSC = "ent_ksc"
AKAR = Path(__file__).resolve().parents[2]
NGAWUR = ["ngawur", "31/04/2027", "12/31/2027", "2027-02-30", "2027-13-01", "17/12", "2027-01-05ngawur", "2027-01-05T99:00:00+00:00", "45000"]


def _tgl(geser: int = 0) -> date:
    return hari_ini() + timedelta(days=geser)


def _excel(d: date) -> str:
    return d.strftime("%d/%m/%Y")


@pytest.fixture(params=["pt", "pelanggan"])
def jalur(request):
    return request.param


@pytest.fixture
async def harga(klien, db, kepala_admin, akun, jalur):
    """Pembantu satu jalur harga: harga PT (`pricelist`) atau harga pelanggan (`customer-prices`)."""
    kode = f"TGL-{jalur}-{len(await db.products.find({}).to_list(None))}".upper()
    p = {"id": f"prd_{kode.lower()}", "sku": kode, "name": f"Kain {kode}", "price": 60_000.0, "harga_pokok": 10_000.0, "base_unit": "meter", "status": "active",
         "created_at": now_iso()}
    await db.products.insert_one(dict(p))
    pt = jalur == "pt"
    cus = {} if pt else {"customer_id": (await pelanggan(db, nama=f"Toko {kode}", sales_id=(await akun("sales", entitas=(KSC,)))["id"]))["id"]}

    class Harga:
        koleksi, dasar, produk, pakai = ("entity_prices" if pt else "customer_prices"), ("pricelist" if pt else "customer-prices"), p, cus
        kolom = 3 if pt else 2     # letak harga di berkas ekspor; dua kolom sesudahnya = berlaku dari dan sampai

        async def buat(self, harga_jual=70_500.0, **isi):
            return await klien.post(f"/api/{self.dasar}", headers=kepala_admin, json={"product_id": p["id"], "sell_price": harga_jual, "entity_id": KSC, **cus, **isi})

        async def ekspor(self):
            r = await klien.get(f"/api/{self.dasar}/export", headers=kepala_admin, params={"entity_id": KSC, **cus})
            return list(csv.reader(io.StringIO(r.content.decode("utf-8-sig")), delimiter=";"))

        async def impor(self, baris, **isi):
            out = io.StringIO()
            csv.writer(out, delimiter=";").writerows(baris)
            return await klien.post(f"/api/{self.dasar}/import", headers=kepala_admin, json={"entity_id": KSC, "csv_text": out.getvalue(), **cus, **isi})

        def baris(self, harga_jual="71000", dari="", sampai=""):
            b = [kode, p["name"], *([""] * (self.kolom - 2)), harga_jual, dari, sampai, ""]
            return [["sku", "nama", *(["x"] * (len(b) - 2))], b]

        async def catatan(self):
            return await db[self.koleksi].find({"product_id": p["id"]}, {"_id": 0}).to_list(None)

        async def berlaku(self):
            r = await (pls.resolve_sell_price(KSC, p["id"], p) if pt else cps.resolve_one(KSC, cus["customer_id"], p["id"], p))
            return r["price"]
    return Harga()


# ─── Tanggal bergaya Excel ───────────────────────────────────────────────────────────────────────────────────────────
async def test_disimpan_ulang_dari_excel_tidak_mengubah_apa_pun(harga):
    r = await harga.buat(valid_from=_tgl(-9).isoformat(), valid_until=_tgl(200).isoformat())
    assert r.status_code == 200, r.text
    lama, berkas = await harga.catatan(), await harga.ekspor()
    for b in berkas[1:]:
        for i in (harga.kolom + 1, harga.kolom + 2):
            b[i] = _excel(date.fromisoformat(b[i])) if b[i] else ""
    assert any(_excel(_tgl(200)) in b for b in berkas), berkas
    h = (await harga.impor(berkas)).json()
    assert (h["applied"], h["errors"]) == (0, []) and h["tidak_berubah"] >= 1 and await harga.catatan() == lama, h


@pytest.mark.parametrize("dari", ["tanggal", "sekarang"])
async def test_harga_yang_dinaikkan_langsung_berlaku(harga, dari):
    """`sekarang` = harga lama dibuat dari layar tanpa tanggal mulai, jadi tersimpan berikut jamnya."""
    r = await harga.buat(**({"valid_from": _tgl(-9).isoformat()} if dari == "tanggal" else {}))
    assert r.status_code == 200, r.text
    berkas = await harga.ekspor()
    b = next(b for b in berkas if b[0] == harga.produk["sku"])
    b[harga.kolom], b[harga.kolom + 1] = "71000", _excel(date.fromisoformat(b[harga.kolom + 1]))
    h = (await harga.impor(berkas)).json()
    assert h["applied"] == 1 and await harga.berlaku() == 71_000.0, (h, await harga.catatan())
    assert [u["kolom"] for u in h["perubahan"][0]["ubah"]] == ["sell_price"], "tanggal yang sama tidak disebut berubah"


async def test_tanggal_excel_disimpan_terbaca(harga):
    h = (await harga.impor(harga.baris(dari=_excel(_tgl(0)), sampai=_excel(_tgl(30))))).json()
    (c,) = await harga.catatan()
    assert h["applied"] == 1 and (c["valid_from"], c["valid_until"]) == (f"{_tgl(0)}T00:00:00+00:00", f"{_tgl(30)}T23:59:59+00:00"), (h, c)
    assert await harga.berlaku() == 71_000.0
    besok = (_tgl(31)).isoformat() + "T01:00:00+00:00"
    assert pls.effective_status(c, besok) == "expired", "promo berakhir pada tanggalnya"


@pytest.mark.parametrize("kolom", ["dari", "sampai"])
async def test_tanggal_tidak_terbaca_ditolak_dengan_nomor_barisnya(harga, kolom):
    for isi in NGAWUR:
        r = await harga.impor(harga.baris(**{kolom: isi}))
        pesan = " ".join(r.json().get("errors") or [str(r.json().get("detail"))])
        assert "Baris 2" in pesan and isi in pesan and "tidak terbaca" in pesan, (isi, r.text)
        assert await harga.catatan() == [], isi


async def test_formulir_menolak_tanggal_tidak_terbaca(harga):
    for isi in NGAWUR:
        for kolom in ("valid_from", "valid_until"):
            r = await harga.buat(**{kolom: isi})
            assert r.status_code == 400 and isi in r.json()["detail"], (kolom, isi, r.text)
    assert await harga.catatan() == []
    r = await harga.buat(valid_until=_tgl(5).isoformat())
    assert r.status_code == 200, r.text
    ada = await harga.catatan()
    for isi in NGAWUR:
        # PP-02: mengubah harga = menetapkan harga baru di pintu yang sama; yang ditolak tidak boleh menutup harga yang berjalan.
        r = await harga.buat(valid_until=isi)
        assert r.status_code == 400 and isi in r.json()["detail"], (isi, r.text)
    assert await harga.catatan() == ada
    assert (await harga.buat(valid_until="")).json()["valid_until"] == "", "kosong tetap berarti tanpa batas"


async def test_catatan_lama_yang_terlanjur_salah_bisa_dibetulkan_lewat_impor(harga, db):
    await harga.buat(valid_until=_tgl(60).isoformat())
    (c,) = await harga.catatan()
    await db[harga.koleksi].update_one({"id": c["id"]}, {"$set": {"valid_from": _excel(_tgl(-3)), "valid_until": "ngawur"}})
    h = (await harga.impor(harga.baris("70500", dari=_excel(_tgl(-3)), sampai=_excel(_tgl(60))))).json()
    assert h["applied"] == 1 and await harga.berlaku() == 70_500.0, h
    baru = next(x for x in await harga.catatan() if x["id"] != c["id"])
    assert (baru["valid_from"][:10], baru["valid_until"][:10]) == (_tgl(-3).isoformat(), _tgl(60).isoformat())


async def test_pengajuan_harga_khusus(klien, db, kepala_admin, akun):
    """A14 (28 Des 2026): harga seterusnya satu toko diajukan di Harga per Pelanggan; pengajuan lama yang masih draf tetap bisa diubah."""
    await db.products.insert_one({"id": "prd_tglpa", "sku": "TGLPA", "name": "Kain", "price": 50_000.0, "base_unit": "meter", "status": "active"})
    cus = await pelanggan(db, nama="Toko Pengajuan", sales_id=(await akun("sales", entitas=(KSC,)))["id"])

    async def ajukan(sampai):
        return await klien.post("/api/customer-prices", headers=kepala_admin, json={
            "customer_id": cus["id"], "product_id": "prd_tglpa", "sell_price": 48_000, "entity_id": KSC, "valid_until": sampai})
    for isi in NGAWUR:
        r = await ajukan(isi)
        assert r.status_code == 400 and isi in r.json()["detail"], (isi, r.text)
    assert await db.customer_prices.count_documents({"product_id": "prd_tglpa"}) == 0
    r = await ajukan(_excel(_tgl(9)))
    assert r.status_code == 200 and r.json()["valid_until"] == f"{_tgl(9)}T23:59:59+00:00", r.text
    await db.price_approvals.insert_one({"id": "apv_tglpa", "customer_id": cus["id"], "product_id": "prd_tglpa", "entity_id": KSC, "requested_price": 48_000.0, "normal_price": 50_000.0,
                                         "status": "draft", "valid_until": r.json()["valid_until"], "attachments": [], "created_at": now_iso()})
    alamat = "/api/price-approvals/apv_tglpa"
    r = await klien.patch(alamat, headers=kepala_admin, json={"data": {"valid_until": "ngawur"}})
    assert r.status_code == 400 and "ngawur" in r.json()["detail"], r.text
    r = await klien.patch(alamat, headers=kepala_admin, json={"data": {"valid_until": None}})
    assert r.status_code == 200 and r.json()["valid_until"] == "", r.text


def test_stempel_waktu_lengkap_tetap_diterima():
    for v in ("2026-12-17T08:30:00+00:00", "2026-12-17T08:30:00.123456+00:00", "2026-12-17T08:30:00Z", "2026-12-17T15:30:00+07:00", now_iso()):
        assert pls._norm_dt(v) == pls._norm_dt(v, end_of_day=True) == pas.norm_until(v) == v
    for v in ("2026-12-17", "17/12/2026", "17-12-2026", "17 Des 2026", "20261217", "2026-12-17 00:00:00"):   # yang terakhir = sel tanggal Excel
        assert pls._norm_dt(v) == "2026-12-17T00:00:00+00:00", v
        assert pls._norm_dt(v, end_of_day=True) == pas.norm_until(v) == "2026-12-17T23:59:59+00:00", v
    assert pls._norm_dt("") == pls._norm_dt(None) == pas.norm_until("") == pas.norm_until(None) == ""


def test_satu_pembaca_tanggal():
    """Mutasi bank memakai pembaca yang sama; `dd/mm` tanpa tahun hanya sah di sana (tahunnya dari periode)."""
    from services import baca_tanggal, bank_statement_parser as bank
    assert bank.parse_date is baca_tanggal.parse_date and bank.strict_iso_date is baca_tanggal.strict_iso_date
    assert bank.parse_date("17/12", "auto", 2026) == "2026-12-17" and baca_tanggal.parse_date("17/12", wajib_tahun=True) == ""


async def test_absensi_jam_tanpa_detik_dari_excel(klien, db, kepala_admin):
    await db.hr_employees.insert_one({"id": "emp_tgl", "name": "Budi", "entity_id": KSC, "status": "active", "device_user_id": "772", "code": "K772"})
    teks = "user_id,timestamp\n772,21/12/2026 8:05\n772,21/12/2026 17:00:30\n772,kemarin\n"
    r = await klien.post("/api/hr/attendance/import", headers=kepala_admin, json={"csv_text": teks, "entity_id": KSC})
    assert r.status_code == 200 and (r.json()["imported"], r.json()["skipped_rows"]) == (1, 1), r.text
    c = await db.hr_attendance.find_one({"employee_id": "emp_tgl"}, {"_id": 0})
    assert (c["date"], c["clock_in"][11:16], c["clock_out"][11:16]) == ("2026-12-21", "08:05", "17:00"), c


# ─── Rupiah yang bisa dibaca dua cara ────────────────────────────────────────────────────────────────────────────────
MERAGUKAN = ["126,540", "1,265.40", "1,265,400", "1,265,400.00", "0,500", "Rp 126,540", "1.265,400"]
JELAS = {"126.540": 126_540, "1.265.400": 1_265_400, "126540.00": 126_540, "126.540,50": 126_540.5, "126540,5": 126_540.5, "Rp 126.540": 126_540, "126540": 126_540,
         "60000.125": 60_000.125, "126,54": 126.54}


def test_pembaca_rupiah():
    from services.csv_money import parse_money
    assert {k: parse_money(k) for k in JELAS} == JELAS
    for t in MERAGUKAN:
        with pytest.raises(ValueError, match="126.540"):
            parse_money(t)


async def test_rupiah_meragukan_ditolak_per_baris(harga):
    for t in MERAGUKAN:
        r = await harga.impor(harga.baris(t))
        assert "Baris 2" in r.text and t in r.text and "126.540" in r.text and await harga.catatan() == [], (t, r.text)
    h = (await harga.impor(harga.baris("126.540"), tetap_lanjut=True)).json()   # PP-08: ubahan di atas 50 % menunggu "tetap lanjut"
    assert h["applied"] == 1 and await harga.berlaku() == 126_540.0, h


async def test_faktor_konversi_barang_pemasok_tetap_terbaca(klien, db, kepala_admin):
    await db.suppliers.insert_one({"id": "sup_tgl", "name": "PT Pemasok", "code": "PSK", "status": "active"})
    await db.products.insert_one({"id": "prd_tglps", "sku": "TGLPS", "name": "Kain", "price": 50_000.0, "base_unit": "meter", "status": "active"})

    async def impor(faktor, rupiah):
        r = await klien.post("/api/supplier-items/import", headers=kepala_admin, json={"supplier_id": "sup_tgl", "dry_run": False,
                             "csv_text": f"supplier_sku;sku;conv_factor;last_price\nPS-1;TGLPS;{faktor};{rupiah}\n"})
        assert r.status_code == 200, r.text
        return r.json(), await db.supplier_items.find_one({"supplier_id": "sup_tgl"}, {"_id": 0})
    h, ada = await impor("0,914", "126,540")
    assert ada is None and "126,540" in str(h["errors"]) and "126.540" in str(h["errors"]), h
    h, ada = await impor("0,914", "126.540")
    assert (ada["conv_factor"], ada["last_price"]) == (0.914, 126_540.0), h


# ─── Data yang terlanjur salah ───────────────────────────────────────────────────────────────────────────────────────
async def test_pemeriksa_melaporkan_tanggal_tidak_terbaca():
    sys.path.insert(0, str(AKAR / "scripts"))
    from mongomock_motor import AsyncMongoMockClient
    from integrity_harga import periksa_tanggal_harga
    db = AsyncMongoMockClient()["tanggal_harga"]

    def baris(i, **isi):
        return {"id": i, "sku": f"S-{i}", "valid_from": "2026-12-17T00:00:00+00:00", "valid_until": "", "status": "active", **isi}
    for k in ("entity_prices", "customer_prices", "price_approvals"):
        await db[k].insert_many([baris("a"), baris("b", valid_until="2027-01-31T23:59:59+00:00"), baris("c", valid_from=now_iso())])
    r = await periksa_tanggal_harga(db)
    assert (r["total"], r["salah"]) == (9, []), r
    await db.entity_prices.insert_many([baris("d", valid_from="17/12/2026", valid_until="kemarin"), baris("e", valid_until="ngawur"), baris("f", valid_until="21/12/2026", status="inactive")])
    await db.customer_prices.insert_one(baris("g", valid_until="1/3/2027"))
    await db.price_approvals.insert_one(baris("h", valid_until="31/12/2026"))
    lama = await db.entity_prices.find({}).to_list(None)
    r = await periksa_tanggal_harga(db)
    assert len(r["salah"]) == 4 and all(any(s in x for x in r["salah"]) for s in ("17/12/2026", "kemarin", "ngawur", "1/3/2027", "31/12/2026")), r
    assert await db.entity_prices.find({}).to_list(None) == lama, "hanya melaporkan"
    import verify_data_integrity as v
    assert any("INV-HRG" in alias for *_, alias in v._layer_registry())
