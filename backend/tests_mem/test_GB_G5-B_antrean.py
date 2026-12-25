"""G5-B putaran 6 — roll yang bebas sudah bertuan sejak saat itu; pembagiannya menyusul sesudah permintaannya dijawab.

Hitungan tangan (A memegang barangnya; B lalu C menunggu, B lebih tua):
  A 300 batal, pesanan baru masuk sebelum dibagikan  → B 250, C 50, pesanan baru 0; jawabannya menyebut 2 pesanan;
  B sedang dibuka orang saat A 200 batal             → 200 tetap untuk B, C 0; begitu B ditutup, B 200;
  server mati sebelum dibagikan                      → niatnya tertinggal, dilanjutkan; satu jejak dan satu kabar per pengisian;
  roll A dilepas untuk C yang mendesak               → C mendapatkannya, B tidak, sales B dikabari sekali, A tidak mengambilnya lagi.

    python -m pytest "backend/tests_mem/test_GB_G5-B_antrean.py" -n 0 -q
"""
from __future__ import annotations

from importlib import import_module

import pytest

from core_utils import now_iso
from pembantu_bsk import uid
from test_GB_G1D_lot import KSC

_p = import_module("test_GB_G5-B_pintu")               # namanya bertanda hubung: tidak bisa `from ... import`
Mati, PELAKU, _h, _kabar, _kirim, _lihat, _mutasi, _pending, _po, _sales, _tiba, _tua = (
    _p.Mati, _p._h.PELAKU, _p._h, _p._kabar, _p._kirim, _p._lihat, _p._mutasi, _p._pending, _p._po, _p._sales, _p._tiba, _p._tua)
h, siap, tanpa_qc = _p.h, _p.siap, _p.tanpa_qc

pytestmark = pytest.mark.anyio


@pytest.fixture
async def antre(klien, db, h, siap, tanpa_qc):
    """A memegang roll-roll `rolls`; B lalu C menunggu `b` dan `c`. → (A, B, C, id roll A)."""
    async def buat(rolls, b=250, c=100):
        po = await _po(db, siap, sum(rolls), "2027-01-05")
        a = await _pending(klien, h, siap["a"], siap, sum(rolls))
        for n in rolls:
            await _tiba(klien, h, db, siap, po, n)
        assert (await _lihat(klien, h, a))[0] == sum(rolls)
        dua = [await _pending(klien, h, siap[k], siap, n) for k, n in (("b", b), ("x", c))]
        await _sales(db, *dua)
        return (a, *dua, [r["id"] async for r in db.inventory_rolls.find({"reserved_ref.id": a["id"]}).sort("length_remaining", 1)])
    return buat


async def _dapat(klien, h, *pesanan):
    return [(await _lihat(klien, h, x))[0] for x in pesanan]


async def _dilewati(db, so) -> int:
    return await db.notifications.count_documents({"ref": {"$regex": "^dilewati:"}, "doc_id": so["id"]})


# ── butir 2 dan 3: janji dicatat bersama pembebasannya, pembagiannya menyusul ───────────────────────────────────────
async def test_pesanan_baru_sebelum_dibagikan_tidak_mendahului(klien, db, h, siap, antre, monkeypatch):
    from services import pembagian, stock_figures as sf
    a, b, c, _ = await antre([300])
    asli, baru = pembagian.bagikan, []

    async def sela(pasangan, **lain):
        if not baru:
            assert (await _lihat(klien, h, a))[2] == 0 and await _dapat(klien, h, b, c) == [0, 0]
            assert sum(x["available_qty"] for x in await sf.segments([siap["pid"]])) == 0, "angka Tersedia tidak menawarkannya"
            baru.append(await _pending(klien, h, siap["x"], siap, 80))
        return await asli(pasangan, **lain)
    monkeypatch.setattr(pembagian, "bagikan", sela)
    r = await klien.post(f"/api/sales-orders/{a['id']}/cancel", headers=h, json={"reason": "toko tidak jadi"})
    assert r.status_code == 200 and r.headers.get("x-pending-dibagikan") == "2", (r.status_code, dict(r.headers))
    assert await _dapat(klien, h, b, c, baru[0]) == [250, 50, 0]
    assert await db.niat_transaksi.count_documents({"jenis": "bagi_pending", "gl_status": "pending"}) == 0


