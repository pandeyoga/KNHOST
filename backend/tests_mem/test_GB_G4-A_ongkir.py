"""G4-A langkah E — ongkir nyata per PT, dokumen bayarnya, dan tagihan ke pelanggan.

Hitungan tangan: satu truk membawa 50 m (KSC) dan 100 m (Kanda), ongkir Rp 300.000 → Rp 100.000 dan Rp 200.000. Barang uji
Rp 10.000/m."""
from __future__ import annotations

import pytest

from services import config_resolver as resolver
from tests_mem import pembantu_kirim as pk
from tests_mem.pembantu_kirim import KANDA, KSC, ambil_semua, armada, barang, pesan, sj, so_kini

pytestmark = pytest.mark.anyio
OK = "/api/logistics/ongkir"


@pytest.fixture(scope="module", autouse=True)
def _berkas_sementara(tmp_path_factory):
    from services import storage_service
    mp = pytest.MonkeyPatch()
    mp.setattr(storage_service, "STORAGE_DIR", tmp_path_factory.mktemp("ongkir"))
    yield
    mp.undo()


@pytest.fixture(scope="module")
async def d(db, akun, sesi, kepala_admin):
    return await pk.buat_dunia(db, akun, sesi, kepala_admin)


@pytest.fixture
async def tagih_nyala(d):
    await _atur("sales.ongkir_tagih_aktif", True)
    yield
    await _atur("sales.ongkir_tagih_aktif", False)


async def _atur(kunci, nilai):
    await resolver.set_value(kunci, nilai, scope_type="entity", scope_id=KSC, actor="uji", reason="uji G4-A ongkir")


async def _kirim(klien, db, d, *so_barang, ditanggung="kn", i=0):
    """Perjalanan ber-surat jalan untuk pesanan-pesanan ini; penanggung ongkir ditetapkan logistik."""
    muatan = []
    for so in so_barang:
        r = (await pk.rencana(klien, d, so["id"]))["rencana"][0]
        x = await klien.post(f"/api/logistics/rencana/{so['id']}/{r['id']}/tetapkan", headers=d["h_log"], json={
            "versi": r["versi"], "ongkir": {"perkiraan": 0, "ditanggung": ditanggung}, "alasan": "Sesuai kesepakatan toko"})
        assert x.status_code == 200, x.text
        muatan.append({"order_id": so["id"], "rencana_id": r["id"], "versi": x.json()["versi"]})
        await ambil_semua(klien, db, d, so["id"])
    p = await pk.perjalanan(klien, d, armada(d, i, driver_user_id=""), muatan)
    x = await klien.post(f"/api/logistics/perjalanan/{p['id']}/surat-jalan", headers=d["h_log"])
    assert x.status_code == 200 and not x.json()["belum"], x.text
    return p


async def _catat(klien, d, p, amount, *, status=200, **kw):
    r = await klien.post(OK, headers=d["h_log"], json={"jenis": "perjalanan", "sumber_id": p["id"], "amount": amount, **kw})
    assert r.status_code == status, r.text
    return r.json()


async def _jurnal(db, **saring):
    per = {}
    async for je in db.journal_entries.find({**saring, "status": {"$ne": "void"}}, {"_id": 0, "lines": 1}):
        for li in je["lines"]:
            per[li["account_code"]] = round(per.get(li["account_code"], 0) + float(li.get("debit") or 0) - float(li.get("credit") or 0), 2)
    return {k: v for k, v in per.items() if v}


async def test_satu_truk_dua_pt_dibagi_dan_tidak_kembar(klien, db, d):
    a, b = await barang(db, d, "Ongkir KSC"), await barang(db, d, "Ongkir Kanda", ent=KANDA)
    so1, so2 = await pesan(klien, db, d, [(a, 50)]), await pesan(klien, db, d, [(b, 100)], ent=KANDA)
    p = await _kirim(klien, db, d, so1, so2)
    r = await klien.get(f"{OK}/rancang", headers=d["h_log"], params={"jenis": "perjalanan", "sumber_id": p["id"], "amount": 300000})
    assert r.status_code == 200 and sorted(x["amount"] for x in r.json()["baris"]) == [100000, 200000], r.text
    rows = await _catat(klien, d, p, 300000, nomor_tagihan="EKS-77")
    assert {x["entity_id"]: x["amount"] for x in rows} == {KSC: 100000, KANDA: 200000}
    assert {x["id"] for x in await _catat(klien, d, p, 300000, nomor_tagihan="EKS-77")} == {x["id"] for x in rows}     # klik kedua
    assert (await _catat(klien, d, p, 310000, status=409))["detail"]["code"] == "SUDAH_DICATAT"
    assert await db.biaya_kirim.count_documents({"sumber.id": p["id"]}) == 2
    assert not await db.journal_entries.find_one({"source_id": {"$in": [x["id"] for x in rows]}})
    # pembagian sendiri harus pas
    bagi = [{"id": x["rincian"][0]["id"], "amount": 100000, "ditanggung": "kn"} for x in rows]
    assert (await _catat(klien, d, p, 300000, status=400, bagi=bagi))["detail"]["code"] == "PEMBAGIAN_SALAH"
    # batal lalu catat ulang dengan angka benar
    for x in rows:
        b_ = await klien.post(f"{OK}/{x['id']}/batal", headers=d["h_log"], json={"alasan": "Salah baca nota"})
        assert b_.status_code == 200, b_.text
    assert sum(x["amount"] for x in await _catat(klien, d, p, 310000)) == 310000


