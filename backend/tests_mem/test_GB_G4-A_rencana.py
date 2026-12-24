"""G4-A langkah A — rencana kirim: satu pembaca (pesanan lama = satu kiriman turunan), pemeriksaan jumlah di server, dan
tugas ambil gudang yang mengikuti kirimannya."""
from __future__ import annotations

import pytest

from tests_mem import pembantu_kirim as pk
from tests_mem.pembantu_kirim import KSC, abc, barang, buat, hari, pesan, so_kini, tugas

pytestmark = pytest.mark.anyio


@pytest.fixture(scope="module")
async def d(db, akun, sesi, kepala_admin):
    return await pk.buat_dunia(db, akun, sesi, kepala_admin)


def _pesan_galat(r, kode: str, status: int = 400) -> str:
    assert r.status_code == status, r.text
    isi = r.json()["detail"]
    assert isi["code"] == kode, isi
    return isi["message"]


# ═══ pembaca ═════════════════════════════════════════════════════════════════════════════════════════════════════════
def _so(**kw):
    return {"id": "so_x", "fulfillment_method": "kirim", "shipping_address": {"id": "a1", "label": "Toko", "city": "Bandung"},
            "shipping_address_id": "a1", "delivery_date": "2026-12-30", "items": [
                {"product_id": "p1", "quantity": 100, "unit": "yard", "base_quantity": 91.44, "base_unit": "meter"},
                {"product_id": "p2", "quantity": 40, "unit": "meter", "base_quantity": 40}], **kw}


async def test_pesanan_lama_satu_kiriman_turunan(aplikasi):
    from services import rencana_kirim as rk
    r, = rk.baca(_so())
    assert (r["id"], r["cara"], r["address_id"], r["tanggal"], r["turunan"]) == ("rk_so_x", "kirim", "a1", "2026-12-30", True)
    assert [(b["line_id"], b["qty"], b["qty_dasar"]) for b in r["baris"]] == [("p1", 100, 91.44), ("p2", 40, 40)]
    r, = rk.baca(_so(fulfillment_method="ambil", pickup_date="2026-12-29", fulfillment_site_id="s1", fulfillment_city="bandung"))
    assert (r["cara"], r["lokasi_ambil"], r["tanggal"], r["alamat"]) == ("ambil", "s1", "2026-12-29", {})


async def test_satu_kiriman_selalu_ikut_kepala(aplikasi):
    """Alamat pesanan satu kiriman diganti lewat Ubah pesanan → rencananya ikut, kurir pilihan sales tetap."""
    from services import rencana_kirim as rk
    so = _so(rencana_kirim=[{"id": "rk1", "cara": "kirim", "address_id": "lama", "alamat": {"id": "lama"}, "tanggal": "2026-12-01",
                             "baris": [{"line_id": "p1", "qty": 5}], "kurir": {"jenis": "armada"}, "status": "rencana"}])
    r, = rk.baca(so)
    assert (r["id"], r["address_id"], r["tanggal"], r["kurir"]["jenis"]) == ("rk1", "a1", "2026-12-30", "armada")
    assert [b["qty"] for b in r["baris"]] == [100, 40]


async def test_isi_pesanan_berubah_diselaraskan(aplikasi):
    from services import rencana_kirim as rk

    def dua(q1, q2):
        return [{"id": "r1", "cara": "kirim", "baris": [{"line_id": "p1", "qty": q1}]},
                {"id": "r2", "cara": "kirim", "baris": [{"line_id": "p1", "qty": q2}, {"line_id": "p2", "qty": 40}]}]

    def isi(so, **kw):
        return {r["id"]: {b["line_id"]: b["qty"] for b in r["baris"]} for r in rk.baca(so, **kw)}
    assert isi(_so(rencana_kirim=dua(60, 40))) == {"r1": {"p1": 60}, "r2": {"p1": 40, "p2": 40}}
    assert isi(_so(rencana_kirim=dua(50, 40))) == {"r1": {"p1": 60}, "r2": {"p1": 40, "p2": 40}}      # pesanan naik 10
    assert isi(_so(rencana_kirim=dua(80, 40))) == {"r1": {"p1": 80}, "r2": {"p1": 20, "p2": 40}}      # pesanan turun 20
    assert isi(_so(rencana_kirim=dua(80, 40)), terkunci=["r2"]) == {"r1": {"p1": 60}, "r2": {"p1": 40, "p2": 40}}


