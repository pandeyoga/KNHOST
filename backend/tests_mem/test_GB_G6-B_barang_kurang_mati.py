"""G6-B putaran 4 — memutus barang kurang di gudang, lalu prosesnya mati di tengah.

Dulu tugasnya tertinggal "resolving" selamanya: ditekan lagi selalu 409, tidak tampil di mana pun, dan nota kreditnya tidak
pernah menyusul. Kini putusannya satu niat yang bisa diteruskan: penyapu (atau orang yang menekan lagi) menuntaskannya, sekali.

Pesanan diturunkan dalam satu tulisan lebih dulu, baru rollnya dilepas. Jadi mati sebelum tulisan itu = belum terjadi apa-apa,
dan mati sesudahnya = tinggal menuntaskan; tidak ada stok yang perlu dikembalikan.

Yang dilepas di sini selalu satu roll utuh: DB tiruan tidak mengenal reservasi potong (`$literal` di dalam larik). Roll yang
sebagiannya masih dibutuhkan diuji pada MongoDB asli (`scripts/uji_mati/barang_kurang.py`)."""
from __future__ import annotations

import importlib

import pytest

from core_utils import now_iso

_tm = importlib.import_module("tests_mem.test_GB_G6-B_titik_mati")
_p = importlib.import_module("tests_mem.test_GB_G6-B_permintaan")
mesin, dunia, kirim, siapkan = _tm.mesin, _p.dunia, _tm.kirim, _tm.siapkan
KSC = _p.KSC
pytestmark = pytest.mark.anyio
_asli = _tm._keadaan


async def _tugas(db, c) -> dict:
    return await db.wms_tasks.find_one({"id": c["tugas"]}, {"_id": 0})


async def _keadaan(db, c) -> dict:
    from services import gl_service as gl
    so, t = await _p.so_kini(db, c["so"]), await _tugas(db, c)
    nota = [n async for n in db.credit_notes.find({"order_id": c["so"]}, {"_id": 0, "id": 1})]
    return {**await _asli(db, c), "nilai": (await gl.order_effective_totals(so))["grand"],
            "putusan": (t["escalation"]["status"], "saga_lock" in t, t["quantity"], t["status"]),
            "riwayat": len([x for x in so.get("timeline") or [] if x.get("event") == "qty_adjusted"]),
            "mutasi": sorted([m["quantity"] async for m in db.inventory_movements.find(
                {"source_document": c["so"], "movement_type": "release_reservation"})]),
            "tautan": await db.doc_refs.count_documents({"$or": [{"from_id": {"$in": [n["id"] for n in nota]}},
                                                                 {"from.id": {"$in": [n["id"] for n in nota]}}]}) if nota else 0}


@pytest.fixture(autouse=True)
def _lihat(monkeypatch):
    monkeypatch.setattr(_tm, "_keadaan", _keadaan)


async def eskalasi(db, c, picked: float = 0.0) -> dict:
    t = await db.wms_tasks.find_one({"order_id": c["so"], "product_id": c["kain"]["merah"], "flow_type": "outbound"}, {"_id": 0})
    scan = []
    if picked:
        r = await db.inventory_rolls.find_one({"reserved_ref.id": c["so"], "product_id": c["kain"]["merah"]})
        scan = [{"roll_id": r["id"], "qty": picked, "scan_type": "pick"}]
    await db.wms_tasks.update_one({"id": t["id"]}, {"$set": {
        "status": "escalated", "picked_qty": picked, "scan_log": scan, "escalation": {
            "status": "pending_review", "reason": "barang kurang", "prev_status": "picking" if picked else t["status"],
            "escalated_at": now_iso()}}})
    return {**c, "tugas": t["id"]}


def putuskan(klien, dunia, c, jumlah=50, **kw):
    return klien.post(f"/api/outbound/tasks/{c['tugas']}/resolve-escalation", headers=dunia["adm"],
                      params={**({} if jumlah is None else {"adjusted_qty": jumlah}), "resolution_notes": "rol cacat", **kw})


async def _mati_di(db, klien, dunia, mesin, c, k, **kw):
    mesin.update(aktif=True, n=0, k=k)
    try:
        await putuskan(klien, dunia, c, **kw)
    except BaseException:  # noqa: BLE001 — proses mati
        pass
    finally:
        mesin.update(aktif=False)