async def test_ditanggung_kita_jadi_satu_dokumen_bayar(klien, db, d):
    from core_utils import now_iso
    a = await barang(db, d, "Ongkir Tagihan")
    so = await pesan(klien, db, d, [(a, 50)])
    catatan, = await _catat(klien, d, await _kirim(klien, db, d, so), 150000)
    url, h = f"{OK}/{catatan['id']}", d["adm"]
    x = await klien.post(f"{url}/lampiran", headers=d["h_log"], files={"file": ("nota.png", pk.PNG, "image/png")})
    assert x.status_code == 200 and "path" not in x.json(), x.text
    v = await klien.post("/api/expense-vendors", headers=h, json={"name": f"Ekspedisi {catatan['id']}", "default_expense_account_code": "6-4500"})
    assert v.status_code == 200, v.text
    isi = {"supplier_id": v.json()["id"]}
    assert (await klien.post(f"{url}/tagihan-ekspedisi", headers=h, json=isi)).status_code == 409      # tagihan biaya PT ini mati
    await _atur("tagihan_biaya.aktif", True)
    assert (await klien.post(f"{url}/tagihan-ekspedisi", headers=d["h_sales"], json=isi)).status_code == 403
    r = await klien.post(f"{url}/tagihan-ekspedisi", headers=h, json=isi)
    assert r.status_code == 200, r.text
    dok = r.json()["dokumen_aktif"]
    bill = await db.vendor_bills.find_one({"id": dok["id"]}, {"_id": 0})
    assert (bill["status"], bill["grand_total"], bill["entity_id"], len(bill["attachments"])) == ("draft", 150000, KSC, 1)
    assert bill["items"][0]["expense_account_code"] == "6-4500" and not r.json()["perlu_dokumen"]
    assert (await klien.post(f"{url}/tagihan-ekspedisi", headers=h, json=isi)).json()["detail"]["code"] == "SUDAH_ADA"
    kas = f"ba_g4a_{catatan['id'][-6:]}"
    await db.bank_accounts.insert_one({"id": kas, "name": "Kas Kecil Uji", "account_type": "cash", "cash_type": "kas_kecil", "entity_id": KSC,
                                       "location_id": "", "is_active": True, "status": "active", "opening_balance": 5_000_000, "created_at": now_iso()})
    isi_kas = {"account_id": kas, "category": "transportasi"}
    assert (await klien.post(f"{url}/kas-kecil", headers=h, json=isi_kas)).json()["detail"]["code"] == "SUDAH_ADA"
    assert (await klien.post(f"{url}/batal", headers=d["h_log"], json={"alasan": "Coba batal"})).json()["detail"]["code"] == "ADA_DOKUMEN"
    # tagihannya dibatalkan → boleh dibayar dari kas kecil
    await db.vendor_bills.update_one({"id": dok["id"]}, {"$set": {"status": "cancelled"}})
    x = await klien.post(f"{url}/kas-kecil", headers=h, json=isi_kas)
    assert x.status_code == 200, x.text
    exp = await db.petty_expenses.find_one({"id": x.json()["dokumen_aktif"]["id"]}, {"_id": 0})
    assert (exp["status"], exp["amount"], len(exp["lampiran"])) == ("draf", 150000, 1)
    assert await db.petty_expenses.count_documents({"uraian": {"$regex": so["number"]}}) == 1


async def test_sakelar_mati_tidak_menagih(klien, db, d):
    a = await barang(db, d, "Ongkir Mati")
    so = await pesan(klien, db, d, [(a, 50)])
    catatan, = await _catat(klien, d, await _kirim(klien, db, d, so, ditanggung="pelanggan"), 90000)
    assert catatan["ditanggung_pelanggan"] == 90000 and catatan["perlu_tagih"]
    r = await klien.post(f"{OK}/{catatan['id']}/tagih", headers=d["adm"], json={"baris_id": catatan["rincian"][0]["id"]})
    assert r.status_code == 409 and r.json()["detail"]["code"] == "TAGIH_MATI", r.text
    assert not (await so_kini(db, so["id"])).get("extra_billing_lines")


