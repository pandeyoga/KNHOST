"""PP-15 — satu faktur, satu catatan, satu pembayaran (PG-366, 367, 368, 514, 820, 877, 299, 1001, 1002, 1033, 1106, 1110, 1308, 1358)."""
import pytest

from core_utils import now_iso
from pembantu_pp12 import KSC, biaya_masuk, dunia, hari, uid

pytestmark = pytest.mark.anyio
TETAP = {"X-Tetap-Catat": "1"}


@pytest.fixture
async def d(klien, db, akun, sesi, kepala_admin):
    return await dunia(klien, db, akun, sesi, kepala_admin)


async def _biaya(d, nilai, nomor="", h=None, **isi):
    return await d["klien"].post("/api/expense-bills", headers={**d["a"], **(h or {})}, json={
        "vendor_id": d["ven"], "supplier_invoice_no": nomor, "bill_date": hari(), "tax_mode": "non_ppn", "ppn_amount": 0,
        "lines": [{"description": "Uji PP-15", "expense_account_code": "6-4100", "amount": nilai}], **isi})


def _kembar(r):
    return r.status_code == 409 and r.json()["detail"].get("code") == "MUNGKIN_KEMBAR"


# ═══ Nomor faktur satu penyedia diperiksa di semua tempat ═══════════════════════════════════════════════════════════
async def test_faktur_ekspedisi_di_biaya_masuk_dan_tagihan_biaya(d):
    f = {"nomor": "EKS/" + uid("n"), "tanggal": hari(), "dpp": 200_000, "ppn": 0}
    r, vid = await biaya_masuk(d, f)
    assert r.status_code == 200, r.text
    r = await _biaya(d, 200_000, f["nomor"].lower().replace("/", "-"), h=TETAP)   # nomornya sama walau tanda bacanya beda; bukan pertanyaan, ditolak
    assert r.status_code == 409 and "sudah dicatat sebagai biaya masuk" in r.json()["detail"], r.text
    n2 = "EKS/" + uid("n")
    assert (await _biaya(d, 300_000, n2)).status_code == 200
    r, _ = await biaya_masuk(d, {**f, "nomor": n2})
    assert r.status_code == 409 and "sudah dicatat sebagai tagihan" in r.json()["detail"], r.text


async def test_dua_tempat_bersamaan_tepat_satu_tinggal(d, db, monkeypatch):
    """Keduanya lolos pemeriksaan awal (belum ada yang tersimpan); saat menyimpan dinilai bergantian, jadi yang kedua ditolak."""
    from services import isi_tagihan as isi
    nomor = "EKS/" + uid("n")

    async def _lolos(*_a, **_k):
        return None
    asli = isi.tolak_nomor_ganda
    monkeypatch.setattr(isi, "tolak_nomor_ganda", _lolos)
    r1, _ = await biaya_masuk(d, {"nomor": nomor, "tanggal": hari(), "dpp": 200_000, "ppn": 0})
    r2 = await _biaya(d, 210_000, nomor)
    monkeypatch.setattr(isi, "tolak_nomor_ganda", asli)
    assert (r1.status_code, r2.status_code) == (200, 409), r2.text
    ada = [await db[c].count_documents({"supplier_invoice_no": nomor, "status": {"$ne": "cancelled"}}) for c in ("landed_cost_vouchers", "vendor_bills")]
    assert ada == [1, 0]


# ═══ Yang tidak bernomor ditanyakan, dan jawabannya dihormati ═══════════════════════════════════════════════════════
async def test_tagihan_tanpa_nomor_ditanyakan(d):
    assert (await _biaya(d, 150_000)).status_code == 200
    r = await _biaya(d, 150_000)
    assert _kembar(r) and "150.000" in r.json()["detail"]["message"] and r.json()["detail"]["mirip"], r.text
    assert (await _biaya(d, 150_000, h=TETAP)).status_code == 200
    assert (await _biaya(d, 151_000)).status_code == 200              # nilainya lain: tidak ditanya
    assert (await _biaya(d, 77_000, "A-1")).status_code == 200
    assert (await _biaya(d, 77_000, "A-2")).status_code == 200        # dua faktur yang nomornya berbeda bukan kembar


