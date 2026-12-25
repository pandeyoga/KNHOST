"""G6-C putaran 3 — server mati di tengah uang retur, di SETIAP tulisan (versi `kill -9` + MongoDB asli:
`scripts/uji_mati/retur.py`).

Tiap alur dijalankan sekali utuh untuk menghitung tulisannya, lalu diulang dengan proses mati tepat sebelum tulisan ke-k
(tulisan sesudahnya ikut gagal, jadi kompensasi pun tidak sempat jalan). Sesudah dilanjutkan, keadaannya wajib sama dengan
yang utuh ATAU belum terjadi sama sekali; mengulang tombolnya tidak menggandakan apa pun."""
from datetime import datetime, timedelta, timezone

import mongomock_motor
import pytest

from core_utils import now_iso
from pembantu_g6c import KSC, NILAI, SISA, buku, cocok, pesanan, retur_dua, uang
from pembantu_rqc import buat_qc2, dunia_rqc, larik_bertapis, nyalakan_qc2, proses_uang, setujui, uid

TULIS = ("insert_one", "insert_many", "update_one", "update_many", "delete_one", "delete_many", "replace_one",
         "find_one_and_update", "find_one_and_replace", "find_one_and_delete", "bulk_write")
ABAIKAN = {"audit_logs", "notifications", "sessions", "activity_logs", "turn_marks", "customer_balances", "doc_events",
           "todo_tasks"}   # catatan ikutan yang berjalan di belakang, bukan bagian transaksinya


class Mati(BaseException):
    """Bukan `Exception`: tidak tertangkap penangan galat mana pun, sama dengan proses yang mati."""


pytestmark = pytest.mark.anyio      # uji berparameter: tanpa ini parameternya hilang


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
    for nama in ("niat_transaksi", "store_credit_redemptions"):
        await db[nama].update_many({"gl_status": "pending"}, {"$set": {"updated_at": lalu, "created_at": lalu}})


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


async def tiap_titik(db, mesin, siapkan, aksi, lanjut, tiap=1, lihat=lihat):
    """`aksi(c)` = permintaan yang mati di tengah; `lanjut(c)` = kelanjutannya (penyapu, atau orangnya menekan lagi).
    `tiap` = jarak antar titik (semua titiknya dicoba di MongoDB asli lewat `scripts/uji_mati/retur.py`)."""
    assert (await aksi(await siapkan())).status_code == 200      # lot dan urutan nomor lahir di sini, bukan saat dihitung
    c = await siapkan()
    belum = await lihat(db, c["id"])
    st, teks = await jalankan(mesin, lambda: aksi(c))
    assert st == 200, teks
    utuh, banyak, rusak = await lihat(db, c["id"]), mesin["n"], []
    assert utuh != belum and banyak >= 5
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


# ═══ Penyelesaian per roll, retur dua tahap ══════════════════════════════════════════════════════════════════════════
@pytest.fixture
def per_roll(klien, h_sales, kepala_admin, db, dunia):
    async def siapkan():
        so = await pesanan(db, dunia)
        [r] = await buat_qc2(klien, h_sales, dunia, [{"kode": k} for k in so["kode"]])
        await setujui(klien, kepala_admin, r["id"])
        return {"id": r["id"], "roll": so["roll"], "so": so["id"]}

    async def aksi(c):
        return await proses_uang(klien, kepala_admin, c["id"], dict(zip(c["roll"], ("refund", "store_credit"))),
                                 refund_account_id=dunia["rekening"])
    return siapkan, aksi


async def test_G6C3_mati_uang_per_roll_diteruskan_penyapu(db, mesin, per_roll):
    await tiap_titik(db, mesin, *per_roll, disapu)


async def test_G6C3_mati_uang_per_roll_tombol_lengkapi(klien, kepala_admin, db, mesin, per_roll):
    """Tidak perlu menunggu penyapu: begitu server menyala lagi, "Lengkapi" (atau kirim ulang) menuntaskannya."""
    async def lengkapi(c):
        for e in (await db.sales_returns.find_one({"id": c["id"]})).get("settlements") or []:
            if e["status"] != "done":
                r = await klien.post(f"/api/sales-returns/{c['id']}/roll-settlement/{e['id']}/complete", headers=kepala_admin)
                assert r.status_code == 200, r.text
        lock = (await db.sales_returns.find_one({"id": c["id"]})).get("saga_lock")
        if lock:   # klaimnya baru semenit: yang tersisa hanya pekerjaan akhir, dirapikan penyapu
            await disapu(c)
    siapkan, aksi = per_roll
    await tiap_titik(db, mesin, siapkan, aksi, lengkapi, tiap=2)


