"""G6-B — koreksi pesanan yang prosesnya mati di tengah (G7-T): dimatikan tepat sebelum tiap tulisan, lalu diteruskan.

Harapannya sama dengan `test_GB_G7T_titik_mati`: sesudah diteruskan keadaannya utuh atau sama sekali belum terjadi, dan
sesudah orangnya menekan lagi SELALU utuh: satu kali berubah, satu nota, roll dan saldo stok cocok dengan pesanan, tugas gudang
ikut, jadwal tagihan ikut. Versi `kill -9` + MongoDB asli: `scripts/uji_mati/koreksi_pesanan.py`."""
from __future__ import annotations

import importlib
from datetime import datetime, timedelta, timezone

import pytest

_g7t = importlib.import_module("tests_mem.test_GB_G7T_titik_mati")
_p = importlib.import_module("tests_mem.test_GB_G6-B_permintaan")
_t = importlib.import_module("tests_mem.test_GB_G6-B_tinjauan")
_g7t.ABAIKAN.add("order_work_locks")   # kunci pendek: lepas sendiri sesudah prosesnya mati
mesin, dunia, kirim = _g7t.mesin, _p.dunia, _t.kirim
KSC = _p.KSC
pytestmark = pytest.mark.anyio


async def _tuakan(db):
    await _g7t._tuakan(db)
    lalu = (datetime.now(timezone.utc) - timedelta(minutes=11)).isoformat()
    await db.doc_amendments.update_many({"saga_lock": {"$exists": True}}, {"$set": {"saga_lock.started_at": lalu}})


async def _keadaan(db, c) -> dict:
    """Semua yang ikut berubah oleh satu koreksi, dengan nama barang sebagai pengganti id."""
    from services import payment_plan_service as plans
    from services.so_override_service import _held, _qty
    oid, nama = c["so"], {v: k for k, v in c["kain"].items()}
    so = await db.sales_orders.find_one({"id": oid}, {"_id": 0})
    roll, saldo = {}, {}
    for pid, n in nama.items():
        rolls = await db.inventory_rolls.find({"product_id": pid}).to_list(None)
        roll[n] = (_qty(await _held(oid, pid)), round(sum(r["length_remaining"] for r in rolls), 2))
        saldo[n] = [(b.get("available_qty"), b.get("reserved_qty"), b.get("committed_qty"))
                    async for b in db.inventory_balances.find({"product_id": pid})]
    plan = await plans.get_active("sales_order", oid) or {}
    je = await db.journal_entries.find({"status": {"$ne": "void"}, "$or": [{"ref.order_id": oid}, {"source_id": oid}]}).to_list(None)
    return {
        "permintaan": sorted([(a["status"], "saga_lock" in a, a.get("warning") or "")
                              async for a in db.doc_amendments.find({"doc_id": oid})]),
        "pesanan": (so["status"], "saga_lock" in so, so["grand_total"], so.get("payment_status"), so.get("amendment_count") or 0,
                    len(so.get("payments") or []), len(so.get("line_cancellations") or [])),
        "baris": sorted((nama[i["product_id"]], i["quantity"], i["price"], i.get("reserved_qty"), i.get("backorder_qty") or 0)
                        for i in so["items"]),
        "alokasi": sorted((nama[a["product_id"]], a["quantity"]) for a in so.get("allocations") or []),
        "roll": roll, "saldo": saldo,
        "tugas": sorted([(nama[t["product_id"]], t["quantity"], t["status"]) async for t in db.wms_tasks.find(
            {"order_id": oid, "status": {"$ne": "cancelled"}})]),
        "nota": sorted([(n["kind"], n["status"], n["gross_amount"]) async for n in db.credit_notes.find(
            {"order_id": oid, "status": {"$ne": "void"}})]),
        "jadwal": sorted((x["amount"], x.get("status")) for x in plan.get("lines") or []),
        "jurnal": sorted((j["source_type"], j["total_debit"]) for j in je)}


async def _tiap_titik(db, mesin, siapkan, aksi, titik=None):
    from services import niat, pegangan

    async def jalankan(c, k=0):
        mesin.update(aktif=True, n=0, k=k)
        try:
            with pegangan.lingkup():   # satu proses: `aksi` yang memanggil layanan langsung tidak mewariskan pegangannya
                r = await aksi(c)
            return (r.status_code, r.text) if hasattr(r, "status_code") else (200, str(r))
        except BaseException as exc:  # noqa: BLE001 — proses mati
            return 0, repr(exc)
        finally:
            mesin.update(aktif=False)
    c = await siapkan()
    belum = await _keadaan(db, c)
    st, teks = await jalankan(c)
    assert st == 200, teks
    utuh, banyak = await _keadaan(db, c), mesin["n"]
    assert utuh != belum and banyak >= 5
    rusak = []
    for k in titik or range(1, banyak + 1):
        c = await siapkan()
        beku = await _g7t.sampai_titik(mesin, jalankan(c, k))
        await _tuakan(db)
        ringkas = await niat.sapu()
        sesudah = await _keadaan(db, c)
        if beku:   # prosesnya bangun sesudah diteruskan: tidak boleh menambah atau mencabut apa pun
            bangun, kini = await _g7t.bangunkan(mesin, beku), await _keadaan(db, c)
            if kini != sesudah and (sesudah == utuh or kini != utuh):
                rusak.append((k, {f: (sesudah[f], kini[f], utuh[f]) for f in utuh if sesudah[f] != kini[f]}, f"bangun={bangun}"[:200]))
                continue
            sesudah = kini
        st, teks = await jalankan(c)          # orangnya menekan lagi
        akhir = await _keadaan(db, c)
        if sesudah not in (utuh, belum) or akhir != utuh:
            rusak.append((k, {f: (sesudah[f], akhir[f], utuh[f]) for f in utuh if not sesudah[f] == akhir[f] == utuh[f]}, st, teks[:160],
                          ringkas["sisa"]))
    assert not rusak, f"{len(rusak)} dari {banyak} titik\n" + "\n".join(map(str, rusak))


