"""VP-3 — satu pesanan tidak mencampur versi warna kecuali tokonya setuju (`services/versi_warna.py`).

Contoh pemilik (SPEK_VARIAN_PEMASOK.md §2): Merah cabai, pemasok pertama 800 yard dan pemasok kedua 450 yard, toko memesan 1.000 yard.
    bagi kiriman  → versi 1 800 dicadangkan, 200 menunggu versi 1 juga.
    toko setuju   → dua baris: versi 1 800, versi 2 200, nama orang toko tercatat.
    tunggu        → 0 dicadangkan sampai versi 1 cukup untuk 1.000.

    python -m pytest backend/tests_mem/test_VP3_pesan_versi.py -n 0 -q
"""
from __future__ import annotations

import pytest

from pembantu_vp3 import KSC, PEMASOK, SETUJU, baca, baris, isi, masuk, pegang, pesan, so, toko, warna

pytestmark = pytest.mark.anyio


@pytest.fixture(scope="module")
async def h(sesi):
    return await sesi("admin@kainnusantara.id")


@pytest.fixture(scope="module")
async def sales(akun, sesi):
    return await sesi(await akun("sales"))


def _d(r):
    assert r.status_code == 409, r.text
    return r.json()["detail"]


async def _bebas(db, *pid) -> float:
    return sum([float(r["length_remaining"]) async for r in db.inventory_rolls.find({"product_id": {"$in": list(pid)}, "status": "available",
                                                                                     "length_reserved": {"$in": [None, 0]}})])


# ── satu pemasok: tidak ada yang berubah ────────────────────────────────────────────────────────────────────────────
async def test_satu_pemasok_tidak_ada_yang_berubah(klien, db, h):
    (a,) = await warna(db, v1=100)
    cus = await toko(db)
    o = await so(db, await pesan(klien, h, cus, baris(a, 150), allow_backorder=True))
    assert isi(o) == [(a, 150, 100, 50)]
    assert not {"versi_approvals"} & o.keys() and all("versi_warna" not in i for i in o["items"])
    r = await klien.post("/api/sales-orders/preview-versi", headers=h, json={"customer_id": cus["id"], "entity_id": KSC,
                                                                            "items": [baris(a, 150)]})
    assert r.status_code == 200 and r.json() == {"lines": [], "problems": [], "options": [], "note": ""}


# ── 800 dan 450, pesan 1.000 ────────────────────────────────────────────────────────────────────────────────────────
async def test_satu_versi_tidak_cukup_ditanya_dan_tidak_ada_yang_dicadangkan(klien, db, h):
    a, b = await warna(db, v1=800, v2=450)
    cus = await toko(db)
    for ke, boleh in enumerate((False, True, True)):          # tekanan kedua dan ketiga menjawab hal yang sama
        d = _d(await pesan(klien, h, cus, baris(a, 1000), allow_backorder=boleh))
        assert d["code"] == "VERSI_TIDAK_CUKUP", ke
        assert [x["key"] for x in d["options"]] == ["split", "approved_mix", "wait"]
        (m,) = d["problems"]
        assert [(v["versi"], v["siap"]) for v in m["versi"]] == [(1, 800), (2, 450)] and m["requested_qty"] == 1000
        assert "versi 1 ada 800 yard" in d["message"] and "versi 2 ada 450 yard" in d["message"]
        assert not any(n in str(d) for n in PEMASOK)
    assert await _bebas(db, a, b) == 1250 and not await db.sales_orders.count_documents({"customer_id": cus["id"]})


async def test_bagi_kiriman_sisanya_menunggu_versi_yang_sama(klien, db, h):
    from services.backorder_service import auto_fulfill_backorders
    a, b = await warna(db, v1=800, v2=450)
    o = await so(db, await pesan(klien, h, await toko(db), baris(a, 1000), versi_choice="split"))
    assert isi(o) == [(a, 1000, 800, 200)] and await pegang(db, o["id"]) == {a: 800}
    assert o["items"][0]["versi_warna"] == 1 and not o.get("versi_approvals")
    await masuk(db, b, 300)
    await auto_fulfill_backorders(b, KSC)
    assert await pegang(db, o["id"]) == {a: 800}, "versi 2 tidak mengisi sisanya diam-diam"
    await masuk(db, a, 200)
    await auto_fulfill_backorders(a, KSC)
    assert await pegang(db, o["id"]) == {a: 1000}


