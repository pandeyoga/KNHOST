"""PP-27 — pesanan bisa diubah seperti permintaan toko: kurang, tambah, dan ganti dinilai per barang dan per kiriman, bukan per pesanan.

Yang sudah disiapkan gudang tetap; yang belum disentuh boleh diajukan (keputusan pemilik 6). Selama permintaan yang mengurangi barang
menunggu, barang itu tidak diambil gudang. Tiap uji memeriksa stok (tidak ada roll yang hilang atau dipegang dua kali), tugas gudang, dan nilai."""
import importlib

import pytest

from core_utils import now_iso

g6b = importlib.import_module("tests_mem.test_GB_G6-B_permintaan")
from tests_mem.pembantu_pp27 import *  # noqa: E402,F401,F403
from tests_mem.pembantu_pp27 import (barang, dunia, kain, pesan, ajukan, pratinjau, putus, so_kini, tugas, ambil, setuju, stok_utuh, pecah,  # noqa: E402,F401
                                     kirim, roll_pesanan, dipegang, berangkatkan)

pytestmark = pytest.mark.anyio


# ── PG-721: per barang ───────────────────────────────────────────────────────────────────────────────────────────────
@pytest.mark.parametrize("jenis,merah,linen", [
    ("kurang", 100, 25), ("tambah", 100, 80), ("hapus", 100, 0), ("ganti", 100, 0), ("tambah_barang", 100, 50)])
async def test_barang_yang_belum_disentuh_tetap_bisa_diubah(klien, db, dunia, kain, jenis, merah, linen):
    """Merah sudah diambil sebagian, linen belum: linen boleh kurang, tambah, hapus, atau diganti; tugas merah tidak tersentuh."""
    so = await pesan(klien, db, dunia, kain)
    t_merah = (await tugas(db, so["id"], kain["merah"]))[0]
    await ambil(klien, db, dunia, t_merah)
    body = {"kurang": {"lines": [{"product_id": kain["linen"], "quantity": 25}]}, "tambah": {"lines": [{"product_id": kain["linen"], "quantity": 80}]},
            "hapus": {"lines": [{"product_id": kain["linen"], "remove": True}]},
            "ganti": {"lines": [{"product_id": kain["linen"], "replace_with": kain["biru"]}]},
            "tambah_barang": {"add_items": [{"product_id": kain["biru"], "quantity": 30}]}}[jenis]
    pv = (await pratinjau(klien, dunia["h_sales"], so["id"], body)).json()
    kini = await setuju(klien, db, dunia, so["id"], body)
    jumlah = {i["product_id"]: i["quantity"] for i in kini["items"]}
    assert jumlah[kain["merah"]] == merah and jumlah.get(kain["linen"], 0) == linen, jumlah
    assert jumlah.get(kain["biru"], 0) == {"ganti": 50, "tambah_barang": 30}.get(jenis, 0)
    assert kini["grand_total"] == pytest.approx(pv["after"]["grand_total"])
    [t] = await tugas(db, so["id"], kain["merah"])
    assert (t["id"], t["quantity"], t["picked_qty"], t["allocation_id"]) == (t_merah["id"], 100, 50, t_merah["allocation_id"])
    await stok_utuh(db, kini, kain)
    for pid in jumlah:   # sisanya selesai seperti biasa
        for t in await tugas(db, so["id"], pid):
            await ambil(klien, db, dunia, t, semua=True)
    assert (await so_kini(db, so["id"]))["status"] == "picked"


AKSI = {"kurang": lambda k: {"lines": [{"product_id": k["linen"], "quantity": 20}]}, "tambah": lambda k: {"lines": [{"product_id": k["linen"], "quantity": 90}]},
        "ganti": lambda k: {"lines": [{"product_id": k["linen"], "replace_with": k["biru"]}]}, "hapus": lambda k: {"lines": [{"product_id": k["linen"], "remove": True}]},
        "tambah_barang": lambda k: {"add_items": [{"product_id": k["biru"], "quantity": 40}]}}
HASIL = {"kurang": (20, 0), "tambah": (90, 0), "ganti": (0, 50), "hapus": (0, 0), "tambah_barang": (50, 40)}