# ═══ checkout: jumlah, alamat, tanggal diperiksa server ══════════════════════════════════════════════════════════════
async def test_checkout_tanpa_rencana_tetap_seperti_dulu(klien, db, d):
    a = await barang(db, d, "Katun Lama")
    so = await pesan(klien, db, d, [(a, 50)], jadi=False, delivery_date=hari(2))
    assert so["rencana_kirim"] == [] and so["delivery_date"] == hari(2) and so["fulfillment_method"] == "kirim"


async def test_contoh_pemilik_tiga_kiriman(klien, db, d):
    """A 50 ke alamat A besok, B 50 ke alamat B tiga hari lagi, C 50 diambil sendiri hari ini."""
    from services import rencana_kirim as rk
    a, b, c = [await barang(db, d, f"Artikel {x}") for x in "ABC"]
    so = await pesan(klien, db, d, [(a, 50), (b, 50), (c, 50)], rencana=abc(d, a, b, c))
    r = rk.baca(so)
    assert [(x["cara"], x["tanggal"], x["kota"], x["kurir"]["jenis"]) for x in r] == [
        ("kirim", hari(1), r[0]["alamat"]["city"], "armada"), ("kirim", hari(3), "Cimahi", "kurir_pelanggan"),
        ("ambil", hari(0), "bandung", "")]
    assert r[0]["address_id"] == d["toko"][KSC]["a"] and r[1]["alamat"]["recipient_name"] == "Pak Dadang"
    # kepala pesanan tetap terbaca benar oleh layar lama: kiriman pertama yang dikirim
    assert (so["fulfillment_method"], so["delivery_date"], so["shipping_address_id"], so["pickup_date"]) == (
        "kirim", hari(1), d["toko"][KSC]["a"], "")
    ts = {t["product_id"]: t for t in await tugas(db, so["id"])}
    assert len(ts) == 3 and all(t["quantity"] == 50 for t in ts.values())
    assert [ts[p]["rencana_id"] for p in (a, b, c)] == [x["id"] for x in r]
    assert [ts[p]["fulfillment_method"] for p in (a, b, c)] == ["kirim", "kirim", "ambil"]
    assert [ts[p]["status"] for p in (a, b, c)] == ["created"] * 3


async def test_ambil_nanti_menunggu_yang_dikirim_jalan(klien, db, d):
    a, b = await barang(db, d, "Kirim Dulu"), await barang(db, d, "Ambil Nanti")
    rencana = [{"baris": [{"line_id": a, "qty": 50}], "cara": "kirim", "address_id": d["toko"][KSC]["a"]},
               {"baris": [{"line_id": b, "qty": 50}], "cara": "ambil", "lokasi_ambil": d["situs"], "tanggal": hari(4)}]
    so = await pesan(klien, db, d, [(a, 50), (b, 50)], rencana=rencana)
    ts = {t["product_id"]: t for t in await tugas(db, so["id"])}
    assert (ts[a]["status"], ts[a]["hold_until"]) == ("created", "")
    assert (ts[b]["status"], ts[b]["hold_until"]) == ("scheduled", hari(4))


async def test_jumlah_kiriman_harus_sama_dengan_pesanan(klien, db, d):
    a = await barang(db, d, "Katun Jumlah", rol=(50, 50, 50))
    t = d["toko"][KSC]

    def bagi(x, y):
        return [{"baris": [{"line_id": a, "qty": x}], "address_id": t["a"]}, {"baris": [{"line_id": a, "qty": y}], "address_id": t["b"]}]
    n = await db.sales_orders.count_documents({})
    kalimat = _pesan_galat(await buat(klien, d, [(a, 100)], rencana=bagi(60, 30)), "JUMLAH_KIRIMAN_BEDA")
    assert kalimat == "Katun Jumlah: dipesan 100 meter, yang dibagi 90 meter. 10 meter belum masuk kiriman mana pun."
    assert "Kelebihan 20 meter" in _pesan_galat(await buat(klien, d, [(a, 100)], rencana=bagi(60, 60)), "JUMLAH_KIRIMAN_BEDA")
    _pesan_galat(await buat(klien, d, [(a, 100)], rencana=bagi(100, 0)), "KIRIMAN_KOSONG")
    salah = bagi(50, 50)
    salah[1]["baris"][0]["line_id"] = "prd_lain"
    _pesan_galat(await buat(klien, d, [(a, 100)], rencana=salah), "BARANG_TIDAK_DI_PESANAN")
    assert await db.sales_orders.count_documents({}) == n
    assert await db.inventory_rolls.count_documents({"product_id": a, "status": "available"}) == 3   # tidak ada roll yang terpegang


