"""G4-A putaran 4 — pesanan dibatalkan padahal ongkir truknya yang gagal sudah ditagihkan: tagihan ongkirnya ikut dibalik, ongkirnya
tetap biaya kita, dan uang yang sudah dibayar pelanggan tidak pernah hilang diam-diam.

Hitungan tangan: 100 m x Rp 10.000. Truk gagal, surat jalannya dibatalkan, ongkirnya Rp 60.000 (PPN 11% = Rp 6.600 bila menyala)."""
from __future__ import annotations

import importlib

import pytest

from tests_mem import pembantu_kirim as pk
from tests_mem.awan_palsu import ProsesMati
from tests_mem.pembantu_kirim import KSC, armada, atur, barang, catat, jurnal, pesan, so_kini

pg = importlib.import_module("tests_mem.test_GB_G4-A_p3_gagal")

pytestmark = pytest.mark.anyio
OKR = "/api/logistics/ongkir"
SAKELAR = ("sales.ongkir_tagih_aktif", "sales.ongkir_ppn_aktif")
#: langkah → (modul, fungsi) yang mati tepat SEBELUM jalan
MATI = {"tanda": ("services.ongkir_nota", "_tulis"), "jurnal nota": ("services.gl_service", "reverse_document"), "jadwal": ("services.billing_schedule_service", "sync_order"),
        "status pesanan": ("services.sales_order_helpers", "so_transition"), "roll": ("services.roll_service", "release_order_rolls"),
        "titipan": ("services.ar_receipt_service", "uang_muka_pesanan_batal_ke_titipan"), "saldo titipan": ("services.ar_receipt_service", "_adjust_deposit"),
        "jurnal pesanan": ("services.gl_service", "reverse_order_journals")}


@pytest.fixture(scope="module", autouse=True)
def _berkas_sementara(tmp_path_factory):
    from services import storage_service
    mp = pytest.MonkeyPatch()
    mp.setattr(storage_service, "STORAGE_DIR", tmp_path_factory.mktemp("batal"))
    yield
    mp.undo()


@pytest.fixture(scope="module")
async def d(klien, db, akun, sesi, kepala_admin):
    r = await klien.post("/api/bank-accounts", headers=kepala_admin, json={
        "account_type": "bank", "bank_name": "BCA", "purposes": ["penerimaan_pelanggan"], "payment_method_codes": ["transfer"], "name": "BCA Uji Batal Ongkir",
        "account_number": "440-011-0022", "holder_name": "PT Kain Suka Cita", "default_receiving_methods": ["transfer"], "entity_id": KSC})
    assert r.status_code == 200, r.text
    return {**await pk.buat_dunia(db, akun, sesi, kepala_admin), "bank": r.json()["id"]}


@pytest.fixture(autouse=True)
async def _nyala(db, d):
    for k in SAKELAR:
        await atur(k, True)
    yield
    for k in SAKELAR:
        await atur(k, False)
    await atur("tax.pemicu_faktur", "pesanan")
    await db.logistics_deliveries.update_many({"status": {"$in": ["prepared", "loaded", "in_transit"]}}, {"$set": {"status": "cancelled"}})
    await db.perjalanan_kirim.update_many({"status": {"$in": ["disusun", "berangkat"]}}, {"$set": {"status": "batal"}})


async def _bayar(klien, d, so, amount):
    r = await klien.post("/api/ar-receipts", headers=d["adm"], json={
        "customer_id": so["customer_id"], "amount": amount, "method": "transfer", "entity_id": KSC, "account_id": d["bank"], "reference_no": f"TRF-{so['number']}-{amount}",
        "allocations": [{"order_id": so["id"], "amount": amount}]})
    assert r.status_code == 200, r.text
    return r.json()


async def _titipan(db, so):
    c = await db.customers.find_one({"id": so["customer_id"]}, {"_id": 0, "deposit_balance": 1})
    return round(float(c.get("deposit_balance") or 0), 2)


