"""G4-B putaran 2 — barang retur di truk: posisi mengikuti perjalanan yang benar-benar membawanya, HP sopir menampilkan persis yang masih
di truknya, dan retur yang ditolak di tengah jalan punya jalan pulang ke pelanggan.

Matinya server di tiap tulisan diuji di MongoDB asli lewat `scripts/uji_mati/jemput_retur.py`."""
from datetime import datetime, timedelta, timezone

import pytest

from tests_mem import pembantu_kirim as pk
from tests_mem.pembantu_kirim import armada
from pembantu_rqc import buat_qc2, dunia_rqc, larik_bertapis, nyalakan_qc2, pindai, setujui

pytestmark = pytest.mark.anyio
PJ, SR = "/api/logistics/perjalanan", "/api/sales-returns"
BAG = {}


@pytest.fixture(scope="module", autouse=True)
async def _siap(db, akun, sesi, kepala_admin, tmp_path_factory):
    from services import storage_service
    mp = pytest.MonkeyPatch()
    mp.setattr(storage_service, "STORAGE_DIR", tmp_path_factory.mktemp("truk"))
    await nyalakan_qc2()
    d = await pk.buat_dunia(db, akun, sesi, kepala_admin)
    sopir2 = await akun("driver", entitas=("ent_ksc",))
    BAG.update(d=d, d2={**d, "sopir": sopir2, "h_sopir": await sesi(sopir2)}, db=db, sesi=sesi)
    with larik_bertapis():
        yield
    mp.undo()


@pytest.fixture(autouse=True)
async def _truk_lepas(_siap):
    """Uji yang merah di tengah jalan tidak menahan truk dan sopirnya bagi uji sesudahnya."""
    yield
    db = BAG["db"]
    await db.perjalanan_kirim.update_many({"status": {"$in": ["disusun", "berangkat"]}}, {"$set": {"status": "batal"}})
    await db.fleet_vehicles.update_many({}, {"$set": {"status": "available"}})


async def _dunia():
    w = await dunia_rqc(BAG["db"])
    return w, await BAG["sesi"](w["sales"])


async def _qc2(klien, h, w, h_sales, *kode):
    """Retur dua tahap disetujui, minta dijemput. → (id, nomor)"""
    ret = (await buat_qc2(klien, h_sales, w, [{"kode": k} for k in kode]))[0]
    await BAG["db"].sales_returns.update_one({"id": ret["id"]}, {"$set": {"return_plan": {"cara": "dijemput", "date": pk.hari(1), "address": {"city": "Bandung"}}}})
    await setujui(klien, h, ret["id"])
    return ret["id"], ret["number"]


async def _lama(w, *kode):
    """Retur alur lama yang sudah disetujui dan minta dijemput. → (id, nomor)"""
    from core_utils import now_iso
    db, sr, so = BAG["db"], pk.uid("sr"), w["so"]["B" if "B1" in kode else "A"]
    ids = {w["rolls"][k]["id"]: w["rolls"][k]["length"] for k in kode}
    await db.sales_returns.insert_one({
        "id": sr, "number": f"RJ/TRK/{sr[-6:]}", "entity_id": w["entity_id"], "status": "approved", "order_id": so["id"], "order_number": so["number"],
        "customer_id": w["sari"]["id"], "customer_name": "Toko Sari", "created_at": now_iso(), "warehouse_id": w["gdj"], "sales_id": w["sales"]["id"],
        "return_plan": {"cara": "dijemput", "date": pk.hari(1)},
        "items": [{"product_id": w["produk"], "product_name": "Kain Uji RQC", "quantity_returned": sum(ids.values()) or 10, "unit": "yard", "condition": "ok",
                   "reason": "salah warna", "roll_ids": list(ids), "roll_qtys": ids}]})
    return sr, f"RJ/TRK/{sr[-6:]}"


async def _susun(klien, d, gudang, *rid, i=0, jalan=True):
    p = await pk.perjalanan(klien, d, {**armada(d, i), "warehouse_id": gudang, "jemput": list(rid)}, [])
    if jalan:
        await _jalan(klien, d, p)
    return p


