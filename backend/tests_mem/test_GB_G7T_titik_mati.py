"""G7-T — titik mati di tiap tulisan, versi cepat di database tiruan (versi `kill -9` + MongoDB asli: `scripts/uji_mati/`).

Tiap alur dijalankan sekali utuh untuk menghitung tulisannya, lalu diulang dengan "proses mati" tepat sebelum tulisan ke-k:
semua tulisan sesudahnya ikut gagal, jadi `finally`/kompensasi juga tidak sempat jalan. Kunci dan niatnya dituakan 11 menit,
penyapu dijalankan, dan hasilnya wajib sama dengan yang utuh ATAU belum terjadi sama sekali; mengulang tidak menggandakan.

Cara `beku`: prosesnya tidak mati, hanya berhenti tepat sebelum tulisan ke-k selama 11 menit, lalu bangun SESUDAH penyapu
selesai. Yang ia tulis sesudah bangun tidak boleh mengubah hasil penyapu."""
from __future__ import annotations

import asyncio
import uuid
from datetime import datetime, timedelta, timezone

import mongomock_motor
import pytest

from core_utils import now_iso
from idempotency import TTL_DAYS
from services import config_resolver as resolver
from test_MK0_makloon_cepat import rantai  # noqa: F401

pytestmark = pytest.mark.anyio
KSC, BANK = "ent_ksc", "rek_g7tm"
TULIS = ("insert_one", "insert_many", "update_one", "update_many", "delete_one", "delete_many", "replace_one",
         "find_one_and_update", "find_one_and_replace", "find_one_and_delete", "bulk_write")
ABAIKAN = {"audit_logs", "notifications", "sessions", "activity_logs", "turn_marks", "customer_balances", "doc_events"}


class Mati(BaseException):
    """Bukan `Exception`: tidak tertangkap `except Exception` mana pun."""


def _mesin(monkeypatch, cara):
    s = {"cara": cara, "aktif": False, "n": 0, "k": 0}
    for nama in TULIS:
        asli = getattr(mongomock_motor.AsyncMongoMockCollection, nama)

        async def bungkus(self, *a, _asli=asli, **kw):
            if s["aktif"] and self.name not in ABAIKAN:
                s["n"] += 1
                if s["k"] and s["n"] >= s["k"]:
                    if s["cara"] == "mati" or "berhenti" not in s:   # beku hanya lewat `sampai_titik`
                        raise Mati()
                    s["aktif"] = False   # tulisan penyapu dan tulisan sesudah bangun tidak ditahan lagi
                    s["berhenti"].set()
                    await s["bangun"].wait()
            return await _asli(self, *a, **kw)
        monkeypatch.setattr(mongomock_motor.AsyncMongoMockCollection, nama, bungkus)
    return s


@pytest.fixture(params=["mati", "beku"])
def mesin(monkeypatch, request):
    """Untuk uji lewat `sampai_titik` / `_tiap_titik`: tiap titik diulang dengan cara mati dan cara beku."""
    return _mesin(monkeypatch, request.param)


@pytest.fixture
def mesin_mati(monkeypatch):
    """Untuk uji yang mematikan sendiri di satu titik."""
    return _mesin(monkeypatch, "mati")