async def _titik_sesudah(db, klien, dunia, mesin, buat, syarat, **kw):
    """→ keadaan yang matinya tepat sesudah `syarat(c)` mulai benar."""
    for k in range(2, 40):
        c = await buat()
        await _mati_di(db, klien, dunia, mesin, c, k, **kw)
        if await syarat(c):
            return c
    raise AssertionError("tidak pernah sampai ke titik itu")


# ── 1. tiap titik mati ──────────────────────────────────────────────────────────────────────────────────────────────
async def test_M1_pesanan_berfaktur_notanya_ikut_menyusul(klien, db, dunia, mesin, siapkan):
    async def buat():
        return await eskalasi(db, await siapkan(faktur=True))
    await _tm._tiap_titik(db, mesin, buat, lambda c: putuskan(klien, dunia, c))


async def test_M2_tutup_sisa_sesudah_sebagian_diambil(klien, db, dunia, mesin, siapkan):
    async def buat():
        return await eskalasi(db, await siapkan(), picked=50)
    await _tm._tiap_titik(db, mesin, buat, lambda c: putuskan(klien, dunia, c, None, close_remainder="true"))


async def _pesan_bernota(klien, db, dunia, siapkan):
    """Harga merah naik 10.000 → 11.000 sesudah faktur: selisihnya nota debit, harga di pesanannya tetap 10.000."""
    from services import amendment_service as amd
    async def mulai_diambil(oid):   # gudang sudah mulai: harga berfaktur dikoreksi lewat nota, bukan dihitung ulang
        await db.wms_tasks.update_many({"order_id": oid}, {"$set": {"status": "picking"}})
    c = await siapkan(faktur=True, sesudah=mulai_diambil)
    a = await amd.propose("sales_order", c["so"], "price_correction", [{"product_id": c["kain"]["merah"], "field": "price", "to": 11000}],
                          {"id": "u_g6b_1", "name": "Pengusul", "role": "admin"}, "uji")
    if a["status"] == "pending_approval":
        a = await amd.decide(a["id"], "approve", {"id": "u_g6b_2", "name": "Pemutus", "role": "admin"}, "uji")
    assert a["status"] in ("applied", "auto_applied") and a["method"] == "debit_note", a
    return await eskalasi(db, c)


async def test_M4_harga_yang_sudah_dikoreksi_ikut_turun(klien, db, dunia, mesin, siapkan):
    """Koreksi harganya lewat nota debit: yang tersisa 50 m × 11.000 + 50 m × 15.000, bukan 50 × 10.000 + 100 × 1.000."""
    from services import gl_service as gl
    c = await _pesan_bernota(klien, db, dunia, siapkan)
    r = await putuskan(klien, dunia, c)
    assert r.status_code == 200, r.text
    eff = await gl.order_effective_totals(await _p.so_kini(db, c["so"]))
    assert (eff["grand"], eff["ppn"]) == (round((50 * 11000 + 750_000) * 1.11, 2), round((50 * 11000 + 750_000) * 0.11, 2)), eff
    await _tm._tiap_titik(db, mesin, lambda: _pesan_bernota(klien, db, dunia, siapkan), lambda x: putuskan(klien, dunia, x))


@pytest.mark.parametrize("mesin", ["mati"], indirect=True)
async def test_M5_kembali_ke_status_sebelumnya(klien, db, dunia, mesin, siapkan):
    """Putusan tanpa jumlah: tugasnya dikembalikan ke pekerjaan gudang. Tidak pernah tertinggal separuh."""
    from services import niat
    async def buat():
        return await eskalasi(db, await siapkan())
    c = await buat()
    r = await putuskan(klien, dunia, c, None)
    assert r.status_code == 200, r.text
    utuh = await _keadaan(db, c)
    for k in range(1, 12):
        c = await buat()
        await _mati_di(db, klien, dunia, mesin, c, k, jumlah=None)
        await _tm._tuakan(db)
        await niat.sapu()
        if (await _tugas(db, c))["escalation"]["status"] != "resolved":
            assert (await putuskan(klien, dunia, c, None)).status_code == 200, k
        assert await _keadaan(db, c) == utuh, k


