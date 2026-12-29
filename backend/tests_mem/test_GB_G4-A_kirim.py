"""G4-A langkah C — perjalanan, surat jalan per armada per PT, dan batal surat jalan. Contoh pemilik dari pesanan sampai
surat jalan; jumlah di semua surat jalan = yang keluar dari stok."""
from __future__ import annotations

import pytest

from tests_mem import pembantu_kirim as pk
from tests_mem.pembantu_kirim import KANDA, KSC, abc, ambil_semua, armada, barang, pesan, sj, so_kini, tugas

pytestmark = pytest.mark.anyio


@pytest.fixture(scope="module", autouse=True)
def _berkas_sementara(tmp_path_factory):
    from services import storage_service
    mp = pytest.MonkeyPatch()
    mp.setattr(storage_service, "STORAGE_DIR", tmp_path_factory.mktemp("kirim"))
    yield
    mp.undo()


@pytest.fixture(scope="module")
async def d(db, akun, sesi, kepala_admin):
    return await pk.buat_dunia(db, akun, sesi, kepala_admin)


async def _terbit(klien, d, pid, status=200):
    r = await pk.terbit_truk(klien, d, pid, h=d["h_log"], status=None)
    assert r.status_code == status, r.text
    return r.json()


async def _batal(klien, d, sid, alasan="Salah muat barang"):
    return await klien.post(f"/api/logistics/surat-jalan/{sid}/batal", headers=d["h_log"], json={"alasan": alasan})


async def _keluar(db, oid):
    """Jumlah yang keluar dari stok untuk pesanan ini menurut mutasi (dikurangi yang dibatalkan)."""
    n = 0.0
    async for m in db.inventory_movements.find({"source_document": oid, "movement_type": {"$in": ["outbound_ship", "outbound_ship_cancelled"]}}):
        n += abs(m["quantity"]) * (1 if m["movement_type"] == "outbound_ship" else -1)
    return round(n, 2)


async def _rekap(db, pid):
    """Angka di surat rekap perjalanan yang dicetak."""
    from services.pdf_resolvers import resolve_trip_recap
    r = await resolve_trip_recap(await db.perjalanan_kirim.find_one({"id": pid}, {"_id": 0}), db)
    angka = [float(x["jumlah"].split()[0].replace(".", "").replace(",", ".")) for x in r["extra_tables"][0]["items"]]
    return {"sj": len(r["items"]), "nomor": {x["sj"] for x in r["items"]}, "jumlah": sum(angka), "kolom": [k["label"] for k in r["columns"]]}


def _muat(so, r, **kw):
    return {"order_id": so["id"], "rencana_id": r["id"], "versi": r["versi"], **kw}


async def test_contoh_pemilik_abc_sampai_surat_jalan(klien, db, d):
    a, b, c = [await barang(db, d, f"Artikel {x}") for x in "ABC"]
    so = await pesan(klien, db, d, [(a, 50), (b, 50), (c, 50)], rencana=abc(d, a, b, c))
    ra, rb, rc = (await pk.rencana(klien, d, so["id"]))["rencana"]
    p = await pk.perjalanan(klien, d, armada(d), [_muat(so, ra)])
    await ambil_semua(klien, db, d, so["id"])
    hasil = await _terbit(klien, d, p["id"])
    assert [x["lines"] for x in hasil["terbit"]] == [1] and hasil["belum"] == []
    for r in await pk.kirim_semua(klien, d, so["id"]):      # PP-03 (A08): dibawa kurir pelanggan dan diambil sendiri, masing-masing satu muatan
        assert r.status_code == 200, r.text
    rows = await sj(db, so["id"])
    assert len({s["shipment_no"] for s in rows}) == 3
    per = {s["product_id"]: s for s in rows}
    assert [per[x]["fulfillment_method"] for x in (a, b, c)] == ["kirim", "kirim", "ambil"]
    assert (per[b]["ship_to"]["city"], per[b]["ship_to"]["recipient_name"]) == ("Cimahi", "Pak Dadang")
    assert per[a]["perjalanan_id"] == p["id"] and len({s["perjalanan_id"] for s in rows}) == 3, "ALUR-KIRIM: yang dibawa kurir pelanggan dan diambil juga punya pengirimannya"
    assert sum(s["qty"] for s in rows) == 150 == await _keluar(db, so["id"])
    assert (await so_kini(db, so["id"]))["status"] == "shipped"
    kirim = await db.logistics_deliveries.find_one({"perjalanan_id": p["id"]}, {"_id": 0})
    assert kirim["shipment_ids"] == [per[a]["id"]] and kirim["driver_user_id"] == d["sopir"]["id"]