async def _tuakan(db):
    """Semua kunci, niat, dan status antara dianggap dimulai 11 menit lalu."""
    lalu = (datetime.now(timezone.utc) - timedelta(minutes=11)).isoformat()
    from routers.saga_locks import LOCKED_COLLECTIONS
    for c in {*LOCKED_COLLECTIONS, "cash_transactions"}:
        await db[c].update_many({"saga_lock": {"$exists": True}}, {"$set": {"saga_lock.started_at": lalu}})
        await db[c].update_many({"saga_lock.sejak": {"$exists": True}}, {"$set": {"saga_lock.sejak": lalu}})   # ditulis detak
    await db.cash_transactions.update_many({}, {"$set": {"updated_at": lalu, "created_at": lalu}})
    await db.supplier_prepayments.update_many({}, {"$set": {"updated_at": lalu}})
    await db.journal_entries.update_many({"reversed_claim_at": {"$exists": True}}, {"$set": {"reversed_claim_at": lalu}})
    await db.niat_transaksi.update_many({}, {"$set": {"updated_at": lalu, "created_at": lalu}})
    for c in ("ar_receipts", "roll_corrections", "makloon_orders"):
        await db[c].update_many({}, {"$set": {"updated_at": lalu, "created_at": lalu}})
    await db.inventory_rolls.update_many({"correction_op": {"$ne": None}}, {"$set": {"correction_op.at": lalu}})
    async for od in db.special_orders.find({"fulfillment_locks": {"$exists": True}}, {"id": 1, "fulfillment_locks": 1}):   # aslinya 2 menit
        await db.special_orders.update_one({"id": od["id"]}, {"$set": {f"fulfillment_locks.{k}.at": lalu for k in od["fulfillment_locks"]}} if od[
            "fulfillment_locks"] else {"$unset": {"fulfillment_locks": ""}})
    await db.material_reservation_locks.update_many({}, {"$set": {"exp": 0}})   # aslinya kedaluwarsa sesudah 60 detik
    await db.order_work_locks.update_many({}, {"$set": {"sampai": lalu}})        # idem; uang masuk kini memegang kunci pesanan (G6-B)
    await db.idempotency_keys.update_many({"status": "in_progress"}, {"$set": {
        "created_at": lalu, "expires_at": datetime.now(timezone.utc) + timedelta(days=TTL_DAYS, minutes=-11)}})


def _bekukan_jam():
    """Pegangan yang sedang dipegang tidak berdetak selama 11 menit, dan tidak berdetak lagi selama uji ini menunggu. Antrean di memori
    (`pembagian._giliran`) milik proses yang beku; yang meneruskan adalah proses lain dengan memorinya sendiri."""
    from services import pegangan, pembagian
    pembagian._giliran.clear()
    for lk in list(pegangan._semua):
        for p in lk.isi:
            p.mono, p.jam, p.lahir = p.mono - 660, p.jam - 660, p.lahir - pegangan.DETAK_PALING_LAMA


async def sampai_titik(mesin, jalan):
    """Jalankan `jalan` sampai titiknya. → tugas yang sedang beku (bangunkan dengan `bangunkan`), atau None bila mati."""
    if mesin["cara"] == "mati":
        await jalan
        return None
    mesin.update(berhenti=asyncio.Event(), bangun=asyncio.Event())
    tugas, berhenti = asyncio.create_task(jalan), asyncio.create_task(mesin["berhenti"].wait())
    await asyncio.wait({tugas, berhenti}, return_when=asyncio.FIRST_COMPLETED)
    berhenti.cancel()
    _bekukan_jam()
    return tugas


async def bangunkan(mesin, tugas):
    mesin["bangun"].set()
    return await tugas


async def _tiap_titik(db, klien, h, mesin, siapkan, aksi, lihat):
    from services import niat

    async def kirim(c, k=0):
        jalur, isi, *kunci = aksi(c)
        mesin.update(aktif=True, n=0, k=k)
        try:
            for _ in range(2):   # "terputus, periksa dulu" → dikirim sekali lagi
                r = await klien.post(jalur, headers={**h, **({"Idempotency-Key": kunci[0]} if kunci else {})}, json=isi)
                if "IDEMPOTENT_STALE" not in r.text:
                    break
            return r.status_code, r.text
        except BaseException as exc:  # noqa: BLE001 — proses mati
            return 0, repr(exc)
        finally:
            mesin.update(aktif=False)
    c = await siapkan()
    belum = await lihat(c)
    st, teks = await kirim(c)
    assert st == 200, teks
    utuh, banyak = await lihat(c), mesin["n"]
    assert utuh != belum and banyak >= 3
    rusak = []
    for k in range(1, banyak + 1):
        c = await siapkan()
        beku = await sampai_titik(mesin, kirim(c, k))
        await _tuakan(db)
        await niat.sapu()
        sesudah = await lihat(c)
        if beku:
            bangun = (await bangunkan(mesin, beku))[0]
            if await lihat(c) != sesudah and (sesudah == utuh or await lihat(c) != utuh):
                rusak.append((k, sesudah, f"bangun={bangun}", await lihat(c)))
                continue
            sesudah = await lihat(c)
        st, teks = await kirim(c)          # orangnya menekan lagi
        akhir = await lihat(c)
        if sesudah not in (utuh, belum) or akhir != utuh:
            rusak.append((k, sesudah, st, teks[:120], akhir))
    assert not rusak, f"{len(rusak)} dari {banyak} titik; utuh={utuh}\n" + "\n".join(map(str, rusak))