async def test_M5b_proses_beku_berhenti_sesudah_diteruskan(klien, db, dunia, siapkan, monkeypatch):
    """G7-T — prosesnya beku sebelum menerbitkan nota, pelanjut menuntaskan, lalu prosesnya bangun: tidak menulis lagi. Jawabannya
    409, atau hasil yang sudah tuntas bila sejak itu memang tidak ada lagi yang perlu ditulisnya."""
    from services import kendala_ambil as ka, niat, pegangan
    c, asli, dilihat = await eskalasi(db, await siapkan(faktur=True)), ka._nota, {}

    async def beku(*a, **k):
        if not dilihat:
            lk = pegangan._lingkup.get()
            for p in lk.isi:
                p.mono -= 700
                p.jam -= 700
            dilihat.update(isi=len(lk.isi))
            await _tm._tuakan(db)
            await db.order_work_locks.delete_many({})
            await niat.sapu()
            dilihat.update(utuh=await _keadaan(db, c))
        return await asli(*a, **k)
    monkeypatch.setattr(ka, "_nota", beku)
    r = await putuskan(klien, dunia, c)
    assert dilihat["isi"] == 1 and dilihat["utuh"]["putusan"][:3] == ("resolved", False, 50), dilihat
    assert r.json()["escalation"]["status"] == "resolved" if r.status_code == 200 else r.json()["detail"]["code"] == "PROSES_DITERUSKAN", r.text
    assert await _keadaan(db, c) == dilihat["utuh"]


# ── 2. ditekan lagi, dan yang terjadi di antaranya ──────────────────────────────────────────────────────────────────
async def _sudah_turun(db, c):
    return (await _p.so_kini(db, c["so"]))["grand_total"] < 1_900_000 and "saga_lock" in await _tugas(db, c)


async def _baru_diklaim(db, c):
    return "saga_lock" in await _tugas(db, c) and not await _sudah_turun(db, c)


@pytest.mark.parametrize("mesin", ["mati"], indirect=True)
async def test_M6_ditekan_lagi_langsung_dituntaskan(klien, db, dunia, mesin, siapkan):
    """Kunci pesanannya lepas sendiri sesudah servernya mati; tidak perlu menunggu penyapu, dan tidak 409 selamanya."""
    async def buat():
        return await eskalasi(db, await siapkan(faktur=True))
    utuh_c = await buat()
    assert (await putuskan(klien, dunia, utuh_c)).status_code == 200
    utuh = await _keadaan(db, utuh_c)
    for syarat in (_baru_diklaim, _sudah_turun):
        c = await _titik_sesudah(db, klien, dunia, mesin, buat, lambda x, s=syarat: s(db, x))
        await db.order_work_locks.delete_many({})
        r = await putuskan(klien, dunia, c)
        assert r.status_code == 200, (syarat.__name__, r.text)
        assert await _keadaan(db, c) == utuh, syarat.__name__


@pytest.mark.parametrize("mesin", ["mati"], indirect=True)
async def test_M7_ditekan_lagi_dengan_jumlah_lain(klien, db, dunia, mesin, siapkan):
    """Belum berlaku → jumlah yang baru yang dipakai. Sudah berlaku → putusan pertama dituntaskan dan orangnya diberi tahu."""
    async def buat():
        return await eskalasi(db, await siapkan(faktur=True))
    c = await _titik_sesudah(db, klien, dunia, mesin, buat, lambda x: _baru_diklaim(db, x))
    await db.order_work_locks.delete_many({})
    r = await putuskan(klien, dunia, c, 100)
    assert r.status_code == 200 and (await _tugas(db, c))["quantity"] == 100, r.text
    assert (await _p.so_kini(db, c["so"]))["grand_total"] == 1_942_500
    c = await _titik_sesudah(db, klien, dunia, mesin, buat, lambda x: _sudah_turun(db, x))
    await db.order_work_locks.delete_many({})
    r = await putuskan(klien, dunia, c, 100)
    t = await _tugas(db, c)
    assert r.status_code == 409 and "menjadi 50" in r.text and "sudah berlaku" in r.text, r.text
    assert (t["quantity"], t["escalation"]["status"], "saga_lock" in t) == (50, "resolved", False), t
    assert len([1 async for _ in db.credit_notes.find({"order_id": c["so"]})]) == 1


