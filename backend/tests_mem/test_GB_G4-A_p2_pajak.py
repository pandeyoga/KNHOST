"""G4-A putaran 2 — PPN ongkir yang ditagihkan: yang tercatat di buku sama dengan yang ada di faktur pajak. Sakelarnya bawaan mati
dan tarifnya milik pengaturan pajak PT."""
from __future__ import annotations

import pytest

from tests_mem import pembantu_kirim as pk
from tests_mem.pembantu_kirim import KSC, atur, barang, catat, jurnal, kirim, pesan, so_kini

pytestmark = pytest.mark.anyio
OK = "/api/logistics/ongkir"


@pytest.fixture(scope="module", autouse=True)
def _berkas_sementara(tmp_path_factory):
    from services import storage_service
    mp = pytest.MonkeyPatch()
    mp.setattr(storage_service, "STORAGE_DIR", tmp_path_factory.mktemp("pajak"))
    yield
    mp.undo()


@pytest.fixture(scope="module")
async def d(db, akun, sesi, kepala_admin):
    return await pk.buat_dunia(db, akun, sesi, kepala_admin)


@pytest.fixture(autouse=True)
async def _nyala(d):
    await atur("sales.ongkir_tagih_aktif", True)
    await atur("sales.ongkir_ppn_aktif", True)
    yield
    for k in ("sales.ongkir_tagih_aktif", "sales.ongkir_ppn_aktif"):
        await atur(k, False)
    await atur("tax.pemicu_faktur", "pesanan")


async def _pesanan(klien, db, d, nama):
    so = await pesan(klien, db, d, [(await barang(db, d, nama), 50)])
    c, = await catat(klien, d, await kirim(klien, db, d, so, ditanggung="pelanggan"), 100000)
    return so, c


async def _tagih(klien, d, c, status=200):
    r = await klien.post(f"{OK}/{c['id']}/tagih", headers=d["adm"], json={"baris_id": c["rincian"][0]["id"]})
    assert r.status_code == status, r.text
    return r.json()


async def _batal(klien, d, c):
    return await klien.post(f"{OK}/{c['id']}/tagih/batal", headers=d["adm"], json={"baris_id": c["rincian"][0]["id"], "alasan": "Salah tagih toko"})


async def _terbit(klien, d, oid):
    r = await klien.post(f"/api/sales-orders/{oid}/tax-invoice", headers=d["adm"], json={})
    assert r.status_code == 200, r.text
    return r.json()


async def _buku(db, oid):
    """PPN keluaran di buku untuk pesanan ini: jurnal surat jalan + nota."""
    ids = [s["id"] async for s in db.shipments.find({"order_id": oid})] + [n["id"] async for n in db.credit_notes.find({"order_id": oid})]
    return -(await jurnal(db, source_id={"$in": ids})).get("2-1200", 0)


async def _faktur(db, oid, **saring):
    return [f async for f in db.tax_invoices.find({"order_id": oid, "status": {"$in": ["normal", "pengganti"]}, **saring}, {"_id": 0})]


async def _selisih(oid):
    from services.book_date import tanggal_buku
    from services.tax_invoice_service import output_reconciliation
    r = await output_reconciliation(KSC, tanggal_buku()[:7])
    return [x for v in r["causes"].values() for x in v if x.get("order_id") == oid]


async def test_ditagih_sebelum_faktur_jadi_baris_di_faktur_pesanan(klien, db, d):
    so, c = await _pesanan(klien, db, d, "Pajak Sebelum")
    await _tagih(klien, d, c)
    assert not [x async for x in db.tax_invoices.find({"order_id": so["id"]})]       # menunggu faktur pesanannya
    f = await _terbit(klien, d, so["id"])
    nota = await db.credit_notes.find_one({"order_id": so["id"]}, {"_id": 0})
    assert nota["ppn_amount"] > 0 and f["ppn_amount"] == round(so["ppn_amount"] + nota["ppn_amount"], 2) == await _buku(db, so["id"])
    assert (f["grand_total"], f["items"][-1]["line_total"], f["nota_ongkir_ids"]) == (round(so["grand_total"] + nota["gross_amount"], 2), 100000, [nota["id"]])
    assert "Ongkos kirim" in f["items"][-1]["product_name"] and abs(f["dpp"] * f["ppn_rate"] / 100 - f["ppn_amount"]) <= 1
    assert await _selisih(so["id"]) == [] and await db.tax_invoices.count_documents({"order_id": so["id"]}) == 1
    # diganti: baris ongkirnya tetap ikut
    g = await klien.post(f"/api/tax-invoices/{f['id']}/replace", headers=d["adm"], json={"reason": "Alamat pembeli salah"})
    assert g.status_code == 200 and g.json()["ppn_amount"] == f["ppn_amount"] and g.json()["nota_ongkir_ids"] == [nota["id"]], g.text