async def test_yang_menunggu_melihat_barangnya_siap_selama_belum_dibagikan(klien, db, h, siap, antre, monkeypatch):
    """Selama menyusul, layar pesanan B menulis barangnya sudah ada, bukan "belum ada pasokan" atau menunggu PO berikutnya."""
    from services import pembagian
    a, b, c, _ = await antre([300])
    po2 = await _po(db, siap, 400, "2027-02-05")
    from services import alokasi_pesanan as ap
    await ap.barang_berubah(KSC, [siap["pid"]])
    assert await _h._ikatan(db, b) == [(po2, 250)]
    lihat = []

    async def tunda(pasangan, **lain):
        await ap.segarkan_ikatan(KSC, [siap["pid"]])
        d = (await klien.get(f"/api/sales-orders/{b['id']}", headers=h)).json()
        lihat.append([(k["tahap"], k["qty"]) for k in d["pasokan"][0]["kedatangan"]])
        return 0
    with monkeypatch.context() as m:
        m.setattr(pembagian, "bagikan", tunda)
        await _kirim(klien, h, f"/sales-orders/{a['id']}/cancel", {"reason": "toko tidak jadi"})
    assert lihat == [[("siap", 250)]] and await _h._ikatan(db, b) == [] and await _h._ikatan(db, c) == [(po2, 50)]
    assert not await _kabar(db, b), "barangnya sudah ada, bukan pasokan yang hilang"


async def test_server_mati_sebelum_dibagikan_dilanjutkan_sekali(klien, db, h, siap, antre, monkeypatch):
    from services import backorder_service as bo, niat, pembagian
    batas = niat.batas_basi
    monkeypatch.setattr(niat, "batas_basi", lambda menit=0: batas(menit) if menit else _tua(now_iso(), -1))
    a, b, c, _ = await antre([300])

    async def mati(*_a, **_k):
        raise Mati
    with monkeypatch.context() as m, pytest.raises(Mati):
        m.setattr(pembagian, "bagikan", mati)
        await klien.post(f"/api/sales-orders/{a['id']}/cancel", headers=h, json={"reason": "toko tidak jadi"})
    assert await _dapat(klien, h, b, c) == [0, 0]
    [n] = await db.niat_transaksi.find({"jenis": "bagi_pending", "gl_status": "pending"}, {"_id": 0}).to_list(None)
    assert n["isi"]["pasangan"] == [{"pt": KSC, "barang": siap["pid"]}]
    # mati lagi sesudah pesanan B tersimpan, dua kali, sebelum lalu sesudah jejaknya
    asli = bo._ekor_isi
    for titik in ("sebelum", "sesudah"):
        async def ekor(*args, **kw):
            if titik == "sesudah":
                await asli(*args, **kw)
            raise Mati
        with monkeypatch.context() as m, pytest.raises(Mati):
            m.setattr(bo, "_ekor_isi", ekor)
            await niat.sapu()
        await db.order_work_locks.delete_many({})
    for _ in range(2):
        assert not (await niat.sapu())["sisa"]
    assert await _dapat(klien, h, b, c) == [250, 50]
    assert await db.niat_transaksi.count_documents({"jenis": "bagi_pending", "gl_status": {"$ne": "posted"}}) == 0
    for so in (b, c):
        assert await db.audit_logs.count_documents({"entity_id": so["id"], "action": "backorder_auto_fulfilled"}) == 1
        siap_ = [x async for x in db.notifications.find({"type": "backorder_ready", "ref": {"$regex": so["id"]}})]
        assert len(siap_) == len({(x.get("recipient_user"), x.get("recipient_role")) for x in siap_}) > 0, [x["ref"] for x in siap_]