async def test_toko_setuju_campur_menjadi_dua_baris_bernama(klien, db, h):
    a, b = await warna(db, v1=800, v2=450)
    cus = await toko(db)
    r = await pesan(klien, h, cus, baris(a, 1000), versi_choice="approved_mix")
    assert r.status_code == 400 and "nama orang toko" in r.json()["detail"]
    o = await so(db, await pesan(klien, h, cus, baris(a, 1000), versi_choice="approved_mix", versi_approval=SETUJU))
    assert isi(o) == [(a, 800, 800, 0), (b, 200, 200, 0)] and await pegang(db, o["id"]) == {a: 800, b: 200}
    (s,) = o["versi_approvals"]
    assert (s["product_ids"], s["versi"], s["approved_by"], s["note"], s["source"]) == ([a, b], [1, 2], SETUJU["approved_by"], SETUJU["note"], "checkout")
    assert s["by"] and s["by_id"] and s["at"] and s["jenis"] == "campur"
    assert o["total_amount"] == 30_000_000 and [i["versi_warna"] for i in o["items"]] == [1, 2]
    assert not any(n in str(s) for n in PEMASOK)


async def test_tunggu_satu_versi_yang_cukup(klien, db, h):
    from services.backorder_service import auto_fulfill_backorders
    a, b = await warna(db, v1=800, v2=450)
    o = await so(db, await pesan(klien, h, await toko(db), baris(a, 1000), versi_choice="wait"))
    assert await pegang(db, o["id"]) == {} and o["status"] == "waiting_stock" and o["backorders"][0]["versi_wait"] is True
    lain = await so(db, await pesan(klien, h, await toko(db), baris(a, 100)))          # yang menunggu tidak menahan antrean
    await masuk(db, a, 200)
    await auto_fulfill_backorders(a, KSC)
    assert await pegang(db, o["id"]) == {} and await pegang(db, lain["id"]) == {a: 100}
    await masuk(db, a, 100)
    await auto_fulfill_backorders(a, KSC)
    assert await pegang(db, o["id"]) == {a: 1000}
    assert "versi_wait" not in (await baca(db, o["id"]))["backorders"][0]


async def test_versi_lain_cukup_sendirian_ditawarkan_lebih_dulu(klien, db, h):
    a, b = await warna(db, v1=300, v2=450)
    cus = await toko(db)
    d = _d(await pesan(klien, h, cus, baris(a, 400), allow_backorder=True))
    assert [x["key"] for x in d["options"]] == ["ganti", "split", "approved_mix", "wait"]
    assert "versi 2" in d["options"][0]["label"].lower()
    o = await so(db, await pesan(klien, h, cus, baris(a, 400), versi_choice="ganti"))
    assert isi(o) == [(b, 400, 400, 0)] and not o.get("versi_approvals")


async def test_semua_versi_kurang_dan_dua_versi_habis(klien, db, h):
    a, b = await warna(db, v1=100, v2=50)
    cus = await toko(db)
    o = await so(db, await pesan(klien, h, cus, baris(a, 200), versi_choice="approved_mix", versi_approval=SETUJU, allow_backorder=True))
    assert isi(o) == [(a, 150, 100, 50), (b, 50, 50, 0)], "sisa yang tidak dimiliki versi mana pun menunggu versi utamanya"
    a, b = await warna(db, v1=100, v2=0)
    o = await so(db, await pesan(klien, h, cus, baris(a, 200), allow_backorder=True))
    assert isi(o) == [(a, 200, 100, 100)], "versi lain kosong: tidak ada yang perlu ditanyakan"


# ── dua versi di keranjang ──────────────────────────────────────────────────────────────────────────────────────────
async def test_dua_versi_di_keranjang_butuh_persetujuan(klien, db, h):
    a, b = await warna(db, v1=100, v2=100)
    cus = await toko(db)
    for _ in range(3):
        d = _d(await pesan(klien, h, cus, baris(a, 60), baris(b, 30), allow_backorder=True))
        assert d["code"] == "VERSI_CAMPUR" and [x["key"] for x in d["options"]] == ["ganti", "split", "approved_mix", "wait"]
    o = await so(db, await pesan(klien, h, cus, baris(a, 60), baris(b, 30), versi_choice="approved_mix", versi_approval=SETUJU))
    assert isi(o) == [(a, 60, 60, 0), (b, 30, 30, 0)] and o["versi_approvals"][0]["versi"] == [1, 2]
    o = await so(db, await pesan(klien, h, cus, baris(a, 30), baris(b, 10), versi_choice="ganti"))
    assert len(o["items"]) == 1 and o["items"][0]["quantity"] == 40


