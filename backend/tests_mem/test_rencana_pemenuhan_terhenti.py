"""Atur pemenuhan yang servernya mati di tengah: transaksi antar-PT dan PR lahir sebelum keputusannya tercatat di pesanan. Dikirim ulang atau
diteruskan penyapu, dokumen yang sudah lahir dipakai lagi (penandanya ditulis sejak lahir), tidak pernah yang kedua.

Tiap titik mati dan dua orang bersamaan diuji di MongoDB asli: `scripts/uji_mati/rencana_pemenuhan.py`."""
import importlib.util
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from test_GB_G1D_lot import _kain, _masuk, _pesan, _so, _toko

pytestmark = pytest.mark.anyio      # uji berparameter: tanpa ini parameternya hilang
KSC, KANDA = "ent_ksc", "ent_kanda"


class Mati(BaseException):
    """Bukan `Exception`: tidak tertangkap penangan galat mana pun, sama dengan proses yang mati."""


@pytest.fixture
async def s(klien, db, sesi):
    """Kurang 100: PT Kanda punya 60 + 70, artikelnya boleh dibeli ke pemasok."""
    from services.roll_service import rebuild_balance
    h = await sesi("admin@kainnusantara.id")
    pid = await _kain(db)
    so = await _so(db, await _pesan(klien, h, await _toko(db, "allow_mixed"), pid, 100, allow_backorder=True))
    for n in (60, 70):
        r = await _masuk(db, pid, "K", n)
        await db.inventory_rolls.update_one({"id": r["id"]}, {"$set": {"owner_entity_id": KANDA}})
        await db.inventory_balances.delete_many({"product_id": pid})
        await rebuild_balance(pid, r["warehouse_id"], KANDA)
    p = await db.products.find_one({"id": pid}, {"_id": 0, "template_id": 1})
    if not p.get("template_id"):
        await db.products.update_one({"id": pid}, {"$set": {"template_id": f"tpl_{pid}"}})
        await db.product_templates.insert_one({"id": f"tpl_{pid}", "name": "Uji", "status": "active"})
    await db.product_templates.update_one({"id": p.get("template_id") or f"tpl_{pid}"}, {"$set": {"restock_source": {"mode": "supplier"}}})
    r = await klien.post("/api/interco/prices/bulk", headers=h, json={"seller_entity_id": KANDA, "buyer_entity_id": KSC, "notes": "uji",
                                                                      "items": [{"product_id": pid, "unit_price": 7000}]})
    assert r.status_code == 200, r.text
    alamat = f"/api/sales-admin/orders/{so['id']}/fulfillment-plan"

    async def kirim(kunci="", interco=60, beli=25):
        o = (await klien.get(alamat, headers=h)).json()
        [ln] = o["lines"]
        isi = {"note": "", "lines": [{"product_id": pid, "interco": [{"entity_id": KANDA, "qty": interco}] if interco else [], "reorder_qty": beli}],
               "dilihat": {pid: {"kurang": ln["backorder_qty"], "direncanakan": ln["planned_qty"], "keputusan": len(o["decisions"])}}}
        return isi, (lambda: klien.post(alamat, headers={**h, **({"Idempotency-Key": kunci} if kunci else {})}, json=isi))

    async def isi():
        o = await db.sales_orders.find_one({"id": so["id"]}, {"_id": 0})
        return {"pin": await db.internal_requests.count_documents({"source_order_id": so["id"]}),
                "antar_pt": await db.interco_transactions.count_documents({"source_order_id": so["id"]}),
                "pr": await db.purchase_requisitions.count_documents({"source_ref_id": so["id"]}),
                "keputusan": [[(p["mode"], p["qty"]) for p in d["parts"]] for d in o.get("fulfillment_decisions") or []],
                "di_pesanan": len(o.get("restock_requests") or []), "amandemen": await db.doc_amendments.count_documents({"doc_id": so["id"]}),
                "terhenti": await db.niat_transaksi.count_documents({"doc_id": so["id"], "gl_status": {"$in": ["pending", "failed"]}})}
    return {"kirim": kirim, "isi": isi, "so": so["id"], "pid": pid, "h": h}