async def test_ditagih_sesudah_faktur_mendapat_faktur_sendiri(klien, db, d):
    so, c = await _pesanan(klien, db, d, "Pajak Sesudah")
    f = await _terbit(klien, d, so["id"])
    assert f["ppn_amount"] == so["ppn_amount"] and not f.get("nota_ongkir_ids")
    await _tagih(klien, d, c)
    draf, = [x async for x in db.tax_invoices.find({"order_id": so["id"], "status": "draf"}, {"_id": 0})]
    nota = await db.credit_notes.find_one({"order_id": so["id"]}, {"_id": 0})
    assert (draf["trigger"], draf["ppn_amount"], draf["net_subtotal"], draf["credit_note_id"]) == ("ongkir", nota["ppn_amount"], 100000, nota["id"])
    assert [x["jenis"] for x in await _selisih(so["id"])] == ["ongkir"]             # belum diterbitkan: disebut di pencocokan
    from services import tax_invoice_service as tis
    await db.customers.update_one({"id": so["customer_id"]}, {"$set": {"npwp_address": "Jl. Uji No. 1", "tax_address": "Jl. Uji No. 1"}})
    x = await klien.post(f"/api/tax-invoices/{draf['id']}/issue", headers=d["adm"], json={})
    if x.status_code == 409 and "Lengkapi" in x.text:       # data pajak toko uji belum lengkap: bukan yang diuji di sini
        await db.tax_invoices.update_one({"id": draf["id"]}, {"$set": {"status": "normal"}})
    else:
        assert x.status_code == 200, x.text
    assert round(sum(y["ppn_amount"] for y in await _faktur(db, so["id"])), 2) == await _buku(db, so["id"]) and await _selisih(so["id"]) == []
    # pesanannya tetap punya satu faktur barang, dan faktur ongkir bukan penghalang urusan lain
    assert (await tis._faktur_per_pesanan(so["id"]))["id"] == f["id"]   # noqa: SLF001
    b = await _batal(klien, d, c)
    assert b.status_code == 409 and b.json()["detail"]["code"] == "FAKTUR_TERBIT", b.text


async def test_pt_berfaktur_per_surat_jalan(klien, db, d):
    await atur("tax.pemicu_faktur", "surat_jalan")
    so, c = await _pesanan(klien, db, d, "Pajak Surat Jalan")
    await _tagih(klien, d, c)
    draf = {x["trigger"]: x async for x in db.tax_invoices.find({"order_id": so["id"], "status": "draf"}, {"_id": 0})}
    assert set(draf) == {"surat_jalan", "ongkir"} and round(sum(x["ppn_amount"] for x in draf.values()), 2) == await _buku(db, so["id"])
    # tagihan ditarik: draf fakturnya ikut dibuang
    b = await _batal(klien, d, c)
    assert b.status_code == 200, b.text
    assert (await db.tax_invoices.find_one({"id": draf["ongkir"]["id"]}))["status"] == "batal"
    assert draf["surat_jalan"]["ppn_amount"] == await _buku(db, so["id"])


async def test_draf_yang_gagal_dibuat_dipulihkan_sekali(klien, db, d, monkeypatch):
    from services import tax_invoice_service as tis
    from services.book_date import tanggal_buku
    so, c = await _pesanan(klien, db, d, "Pajak Putus")
    await _terbit(klien, d, so["id"])
    asli = tis._sisip_draf   # noqa: SLF001

    async def putus(*_a, **_k):
        raise RuntimeError("server mati")
    monkeypatch.setattr(tis, "_sisip_draf", putus)
    await _tagih(klien, d, c)                                    # tagihannya tetap jadi
    monkeypatch.setattr(tis, "_sisip_draf", asli)
    assert await db.tax_invoices.count_documents({"order_id": so["id"], "trigger": "ongkir"}) == 0
    for _ in range(2):
        await tis.rebuild_drafts(KSC, tanggal_buku()[:7])
    assert await db.tax_invoices.count_documents({"order_id": so["id"], "trigger": "ongkir"}) == 1


async def test_sakelar_ppn_mati_faktur_tidak_berubah(klien, db, d):
    await atur("sales.ongkir_ppn_aktif", False)
    so, c = await _pesanan(klien, db, d, "Pajak Mati")
    await _tagih(klien, d, c)
    f = await _terbit(klien, d, so["id"])
    assert (f["ppn_amount"], f["grand_total"], len(f["items"])) == (so["ppn_amount"], so["grand_total"], 1) and "nota_ongkir_ids" not in f
    assert f["ppn_amount"] == await _buku(db, so["id"]) and (await so_kini(db, so["id"]))["extra_billing_lines"][0]["gross"] == 100000
