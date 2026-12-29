"""P1-C — setiap master yang memuat uang memakai pintu yang sama (`services/simpan_usang.py`): SKU, induk artikel, mitra makloon,
kontrak, harga per PT, harga pelanggan, rekening perusahaan, pemasok non-produk, barang pemasok, karyawan, dan Master per PT (termin,
kategori beban). Satu tabel, empat keadaan."""
import asyncio

import pytest

from core_utils import now_iso

pytestmark = pytest.mark.anyio
KSC = "ent_ksc"
KAIN = {"stage": "finished", "fabric_type": "woven", "gramasi": 120.0, "lebar": 1.5, "base_unit": "meter"}
CAP = {"entity_id": KSC, "status": "active", "created_at": "2026-01-01T00:00:00+00:00", "updated_at": "2026-01-01T00:00:00+00:00"}


def _rek(nomor):
    return {"bank_name": "BCA", "branch": "", "account_no": nomor, "account_holder": "", "swift_code": "", "currency": "IDR"}


def _dok():
    harga = {"product_id": "prod_u", "sku": "USG-1", "product_name": "Kain Usang", "sell_price": 60_000.0, "valid_from": "2026-01-01T00:00:00+00:00",
             "valid_until": "", "is_listed": True, "note": "", **CAP}
    return {
        "product_templates": {"id": "ptpl_u", "name": "Artikel Usang", "sku_prefix": "USG", "axes": [], **KAIN, "base_price": 60_000.0, "description": "", **CAP},
        "products": {"id": "prod_u", "sku": "USG-1", "name": "Kain Usang", **KAIN, "lifecycle": "produksi", "price": 60_000.0, "hpp_perkiraan": 30_000.0, "description": "",
                     "template_id": "ptpl_u", "color": "Biru", "variant_attrs": {"color": "Biru"}, **CAP},
        "makloons": {"id": "mk_u", "name": "Celup Usang", "default_tariff": 2_500.0, "tariff_unit": "output", "lead_time_days": 4, "notes": "", **CAP},
        "supplier_contracts": {
            "id": "ctr_u", "contract_number": "KTR-U", "partner_kind": "makloon", "partner_id": "mk_u", "partner_name": "Celup Usang", "contract_type": "makloon",
            "process_type": "celup", "tariff_basis": "meter", "tariff_rate": 2_750.0, "min_charge": 500_000.0, "tariff_qty_source": "output", "tolerance_pct": None,
            "aux_fees": [{"code": "obat", "label": "Obat", "basis": "lumpsum", "amount": 150_000.0}], "title": "", "notes": "", "refs": [], **CAP},
        "entity_prices": {"id": "epr_u", **harga},
        "customer_prices": {"id": "cpr_u", "customer_id": "cust_u", "customer_name": "Toko U", **harga},
        "bank_accounts": {"id": "bank_u", "name": "Bank Usang", "account_type": "bank", "bank_name": "BCA", "account_number": "111", "holder_name": "KSC", "currency": "IDR",
                          "opening_balance": 0.0, "is_active": True, "note": "", "purposes": ["operasional"], "payment_method_codes": ["transfer"],
                          "default_receiving_methods": [], "show_on_documents": False, "gl_account_code": "1-1290", **CAP},
        "suppliers": {"id": "sup_u", "code": "VND-U", "name": "Jasa Usang", "vendor_kind": "non_produk", "goods_type": "", "payment_term_code": "", "notes": "",
                      "bank": _rek("111"), **CAP, "entity_id": "all"},
        "supplier_items": {"id": "si_u", "supplier_id": "sup_u", "product_id": "prod_u", "sku": "USG-1", "supplier_sku": "TX-U", "conv_factor": 1.0, "last_price": 30_000.0,
                           "currency": "IDR", "moq": 0.0, "notes": "", **CAP},
        "hr_employees": {"id": "emp_u", "name": "Karyawan Usang", "bank_name": "BCA", "bank_acc_no": "555", "bank_acc_name": "Karyawan", "phone": "0811", "notes": "", **CAP},
        "payment_terms": {"id": "pterm_u", "code": "USG30", "name": "Tempo Usang", "type": "credit", "net_days": 30, "dp_percent": 0, "installment_count": 0,
                          "sort": 99, "active": True, "notes": "", **CAP},
        "expense_categories": {"id": "excat_u", "code": "USANG", "label": "Beban Usang", "account_code": "6-4000", "sort": 99, "active": True, "notes": "", **CAP},
    }