@pytest.fixture
def siapkan(klien, db, dunia):
    """→ pembuat pesanan baru (barang dan roll baru tiap kali) beserta permintaan yang menunggu disetujui."""
    from services.roll_service import rebuild_balance

    async def _s(body=None, sesudah=None, **kw):
        k = {"merah": await _p.barang(db, dunia, "Katun Merah", 10000), "linen": await _p.barang(db, dunia, "Linen Polos", 15000),
             "biru": await _p.barang(db, dunia, "Katun Biru", 10000)}
        for pid in k.values():   # rollnya ditulis langsung: saldonya harus sudah cocok sebelum diuji
            await rebuild_balance(pid, dunia["wid"], KSC)
        so = await _p.pesan(klien, db, dunia, k, **kw)
        if sesudah:
            await sesudah(so["id"])
        c = {"so": so["id"], "kain": k}
        if body:
            r = await _p.ajukan(klien, dunia["h_sales"], so["id"], body(k))
            assert r.status_code == 200 and r.json()["status"] == "pending_approval", r.text
            c["amd"] = r.json()["id"]
        return c
    return _s


NAIK = lambda k: {"lines": [{"product_id": k["merah"], "quantity": 150}]}  # noqa: E731
TUKAR = lambda k: {"lines": [{"product_id": k["merah"], "quantity": 60}, {"product_id": k["linen"], "remove": True}],  # noqa: E731
                   "add_items": [{"product_id": k["biru"], "quantity": 100}]}
HARGA = lambda k: {"lines": [{"product_id": k["merah"], "price": 9000}]}  # noqa: E731


async def test_mati_saat_menyetujui_jumlah_naik_sesudah_faktur(klien, db, dunia, mesin, siapkan):
    """Nota debit otomatis, roll tambahan, tugas gudang, dan jadwal; uang muka sudah masuk."""
    await _tiap_titik(db, mesin, lambda: siapkan(NAIK, dp=500_000, faktur=True), lambda c: _p.putus(klien, dunia["h_man"], c["amd"]))


async def test_mati_saat_menyetujui_tukar_barang(klien, db, dunia, mesin, siapkan):
    """Satu barang berkurang, satu dihapus, satu ditambah: roll dilepas dan dipesan dalam satu koreksi."""
    await _tiap_titik(db, mesin, lambda: siapkan(TUKAR), lambda c: _p.putus(klien, dunia["h_man"], c["amd"]))


async def test_mati_saat_langsung_berlaku(klien, db, dunia, mesin, siapkan):
    """Tanpa persetujuan: permintaan yang belum berlaku tidak tertinggal, yang sudah berlaku dituntaskan."""
    await _t._atur("amendment.perubahan_nilai_wajib_setuju", False)
    try:
        await _tiap_titik(db, mesin, siapkan, lambda c: _p.ajukan(klien, dunia["h_sales"], c["so"], {
            "lines": [{"product_id": c["kain"]["merah"], "quantity": 99}]}))
    finally:
        await _t._pulihkan("amendment.perubahan_nilai_wajib_setuju")


async def test_mati_saat_menyetujui_harga_barang_disiapkan(klien, db, dunia, mesin, siapkan):
    """Barang sudah diambil gudang, belum ada faktur: koreksi harga menghitung ulang pesanan."""
    async def ambil(oid):
        await db.wms_tasks.update_many({"order_id": oid}, {"$set": {"status": "picking", "picked_qty": 10}})
    await _tiap_titik(db, mesin, lambda: siapkan(HARGA, sesudah=ambil), lambda c: _p.putus(klien, dunia["h_man"], c["amd"]))


async def test_mati_saat_menyetujui_harga_sesudah_terkirim(klien, db, dunia, mesin, siapkan, kirim):
    """Pesanan terkirim: nota kredit berjurnal, satu nomor saja walau prosesnya mati di tengah."""
    await _tiap_titik(db, mesin, lambda: siapkan(HARGA, sesudah=kirim), lambda c: _p.putus(klien, dunia["h_man"], c["amd"]))


