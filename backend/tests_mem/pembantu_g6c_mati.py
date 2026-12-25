"""G6-C — pembantu uji "server mati di tengah" uang retur: mesin penghenti, keadaan yang dibandingkan, dan putaran tiap titik.

Ujinya dipecah per alur (`test_GB_G6-C_mati_*.py`): basis data tiruan makin lambat bersama isinya, jadi tiap alur mulai dari
basis data baru."""
from datetime import datetime, timedelta, timezone

import mongomock_motor
import pytest

from pembantu_g6c import KSC
from pembantu_rqc import dunia_rqc, larik_bertapis, nyalakan_qc2

TULIS = ("insert_one", "insert_many", "update_one", "update_many", "delete_one", "delete_many", "replace_one",
         "find_one_and_update", "find_one_and_replace", "find_one_and_delete", "bulk_write")
ABAIKAN = {"audit_logs", "notifications", "sessions", "activity_logs", "turn_marks", "customer_balances", "doc_events",
           "todo_tasks"}   # catatan ikutan yang berjalan di belakang, bukan bagian transaksinya


class Mati(BaseException):
    """Bukan `Exception`: tidak tertangkap penangan galat mana pun, sama dengan proses yang mati."""


@pytest.fixture(scope="module", autouse=True)
def _larik():
    with larik_bertapis():
        yield


@pytest.fixture(scope="module")
async def dunia(db):
    d = await dunia_rqc(db)
    await nyalakan_qc2(KSC)
    return d


@pytest.fixture(scope="module")
async def h_sales(sesi, dunia):
    return await sesi(dunia["sales"])


@pytest.fixture
def mesin(monkeypatch):
    s = {"aktif": False, "n": 0, "k": 0}
    for nama in TULIS:
        asli = getattr(mongomock_motor.AsyncMongoMockCollection, nama)

        async def bungkus(self, *a, _asli=asli, **kw):
            if s["aktif"] and self.name not in ABAIKAN:
                s["n"] += 1
                if s["k"] and s["n"] >= s["k"]:
                    raise Mati()
            return await _asli(self, *a, **kw)
        monkeypatch.setattr(mongomock_motor.AsyncMongoMockCollection, nama, bungkus)
    return s


async def jalankan(mesin, kerja, k=0):
    """→ status jawaban; 0 = servernya mati sebelum tulisan ke-k."""
    mesin.update(aktif=True, n=0, k=k)
    try:
        r = await kerja()
        return r.status_code, r.text
    except BaseException as exc:  # noqa: BLE001 — proses mati
        return 0, repr(exc)
    finally:
        mesin.update(aktif=False)


async def nyala_lagi(db, menit=11):
    """Server menyala lagi. Giliran pesanan (60 detik) sudah lepas; klaimnya dianggap mulai `menit` menit lalu."""
    lalu = (datetime.now(timezone.utc) - timedelta(minutes=menit)).isoformat()
    await db.order_work_locks.update_many({}, {"$set": {"sampai": lalu}})
    await db.sales_returns.update_many({"saga_lock": {"$exists": True}}, {"$set": {"saga_lock.started_at": lalu}})
    await db.credit_notes.update_many({"gl_status": "pending"}, {"$set": {"updated_at": lalu, "created_at": lalu}})
    await db.return_transit_values.update_many({"gl_status": "pending"}, {"$set": {"updated_at": lalu, "created_at": lalu}})
    await db.journal_entries.update_many({"reversed_claim_at": {"$exists": True}}, {"$set": {"reversed_claim_at": lalu}})
    await db.customers.update_many({"saga_lock": {"$exists": True}}, {"$set": {"saga_lock.started_at": lalu}})
    await db.store_credit_redemptions.update_many({"gl_status": "pending"}, {"$set": {"updated_at": lalu, "created_at": lalu}})
    async for n in db.niat_transaksi.find({}, {"_id": 0, "id": 1, "created_at": 1}):      # semuanya mundur bersama: urutannya tetap
        dulu = (datetime.fromisoformat(n["created_at"]) - timedelta(minutes=menit)).isoformat()
        await db.niat_transaksi.update_one({"id": n["id"]}, {"$set": {"created_at": dulu, "updated_at": dulu}})