async def test_satu_kiriman_dua_armada(klien, db, d):
    a = await barang(db, d, "Katun Dua Truk", rol=(40, 40, 20))
    so = await pesan(klien, db, d, [(a, 100)])
    r = (await pk.rencana(klien, d, so["id"]))["rencana"][0]
    p1 = await pk.perjalanan(klien, d, armada(d), [_muat(so, r, baris=[{"line_id": a, "qty": 60}])])
    r = (await pk.rencana(klien, d, so["id"]))["rencana"][0]
    galat = await pk.perjalanan(klien, d, armada(d, 1), [_muat(so, r, baris=[{"line_id": a, "qty": 50}])], status=409)
    assert galat["detail"]["code"] == "MUATAN_LEBIH", galat
    p2 = await pk.perjalanan(klien, d, armada(d, 1, driver_user_id=""), [_muat(so, r, baris=[{"line_id": a, "qty": 40}])])
    await ambil_semua(klien, db, d, so["id"])
    # kirim per barang ditolak: barangnya sudah dibagi ke perjalanan
    t, = await tugas(db, so["id"])
    x = await klien.post(f"/api/outbound/tasks/{t['id']}/dispatch", headers=d["h_gdg"])
    assert x.status_code in (404, 405, 410), x.text                     # PP-03 (A08): kirim per barang ditutup, bukan hanya ditolak di sini
    x = await pk.berangkatkan(klien, d, p1["id"], terbit=True)
    assert x.status_code == 409 and x.json()["detail"]["code"] == "ISI_KOSONG", "tiga roll, dua truk: gudang memilih rollnya dulu"
    await pk.muat_truk(klien, d, so["id"], {p1["id"]: [40, 20], p2["id"]: [40]})
    await _terbit(klien, d, p1["id"])
    satu, = await sj(db, so["id"])
    assert (satu["qty"], len(satu["rolls"]), satu["perjalanan_id"]) == (60, 2, p1["id"])
    dua_kali = await pk.berangkatkan(klien, d, p1["id"], terbit=True)             # klik kedua: jatah truk ini sudah terbit
    assert dua_kali.status_code == 200 and dua_kali.json()["terbit"] == [] and len(await sj(db, so["id"])) == 1
    await _terbit(klien, d, p2["id"])
    rows = await sj(db, so["id"])
    assert sorted((s["qty"], s["perjalanan_id"] == p1["id"]) for s in rows) == [(40, False), (60, True)]
    assert len({s["shipment_no"] for s in rows}) == 2
    assert sum(s["qty"] for s in rows) == 100 == await _keluar(db, so["id"])
    assert len({x["roll_id"] for s in rows for x in s["rolls"]}) == 3
    # surat rekap tiap armada = surat jalannya sendiri; keduanya = yang keluar dari stok
    rekap = [await _rekap(db, p["id"]) for p in (p1, p2)]
    assert [(x["sj"], x["jumlah"]) for x in rekap] == [(1, 60), (1, 40)] and sum(x["jumlah"] for x in rekap) == await _keluar(db, so["id"])
    assert (await so_kini(db, so["id"]))["status"] == "shipped"