async def test_beli_per_roll_dari_dua_versi_hanya_bila_toko_setuju(klien, db, h):
    a, b = await warna(db, v1=[60, 40], v2=50)
    cus = await toko(db)
    rol = {p: [r["id"] async for r in db.inventory_rolls.find({"product_id": p})] for p in (a, b)}
    per = [baris(p, n, purchase_mode="roll", roll_lines=[{"roll_id": x, "take_qty": 0} for x in rol[p]]) for p, n in ((a, 100), (b, 50))]
    for pilih in ("", "split", "wait", "ganti"):
        d = _d(await pesan(klien, h, cus, *per, versi_choice=pilih))
        assert d["code"] == "VERSI_CAMPUR" and [x["key"] for x in d["options"]] == ["approved_mix"], d
    o = await so(db, await pesan(klien, h, cus, *per, versi_choice="approved_mix", versi_approval=SETUJU))
    assert await pegang(db, o["id"]) == {a: 100, b: 50} and o["versi_approvals"]


async def test_toko_wajib_satu_lot_tetap_ditanya_lotnya(klien, db, h):
    a, b = await warna(db, v1=0, v2=0)
    for p, lot, n in ((a, "A1", 60), (a, "A2", 60), (b, "B1", 50)):
        await masuk(db, p, n, lot=lot)
    cus = await toko(db, "strict_single")
    d = _d(await pesan(klien, h, cus, baris(a, 100)))
    assert d["code"] == "SINGLE_LOT_NOT_ENOUGH", "versi 1 cukup: yang ditanya hanya lotnya"
    d = _d(await pesan(klien, h, cus, baris(a, 150)))
    assert d["code"] == "VERSI_TIDAK_CUKUP"
    d = _d(await pesan(klien, h, cus, baris(a, 150), versi_choice="split"))
    assert d["code"] == "SINGLE_LOT_NOT_ENOUGH"
    o = await so(db, await pesan(klien, h, cus, baris(a, 150), versi_choice="split", lot_choice="split"))
    assert isi(o) == [(a, 150, 60, 90)]


# ── rencana kirim, harga khusus ─────────────────────────────────────────────────────────────────────────────────────
async def test_kiriman_yang_dipecah_ikut_dibagi(klien, db, h):
    a, b = await warna(db, v1=800, v2=450)
    cus = await toko(db)
    alamat = f"addr_{cus['id']}"
    kirim = [{"cara": "kirim", "address_id": alamat, "baris": [{"line_id": a, "qty": n}]} for n in (600, 400)]
    o = await so(db, await pesan(klien, h, cus, baris(a, 1000), versi_choice="approved_mix", versi_approval=SETUJU, rencana_kirim=kirim))
    assert [[(x["line_id"], x["qty"]) for x in r["baris"]] for r in o["rencana_kirim"]] == [[(a, 600)], [(a, 200), (b, 200)]]
    j = (await klien.get(f"/api/sales-orders/{o['id']}/rencana-kirim", headers=h)).json()
    assert [x["product_name"][-9:] for x in [*j["rencana"][1]["baris"], *j["barang"]]] == ["(versi 1)", "(versi 2)"] * 2, "dua barisnya bernama sama, jadi versinya disebut"
    satu = await so(db, await pesan(klien, h, cus, baris((await warna(db, v1=10))[0], 5)))
    assert "versi" not in (await klien.get(f"/api/sales-orders/{satu['id']}/rencana-kirim", headers=h)).json()["barang"][0]["product_name"]


# ── siapa yang boleh mencatat, siapa yang boleh melihat ─────────────────────────────────────────────────────────────
async def test_tanpa_izin_mencatat_tidak_ditawari_dan_ditolak(klien, db, akun, sesi, peran_tanpa_acuan):
    peran = await peran_tanpa_acuan({"order": ["view", "create"], "customer": ["view"], "product": ["view"], "inventory": ["view"]})
    x = await sesi(await akun(peran))
    a, b = await warna(db, v1=80, v2=45)
    cus = await toko(db)
    await db.customers.update_one({"id": cus["id"]}, {"$set": {"shared_walk_in": True}})
    d = _d(await pesan(klien, x, cus, baris(a, 100)))
    assert [o["key"] for o in d["options"]] == ["split", "wait"] and "minta sales mencatat persetujuan toko" in d["message"].lower()
    r = await pesan(klien, x, cus, baris(a, 100), versi_choice="approved_mix", versi_approval=SETUJU)
    assert r.status_code == 403, r.text