async def _gagal(klien, db, d, nama, *, dp=0, truk=1):
    """Pesanan yang truknya gagal `truk` kali lalu surat jalannya dibatalkan; ongkirnya Rp 60.000 per truk, ditanggung pelanggan."""
    so = await pesan(klien, db, d, [(await barang(db, d, nama), 100)])
    if dp:
        await _bayar(klien, d, so, dp)
    catatan = []
    p = await pg._truk(klien, db, d, so, ditanggung="pelanggan")
    for ke in range(truk):
        if ke:
            r = (await pk.rencana(klien, d, so["id"]))["rencana"][0]
            p = await pk.perjalanan(klien, d, armada(d, ke % 2), [{"order_id": so["id"], "rencana_id": r["id"], "versi": r["versi"]}])
            await pg._jalan(klien, d, p)
        await pg._hasil(klien, d, p, "failed")
        catatan.append(p)
    await pg._batal_sj(klien, db, d, so)
    return so, [(await catat(klien, d, p, 60000))[0] for p in catatan]


async def _tagih(klien, d, c, status=200):
    r = await klien.post(f"{OKR}/{c['id']}/tagih", headers=d["adm"], json={"baris_id": c["rincian"][0]["id"]})
    assert r.status_code == status, r.text
    return r.json()


async def _batal(klien, h, so):
    return await klien.post(f"/api/sales-orders/{so['id']}/cancel", headers=h, json={"reason": "Pelanggan batal beli"})


async def _potret(db, so, titipan_semula=0.0):
    """Yang harus nol sesudah pesanannya batal, dan yang harus tetap ada."""
    from services import ongkir_service as ok
    from services.ar_aging_service import piutang_per_pesanan
    from services.book_date import tanggal_buku
    from services.tax_invoice_service import output_reconciliation
    oid = so["id"]
    nota = [n async for n in db.credit_notes.find({"order_id": oid}, {"_id": 0, "id": 1, "status": 1})]
    catatan = await ok.lengkapi([c async for c in db.biaya_kirim.find({"rincian.order_id": oid}, {"_id": 0})])
    buku = await jurnal(db, **{"$or": [{"ref.order_id": oid}, {"source_id": {"$in": [oid, *(n["id"] for n in nota)]}}]})
    rekon = await output_reconciliation(KSC, tanggal_buku()[:7])
    kini = await so_kini(db, oid)
    return {
        "status": kini["status"], "nota": sorted(n["status"] for n in nota), "baris tagihan": kini.get("extra_billing_lines") or [],
        "piutang di buku": buku.get("1-1200", 0), "uang muka di buku pesanan": buku.get("2-1400", 0), "ppn di buku": buku.get("2-1200", 0), "pengganti ongkir": buku.get("4-9000", 0),
        "umur piutang": [p["order_id"] for p in await piutang_per_pesanan(KSC) if p["order_id"] == oid],
        "pencocokan ppn": [x for v in rekon["causes"].values() for x in v if x.get("order_id") == oid],
        "faktur hidup": await db.tax_invoices.count_documents({"order_id": oid, "status": {"$ne": "batal"}}),
        "jadwal": round(sum(float(b.get("outstanding") or 0) for b in [x async for x in db.payment_plans.find({"$or": [{"doc_id": oid}, {"order_id": oid}], "status": {"$ne": "void"}}, {"_id": 0})]), 2),
        "titipan": round(await _titipan(db, so) - titipan_semula, 2),
        "ongkir": sorted((c["status"], c["amount"], c["perlu_tagih"], bool(c["rincian"][0]["nota"])) for c in catatan),
        "biaya kita": (await ok.per_pesanan([oid])).get(oid, {}).get("ongkir"),
        "niat": await db.niat_transaksi.count_documents({"isi.order_id": oid, "gl_status": {"$in": ["pending", "failed"]}}),
        "kunci": bool(kini.get("saga_lock")), "roll": await db.inventory_rolls.count_documents({"reserved_ref.id": oid})}


def _bersih(truk=1, titipan=0.0):
    return {"status": "cancelled", "nota": ["void"] * truk, "baris tagihan": [], "piutang di buku": 0, "uang muka di buku pesanan": 0, "ppn di buku": 0, "pengganti ongkir": 0,
            "umur piutang": [], "pencocokan ppn": [], "faktur hidup": 0, "jadwal": 0, "titipan": titipan, "ongkir": [("dicatat", 60000, False, False)] * truk,
            "biaya kita": 60000 * truk, "niat": 0, "kunci": False, "roll": 0}