async def test_kunci_kirim_ulang_tidak_menyimpan_pertanyaannya(d, db):
    assert (await _biaya(d, 160_000)).status_code == 200
    kunci = {"Idempotency-Key": uid("k")}
    assert _kembar(await _biaya(d, 160_000, h=kunci))
    r = [await _biaya(d, 160_000, h={**kunci, **TETAP}) for _ in range(2)]
    assert [x.status_code for x in r] == [200, 200] and r[0].json()["id"] == r[1].json()["id"]


async def test_biaya_masuk_klik_ganda_dan_tanpa_nomor(d, db):
    """PG-820."""
    r, _ = await biaya_masuk(d, {"nomor": "", "tanggal": hari(), "dpp": 180_000, "ppn": 0})
    assert r.status_code == 200, r.text
    r, _ = await biaya_masuk(d, {"nomor": "", "tanggal": hari(), "dpp": 180_000, "ppn": 0})
    assert _kembar(r), r.text


async def test_biaya_kampanye_langsung_dan_lewat_tagihan(d, db):
    """PG-1308."""
    ven, rek = await db.suppliers.find_one({"id": d["ven"]}), uid("rek")
    await db.bank_accounts.insert_one({"id": rek, "name": "Bank PP-15", "entity_id": KSC, "account_type": "bank", "cash_type": "kas_besar", "is_active": True})
    r = await d["klien"].post(f"/api/marketing/campaigns/{d['kampanye']}/vendor-bills", headers=d["a"], json={
        "supplier_id": d["ven"], "bill_date": hari(), "description": "cetak brosur", "amount": 2_500_000, "ppn_amount": 0})
    assert r.status_code == 200, r.text
    isi = {"amount": 2_500_000, "description": "cetak brosur", "date": hari(), "cash_type": "kas_besar", "account_id": rek, "vendor_name": ven["name"]}
    r = await d["klien"].post(f"/api/marketing/campaigns/{d['kampanye']}/costs", headers=d["a"], json=isi)
    assert _kembar(r) and r.json()["detail"]["mirip"][0]["jenis"] == "tagihan", r.text


async def test_draf_bulanan_tahu_tagihan_bulan_itu(d, db):
    """PG-1106 — nilai dan nomornya berbeda, bulannya sama."""
    assert (await _biaya(d, 9_455_900, "PLN-12")).status_code == 200
    r = await _biaya(d, 9_000_000)
    bid = r.json()["id"]
    await db.vendor_bills.update_one({"id": bid}, {"$set": {"recurring_key": uid("rk"), "recurring_template_id": "t"}})
    await db.vendor_bills.insert_one({"id": uid("vb"), "bill_number": "VB-LAIN", "entity_id": KSC, "supplier_id": d["ven"], "status": "posted", "bill_date": hari(), "grand_total": 1,
                                      "recurring_template_id": "templat lain", "created_at": now_iso()})
    r = await d["klien"].post(f"/api/vendor-bills/{bid}/submit", headers=d["a"], json={})
    assert _kembar(r) and "bulan yang sama" in r.json()["detail"]["message"], r.text
    assert "VB-LAIN" not in {x["nomor"] for x in r.json()["detail"]["mirip"]}   # sewa lain dari templat lain bukan tagihan yang sama
    assert (await db.vendor_bills.find_one({"id": bid}))["status"] == "draft"
    assert (await d["klien"].post(f"/api/vendor-bills/{bid}/submit", headers={**d["a"], **TETAP}, json={})).status_code == 200