# (jalur, koleksi, isian uang, nilai Budi, nilai Sari, isian lain, nilainya, badan dibungkus {"data"}?)
MASTER = [
    ("/api/products/prod_u", "products", "hpp_perkiraan", 31_000, 29_000, "description", "catatan", True),   # PP-08: harga jualnya pindah ke Harga per PT (A13)
    ("/api/product-templates/ptpl_u", "product_templates", "base_price", 61_000, 59_000, "description", "catatan", False),
    ("/api/makloons/mk_u", "makloons", "default_tariff", 2_600, 2_400, "notes", "catatan", True),
    ("/api/supplier-contracts/ctr_u", "supplier_contracts", "tariff_rate", 2_800, 2_700, "notes", "catatan", False),
    # Harga per PT dan harga per pelanggan: baris lama tidak ditimpa lagi (PP-02); penandanya diuji di pembuatan harganya.
    ("/api/bank-accounts/bank_u", "bank_accounts", "account_number", "222", "333", "note", "catatan", False),
    ("/api/expense-vendors/sup_u", "suppliers", "bank", _rek("222"), _rek("333"), "notes", "catatan", False),
    ("/api/supplier-items/si_u", "supplier_items", "last_price", 31_000, 29_000, "notes", "catatan", False),
    ("/api/hr/employees/emp_u", "hr_employees", "bank_acc_no", "777", "888", "phone", "0899", True),
    # Master per PT menggantikan cara ubah termin dan kategori beban yang lama (PP-02).
    ("/api/entity-masters/payment-terms/pterm_u", "payment_terms", "net_days", 1_234, 2_345, "notes", "catatan", True),
    ("/api/entity-masters/expense-categories/excat_u", "expense_categories", "account_code", "6-4900", "6-4100", "notes", "catatan", True),
]
tiap_master = pytest.mark.parametrize("jalur,koleksi,uang,a,b,lain,isi_lain,bungkus", MASTER, ids=[m[1] for m in MASTER])


@pytest.fixture
async def dua(klien, db, akun, sesi):
    await db.audit_logs.delete_many({"entity_id": {"$in": [d["id"] for d in _dok().values()]}})
    await db.customers.replace_one({"id": "cust_u"}, {"id": "cust_u", "name": "Toko U", **CAP}, upsert=True)
    for koleksi in ("entity_prices", "customer_prices"):   # harga dari uji sebelumnya menggeser batas bawahnya
        await db[koleksi].delete_many({"product_id": "prod_u"})
    for koleksi, dok in _dok().items():
        await db[koleksi].replace_one({"id": dok["id"]}, dok, upsert=True)
    from services import config_resolver as cr
    await cr.set_value("kontrol.ubah_rekening.min_orang", "1", scope_type="entity", scope_id=KSC, actor="uji", reason="uji")
    kepala = {}
    for siapa, nama in (("a", "Budi Satu"), ("b", "Sari Dua")):
        o = await akun("admin", entitas=[KSC])
        await db.users.update_one({"id": o["id"]}, {"$set": {"name": nama}})
        kepala[siapa] = await sesi(o["email"], entitas=KSC)
    return kepala


@pytest.fixture
def simpan(klien, dua):
    async def _simpan(siapa, jalur, isi, dilihat, bungkus):
        badan = {"data": isi} if bungkus else dict(isi)
        return await klien.patch(jalur, headers=dua[siapa], json={**badan, **({"dilihat": dilihat} if dilihat is not None else {})})
    return _simpan