UTUH = {"pin": 1, "antar_pt": 2, "pr": 1, "keputusan": [[("interco", 60), ("reorder", 25)]], "di_pesanan": 1, "amandemen": 1, "terhenti": 0}


async def _matikan(monkeypatch, sasaran, nama, kerja, sesudah=False):
    """Server mati saat (atau tepat `sesudah`) fungsi itu dipanggil pertama kali."""
    asli = getattr(sasaran, nama)

    async def mati(*a, **kw):
        if sesudah:
            await asli(*a, **kw)
        raise Mati()
    with monkeypatch.context() as m:
        m.setattr(sasaran, nama, mati)
        with pytest.raises(BaseException):
            await kerja()


async def _nyala(db, so_id, menit):
    lalu = (datetime.now(timezone.utc) - timedelta(minutes=menit)).isoformat()
    await db.order_work_locks.update_many({}, {"$set": {"sampai": lalu}})
    await db.niat_transaksi.update_many({"doc_id": so_id}, {"$set": {"created_at": lalu, "updated_at": lalu}})
    for k in ("internal_requests", "interco_transactions"):
        await db[k].update_many({"source_order_id": so_id, "saga_lock": {"$exists": True}}, {"$set": {"saga_lock.started_at": lalu}})
    await db.idempotency_keys.update_many({"status": "in_progress"}, {"$set": {"expires_at": datetime.now(timezone.utc)}})


def _titik():
    from services import fulfillment_decision_service as fds, internal_request_service as irs, purchase_requisition_service as prs
    return {"permintaan lahir": (irs, "create", True), "transaksi lahir": (irs, "_ekor_transaksi", False), "PR lahir": (prs, "create_requisition", True),
            "sebelum tercatat": (fds, "_record", False), "sesudah tercatat, amandemennya belum": (fds, "catat_amandemen", False)}


@pytest.mark.parametrize("cara", ["penyapu", "layar_dimuat_ulang", "kunci_sama"])
@pytest.mark.parametrize("titik", ["permintaan lahir", "transaksi lahir", "PR lahir", "sebelum tercatat", "sesudah tercatat, amandemennya belum"])
async def test_dokumen_yang_sudah_lahir_dipakai_lagi(db, s, monkeypatch, titik, cara):
    from services import niat
    kunci = f"rencana-{titik}-{s['so']}" if cara == "kunci_sama" else ""
    _, kerja = await s["kirim"](kunci)
    sasaran, nama, sesudah = _titik()[titik]
    await _matikan(monkeypatch, sasaran, nama, kerja, sesudah)
    await _nyala(db, s["so"], 11 if cara == "penyapu" else 4)
    if cara == "penyapu":
        await niat.sapu()
    elif cara == "layar_dimuat_ulang":
        _, lagi = await s["kirim"]()            # pilihan baru: yang lama tidak pernah dijalankan atas namanya
        r = await lagi()
        if titik.startswith("sesudah"):         # keputusannya sudah tampil di layar dan orangnya sengaja menambah
            assert r.status_code == 200, r.text
            return
        if titik == "permintaan lahir":         # belum ada transaksi: permintaannya ditutup, pilihannya langsung jalan
            assert r.status_code == 200, r.text
            assert await s["isi"]() == {**UTUH, "pin": 2}
            pin = await db.internal_requests.find({"source_order_id": s["so"]}, {"_id": 0}).sort("created_at", 1).to_list(None)
            assert [p["status"] for p in pin] == ["cancelled", "converted"] and "memilih cara lain" in pin[0]["decision_reason"], pin
            return
        assert r.status_code == 409 and r.json()["detail"]["code"] == "RENCANA_LAMA_TERCATAT" and "60 transfer dari PT lain" in r.text, r.text
        if titik == "transaksi lahir":          # PR-nya belum: tidak ikut dibuat, orangnya memutuskan sisanya
            x = await s["isi"]()
            assert x["keputusan"] == [[("interco", 60)]] and (x["antar_pt"], x["pr"], x["terhenti"]) == (2, 0, 0), x
            r = await (await s["kirim"](interco=0))[1]()
            assert r.status_code == 200 and (await s["isi"]())["pr"] == 1, r.text
            return
    else:
        for _ in range(2):                      # pertama: "terputus, periksa dulu"; kedua: dijalankan
            r = await kerja()
        assert r.status_code == 200 and r.json()["decision"]["scope"] == "partial", r.text
    assert await s["isi"]() == UTUH, (titik, cara)
    so = await db.sales_orders.find_one({"id": s["so"]}, {"_id": 0})
    d = so["fulfillment_decisions"][0]
    pin = await db.internal_requests.find_one({"source_order_id": s["so"]}, {"_id": 0})
    assert pin["rencana_ref"] == f"{d['rencana_id']}:{KANDA}" and pin["status"] == "converted" and d["by"], "penandanya ditulis bersama permintaannya"
    assert d["parts"][0]["ref_id"] in [x["id"] async for x in db.interco_transactions.find({"source_order_id": s["so"]}, {"id": 1})]