@pytest.mark.parametrize("sudah_lepas", [False, True])
async def test_server_mati_di_antara_roll_yang_dilepas_tidak_kehilangan_mutasi(klien, db, h, siap, antre, monkeypatch, sudah_lepas):
    """Mati tepat sebelum atau sesudah satu roll pesanan batal lepas: mutasi, saldo, dan roll tetap sama."""
    from services import niat, roll_state
    batas = niat.batas_basi
    monkeypatch.setattr(niat, "batas_basi", lambda menit=0: batas(menit) if menit else _tua(now_iso(), -1))
    a, b, c, _ = await antre([100, 200])
    asli = roll_state.transition

    async def mati(*args, **kw):
        if kw.get("action") != "release":
            return await asli(*args, **kw)
        if sudah_lepas:
            await asli(*args, **kw)
        raise Mati
    with monkeypatch.context() as m, pytest.raises(BaseException):
        m.setattr(roll_state, "transition", mati)
        await klien.post(f"/api/sales-orders/{a['id']}/cancel", headers=h, json={"reason": "toko tidak jadi"})
    await db.order_work_locks.delete_many({})
    for _ in range(2):
        await niat.sapu()
    assert await _dapat(klien, h, b, c) == [250, 50]
    assert await _mutasi(db, a) == 0 and await _mutasi(db, b) == 250 and await _mutasi(db, c) == 50
    saldo = await db.inventory_balances.find_one({"product_id": siap["pid"], "reserved_qty": {"$gt": 0}})
    assert (saldo["reserved_qty"], saldo["available_qty"]) == (300, 0)


# ── butir 4: pemiliknya sedang dibuka orang ─────────────────────────────────────────────────────────────────────────
@pytest.mark.parametrize("kunci", ["pesanan", "saga"])
async def test_pending_tertua_yang_terkunci_tidak_dilewati(klien, db, h, siap, antre, monkeypatch, kunci):
    from services import atomic_claim as saga, kunci_pesanan as kp
    monkeypatch.setattr(saga, "JEDA_TUNGGU", ())
    monkeypatch.setattr(kp, "TUNGGU", 0.2)
    a, b, c, _ = await antre([200], b=200, c=100)

    async def batalkan():
        await _kirim(klien, h, f"/sales-orders/{a['id']}/cancel", {"reason": "toko tidak jadi"})
        baru = await _pending(klien, h, siap["x"], siap, 60)
        assert await _dapat(klien, h, b, c, baru) == [0, 0, 0], "tetap dijanjikan untuk B"
        assert await _lihat(klien, h, b) == (0, 200, 0)
    if kunci == "pesanan":
        token = "okl_uji"
        await db[kp.KOLEKSI].insert_one({"_id": b["id"], "token": token, "aksi": "ubah pesanan", "sejak": now_iso(), "sampai": "2999-01-01"})
        await batalkan()
        await db[kp.KOLEKSI].delete_one({"_id": b["id"]})
        async with kp.kunci_pesanan(b["id"], "ubah pesanan"):
            pass
    else:
        k = await saga.claim("sales_orders", b["id"], "so_edit", actor="Orang")
        await batalkan()
        await saga.release("sales_orders", b["id"], k[saga.LOCK]["token"])
    assert await _dapat(klien, h, b, c) == [200, 0]