@pytest.mark.parametrize("aksi", list(AKSI))
@pytest.mark.parametrize("tahap", ["dipesan", "disetujui", "di_gudang", "merah_diambil", "semua_diambil", "merah_dikirim"])
async def test_tiap_tahap(klien, db, dunia, kain, tahap, aksi):
    """Linen dikurangi, ditambah, diganti, dihapus, dan barang baru ditambahkan pada tiap tahap pesanan."""
    so = await pesan(klien, db, dunia, kain, konfirmasi=tahap not in ("dipesan", "disetujui"))
    if tahap == "disetujui":
        for langkah, isi in (("review-release", {"note": "uji", "hold": True}), ("approve", None)):
            await klien.post(f"/api/sales-orders/{so['id']}/{langkah}", headers=dunia["adm"], **({"json": isi} if isi else {}))
    if tahap in ("merah_diambil", "semua_diambil"):
        for t in await tugas(db, so["id"], "" if tahap == "semua_diambil" else kain["merah"]):
            await ambil(klien, db, dunia, t, semua=True)
    if tahap == "merah_dikirim":
        await kirim(klien, db, dunia, so["id"], kain["merah"])
    dulu = (await so_kini(db, so["id"]))["status"]
    assert dulu == {"dipesan": "reserved", "disetujui": "approved", "di_gudang": "confirmed", "merah_diambil": "partially_picked", "semua_diambil": "picked",
                    "merah_dikirim": "partially_shipped"}[tahap]
    if (tahap == "semua_diambil" and aksi in ("kurang", "ganti", "hapus")) or (tahap, aksi) == ("merah_dikirim", "hapus"):
        r = await ajukan(klien, dunia["h_sales"], so["id"], AKSI[aksi](kain))
        assert r.status_code == 409 and ("Tutup sisa" if tahap == "merah_dikirim" else "50 meter sudah disiapkan gudang") in r.text, r.text
        return
    kini = await setuju(klien, db, dunia, so["id"], AKSI[aksi](kain))
    jumlah = {i["product_id"]: i["quantity"] for i in kini["items"]}
    assert (jumlah.get(kain["linen"], 0), jumlah.get(kain["biru"], 0), jumlah[kain["merah"]]) == (*HASIL[aksi], 100)
    assert kini["grand_total"] == pytest.approx((1_000_000 + HASIL[aksi][0] * 15_000 + HASIL[aksi][1] * 10_000) * 1.11)
    assert kini["status"] == ("partially_picked" if tahap == "semua_diambil" else "picked" if (tahap, aksi) == ("merah_diambil", "hapus") else dulu)
    if tahap in ("di_gudang", "merah_diambil", "semua_diambil"):
        await stok_utuh(db, kini, kain)
    elif tahap != "merah_dikirim":
        assert not await tugas(db, so["id"]) and await dipegang(db, so["id"], kain["linen"]) == HASIL[aksi][0]


async def test_mengurangi_di_bawah_yang_sudah_disiapkan_ditolak_dengan_angkanya(klien, db, dunia, kain):
    """100 dipesan, 50 sudah diambil: batasnya 50, bukan 100 dan bukan nol."""
    so = await pesan(klien, db, dunia, kain)
    await ambil(klien, db, dunia, (await tugas(db, so["id"], kain["merah"]))[0])
    for body in ({"lines": [{"product_id": kain["merah"], "quantity": 40}]}, {"lines": [{"product_id": kain["merah"], "remove": True}]},
                 {"lines": [{"product_id": kain["merah"], "replace_with": kain["biru"]}]}):
        r = await ajukan(klien, dunia["h_sales"], so["id"], body)
        assert r.status_code == 409 and "Merah" in r.text and "50 meter" in r.text and "disiapkan gudang" in r.text, r.text
    kini = await setuju(klien, db, dunia, so["id"], {"lines": [{"product_id": kain["merah"], "quantity": 130}]})
    assert sorted((t["quantity"], t["picked_qty"] > 0) for t in await tugas(db, so["id"], kain["merah"])) == [(30, False), (100, True)]
    await stok_utuh(db, kini, kain)


@pytest.mark.parametrize("jadi,status", [(70, "picking"), (50, "packing")])
async def test_tugas_yang_sedang_berjalan_ikut_turun(klien, db, dunia, kain, jadi, status):
    """Satu dari dua roll sudah diambil; toko mengurangi sisanya. Roll yang sudah diambil tidak tersentuh."""
    so = await pesan(klien, db, dunia, kain)
    [t] = await tugas(db, so["id"], kain["merah"])
    diambil = await ambil(klien, db, dunia, t)
    kini = await setuju(klien, db, dunia, so["id"], {"lines": [{"product_id": kain["merah"], "quantity": jadi}]})
    [t2] = await tugas(db, so["id"], kain["merah"])
    assert (t2["id"], t2["quantity"], t2["picked_qty"], t2["status"]) == (t["id"], jadi, 50, status)
    assert diambil in await roll_pesanan(db, so["id"])
    await stok_utuh(db, kini, kain)
    for t in await tugas(db, so["id"]):
        await ambil(klien, db, dunia, t, semua=True)
    assert (await so_kini(db, so["id"]))["status"] == "picked"