async def test_saldo_dan_eliminasi_antar_pt_menyusul(db, s, monkeypatch):
    """Mati sesudah kedua jurnalnya terbit: saldo antar-PT dan eliminasi grupnya tidak hilang."""
    from services import interco_service as ics, niat
    _, kerja = await s["kirim"]()
    await _matikan(monkeypatch, ics, "_update_account_balance", kerja)
    [jual] = await db.interco_transactions.find({"source_order_id": s["so"], "role": "seller"}, {"_id": 0}).to_list(None)
    assert jual["gl_status"] == "posted" and not await db.intercompany_eliminations.count_documents({"source_g6_pair_id": jual["pair_id"]})
    await _nyala(db, s["so"], 11)
    await niat.sapu()
    assert await s["isi"]() == UTUH
    assert await db.intercompany_eliminations.count_documents({"source_g6_pair_id": jual["pair_id"]}) == 1
    assert not await db.interco_transactions.count_documents({"source_order_id": s["so"], "saga_lock": {"$exists": True}})


async def test_yang_ditolak_aturan_tidak_menggantung(db, s, monkeypatch):
    """Ditolak sebelum ada yang lahir: niatnya ditutup, tidak menahan rencana berikutnya. Sebagian gagal: yang sudah jalan tercatat."""
    from services import fulfillment_decision_service as fds, internal_request_service as irs

    async def tolak(*_a, **_k):
        raise irs.InternalRequestError("Kontrak harga internalnya berakhir.")
    with monkeypatch.context() as m:
        m.setattr(irs, "convert", tolak)
        r = await (await s["kirim"](beli=0))[1]()
    assert r.status_code == 400 and "Kontrak harga" in r.text, r.text
    assert (await s["isi"]())["terhenti"] == 0 and (await s["isi"]())["keputusan"] == []

    async def gagal(*_a, **_k):
        raise fds.FulfillmentError("PR ditolak.")
    with monkeypatch.context() as m:
        m.setattr(fds, "_reorder_supplier", gagal)
        r = await (await s["kirim"]())[1]()
    assert r.status_code == 400 and "bagian yang SUDAH dijalankan" in r.text, r.text
    x = await s["isi"]()
    assert x["keputusan"] == [[("interco", 60)]] and x["terhenti"] == 0, x


async def test_sudah_tidak_kurang_saat_diteruskan_tidak_membuat_dokumen(db, s, monkeypatch):
    """Mati sebelum ada yang lahir, lalu barangnya keburu datang: penyapu tidak membeli atau mengambil yang tidak perlu lagi."""
    from services import fulfillment_plan_service as fps, niat
    _, kerja = await s["kirim"]()
    await _matikan(monkeypatch, fps, "_execute", kerja)
    await _masuk(db, s["pid"], "A", 100)
    from services import backorder_service
    await backorder_service.auto_fulfill_backorders(s["pid"], KSC)
    await _nyala(db, s["so"], 11)
    await niat.sapu()
    x = await s["isi"]()
    assert (x["pin"], x["antar_pt"], x["pr"], x["keputusan"], x["terhenti"]) == (0, 0, 0, [], 0), x


async def test_rute_lama_ditutup_dan_menyebut_penggantinya(klien, s):
    r = await klien.post(f"/api/sales-admin/orders/{s['so']}/fulfillment-decision", headers=s["h"], json={"mode": "interco", "source_entity_id": KANDA})
    assert r.status_code == 410 and "Atur pemenuhan" in r.json()["detail"], r.text
    assert (await s["isi"]())["pin"] == 0


