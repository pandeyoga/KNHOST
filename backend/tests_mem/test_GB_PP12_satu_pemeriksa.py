"""PP-12 — faktur yang sama lewat setiap pintu: hutang, PPN, jatuh tempo, dan alasan penolakannya sama (INV-ISI-TAGIHAN-01).

PG-512, 513, 527, 531, 532, 542, 1107, 1116, 1119, 1127, 1132. Pintunya: tagihan dari PO, faktur jasa makloon, tagihan biaya, tagihan kampanye,
biaya masuk (`pembantu_pp12.PINTU`). Faktur dasar: DPP 10.000.000, PPN 11 % = 1.100.000, hutang 11.100.000."""
import pytest

from pembantu import buka_periode, tutup_periode
from pembantu_pp12 import KANDA, KSC, PINTU, dokumen, dunia, hari, hutang, kirim_po, uid
from services import config_resolver as resolver

pytestmark = pytest.mark.anyio
SEMUA = list(PINTU)


def faktur(**lain):
    return {"nomor": uid("INV"), "tanggal": hari(-3), "dpp": 10_000_000, "ppn": 1_100_000, **lain}


@pytest.fixture(scope="module")
async def d(klien, db, akun, sesi, kepala_admin):
    return await dunia(klien, db, akun, sesi, kepala_admin)


@pytest.fixture(scope="module")
async def kanda(klien, db, akun, sesi, kepala_admin):
    return await dunia(klien, db, akun, sesi, kepala_admin, KANDA)


async def _atur(kunci, nilai, ent=KSC):
    await resolver.set_value(kunci, nilai, scope_type="entity", scope_id=ent, reason="uji PP-12", actor="uji")


async def _lepas(kunci, ent=KSC):
    await resolver.clear_layer(kunci, scope_type="entity", scope_id=ent, actor="uji", reason="pulihkan uji PP-12")


@pytest.mark.parametrize("pintu", SEMUA)
async def test_faktur_yang_sama_hutang_ppn_dan_jatuh_tempo_sama(d, db, pintu):
    f = faktur()
    r, bid = await PINTU[pintu](d, f)
    assert r.status_code == 200, r.text
    assert await hutang(db, bid) == {"hutang": 11_100_000, "ppn": 1_100_000, "lawan": 10_000_000}
    b = await dokumen(db, bid)
    assert b["ppn_amount"] == 1_100_000 and b["dpp"] == 9_166_666.67 and b["ppn_rate"] == 12.0   # DPP nilai lain 11/12
    assert b["due_date"] == hari(27)   # tanggal faktur + termin 30 hari
    assert b["nomor_kunci"] and b["supplier_npwp"] == "01.234.567.8-999.000"


@pytest.mark.parametrize("pintu", SEMUA)
@pytest.mark.parametrize("ubah,kata", [
    ({"ppn": 11_000_000}, "melebihi PPN faktur yang sah"),       # satu nol berlebih
    ({"tanggal": "2020-01-01"}, "terlalu jauh sebelum hari ini"),
    ({"tanggal": "2099-06-01"}, "terlalu jauh sesudah hari ini"),
])
async def test_salah_ketik_ditolak_dengan_alasan_yang_sama(d, db, pintu, ubah, kata):
    f = faktur(**ubah)
    r, _ = await PINTU[pintu](d, f)
    assert r.status_code == 400 and kata in r.json()["detail"], r.text
    assert not await db.vendor_bills.count_documents({"supplier_invoice_no": f["nomor"]})
    assert not await db.landed_cost_vouchers.count_documents({"supplier_invoice_no": f["nomor"]})


@pytest.mark.parametrize("pintu", [p for p in SEMUA if p != "faktur jasa makloon"])   # jasa: jatuh temponya dihitung, tidak diketik
async def test_jatuh_tempo_sebelum_tanggal_faktur_ditolak(d, pintu):
    r, _ = await PINTU[pintu](d, faktur(jatuh_tempo=hari(-10)))
    assert r.status_code == 400 and "Jatuh tempo tidak boleh sebelum" in r.json()["detail"], r.text


@pytest.mark.parametrize("pintu", SEMUA)
async def test_ppn_dibulatkan_ke_rupiah_penuh_diterima(d, db, pintu):
    """DPP 417.050 × 11 % = 45.875,50: faktur pemasok menulis 45.876. Dulu batasnya sampai sen, jadi faktur yang benar ditolak."""
    r, bid = await PINTU[pintu](d, faktur(dpp=417_050, ppn=45_876))
    assert r.status_code == 200, r.text
    assert await hutang(db, bid) == {"hutang": 462_926, "ppn": 45_876, "lawan": 417_050}
    r, _ = await PINTU[pintu](d, faktur(dpp=417_050, ppn=45_877))
    assert r.status_code == 400 and "paling banyak Rp 45.876" in r.json()["detail"], r.text