async def test_satu_truk_dua_pt_berangkat_bersama(klien, db, d):
    a, b = await barang(db, d, "Katun KSC"), await barang(db, d, "Katun Kanda", ent=KANDA)
    so1, so2 = await pesan(klien, db, d, [(a, 50)]), await pesan(klien, db, d, [(b, 100)], ent=KANDA)
    r1, r2 = [(await pk.rencana(klien, d, s["id"]))["rencana"][0] for s in (so1, so2)]
    p = await pk.perjalanan(klien, d, armada(d), [_muat(so1, r1), _muat(so2, r2)])
    assert p["entity_ids"] == [KANDA, KSC] and p["jumlah_kiriman"] == 2
    await ambil_semua(klien, db, d, so1["id"])
    # semua pesanan di truk berlaku bersama: yang satu belum diambil gudang, jadi belum ada surat jalan yang terbit, dan disebut yang mana
    x = await pk.terbit_truk(klien, d, p["id"], status=409)
    assert x.json()["detail"]["code"] == "ISI_KOSONG" and so2["number"] in x.text and await sj(db, so1["id"]) == [], x.text
    h = {"headers": d["h_sopir"]}
    foto = await klien.post(f"/api/logistics/perjalanan/{p['id']}/foto", **h, files={"file": ("muat.png", pk.PNG, "image/png")})
    assert foto.status_code == 200, foto.text
    x = await klien.post(f"/api/logistics/perjalanan/{p['id']}/berangkat", headers=d["h_log"])
    assert x.status_code == 409 and x.json()["detail"]["code"] in ("SURAT_BELUM_BERLAKU", "ISI_KOSONG"), x.text
    await ambil_semua(klien, db, d, so2["id"])
    assert (await _terbit(klien, d, p["id"]))["perjalanan"]["siap_berangkat"]
    # surat jalan yang sudah terbit lalu dibatalkan: truk tidak bisa berangkat sebelum penggantinya terbit
    assert (await _batal(klien, d, (await sj(db, so1["id"]))[0]["id"])).status_code == 200
    x = await klien.post(f"/api/logistics/perjalanan/{p['id']}/berangkat", headers=d["h_log"])
    assert x.status_code == 409 and x.json()["detail"]["code"] == "SURAT_BELUM_BERLAKU", x.text
    kini = (await _terbit(klien, d, p["id"]))["perjalanan"]
    assert kini["siap_berangkat"] and len(kini["pengiriman"]) == 2
    s1, s2 = (await sj(db, so1["id"]))[0], (await sj(db, so2["id"]))[0]
    assert (s1["entity_id"], s2["entity_id"]) == (KSC, KANDA) and s1["shipment_no"] != s2["shipment_no"]
    rekap = await _rekap(db, p["id"])
    assert rekap["nomor"] == {s1["shipment_no"], s2["shipment_no"]} and rekap["jumlah"] == 150 and "Milik PT" in rekap["kolom"]
    assert (await klien.post(f"/api/logistics/perjalanan/{p['id']}/berangkat", **h)).status_code == 403, "ALUR-KIRIM: yang menekan petugas tempat muat, bukan sopirnya"
    x = await klien.post(f"/api/logistics/perjalanan/{p['id']}/berangkat", headers=d["h_log"])
    assert x.status_code == 200, x.text
    assert {k["status"] for k in x.json()["pengiriman"]} == {"in_transit"} and x.json()["status"] == "berangkat"
    assert (await db.fleet_vehicles.find_one({"id": d["mobil"][0]}))["status"] == "on_trip"
    # sudah berangkat: tidak bisa dibatalkan, tidak bisa diubah logistik
    b_ = await _batal(klien, d, s1["id"])
    assert b_.status_code == 409 and b_.json()["detail"]["code"] == "SUDAH_BERANGKAT", b_.text
    r1 = (await pk.rencana(klien, d, so1["id"]))["rencana"][0]
    x = await klien.post(f"/api/logistics/rencana/{so1['id']}/{r1['id']}/tetapkan", headers=d["h_log"], json={
        "versi": r1["versi"], "tanggal": pk.hari(5), "alasan": "Mau diundur saja"})
    assert x.status_code == 409 and x.json()["detail"]["code"] == "SUDAH_DIKIRIM", x.text
    # sales melihat perjalanan pesanannya; sales lain tidak
    lihat = await klien.get(f"/api/logistics/perjalanan/{p['id']}", headers=d["h_sales"])
    assert lihat.status_code == 200 and len(lihat.json()["muatan"]) == 2, lihat.text
    assert (await klien.get(f"/api/logistics/perjalanan/{p['id']}", headers=d["h_sales2"])).status_code == 403
    assert (await klien.get("/api/logistics/perjalanan", headers=d["h_sales2"], params={"q": p["number"]})).json()["total"] == 0
    # satu diterima, satu gagal → perjalanan selesai, truk lepas
    for did, isi in zip([k["id"] for k in sorted((await klien.get(f"/api/logistics/perjalanan/{p['id']}", headers=d["h_log"])).json()["pengiriman"],
                                                 key=lambda k: k["entity_id"])],
                        ({"to": "failed", "reason": "Toko tutup"}, {"to": "delivered", "receiver_name": "Bu Ani"})):
        await klien.post(f"/api/logistics/deliveries/{did}/photos", **h, files={"file": ("pod.png", pk.PNG, "image/png")}, data={"kind": "pod"})
        x = await klien.post(f"/api/logistics/deliveries/{did}/transition", **h, json=isi)
        assert x.status_code == 200, x.text
    assert (await db.perjalanan_kirim.find_one({"id": p["id"]}))["status"] == "selesai"
    assert (await db.fleet_vehicles.find_one({"id": d["mobil"][0]}))["status"] == "available"