async def test_aset_yang_sama_dari_dua_pintu(d, db):
    """PG-1110."""
    from services import mungkin_kembar as mk
    await db.fin_fixed_assets.insert_one({"id": uid("fa"), "number": "FA-1", "name": "Mesin Obras", "acquisition_cost": 6_000_000, "acquisition_date": hari(), "entity_id": KSC, "status": "active",
                                          "serial_number": "OB-1"})
    from fastapi import HTTPException
    with pytest.raises(HTTPException) as e:
        await mk.tanya_aset(entity_id=KSC, nama="mesin  obras", nilai=6_000_000, tanggal=hari())
    assert e.value.detail["code"] == mk.KODE and "FA-1" in e.value.detail["message"]
    await mk.tanya_aset(entity_id=KSC, nama="Mesin Obras", nilai=6_500_000, tanggal=hari())
    await mk.tanya_aset(entity_id=KSC, nama="Mesin Obras", nilai=6_000_000, tanggal=hari(), seri="ob 2")   # nomor serinya lain: barang lain


# ═══ Ongkir: satu perjalanan satu catatan, satu faktur boleh banyak perjalanan ══════════════════════════════════════
async def _ongkir(d, nilai, **isi):
    oid = uid("okr")
    await d["db"].biaya_kirim.insert_one({"id": oid, "entity_id": KSC, "sumber": {"jenis": "perjalanan", "id": oid, "number": "TRIP-" + oid[-4:]}, "supplier_id": d["ven"], "ekspedisi_id": "",
                                          "pengangkut": "Ekspedisi PP-15", "tanggal": hari(), "amount": nilai, "rincian": [], "bukti": [], "dokumen": [], "status": "dicatat", "versi": 1,
                                          "jejak": [], "created_at": now_iso(), **isi})
    return oid


async def test_tagihan_ekspedisi_menyebut_perjalanannya(d, db):
    from services import ongkir_service as ong
    a, b = await _ongkir(d, 238_737), await _ongkir(d, 61_263)
    r = await _biaya(d, 300_000, "NOTA-1")
    assert _kembar(r) and "2 catatan ongkir" in r.json()["detail"]["message"], r.text
    r = await _biaya(d, 250_000, "NOTA-1", ongkir_ids=[a, b])
    assert r.status_code == 400 and "Samakan nilainya" in r.text, r.text
    r = await _biaya(d, 300_000, "NOTA-1", ongkir_ids=[a, b])          # PG-1001 — satu nota untuk dua kiriman
    assert r.status_code == 200, r.text
    bid = r.json()["id"]
    assert await ong.belum_dibayar(KSC, d["ven"]) == []
    x = (await ong.lengkapi([await ong.ambil(a)]))[0]
    assert x["dokumen_aktif"]["id"] == bid and not x["perlu_dokumen"]
    r = await _biaya(d, 238_737, "NOTA-2", ongkir_ids=[a])
    assert r.status_code == 409 and "sudah dibuat untuk ongkir ini" in r.text, r.text
    # PG-1002 — nomor dan tanggalnya boleh dibetulkan, nilainya tetap sama dengan ongkirnya
    isi = {"vendor_id": d["ven"], "supplier_invoice_no": "NOTA-1B", "bill_date": hari(), "tax_mode": "non_ppn", "ppn_amount": 0}
    baris = lambda n: [{"description": "Uji PP-15", "expense_account_code": "6-4100", "amount": n}]   # noqa: E731
    r = await d["klien"].patch(f"/api/expense-bills/{bid}", headers=d["a"], json={**isi, "lines": baris(310_000)})
    assert r.status_code == 409 and "Logistik › Ongkir" in r.text, r.text
    r = await d["klien"].patch(f"/api/expense-bills/{bid}", headers=d["a"], json={**isi, "lines": baris(300_000)})
    assert r.status_code == 200 and r.json()["supplier_invoice_no"] == "NOTA-1B", r.text