async def test_pratinjau_memilih_versi_dan_menyebut_jumlah_tiap_versi(klien, db, h, sales):
    a, b = await warna(db, v1=800, v2=450, umur={"v1": "2026-05-01", "v2": "2026-01-01"})
    cus = await toko(db)
    await db.customers.update_one({"id": cus["id"]}, {"$set": {"shared_walk_in": True}})

    async def lihat(qty, pid=a, siapa=sales):
        r = await klien.post("/api/sales-orders/preview-versi", headers=siapa, json={
            "customer_id": cus["id"], "entity_id": KSC, "items": [baris(pid, qty)]})
        assert r.status_code == 200, r.text
        assert not any(n in r.text for n in PEMASOK) and "sup_" not in r.text, r.text
        return r.json()
    d = await lihat(100)
    (ln,) = d["lines"]
    assert ln["text"] == "2 versi warna: 800 yard dan 450 yard. Warnanya bisa sedikit beda."
    assert ln["chosen"]["product_id"] == b and "lebih lama" in ln["chosen"]["reason"], "keduanya cukup: stok tertua dulu"
    assert (await lihat(500))["lines"][0]["chosen"]["product_id"] == a, "hanya versi 1 yang cukup sendirian"
    d = await lihat(1000)
    assert [m["code"] for m in d["problems"]] == ["VERSI_TIDAK_CUKUP"] and [o["key"] for o in d["options"]] == ["split", "approved_mix", "wait"]
    # yang terakhir dikirim ke toko ini didahulukan, sample ikut dihitung, surat jalan batal tidak
    await db.sales_orders.insert_one({"id": f"so_{a}", "customer_id": cus["id"], "entity_id": KSC, "status": "delivered", "items": [{"product_id": a}, {"product_id": b}]})
    await db.shipments.insert_many([
        {"id": f"s1_{a}", "order_id": f"so_{a}", "product_id": a, "status": "dispatched", "created_at": "2026-06-01"},
        {"id": f"s2_{a}", "order_id": f"so_{a}", "product_id": b, "status": "cancelled", "created_at": "2026-07-01"}])
    c = (await lihat(100))["lines"][0]["chosen"]
    assert c["product_id"] == a and "terakhir dikirim" in c["reason"]
    assert (await lihat(100, b))["lines"][0]["chosen"]["product_id"] == a, "pilihannya tidak tergantung versi mana yang ditanyakan"


async def test_versi_tanpa_stok_dan_tanpa_kedatangan_tidak_ditulis(klien, db, h):
    a, b = await warna(db, v1=80, v2=0)
    r = await klien.post("/api/sales-orders/preview-versi", headers=h, json={"entity_id": KSC, "items": [baris(a, 10)]})
    (ln,) = r.json()["lines"]
    assert ln["text"] == "" and [v["versi"] for v in ln["versions"]] == [1] and ln["chosen"]["product_id"] == a


async def test_dua_mutu_bukan_dua_versi(klien, db, h):
    """Warna yang sama, mutu berbeda, pemasok berbeda: barang yang berbeda bagi yang boleh melihat mutunya."""
    (a,) = await warna(db, v1=80)
    p = await db.products.find_one({"id": a})
    (b,) = await warna(db, artikel=p["template_id"], mutu="B", v2=80)
    o = await so(db, await pesan(klien, h, await toko(db), baris(a, 50), baris(b, 50)))
    assert len(o["items"]) == 2 and not o.get("versi_approvals") and all("versi_warna" not in i for i in o["items"])


async def test_kalimat_campur_jujur_bila_dua_versi_pun_belum_cukup(klien, db, h):
    """Digabung pun kurang: pilihannya tidak menjanjikan "semua dicadangkan", dan sisanya benar-benar Pending."""
    a, b = await warna(db, v1=30, v2=20)
    cus = await toko(db)
    bantu = lambda r: next(o["help"] for o in r.json()["detail"]["options"] if o["key"] == "approved_mix")  # noqa: E731
    assert bantu(await pesan(klien, h, cus, baris(a, 50))).startswith("Semua dicadangkan sekarang")
    assert "sisanya Pending" in bantu(await pesan(klien, h, cus, baris(a, 60)))
    o = await so(db, await pesan(klien, h, cus, baris(a, 60), versi_choice="approved_mix", versi_approval=SETUJU, allow_backorder=True))
    assert round(sum(i["reserved_qty"] for i in o["items"]), 2) == 50 and round(sum(i["backorder_qty"] for i in o["items"]), 2) == 10