async def test_alamat_dan_harga_barang_yang_sudah_disiapkan_punya_jalannya_sendiri(klien, db, dunia, kain):
    so = await pesan(klien, db, dunia, kain)
    await ambil(klien, db, dunia, (await tugas(db, so["id"], kain["merah"]))[0])
    r = await ajukan(klien, dunia["h_sales"], so["id"], {"header": {"shipping_address_id": dunia["adr2"]}})
    assert r.status_code == 409 and "logistik" in r.text.lower(), r.text
    r = await ajukan(klien, dunia["h_sales"], so["id"], {"lines": [{"product_id": kain["linen"], "quantity": 20}, {"product_id": kain["merah"], "price": 9000}]})
    assert r.status_code == 409 and "terpisah" in r.text, r.text
    r = await pratinjau(klien, dunia["h_sales"], so["id"], {"lines": [{"product_id": kain["merah"], "price": 9000}]})
    assert r.status_code == 200 and r.json()["mode"] == "harga_saja", r.text


# ── PG-721: per kiriman ──────────────────────────────────────────────────────────────────────────────────────────────
@pytest.mark.parametrize("jadi", [30, 0, 70])
async def test_kiriman_lusa_diubah_walau_kiriman_besok_sudah_diambil(klien, db, dunia, kain, jadi):
    so = await pesan(klien, db, dunia, kain, items=[{"product_id": kain["merah"], "quantity": 150, "unit": "meter"}])
    r1, r2 = await pecah(klien, db, dunia, so["id"], {kain["merah"]: (100, 50)})
    t1 = next(t for t in await tugas(db, so["id"]) if t["rencana_id"] == r1)
    await ambil(klien, db, dunia, t1)
    await db.sales_orders.update_one({"id": so["id"], "rencana_kirim.id": r2}, {"$set": {"rencana_kirim.$.status": "final"}})
    kini = await setuju(klien, db, dunia, so["id"], {"lines": [{"product_id": kain["merah"], "quantity": 100 + jadi, "kiriman": {r2: jadi}}]})
    from services import rencana_kirim as rk
    per = {r["id"]: sum(b["qty"] for b in r["baris"]) for r in rk.baca(kini)}
    assert per.get(r1) == 100 and per.get(r2, 0) == jadi
    ada = {t["rencana_id"]: t["quantity"] for t in await tugas(db, so["id"])}
    assert ada.get(r1) == 100 and ada.get(r2, 0) == jadi, ada
    dikabari = await db.notifications.count_documents({"type": "rencana_kirim_berubah", "ref": {"$regex": so["id"]}})
    assert bool(dikabari) == (jadi == 0), "yang dijadwalkan logistik dan jadi kosong keluar dari jadwalnya"
    await stok_utuh(db, kini, kain)


async def test_kiriman_yang_dikurangi_boleh_dipilih(klien, db, dunia, kain):
    """Tidak ada yang disentuh: toko mengurangi kiriman pertama, bukan yang terakhir."""
    so = await pesan(klien, db, dunia, kain, items=[{"product_id": kain["merah"], "quantity": 150, "unit": "meter"}])
    r1, r2 = await pecah(klien, db, dunia, so["id"], {kain["merah"]: (100, 50)})
    r = await ajukan(klien, dunia["h_sales"], so["id"], {"lines": [{"product_id": kain["merah"], "quantity": 100, "kiriman": {r1: 60}}]})
    assert r.status_code == 400 and "jumlah semua kiriman" in r.text.lower(), r.text
    for aneh in (-10, "nan", "inf"):
        r = await ajukan(klien, dunia["h_sales"], so["id"], {"lines": [{"product_id": kain["merah"], "quantity": 100, "kiriman": {r1: aneh}}]})
        assert r.status_code == 422, r.text
    await setuju(klien, db, dunia, so["id"], {"lines": [{"product_id": kain["merah"], "quantity": 100, "kiriman": {r1: 50, r2: 50}}]})
    assert {t["rencana_id"]: t["quantity"] for t in await tugas(db, so["id"])} == {r1: 50, r2: 50}


# ── PG-721: sebagian sudah dikirim ───────────────────────────────────────────────────────────────────────────────────
@pytest.mark.parametrize("linen", [25, 80])
async def test_sesudah_dikirim_sebagian_sisanya_masih_bisa_diubah(klien, db, dunia, kain, linen):
    from services import gl_service as gl
    so = await pesan(klien, db, dunia, kain)
    await kirim(klien, db, dunia, so["id"], kain["merah"])
    assert (await so_kini(db, so["id"]))["status"] == "partially_shipped"
    [stok] = (await pratinjau(klien, dunia["h_sales"], so["id"], {"lines": [{"product_id": kain["linen"], "quantity": linen}]})).json()["stock"]["lines"]
    assert (stok["held_before"], stok["held_after"], stok["waiting"]) == (50, linen, 0)
    kini = await setuju(klien, db, dunia, so["id"], {"lines": [{"product_id": kain["linen"], "quantity": linen}]})
    assert kini["status"] == "partially_shipped" and kini["grand_total"] == pytest.approx((1_000_000 + linen * 15_000) * 1.11)
    await kirim(klien, db, dunia, so["id"], kain["linen"])
    so = await so_kini(db, so["id"])
    buku = await gl.order_revenue_recognized(so["id"])
    assert so["status"] == "shipped" and buku["revenue"] + buku["ppn"] == pytest.approx(so["grand_total"], abs=1)