async def test_kas_kecil_untuk_ongkir_yang_sudah_dicatat(d):
    """PG-366 — jalan kas kecil."""
    from fastapi import HTTPException

    from services import ongkir_service as ong
    await _ongkir(d, 45_000)
    with pytest.raises(HTTPException) as e:
        await ong.tanya_kas_kecil(KSC, "ekspedisi pp-15", 45_000)
    assert e.value.detail["code"] == "MUNGKIN_KEMBAR"
    await ong.tanya_kas_kecil(KSC, "Ekspedisi PP-15", 46_000)


async def test_sedang_dibuat_bukan_jawaban_akhir(d, db):
    """Prosesnya mati sesudah ongkirnya dipesan: kirim ulang dengan kunci yang sama disuruh menunggu, dan sesudah tandanya gugur berhasil."""
    from datetime import datetime, timedelta, timezone

    o = await _ongkir(d, 77_000)
    lampau = lambda menit: (datetime.now(timezone.utc) - timedelta(minutes=menit)).isoformat()   # noqa: E731
    await db.biaya_kirim.update_one({"id": o}, {"$set": {"dokumen": [{"jenis": "tagihan", "id": "vbill_tidak_jadi", "pada": lampau(0)}]}})
    kunci = {"Idempotency-Key": uid("k")}
    r = await _biaya(d, 77_000, h=kunci, ongkir_ids=[o])
    assert r.status_code == 409 and r.json()["detail"]["code"] == "SEDANG_DIBUAT", r.text
    await db.biaya_kirim.update_one({"id": o}, {"$set": {"dokumen.0.pada": lampau(5)}})
    r = await _biaya(d, 77_000, h=kunci, ongkir_ids=[o])
    assert r.status_code == 200, r.text


async def test_nomor_ditolak_melepas_ongkirnya(d, db):
    from services import ongkir_service as ong
    assert (await _biaya(d, 5_000, "SAMA-1")).status_code == 200
    a = await _ongkir(d, 40_000)
    assert (await _biaya(d, 40_000, "SAMA-1", ongkir_ids=[a])).status_code == 409
    assert [x["id"] for x in await ong.belum_dibayar(KSC, d["ven"])] == [a] and not (await db.biaya_kirim.find_one({"id": a}))["dokumen"]


async def test_ongkir_pengganti_retur_satu_catatan(d, db):
    """PG-368 — dua arah."""
    from fastapi import HTTPException

    from services import ongkir_service as ong, return_logistics_service as rl
    so, ret = uid("so"), {"id": uid("sr"), "number": uid("RJ"), "entity_id": KSC, "customer_name": "Toko PP-15"}
    ret["replacement_order_id"] = so
    await db.sales_returns.insert_one(dict(ret))
    okr = await _ongkir(d, 90_000, rincian=[{"id": "x", "order_id": so, "amount": 90_000, "ditanggung": "kn", "order_number": "SO-1"}])
    ganti = [{"type": "replacement_shipping", "mode": "third_party", "bearer": "company", "amount": 90_000}]
    with pytest.raises(ValueError, match="sudah dicatat di TRIP-"):
        await rl.save(ret, ganti, {"id": "u", "name": "uji"}, True)
    await db.biaya_kirim.delete_one({"id": okr})
    await rl.save(ret, ganti, {"id": "u", "name": "uji"}, True)
    with pytest.raises(HTTPException) as e:
        await ong._tolak_bila_di_retur([{"order_id": so, "amount": 90_000}])
    assert e.value.status_code == 409