async def test_alamat_dan_tanggal_tiap_kiriman_diperiksa(klien, db, d):
    a = await barang(db, d, "Katun Alamat", rol=(50, 50))
    t = d["toko"][KSC]
    await db.customers.update_one({"id": t["id"]}, {"$push": {"addresses": {"id": "adr_kurang", "label": "Belum lengkap", "city": "Garut"}}})
    dasar = {"baris": [{"line_id": a, "qty": 50}], "address_id": t["a"]}
    lain = {"baris": [{"line_id": a, "qty": 50}]}
    r = await buat(klien, d, [(a, 100)], rencana=[dasar, {**lain, "address_id": "adr_kurang"}])
    assert r.status_code == 409 and r.json()["detail"]["code"] == "ALAMAT_BELUM_LENGKAP", r.text
    _pesan_galat(await buat(klien, d, [(a, 100)], rencana=[dasar, {**lain, "address_id": t["b"], "tanggal": hari(-1)}]), "TANGGAL_KIRIM_LEWAT")
    _pesan_galat(await buat(klien, d, [(a, 100)], rencana=[dasar, {**lain, "cara": "ambil", "lokasi_ambil": d["situs"]}]), "TANGGAL_AMBIL_KOSONG")
    _pesan_galat(await buat(klien, d, [(a, 100)], rencana=[dasar, {**lain, "address_id": t["b"], "kurir": {"jenis": "ojek"}}]), "KURIR_TIDAK_DIKENAL")
    _pesan_galat(await buat(klien, d, [(a, 100)], rencana=[dasar, {**lain, "address_id": t["b"], "ongkir": {"perkiraan": -1}}]), "ONGKIR_SALAH")


# ═══ tugas gudang mengikuti kiriman ══════════════════════════════════════════════════════════════════════════════════
async def test_satu_artikel_dibagi_dua_kiriman_roll_utuh_dipasangkan(klien, db, d):
    a = await barang(db, d, "Katun Bagi", rol=(50, 30, 20, 40))
    t = d["toko"][KSC]
    so = await pesan(klien, db, d, [(a, 140)], rencana=[
        {"baris": [{"line_id": a, "qty": 70}], "address_id": t["a"], "tanggal": hari(5)},
        {"baris": [{"line_id": a, "qty": 70}], "address_id": t["b"], "tanggal": hari(1)}])
    ts = await tugas(db, so["id"])
    per = {x["id"]: x for x in so["allocations"]}
    assert sorted(t["quantity"] for t in ts) == [70, 70] and len({t["rencana_id"] for t in ts}) == 2
    for t_ in ts:
        rolls = per[t_["allocation_id"]]["rolls"]
        assert round(sum(x["length"] for x in rolls), 2) == 70 and not any(x.get("pending_cut") for x in rolls)