@tiap_master
async def test_isian_uang_yang_sudah_diganti_orang_lain_ditolak(db, simpan, jalur, koleksi, uang, a, b, lain, isi_lain, bungkus):
    dok = _dok()[koleksi]
    r = await simpan("a", jalur, {uang: a}, {uang: dok[uang]}, bungkus)
    assert r.status_code == 200, r.text[:400]
    r = await simpan("b", jalur, {uang: b}, {uang: dok[uang]}, bungkus)
    assert r.status_code == 409, r.text[:400]
    d = r.json()["detail"]
    assert d["code"] == "ISIAN_USANG" and "Budi Satu" in d["message"] and "WIB" in d["message"] and "Isian lain" not in d["message"], d
    assert d["terkini"][uang] == a and str(a) not in d["message"]
    assert (await db[koleksi].find_one({"id": dok["id"]}))[uang] == a
    # sesudah melihat nilai terbarunya, simpanannya diterima
    r = await simpan("b", jalur, {uang: b}, {uang: a}, bungkus)
    assert r.status_code == 200, r.text[:400]
    assert (await db[koleksi].find_one({"id": dok["id"]}))[uang] == b


@tiap_master
async def test_isian_lain_orang_lain_tidak_ikut_kembali(db, simpan, jalur, koleksi, uang, a, b, lain, isi_lain, bungkus):
    dok = _dok()[koleksi]
    assert (await simpan("a", jalur, {uang: a}, {uang: dok[uang]}, bungkus)).status_code == 200
    r = await simpan("b", jalur, {uang: dok[uang], lain: isi_lain}, {uang: dok[uang], lain: dok[lain]}, bungkus)
    assert r.status_code == 200, r.text[:400]
    kini = await db[koleksi].find_one({"id": dok["id"]})
    assert (kini[uang], kini[lain]) == (a, isi_lain)


@tiap_master
async def test_layar_lama_tanpa_penanda(db, simpan, jalur, koleksi, uang, a, b, lain, isi_lain, bungkus):
    dok = _dok()[koleksi]
    r = await simpan("a", jalur, {uang: a}, None, bungkus)
    assert r.status_code == 409 and r.json()["detail"]["code"] == "PENANDA_KURANG", r.text[:400]
    r = await simpan("a", jalur, {uang: dok[uang], lain: isi_lain}, None, bungkus)
    assert r.status_code == 200, r.text[:400]
    kini = await db[koleksi].find_one({"id": dok["id"]})
    assert (kini[uang], kini[lain]) == (dok[uang], isi_lain)


@tiap_master
async def test_dua_orang_bersamaan_satu_yang_masuk(db, simpan, jalur, koleksi, uang, a, b, lain, isi_lain, bungkus):
    dok = _dok()[koleksi]
    ra, rb = await asyncio.gather(simpan("a", jalur, {uang: a}, {uang: dok[uang]}, bungkus), simpan("b", jalur, {uang: b}, {uang: dok[uang]}, bungkus))
    assert sorted((ra.status_code, rb.status_code)) == [200, 409], (ra.text[:300], rb.text[:300])
    assert (await db[koleksi].find_one({"id": dok["id"]}))[uang] == (a if ra.status_code == 200 else b)


async def test_toleransi_nol_bukan_ikut_kebijakan(db, simpan):
    """Kontrak: kosong = ikut kebijakan, 0 = tidak boleh susut. Keduanya tidak dianggap sama."""
    assert (await simpan("a", "/api/supplier-contracts/ctr_u", {"tolerance_pct": 0}, {"tolerance_pct": None}, False)).status_code == 200
    r = await simpan("b", "/api/supplier-contracts/ctr_u", {"tolerance_pct": 5}, {"tolerance_pct": None}, False)
    assert r.status_code == 409 and "Toleransi susut" in r.json()["detail"]["message"], r.text[:300]
    r = await simpan("b", "/api/supplier-contracts/ctr_u", {"reset_tolerance": True}, {"tolerance_pct": 0}, False)
    assert r.status_code == 200 and (await db.supplier_contracts.find_one({"id": "ctr_u"}))["tolerance_pct"] is None, r.text[:300]