async def test_ongkir_retur_lewat_kas(d, db):
    """PG-367 — satu kas per jurnal; diubah = kas lama batal, kas baru lahir; dua rekening = harus dipilih."""
    from services import return_logistics_service as rl
    pt, kk, aku = uid("ent"), uid("kk"), {"id": "u", "name": "uji", "role": "admin"}
    await db.business_entities.insert_one({"id": pt, "name": "PT PP-15", "status": "active"})
    await db.bank_accounts.insert_one({"id": kk, "name": "Kas Kecil PP-15", "entity_id": pt, "account_type": "kas", "cash_type": "kas_kecil", "is_active": True})
    ret = {"id": uid("sr"), "number": uid("RJ"), "entity_id": pt, "customer_name": "Toko PP-15"}
    await db.sales_returns.insert_one(dict(ret))
    isi = lambda n, **x: [{"type": "customer_return", "mode": "third_party", "bearer": "company", "amount": n, **x}]   # noqa: E731

    async def kas(hidup=True):
        return [k["amount"] async for k in db.cash_transactions.find({"account_id": kk, "status": {"$ne": "void"} if hidup else "void"})]
    await rl.save(ret, isi(50_000), aku, True)
    await rl.save(ret, isi(50_000), aku, True)
    assert await kas() == [50_000]
    await rl.save(ret, isi(65_000), aku, True)
    assert (await kas(), await kas(False)) == ([65_000], [50_000])
    await db.bank_accounts.insert_one({"id": uid("kk"), "name": "Kas Kecil 2", "entity_id": pt, "account_type": "kas", "cash_type": "kas_kecil", "is_active": True})
    with pytest.raises(ValueError, match="Pilih rekening"):
        await rl.save(ret, isi(70_000), aku, True)
    await rl.save(ret, isi(70_000, pay_account_id=kk), aku, True)
    assert await kas() == [70_000]
    await db.cash_transactions.update_one({"account_id": kk, "status": {"$ne": "void"}}, {"$set": {"reconciled_amount": 70_000}})
    with pytest.raises(ValueError, match="dicocokkan dengan mutasi"):
        await rl.save(ret, [], aku, True)
    assert await kas() == [70_000]


# ═══ Surat jalan pemasok dan mitra ══════════════════════════════════════════════════════════════════════════════════
async def test_surat_jalan_dicari_di_semua_pintu(d, db):
    """PG-299, PG-877."""
    from services import mungkin_kembar as mk
    sup, mitra, po = uid("sup"), uid("mkl"), uid("po")
    await db.suppliers.insert_one({"id": sup, "name": "CV Tenun PP-15", "entity_id": KSC, "status": "active"})
    await db.purchase_orders.insert_one({"id": po, "po_number": "PO-PP15", "entity_id": KSC, "supplier_id": sup})
    await db.wms_tasks.insert_many([{"id": uid("t"), "po_id": po, "sku": "K1", "product_id": "p1", "status": "completed", "supplier_dn_number": "SJ/12-A"},
                                    {"id": uid("t"), "po_id": po, "sku": "K3", "product_id": "p3", "status": "completed", "supplier_dn_number": "SJ-GRN", "grn_ids": ["g"]}])
    await db.manual_receipts.insert_one({"id": uid("bmm"), "number": "BMM-1", "entity_id": KSC, "supplier_name": "cv tenun pp-15", "status": "posted", "supplier_dn_number": "SJ 13"})
    await db.goods_receipts.insert_one({"id": uid("g"), "number": "KD-1", "entity_id": KSC, "partner_id": mitra, "status": "closed", "dn": {"number": "SJM-1"}})
    await db.makloon_orders.insert_one({"id": uid("mko"), "mko_number": "MKO-1", "entity_id": KSC, "steps": [{"seq": 1, "makloon_id": mitra, "supplier_dn": "SJM-2", "status": "received"},
                                                                                                          {"seq": 2, "makloon_id": mitra, "supplier_dn": "SJM-1", "receive_grn_id": "g"}]})
    cari = lambda p, n, **k: mk.cari_surat_jalan(KSC, p, n, **k)   # noqa: E731
    assert [x["nomor"] for x in await cari(sup, "sj 12a")] == ["PO-PP15"]
    assert await cari(sup, "SJ-12A", product_id="p2") == []            # barang lain dari surat jalan yang sama
    assert await cari(sup, "SJ-GRN") == []                             # lewat Kedatangan: dihitung di Kedatangannya
    assert [x["nomor"] for x in await cari(sup, "SJ-13")] == [] and [x["nomor"] for x in await cari("", "SJ-13", nama="CV Tenun PP-15")] == ["BMM-1"]
    assert [x["nomor"] for x in await cari(mitra, "SJM-1")] == ["KD-1"]
    assert [x["nomor"] for x in await cari(mitra, "sjm2")] == ["MKO-1"]