@pytest.mark.parametrize("pintu", SEMUA)
async def test_pt_bukan_pkp(kanda, db, pintu):
    r, _ = await PINTU[pintu](kanda, faktur())
    assert r.status_code == 400 and "PT ini bukan PKP" in r.json()["detail"], r.text
    r, bid = await PINTU[pintu](kanda, faktur(ppn=0))
    assert r.status_code == 200, r.text
    assert await hutang(db, bid) == {"hutang": 10_000_000, "ppn": 0, "lawan": 10_000_000}


@pytest.mark.parametrize("pintu", SEMUA)
async def test_pemasok_bukan_pkp(d, db, pintu):
    koleksi, asal = ("makloons", d["mak"]) if pintu == "faktur jasa makloon" else ("suppliers", d["sup"] if pintu == "tagihan dari PO" else d["ven"])
    x = await db[koleksi].find_one({"id": asal}, {"_id": 0})
    pid = uid("npkp")
    await db[koleksi].insert_one({**x, "id": pid, "name": f"Bukan PKP {pid[-4:]}", "status_pkp": "non_pkp"})
    r, _ = await PINTU[pintu](d, faktur(pihak=pid))
    assert r.status_code == 400 and "tercatat bukan PKP" in r.json()["detail"], r.text
    r, bid = await PINTU[pintu](d, faktur(pihak=pid, ppn=0))
    assert r.status_code == 200 and (await hutang(db, bid))["ppn"] == 0, r.text


@pytest.mark.parametrize("pintu", SEMUA)
async def test_nomor_ganda_huruf_dan_tanda_tidak_membedakan(d, kanda, db, pintu):
    no = f"INV/{uid('x')[-8:].upper()}-001"
    r, _ = await PINTU[pintu](d, faktur(nomor=no))
    assert r.status_code == 200, r.text
    for tulisan in (no, no.lower(), no.replace("/", "").replace("-", " . "), f"  {no} "):
        r, _ = await PINTU[pintu](d, faktur(nomor=tulisan))
        assert r.status_code == 409 and "sudah pernah ditagihkan di" in r.json()["detail"], (tulisan, r.text)
    # PG-542 — PT lain punya buku sendiri: pemasok yang sama boleh memakai nomor yang sama di sana
    if pintu in ("tagihan biaya", "tagihan kampanye", "biaya masuk"):
        r, _ = await PINTU[pintu](kanda, faktur(nomor=no, ppn=0, pihak=d["ven"]))
        assert r.status_code == 200, r.text


async def test_nomor_ganda_lintas_jenis_tagihan_pemasok_yang_sama(d):
    no = uid("LINTAS")
    r, _ = await PINTU["tagihan biaya"](d, faktur(nomor=no))
    assert r.status_code == 200, r.text
    r, _ = await PINTU["tagihan kampanye"](d, faktur(nomor=no.replace("_", "/")))
    assert r.status_code == 409, r.text


async def test_tagihan_lama_ikut_terbaca_saat_mencari_nomor_kembar(d, db):
    """Tagihan sebelum aturan ini tidak punya kolom kunci: tetap dikenali dari nomornya."""
    no = f"LAMA/{uid('n')[-6:]}"
    await db.vendor_bills.insert_one({"id": uid("vb"), "bill_number": "VB-LAMA", "supplier_id": d["ven"], "entity_id": KSC, "supplier_invoice_no": no,
                                      "status": "posted", "grand_total": 5, "amount_paid": 0})
    r, _ = await PINTU["tagihan biaya"](d, faktur(nomor=no.lower().replace("/", "-")))
    assert r.status_code == 409 and "VB-LAMA" in r.json()["detail"] and no in r.json()["detail"], r.text


@pytest.mark.parametrize("pintu", ["tagihan dari PO", "tagihan biaya", "tagihan kampanye"])
async def test_wajib_lampiran_berlaku_di_semua_pintu(d, db, pintu):
    await _atur("tagihan_biaya.wajib_lampiran", True)
    try:
        f = faktur()
        r, bid = await PINTU[pintu](d, f)
        assert r.status_code == 409 and "wajib berlampiran" in r.json()["detail"], r.text
        if not bid:   # dari PO: yang ditolak tidak meninggalkan draf; simpan draf → lampirkan → kirim
            r, bid = await kirim_po(d, f, submit_now=False)
            assert r.status_code == 200 and r.json()["status"] == "draft", r.text
        png = b"\x89PNG\r\n\x1a\n" + b"0" * 64
        r = await d["klien"].post(f"/api/vendor-bills/{bid}/attachments", headers=d["a"], files={"file": ("faktur.png", png, "image/png")})
        assert r.status_code == 200, r.text
        langkah = "approve" if pintu == "tagihan kampanye" else "submit"
        r = await d["klien"].post(f"/api/vendor-bills/{bid}/{langkah}", headers=d["b"], json={})
        assert r.status_code == 200 and r.json()["status"] in ("posted", "pending_approval"), r.text
        att = (await dokumen(db, bid))["attachments"][0]["id"]
        assert (await d["klien"].get(f"/api/vendor-bills/{bid}/attachments/{att}", headers=d["a"])).status_code == 200
    finally:
        await _lepas("tagihan_biaya.wajib_lampiran")