async def test_tagihan_ongkir_ikut_dibalik_saat_pesanan_disetujui_batal(klien, db, d):
    """Sales mengajukan, atasan menyetujui: satu langkah, tanpa ada yang harus ingat membatalkan tagihan ongkirnya."""
    so, (c,) = await _gagal(klien, db, d, "Batal Disetujui")
    t = await _tagih(klien, d, c)
    assert t["rincian"][0]["nota"]["ppn"] > 0
    nomor = t["rincian"][0]["nota"]["number"]
    r = await _batal(klien, d["h_sales"], so)
    assert r.status_code in (200, 202), r.text
    if r.status_code == 202:
        r = await klien.post(f"/api/sales-orders/{so['id']}/cancel-request/decision", headers=d["adm"], json={"decision": "approve", "note": "ok"})
        assert r.status_code == 200, r.text
    assert await _potret(db, so) == _bersih()
    jejak = [str(e) async for e in db.doc_events.find({"doc_id": so["id"]}, {"_id": 0}) if "ongkir_tagih_batal" in str(e)]
    assert len(jejak) == 1 and nomor in jejak[0] and "Pelanggan batal beli" in jejak[0], "riwayatnya menyebut nota dan alasannya, sekali"
    assert (await _tagih(klien, d, c, 409))["detail"]["code"] == "PESANAN_BATAL"
    x = await klien.get(OKR, headers=d["h_log"], params={"kelompok": "tagih", "q": so["number"]})
    assert x.json()["items"] == [], "tidak tinggal selamanya di daftar yang perlu ditagih"


async def test_dua_truk_gagal_keduanya_ikut_dibalik(klien, db, d):
    so, catatan = await _gagal(klien, db, d, "Batal Dua Truk", truk=2)
    for c in catatan:
        await _tagih(klien, d, c)
    r = await _batal(klien, d["adm"], so)
    assert r.status_code == 200, r.text
    assert await _potret(db, so) == _bersih(truk=2)


async def test_ongkir_belum_ditagih_pesanan_batal(klien, db, d):
    so, _c = await _gagal(klien, db, d, "Batal Belum Ditagih")
    assert (await _batal(klien, d["adm"], so)).status_code == 200
    assert await _potret(db, so) == {**_bersih(), "nota": []}


async def test_uang_muka_sebelum_ongkir_kembali_utuh_jadi_titipan(klien, db, d):
    """Uang muka diterima sebelum ongkirnya ditagih: itu uang pesanan, bukan uang ongkir. Seluruhnya kembali menjadi titipan."""
    so, (c,) = await _gagal(klien, db, d, "Batal Uang Muka", dp=200000)
    semula = await _titipan(db, so)
    await _tagih(klien, d, c)
    r = await _batal(klien, d["adm"], so)
    assert r.status_code == 200, r.text
    assert await _potret(db, so, semula) == _bersih(titipan=200000)


async def test_uang_muka_dan_surat_jalan_batal_tanpa_ongkir(klien, db, d):
    """Pengakuan uang muka yang sudah dibalik bersama surat jalannya tidak dibalik sekali lagi saat pesanannya batal."""
    so = await pesan(klien, db, d, [(await barang(db, d, "Batal Tanpa Ongkir"), 100)])
    await _bayar(klien, d, so, 200000)
    await pg._truk(klien, db, d, so, berangkat=False)
    await pg._batal_sj(klien, db, d, so)
    semula = await _titipan(db, so)
    r = await _batal(klien, d["adm"], so)
    assert r.status_code == 200, r.text
    p = await _potret(db, so, semula)
    assert (p["piutang di buku"], p["uang muka di buku pesanan"], p["titipan"]) == (0, 0, 200000), p


async def test_ongkir_sudah_dibayar_pembatalan_ditolak_dengan_langkahnya(klien, db, d):
    so, (c,) = await _gagal(klien, db, d, "Batal Sudah Dibayar")
    t = await _tagih(klien, d, c)
    n = t["rincian"][0]["nota"]
    k = await _bayar(klien, d, so, round(n["net"] + n["ppn"], 2))
    semula = await _potret(db, so)
    for h in (d["h_sales"], d["adm"]):      # diajukan maupun dibatalkan langsung
        r = await _batal(klien, h, so)
        assert r.status_code == 409 and all(x in r.text for x in (n["number"], k["number"], "Kembalikan uangnya dulu")), r.text
    assert await _potret(db, so) == semula and not (await so_kini(db, so["id"])).get("cancel_request")
    x = await klien.post(f"/api/ar-receipts/{k['id']}/void", headers=d["adm"], json={"reason": "Uang ongkir dikembalikan ke toko"})
    assert x.status_code == 200, x.text
    titipan = await _titipan(db, so)
    r = await _batal(klien, d["adm"], so)
    assert r.status_code == 200, r.text
    assert await _potret(db, so, titipan) == _bersih()