@pytest.fixture(scope="module")
async def dunia(db):
    await resolver.set_value("tagihan_biaya.aktif", True, scope_type="entity", scope_id=KSC, reason="uji G7-T")
    await db.bank_accounts.insert_one({"id": BANK, "name": "Bank G7T", "entity_id": KSC, "account_type": "bank", "cash_type": "kas_besar",
                                       "is_active": True, "status": "active", "opening_balance": 0, "created_at": now_iso()})
    await db.suppliers.insert_one({"id": "sup_g7tm", "code": "SUP-G7TM", "name": "Pemasok G7T", "entity_id": KSC, "status": "active",
                                   "is_active": True, "advance_balance": 0, "created_at": now_iso()})
    await db.warehouses.insert_one({"id": "wh_g7tm", "code": "G7TM", "name": "Gudang G7T", "roles": ["storage"], "sharing_mode": "shared",
                                    "entity_ids": [], "active": True, "is_active": True, "zones": [], "created_at": now_iso()})
    await db.products.insert_one({"id": "prd_g7tm", "sku": "G7TM-GREY", "name": "Grey G7T", "stage": "grey", "fabric_type": "woven",
                                  "base_unit": "yard", "status": "active", "lifecycle": "produksi", "grade": "A", "created_at": now_iso()})


async def test_KB11_realisasi_pr_satu_po(klien, kepala_admin, db, dunia, mesin):
    async def siapkan():
        r = await klien.post("/api/purchase-requisitions", headers=kepala_admin, json={
            "items": [{"product_id": "prd_g7tm", "quantity": 100, "unit": "yard", "est_price": 10_000, "qty_rolls": 2}],
            "warehouse_id": "wh_g7tm", "entity_id": KSC, "reason": "uji G7-T", "route_reason": "uji G7-T", "submit_now": True})
        assert r.status_code == 200, r.text
        if r.json()["status"] != "approved":
            await klien.post(f"/api/purchase-requisitions/{r.json()['id']}/approve", headers=kepala_admin, json={})
        return r.json()["id"]

    async def lihat(c):
        p = await db.purchase_requisitions.find_one({"id": c})
        pos = await db.purchase_orders.find({"pr_ids": c}).to_list(None)
        return (p["status"], "saga_lock" in p, [(i.get("realized_qty") or 0, len(i.get("realizations") or [])) for i in p["items"]],
                len(pos), await db.wms_tasks.count_documents({"po_id": {"$in": [x["id"] for x in pos]}}))
    await _tiap_titik(db, klien, kepala_admin, mesin, siapkan,
                      lambda c: ("/api/purchase-requisitions/realize-many", {"pr_refs": [{"pr_id": c}], "supplier_id": "sup_g7tm", "warehouse_id": "wh_g7tm"}), lihat)