async def test_ditagih_ke_pelanggan_masuk_faktur_lalu_dibatalkan(klien, db, d, tagih_nyala):
    from services import gl_service as gl
    from services import pdf_resolvers as pr
    a = await barang(db, d, "Ongkir Pelanggan")
    so = await pesan(klien, db, d, [(a, 50)])
    catatan, = await _catat(klien, d, await _kirim(klien, db, d, so, ditanggung="pelanggan"), 120000)
    diakui = await gl.order_revenue_recognized(so["id"])
    url, isi = f"{OK}/{catatan['id']}/tagih", {"baris_id": catatan["rincian"][0]["id"]}
    pra = await klien.post(f"{url}/rancang", headers=d["adm"], json=isi)
    assert pra.status_code == 200 and (pra.json()["gross"], pra.json()["ppn"], pra.json()["di_faktur"]) == (120000, 0, True), pra.text
    assert (await klien.post(url, headers=d["h_log"], json=isi)).status_code == 403
    r = await klien.post(url, headers=d["adm"], json=isi)
    assert r.status_code == 200, r.text
    nota = r.json()["rincian"][0]["nota"]
    assert (await klien.post(url, headers=d["adm"], json=isi)).json()["detail"]["code"] == "SUDAH_DITAGIH"      # klik kedua
    assert await db.credit_notes.count_documents({"order_id": so["id"], "source": "ongkir_kirim"}) == 1
    kini = await so_kini(db, so["id"])
    baris, = kini["extra_billing_lines"]
    assert (baris["gross"], baris["ppn"], baris["jenis"], baris["di_faktur"]) == (120000, 0, "ongkir", True)
    assert await _jurnal(db, source_id=nota["id"]) == {"1-1200": 120000, "4-9000": -120000}
    sesudah = await gl.order_revenue_recognized(so["id"])
    assert (sesudah["revenue"], sesudah["ppn"]) == (diakui["revenue"], diakui["ppn"]) and sesudah["ar"] == diakui["ar"] + 120000
    faktur = await pr.resolve_invoice(kini, db)
    label = {t["label"]: t["value"] for t in faktur["totals"]}
    assert faktur["_amount"] == kini["grand_total"] + 120000 and any("Ongkos kirim" in k for k in label) and "Total tagihan" in label
    # ditarik kembali: piutang, faktur, dan jurnalnya kembali seperti semula
    b = await klien.post(f"{url}/batal", headers=d["adm"], json={**isi, "alasan": "Toko sudah bayar ke kurir"})
    assert b.status_code == 200 and b.json()["rincian"][0]["nota"] is None, b.text
    kini = await so_kini(db, so["id"])
    assert kini["extra_billing_lines"] == [] and (await gl.order_revenue_recognized(so["id"])) == diakui
    assert (await db.credit_notes.find_one({"id": nota["id"]}))["status"] == "void"
    assert (await klien.post(f"{url}/batal", headers=d["adm"], json={**isi, "alasan": "Sekali lagi"})).status_code == 409


async def test_ongkir_di_antara_dua_surat_jalan_tidak_menjadi_penjualan(klien, db, d, tagih_nyala):
    """Tagihan ongkir sesudah truk pertama: surat jalan truk kedua hanya mengakui sisa nilai barang."""
    from services import ar_aging_service as aging
    from services import gl_service as gl
    a = await barang(db, d, "Ongkir Dua Truk")
    so = await pesan(klien, db, d, [(a, 100)])
    r = (await pk.rencana(klien, d, so["id"]))["rencana"][0]
    p1 = await pk.perjalanan(klien, d, armada(d, driver_user_id=""), [{"order_id": so["id"], "rencana_id": r["id"], "versi": r["versi"],
                                                                      "baris": [{"line_id": a, "qty": 50}]}])
    r = (await pk.rencana(klien, d, so["id"]))["rencana"][0]
    p2 = await pk.perjalanan(klien, d, armada(d, 1, driver_user_id=""), [{"order_id": so["id"], "rencana_id": r["id"], "versi": r["versi"],
                                                                         "baris": [{"line_id": a, "qty": 50}]}])
    await ambil_semua(klien, db, d, so["id"])
    assert (await klien.post(f"/api/logistics/perjalanan/{p1['id']}/surat-jalan", headers=d["h_log"])).status_code == 200
    draf = (await klien.get(f"{OK}/rancang", headers=d["h_log"], params={"jenis": "perjalanan", "sumber_id": p1["id"]})).json()["baris"][0]
    catatan, = await _catat(klien, d, p1, 80000, bagi=[{"id": draf["id"], "amount": 80000, "ditanggung": "pelanggan"}])
    x = await klien.post(f"{OK}/{catatan['id']}/tagih", headers=d["adm"], json={"baris_id": draf["id"]})
    assert x.status_code == 200, x.text
    assert (await klien.post(f"/api/logistics/perjalanan/{p2['id']}/surat-jalan", headers=d["h_log"])).status_code == 200
    kini = await so_kini(db, so["id"])
    akhir = await gl.order_revenue_recognized(so["id"])
    assert (kini["status"], round(akhir["revenue"] + akhir["ppn"], 2)) == ("shipped", kini["grand_total"])
    assert akhir["ar"] == kini["grand_total"] + 80000 == (await aging.recognized_by_order([so["id"]]))[so["id"]]
    assert sum(s["qty"] for s in await sj(db, so["id"])) == 100