@pytest.mark.parametrize("dp,faktur", [(0, False), (0, True), (1_000_000, False)])
async def test_barang_yang_sudah_dikirim_ditambah_lalu_sisanya_dikurangi(klien, db, dunia, kain, dp, faktur):
    """Merah 100 terkirim ditambah 50, linen dikurangi: yang dikirim lagi hanya tambahannya, dan yang dibukukan akhirnya sama dengan nilainya."""
    from services import gl_service as gl
    so = await pesan(klien, db, dunia, kain, dp=dp, faktur=faktur)
    await kirim(klien, db, dunia, so["id"], kain["merah"])
    kini = await setuju(klien, db, dunia, so["id"], {"lines": [{"product_id": kain["merah"], "quantity": 150}, {"product_id": kain["linen"], "quantity": 20}]})
    assert kini["grand_total"] == pytest.approx(1_800_000 * 1.11) and kini["status"] == "partially_shipped"
    nota = [(n["kind"], n["gross_amount"]) async for n in db.credit_notes.find({"order_id": so["id"]})]
    assert nota == ([("debit_note", pytest.approx(50_000 * 1.11))] if faktur else [])
    assert sorted((t["quantity"], t["status"]) for t in await tugas(db, so["id"], kain["merah"])) == [(50, "created"), (100, "dispatched")]
    for p in ("merah", "linen"):
        await kirim(klien, db, dunia, so["id"], kain[p])
    so, buku = await so_kini(db, so["id"]), await gl.order_revenue_recognized(so["id"])
    assert so["status"] == "shipped" and buku["revenue"] + buku["ppn"] == pytest.approx(so["grand_total"], abs=1)
    assert float((so.get("paid_total") or 0)) == dp


async def test_menghapus_seluruh_sisa_kiriman_lewat_tutup_sisa(klien, db, dunia, kain):
    so = await pesan(klien, db, dunia, kain)
    await kirim(klien, db, dunia, so["id"], kain["merah"])
    r = await ajukan(klien, dunia["h_sales"], so["id"], {"lines": [{"product_id": kain["linen"], "remove": True}]})
    assert r.status_code == 409 and "Tutup sisa" in r.text, r.text


# ── PG-722: barang yang dibeli per roll ──────────────────────────────────────────────────────────────────────────────
async def _per_roll(klien, db, dunia, kain, n: int = 3) -> tuple:
    rolls = [r["id"] async for r in db.inventory_rolls.find({"product_id": kain["merah"]}, {"_id": 0, "id": 1})][:n]
    so = await pesan(klien, db, dunia, kain, items=[{"product_id": kain["merah"], "quantity": 50 * n, "unit": "meter", "purchase_mode": "roll",
                                                     "roll_lines": [{"roll_id": x, "take_qty": 50} for x in rolls]}])
    assert so["items"][0]["purchase_mode"] == "roll", so["items"][0]
    return so, rolls


async def test_mengurangi_dan_menambah_roll_mengubah_jumlah_nilai_dan_rollnya(klien, db, dunia, kain):
    so, rolls = await _per_roll(klien, db, dunia, kain)
    lain = (await db.inventory_rolls.find_one({"product_id": kain["merah"], "id": {"$nin": rolls}}))["id"]
    ctx = (await klien.get(f"/api/sales-orders/{so['id']}/change-context", headers=dunia["h_sales"])).json()
    assert sorted(x["id"] for x in ctx["rolls"][kain["merah"]]["dipegang"]) == sorted(rolls) and ctx["rolls"][kain["merah"]]["tersedia"][0]["id"] == lain
    body = {"lines": [{"product_id": kain["merah"], "roll_lepas": [rolls[0], rolls[1]], "roll_tambah": [lain]}]}
    [stok] = (await pratinjau(klien, dunia["h_sales"], so["id"], body)).json()["stock"]["lines"]
    assert (stok["released"], stok["reserved_more"], stok["held_after"], stok["waiting"]) == (100, 50, 100, 0)
    kini = await setuju(klien, db, dunia, so["id"], body)
    it = kini["items"][0]
    assert (it["quantity"], it["qty_rolls"], it["purchase_mode"], it["backorder_qty"]) == (100, 2, "roll", 0) and kini["grand_total"] == pytest.approx(1_110_000)
    assert await roll_pesanan(db, so["id"]) == sorted([rolls[2], lain])
    assert sorted(x["roll_id"] for x in it.get("roll_lines") or []) == sorted([rolls[2], lain])
    assert sum(t["quantity"] for t in await tugas(db, so["id"])) == 100