async def test_KB11_realisasi_pr_satu_order_makloon(klien, kepala_admin, db, mesin, monkeypatch):
    """Permintaan milik pesanan khusus: satu order makloon, dan pesanannya ikut mencatat order itu."""
    from pembantu_g1h import buat_dunia, pesanan, tanpa_rujukan_roll, warna
    from services import special_order_fulfillment as ful
    tanpa_rujukan_roll(monkeypatch)
    d = await buat_dunia(db)

    async def siapkan():
        od = await pesanan(db, d, await warna(db, d))
        pr = await ful.ensure_pr(od, (await ful.needs(od))[0], "makloon", {"name": "Uji"}, d["wh"])
        await db.purchase_requisitions.update_one({"id": pr["id"]}, {"$set": {"status": "approved"}})
        return pr["id"], od["id"]

    async def lihat(c):
        p, od = await db.purchase_requisitions.find_one({"id": c[0]}), await db.special_orders.find_one({"id": c[1]})
        ids = [x["id"] async for x in db.makloon_orders.find({"pr_id": c[0]})]
        st = next(iter((od.get("fulfillment") or {}).values()), {})
        return ("saga_lock" in p, [(i.get("realized_qty") or 0, [r["ref_id"] in ids for r in i.get("realizations") or []]) for i in p["items"]],
                len(ids), od["status"], [x["id"] in ids for x in st.get("docs") or []],
                sorted([(m["status"], m.get("ref_id") in ids) async for m in db.material_reservations.find({"$or": [
                    {"pr_id": c[0]}, {"ref_id": {"$in": ids}}]})]) if ids else [])
    await _tiap_titik(db, klien, kepala_admin, mesin, siapkan,
                      lambda c: (f"/api/purchase-requisitions/{c[0]}/realize-makloon", {"line_no": 1, "payload": {}}), lihat)


async def test_KB08_bayar_uang_muka_pemasok_satu_kas(klien, kepala_admin, db, dunia, mesin):
    async def siapkan():
        sup = f"sup_{uuid.uuid4().hex[:8]}"   # pemasok sendiri: uang muka yang sama ke pemasok yang sama menunggu orang
        await db.suppliers.insert_one({"id": sup, "code": sup.upper(), "name": "Pemasok G7T", "entity_id": KSC, "status": "active",
                                       "is_active": True, "advance_balance": 0, "created_at": now_iso()})
        r = await klien.post("/api/supplier-prepayments", headers=kepala_admin, json={
            "pihak_jenis": "pemasok", "pihak_id": sup, "amount": 70_000, "alasan": "uji G7-T"})
        assert r.status_code == 200, r.text
        i = r.json()["id"]
        await klien.post(f"/api/supplier-prepayments/{i}/submit", headers=kepala_admin)
        r = await klien.post(f"/api/supplier-prepayments/{i}/approve", headers=kepala_admin)
        assert r.json()["status"] == "approved", r.text
        return i

    async def lihat(c):
        d = await db.supplier_prepayments.find_one({"id": c})
        kas = await db.cash_transactions.find({"ref_id": c}).to_list(None)
        je = await db.journal_entries.find({"source_id": {"$in": [k["id"] for k in kas]}}).to_list(None)
        return (d["status"], "saga_lock" in d, [(k["amount"], k["gl_status"]) for k in kas], [j["total_debit"] for j in je],
                (await db.suppliers.find_one({"id": d["pihak_id"]})).get("advance_balance") or 0)
    await _tiap_titik(db, klien, kepala_admin, mesin, siapkan, lambda c: (
        f"/api/supplier-prepayments/{c}/pay", {"account_id": BANK, "txn_date": now_iso()[:10], "method": "transfer"}), lihat)


async def test_GJ04_batal_kas_satu_pembalik(klien, kepala_admin, db, dunia, mesin):
    async def siapkan():
        from services import cash_ledger
        return (await cash_ledger.create_cash(
            entity_id=KSC, direction="in", amount=55_000, ref_type="manual", ref_id=f"uji_{uuid.uuid4().hex[:8]}", account_id=BANK,
            txn_date=now_iso(), category="uji", description="uji", contra_account_code="6-1000", actor="uji"))["id"]

    async def lihat(c):
        k = await db.cash_transactions.find_one({"id": c})
        je = await db.journal_entries.find({"source_id": c}).to_list(None)
        return (k["status"], bool(k.get("voiding")), sorted((j["source_type"], j["total_debit"]) for j in je),
                [bool(j.get("reversed_by_entry_id") not in (None, "", "pending")) for j in je if j["source_type"] == "cash_transaction"])
    jalur = lambda c: (f"/api/cash-transactions/{c}/void", {"reason": "uji titik mati"})  # noqa: E731
    await _tiap_titik(db, klien, kepala_admin, mesin, siapkan, jalur, lihat)