async def _jalan(klien, d, p):
    r = await klien.post(f"{PJ}/{p['id']}/berangkat", headers=d["h_sopir"])
    assert r.status_code == 200, r.text


async def _hasil(klien, d, p, rid, hasil="dibawa", catatan="", status=200):
    r = await klien.post(f"{PJ}/{p['id']}/jemput/{rid}", headers=d["h_sopir"], data={"hasil": hasil, "catatan": catatan},
                         files=None if hasil == "gagal" else {"file": ("retur.png", pk.PNG, "image/png")})
    assert r.status_code == status, r.text
    return r.json()


async def _posisi(klien, h, rid):
    r = await klien.get(f"{SR}/{rid}", headers=h)
    assert r.status_code == 200, r.text
    return r.json()["posisi"]


async def _hp(klien, d, p):
    """Yang dilihat sopir untuk perjalanan ini: {retur: (harus ke gudang, harus ke toko)}; None = tidak ada di daftarnya."""
    rows = (await klien.get(PJ, headers=d["h_sopir"], params={"page_size": 100, "saya": True})).json()["items"]
    x = next((y for y in rows if y["id"] == p["id"]), None)
    return x and {j["return_id"]: tuple((j.get("di_truk") or {}).get(k, 0) for k in ("gudang", "toko")) for j in x["jemput"]}


async def _tolak(klien, h, rid):
    r = await klien.post(f"{SR}/{rid}/reject", headers=h, json={"notes": "barang tidak jadi diretur"})
    assert r.status_code == 200, r.text


async def _kabar(rid, user=None):
    q = {"type": "posisi_retur", "ref": {"$regex": f"^{rid}:"}, **({"recipient_user": user["id"]} if user else {})}
    return [(n["title"], n["body"]) async for n in BAG["db"].notifications.find(q, {"_id": 0}).sort("created_at", 1)]


# ── 2. posisi mengikuti perjalanan yang berlaku ─────────────────────────────────────────────────────────────────────
@pytest.mark.parametrize("bentuk", ("dua tahap", "alur lama"))
async def test_posisi_mengikuti_perjalanan_yang_membawanya(klien, db, kepala_admin, bentuk):
    """Dijadwalkan ulang ke perjalanan yang DIBUAT lebih dulu: gudang tujuannya milik perjalanan itu, bukan milik yang gagal."""
    w, hs = await _dunia()
    d, d2 = BAG["d"], BAG["d2"]
    nama = {g["id"]: g["name"] async for g in db.warehouses.find({"id": {"$in": [w["gdj"], w["rcm"]]}}, {"_id": 0, "id": 1, "name": 1})}
    if bentuk == "dua tahap":
        (x, _), (y, _) = await _qc2(klien, kepala_admin, w, hs, "R1"), await _qc2(klien, kepala_admin, w, hs, "R2")
    else:
        (x, _), (y, _) = await _lama(w, "R1"), await _lama(w, "R2")
    a = await _susun(klien, d, w["gdj"], x, jalan=False)
    b = await _susun(klien, d2, w["rcm"], y, i=1)
    await _hasil(klien, d2, b, y, "gagal", "Toko tutup")
    assert (await _posisi(klien, hs, y))["langkah"][0]["teks"] == "Jadwalkan jemput ulang"
    await pk.perjalanan(klien, d, {**armada(d), "warehouse_id": w["gdj"], "jemput": [x, y], "versi": (await db.perjalanan_kirim.find_one({"id": a["id"]}))["versi"]}, [], pid=a["id"])
    assert (await _posisi(klien, hs, y))["langkah"][0]["teks"] == f"Jemput barang ({a['number']})"
    await _jalan(klien, d, a)
    await _hasil(klien, d, a, y)
    p = await _posisi(klien, hs, y)
    assert p["kunci"] == "jalan" and p["teks"] == f"Dibawa sopir {d['sopir']['name']} ke {nama[w['gdj']]}" and p["tujuan"] == nama[w["gdj"]], p
    await _hasil(klien, d, a, x)