async def test_kampanye_dibukukan_di_bulan_tagihannya_seperti_biaya(d, db):
    """PG-527 — biaya iklan masuk bulan yang sama dari pintu mana pun."""
    tgl = hari(-40)
    for pintu in ("tagihan biaya", "tagihan kampanye"):
        r, bid = await PINTU[pintu](d, faktur(tanggal=tgl))
        assert r.status_code == 200, r.text
        assert (await db.journal_entries.find_one({"source_type": "vendor_bill", "source_id": bid}))["date"] == tgl, pintu


async def test_bulan_ditutup_ditolak_di_bulan_tempat_jurnalnya(d, db):
    """Biaya dan iklan: bulan tagihannya. Barang dan jasa: bulan hari ini, jadi faktur bulan lalu tetap bisa dicatat."""
    tgl = hari(-70)
    c = await tutup_periode(KSC, tgl[:7])
    try:
        for pintu in ("tagihan biaya", "tagihan kampanye"):
            r, bid = await PINTU[pintu](d, faktur(tanggal=tgl))
            assert r.status_code == 409 and "sudah ditutup" in str(r.json()["detail"]), (pintu, r.text)
            assert not bid or (await dokumen(db, bid))["status"] in ("draft", "pending_approval")
        for pintu in ("tagihan dari PO", "faktur jasa makloon", "biaya masuk"):
            r, _ = await PINTU[pintu](d, faktur(tanggal=tgl))
            assert r.status_code == 200, (pintu, r.text)
    finally:
        await buka_periode(c["id"])


async def test_faktur_pajak_masukan_jasa_dpp_dan_tanggal_faktur(d, db):
    """PG-512 — dulu DPP Rp 0 dan bertanggal hari barang diterima."""
    r, bid = await PINTU["faktur jasa makloon"](d, faktur(tanggal=hari(-2)))
    assert r.status_code == 200, r.text
    el = (await d["klien"].get("/api/input-tax-invoices/eligible-bills", headers=d["a"])).json()
    x = next(e for e in el if e["vendor_bill_id"] == bid)
    assert (x["dpp"], x["ppn_amount"], x["bill_date"]) == (9_166_666.67, 1_100_000, hari(-2))
    r = await d["klien"].post("/api/input-tax-invoices", headers=d["a"], json={"vendor_bill_id": bid, "nsfp": "010.000-26.12120001"})
    assert r.status_code == 200, r.text
    j = r.json()
    assert (j["dpp"], j["faktur_date"], j["period"], j["supplier_npwp"]) == (9_166_666.67, hari(-2), hari(-2)[:7], "01.234.567.8-999.000")


async def test_faktur_pajak_masukan_dari_biaya_masuk(d, db):
    """PG-531 — PPN ekspedisi/impor tidak masuk harga pokok dan bisa dikreditkan; nomor serinya tetap tidak boleh ganda."""
    k, h, rute = d["klien"], d["a"], "/api/input-tax-invoices"
    r, vid = await PINTU["biaya masuk"](d, faktur())
    assert r.status_code == 200, r.text
    v = await dokumen(db, vid)
    assert v["total_cost"] == 10_000_000 and r.json()["financials"]["outstanding"] == 11_100_000
    r = await k.post(rute, headers=h, json={"vendor_bill_id": vid, "nsfp": "010.000-26.12120002"})
    assert r.status_code == 200 and r.json()["ppn_amount"] == 1_100_000, r.text
    assert (await k.post(rute, headers=h, json={"vendor_bill_id": vid, "nsfp": "010.000-26.12120003"})).status_code == 409
    r2 = await k.post(f"{rute}/{r.json()['id']}/cancel", headers=h, json={"reason": "uji batal"})
    assert r2.status_code == 200, r2.text
    r2 = await k.post(rute, headers=h, json={"vendor_bill_id": vid, "nsfp": "0100002612120002"})
    assert r2.status_code == 200, r2.text


async def test_faktur_pajak_tagihan_jasa_lama_dpp_dihitung(d, db):
    """Tagihan jasa sebelum aturan ini tidak menyimpan DPP: dihitung dari nilai fakturnya, dokumennya sendiri tidak diubah."""
    lama = {"id": uid("vb"), "bill_number": "VBM-LAMA", "bill_type": "makloon_service", "entity_id": KSC, "status": "posted", "supplier_id": d["mak"],
            "supplier_name": "Pencelup", "net_amount": 1_000_000.0, "ppn_amount": 110_000.0, "grand_total": 1_110_000.0, "amount_paid": 0,
            "invoice_date": hari(-1), "bill_date": hari(-30), "supplier_invoice_no": uid("L")}
    await db.vendor_bills.insert_one(dict(lama))
    r = await d["klien"].post("/api/input-tax-invoices", headers=d["a"], json={"vendor_bill_id": lama["id"], "nsfp": "010.000-26.12120009"})
    assert r.status_code == 200 and (r.json()["dpp"], r.json()["faktur_date"]) == (916_666.67, hari(-1)), r.text
    kini = await db.vendor_bills.find_one({"id": lama["id"]}, {"_id": 0})
    assert {k: kini.get(k) for k in lama} == lama and "dpp" not in kini