async def test_G6C3_mati_pembalikan_per_roll(klien, kepala_admin, db, mesin, per_roll):
    buat, bayar = per_roll

    async def siapkan():
        c = await buat()
        assert (await bayar(c)).status_code == 200
        return c
    await tiap_titik(db, mesin, siapkan, lambda c: klien.post(
        f"/api/sales-returns/{c['id']}/reverse", headers=kepala_admin, json={"notes": "salah"}), disapu, tiap=2)


async def test_G6C3_mati_saat_dipindai_diterima_gudang(klien, kepala_admin, db, mesin, dunia, per_roll):
    """Uangnya sudah diproses; barang yang tiba memindahkan nilainya ke persediaan: roll, mutasi, saldo gudang, jurnal."""
    from pembantu_rqc import ambil
    buat, bayar = per_roll

    async def siapkan():
        c = await buat()
        assert (await bayar(c)).status_code == 200
        await ambil(klien, kepala_admin, c["id"], c["roll"])
        return c

    async def aksi(c):
        return await klien.post(f"/api/sales-returns/{c['id']}/journey/scan", headers=kepala_admin,
                                json={"stage": "received", "codes": c["roll"], "warehouse_id": dunia["rcm"]})
    await tiap_titik(db, mesin, siapkan, aksi, disapu, tiap=2)


@pytest.mark.parametrize("arah", ["tiba di gudang lain", "ditolak", "dikembalikan ke pelanggan"])
async def test_G6C4_mati_saat_pindai_berikutnya(klien, kepala_admin, db, mesin, dunia, per_roll, arah):
    """Pindai atau penolakannya sudah tercatat, rollnya belum ikut: dulu tidak ada yang meneruskan dan mengulangnya ditolak."""
    from pembantu_rqc import ambil
    buat, bayar = per_roll
    tiba, kembali = arah.startswith("tiba"), arah.startswith("dikembalikan")

    async def pindai(c, stage, **kw):
        return await klien.post(f"/api/sales-returns/{c['id']}/journey/scan", headers=kepala_admin,
                                json={"stage": stage, "codes": c["roll"], "warehouse_id": dunia["rcm"], **kw})

    async def siapkan():
        c = await buat()
        if tiba:
            assert (await bayar(c)).status_code == 200
        await ambil(klien, kepala_admin, c["id"], c["roll"])
        for stage, kw in [("received", {})] + ([("dispatched", {"to_warehouse_id": dunia["gdj"], "carrier": "Uji"})] if tiba else []):
            r = await pindai(c, stage, **kw)
            assert r.status_code == 200, r.text
        if kembali:   # data lama: servernya dulu mati sebelum karantinanya dibalik, tanpa niat yang mencatatnya
            for k in (2, 3):
                await jalankan(mesin, lambda: tolak(c), k)
                if (await db.sales_returns.find_one({"id": c["id"]}))["status"] == "rejected":
                    break
            assert await db.inventory_rolls.count_documents({"return_intake.return_id": c["id"], "status": "quarantine"}) == 2
            await db.niat_transaksi.delete_many({"doc_id": c["id"], "jenis": "tolak_retur"})
        return c

    async def tolak(c):
        return await klien.post(f"/api/sales-returns/{c['id']}/reject", headers=kepala_admin, json={"notes": "ditolak untuk uji"})

    async def aksi(c):
        return await (pindai(c, "arrived", warehouse_id=dunia["gdj"]) if tiba else pindai(c, "returned", note="ditolak")
                      if kembali else tolak(c))

    async def lihat_pindai(db, rid):
        d = await db.sales_returns.find_one({"id": rid})
        ids = [r for it in d["items"] for r in it["roll_ids"]]
        di = {r["warehouse_id"] async for r in db.inventory_rolls.find({"$or": [{"id": {"$in": ids}}, {"return_intake.return_id": rid}]})}
        return {**await lihat(db, rid), "lokasi": sorted(x["stage"] for x in d["roll_locations"].values()),
                "di": {dunia["gdj"]: "gudang lain", dunia["rcm"]: "gudang retur"}.get(*di, "?") if len(di) == 1 else "terpisah",
                "niat": await db.niat_transaksi.count_documents({"doc_id": rid, "gl_status": {"$in": ["pending", "failed"]}})}
    await tiap_titik(db, mesin, siapkan, aksi, disapu, lihat=lihat_pindai)