async def test_biaya_tambahan_kontrak_baris_lama_tanpa_pengenal(klien, simpan, dua):
    """Pengenal baris lama baru dibuat saat dibaca layar; itu bukan perubahan."""
    lihat = (await klien.get("/api/supplier-contracts/ctr_u", headers=dua["a"])).json()["aux_fees"]
    r = await simpan("a", "/api/supplier-contracts/ctr_u", {"aux_fees": [{**lihat[0], "amount": 175_000}]}, {"aux_fees": lihat}, False)
    assert r.status_code == 200, r.text[:300]
    r = await simpan("b", "/api/supplier-contracts/ctr_u", {"aux_fees": [{**lihat[0], "amount": 125_000}]}, {"aux_fees": lihat}, False)
    assert r.status_code == 409 and "Biaya tambahan" in r.json()["detail"]["message"], r.text[:300]


@pytest.mark.parametrize("jalur,isi,koleksi", [
    ("/api/pricelist", {"product_id": "prod_u", "entity_id": KSC}, "entity_prices"),
    ("/api/customer-prices", {"product_id": "prod_u", "customer_id": "cust_u", "entity_id": KSC}, "customer_prices")])
async def test_menetapkan_harga_baru_dari_layar_usang(klien, db, dua, jalur, isi, koleksi):
    """Harga baru ditambahkan sebagai baris (bukan ditimpa), tetapi yang dilihat penetapnya tetap harus harga yang berlaku."""
    async def tetapkan(siapa, harga, dilihat):
        return await klien.post(jalur, headers=dua[siapa], json={**isi, "sell_price": harga, "dilihat": {"sell_price": dilihat}})
    r = await tetapkan("a", 61_000, 60_000)
    assert r.status_code == 200, r.text[:300]
    r = await tetapkan("b", 62_000, 60_000)
    assert r.status_code == 409 and "Budi Satu" in r.json()["detail"]["message"], r.text[:300]
    assert r.json()["detail"]["terkini"] == {"sell_price": 61_000}
    assert (await tetapkan("b", 62_000, 61_000)).status_code == 200
    hasil = await asyncio.gather(tetapkan("a", 63_000, 62_000), tetapkan("b", 64_000, 62_000))
    assert sorted(r.status_code for r in hasil) == [200, 409], [r.text[:200] for r in hasil]


async def test_gudang_tanpa_izin_data_pribadi_tidak_melihat_nilainya_di_penolakan(klien, db, dua, akun, sesi, peran_tanpa_acuan):
    """Penolakan tidak boleh membuka rekening karyawan kepada orang yang tidak melihatnya di layar."""
    lain = await sesi(await akun(await peran_tanpa_acuan({"hr": ["view", "update"]}, label="SDM P1C")))
    await klien.patch("/api/hr/employees/emp_u", headers=dua["a"], json={"data": {"bank_acc_no": "77712340099887"}, "dilihat": {"bank_acc_no": "555"}})
    r = await klien.patch("/api/hr/employees/emp_u", headers=lain, json={"data": {"phone": "0899", "bank_acc_no": None}, "dilihat": {"phone": "0811", "bank_acc_no": None}})
    assert r.status_code == 200 and "77712340099887" not in r.text, r.text[:300]
    assert (await db.hr_employees.find_one({"id": "emp_u"}))["bank_acc_no"] == "77712340099887"


async def test_harga_sample_satu_isian(klien, db, dua):
    """Harga sample per induk artikel: satu isian, ditulis dengan PUT."""
    await db.sample_price_master.delete_many({"template_id": "ptpl_u"})

    async def simpan(siapa, harga, dilihat):
        badan = {"price_per_unit": harga, **({"dilihat": {"price_per_unit": dilihat}} if dilihat is not None else {})}
        return await klien.put("/api/sample-prices/ptpl_u", headers=dua[siapa], json=badan)
    assert (await simpan("a", 5_000, None)).status_code == 409, "layar lama tidak mengubah harga"
    assert (await simpan("a", 5_000, 0)).status_code == 200
    r = await simpan("b", 6_000, 0)
    assert r.status_code == 409 and "Harga sample sudah diubah Budi Satu" in r.json()["detail"]["message"], r.text[:300]
    assert (await simpan("b", 6_000, 5_000)).status_code == 200
    hasil = await asyncio.gather(simpan("a", 7_000, 6_000), simpan("b", 8_000, 6_000))
    assert sorted(r.status_code for r in hasil) == [200, 409], [r.text[:200] for r in hasil]
    assert await db.sample_price_master.count_documents({"template_id": "ptpl_u"}) == 1
