"""G5 perbaikan akhir — butir 4 (M6-2, T5 M1; probe P3/P4 peninjau uang muka, diangkat apa adanya + pemeriksaan tambahan).

P3 (M6-2) — `contra_bon_service.add_deduction` kalah CAS kunci kolam → potongan dicabut lewat `_save` utuh BERSYARAT versi
     kontrabon. Bila kontrabon diubah orang lain di sela (mis. rekan menambah potongan lain / mengajukan), pencabutan gagal
     `ContraBonConflict` dan potongan uang muka TETAP tersimpan, padahal pemenang kunci kolam sudah memakai uang muka yang
     sama → Σ pemakaian > sumber (kolam terlampaui). Balapan disimulasikan di dalam `naikkan_versi`: pemenang (pemakaian
     1.000.000 dari UMP yang sama, sudah membaca sebelum potongan kontrabon tersimpan) menaikkan versi lebih dulu, lalu versi
     kontrabon dinaikkan pengubah lain.
     Harapan aman: kalah CAS → potongan kontrabon tidak tertinggal (Σ pemakaian UMP ≤ 1.000.000).

P4 (T5 M1) — `ap_payment_service._apply_allocations` menyimpan `allocations.{i}.applied_at` SEBELUM `_ump.terapkan`.
     Proses mati di antaranya (disimulasikan: `terapkan` melempar sekali) → `resume` melewati alokasi itu; pemakaian tetap
     `dipesan`, jurnal potongan tidak pernah terbit, tagihan lunas.
     Harapan aman: sesudah resume pemakaian `diterapkan` + jurnal potongan terbit (atau tampil di Posting Gagal).
P4b — data lama: niat ber-`applied_at` dengan pemakaian masih `dipesan` (urutan lama) → lanjutan menerapkannya.

    python -m pytest backend/tests_mem/test_G5F_4_kolam_minor.py -n 0 -q -p no:cacheprovider
"""
import pytest

from core_utils import now_iso
from services.book_date import tanggal_buku

pytestmark = pytest.mark.anyio
KSC = "ent_ksc"
HARI_INI = tanggal_buku()
JT = 1_000_000


def _tagihan(bid, sup, total=JT):
    return {"id": bid, "bill_number": bid.upper(), "entity_id": KSC, "status": "posted", "supplier_id": sup,
            "supplier_name": f"Pemasok {sup}", "grand_total": float(total), "amount_paid": 0.0, "payments": [],
            "po_id": "", "bill_date": HARI_INI, "bill_type": "", "created_at": now_iso(), "timeline": []}


@pytest.fixture(scope="module")
async def siap(klien, kepala_admin, db):
    from services import amendment_service
    await amendment_service.ensure_reasons()
    for sid in ("sup_pk3", "sup_pk4"):
        await db.suppliers.insert_one({"id": sid, "code": sid.upper(), "name": f"Pemasok {sid}", "entity_id": KSC,
                                       "status": "active", "advance_balance": 0.0, "payment_term_code": "NET30"})
    await db.bank_accounts.insert_one({"id": "rek_pk", "name": "Bank PK", "entity_id": KSC, "account_type": "bank",
                                       "cash_type": "kas_besar", "is_active": True, "opening_balance": 0})

    async def ump(amount, pihak):
        r = await klien.post("/api/supplier-prepayments", headers=kepala_admin, json={
            "pihak_id": pihak, "amount": amount, "alasan": "probe kolam uang muka"})
        uid = r.json()["id"]
        await klien.post(f"/api/supplier-prepayments/{uid}/submit", headers=kepala_admin)
        await klien.post(f"/api/supplier-prepayments/{uid}/approve", headers=kepala_admin)
        r = await klien.post(f"/api/supplier-prepayments/{uid}/pay", headers=kepala_admin,
                             json={"account_id": "rek_pk", "txn_date": HARI_INI})
        assert r.status_code == 200, r.text
        return uid
    return {"ump": ump}