async def test_mati_saat_batal_satu_barang_pesanan_khusus(db, dunia, mesin, siapkan):
    """Barang milik pesanan khusus dikeluarkan dari pesanan berfaktur: roll lepas, satu nota menunggu Finance."""
    from services import so_line_cancel_service as slc

    async def buat():
        c = await siapkan(faktur=True)
        await db.sales_orders.update_one({"id": c["so"], "items.product_id": c["kain"]["linen"]},
                                         {"$set": {"items.$.special_order_item_id": "odi_uji"}})
        return c

    async def batal(c):
        return await slc.cancel_line(await _p.so_kini(db, c["so"]), "odi_uji", "uji titik mati", {"id": "u", "name": "Uji"})
    await _tiap_titik(db, mesin, buat, batal)


async def test_mati_saat_ganti_roll(klien, db, dunia, mesin, siapkan):
    """Admin memilih satu roll lain sebagai pengganti dua roll: mati di tengah → roll semula dipegang lagi."""
    async def buat():
        c = await siapkan(konfirmasi=False)
        r = await db.inventory_rolls.find_one({"product_id": c["kain"]["merah"], "status": "available"})
        return {**c, "roll": r["id"]}
    await _tiap_titik(db, mesin, buat, lambda c: klien.post(
        f"/api/sales-orders/{c['so']}/items/{c['kain']['merah']}/reallocate", headers=dunia["adm"],
        json={"roll_lines": [{"roll_id": c["roll"], "take_qty": 50}]}))


@pytest.mark.parametrize("mesin", ["mati"], indirect=True)
async def test_terhenti_menahan_gudang_dan_diteruskan_penyetuju(klien, db, dunia, mesin, siapkan):
    """Belum 10 menit: pindai ditolak dengan sebabnya; sesudah itu menekan Setujui lagi meneruskan yang terhenti."""
    from fastapi import HTTPException
    from services import amendment_service as amd_svc
    c = await siapkan(NAIK)
    mesin.update(aktif=True, n=0, k=12)
    with pytest.raises(BaseException):
        await _p.putus(klien, dunia["h_man"], c["amd"])
    mesin.update(aktif=False)
    with pytest.raises(HTTPException) as galat:
        await amd_svc.tolak_bila_belum_tuntas(c["so"])
    assert galat.value.status_code == 409 and "belum tuntas" in galat.value.detail["message"]
    r = await _p.putus(klien, dunia["h_man"], c["amd"])
    assert r.status_code == 400 and "sedang diterapkan" in r.text
    await _tuakan(db)
    r = await _p.putus(klien, dunia["h_man"], c["amd"])
    assert r.status_code == 200 and r.json()["status"] == "applied", r.text
    await amd_svc.tolak_bila_belum_tuntas(c["so"])
    await _p.stok_seimbang(db, await _p.so_kini(db, c["so"]), c["kain"])


@pytest.mark.parametrize("mesin", ["mati"], indirect=True)
async def test_batal_pesanan_yang_koreksinya_terhenti(klien, db, dunia, mesin, siapkan):
    """Koreksi mati di titik mana pun lalu pesanannya dibatalkan: batalnya ditolak sementara sampai koreksinya tuntas, tidak
    pernah ada pesanan batal yang rollnya dipegang lagi, tugas gudangnya hidup, atau permintaannya menggantung."""
    from services import niat

    async def batal(oid):
        return await klien.post(f"/api/sales-orders/{oid}/cancel", headers=dunia["adm"], json={"reason": "toko membatalkan"})
    c = await siapkan(NAIK)
    mesin.update(aktif=True, n=0, k=0)
    assert (await _p.putus(klien, dunia["h_man"], c["amd"])).status_code == 200
    mesin.update(aktif=False)
    rusak, ditolak = [], 0
    for k in range(1, mesin["n"] + 1):
        c = await siapkan(NAIK)
        mesin.update(aktif=True, n=0, k=k)
        try:
            await _p.putus(klien, dunia["h_man"], c["amd"])
        except BaseException:  # noqa: BLE001 — proses mati
            pass
        mesin.update(aktif=False)
        await db.order_work_locks.delete_many({})   # kunci pendek milik proses yang mati sudah lepas sendiri
        r = await batal(c["so"])
        ditolak += r.status_code == 409
        await _tuakan(db)
        await niat.sapu()
        if r.status_code != 200:
            r2 = await batal(c["so"])
        akhir = await _keadaan(db, c)
        baik = (r.status_code in (200, 409) and (r.status_code == 200 or r2.status_code == 200)
                and akhir["pesanan"][:2] == ("cancelled", False) and not akhir["tugas"]
                and all(not pegang for pegang, _panjang in akhir["roll"].values())
                and [p[:2] for p in akhir["permintaan"]] in ([("applied", False)], [("rejected", False)]))
        if not baik:
            rusak.append((k, r.status_code, r.text[:160], akhir["pesanan"], akhir["tugas"], akhir["roll"], akhir["permintaan"]))
    assert not rusak, f"{len(rusak)} titik\n" + "\n".join(map(str, rusak))
    assert ditolak, "tidak satu pun titik menyentuh koreksi yang terhenti"
