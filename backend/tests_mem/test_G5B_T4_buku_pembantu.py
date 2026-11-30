"""G5-B T4 (konflik 2 gap 00 §c0; 09-DP-02, 08-DP-K8/K9) — buku pembantu uang muka per KOLAM jenis hutang, pembaca
"uang muka tersedia", penahan pindah saldo, uang muka terbuka (baris 1-1420), butir tutup buku.

Alur lewat API (UMP dibuat, diajukan, disetujui, dibayar). Fixture disisipkan langsung (dicatat sebagai fixture):
pemasok produk `sup_g5b4`, rekening `rek_g5b4`, dan SATU pemakaian `uang_muka_pemakaian` berstatus dipesan (pintu yang
membuatnya lahir di T5).
Hitungan tangan (PT KSC, belum pindah saldo uang muka pemasok):
* kolam usaha `sup_g5b4`: UMP 2.000.000 dibayar → buku pembantu dari_ump 2.000.000, sisa 2.000.000 (akun 1-1400).
* kolam biaya vendor sewa: jaminan 3.000.000 + uang muka 1.000.000 → buku pembantu 4.000.000 = saldo 1-1420 4.000.000;
  tersedia untuk dipotong = 1.000.000 (jaminan tidak).
* pemakaian dipesan 500.000 dari UMP 2.000.000 → tersedia 1.500.000; sisa untuk pengembalian kasus 1.500.000.
"""
import pytest

from core_utils import now_iso
from services import config_resolver as resolver

KSC = "ent_ksc"
JT = 1_000_000


@pytest.fixture(scope="module")
async def siap(klien, kepala_admin, db):
    await resolver.set_value("tagihan_biaya.aktif", True, scope_type="entity", scope_id=KSC, reason="uji G5-B T4")
    await db.suppliers.insert_one({"id": "sup_g5b4", "code": "SUP-G5B4", "name": "Pabrik Benang G5B4",
                                   "entity_id": KSC, "status": "active"})
    await db.bank_accounts.insert_one({"id": "rek_g5b4", "name": "Bank G5B4", "entity_id": KSC, "account_type": "bank",
                                       "cash_type": "kas_besar", "is_active": True, "opening_balance": 0})
    vid = (await klien.post("/api/expense-vendors", headers=kepala_admin, json={"name": "Sewa Kantor G5B4"})).json()["id"]

    async def ump(pihak, amount, jenis="uang_muka", bayar=True):
        r = await klien.post("/api/supplier-prepayments", headers=kepala_admin, json={
            "pihak_id": pihak, "amount": amount, "jenis": jenis, "alasan": "uji buku pembantu"})
        uid = r.json()["id"]
        await klien.post(f"/api/supplier-prepayments/{uid}/submit", headers=kepala_admin)
        await klien.post(f"/api/supplier-prepayments/{uid}/approve", headers=kepala_admin)
        if bayar:
            r = await klien.post(f"/api/supplier-prepayments/{uid}/pay", headers=kepala_admin,
                                 json={"account_id": "rek_g5b4", "txn_date": now_iso()[:10]})
            assert r.status_code == 200, r.text
        return uid
    ids = {"produk": await ump("sup_g5b4", 2 * JT), "jaminan": await ump(vid, 3 * JT, "jaminan"),
           "um_biaya": await ump(vid, JT)}
    return {"vid": vid, **ids, "ump": ump}


def _baris(sl, sid):
    return next(r for r in sl["baris"] if r["supplier_id"] == sid)


async def test_G5B_T4_U1_buku_pembantu_per_kolam(db, siap):
    from services import supplier_advance_service as sas
    usaha = await sas.subledger(KSC)
    r = _baris(usaha, "sup_g5b4")
    assert (r["dari_ump"], r["sisa"]) == (2 * JT, 2 * JT)
    assert all(x["supplier_id"] != siap["vid"] for x in usaha["baris"])          # kolam biaya tidak bercampur
    biaya = await sas.subledger(KSC, "biaya")
    assert _baris(biaya, siap["vid"])["sisa"] == 4 * JT and biaya["advance_balance_info"] == []


async def test_G5B_T4_U2_uang_muka_terbuka_baris_1420(klien, kepala_admin, db, siap):
    r = await klien.get("/api/uang-muka/terbuka", headers=kepala_admin, params={"entity_id": KSC})
    assert r.status_code == 200, r.text
    akun = {a["akun"]: a for a in r.json()["akun"]}
    assert akun["1-1420"]["saldo"] == akun["1-1420"]["daftar"] == 4 * JT and akun["1-1420"]["selisih"] == 0
    assert akun["1-1420"]["isi"] == ["vendor_biaya"]
    assert "pemasok" in akun["1-1400"]["isi"]   # PT belum pindah: uang muka pemasok produk di 1-1400