async def test_roll_yang_sudah_diambil_gudang_tidak_bisa_dilepas(klien, db, dunia, kain):
    so, rolls = await _per_roll(klien, db, dunia, kain)
    t = (await tugas(db, so["id"]))[0]
    diambil = await ambil(klien, db, dunia, t)
    r = await ajukan(klien, dunia["h_sales"], so["id"], {"lines": [{"product_id": kain["merah"], "roll_lepas": [diambil]}]})
    assert r.status_code == 409 and "disiapkan gudang" in r.text, r.text


async def test_ganti_warna_barang_per_roll_tetap_per_roll(klien, db, dunia, kain):
    """C04 — penggantinya roll utuh, jumlah rollnya sama; selisih panjangnya ditagih atau dikembalikan."""
    so, _rolls = await _per_roll(klien, db, dunia, kain, 2)
    await db.inventory_rolls.update_many({"product_id": kain["biru"]}, {"$set": {"length_remaining": 45.0, "length": 45.0}})
    kini = await setuju(klien, db, dunia, so["id"], {"lines": [{"product_id": kain["merah"], "replace_with": kain["biru"]}]})
    [it] = kini["items"]
    assert (it["product_id"], it["purchase_mode"], it["qty_rolls"], it["quantity"]) == (kain["biru"], "roll", 2, 90), it
    assert len(await roll_pesanan(db, so["id"])) == 2


# ── PG-1253, 742, 1259: selama menunggu ──────────────────────────────────────────────────────────────────────────────
async def test_barang_yang_diminta_dikurangi_tidak_diambil_dan_permintaannya_tidak_mati(klien, db, dunia, kain):
    so = await pesan(klien, db, dunia, kain)
    amd = (await ajukan(klien, dunia["h_sales"], so["id"], {"lines": [{"product_id": kain["linen"], "quantity": 25}]})).json()
    [t] = await tugas(db, so["id"], kain["linen"])
    roll = await db.inventory_rolls.find_one({"reserved_ref.id": so["id"], "product_id": kain["linen"]})
    r = await klien.post(f"/api/outbound/tasks/{t['id']}/scan-pick", headers=dunia["adm"], params={"roll_id": roll["id"]})
    assert r.status_code == 409 and amd["number"] in r.text and "menunggu" in r.text, r.text
    layar = {x["id"]: x for x in (await klien.get("/api/outbound/tasks", headers=dunia["adm"], params={"limit": 500})).json()}
    assert layar[t["id"]]["held_reason"] == "Ditahan: menunggu persetujuan perubahan" and amd["number"] in layar[t["id"]]["tahan_ubah"]
    await ambil(klien, db, dunia, (await tugas(db, so["id"], kain["merah"]))[0])        # barang lain tetap jalan
    assert (await db.doc_amendments.find_one({"id": amd["id"]}))["status"] == "pending_approval"
    r = await putus(klien, dunia["h_man"], amd["id"])
    assert r.status_code == 200, r.text
    assert [x["quantity"] for x in await tugas(db, so["id"], kain["linen"])] == [25]


async def test_pengusul_menarik_permintaannya_sendiri(klien, db, dunia, kain):
    so = await pesan(klien, db, dunia, kain)
    amd = (await ajukan(klien, dunia["h_sales"], so["id"], {"lines": [{"product_id": kain["linen"], "quantity": 5}]})).json()
    r = await klien.post(f"/api/amendments/{amd['id']}/tarik", headers=dunia["h_man"], json={"note": "bukan punya saya"})
    assert r.status_code == 403, r.text
    r = await klien.post(f"/api/amendments/{amd['id']}/tarik", headers=dunia["h_sales"], json={"note": "salah ketik"})
    assert r.status_code == 200 and r.json()["status"] == "withdrawn", r.text
    assert (await klien.post(f"/api/amendments/{amd['id']}/tarik", headers=dunia["h_sales"], json={})).status_code == 409
    assert (await putus(klien, dunia["h_man"], amd["id"])).status_code in (400, 409)
    assert (await ajukan(klien, dunia["h_sales"], so["id"], {"lines": [{"product_id": kain["linen"], "quantity": 45}]})).status_code == 200