@pytest.mark.parametrize("mesin", ["mati"], indirect=True)
async def test_M8_dibayar_selagi_terhenti_putusannya_dituntaskan_dulu(klien, db, dunia, mesin, siapkan):
    """Putaran 5: pelanggan membayar selagi putusannya terhenti. Uang masuk menuntaskan putusan itu dulu, baru dicatat pada nilai yang
    sudah turun. Dulu uangnya mendahului, putusannya gugur, dan gudang harus memutus lagi pada pesanan yang sudah dibayar."""
    from services import niat
    async def buat():
        return await eskalasi(db, await siapkan())
    c = await _titik_sesudah(db, klien, dunia, mesin, buat, lambda x: _baru_diklaim(db, x))
    await db.order_work_locks.delete_many({})
    r = await klien.post("/api/ar-receipts", headers=dunia["adm"], json={
        "customer_id": dunia["cus"], "amount": 100_000, "method": "transfer", "entity_id": KSC, "account_id": dunia["rek"],
        "reference_no": f"TRF-{c['so']}", "allocations": [{"order_id": c["so"], "amount": 100_000}]})
    assert r.status_code == 200, r.text
    await _tm._tuakan(db)
    hasil = await niat.sapu()
    t, so = await _tugas(db, c), await _p.so_kini(db, c["so"])
    assert (t["escalation"]["status"], "saga_lock" in t, t["quantity"]) == ("resolved", False, 50), (t, hasil)
    assert so["grand_total"] == 1_942_500 - 555_000 and await _p.dipegang(db, c["so"], c["kain"]["merah"]) == 50
    assert [p["amount"] for p in so["payments"]] == [100_000]


@pytest.mark.parametrize("mesin", ["mati"], indirect=True)
async def test_M8b_pesanan_lunas_boleh_dikurangi_dan_kelebihannya_jadi_titipan(klien, db, dunia, mesin, siapkan):
    """PP-27 (PG-032) — dulu ditolak dan menyuruh menekan Tutup sisa, tombol yang baru ada sesudah ada yang terkirim. Mati di tulisan mana pun:
    kelebihannya berpindah tepat sekali."""
    async def buat():
        return await eskalasi(db, await siapkan(dp=1_942_500))

    async def uang(c):
        so = await _p.so_kini(db, c["so"])
        return (so["grand_total"], so["paid_total"], sum(float(x["amount"]) for x in (so.get("titipan_harga_turun") or {}).values()))
    c = await buat()
    assert (await putuskan(klien, dunia, c)).status_code == 200
    assert await uang(c) == (1_387_500, 1_387_500, 555_000)
    await _tm._tiap_titik(db, mesin, buat, lambda x: putuskan(klien, dunia, x))


@pytest.mark.parametrize("mesin", ["mati"], indirect=True)
async def test_M9_tugas_dibatalkan_selagi_terhenti(klien, db, dunia, mesin, siapkan):
    from services import niat
    from services.outbound_task_state import transition
    async def buat():
        return await eskalasi(db, await siapkan())
    c = await _titik_sesudah(db, klien, dunia, mesin, buat, lambda x: _baru_diklaim(db, x))
    await db.order_work_locks.delete_many({})
    await transition(c["tugas"], "cancel", "cancelled", actor_name="Uji", set_fields={"escalation.status": "cancelled"})
    await _tm._tuakan(db)
    await niat.sapu()
    t = await _tugas(db, c)
    assert (t["status"], t["escalation"]["status"], "saga_lock" in t) == ("cancelled", "cancelled", False), t
    assert (await _p.so_kini(db, c["so"]))["grand_total"] == 1_942_500