async def lihat(db, rid):
    d = await db.sales_returns.find_one({"id": rid}, {"_id": 0})
    ids = [rid] + [f"{rid}:{e['id']}" for e in (d.get("settlements") or []) + (d.get("settlements_reversed") or [])]
    cn = await db.credit_notes.find({"return_id": rid, "status": {"$ne": "void"}}, {"_id": 0}).to_list(20)
    klaim = [r for it in d["items"] for r in it.get("roll_ids") or []]
    rolls = await db.inventory_rolls.find({"$or": [{"id": {"$in": klaim}}, {"return_id": rid}]}, {"_id": 0}).to_list(50)
    so = await db.sales_orders.find_one({"id": d["order_id"]}, {"_id": 0})
    timpang = []
    for p, w, e in {(r["product_id"], r["warehouse_id"], r["owner_entity_id"]) for r in rolls if r["status"] == "quarantine"}:
        b = await db.inventory_balances.find_one({"product_id": p, "warehouse_id": w, "owner_entity_id": e}) or {}
        ada = sum([r["length_remaining"] async for r in db.inventory_rolls.find(
            {"product_id": p, "warehouse_id": w, "owner_entity_id": e, "status": "quarantine"})])
        timpang += [(b.get("quarantine_qty"), ada)] if abs(b.get("quarantine_qty", 0) - ada) > 0.01 else []
    return {"retur": (d["status"], "saga_lock" in d, d.get("goods_stage"), len(d.get("roll_outcomes") or {}),
                      [e["status"] for e in d.get("settlements") or []], len(d.get("settlements_reversed") or []),
                      d.get("credit_note_amount") or 0, bool(d.get("settlement_pending"))),
            "nota": sorted((c["gross_amount"], c.get("ar_applied") or 0, c["status"], c["gl_status"]) for c in cn),
            "bayar": sorted(p["amount"] for p in so["payments"]), "terbayar": round(so.get("paid_total") or 0, 2),
            "kas": sorted([c["amount"] async for c in db.cash_transactions.find({"ref_id": {"$in": ids}, "status": {"$ne": "void"}})]),
            "saldo": sorted([c["amount"] async for c in db.store_credit_ledger.find(
                {"ref_id": {"$in": ids}, "type": "issue", "status": {"$ne": "void"}})]),
            "je": sorted([(j["source_type"], j["total_debit"]) async for j in db.journal_entries.find(
                {"source_id": {"$in": ids}, "status": {"$ne": "void"}})]),
            "transit": sorted([(t["status"], t["amount"]) async for t in db.return_transit_values.find({"return_id": rid})]),
            "roll": sorted((r["status"], r["length_remaining"], round(r.get("unit_cost") or 0), len(r.get("return_history") or []),
                            (r.get("return_intake") or {}).get("state") or "") for r in rolls),
            "mutasi": sorted([(m["movement_type"], m["quantity"]) async for m in db.inventory_movements.find({"ref_id": rid})]),
            "timpang": timpang, "pelanggan_terkunci": bool((await db.customers.find_one({"id": d["customer_id"]})).get("saga_lock"))}


async def tiap_titik(db, mesin, siapkan, aksi, lanjut, tiap=1, lihat=lihat, minimal=5):
    """`aksi(c)` = permintaan yang mati di tengah; `lanjut(c)` = kelanjutannya (penyapu, atau orangnya menekan lagi).
    `minimal` = jumlah tulisan yang diharapkan, `tiap` = jarak antar titik (semua titiknya dicoba di MongoDB asli lewat `scripts/uji_mati/retur.py`)."""
    assert (await aksi(await siapkan())).status_code == 200      # lot dan urutan nomor lahir di sini, bukan saat dihitung
    c = await siapkan()
    belum = await lihat(db, c["id"])
    st, teks = await jalankan(mesin, lambda: aksi(c))
    assert st == 200, teks
    utuh, banyak, rusak = await lihat(db, c["id"]), mesin["n"], []
    assert utuh != belum and banyak >= minimal
    for k in range(1, banyak + 1, tiap):
        c = await siapkan()
        st, teks = await jalankan(mesin, lambda: aksi(c), k)
        if st == 200 and k > banyak * 0.7:      # pekerjaan di belakang ikut terhitung: tulisannya sendiri sudah habis
            break
        assert st == 0, (k, st, teks)
        await nyala_lagi(db)
        await lanjut(c)
        sesudah = await lihat(db, c["id"])
        r = await aksi(c)                                    # orangnya menekan tombol yang sama lagi
        akhir = await lihat(db, c["id"])
        if sesudah not in (utuh, belum) or akhir != utuh:
            beda = {f: (sesudah[f], akhir[f], utuh[f]) for f in utuh if not sesudah[f] == akhir[f] == utuh[f]}
            rusak.append((k, r.status_code, r.text[:160], beda))
    assert not rusak, f"{len(rusak)} dari {banyak} titik\n" + "\n".join(map(str, rusak[:6]))


async def disapu(c):
    from services import niat
    await niat.sapu()