# ── roll yang sedang di jalan antar gudang ────────────────────────────────────────────
async def _terikat(db, oid, pid) -> float:
    """Panjang yang tertulis atas nama pesanan ini di rollnya, apa pun statusnya."""
    return round(sum([r["length_remaining"] async for r in db.inventory_rolls.find({"reserved_ref.id": oid, "product_id": pid})])
                 + sum([x["qty"] async for r in db.inventory_rolls.find({"length_reservations.ref.id": oid, "product_id": pid}) for x in r["length_reservations"]
                        if x["ref"]["id"] == oid]), 2)


@pytest.mark.parametrize("jadi", [60, 50, 130])
@pytest.mark.parametrize("dipindai", [False, True])
async def test_roll_di_jalan_tetap_dihitung_dipegang(klien, db, dunia, kain, dipindai, jadi):
    """100 m = roll 50 di jalan + roll 50 di gudang. Diubah jadi 60: memegang 60, bukan 110. Juga roll yang sudah dipindai lalu dibawa."""
    so = await pesan(klien, db, dunia, kain)
    oid, pid = so["id"], kain["merah"]
    [t] = await tugas(db, oid, pid)
    dibawa = await ambil(klien, db, dunia, t) if dipindai else (await db.inventory_rolls.find_one({"reserved_ref.id": oid, "product_id": pid}))["id"]
    pindah = await berangkatkan(klien, db, dunia, oid, [dibawa])
    kini = await setuju(klien, db, dunia, oid, {"lines": [{"product_id": pid, "quantity": jadi}]})
    assert await _terikat(db, oid, pid) == jadi
    it = next(i for i in kini["items"] if i["product_id"] == pid)
    assert (it["reserved_qty"], it["backorder_qty"]) == (jadi, 0) and sum(a["quantity"] for a in kini["allocations"] if a["product_id"] == pid) == jadi
    assert sum(t["quantity"] for t in await tugas(db, oid, pid)) == jadi
    r = await db.inventory_rolls.find_one({"id": dibawa})
    assert r["status"] == "in_transit_transfer" and r["reserved_ref"]["id"] == oid, "yang di jalan tidak tersentuh"
    if dipindai:
        return
    x = await klien.post(f"/api/transfers/{pindah}/receive", headers=dunia["adm"], json={"lines": [{"roll_id": dibawa, "outcome": "received"}]})
    assert x.status_code == 200, x.text
    kini = await so_kini(db, oid)
    assert await _terikat(db, oid, pid) == jadi == sum(a["quantity"] for a in kini["allocations"] if a["product_id"] == pid)


@pytest.mark.parametrize("tahap", ["dipesan", "di_gudang"])
async def test_mengurangi_roll_yang_di_jalan_menunggu_diterima(klien, db, dunia, kain, tahap):
    so = await pesan(klien, db, dunia, kain, konfirmasi=tahap == "di_gudang")
    oid, pid = so["id"], kain["merah"]
    amd = (await ajukan(klien, dunia["h_sales"], oid, {"lines": [{"product_id": pid, "quantity": 40}]})).json()
    roll = await db.inventory_rolls.find_one({"reserved_ref.id": oid, "product_id": pid})
    await berangkatkan(klien, db, dunia, oid, [roll["id"]])
    r = await putus(klien, dunia["h_man"], amd["id"])            # diajukan sebelum berangkat: ditunda, tidak ditutup
    assert r.status_code == 409 and "di jalan antar gudang" in r.text and (await db.doc_amendments.find_one({"id": amd["id"]}))["status"] == "pending_approval", r.text
    assert (await klien.post(f"/api/amendments/{amd['id']}/tarik", headers=dunia["h_sales"], json={})).status_code == 200
    for body in ({"lines": [{"product_id": pid, "quantity": 40}]}, {"lines": [{"product_id": pid, "remove": True}]}, {"lines": [{"product_id": pid, "replace_with": kain["biru"]}]}):
        r = await ajukan(klien, dunia["h_sales"], oid, body)
        assert r.status_code == 409 and "50 meter masih di jalan antar gudang" in r.text and "sampai diterima" in r.text, r.text
    assert await _terikat(db, oid, pid) == 100


async def test_roll_per_roll_yang_di_jalan_tidak_bisa_dilepas(klien, db, dunia, kain):
    so, rolls = await _per_roll(klien, db, dunia, kain)
    await berangkatkan(klien, db, dunia, so["id"], [rolls[0]])
    ctx = (await klien.get(f"/api/sales-orders/{so['id']}/change-context", headers=dunia["h_sales"])).json()
    assert {x["id"]: (x["terkunci"], x["di_jalan"]) for x in ctx["rolls"][kain["merah"]]["dipegang"]} == {rolls[0]: (True, True), rolls[1]: (False, False), rolls[2]: (False, False)}
    r = await ajukan(klien, dunia["h_sales"], so["id"], {"lines": [{"product_id": kain["merah"], "roll_lepas": [rolls[0]]}]})
    assert r.status_code == 409 and "di jalan antar gudang" in r.text, r.text
    kini = await setuju(klien, db, dunia, so["id"], {"lines": [{"product_id": kain["merah"], "roll_lepas": [rolls[1]]}]})
    assert (kini["items"][0]["quantity"], kini["items"][0]["qty_rolls"]) == (100, 2) and await roll_pesanan(db, so["id"]) == sorted([rolls[0], rolls[2]])