# ── 3. HP sopir ─────────────────────────────────────────────────────────────────────────────────────────────────────
async def test_hp_sopir_menampilkan_persis_yang_masih_di_truk(klien, db, kepala_admin):
    w, hs = await _dunia()
    d = BAG["d"]
    rid, _ = await _qc2(klien, kepala_admin, w, hs, "B1", "B2")
    p = await _susun(klien, d, w["gdj"], rid)
    assert await _hp(klien, d, p) == {rid: (0, 0)}
    await _hasil(klien, d, p, rid)
    assert await _hp(klien, d, p) == {rid: (2, 0)}
    assert await _hp(klien, BAG["d2"], p) is None      # sopir lain tidak melihatnya
    await pindai(klien, kepala_admin, rid, "received", w["rolls"]["B1"]["roll_no"], w["gdj"])
    assert await _hp(klien, d, p) == {rid: (1, 0)}     # satu roll masih di truk walau returnya sudah "di gudang"
    assert any(b.startswith("Toko Sari: 1 dari 2 roll") for _, b in await _kabar(rid, w["sales"]))
    await pindai(klien, kepala_admin, rid, "received", w["rolls"]["B2"]["roll_no"], w["gdj"])
    assert await _hp(klien, d, p) == {rid: (0, 0)}     # hilang tepat sesudah roll terakhir
    tiba = [b for t, b in await _kabar(rid, w["sales"]) if "tiba di" in t]
    assert tiba == ["Toko Sari: 2 roll sudah diterima gudang."]      # satu kabar, menyebut jumlah akhirnya
    from pembantu_rqc import buat_kiriman
    m = await buat_kiriman(klien, kepala_admin, w, ["B1", "B2"])
    r = await klien.post(f"/api/sales-returns-manifests/{m['id']}/dispatch", headers=kepala_admin, json={})
    assert r.status_code == 200, r.text
    assert await _hp(klien, d, p) == {rid: (0, 0)}     # dikirim lewat ekspedisi: tidak kembali ke truk
    assert (await _posisi(klien, hs, rid))["pemegang"] == "Ekspedisi JNE"


async def test_gudang_memindai_lebih_dulu_tidak_ada_kabar_dibawa_sopir(klien, db, kepala_admin):
    w, hs = await _dunia()
    d = BAG["d"]
    rid, _ = await _qc2(klien, kepala_admin, w, hs, "R1")
    p = await _susun(klien, d, w["gdj"], rid)
    from pembantu_rqc import ambil
    await ambil(klien, hs, rid, w["rolls"]["R1"]["roll_no"])
    await pindai(klien, kepala_admin, rid, "received", w["rolls"]["R1"]["roll_no"], w["gdj"])
    await _hasil(klien, d, p, rid)
    assert await _hp(klien, d, p) == {rid: (0, 0)}
    assert not [t for t, _ in await _kabar(rid) if "dibawa sopir" in t]
    assert (await _posisi(klien, hs, rid))["kunci"] == "gudang"


# ── 4. ditolak saat terjadwal atau di truk ──────────────────────────────────────────────────────────────────────────
@pytest.mark.parametrize("jalan", (False, True), ids=("disusun", "berangkat"))
async def test_ditolak_saat_terjadwal_keluar_dari_tugas_sopir(klien, db, kepala_admin, jalan):
    w, hs = await _dunia()
    d = BAG["d"]
    rid, nomor = await _qc2(klien, kepala_admin, w, hs, "R1")
    p = await _susun(klien, d, w["gdj"], rid, jalan=jalan)
    await _tolak(klien, kepala_admin, rid)
    x = await db.perjalanan_kirim.find_one({"id": p["id"]}, {"_id": 0})
    assert x["jemput"] == [] and x["status"] == ("selesai" if jalan else "batal"), x["status"]
    assert (await db.fleet_vehicles.find_one({"id": d["mobil"][0]}))["status"] == "available"
    judul = [t for t, _ in await _kabar(rid, d["sopir"])]
    assert judul == [f"Retur {nomor} tidak jadi dijemput"]
    y = await _posisi(klien, hs, rid)
    assert (y["kunci"], y["teks"], y["langkah"]) == ("tuntas", "Tetap di pelanggan", []), y
    r = await klien.post(f"{PJ}/{p['id']}/jemput/{rid}", headers=d["h_sopir"], data={"hasil": "dibawa"}, files={"file": ("a.png", pk.PNG, "image/png")})
    assert r.status_code == 409, r.text      # layar sopir yang belum dimuat ulang