async def test_batal_surat_jalan_mengembalikan_barang_dan_jurnal(klien, db, d):
    from services import gl_service as gl
    a = await barang(db, d, "Katun Batal", rol=(50, 30))
    so = await pesan(klien, db, d, [(a, 80)])
    await ambil_semua(klien, db, d, so["id"])
    sebelum = {r["id"]: (r["status"], r["length_remaining"]) async for r in db.inventory_rolls.find({"product_id": a}, {"_id": 0})}
    status_awal = (await tugas(db, so["id"]))[0]["status"]
    saldo = await db.inventory_balances.find_one({"product_id": a, "warehouse_id": d["wid"]}, {"_id": 0, "updated_at": 0})
    x = await pk.kirim_muatan(klien, d, so["id"])
    assert x.status_code == 200, x.text
    lama, = await sj(db, so["id"])
    diakui = (await gl.order_revenue_recognized(so["id"]))["revenue"]
    assert diakui > 0
    r = await _batal(klien, d, lama["id"], alasan="")
    assert r.status_code == 400, r.text
    r = await _batal(klien, d, lama["id"])
    assert r.status_code == 200, r.text
    assert (await _batal(klien, d, lama["id"])).status_code == 409      # klik kedua
    assert {r["id"]: (r["status"], r["length_remaining"]) async for r in db.inventory_rolls.find({"product_id": a}, {"_id": 0})} == sebelum
    kini = await db.inventory_balances.find_one({"product_id": a, "warehouse_id": d["wid"]}, {"_id": 0, "updated_at": 0})
    assert {k: v for k, v in kini.items() if k.startswith("qty") or k == "on_hand"} == {k: v for k, v in saldo.items() if k.startswith("qty") or k == "on_hand"}
    assert await _keluar(db, so["id"]) == 0 and (await gl.order_revenue_recognized(so["id"]))["revenue"] == 0
    net = {}
    async for je in db.journal_entries.find({"$or": [{"source_id": lama["id"]}, {"ref.shipment_id": lama["id"]}]}, {"_id": 0}):
        for li in je["lines"]:
            net[li["account_code"]] = round(net.get(li["account_code"], 0) + float(li.get("debit") or 0) - float(li.get("credit") or 0), 2)
    assert net and not any(net.values()), net
    t, = await tugas(db, so["id"])
    assert (t["shipped_qty"], t["picked_qty"], t["status"]) == (0, 80, status_awal)
    assert (await so_kini(db, so["id"]))["status"] not in ("shipped", "partially_shipped", "done")
    # terbit lagi: nomor baru, saling menyebut
    x = await pk.kirim_muatan(klien, d, so["id"])
    assert x.status_code == 200, x.text
    baru, = await sj(db, so["id"])
    lama = await db.shipments.find_one({"id": lama["id"]}, {"_id": 0})
    assert baru["shipment_no"] != lama["shipment_no"] and baru["menggantikan"]["shipment_no"] == lama["shipment_no"]
    assert lama["status"] == "cancelled" and lama["batal"]["pengganti"][0]["shipment_no"] == baru["shipment_no"]
    assert await _keluar(db, so["id"]) == 80 and (await gl.order_revenue_recognized(so["id"]))["revenue"] == diakui


