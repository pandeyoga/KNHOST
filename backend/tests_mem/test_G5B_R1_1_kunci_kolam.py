"""G5-B putaran perbaikan 1 — butir 1 (tinjauan T4 Critical / T6 I6-4): kunci kolam uang muka untuk PEMAKAIAN PERTAMA.

Dulu dokumen kunci kolam lahir lewat `insert_one({"id": kunci})` yang mengandalkan indeks unik `uang_muka_kunci.id` —
padahal indeks itu baru dibuat pada start berikutnya SESUDAH koleksinya ada. Dua pemakai pertama sebuah kolam baru
(versi 0) sama-sama menang (probe P2 tinjauan: dua tagihan 800.000 memotong UMP 1.000.000 → 1.600.000 terpakai).

Sekarang:
* `uang_muka_kunci.id` dan `uang_muka_pemakaian.id` = indeks wajib (`REQUIRED_UNIQUE_INDEXES`, dibuat saat aplikasi mulai,
  koleksi kosong pun); data kembar → start ditolak dengan kueri pencari (mode `enforce`), bukan diam.
* dokumen kunci kolam ber-`_id` = kunci kolam, jadi sisipan kedua kolam yang sama ditolak Mongo walau indeks belum ada.

Fixture disisipkan langsung: pemasok `sup_r11*`, rekening `rek_r11`, tagihan terposting `vb_r11_*`. UMP lewat API.
Hitungan tangan U3: UMP 1.000.000; tagihan A & B masing-masing 800.000 dibayar kas 0 → yang pertama terpotong 800.000;
yang kedua (menilai sebelum yang pertama selesai) 409 tanpa uang bergerak; tersedia 200.000.
"""
import pytest

from core_utils import now_iso
from pembantu import jumlah

KSC = "ent_ksc"
JT = 1_000_000


@pytest.fixture(scope="module")
async def siap(klien, kepala_admin, db):
    await db.bank_accounts.insert_one({"id": "rek_r11", "name": "Bank R11", "entity_id": KSC, "account_type": "bank",
                                       "cash_type": "kas_besar", "is_active": True, "opening_balance": 0})

    async def pemasok(sid):
        await db.suppliers.insert_one({"id": sid, "code": sid.upper(), "name": f"Pemasok {sid}", "entity_id": KSC,
                                       "status": "active"})

    async def ump(pihak, amount):
        r = await klien.post("/api/supplier-prepayments", headers=kepala_admin, json={
            "pihak_id": pihak, "amount": amount, "alasan": "uji kunci kolam pertama"})
        uid = r.json()["id"]
        await klien.post(f"/api/supplier-prepayments/{uid}/submit", headers=kepala_admin)
        await klien.post(f"/api/supplier-prepayments/{uid}/approve", headers=kepala_admin)
        r = await klien.post(f"/api/supplier-prepayments/{uid}/pay", headers=kepala_admin,
                             json={"account_id": "rek_r11", "txn_date": now_iso()[:10]})
        assert r.status_code == 200, r.text
        return uid

    async def tagihan(bid, total, sup):
        await db.vendor_bills.insert_one({"id": bid, "bill_number": bid.upper(), "entity_id": KSC, "status": "posted",
                                          "supplier_id": sup, "supplier_name": f"Pemasok {sup}", "grand_total": total,
                                          "amount_paid": 0, "payments": [], "po_id": "", "bill_date": now_iso()[:10],
                                          "bill_type": "", "created_at": now_iso()})
        return bid
    return {"pemasok": pemasok, "ump": ump, "tagihan": tagihan}


def _bayar(amount):
    return {"amount": amount, "paid_at": now_iso()[:10], "bank_account_id": "rek_r11"}


async def test_G5B_R1_1_U1_indeks_wajib_kunci_dan_pemakaian_sejak_mulai(db):
    import indexes
    wajib = {(x["collection"], x["name"]) for x in indexes.REQUIRED_UNIQUE_INDEXES}
    assert {("uang_muka_kunci", "uq_id"), ("uang_muka_pemakaian", "uq_id")} <= wajib
    for coll in ("uang_muka_kunci", "uang_muka_pemakaian"):
        info = await db[coll].index_information()          # aplikasi sudah mulai (lifespan), koleksi belum dipakai
        assert info.get("uq_id", {}).get("unique") is True, (coll, info)