async def test_jemputan_lain_di_perjalanan_yang_sama_tetap(klien, db, kepala_admin):
    w, hs = await _dunia()
    d = BAG["d"]
    (a, _), (b, _) = await _qc2(klien, kepala_admin, w, hs, "R1"), await _qc2(klien, kepala_admin, w, hs, "R2")
    p = await _susun(klien, d, w["gdj"], a, b)
    await _tolak(klien, kepala_admin, a)
    x = await db.perjalanan_kirim.find_one({"id": p["id"]}, {"_id": 0})
    assert x["status"] == "berangkat" and [j["return_id"] for j in x["jemput"]] == [b]
    await _hasil(klien, d, p, b)


async def _ditolak_di_truk(klien, h, bentuk, *, i=0):
    w, hs = await _dunia()
    d = BAG["d"]
    rid, nomor = await _qc2(klien, h, w, hs, "B1", "B2") if bentuk == "dua tahap" else await _lama(w, *(() if bentuk == "lama tanpa roll" else ("B1", "B2")))
    p = await _susun(klien, d, w["gdj"], rid)
    await _hasil(klien, d, p, rid)
    await _tolak(klien, h, rid)
    return w, hs, d, rid, nomor, p


BENTUK = ("dua tahap", "alur lama", "lama tanpa roll")


@pytest.mark.parametrize("bentuk", BENTUK)
async def test_ditolak_di_truk_sopir_mengembalikan_ke_pelanggan(klien, db, kepala_admin, bentuk):
    w, hs, d, rid, nomor, p = await _ditolak_di_truk(klien, kepala_admin, bentuk)
    n = 1 if bentuk == "lama tanpa roll" else 2
    y = await _posisi(klien, hs, rid)
    assert y["kunci"] == "kembalikan" and y["teks"].startswith(f"Dibawa sopir {d['sopir']['name']}") and d["sopir"]["name"] in y["pemegang"], y
    assert [x["teks"] for x in y["langkah"]] == ["Kembalikan barang ke pelanggan", "atau terima dulu di gudang"], y["langkah"]
    assert await _hp(klien, d, p) == {rid: (0, n)}
    assert (await _kabar(rid, d["sopir"]))[-1][0] == f"Kembalikan barang retur {nomor}"
    daftar = (await klien.get(SR, headers=hs, params={"posisi": "kembalikan", "page": 1, "page_size": 100})).json()
    assert rid in {x["id"] for x in daftar["items"]} and daftar["total"] == len(daftar["items"])

    url = f"{PJ}/{p['id']}/jemput/{rid}/kembalikan"
    assert (await klien.post(url, headers=d["h_sopir"])).status_code == 400                               # wajib foto
    assert (await klien.post(url, headers=BAG["d2"]["h_sopir"], files={"file": ("a.png", pk.PNG, "image/png")})).status_code in (403, 404)
    r = await klien.post(url, headers=d["h_sopir"], files={"file": ("a.png", pk.PNG, "image/png")})
    assert r.status_code == 200, r.text
    assert await _hp(klien, d, p) == {rid: (0, 0)}
    y = await _posisi(klien, hs, rid)
    assert (y["kunci"], y["langkah"]) == ("tuntas", []) and "ikembalikan ke pelanggan" in y["teks"], y
    sj = await db.shipments.find({"return_id": rid, "kind": "return_back"}, {"_id": 0}).to_list(5)
    assert len(sj) == 1 and sj[0]["status"] == "dispatched" and len(sj[0]["rolls"]) == (0 if n == 1 else 2) and sj[0]["quantity"] > 0, sj
    assert (await klien.post(url, headers=d["h_sopir"], files={"file": ("a.png", pk.PNG, "image/png")})).status_code == 409
    assert await db.shipments.count_documents({"return_id": rid, "kind": "return_back"}) == 1
    t = (await klien.get(f"{SR}/{rid}/timeline", headers=hs)).json()
    assert any(e["doc_no"] == sj[0]["shipment_no"] for e in t["events"]), [e["title"] for e in t["events"]]
    assert await db.niat_transaksi.count_documents({"doc_id": rid, "gl_status": {"$in": ["pending", "failed"]}}) == 0