async def test_roll_di_jalan_tidak_dibelah_untuk_dua_kiriman(klien, db, dunia, kain):
    so = await pesan(klien, db, dunia, kain, items=[{"product_id": kain["merah"], "quantity": 100, "unit": "meter"}])
    r1, r2 = await pecah(klien, db, dunia, so["id"], {kain["merah"]: (50, 50)})
    roll = await db.inventory_rolls.find_one({"reserved_ref.id": so["id"], "product_id": kain["merah"]})
    await berangkatkan(klien, db, dunia, so["id"], [roll["id"]])
    kini = await setuju(klien, db, dunia, so["id"], {"lines": [{"product_id": kain["merah"], "quantity": 60, "kiriman": {r1: 30, r2: 30}}]})
    x = await db.inventory_rolls.find_one({"id": roll["id"]})
    assert (x["status"], x["length_remaining"], x["reserved_ref"]["id"]) == ("in_transit_transfer", 50, so["id"]) and await _terikat(db, so["id"], kain["merah"]) == 60
    assert sum(a["quantity"] for a in kini["allocations"]) == 60


# ── kendala ambil yang menunggu keputusan ─────────────────────────────────────────────
@pytest.mark.parametrize("putusan", ["lanjut", "kurang"])
async def test_kendala_ambil_menunda_permintaan_tidak_menutupnya(klien, db, dunia, kain, putusan):
    so = await pesan(klien, db, dunia, kain)
    oid, pid = so["id"], kain["merah"]
    amd = (await ajukan(klien, dunia["h_sales"], oid, {"lines": [{"product_id": pid, "quantity": 60}]})).json()
    [t] = await tugas(db, oid, pid)
    r = await klien.post(f"/api/outbound/tasks/{t['id']}/escalate", headers=dunia["adm"], params={"reason": "Satu roll tidak ketemu di rak"})
    assert r.status_code == 200, r.text
    assert (await db.doc_amendments.find_one({"id": amd["id"]}))["status"] == "pending_approval"
    r = await putus(klien, dunia["h_man"], amd["id"])
    assert r.status_code == 409 and "kendala ambil" in r.text and "sudah disiapkan" not in r.text, r.text
    assert (await db.doc_amendments.find_one({"id": amd["id"]}))["status"] == "pending_approval"
    ctx = (await klien.get(f"/api/sales-orders/{oid}/change-context", headers=dunia["h_sales"])).json()
    assert [(i["disiapkan"], i["kendala"]) for i in ctx["order"]["items"] if i["product_id"] == pid] == [(0, True)]
    q = {"resolution_notes": "roll kedua hilang"} if putusan == "kurang" else {"resolution_notes": "sudah ketemu"}
    r = await klien.post(f"/api/outbound/tasks/{t['id']}/resolve-escalation", headers=dunia["adm"], params={**q, **({"adjusted_qty": 80} if putusan == "kurang" else {})})
    assert r.status_code == 200, r.text
    r = await putus(klien, dunia["h_man"], amd["id"])
    if putusan == "lanjut":
        assert r.status_code == 200 and await _terikat(db, oid, pid) == 60, r.text
    else:   # jumlahnya sudah lain: pemutusnya diminta menolak dan pengusul mengajukan lagi, bukan ditutup diam-diam
        assert r.status_code == 409 and "sudah berubah" in r.text, r.text


async def test_kendala_ambil_barang_per_roll_juga_ditunda(klien, db, dunia, kain):
    so, rolls = await _per_roll(klien, db, dunia, kain)
    body = {"lines": [{"product_id": kain["merah"], "roll_lepas": [rolls[2]]}]}
    amd = (await ajukan(klien, dunia["h_sales"], so["id"], body)).json()
    [t] = await tugas(db, so["id"])
    await klien.post(f"/api/outbound/tasks/{t['id']}/escalate", headers=dunia["adm"], params={"reason": "Satu roll tidak ketemu di rak"})
    r = await putus(klien, dunia["h_man"], amd["id"])
    assert r.status_code == 409 and "kendala ambil" in r.text and (await db.doc_amendments.find_one({"id": amd["id"]}))["status"] == "pending_approval", r.text
    r = await pratinjau(klien, dunia["h_sales"], so["id"], body)
    assert r.status_code == 409 and "kendala ambil" in r.text, r.text
    await klien.post(f"/api/outbound/tasks/{t['id']}/resolve-escalation", headers=dunia["adm"], params={"resolution_notes": "sudah ketemu"})
    r = await putus(klien, dunia["h_man"], amd["id"])
    assert r.status_code == 200 and await roll_pesanan(db, so["id"]) == sorted(rolls[:2]), r.text