async def test_terima_hasil_makloon_memeriksa_nomornya_di_awal(d, db):
    """PG-877 dan PG-1033 — sebelum bahan di mitra berkurang."""
    from fastapi import HTTPException

    from services import makloon_order_service as mo
    mitra = uid("mkl")
    await db.goods_receipts.insert_one({"id": uid("g"), "number": "KD-9", "entity_id": KSC, "partner_id": mitra, "status": "closed", "dn": {"number": "SJM-9"}})
    await db.vendor_bills.insert_one({"id": uid("vb"), "bill_number": "VB-9", "entity_id": KSC, "supplier_id": mitra, "status": "posted", "supplier_invoice_no": "FM-9"})
    order, step = {"id": uid("mko"), "entity_id": KSC}, {"seq": 1, "makloon_id": mitra, "makloon_name": "Mitra PP-15"}
    for isi, kata in (({"supplier_dn": "sjm 9"}, "KD-9"), ({"supplier_invoice_no": "FM-9"}, "VB-9")):
        with pytest.raises(HTTPException) as e:
            await mo._periksa_nomor_mitra(order, step, isi)
        assert e.value.status_code == 409 and kata in str(e.value.detail)
    await mo._periksa_nomor_mitra(order, step, {"supplier_dn": "SJM-9", "grn_id": "g"})


@pytest.mark.parametrize("titik", ["sebelum_kas_baru", "sebelum_kas_lama_batal"])
async def test_ongkir_retur_mati_di_antara_jurnal_dan_kas(d, db, monkeypatch, titik):
    """Prosesnya mati sesudah jurnalnya terbit: menyimpan lagi menuntaskan kasnya, tetap satu kas per jurnal."""
    from services import kas_ongkir_retur as kor, return_logistics_service as rl
    from tests_mem.awan_palsu import ProsesMati
    pt, kk, aku = uid("ent"), uid("kk"), {"id": "u", "name": "uji", "role": "admin"}
    await db.business_entities.insert_one({"id": pt, "name": "PT PP-15", "status": "active"})
    await db.bank_accounts.insert_one({"id": kk, "name": "Kas Kecil PP-15", "entity_id": pt, "account_type": "kas", "cash_type": "kas_kecil", "is_active": True})
    ret = {"id": uid("sr"), "number": uid("RJ"), "entity_id": pt, "customer_name": "Toko PP-15"}
    await db.sales_returns.insert_one(dict(ret))
    isi = lambda n: [{"type": "customer_return", "mode": "third_party", "bearer": "company", "amount": n}]   # noqa: E731
    if titik == "sebelum_kas_lama_batal":
        await rl.save(ret, isi(50_000), aku, True)

    async def _mati(*_a, **_k):
        raise ProsesMati()
    with monkeypatch.context() as mp:
        mp.setattr(kor, "catat" if titik == "sebelum_kas_baru" else "batalkan", _mati)
        with pytest.raises(BaseException):
            await rl.save(ret, isi(65_000), aku, True)
    await rl.save(ret, isi(65_000), aku, True)
    hidup = [k async for k in db.cash_transactions.find({"account_id": kk, "status": {"$ne": "void"}})]
    jurnal = [j async for j in db.journal_entries.find({"source_type": rl.SOURCE, "ref.return_id": ret["id"], "reversed": {"$ne": True}, "status": {"$ne": "void"}})]
    assert [k["amount"] for k in hidup] == [65_000] and [k["ref_id"] for k in hidup] == [j["id"] for j in jurnal]