@pytest.mark.parametrize("bentuk", BENTUK[:2])
async def test_ditolak_di_truk_diterima_dulu_di_gudang_lalu_dikembalikan(klien, db, kepala_admin, bentuk):
    w, hs, d, rid, nomor, p = await _ditolak_di_truk(klien, kepala_admin, bentuk)
    g = await db.warehouses.find_one({"id": w["gdj"]}, {"_id": 0})
    ids = [w["rolls"][k]["id"] for k in ("B1", "B2")]
    stok = {r["id"]: r["status"] async for r in db.inventory_rolls.find({"id": {"$in": ids}}, {"_id": 0, "id": 1, "status": 1})}
    assert rid in {x["id"] for x in (await klien.get(SR, headers=d["h_gdg"], params={"page": 1, "page_size": 100})).json()["items"]}
    await pindai(klien, d["h_gdg"], rid, "received", w["rolls"]["B1"]["roll_no"], w["gdj"])
    assert await _hp(klien, d, p) == {rid: (0, 1)}
    await pindai(klien, d["h_gdg"], rid, "received", w["rolls"]["B2"]["roll_no"], w["gdj"])
    assert await _hp(klien, d, p) == {rid: (0, 0)}
    y = await _posisi(klien, hs, rid)
    assert y["kunci"] == "kembalikan" and y["teks"].startswith(f"Di {g['name']}") and y["pemegang"] == g["name"], y
    assert [x["teks"] for x in y["langkah"]] == ["Kembalikan barang ke pelanggan"], y["langkah"]
    assert stok == {r["id"]: r["status"] async for r in db.inventory_rolls.find({"id": {"$in": ids}}, {"_id": 0, "id": 1, "status": 1})}      # bukan stok kita
    url = f"{SR}/{rid}/kembalikan"
    assert (await klien.post(url, headers=d["h_gdg"], json={"note": ""})).status_code == 400
    r = await klien.post(url, headers=d["h_gdg"], json={"note": "Diambil lagi oleh toko"})
    assert r.status_code == 200, r.text
    y = await _posisi(klien, hs, rid)
    assert (y["kunci"], y["langkah"]) == ("tuntas", []), y
    sj = await db.shipments.find({"return_id": rid, "kind": "return_back"}, {"_id": 0}).to_list(5)
    assert len(sj) == 1 and sj[0]["shipment_no"] == r.json()["shipment_no"] and len(sj[0]["rolls"]) == 2, sj
    assert (await klien.post(url, headers=d["h_gdg"], json={"note": "Diambil lagi oleh toko"})).status_code == 409


async def test_kembalikan_per_roll_dari_layar_gudang_juga_bersurat_jalan(klien, db, kepala_admin):
    w, hs, d, rid, nomor, p = await _ditolak_di_truk(klien, kepala_admin, "dua tahap")
    await pindai(klien, kepala_admin, rid, "received", w["rolls"]["B1"]["roll_no"], w["gdj"])
    r = await klien.post(f"{SR}/{rid}/qc2/return-to-customer", headers=kepala_admin, json={"codes": [w["rolls"]["B1"]["roll_no"]], "note": "Diambil lagi oleh toko"})
    assert r.status_code == 200 and r.json()["event"]["stage"] == "returned", r.text
    assert await db.shipments.count_documents({"return_id": rid, "kind": "return_back"}) == 1
    assert await _hp(klien, d, p) == {rid: (0, 1)}
    assert (await _posisi(klien, hs, rid))["kunci"] == "kembalikan"


# ── 6. mati di tengah ───────────────────────────────────────────────────────────────────────────────────────────────
async def _sapu():
    from services import niat
    db = BAG["db"]
    async for n in db.niat_transaksi.find({}, {"_id": 0, "id": 1, "created_at": 1}):      # semuanya mundur bersama: urutannya tetap
        dulu = (datetime.fromisoformat(n["created_at"]) - timedelta(minutes=niat.BASI_MENIT + 1)).isoformat()
        await db.niat_transaksi.update_one({"id": n["id"]}, {"$set": {"created_at": dulu, "updated_at": dulu}})
    await db.order_work_locks.delete_many({})
    return await niat.sapu()