async def test_skrip_cek_memisahkan_yang_pasti_kembar(db, s):
    """Data lama: transaksi yang tidak tercatat di keputusan pesanannya disebut nomornya, dan tidak ada yang diubah."""
    spec = importlib.util.spec_from_file_location("cek_kembar", Path(__file__).resolve().parents[2] / "scripts/cek_data_2026_12_28_antar_pt_kembar.py")
    cek = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(cek)
    r = await (await s["kirim"](beli=0))[1]()
    assert r.status_code == 200, r.text

    async def cek_ini():
        h = await cek.periksa(db)
        return {g: [x for x in h[g] if x["pesanan_id"] == s["so"]] for g in ("pasti_kembar", "perlu_dilihat")}
    assert await cek_ini() == {"pasti_kembar": [], "perlu_dilihat": []}
    dua = await db.interco_transactions.find({"source_order_id": s["so"]}, {"_id": 0}).sort("role", -1).to_list(None)
    jual = dua[0]

    async def tambah(n, **ubah):                 # transaksi lain di pesanan yang sama
        for d in dua:
            await db.interco_transactions.insert_one({**d, "id": f"{d['id']}_{n}", "number": f"{d['number']}-{n}", "pair_id": f"{d['pair_id']}_{n}", **ubah})

    async def bersih():
        await db.interco_transactions.delete_many({"source_order_id": s["so"], "id": {"$nin": [d["id"] for d in dua]}})
        await db.interco_transactions.update_many({"source_order_id": s["so"]}, {"$set": {"items.0.quantity": 60.0}})
    dulu, nanti = "2020-01-01T00:00:00+00:00", "2090-01-01T00:00:00+00:00"
    sebelum = await db.interco_transactions.count_documents({})
    await tambah("2", created_at=dulu)           # yang pertama tidak tercatat, yang kedua sama persis: seperti yang dulu lahir sesudah server mati
    x = await cek_ini()
    [k] = x["pasti_kembar"]
    assert [(t["nomor_penjual"], t["tercatat"]) for t in k["transaksi"]] == [(jual["number"] + "-2", False), (jual["number"], True)] and k["jumlah"] == 120, k
    assert await db.interco_transactions.count_documents({}) == sebelum + 2, "tidak menulis"
    await bersih()
    # permintaan sales yang sah dari menu Antar-PT: 30 + 30 untuk kekurangan 60, tidak pernah tercatat sebagai keputusan
    await db.interco_transactions.update_many({"source_order_id": s["so"]}, {"$set": {"items.0.quantity": 30.0}})
    await tambah("3", created_at=nanti, notes="Dari permintaan internal PIN-1", items=[{**jual["items"][0], "quantity": 30.0}])
    assert await cek_ini() == {"pasti_kembar": [], "perlu_dilihat": []}
    await tambah("4", created_at=nanti, notes="Dari permintaan internal PIN-2", items=[{**jual["items"][0], "quantity": 60.0}])
    x = await cek_ini()
    assert not x["pasti_kembar"] and "diambil dari PT lain 120, padahal yang dipesan 100" in x["perlu_dilihat"][0]["sebab"], x
    await bersih()
    # satu yang tidak tercatat, lalu orangnya membeli ke pemasok
    await db.sales_orders.update_one({"id": s["so"]}, {"$set": {"fulfillment_decisions": [{"mode": "reorder", "at": nanti, "products": [s["pid"]], "parts": [
        {"mode": "reorder", "product_id": s["pid"], "qty": 60}]}]}})
    x = await cek_ini()
    assert not x["pasti_kembar"] and "juga dibeli ke pemasok" in x["perlu_dilihat"][0]["sebab"], x