async def test_P3_kalah_kunci_kolam_kontrabon_berubah_potongan_tertinggal(klien, kepala_admin, db, siap, monkeypatch):
    from services import contra_bon_service as cbs
    from services import supplier_advance_service as sas
    uid = await siap["ump"](JT, "sup_pk3")
    await db.vendor_bills.insert_one(_tagihan("vb_pk3_c", "sup_pk3"))
    cb = await cbs.create({"supplier_id": "sup_pk3", "entity_id": KSC, "bills": [{"bill_id": "vb_pk3_c"}]},
                          {"id": "u1", "name": "Finance A"})
    asli = sas.naikkan_versi
    keadaan = {"pertama": True}

    async def balapan(ent, pihak, ledger, versi):
        if keadaan["pertama"]:
            keadaan["pertama"] = False
            # Pemenang: pemakaian bayar tagihan lain 1.000.000 dari UMP yang sama (menilai SEBELUM potongan kontrabon
            # tersimpan) menaikkan versi kolam lebih dulu.
            await db.uang_muka_pemakaian.insert_one({
                "id": "ump_probe_pemenang", "entity_id": KSC, "pihak_id": "sup_pk3", "pihak_nama": "x", "ledger": "usaha",
                "pintu": "bayar_tagihan", "dokumen_jenis": "vendor_bill", "dokumen_id": "vb_lain", "dokumen_nomor": "VB-LAIN",
                "nominal": float(JT), "sumber": [{"jenis": "ump", "id": uid, "nomor": "", "nominal": float(JT)}],
                "status": "diterapkan", "gl_status": "pending", "created_at": now_iso()})
            assert await asli(ent, pihak, ledger, versi)
            # Pengubah lain menyimpan kontrabon yang sama di sela (versi dokumen naik).
            await db.contra_bons.update_one({"id": cb["id"]}, {"$inc": {"version": 1}})
        return await asli(ent, pihak, ledger, versi)
    monkeypatch.setattr(sas, "naikkan_versi", balapan)
    with pytest.raises(Exception) as ei:
        await cbs.add_deduction(cb["id"], {"kind": "supplier_advance", "ref_id": uid, "amount": JT},
                                {"id": "u2", "name": "Finance B"})
    sisa_pot = [d for d in (await db.contra_bons.find_one({"id": cb["id"]}, {"_id": 0}))["deductions"]
                if d.get("kind") == "supplier_advance"]
    total = sum(d["amount"] for d in sisa_pot) + JT
    assert total <= JT, (f"409 '{getattr(ei.value, 'detail', ei.value)}' tetapi potongan uang muka tertinggal di kontrabon "
                         f"→ Σ pemakaian UMP {total:,.0f} > 1.000.000")
    assert "dipakai dokumen lain" in str(getattr(ei.value, "detail", ei.value))
    doc = await db.contra_bons.find_one({"id": cb["id"]}, {"_id": 0})
    assert doc["totals"]["deductions_total"] == 0, doc["totals"]
    assert doc["timeline"][-1]["label"] == "Potongan uang muka dicabut", doc["timeline"][-1]


async def test_P4_mati_antara_applied_at_dan_terapkan(klien, kepala_admin, db, siap, monkeypatch):
    from services import ap_payment_service as aps
    from services import uang_muka_pemakaian_service as ump
    await siap["ump"](JT, "sup_pk4")
    await db.vendor_bills.insert_one(_tagihan("vb_pk4", "sup_pk4", 600_000))
    asli = ump.terapkan
    keadaan = {"pertama": True}

    async def mati(pid, **kw):
        if keadaan["pertama"]:
            keadaan["pertama"] = False
            raise RuntimeError("proses mati (simulasi)")
        return await asli(pid, **kw)
    monkeypatch.setattr(ump, "terapkan", mati)
    with pytest.raises(Exception):
        await aps.pay_payable(kind="vendor_bill", target_id="vb_pk4", actor={"id": "u1", "name": "Finance A"},
                              amount=0, paid_at=HARI_INI, bank_account_id="rek_pk", idempotency_key="pk4")
    niat = await db.ap_payment_intents.find_one({"target_id": "vb_pk4"}, {"_id": 0})
    await aps.resume(niat["id"], {"id": "u1", "name": "Finance A"})
    p = await db.uang_muka_pemakaian.find_one({"dokumen_id": "vb_pk4"}, {"_id": 0})
    bill = await db.vendor_bills.find_one({"id": "vb_pk4"}, {"_id": 0})
    je = await db.journal_entries.find_one({"source_type": "uang_muka_pemakaian", "source_id": p["id"]}, {"_id": 0})
    gagal = await db.uang_muka_pemakaian.count_documents({"id": p["id"], "gl_status": "failed", "status": "diterapkan"})
    assert je is not None or gagal, (f"tagihan {bill['status']} (dibayar {bill['amount_paid']:,.0f}) tetapi pemakaian "
                                     f"{p['status']}/{p['gl_status']} tanpa jurnal & tidak di Posting Gagal")
    assert p["status"] == "diterapkan" and bill["status"] == "paid"


async def test_P4b_data_lama_applied_at_tanpa_terapkan_diteruskan(klien, kepala_admin, db, siap):
    from services import ap_payment_service as aps
    await db.vendor_bills.insert_one(_tagihan("vb_pk4b", "sup_pk4", 300_000))
    await aps.pay_payable(kind="vendor_bill", target_id="vb_pk4b", actor={"id": "u1", "name": "Finance A"},
                          amount=0, paid_at=HARI_INI, bank_account_id="rek_pk", idempotency_key="pk4b")
    p = await db.uang_muka_pemakaian.find_one({"dokumen_id": "vb_pk4b"}, {"_id": 0})
    niat = await db.ap_payment_intents.find_one({"target_id": "vb_pk4b"}, {"_id": 0})
    assert all(a.get("applied_at") for a in niat["allocations"])
    # keadaan urutan lama: applied_at tertulis, pemakaian belum diterapkan & tanpa jurnal, niat berhenti di langkah alokasi
    await db.uang_muka_pemakaian.update_one({"id": p["id"]}, {"$set": {"status": "dipesan", "gl_status": "pending"}})
    await db.journal_entries.delete_many({"source_type": "uang_muka_pemakaian", "source_id": p["id"]})
    await db.ap_payment_intents.update_one({"id": niat["id"]}, {"$set": {"status": "pending", "step": "intent"}})
    await aps.resume(niat["id"], {"id": "u1", "name": "Finance A"})
    p = await db.uang_muka_pemakaian.find_one({"id": p["id"]}, {"_id": 0})
    je = await db.journal_entries.find_one({"source_type": "uang_muka_pemakaian", "source_id": p["id"]}, {"_id": 0})
    assert p["status"] == "diterapkan" and je is not None, p