# ── butir 1: lepas reservasi untuk pesanan yang mendesak ────────────────────────────────────────────────────────────
async def test_lepas_untuk_pesanan_pilihan(klien, db, h, siap, antre):
    a, b, c, [kecil, besar] = await antre([100, 200], b=250, c=200)
    alamat = f"/sales-orders/{a['id']}/items/{siap['pid']}/release-rolls"
    t = (await klien.get(f"/api{alamat}/tujuan", headers=h, params={"roll_ids": besar})).json()
    assert [(x["number"], x["qty"]) for x in t["bawaan"]] == [(b["number"], 200)] and t["sisa"] == 0, t
    assert [(x["number"], x["butuh"], x["qty"]) for x in t["pilihan"]] == [(b["number"], 250, 200), (c["number"], 200, 200)], t
    cari = (await klien.get(f"/api{alamat}/tujuan", headers=h, params={"roll_ids": besar, "q": c["number"]})).json()
    assert [x["so_id"] for x in cari["pilihan"]] == [c["id"]] and cari["bawaan"] == t["bawaan"]
    galat = await _kirim(klien, h, alamat, {"roll_ids": [besar], "reason": "toko C mendesak", "untuk_pesanan": a["id"]}, 409)
    assert "pesanan lain" in str(galat["detail"])
    await _kirim(klien, h, alamat, {"roll_ids": [besar], "reason": "x", "untuk_pesanan": c["id"]}, 422)
    d = await _kirim(klien, h, alamat, {"roll_ids": [besar], "reason": "toko C mendesak", "untuk_pesanan": c["id"]})
    assert d["dialihkan"] == {"id": c["id"], "number": c["number"], "qty": 200} and d["status"] == a["status"] or d["status"] == "reserved"
    assert await _dapat(klien, h, a, b, c) == [100, 0, 200]
    assert (await _dilewati(db, b), await _dilewati(db, c)) == (1, 0)
    [n] = await db.notifications.find({"ref": {"$regex": "^dilewati:"}}).to_list(None)
    assert c["number"] in n["body"] and "toko C mendesak" in n["body"] and n["recipient_user"] == "usr_sales_uji"
    assert await db.inventory_rolls.count_documents({"product_id": siap["pid"], "earmarked_for.id": c["id"]}) == 0
    assert await _mutasi(db, a) == 100 and await _mutasi(db, c) == 200
    so = await db.sales_orders.find_one({"id": a["id"]}, {"_id": 0})
    [e] = so["reservation_releases"]
    assert (e["untuk"]["number"], e["qty"], e["reason"]) == (c["number"], 200, "toko C mendesak") and "saga_lock" not in so


async def test_lepas_bawaan_ke_yang_paling_lama_dan_tidak_kembali(klien, db, h, siap, antre):
    """Bawaan: B (tertua) yang mendapat. A yang paling tua di antara semuanya tidak mengambilnya lagi, walau ada yang tersisa."""
    from services import alert_ops_service as ops
    a, b, c, [kecil, besar] = await antre([100, 200], b=80, c=50)
    alamat = f"/sales-orders/{a['id']}/items/{siap['pid']}/release-rolls"
    t = (await klien.get(f"/api{alamat}/tujuan", headers=h, params={"roll_ids": besar})).json()
    assert [(x["number"], x["qty"]) for x in t["bawaan"]] == [(b["number"], 80), (c["number"], 50)] and t["sisa"] == 70, t
    r = await klien.post(f"/api{alamat}", headers=h, json={"roll_ids": [besar], "reason": "dibagi ke yang menunggu"})
    assert r.status_code == 200 and r.headers.get("x-pending-dibagikan") == "2", r.text[:300]
    for _ in range(2):
        assert await _dapat(klien, h, a, b, c) == [100, 80, 50]
        await ops.job_backorder_ready()
    baru = await _pending(klien, h, siap["x"], siap, 60)
    assert await _dapat(klien, h, baru) == [60], "yang tidak ditunggu siapa pun bebas"
    assert not await _dilewati(db, b)


async def test_barang_berikutnya_tetap_mengisi_pesanan_asal(klien, db, h, siap, antre):
    a, _, _, [_, besar] = await antre([100, 200], b=80, c=50)
    await _kirim(klien, h, f"/sales-orders/{a['id']}/items/{siap['pid']}/release-rolls", {"roll_ids": [besar], "reason": "dibagi dulu"})
    await _tiba(klien, h, db, siap, await _po(db, siap, 200, "2027-02-05"), 200)
    assert await _dapat(klien, h, a) == [300]