# ── jalan lain yang melahirkan dokumennya dulu ──────────────────────────────────────────────────────────────────────
async def _dua_kali(klien, db, s, monkeypatch, sasaran, nama, alamat, isi, sesudah=False, kunci=""):
    """Mati di tengah, lalu kiriman yang sama diulang dengan kunci tekanannya. → jawaban terakhir"""
    kirim = lambda: klien.post(alamat, headers={**s["h"], "Idempotency-Key": kunci}, json=isi)    # noqa: E731
    await _matikan(monkeypatch, sasaran, nama, kirim, sesudah)
    await db.idempotency_keys.update_many({"status": "in_progress"}, {"$set": {"expires_at": datetime.now(timezone.utc)}})
    lalu = (datetime.now(timezone.utc) - timedelta(minutes=11)).isoformat()
    for k in ("internal_requests", "interco_transactions"):
        await db[k].update_many({"saga_lock": {"$exists": True}}, {"$set": {"saga_lock.started_at": lalu}})
    await kirim()
    return await kirim()


async def test_transaksi_langsung_yang_dikirim_ulang_tidak_kembar(klien, db, s, monkeypatch):
    from services import interco_service as ics
    isi = {"seller_entity_id": KANDA, "buyer_entity_id": KSC, "items": [{"product_id": s["pid"], "quantity": 60}], "submit_now": True}
    r = await _dua_kali(klien, db, s, monkeypatch, ics, "_update_account_balance", "/api/interco/transactions", isi, kunci=f"lsg-{s['pid']}")
    assert r.status_code == 200, r.text
    semua = await db.interco_transactions.find({"items.product_id": s["pid"]}, {"_id": 0}).to_list(None)
    assert len(semua) == 2 and {x["gl_status"] for x in semua} == {"posted"} and not any("saga_lock" in x for x in semua), [x["number"] for x in semua]
    assert await db.intercompany_eliminations.count_documents({"source_g6_pair_id": semua[0]["pair_id"]}) == 1
    r = await klien.post("/api/interco/transactions", headers={**s["h"], "Idempotency-Key": f"lsg-baru-{s['pid']}"}, json=isi)
    assert r.status_code == 200 and await db.interco_transactions.count_documents({"items.product_id": s["pid"]}) == 4, "tekanan yang memang baru tetap transaksi baru"


async def test_permintaan_dari_antrean_dituntaskan_penyapu(klien, db, s, monkeypatch):
    """Transaksinya sudah lahir tetapi permintaannya masih tertulis diajukan: tidak dibiarkan bisa ditolak orang."""
    from services import internal_request_service as irs, niat
    p = (await klien.post("/api/internal-requests", headers=s["h"], json={"items": [{"product_id": s["pid"], "quantity": 60}], "reason": "stok kurang"})).json()
    asli = irs._entity_name
    alamat, isi = f"/api/internal-requests/{p['id']}/convert", {"source_entity_id": KANDA, "submit_now": True}

    async def mati(eid):      # dipanggil di antara transaksinya lahir dan permintaannya ditandai
        if await db.interco_transactions.count_documents({"source_request_id": p["id"]}):
            raise Mati()
        return await asli(eid)
    with monkeypatch.context() as m:
        m.setattr(irs, "_entity_name", mati)
        with pytest.raises(BaseException):
            await klien.post(alamat, headers=s["h"], json=isi)
    d = await db.internal_requests.find_one({"id": p["id"]}, {"_id": 0})
    assert d["status"] == "submitted" and d["saga_lock"]["action"] == "internal_request_convert"
    await db.internal_requests.update_one({"id": p["id"]}, {"$set": {"saga_lock.started_at": (datetime.now(timezone.utc) - timedelta(minutes=11)).isoformat()}})
    await niat.sapu()
    d = await db.internal_requests.find_one({"id": p["id"]}, {"_id": 0})
    assert d["status"] == "converted" and d["interco_pair_id"] and "saga_lock" not in d
    assert await db.interco_transactions.count_documents({"source_request_id": p["id"]}) == 2


async def test_restock_yang_dikirim_ulang_mencatat_dan_mengabari(klien, db, s, monkeypatch):
    from services import purchase_requisition_service as prs
    r = await _dua_kali(klien, db, s, monkeypatch, prs, "create_requisition", f"/api/sales-orders/{s['so']}/repeat-restock",
                        {"items": [{"product_id": s["pid"], "quantity": 25}], "reason": "kurang"}, sesudah=True, kunci=f"rst-{s['so']}")
    assert r.status_code == 200 and r.json()["pr"]["number"], r.text
    x = await s["isi"]()
    assert (x["pr"], x["di_pesanan"]) == (1, 1), x