async def test_batal_satu_dari_dua_armada(klien, db, d):
    """Batal SJ truk kedua: truk pertama tetap, barang truk kedua kembali dan bisa dimuat lagi."""
    a = await barang(db, d, "Katun Batal Satu")
    so = await pesan(klien, db, d, [(a, 100)])
    r = (await pk.rencana(klien, d, so["id"]))["rencana"][0]
    p1 = await pk.perjalanan(klien, d, armada(d), [_muat(so, r, baris=[{"line_id": a, "qty": 50}])])
    r = (await pk.rencana(klien, d, so["id"]))["rencana"][0]
    p2 = await pk.perjalanan(klien, d, armada(d, 1, driver_user_id=""), [_muat(so, r)], status=409)     # sisanya harus disebut jumlahnya
    assert p2["detail"]["code"] == "SUDAH_DIMUAT"
    p2 = await pk.perjalanan(klien, d, armada(d, 1, driver_user_id=""), [_muat(so, r, baris=[{"line_id": a, "qty": 50}])])
    await ambil_semua(klien, db, d, so["id"])
    await pk.muat_truk(klien, d, so["id"], {p1["id"]: [50], p2["id"]: [50]})
    await _terbit(klien, d, p1["id"])
    await _terbit(klien, d, p2["id"])
    dua = next(s for s in await sj(db, so["id"]) if s["perjalanan_id"] == p2["id"])
    # server mati di tengah keberangkatan: truk tercatat berangkat, kirimannya belum → tuntaskan dulu, jangan batalkan
    await db.perjalanan_kirim.update_one({"id": p2["id"]}, {"$set": {"status": "berangkat"}})
    x = await _batal(klien, d, dua["id"])
    assert x.status_code == 409 and x.json()["detail"]["code"] == "SEDANG_BERANGKAT", x.text
    await db.perjalanan_kirim.update_one({"id": p2["id"]}, {"$set": {"status": "disusun"}})
    assert (await _batal(klien, d, dua["id"])).status_code == 200
    satu, = await sj(db, so["id"])
    assert satu["perjalanan_id"] == p1["id"] and await _keluar(db, so["id"]) == 50
    from services.pdf_resolvers import resolve_shipment
    cetak = await resolve_shipment(await db.shipments.find_one({"id": dua["id"]}, {"_id": 0}), db)
    assert any(str(m["value"]).startswith("DIBATALKAN: Salah muat barang") for m in cetak["meta"]), cetak["meta"]
    assert (await _rekap(db, p2["id"]))["sj"] == 0            # yang batal tidak ikut di surat rekap
    assert (await so_kini(db, so["id"]))["status"] == "partially_shipped"
    hasil = await _terbit(klien, d, p2["id"])
    assert [x["qty"] for x in hasil["terbit"]] == [50] and await _keluar(db, so["id"]) == 100


async def _piutang(db, oid):
    """Piutang pesanan ini di buku besar; harus sama dengan sisa jadwal tagihannya."""
    from services import payment_plan_service as plans
    buku = 0.0
    async for je in db.journal_entries.find({"status": {"$ne": "void"}, "$or": [{"ref.order_id": oid}, {"source_id": oid}]}):
        buku += sum(float(x.get("debit") or 0) - float(x.get("credit") or 0) for x in je["lines"] if x["account_code"] == "1-1200")
    await plans.recompute_for_doc("sales_order", oid)
    plan = await plans.get_active("sales_order", oid) or {}
    sisa = sum(float(x["amount"]) - float(x.get("paid_amount") or 0) for x in plan.get("lines") or [])
    assert round(buku, 2) == round(sisa, 2), (round(buku, 2), round(sisa, 2))
    return round(buku, 2)