# ── 3. terlihat dan bisa dituntaskan orang ──────────────────────────────────────────────────────────────────────────
@pytest.mark.parametrize("mesin", ["mati"], indirect=True)
async def test_M10_notanya_gagal_tampil_lalu_dilanjutkan(klien, db, dunia, mesin, siapkan, monkeypatch):
    """Notanya ditolak di tengah: tampil di Kunci Saga dengan sebabnya, tombol Lanjutkan menerbitkannya satu kali."""
    from fastapi import HTTPException
    from services import credit_note_service as cns
    c = await eskalasi(db, await siapkan(faktur=True))
    asli = cns.issue

    async def tolak(**kw):
        raise HTTPException(status_code=409, detail="Buku bulan ini sedang ditutup")
    monkeypatch.setattr(cns, "issue", tolak)
    r = await putuskan(klien, dunia, c)
    assert r.status_code == 409 and "Buku bulan ini" in r.text, r.text
    monkeypatch.setattr(cns, "issue", asli)
    [k] = [x for x in (await klien.get("/api/saga-locks", headers=dunia["adm"])).json() if x["id"] == c["tugas"]]
    assert k["bisa_dilanjutkan"] and "Buku bulan ini" in k["saga_lock"]["error"], k
    r = await klien.post(f"/api/saga-locks/wms_tasks/{c['tugas']}/resume", headers=dunia["adm"])
    assert r.status_code == 200, r.text
    t = await _tugas(db, c)
    assert (t["quantity"], t["escalation"]["status"], "saga_lock" in t) == (50, "resolved", False), t
    [n] = [x async for x in db.credit_notes.find({"order_id": c["so"]})]
    assert (n["gross_amount"], n["status"]) == (555_000, "posted"), n


@pytest.mark.parametrize("mesin", ["mati"], indirect=True)
@pytest.mark.parametrize("kapan", [_baru_diklaim, _sudah_turun])
async def test_M11_tombol_buka_lagi(klien, db, dunia, mesin, siapkan, kapan):
    """"Buka lagi" di layar manajer: belum berlaku → menunggu keputusan lagi; sudah berlaku → dituntaskan, bukan diputus dua kali."""
    async def buat():
        return await eskalasi(db, await siapkan(faktur=True))
    c = await _titik_sesudah(db, klien, dunia, mesin, buat, lambda x: kapan(db, x))
    await db.order_work_locks.delete_many({})
    r = await klien.post(f"/api/outbound/tasks/{c['tugas']}/reopen-escalation", headers=dunia["adm"])
    assert r.status_code == 200, r.text
    t = await _tugas(db, c)
    harap = ("pending_review", False, 100, 0) if kapan is _baru_diklaim else ("resolved", False, 50, 1)
    assert (t["escalation"]["status"], "saga_lock" in t, t["quantity"], await db.credit_notes.count_documents({"order_id": c["so"]})) == harap


async def test_M12_tugas_lama_tanpa_niat_tetap_bisa_dibuka(klien, db, dunia, siapkan):
    c = await eskalasi(db, await siapkan())
    await db.wms_tasks.update_one({"id": c["tugas"]}, {"$set": {"escalation.status": "resolving", "escalation.resolving_at": now_iso()}})
    assert (await putuskan(klien, dunia, c)).status_code == 409
    r = await klien.post(f"/api/outbound/tasks/{c['tugas']}/reopen-escalation", headers=dunia["adm"])
    assert r.status_code == 200 and r.json()["escalation"]["status"] == "pending_review", r.text
    assert (await putuskan(klien, dunia, c)).status_code == 200


async def test_M13_catatan_ditutup_pesanan_khusus_tidak_ganda(db):
    from core_utils import new_id
    from services.special_order_tutup_sisa import catat_ditutup
    od, so = new_id("od"), new_id("so")
    await db.special_orders.insert_one({"id": od, "number": "OD-M13", "status": "in_production", "linked_sales_order_id": so,
                                        "items": [{"id": "odi1"}], "status_history": [], "created_at": now_iso()})
    await db.sales_orders.insert_one({"id": so, "number": "SO-M13", "status": "confirmed", "special_order_id": od, "created_at": now_iso(),
                                      "items": [{"product_id": "p_m13", "product_name": "Kain", "special_order_item_id": "odi1",
                                                 "quantity": 60, "base_quantity": 60, "unit": "meter"}]})
    order = await _p.so_kini(db, so)
    for _ in range(2):
        await catat_ditutup(order, {"p_m13": 40.0}, "Uji", "rol cacat", rujukan="ptk_1")
    d = await db.special_orders.find_one({"id": od})
    assert d["closed_short"]["qty"] == 40 and len(d["status_history"]) == 1, d