async def test_penerima_pilihan_sedang_dibuka_orang(klien, db, h, siap, antre, monkeypatch):
    from services import atomic_claim as saga
    monkeypatch.setattr(saga, "JEDA_TUNGGU", ())
    a, b, c, [_, besar] = await antre([100, 200], b=250, c=200)
    k = await saga.claim("sales_orders", c["id"], "so_edit", actor="Orang")
    d = await _kirim(klien, h, f"/sales-orders/{a['id']}/items/{siap['pid']}/release-rolls",
                     {"roll_ids": [besar], "reason": "toko C mendesak", "untuk_pesanan": c["id"]})
    assert d["dialihkan"]["qty"] == 0 and await _dapat(klien, h, a, b, c) == [100, 0, 0]
    r = await db.inventory_rolls.find_one({"id": besar})
    assert r["earmarked_for"]["id"] == c["id"], "disisihkan sejak dilepas, jadi B tidak mengambilnya"
    await saga.release("sales_orders", c["id"], k[saga.LOCK]["token"])
    assert await _dapat(klien, h, a, b, c) == [100, 0, 200]


@pytest.mark.parametrize("titik", ["roll", "simpan", "serah"])
async def test_server_mati_selagi_melepas(klien, db, h, siap, antre, monkeypatch, titik):
    from services import lepas_reservasi as lr, niat, roll_state
    batas = niat.batas_basi
    monkeypatch.setattr(niat, "batas_basi", lambda menit=0: batas(menit) if menit else _tua(now_iso(), -1))
    a, b, c, [_, besar] = await antre([100, 200], b=250, c=200)

    asli = roll_state.transition

    async def mati(*args, **kw):
        if titik == "roll":
            await asli(*args, **kw)
        raise Mati
    with monkeypatch.context() as m, pytest.raises(Mati):
        m.setattr(*{"roll": (roll_state, "transition"), "simpan": (lr, "_simpan"), "serah": (lr, "_serahkan")}[titik], mati)
        await lr.lepas(await db.sales_orders.find_one({"id": a["id"]}, {"_id": 0}), siap["pid"], [besar], "toko C mendesak", PELAKU,
                       await db.sales_orders.find_one({"id": c["id"]}, {"_id": 0}))
    await db.order_work_locks.delete_many({})
    for _ in range(2):
        assert not (await niat.sapu())["sisa"]
    assert await _dapat(klien, h, a, b, c) == [100, 0, 200] and await _dilewati(db, b) == 1
    assert await _mutasi(db, a) == 100 and await _mutasi(db, c) == 200
    so = await db.sales_orders.find_one({"id": a["id"]})
    assert len(so["reservation_releases"]) == 1 and "saga_lock" not in so


async def test_penerima_yang_lotnya_tidak_cocok_tidak_ditawarkan(klien, db, h, siap, antre):
    """Toko C wajib satu lot dan sudah memegang lot lain: roll A tidak ditawarkan untuknya, dan ditolak bila dipaksa."""
    a, b, c, [kecil, besar] = await antre([100, 200], b=250, c=200)
    await db.customers.update_one({"id": siap["x"]["id"]}, {"$set": {"lot_policy": "strict_single"}})
    await db.inventory_rolls.update_one({"id": besar}, {"$set": {"lot": "LOT-LAIN", "dye_lot": "LOT-LAIN"}})
    alamat = f"/sales-orders/{a['id']}/items/{siap['pid']}/release-rolls"
    await _kirim(klien, h, alamat, {"roll_ids": [kecil], "reason": "sebagian dulu", "untuk_pesanan": c["id"]})
    assert await _dapat(klien, h, c) == [100]
    t = (await klien.get(f"/api{alamat}/tujuan", headers=h, params={"roll_ids": besar})).json()
    assert [x["so_id"] for x in t["pilihan"]] == [b["id"]], t
    d = await _kirim(klien, h, alamat, {"roll_ids": [besar], "reason": "toko C mendesak", "untuk_pesanan": c["id"]}, 409)
    assert "tidak bisa dipakai" in d["detail"] and await _dapat(klien, h, a, b, c) == [200, 0, 100]