@pytest.mark.parametrize("lewat", ("penyapu", "ditekan lagi"))
async def test_mati_sesudah_dibawa_perjalanannya_tetap_selesai(klien, db, kepala_admin, monkeypatch, lewat):
    from services import perjalanan_service as pj
    from tests_mem.awan_palsu import ProsesMati
    from tests_mem.test_GB_G4B_ongkir_niat import _harus_mati
    w, hs = await _dunia()
    d = BAG["d"]
    rid, _ = await _qc2(klien, kepala_admin, w, hs, "R1")
    p = await _susun(klien, d, w["gdj"], rid)

    async def mati(*_a, **_k):
        raise ProsesMati("sebelum perjalanannya selesai")
    with monkeypatch.context() as m:
        m.setattr(pj, "selesai_di_jalan", mati)
        await _harus_mati(lambda: klien.post(f"{PJ}/{p['id']}/jemput/{rid}", headers=d["h_sopir"], data={"hasil": "dibawa"}, files={"file": ("a.png", pk.PNG, "image/png")}))
    assert (await db.perjalanan_kirim.find_one({"id": p["id"]}))["status"] == "berangkat"
    if lewat == "penyapu":
        s = await _sapu()
        assert s["ditemukan"] >= 1 and not s["sisa"], s
    else:
        from services import niat
        dulu = (datetime.now(timezone.utc) - timedelta(minutes=niat.PAKSA_MENIT + 1)).isoformat()     # pegangan yang mati sudah lewat
        await db.niat_transaksi.update_many({}, {"$set": {"created_at": dulu, "updated_at": dulu}})
        await db.order_work_locks.delete_many({})
        await _hasil(klien, d, p, rid)
    assert (await db.perjalanan_kirim.find_one({"id": p["id"]}))["status"] == "selesai"
    assert (await db.fleet_vehicles.find_one({"id": d["mobil"][0]}))["status"] == "available"
    ret = await db.sales_returns.find_one({"id": rid}, {"_id": 0})
    assert [e["stage"] for e in ret["journey_events"]].count("picked_up") == 1 and ret["goods_stage"] == "with_holder"


async def test_roll_hilang_tidak_mengubah_langkah_yang_sudah_terjadi(klien, db, kepala_admin):
    """Satu dari dua roll di truk ditandai hilang oleh orang lain: "Dibawa sopir" tetap memakai jam dan nama sopirnya."""
    from pembantu_rqc import proses_uang, tandai_hilang
    w, hs = await _dunia()
    d = BAG["d"]
    b1, b2 = (w["rolls"][k] for k in ("B1", "B2"))
    rid, _ = await _qc2(klien, kepala_admin, w, hs, "B1", "B2")
    p = await _susun(klien, d, w["gdj"], rid)
    await _hasil(klien, d, p, rid)
    r = await proses_uang(klien, kepala_admin, rid, {b1["id"]: "store_credit", b2["id"]: "store_credit"})
    assert r.status_code == 200, r.text

    async def tahap():
        t = (await klien.get(f"{SR}/{rid}/timeline", headers=hs)).json()["tahap"]
        return {x["kunci"]: {k: v for k, v in x.items() if k != "ke"} for x in t if x["kunci"] in ("diajukan", "disetujui", "dibawa")}
    lama = await tahap()
    assert lama["dibawa"]["keadaan"] == "selesai" and d["sopir"]["name"] in str(lama["dibawa"]), lama
    r = await tandai_hilang(klien, kepala_admin, rid, b1["id"])
    assert r.status_code == 200, r.text
    assert await tahap() == lama
    assert await _hp(klien, d, p) == {rid: (1, 0)}
    await pindai(klien, kepala_admin, rid, "received", b2["roll_no"], w["gdj"])
    assert await tahap() == lama and await _hp(klien, d, p) == {rid: (0, 0)}