async def test_kendala_ambil_barang_ini_menolak_dengan_sebab_yang_benar(klien, db, dunia, kain):
    so = await pesan(klien, db, dunia, kain)
    [t] = await tugas(db, so["id"], kain["merah"])
    await klien.post(f"/api/outbound/tasks/{t['id']}/escalate", headers=dunia["adm"], params={"reason": "Satu roll tidak ketemu di rak"})
    for body in ({"lines": [{"product_id": kain["merah"], "quantity": 60}]}, {"lines": [{"product_id": kain["merah"], "remove": True}]}):
        r = await ajukan(klien, dunia["h_sales"], so["id"], body)
        assert r.status_code == 409 and "kendala ambil" in r.text and "sudah disiapkan" not in r.text, r.text
    await setuju(klien, db, dunia, so["id"], {"lines": [{"product_id": kain["linen"], "quantity": 20}]})      # barang lain tidak ikut tertahan


# ── PG-034: sedang diajukan batal ────────────────────────────────────────────────────────────────────────────────────
async def test_sedang_diajukan_batal_tidak_bisa_diubah(klien, db, dunia, kain):
    so = await pesan(klien, db, dunia, kain, konfirmasi=False)
    versi = int(so.get("rencana_versi") or 0)
    await db.sales_orders.update_one({"id": so["id"]}, {"$set": {"cancel_request": {"id": "scr", "status": "pending", "action": "cancel", "requested_at": now_iso()}}})
    roll = await db.inventory_rolls.find_one({"reserved_ref.id": so["id"], "product_id": kain["linen"]})
    for r in (await ajukan(klien, dunia["h_sales"], so["id"], {"lines": [{"product_id": kain["linen"], "quantity": 25}]}),
              await klien.post(f"/api/sales-orders/{so['id']}/items/{kain['linen']}/reallocate", headers=dunia["adm"], json={"roll_lines": [{"roll_id": roll["id"], "take_qty": 50}]}),
              await klien.post(f"/api/sales-orders/{so['id']}/items/semua/release-rolls", headers=dunia["adm"], json={"roll_ids": [], "reason": "toko menunda"}),
              await klien.put(f"/api/sales-orders/{so['id']}/rencana-kirim", headers=dunia["adm"], json={"versi": versi, "alasan": "ubah tanggal", "rencana": [
                  {"cara": "kirim", "address_id": dunia["adr"], "tanggal": g6b.besok(9), "baris": [{"line_id": i["product_id"], "qty": i["quantity"]} for i in so["items"]]}]})):
        assert r.status_code == 409 and "diajukan batal" in r.text, r.text


# ── PG-033, 748: syarat yang sama dengan checkout ────────────────────────────────────────────────────────────────────
async def test_minimum_potong_berlaku_saat_diubah(klien, db, dunia, kain):
    from services import config_resolver as resolver
    so = await pesan(klien, db, dunia, kain)
    await resolver.set_value("inventory.min_cut_qty", 10, scope_type="entity", scope_id=g6b.KSC, reason="uji PP-27", actor="uji")
    try:
        for body in ({"lines": [{"product_id": kain["linen"], "quantity": 4}]}, {"add_items": [{"product_id": kain["biru"], "quantity": 4}]}):
            r = await ajukan(klien, dunia["h_sales"], so["id"], body)
            assert r.status_code == 400 and "minimum potong 10" in r.text, r.text
    finally:
        await resolver.clear_layer("inventory.min_cut_qty", scope_type="entity", scope_id=g6b.KSC, actor="uji", reason="pulihkan")


async def test_harga_khusus_di_bawah_jumlah_minimumnya_disebut_ke_manajer(klien, db, dunia, kain):
    so = await pesan(klien, db, dunia, kain)
    await db.price_approvals.insert_one({"id": "pra_pp27", "product_id": kain["linen"], "customer_id": dunia["cus"], "status": "approved", "min_quantity": 40})
    await db.sales_orders.update_one({"id": so["id"], "items.product_id": kain["linen"]}, {"$set": {
        "items.$.special_price": True, "items.$.price_approval_id": "pra_pp27", "items.$.normal_price": 17000}})
    pv = (await pratinjau(klien, dunia["h_sales"], so["id"], {"lines": [{"product_id": kain["linen"], "quantity": 30}]})).json()
    assert pv["requires_approval"] and any("minimal 40" in x and "17.000" in x for x in pv["explain"]), pv["explain"]