@pytest.fixture(scope="module")
async def toko(klien, kepala_admin, db, dunia):
    r = await klien.post("/api/bank-accounts", headers=kepala_admin, json={
        "name": "BCA G7T", "account_type": "bank", "bank_name": "BCA", "account_number": "111-222-3333", "holder_name": "PT Uji",
        "entity_id": KSC, "purposes": ["penerimaan_pelanggan"], "payment_method_codes": ["transfer"], "default_receiving_methods": ["transfer"]})
    assert r.status_code == 200, r.text
    await db.customers.insert_one({"id": "cus_g7tm", "name": "Toko G7T", "entity_id": KSC, "status": "active", "addresses": [
        {"id": "adr_g7tm", "label": "Utama", "city": "Bandung", "address": "Jl. Uji", "recipient_name": "Bu Uji", "phone": "081200000007"}]})
    await db.products.insert_one({"id": "prd_g7tj", "sku": "G7TM-JUAL", "name": "Kain G7T", "price": 10_000, "base_unit": "meter",
                                  "status": "active", "lifecycle": "produksi", "category": "uji", "created_at": now_iso()})
    return r.json()["id"]


async def _roll(db):
    i = f"roll_g7t_{uuid.uuid4().hex[:8]}"
    await db.inventory_rolls.insert_one({"id": i, "roll_no": i[-8:].upper(), "product_id": "prd_g7tj", "owner_entity_id": KSC, "warehouse_id": "wh_g7tm",
                                         "status": "available", "active_movement": None, "length_remaining": 100.0, "length_initial": 100.0,
                                         "lot": "L-G7T", "created_at": now_iso()})
    return i


def _badan(rek):
    return {"customer_id": "cus_g7tm", "shipping_address_id": "adr_g7tm", "entity_id": KSC, "payment_term_code": "NET30", "payment_method_code": "transfer",
            "receiving_account_id": rek, "items": [{"product_id": "prd_g7tj", "quantity": 100, "unit": "meter"}],
            "tax_override": "non_ppn", "tax_override_reason": "uji titik mati G7-T"}


async def test_UANG08_pesanan_mati_tidak_menahan_roll_yatim(klien, kepala_admin, db, toko, mesin):
    async def siapkan():
        await db.inventory_rolls.update_many({"product_id": "prd_g7tj"}, {"$set": {"status": "sold"}})
        return await _roll(db)

    async def lihat(c):
        r = await db.inventory_rolls.find_one({"id": c})
        so = await db.sales_orders.find_one({"id": (r.get("reserved_ref") or {}).get("id")})
        return (r["status"], r["length_remaining"], so["status"] if so else ("yatim" if r.get("reserved_ref") else ""))
    await _tiap_titik(db, klien, kepala_admin, mesin, siapkan, lambda c: ("/api/sales-orders", _badan(toko)), lihat)


async def test_batal_pesanan_saldo_gudangnya_kembali(klien, kepala_admin, db, toko, mesin):
    """Putus sesudah roll dilepas, sebelum saldo gudang dihitung ulang: pesanannya batal, kainnya harus terbaca tersedia lagi."""
    from services.roll_service import rebuild_balance

    async def siapkan():
        await db.inventory_rolls.update_many({"product_id": "prd_g7tj"}, {"$set": {"status": "sold"}})
        await _roll(db)
        r = await klien.post("/api/sales-orders", headers=kepala_admin, json=_badan(toko))
        assert r.status_code == 200, r.text
        await rebuild_balance("prd_g7tj", "wh_g7tm", KSC)
        return r.json()["id"]

    async def lihat(c):
        so = await db.sales_orders.find_one({"id": c})
        b = await db.inventory_balances.find_one({"product_id": "prd_g7tj"})
        return (so["status"], "saga_lock" in so, b["available_qty"], b["reserved_qty"],
                await db.inventory_rolls.count_documents({"product_id": "prd_g7tj", "status": "available"}),
                await db.inventory_rolls.count_documents({"reserved_ref.id": c, "status": "reserved"}))
    await _tiap_titik(db, klien, kepala_admin, mesin, siapkan,
                      lambda c: (f"/api/sales-orders/{c}/cancel", {"reason": "toko membatalkan"}), lihat)