@pytest.mark.parametrize("harga", [14000, 16000])
async def test_batal_surat_jalan_sesudah_koreksi_harga(klien, db, d, akun, sesi, harga):
    """Harga dikoreksi sesudah surat jalan pertama (nota, sebagian menunggu surat jalan berikutnya): surat jalan kedua dibatalkan
    lalu diterbitkan lagi, dan piutang serta penjualannya kembali ke angka yang sama."""
    from services import gl_service as gl
    a, b = await barang(db, d, "Katun Koreksi"), await barang(db, d, "Linen Koreksi", rol=(50,), harga=15000)
    so = await pesan(klien, db, d, [(a, 100), (b, 50)])
    oid, manajer = so["id"], await sesi(await akun("manager", entitas=(KSC,)))
    per = {x["id"]: x for x in so["allocations"]}

    async def ambil(pid):
        for t in await tugas(db, oid):
            for e in per[t["allocation_id"]]["rolls"] if t["product_id"] == pid else []:
                r = await klien.post(f"/api/outbound/tasks/{t['id']}/scan-pick", headers=d["h_gdg"], params={"roll_id": e["roll_id"]})
                assert r.status_code == 200, r.text

    truk = {}

    async def kirim(pid):      # PP-03 (A08): dua barang yang berangkat di hari berbeda = dua truk, masing-masing satu surat jalan
        if pid not in truk:
            r = (await pk.kiriman(klien, d, oid))[0]
            truk[pid] = (await pk.susun_truk(klien, d, oid, r, baris=[{"line_id": pid, "qty": 100 if pid == a else 50}]))["id"]
        r = await pk.kirim_muatan(klien, d, oid, pj=truk[pid])
        assert r.status_code == 200, r.text
        return await _piutang(db, oid), (await gl.order_revenue_recognized(oid))["revenue"]

    await ambil(b)
    await kirim(b)
    satu, = await sj(db, oid)
    r = await klien.post(f"/api/sales-orders/{oid}/changes", headers=d["h_sales"], json={"lines": [{"product_id": b, "price": harga}]})
    assert r.status_code == 200 and r.json()["status"] == "pending_approval", r.text
    r = await klien.post(f"/api/amendments/{r.json()['id']}/decision", headers=manajer, json={"action": "approve", "note": "uji"})
    assert r.status_code == 200, r.text
    awal = await _piutang(db, oid), (await gl.order_revenue_recognized(oid))["revenue"]
    await ambil(a)
    lengkap = await kirim(a)
    nilai = await gl.order_effective_totals(await so_kini(db, oid))
    assert lengkap == (nilai["grand"], nilai["net"]) and nilai["net"] == 1_000_000 + 50 * harga
    dua = next(x for x in await sj(db, oid) if x["id"] != satu["id"])
    assert (await _batal(klien, d, dua["id"])).status_code == 200
    assert (await _piutang(db, oid), (await gl.order_revenue_recognized(oid))["revenue"]) == awal
    assert await kirim(a) == lengkap
    # surat jalan pertama juga: selama barangnya di gudang, piutang di buku dan jadwalnya tetap sama
    dua = next(x for x in await sj(db, oid) if x["id"] != satu["id"])
    assert (await _batal(klien, d, dua["id"])).status_code == 200
    r = await _batal(klien, d, satu["id"])
    if r.status_code == 200:
        await _piutang(db, oid)
        await kirim(b)
    else:
        assert r.status_code == 409 and r.json()["detail"]["code"] == "ADA_NOTA_KOREKSI", r.text
    assert await kirim(a) == lengkap