# ── temuan tinjauan 28 Des: rencana yang ditolak, pilihan lain, dan pesanan yang berubah selagi server mati ─────────────
async def _tolak_akun(db):
    """Akun piutang antar-PT penjualnya tidak ada; → pemulihnya."""
    from services import gl_service as gl
    lama = await db.gl_accounts.find({"code": gl.ACC_IC_AR}, {"_id": 0}).to_list(None)
    await db.gl_accounts.delete_many({"code": gl.ACC_IC_AR})
    getattr(gl, "bust_accounts_cache", lambda: None)()

    async def pulih():
        if lama:
            await db.gl_accounts.insert_many([dict(x) for x in lama])
        getattr(gl, "bust_accounts_cache", lambda: None)()
    return pulih


async def _tolak_bulan(db):
    """Bulan berjalan PT pembeli ditutup lewat catatan penutupannya."""
    from pembantu import tutup_periode
    from services.book_date import tanggal_buku
    from core_utils import now_iso
    rec = await tutup_periode(KSC, tanggal_buku(now_iso())[:7])

    async def pulih():
        await db.period_closings.delete_one({"id": rec["id"]})
    return pulih


@pytest.mark.parametrize("sebab", ["akun", "bulan"])
async def test_ditolak_pemeriksaan_jurnal_menyebut_sebabnya_dan_tidak_mengunci(db, s, sebab):
    pulih = await (_tolak_akun if sebab == "akun" else _tolak_bulan)(db)
    try:
        r = await (await s["kirim"](beli=0))[1]()
        assert r.status_code == 400, r.text
        pesan = r.json()["detail"]
        assert ("Bagan Akun" in pesan) if sebab == "akun" else ("DITUTUP" in pesan and "dibuka" in pesan), pesan
        x = await s["isi"]()
        assert (x["antar_pt"], x["keputusan"], x["terhenti"]) == (0, [], 0), x
        [pin] = await db.internal_requests.find({"source_order_id": s["so"]}, {"_id": 0}).to_list(None)
        assert pin["status"] == "cancelled" and pin["decision_reason"] and "saga_lock" not in pin
        r = await (await s["kirim"](interco=0))[1]()              # selagi penyebabnya belum dibetulkan, cara lain tetap bisa dipilih
        assert r.status_code == 200, r.text
    finally:
        await pulih()
    x = await s["isi"]()
    assert (x["antar_pt"], x["pr"], x["keputusan"]) == (0, 1, [[("reorder", 25)]]), "rencana yang ditolak tidak pernah berjalan sendiri"


async def test_pilihan_lain_tidak_menjalankan_rencana_yang_gagal(db, s, monkeypatch):
    """Rencana lama yang gagal di tengah (niatnya `failed`, atau tertinggal dari versi sebelumnya) ditutup, bukan dijalankan."""
    from services import interco_service as ics

    async def rusak(*_a, **_k):
        raise RuntimeError("koneksi putus")
    with monkeypatch.context() as m:
        m.setattr(ics, "create", rusak)
        assert (await (await s["kirim"](beli=0))[1]()).status_code == 500
    x = await s["isi"]()
    assert (x["terhenti"], x["antar_pt"]) == (0, 0), "belum ada yang lahir: tidak ada yang menggantung"
    n = await db.niat_transaksi.find_one({"doc_id": s["so"], "jenis": "rencana_pemenuhan"}, {"_id": 0})
    await db.niat_transaksi.update_one({"id": n["id"]}, {"$set": {"gl_status": "failed", "gl_error": "koneksi putus"}})
    await db.internal_requests.update_one({"source_order_id": s["so"]}, {"$set": {"status": "submitted"}})
    r = await (await s["kirim"](interco=0))[1]()
    assert r.status_code == 200, r.text
    x = await s["isi"]()
    assert (x["antar_pt"], x["pr"], x["keputusan"], x["terhenti"]) == (0, 1, [[("reorder", 25)]], 0), x
    assert (await db.internal_requests.find_one({"source_order_id": s["so"]}))["status"] == "cancelled"