async def test_UANG07_kwitansi_mati_satu_kas_satu_jurnal(klien, kepala_admin, db, toko, mesin):
    """Bayar lebih Rp 1.000: kwitansi, kas, alokasi pesanan, dan titipan; dikirim ulang dengan kunci yang sama."""
    async def siapkan():
        await db.inventory_rolls.update_many({"product_id": "prd_g7tj"}, {"$set": {"status": "sold"}})
        await _roll(db)
        r = await klien.post("/api/sales-orders", headers=kepala_admin, json=_badan(toko))
        assert r.status_code == 200, r.text
        await db.customers.update_one({"id": "cus_g7tm"}, {"$set": {"deposit_balance": 0, "titipan_per_pt": {}}})
        return r.json()["id"]

    async def lihat(c):
        so = await db.sales_orders.find_one({"id": c})
        rc = await db.ar_receipts.find({"allocations.order_id": c}).to_list(None)
        kas = await db.cash_transactions.find({"ref_id": {"$in": [r["id"] for r in rc]}}).to_list(None)
        je = await db.journal_entries.find({"source_id": {"$in": [r["id"] for r in rc] + [k["id"] for k in kas]}}).to_list(None)
        cu = await db.customers.find_one({"id": "cus_g7tm"})
        return (so.get("payment_status"), so.get("paid_total") or 0, len(so.get("payments") or []), [(r["status"], r.get("gl_status")) for r in rc],
                [(k["amount"], k["status"]) for k in kas], sorted((j["source_type"], j["total_debit"]) for j in je), cu.get("deposit_balance") or 0)
    await _tiap_titik(db, klien, kepala_admin, mesin, siapkan, lambda c: ("/api/ar-receipts", {
        "customer_id": "cus_g7tm", "entity_id": KSC, "amount": 1_001_000, "method": "transfer", "account_id": toko, "reference_no": c,
        "allocations": [{"order_id": c, "amount": 1_000_000}]}, f"kw-{c}"), lihat)


async def test_KB15_koreksi_panjang_roll_satu_mutasi_satu_jurnal(klien, kepala_admin, db, dunia, mesin):
    from services.roll_service import create_inbound_roll

    async def siapkan():
        r = await create_inbound_roll("prd_g7tm", "wh_g7tm", KSC, 50.0, lot="L1", dye_lot="L1", unit_cost=10_000)
        return await db.inventory_rolls.find_one({"id": r["id"]}, {"_id": 0})

    async def lihat(c):
        r = await db.inventory_rolls.find_one({"id": c["id"]})
        kor = await db.roll_corrections.find({"roll_id": c["id"], "status": {"$ne": "failed"}}).to_list(None)
        je = await db.journal_entries.find({"source_id": {"$in": [k["id"] for k in kor]}}).to_list(None)
        return (r["length_remaining"], bool((r.get("correction_op") or {}).get("qty")), [k["status"] for k in kor], [j["total_debit"] for j in je],
                [m["quantity"] for m in await db.inventory_movements.find({"roll_id": c["id"], "movement_type": "roll_correction"}).to_list(None)])
    await _tiap_titik(db, klien, kepala_admin, mesin, siapkan, lambda c: (f"/api/inventory/rolls/{c['id']}/correct", {
        "changes": {"qty": 41}, "reason": "uji titik mati", "expected": {"length_remaining": 50.0, "lot": "L1", "grade": c.get("grade"),
                                                                          "bin_id": c.get("bin_id")}}), lihat)


@pytest.fixture
def larik():
    from test_MK0_makloon_cepat import _filter_larik
    with _filter_larik():
        yield


async def _lihat_mko(db, c):
    o = await db.makloon_orders.find_one({"id": c})
    rl = await db.inventory_rolls.find({"product_id": o["material_product_id"]}).to_list(None)
    mv = await db.inventory_movements.find({"source_document": f"{c}:1"}).to_list(None)
    je = await db.journal_entries.find({"source_id": f"{c}:1"}).to_list(None)
    cad = await db.material_reservations.find({"ref_id": c}).to_list(None)
    return (o["status"], o["steps"][0]["status"], "saga_lock" in o, sorted((r["status"], r["length_remaining"]) for r in rl),
            sorted((m["movement_type"], m["quantity"]) for m in mv), sorted((j["source_type"], j["total_debit"]) for j in je),
            sorted((r["status"], r.get("consumed_qty") or 0) for r in cad), await db.makloon_shipments.count_documents({"mko_id": c}))