async def test_faktur_ongkir_draf_ikut_dibuang_yang_terbit_menahan(klien, db, d):
    await atur("tax.pemicu_faktur", "surat_jalan")
    so, (c,) = await _gagal(klien, db, d, "Batal Berfaktur")
    await _tagih(klien, d, c)
    draf, = [f async for f in db.tax_invoices.find({"order_id": so["id"], "status": "draf"}, {"_id": 0})]
    assert draf["trigger"] == "ongkir"
    await db.tax_invoices.update_one({"id": draf["id"]}, {"$set": {"status": "normal"}})
    titipan = await _titipan(db, so)
    semula = await _potret(db, so, titipan)
    r = await _batal(klien, d["adm"], so)
    assert r.status_code == 409 and draf["number"] in r.text and "Batalkan faktur" in r.text, r.text
    assert await _potret(db, so, titipan) == semula
    await db.tax_invoices.update_one({"id": draf["id"]}, {"$set": {"status": "draf"}})
    r = await _batal(klien, d["adm"], so)
    assert r.status_code == 200, r.text
    assert await _potret(db, so, titipan) == _bersih()


async def _sapu(db):
    """Penyapu berkala sesudah servernya menyala lagi; proses yang mati dianggap sudah cukup lama."""
    from services import niat
    lama = niat.batas_basi(niat.BASI_MENIT + 1)
    for koleksi in ("niat_transaksi", "credit_notes"):
        await db[koleksi].update_many({"gl_status": "pending"}, {"$set": {"updated_at": lama, "created_at": lama}})
    await db.sales_orders.update_many({"saga_lock.token": {"$exists": True}}, {"$set": {"saga_lock.started_at": lama}})
    await db.journal_entries.update_many({"reversed_by_entry_id": "pending"}, {"$set": {"reversed_claim_at": lama}})
    await db.order_work_locks.delete_many({})
    for _ in range(2):
        hasil = await niat.sapu()
    return hasil


@pytest.mark.parametrize("langkah", list(MATI))
async def test_server_mati_di_tengah_pembatalan(klien, db, d, monkeypatch, langkah):
    from services import so_cancel_service as scs
    so, (c,) = await _gagal(klien, db, d, f"Batal Mati {langkah}", dp=200000)
    semula = await _titipan(db, so)
    await _tagih(klien, d, c)
    modul = importlib.import_module(MATI[langkah][0])

    async def putus(*_a, **_k):
        raise ProsesMati(langkah)
    with monkeypatch.context() as m:
        m.setattr(modul, MATI[langkah][1], putus)
        with pytest.raises(ProsesMati):
            await scs.execute_cancel(so["id"], d["log"], "Pelanggan batal beli")
    hasil = await _sapu(db)
    assert await _potret(db, so, semula) == _bersih(titipan=200000), (langkah, hasil)


async def test_uang_muka_tetap_masuk_titipan_bila_server_mati_tepat_sebelum_saldonya_bertambah(klien, db, d, monkeypatch):
    """Tanpa ongkir sekali pun: dulu penanda selesainya ditulis lebih dulu, jadi uang pelanggan hilang dari titipan tanpa galat."""
    from services import ar_receipt_service, so_cancel_service as scs
    so = await pesan(klien, db, d, [(await barang(db, d, "Batal Titipan Terputus"), 100)])
    await _bayar(klien, d, so, 200000)
    semula = await _titipan(db, so)

    async def putus(*_a, **_k):
        raise ProsesMati("saldo titipan")
    with monkeypatch.context() as m:
        m.setattr(ar_receipt_service, "_adjust_deposit", putus)
        with pytest.raises(ProsesMati):
            await scs.execute_cancel(so["id"], d["log"], "Pelanggan batal beli")
    await _sapu(db)
    assert await _titipan(db, so) - semula == 200000
    assert (await so_kini(db, so["id"]))["advance_to_deposit"]["deposit_done"] is True
    # tombol atau penyapu yang datang lagi tidak menambah dua kali, walau penandanya belum sempat ditulis
    await db.sales_orders.update_one({"id": so["id"]}, {"$set": {"advance_to_deposit.deposit_done": False}})
    await ar_receipt_service.uang_muka_pesanan_batal_ke_titipan(so["id"], d["log"], "diulang")
    assert await _titipan(db, so) - semula == 200000