# ═══ Retur gaya lama ═════════════════════════════════════════════════════════════════════════════════════════════════
@pytest.fixture
def gaya_lama(klien, kepala_admin, db, dunia):
    """Dua baris: satu bernomor roll, satu barang tanpa nomor roll."""
    async def siapkan():
        so, sr = await pesanan(db, dunia), uid("sr")
        roll = so["roll"][0]
        baris = {"product_id": dunia["produk"], "product_name": "Kain Uji RQC", "quantity_returned": 40, "unit": "yard", "condition": "ok",
                 "reason": "salah warna"}
        await db.sales_returns.insert_one({
            "id": sr, "number": f"RJ/G6C3/{sr[-6:]}", "entity_id": KSC, "status": "inspected", "order_id": so["id"],
            "order_number": so["number"], "customer_id": dunia["sari"]["id"], "customer_name": "Toko Sari",
            "attachments": [{"id": "att_g6c3", "name": "foto.jpg"}], "created_at": now_iso(),
            "goods_arrived_at": now_iso(),
            "roll_locations": {roll: {"stage": "received", "warehouse_id": dunia["gdj"]}},
            "items": [{**baris, "roll_ids": [roll], "roll_qtys": {roll: 40}, "inspection": {
                "grade": "A", "roll_results": {roll: {"grade": "A", "actual_qty": 40, "condition": "ok"}}}},
                      {**baris, "inspection": {"grade": "A"}}]})
        return {"id": sr, "so": so["id"], "roll": so["roll"]}

    async def aksi(c, hasil="refund"):
        return await klien.post(f"/api/sales-returns/{c['id']}/settle", headers=kepala_admin, json={
            "outcome": hasil, "refund_account_id": dunia["rekening"], "decision_note": "uji"})
    return siapkan, aksi


async def test_G6C3_mati_selesaikan_gaya_lama(db, mesin, gaya_lama):
    await tiap_titik(db, mesin, *gaya_lama, disapu)


async def test_G6C3_mati_pembalikan_gaya_lama(klien, kepala_admin, db, mesin, gaya_lama):
    buat, bayar = gaya_lama

    async def siapkan():
        c = await buat()
        assert (await bayar(c)).status_code == 200
        return c
    await tiap_titik(db, mesin, siapkan, lambda c: klien.post(
        f"/api/sales-returns/{c['id']}/reverse", headers=kepala_admin, json={"notes": "salah"}), disapu, tiap=2)


async def test_G6C3_gaya_lama_terputus_tidak_bisa_ditolak_atau_ganti_pilihan(klien, kepala_admin, db, mesin, gaya_lama, monkeypatch):
    from services import return_service as rs
    siapkan, aksi = gaya_lama
    c = await siapkan()

    async def mati(*a, **k):
        raise Mati()
    with monkeypatch.context() as m:
        m.setattr(rs, "_create_credit_note_and_post_gl", mati)                 # barangnya sudah masuk, notanya belum
        assert (await jalankan(mesin, lambda: aksi(c)))[0] == 0
    await db.order_work_locks.delete_many({})
    r = await klien.post(f"/api/sales-returns/{c['id']}/reject", headers=kepala_admin, json={"notes": "tolak"})
    assert r.status_code == 409 and "terhenti" in str(r.json()["detail"]), r.text
    r = await aksi(c, "store_credit")
    assert r.status_code == 409 and "terputus" in r.json()["detail"] and "Refund" in r.json()["detail"], r.text
    assert (await aksi(c)).status_code == 200                                 # pilihan yang sama: tuntas, tidak kembar
    assert await db.inventory_rolls.count_documents({"return_id": c["id"], "origin_type": "return"}) == 2


# ═══ Pesanan pengganti (putaran 4) ═══════════════════════════════════════════════════════════════════════════════════
@pytest.fixture
async def ganti(klien, h_sales, kepala_admin, db, dunia):
    """Satu roll lunas yang diputus Tukar; permintaannya "Buat pesanan pengganti"."""
    from services.roll_service import rebuild_balance
    asal = await db.inventory_rolls.find_one({"id": dunia["rolls"]["RX"]["id"]}, {"_id": 0})
    await db.inventory_rolls.insert_many([{**asal, "id": uid("roll"), "roll_no": uid("STOK"), "status": "available", "length": 40.0,
                                           "length_initial": 40.0, "length_remaining": 40.0, "warehouse_id": dunia["gdj"]}
                                          for _ in range(70)])
    await rebuild_balance(dunia["produk"], dunia["gdj"], KSC)

    async def siapkan():
        so = await pesanan(db, dunia, bayar=1, panjang=(40.0,))
        [r] = await buat_qc2(klien, h_sales, dunia, [{"kode": so["kode"][0]}])
        await setujui(klien, kepala_admin, r["id"])
        assert (await proses_uang(klien, kepala_admin, r["id"], {so["roll"][0]: "exchange"})).status_code == 200
        return {"id": r["id"], "so": so["id"]}

    async def aksi(c):
        return await klien.post(f"/api/sales-returns/{c['id']}/replacement-order", headers=kepala_admin,
                                json={"items": [{"product_id": dunia["produk"], "qty_yard": 40}]})
    return siapkan, aksi