async def test_G5B_T4_U3_tersedia_fifo_tanpa_jaminan_dan_pemakaian_dipesan(db, siap):
    from services import supplier_advance_service as sas
    t = await sas.uang_muka_tersedia(KSC, siap["vid"], "biaya")
    assert t["tersedia"] == JT and [x["id"] for x in t["sumber"]] == [siap["um_biaya"]]
    t = await sas.uang_muka_tersedia(KSC, "sup_g5b4", "usaha")
    assert t["tersedia"] == 2 * JT and t["sumber"][0]["jenis"] == "ump"
    assert await sas.uang_muka_tersedia("ent_kanda", "sup_g5b4", "usaha") == {"versi": 0, "tersedia": 0, "sumber": []}
    # fixture: pemakaian 500.000 dipesan (belum terjurnal) dari UMP produk
    await db.uang_muka_pemakaian.insert_one({
        "id": "ump_pakai_g5b4", "entity_id": KSC, "pihak_id": "sup_g5b4", "ledger": "usaha", "pintu": "bayar_tagihan",
        "dokumen_nomor": "VB-UJI", "nominal": 500_000, "status": "dipesan", "gl_status": "pending",
        "sumber": [{"jenis": "ump", "id": siap["produk"], "nomor": "", "nominal": 500_000}]})
    t = await sas.uang_muka_tersedia(KSC, "sup_g5b4", "usaha")
    assert t["tersedia"] == 1_500_000 and t["sumber"][0]["dipakai"] == 500_000
    assert await sas.sisa_pemasok(KSC, "sup_g5b4") == 1_500_000
    assert sas.bagi_fifo(t["sumber"], 1_000_000) == [{"jenis": "ump", "id": siap["produk"],
                                                      "nomor": t["sumber"][0]["nomor"], "nominal": 1_000_000}]
    with pytest.raises(ValueError):
        sas.bagi_fifo(t["sumber"], 1_600_000)
    # pemakaian dipesan = penahan pindah saldo; tidak mengubah buku pembantu terjurnal
    hasil = await sas.bacaan_pindah(KSC)
    assert any(p["jenis"] == "pemakaian_tertunda" for p in hasil["penahan"]), hasil["penahan"]
    assert _baris(hasil, "sup_g5b4")["sisa"] == 2 * JT
    await db.uang_muka_pemakaian.delete_one({"id": "ump_pakai_g5b4"})


async def test_G5B_T4_U3b_kas_lebih_bayar_lama_tanpa_gl_status_tetap_uang_muka(db, siap):
    """Review S5 (R-S5-01) memakai kas `ap_advance` lama tanpa `gl_status` (sebelum PK-20) — tetap sumber uang muka
    seperti di BASIS; kas yang jurnalnya `failed`/`pending` belum (belum ada Dr akun uang muka).
    Fixture: tagihan lunas `vb_g5b4_lama` (tanpa `ap_ledger` = usaha) + tiga kas `ap_advance` 100.000."""
    from services import supplier_advance_service as sas
    await db.suppliers.insert_one({"id": "sup_g5b4_lama", "code": "SUP-G5B4L", "name": "Pemasok Lama G5B4",
                                   "entity_id": KSC, "status": "active"})
    await db.vendor_bills.insert_one({"id": "vb_g5b4_lama", "bill_number": "VB-G5B4L", "entity_id": KSC,
                                      "supplier_id": "sup_g5b4_lama", "status": "paid", "grand_total": 500_000,
                                      "amount_paid": 500_000})
    for cid, gl in (("kas_g5b4_lama", None), ("kas_g5b4_gagal", "failed"), ("kas_g5b4_tunda", "pending")):
        doc = {"id": cid, "number": cid.upper(), "direction": "out", "amount": 100_000, "entity_id": KSC,
               "ref_type": "ap_advance", "ref_id": "vb_g5b4_lama", "txn_date": "2026-11-01", "status": "posted"}
        if gl:
            doc["gl_status"] = gl
        await db.cash_transactions.insert_one(doc)
    t = await sas.uang_muka_tersedia(KSC, "sup_g5b4_lama", "usaha")
    assert t["tersedia"] == 100_000 and [s["id"] for s in t["sumber"]] == ["kas_g5b4_lama"], t


async def test_G5B_T4_U4_jurnal_ump_dikenali_kolam_usaha_saja(db, siap):
    from services import gl_service as gl
    for key, harap in (("produk", True), ("jaminan", False)):
        u = await db.supplier_prepayments.find_one({"id": siap[key]}, {"_id": 0})
        je = await db.journal_entries.find_one({"source_type": "cash_transaction",
                                                "source_id": u["pembayaran"]["cash_txn_id"]}, {"_id": 0})
        assert await gl.jurnal_uang_muka_pemasok(je) is harap, key


async def test_G5B_T4_U5_ump_jurnal_gagal_menahan_pindah_saldo(klien, kepala_admin, db, siap, paksa_jurnal_gagal):
    from services import supplier_advance_service as sas
    uid = await siap["ump"]("sup_g5b4", 700_000, bayar=False)
    async with paksa_jurnal_gagal("sisip", entity_id=KSC, source_type="cash_transaction"):
        r = await klien.post(f"/api/supplier-prepayments/{uid}/pay", headers=kepala_admin,
                             json={"account_id": "rek_g5b4", "txn_date": now_iso()[:10]})
    assert r.status_code == 200 and r.json()["gl_status"] == "failed", r.text
    pen = await sas.penahan(KSC)
    assert any(p["jenis"] == "ump_tertunda" for p in pen), pen
    assert _baris(await sas.subledger(KSC), "sup_g5b4")["sisa"] == 2 * JT     # belum terjurnal → belum dihitung
    t = await sas.uang_muka_tersedia(KSC, "sup_g5b4", "usaha")
    assert t["tersedia"] == 2 * JT   # sumber tanpa jurnal tidak boleh dipotong


async def test_G5B_T4_U6_butir_tutup_buku_menyebut_ump_belum_dibayar(db, siap):
    from services import closing_checklist as ceklis
    from services.book_date import tanggal_buku
    uid = await siap["ump"]("sup_g5b4", 300_000, bayar=False)
    c = await ceklis.build("month", tanggal_buku()[:7], KSC)
    it = next(x for x in c["items"] if x["key"] == "uang_muka_cocok")
    nomor = (await db.supplier_prepayments.find_one({"id": uid}))["number"]
    assert "belum dibayar" in it["detail"] and nomor in it["rincian"]["uang_muka_pemasok_belum_dibayar"]["nomor"]
    assert any(a["akun"] == "1-1420" for a in it["rincian"]["akun"])