async def test_G5B_R1_1_U2_sisipan_pertama_kolam_satu_pemenang_walau_tanpa_indeks(db):
    from services import supplier_advance_service as sas
    await db.uang_muka_kunci.drop_index("uq_id")            # jendela "belum ada indeks" (mis. mode warn)
    try:
        a = await sas.naikkan_versi("ent_r11", "p_r11", "usaha", 0)
        b = await sas.naikkan_versi("ent_r11", "p_r11", "usaha", 0)
        assert (a, b) == (True, False)
        assert await jumlah("uang_muka_kunci", {"id": "ent_r11|p_r11|usaha"}) == 1
        assert await sas.versi_kolam("ent_r11", "p_r11", "usaha") == 1
    finally:
        import indexes
        await indexes.ensure_required_indexes()


async def test_G5B_R1_1_U3_balapan_dua_tagihan_kolam_baru_tanpa_tambalan(klien, kepala_admin, db, siap, monkeypatch):
    """Tanpa menambal `naikkan_versi`: tagihan A menilai (versi 0 dibaca), tagihan B dibayar penuh dari uang muka di
    sela, lalu A melanjutkan → 409, tidak ada pemakaian melebihi saldo."""
    from services import ap_payment_service as aps
    from services import supplier_advance_service as sas
    await siap["pemasok"]("sup_r11")
    await siap["ump"]("sup_r11", JT)
    assert await sas.versi_kolam(KSC, "sup_r11", "usaha") == 0
    a = await siap["tagihan"]("vb_r11_a", 800_000, "sup_r11")
    b = await siap["tagihan"]("vb_r11_b", 800_000, "sup_r11")
    asli = aps._plan_vendor_bill
    sela = {}

    async def _plan_lalu_sela(bill, *a_, **kw):
        plan = await asli(bill, *a_, **kw)
        if bill["id"] == a and "b" not in sela:
            sela["b"] = await aps.pay_payable(kind="vendor_bill", target_id=b, actor={"id": "u_r11", "name": "Uji B"},
                                              amount=0, paid_at=now_iso()[:10], bank_account_id="",
                                              idempotency_key="r11-b")
        return plan
    monkeypatch.setattr(aps, "_plan_vendor_bill", _plan_lalu_sela)
    r = await klien.post(f"/api/vendor-bills/{a}/pay", headers=kepala_admin, json=_bayar(0))
    monkeypatch.undo()
    assert r.status_code == 409 and "Muat ulang" in r.text, r.text
    hidup = [p async for p in db.uang_muka_pemakaian.find({"pihak_id": "sup_r11",
                                                           "status": {"$in": ["dipesan", "diterapkan"]}}, {"_id": 0})]
    assert [(p["dokumen_id"], p["nominal"]) for p in hidup] == [(b, 800_000)]
    assert (await db.vendor_bills.find_one({"id": a}, {"_id": 0}))["amount_paid"] == 0
    assert (await sas.uang_muka_tersedia(KSC, "sup_r11", "usaha"))["tersedia"] == 200_000


async def test_G5B_R1_1_U4_kunci_kembar_dilaporkan_saat_mulai(db):
    import indexes
    await db.uang_muka_kunci.drop_index("uq_id")
    await db.uang_muka_kunci.insert_many([{"_id": "kembar_1", "id": "ent_r11|kembar|usaha", "versi": 1},
                                          {"_id": "kembar_2", "id": "ent_r11|kembar|usaha", "versi": 1}])
    try:
        diffs = [d for d in await indexes.required_index_diffs() if d["collection"] == "uang_muka_kunci"]
        assert len(diffs) == 1 and diffs[0]["name"] == "uq_id", diffs
        pesan = indexes.required_index_message(diffs)
        assert "uang_muka_kunci.uq_id" in pesan and "db.uang_muka_kunci.aggregate" in pesan
    finally:
        await db.uang_muka_kunci.delete_many({"_id": {"$in": ["kembar_1", "kembar_2"]}})
        try:   # mongomock meninggalkan entri indeks non-unik dari pembuatan yang gagal (Mongo asli tidak)
            await db.uang_muka_kunci.drop_index("uq_id")
        except Exception:  # noqa: BLE001
            pass
        await indexes.ensure_required_indexes()
    assert (await db.uang_muka_kunci.index_information())["uq_id"]["unique"] is True