async def lihat_ganti(db, rid):
    d = await db.sales_returns.find_one({"id": rid}, {"_id": 0})
    so = await db.sales_orders.find({"replacement_for_return.return_id": rid}, {"_id": 0}).to_list(9)
    milik = {o["id"] for o in so}
    rolls = await db.inventory_rolls.find({"status": {"$in": ["reserved", "committed"]}}, {"_id": 0, "id": 1, "reserved_ref": 1}).to_list(500)
    semua = {o["id"] async for o in db.sales_orders.find({}, {"_id": 0, "id": 1})}
    return {"retur": (d["exchange_pending"], d["exchange_credit_open"], len(d.get("replaced_roll_ids") or []),
                      len(d.get("replacement_orders") or []), d.get("replacement_order_id") in milik, "saga_lock" in d,
                      (d.get("replacement_summary") or {}).get("to_bill")),
            "pesanan": [(o["status"], o["grand_total"], [p["amount"] for p in o.get("payments") or []], o["sales_id"]) for o in so],
            "roll": sum((r.get("reserved_ref") or {}).get("id") in milik for r in rolls),
            "roll_tanpa_pesanan": sum((r.get("reserved_ref") or {}).get("id") not in semua for r in rolls),
            "saldo_dipakai": sorted([(x["status"], x["applied_amount"]) async for x in db.store_credit_redemptions.find({"ref_id": rid})]),
            "harga_terbuka": await db.price_approvals.count_documents(
                {"replacement_return_id": rid, "$or": [{"scope": {"$ne": "order"}}, {"valid_until": {"$gt": now_iso()}}]}),
            "niat": await db.niat_transaksi.count_documents({"isi.pengganti_retur": rid, "gl_status": {"$in": ["pending", "failed"]}})}


async def test_G6C4_mati_membuat_pengganti_diteruskan_penyapu(db, mesin, ganti):
    await tiap_titik(db, mesin, *ganti, disapu, tiap=4, lihat=lihat_ganti)


async def test_G6C4_mati_membuat_pengganti_lalu_ditekan_lagi(db, mesin, ganti):
    """Tanpa penyapu: tombol yang sama memakai pesanan yang sudah lahir, juga bila kuncinya sudah dilepas paksa."""
    siapkan, aksi = ganti

    async def tekan(c):
        menunggu = (await db.sales_returns.find_one({"id": c["id"]}))["exchange_pending"]
        r = await aksi(c)
        assert r.status_code == 200 or not menunggu, r.text      # 400 hanya bila penggantinya sudah tercatat di returnya

    async def lepas_paksa(c):
        await db.sales_returns.update_one({"id": c["id"]}, {"$unset": {"saga_lock": ""}})
        await tekan(c)
    await tiap_titik(db, mesin, siapkan, aksi, tekan, tiap=6, lihat=lihat_ganti)
    await tiap_titik(db, mesin, siapkan, aksi, lepas_paksa, tiap=6, lihat=lihat_ganti)


# ═══ Rencana basi, orang lain masih bekerja, menunggu orang ══════════════════════════════════════════════════════════
async def test_G6C3_mati_lalu_retur_lain_memakai_tagihannya(klien, h_sales, kepala_admin, db, dunia, mesin):
    """B mati di setiap tulisan, A lalu memakai sisa tagihan yang sama, baru B diteruskan: uangnya tetap cocok."""
    async def siapkan():
        return {**await retur_dua(klien, h_sales, kepala_admin, db, dunia), "rekening": dunia["rekening"]}
    so = await siapkan()
    assert (await jalankan(mesin, lambda: uang(klien, kepala_admin, so, 1)))[0] == 200
    for k in range(2, mesin["n"] + 1, 2):
        so = await siapkan()
        awal = await buku(db, so, so["retur"])
        assert (await jalankan(mesin, lambda: uang(klien, kepala_admin, so, 1), k))[0] == 0
        await nyala_lagi(db)
        assert (await uang(klien, kepala_admin, so, 0)).status_code == 200, k
        await disapu(so)
        if not (await db.sales_returns.find_one({"id": so["retur"][1]})).get("settlements"):
            assert (await uang(klien, kepala_admin, so, 1)).status_code == 200, k
        await cocok(db, so, awal, n=2, nota=2 * NILAI, potong=SISA, tunai=2 * NILAI - SISA, sisa=0)