# ── butir 5: pintu lain yang membebaskan roll ───────────────────────────────────────────────────────────────────────
async def test_penyisihan_yang_dilepas_ditawarkan(klien, db, h, siap, tanpa_qc):
    po = await _po(db, siap, 200, "2027-01-05")
    await _tiba(klien, h, db, siap, po, 200)
    r = await db.inventory_rolls.find_one({"product_id": siap["pid"]})
    await _kirim(klien, h, f"/inventory/rolls/{r['id']}/earmark", {"ref_type": "customer", "ref_id": siap["a"]["id"]})
    b = await _pending(klien, h, siap["b"], siap, 200)
    assert await _dapat(klien, h, b) == [0]
    t = await klien.delete(f"/api/inventory/rolls/{r['id']}/earmark", headers=h)
    assert t.status_code == 200 and t.headers.get("x-pending-dibagikan") == "1", t.text
    assert await _dapat(klien, h, b) == [200]


async def test_cadangan_makloon_yang_batal_ditawarkan(klien, db, h, siap, tanpa_qc):
    from services import material_reservation_service as mres
    await _tiba(klien, h, db, siap, await _po(db, siap, 200, "2027-01-05"), 200)
    mko = uid("mko")
    m = await mres.reserve_for_mko({"id": mko, "mode": "process_only", "status": "draft", "entity_id": KSC, "mko_number": "MKO-UJI",
                                    "material_product_id": siap["pid"], "material_qty": 200, "from_warehouse_id": siap["wh"]}, "Orang")
    assert m["locked_qty"] == 200
    b = await _pending(klien, h, siap["b"], siap, 200)
    assert await _dapat(klien, h, b) == [0]
    await mres.release(mko, "order batal", "Orang")
    assert await _dapat(klien, h, b) == [200]


async def test_roll_yang_mendarat_di_tersedia_selalu_ditawarkan(klien, db, h, siap, antre):
    """Pintu yang tidak pernah menyebut pembagian pun ikut: cukup lewat `roll_state.transition` di dalam satu permintaan."""
    from services import pembagian, roll_state
    a, b, c, [r] = await antre([300])
    async with pembagian.kumpulkan():
        await roll_state.transition(r, "available", from_="reserved", reason="pintu baru yang lupa menawarkan",
                                    extra_set={"reserved_ref": None})
        assert await _dapat(klien, h, b, c) == [0, 0]
    assert await _dapat(klien, h, b, c) == [250, 50]


async def test_job_membagikan_yang_terlewat(klien, db, h, siap, antre):
    from services import alert_ops_service as ops
    a, b, c, [r] = await antre([300])
    await db.inventory_rolls.update_one({"id": r}, {"$set": {"status": "available", "reserved_ref": None}})   # tanpa lewat pintu mana pun
    baru = await _pending(klien, h, siap["x"], siap, 40)
    assert await _dapat(klien, h, b, c, baru) == [0, 0, 0]
    await ops.job_backorder_ready()
    assert await _dapat(klien, h, b, c, baru) == [250, 50, 0]


# ── butir 2: biayanya tidak mengikuti panjang antrean ───────────────────────────────────────────────────────────────
async def test_jawaban_batal_tidak_menunggu_pengisian(klien, db, h, siap, antre, monkeypatch):
    """Yang dikerjakan sebelum jawabannya: pesanan batal, roll bebas, dan satu hitungan pembagian. Tidak ada pesanan lain diisi."""
    from services import backorder_service as bo, pembagian
    a, b, c, _ = await antre([300])
    urut = []
    isi, berapa = bo._fill_order, pembagian._berapa

    async def catat_isi(*args, **kw):
        urut.append("isi")
        return await isi(*args, **kw)

    async def catat_berapa(kumpul):
        urut.append("jawab")
        return await berapa(kumpul)
    monkeypatch.setattr(bo, "_fill_order", catat_isi)
    monkeypatch.setattr(pembagian, "_berapa", catat_berapa)
    await _kirim(klien, h, f"/sales-orders/{a['id']}/cancel", {"reason": "toko tidak jadi"})
    assert urut and urut[0] == "jawab" and urut.count("jawab") == 1 and "isi" in urut[1:], urut