async def test_faktur_sudah_terbit_jadi_nota_tersendiri_dan_ppn_dari_pengaturan(klien, db, d, tagih_nyala):
    from services.config_service import compute_tax
    a = await barang(db, d, "Ongkir Nota")
    so = await pesan(klien, db, d, [(a, 50)])
    catatan, = await _catat(klien, d, await _kirim(klien, db, d, so, ditanggung="pelanggan"), 100000)
    await db.tax_invoices.insert_one({"id": pk.uid("tax"), "order_id": so["id"], "number": "0400000001", "status": "normal", "entity_id": KSC})
    await _atur("sales.ongkir_ppn_aktif", True)
    try:
        r = await klien.post(f"{OK}/{catatan['id']}/tagih", headers=d["adm"], json={"baris_id": catatan["rincian"][0]["id"]})
    finally:
        await _atur("sales.ongkir_ppn_aktif", False)
    assert r.status_code == 200, r.text
    ppn = (await compute_tax(100000, KSC, "excluded"))["ppn_amount"]
    baris, = (await so_kini(db, so["id"]))["extra_billing_lines"]
    assert ppn > 0 and (baris["net"], baris["ppn"], baris["di_faktur"]) == (100000, ppn, False)
    assert await _jurnal(db, source_id=baris["debit_note_id"]) == {"1-1200": 100000 + ppn, "4-9000": -100000, "2-1200": -ppn}


async def test_server_mati_sesudah_nota_dibuat_diteruskan(klien, db, d, tagih_nyala, monkeypatch):
    from services import credit_note_service as cns
    from services import ongkir_nota
    a = await barang(db, d, "Ongkir Putus")
    so = await pesan(klien, db, d, [(a, 50)])
    catatan, = await _catat(klien, d, await _kirim(klien, db, d, so, ditanggung="pelanggan"), 70000)
    asli = cns.settle

    async def putus(*a_, **k_):
        raise RuntimeError("server mati")
    monkeypatch.setattr(cns, "settle", putus)
    with pytest.raises(RuntimeError):
        await ongkir_nota.tagih(catatan["id"], catatan["rincian"][0]["id"], d["gdg"])
    monkeypatch.setattr(cns, "settle", asli)
    r = await klien.post(f"{OK}/{catatan['id']}/tagih", headers=d["adm"], json={"baris_id": catatan["rincian"][0]["id"]})
    assert r.status_code == 200, r.text
    assert await db.credit_notes.count_documents({"order_id": so["id"]}) == 1 and len((await so_kini(db, so["id"]))["extra_billing_lines"]) == 1
    assert (await _jurnal(db, source_id=r.json()["rincian"][0]["nota"]["id"]))["1-1200"] == 70000


async def test_pt_lain_tidak_terlihat(klien, db, d, akun, sesi):
    a = await barang(db, d, "Ongkir Pagar", ent=KANDA)
    so = await pesan(klien, db, d, [(a, 50)], ent=KANDA)
    catatan, = await _catat(klien, d, await _kirim(klien, db, d, so), 60000)
    h = await sesi(await akun("sales_admin", entitas=(KSC,)))       # orang kantor PT lain (orang gudang memang lintas PT)
    assert (await klien.get(f"{OK}/{catatan['id']}", headers=d["h_sales2"])).status_code == 403      # sales lain
    assert (await klien.get(OK, headers=d["h_sales"], params={"q": so["number"], "entity_id": KANDA})).json()["total"] == 1
    assert (await klien.get(f"{OK}/{catatan['id']}", headers=h)).status_code in (403, 404)
    r = await klien.get(OK, headers=h, params={"q": so["number"]})
    assert r.status_code == 200 and r.json()["total"] == 0, r.text
    r = await klien.get(OK, headers=d["h_log"], params={"q": so["number"], "entity_id": KANDA})
    assert r.json()["total"] == 1 and r.json()["counts"]["dokumen"] == 1, r.text