async def test_G6C3_penyapu_menunggu_orang_memilih_rekening(klien, h_sales, kepala_admin, db, dunia, monkeypatch):
    from services import niat
    from services import return_roll_settlement_service as rrs
    lain = uid("rek")
    await db.bank_accounts.insert_one({"id": lain, "name": "Bank Kedua Uji", "entity_id": KSC, "account_type": "bank",
                                       "cash_type": "kas_besar", "is_active": True, "opening_balance": 0})
    so = {**await retur_dua(klien, h_sales, kepala_admin, db, dunia), "rekening": dunia["rekening"]}
    awal = await buku(db, so, so["retur"])

    async def mati(*a, **k):
        raise Mati()
    with monkeypatch.context() as m:
        m.setattr(rrs, "issue_settlement_note", mati)
        with pytest.raises(BaseException):
            await uang(klien, kepala_admin, so, 1, refund_account_id="")
    assert (await uang(klien, kepala_admin, so, 0)).status_code == 200
    await nyala_lagi(db)
    s = await niat.sapu()
    [galat] = [x["galat"] for x in s["sisa"] if x["id"] == so["retur"][1]]
    assert "Pilih rekening" in galat and "Lengkapi" in galat, galat
    assert not [x for x in (await niat.sapu())["sisa"] if x["id"] == so["retur"][1]]          # menunggu orang, tidak dicoba terus
    d = await db.sales_returns.find_one({"id": so["retur"][1]})
    assert "Pilih rekening" in d["saga_lock"]["error"]
    await cocok(db, so, awal, n=1, potong=NILAI, tunai=0)
    r = await klien.post(f"/api/sales-returns/{d['id']}/roll-settlement/{d['settlements'][0]['id']}/complete", headers=kepala_admin,
                         json={"refund_account_id": lain})
    assert r.status_code == 200 and "saga_lock" not in r.json(), r.text
    await cocok(db, so, awal, n=2, potong=SISA, tunai=2 * NILAI - SISA, sisa=0)
    await db.bank_accounts.delete_one({"id": lain})


async def test_G6C3_yang_masih_dikerjakan_tidak_diambil_alih(klien, h_sales, kepala_admin, db, dunia, monkeypatch):
    """Klaim yang pemiliknya masih memegang giliran pesanan tidak disentuh Lengkapi maupun tombol Lanjutkan."""
    from services import kunci_pesanan as kp
    from services import return_roll_settlement_service as rrs
    so = {**await retur_dua(klien, h_sales, kepala_admin, db, dunia), "rekening": dunia["rekening"]}

    async def mati(*a, **k):
        raise Mati()
    with monkeypatch.context() as m:
        m.setattr(rrs, "issue_settlement_note", mati)
        with pytest.raises(BaseException):
            await uang(klien, kepala_admin, so, 0)
    rid = so["retur"][0]
    lanjut = f"/api/saga-locks/sales_returns/{rid}/resume"
    d = await db.sales_returns.find_one({"id": rid})
    monkeypatch.setattr(kp, "TUNGGU", 0.2)
    await db[kp.KOLEKSI].insert_one({"_id": so["id"], "token": "orang-lain", "aksi": "proses uang retur", "sampai": "2999-01-01"})
    lama = (datetime.now(timezone.utc) - timedelta(minutes=11)).isoformat()
    try:
        r = await klien.post(f"/api/sales-returns/{rid}/roll-settlement/{d['settlements'][0]['id']}/complete", headers=kepala_admin)
        assert r.status_code == 409 and "SAGA_IN_PROGRESS" in r.text, r.text
        assert (await klien.post(lanjut, headers=kepala_admin)).status_code == 409                  # klaimnya masih baru
        await db.sales_returns.update_one({"id": rid}, {"$set": {"saga_lock.started_at": lama}})     # tua, gilirannya dipegang
        r = await klien.post(lanjut, headers=kepala_admin)
        assert r.status_code == 409 and "SAGA_IN_PROGRESS" in r.text, r.text
        assert (await db.sales_returns.find_one({"id": rid}))["saga_lock"] == {**d["saga_lock"], "started_at": lama}
    finally:
        await db[kp.KOLEKSI].delete_one({"_id": so["id"]})
    r = await klien.post(lanjut, headers=kepala_admin)
    assert r.status_code == 200, r.text
    d = await db.sales_returns.find_one({"id": rid})
    assert "saga_lock" not in d and d["settlements"][0]["status"] == "done"