async def test_rencana_terhenti_bisa_dibatalkan_dari_posting_gagal(klien, db, s, monkeypatch):
    from services import internal_request_service as irs
    _, kerja = await s["kirim"]()
    await _matikan(monkeypatch, irs, "_ekor_transaksi", kerja)          # transaksinya sudah lahir, PR-nya belum
    await _nyala(db, s["so"], 11)
    r = (await klien.get("/api/finance/posting-failures", headers=s["h"], params={"kind": "niat_transaksi"})).json()
    [b] = [x for x in r["items"] if x["id"] == (await db.niat_transaksi.find_one({"doc_id": s["so"], "jenis": "rencana_pemenuhan"}))["id"]]
    assert b["bisa_batal"] and "tetap ada dan dicatat" in b["pesan_batal"], b
    r = await klien.post(f"/api/finance/posting-failures/niat_transaksi/{b['id']}/batalkan", headers=s["h"])
    assert r.status_code == 200, r.text
    x = await s["isi"]()
    assert x["keputusan"] == [[("interco", 60)]] and (x["antar_pt"], x["pr"], x["terhenti"]) == (2, 0, 0), x


@pytest.mark.parametrize("sela", ["batal", "dikurangi", "datang", "stok_pt_lain_habis", "harga_berakhir"])
@pytest.mark.parametrize("titik", ["permintaan lahir", "kunci permintaannya tertinggal"])
async def test_penyapu_tidak_mengambil_untuk_keadaan_yang_sudah_lain(db, s, monkeypatch, titik, sela):
    """Mati sesudah permintaannya lahir tetapi sebelum transaksinya, lalu pesanannya berubah: tidak ada transaksi dan PR yang lahir."""
    from services import backorder_service, interco_service as ics, internal_request_service as irs, niat
    _, kerja = await s["kirim"]()
    if titik == "permintaan lahir":
        await _matikan(monkeypatch, irs, "create", kerja, sesudah=True)
    else:
        await _matikan(monkeypatch, ics, "create", kerja)
        assert (await db.internal_requests.find_one({"source_order_id": s["so"]}))["saga_lock"]["action"] == irs.AKSI_KONVERSI
    if sela == "batal":
        await db.sales_orders.update_one({"id": s["so"]}, {"$set": {"status": "cancelled"}})
    elif sela == "dikurangi":
        await db.sales_orders.update_one({"id": s["so"]}, {"$set": {"backorders.0.backorder_qty": 50}})
    elif sela == "datang":
        await _masuk(db, s["pid"], "A", 100)
        await backorder_service.auto_fulfill_backorders(s["pid"], KSC)
    elif sela == "stok_pt_lain_habis":
        await db.inventory_rolls.update_many({"product_id": s["pid"], "owner_entity_id": KANDA}, {"$set": {"status": "committed"}})
        from services.roll_service import rebuild_balance
        await rebuild_balance(s["pid"], (await db.inventory_rolls.find_one({"product_id": s["pid"]}))["warehouse_id"], KANDA)
    else:
        await db.supplier_contracts.update_many({}, {"$set": {"status": "expired"}})
    await _nyala(db, s["so"], 11)
    h = await niat.sapu()
    assert not [x for x in h["sisa"] if x["jenis"] == "niat_transaksi"], "yang ditutup karena keadaannya sudah lain bukan sisa pekerjaan"
    x = await s["isi"]()
    assert (x["antar_pt"], x["pr"], x["keputusan"], x["terhenti"]) == (0, 0, [], 0), (sela, x)
    [pin] = await db.internal_requests.find({"source_order_id": s["so"]}, {"_id": 0}).to_list(None)
    assert pin["status"] == "cancelled" and pin["decision_reason"].startswith("Tidak jadi: ") and "saga_lock" not in pin, pin
    if sela in ("batal", "dikurangi"):
        assert {"batal": "sudah batal", "dikurangi": "sudah berubah"}[sela] in pin["decision_reason"], pin["decision_reason"]


async def test_sebab_galat_bukan_nama_metode():
    from services import niat
    from services.fulfillment_decision_service import FulfillmentError
    assert niat._pesan(FulfillmentError("Stoknya habis.")) == "Stoknya habis." == niat._pesan(FulfillmentError("Stoknya habis.", code="X"))