async def test_server_mati_di_tengah_dua_kiriman_diteruskan(klien, db, d, monkeypatch):
    """Proses berhenti sesudah surat jalan pertama: klik berikutnya meneruskan yang kedua, tidak menggandakan yang pertama."""
    from services import terbit_sj
    a, b = await barang(db, d, "Mati A"), await barang(db, d, "Mati B")
    t = d["toko"][KSC]
    so = await pesan(klien, db, d, [(a, 50), (b, 50)], rencana=[
        {"baris": [{"line_id": a, "qty": 50}], "address_id": t["a"]}, {"baris": [{"line_id": b, "qty": 50}], "address_id": t["b"]}])
    await ambil_semua(klien, db, d, so["id"])
    asli, n = terbit_sj._satu_baris, {"n": 0}

    async def putus(*args, **kw):
        n["n"] += 1
        if n["n"] == 2:
            raise RuntimeError("server mati")
        return await asli(*args, **kw)
    monkeypatch.setattr(terbit_sj, "_satu_baris", putus)
    ra, rb = await pk.kiriman(klien, d, so["id"])
    p = await pk.perjalanan(klien, d, armada(d, driver_user_id="", driver_name="Pak Uji"), [_muat(so, ra), _muat(so, rb)])
    assert (await pk.terbit_truk(klien, d, p["id"], status=500)).status_code == 500
    satu, = await sj(db, so["id"])
    r = await _batal(klien, d, satu["id"])                       # penerbitannya belum tuntas: jangan dibatalkan di tengah
    assert r.status_code == 409 and r.json()["detail"]["code"] == "MASIH_DIPROSES", r.text
    monkeypatch.setattr(terbit_sj, "_satu_baris", asli)
    r = await pk.berangkatkan(klien, d, p["id"], terbit=True)
    assert r.status_code == 200, r.text
    rows = await sj(db, so["id"])
    assert len(rows) == 2 and len({s["shipment_no"] for s in rows}) == 2 and satu["shipment_no"] in {s["shipment_no"] for s in rows}
    assert sum(s["qty"] for s in rows) == 100 == await _keluar(db, so["id"])


async def test_sopir_lain_tidak_bisa_mengurus_perjalanan(klien, db, d, akun, sesi):
    a = await barang(db, d, "Katun Sopir")
    so = await pesan(klien, db, d, [(a, 50)])
    r = (await pk.rencana(klien, d, so["id"]))["rencana"][0]
    p = await pk.perjalanan(klien, d, armada(d), [_muat(so, r)])
    lain = await sesi(await akun("driver", entitas=(KSC,)))
    assert (await klien.post(f"/api/logistics/perjalanan/{p['id']}/berangkat", headers=lain)).status_code == 403
    x = await klien.post(f"/api/logistics/perjalanan/{p['id']}/batal", headers=d["h_log"], json={"alasan": "Truk rusak"})
    assert x.status_code == 200 and x.json()["status"] == "batal", x.text


async def test_satu_daftar_kendaraan_dari_armada_dan_aset(klien, db, d):
    """Mobil yang terdaftar di armada kirim dan di aset kendaraan tampil satu baris; mobil aset bisa dipakai; datanya tidak dipindah."""
    plat = (await db.fleet_vehicles.find_one({"id": d["mobil"][0]}))["plate"]
    baru = pk.uid("Z 9 ").upper()
    for i, (nopol, aktif) in enumerate(((plat.lower().replace(" ", ""), True), (baru, True), (baru + "X", False))):
        await db.vehicles.insert_one({"id": f"aset{i}_{baru}", "entity_id": KSC, "no_polisi": nopol, "nama": f"Mobil {i}", "jenis": "mobil", "active": aktif})
    jumlah = await db.fleet_vehicles.count_documents({})
    rows = (await klien.get("/api/logistics/kendaraan", headers=d["h_log"], params={"entity_id": KSC})).json()
    sama = [r for r in rows if r["id"] == d["mobil"][0]]
    assert len(sama) == 1 and sama[0]["sumber"] == "dua" and not [r for r in rows if r["id"] == f"aset0_{baru}"]
    assert next(r for r in rows if r["id"] == f"aset1_{baru}")["sumber"] == "aset"
    assert next(r for r in rows if r["id"] == f"aset2_{baru}")["status"] == "maintenance"
    a = await barang(db, d, "Katun Mobil Aset")
    so = await pesan(klien, db, d, [(a, 50)])
    r = (await pk.rencana(klien, d, so["id"]))["rencana"][0]
    x = await pk.perjalanan(klien, d, armada(d, vehicle_id=f"aset2_{baru}"), [_muat(so, r)], status=400)
    assert "tidak aktif" in str(x["detail"])
    p = await pk.perjalanan(klien, d, armada(d, vehicle_id=f"aset1_{baru}"), [_muat(so, r)])
    assert p["vehicle_plate"] == baru and await db.fleet_vehicles.count_documents({}) == jumlah