async def _spk(klien, kepala_admin, db, rantai):
    from test_G6B_T5_kiriman_sebagian import satu_langkah
    from test_MK0_makloon_cepat import buat_spk
    for c in ("inventory_rolls", "inventory_balances", "material_reservations"):   # tiap percobaan: bahannya hanya satu roll
        await db[c].delete_many({"product_id": rantai["y"]})
    return (await buat_spk(klien, kepala_admin, rantai, material=rantai["y"], qty=100, steps=satu_langkah(rantai)))["id"]


async def test_KB06_kirim_bahan_makloon(klien, kepala_admin, db, rantai, mesin, larik):
    await _tiap_titik(db, klien, kepala_admin, mesin, lambda: _spk(klien, kepala_admin, db, rantai), lambda c: (
        f"/api/makloon-orders/{c}/issue", {"step_seq": 1, "from_warehouse_id": rantai["wh"]}), lambda c: _lihat_mko(db, c))


async def test_batal_order_makloon_saldo_bahannya_kembali(klien, kepala_admin, db, rantai, mesin, larik):
    """Putus sesudah kunci di roll lepas, sebelum saldo gudang dihitung ulang: pelanjut tidak menemukan kunci lagi, tetapi
    saldonya tetap harus kembali bebas."""
    async def lihat(c):
        o = await db.makloon_orders.find_one({"id": c})
        return (o["status"], "saga_lock" in o,
                [(r["status"], r["length_remaining"], r.get("length_reserved") or 0) async for r in db.inventory_rolls.find({"product_id": rantai["y"]})],
                [(b["available_qty"], b["reserved_qty"], b.get("makloon_locked_qty") or 0) async for b in db.inventory_balances.find(
                    {"product_id": rantai["y"]})],
                [(m["status"], m.get("locked_qty") or 0) async for m in db.material_reservations.find({"ref_id": c})])
    await _tiap_titik(db, klien, kepala_admin, mesin, lambda: _spk(klien, kepala_admin, db, rantai),
                      lambda c: (f"/api/makloon-orders/{c}/cancel", {"reason": "uji batal order"}), lihat)


async def test_batal_order_makloon_asal_pr(klien, kepala_admin, db, mesin, monkeypatch):
    """Cadangan bahan lepas dan baris PR terbuka lagi, walau prosesnya mati sesudah ordernya batal."""
    from pembantu_g1h import buat_dunia, pesanan, tanpa_rujukan_roll, warna
    from services import special_order_fulfillment as ful
    tanpa_rujukan_roll(monkeypatch)
    d = await buat_dunia(db)

    async def siapkan():
        od = await pesanan(db, d, await warna(db, d))
        pr = await ful.ensure_pr(od, (await ful.needs(od))[0], "makloon", {"name": "Uji"}, d["wh"])
        await db.purchase_requisitions.update_one({"id": pr["id"]}, {"$set": {"status": "approved"}})
        r = await klien.post(f"/api/purchase-requisitions/{pr['id']}/realize-makloon", headers=kepala_admin, json={"line_no": 1, "payload": {}})
        assert r.status_code == 200, r.text
        return pr["id"], (await db.makloon_orders.find_one({"pr_id": pr["id"]}))["id"]

    async def lihat(c):
        p, o = await db.purchase_requisitions.find_one({"id": c[0]}), await db.makloon_orders.find_one({"id": c[1]})
        return (o["status"], "saga_lock" in o, o.get("cancel_reason"), [t["event"] for t in o["timeline"]].count("cancelled"),
                "saga_lock" in p, p["status"], [(i.get("realized_qty") or 0, [bool(r.get("voided")) for r in i["realizations"]]) for i in p["items"]],
                [m["status"] async for m in db.material_reservations.find({"ref_id": c[1]})])
    await _tiap_titik(db, klien, kepala_admin, mesin, siapkan,
                      lambda c: (f"/api/makloon-orders/{c[1]}/cancel", {"reason": "uji batal order"}), lihat)