async def test_sebagian_pending_kiriman_terdekat_dilayani_dulu(klien, db, d):
    """Pesan 100, stok 60: kiriman besok (50) penuh, kiriman minggu depan dapat 10 dan sisanya Pending."""
    from services import backorder_service
    a = await barang(db, d, "Katun Pending", rol=(50, 10))
    t = d["toko"][KSC]
    so = await pesan(klien, db, d, [(a, 100)], allow_backorder=True, rencana=[
        {"baris": [{"line_id": a, "qty": 50}], "address_id": t["a"], "tanggal": hari(7)},
        {"baris": [{"line_id": a, "qty": 50}], "address_id": t["b"], "tanggal": hari(1)}])
    minggu_depan, besok = [r["id"] for r in so["rencana_kirim"]]
    assert {x["rencana_id"]: x["quantity"] for x in await tugas(db, so["id"])} == {besok: 50, minggu_depan: 10}
    # barang datang → kekurangan kiriman minggu depan terisi, kiriman besok tidak berubah
    await db.inventory_rolls.insert_one({
        "id": pk.uid("roll"), "roll_no": "R-DATANG", "product_id": a, "owner_entity_id": KSC, "warehouse_id": d["wid"],
        "status": "available", "active_movement": None, "length_remaining": 40.0, "length_initial": 40.0, "unit": "meter",
        "lot": "L-BARU", "grade": "A", "created_at": hari(0)})
    await backorder_service.auto_fulfill_backorders(a, KSC)
    jml = {}
    for x in await tugas(db, so["id"]):
        jml[x["rencana_id"]] = jml.get(x["rencana_id"], 0) + x["quantity"]
    assert jml == {besok: 50, minggu_depan: 50}


async def test_pembagian_roll_utuh_murni(aplikasi):
    """`rancang`: roll 100 dibagi 60/40 → dua bagian potong; barang beli per roll tidak pernah dibagi."""
    from services import rencana_tugas as rt
    rencana = [{"id": "r1", "cara": "kirim", "tanggal": "2026-12-25", "baris": [{"product_id": "p", "qty_dasar": 60}]},
               {"id": "r2", "cara": "kirim", "tanggal": "2026-12-28", "baris": [{"product_id": "p", "qty_dasar": 40}]}]
    alok = [{"id": "al", "product_id": "p", "warehouse_id": "w", "quantity": 100, "rolls": [{"roll_id": "x", "lot": "L", "length": 100}]}]
    baru, belah = rt.rancang(rencana, alok, set())
    assert [(x["rencana_id"], x["quantity"], x["rolls"][0]["pending_cut"]) for x in baru] == [("r1", 60, True), ("r2", 40, True)]
    assert baru[0]["id"] == "al" and baru[1]["id"] != "al"
    assert belah[0]["roll_id"] == "x" and [j["qty"] for j in belah[0]["jadi"]] == [60, 40]
    assert rt.rancang(rencana, baru, set())[1] == []            # diulang: tidak ada yang dibagi lagi
    baru, belah = rt.rancang(rencana, alok, set(), utuh=["p"])
    assert belah == [] and [(x["rencana_id"], x["quantity"]) for x in baru] == [("r1", 100)]


async def test_ambil_sendiri_hanya_dari_kota_tempat_ambil(aplikasi):
    from services import rencana_tugas as rt
    rencana = [{"id": "kirim", "cara": "kirim", "tanggal": "", "kota": "Garut", "baris": [{"product_id": "p", "qty_dasar": 50}]},
               {"id": "ambil", "cara": "ambil", "tanggal": "2026-12-28", "kota": "bandung", "baris": [{"product_id": "p", "qty_dasar": 50}]}]
    alok = [{"id": "a1", "product_id": "p", "warehouse_id": "bdg", "quantity": 50, "rolls": [{"roll_id": "x", "lot": "L", "length": 50}]},
            {"id": "a2", "product_id": "p", "warehouse_id": "sby", "quantity": 50, "rolls": [{"roll_id": "y", "lot": "L", "length": 50}]}]
    baru, _ = rt.rancang(rencana, alok, set(), kota_gudang={"bdg": "bandung", "sby": "surabaya"})
    assert {x["id"]: x["rencana_id"] for x in baru} == {"a1": "ambil", "a2": "kirim"}


async def test_konfirmasi_diulang_tidak_menggandakan_tugas(klien, db, d):
    from services.fulfillment_status import create_outbound_tasks_for_order
    a, b, c = [await barang(db, d, f"Ulang {x}") for x in "ABC"]
    so = await pesan(klien, db, d, [(a, 50), (b, 50), (c, 50)], rencana=abc(d, a, b, c))
    assert await create_outbound_tasks_for_order(so["id"], "Uji") == []
    assert len(await tugas(db, so["id"])) == 3 and (await so_kini(db, so["id"]))["allocations"] == so["allocations"]
