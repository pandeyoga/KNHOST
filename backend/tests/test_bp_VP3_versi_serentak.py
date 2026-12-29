"""VP-3 — versi warna di MongoDB ASLI: dua sales memesan warna yang sama saat versi 1 hampir habis, tekanan berulang tanpa persetujuan toko, dan
persetujuan yang dicabut berpapasan dengan gudang. Aplikasi utuh dijalankan di proses uji ini (ASGI) atas database buangan `kn_uji_*`.

    cd backend && DB_NAME=kn_uji_vp3 python -m pytest tests/test_bp_VP3_versi_serentak.py -n 0 -q
"""
import asyncio
import os
import sys
import uuid
from pathlib import Path

import pymongo
import pytest

NAMA = os.environ.get("DB_NAME", "")
if not NAMA.startswith("kn_uji_"):
    pytest.skip("hanya untuk database uji buangan kn_uji_* (dihapus sesudah uji)", allow_module_level=True)
os.environ["KN_DISABLE_SCHEDULER"] = "1"
sys.path[:0] = [str(Path(__file__).resolve().parents[1]), str(Path(__file__).resolve().parents[1] / "tests_mem")]
KLIEN = pymongo.MongoClient(os.environ["MONGO_URL"])
LOOP = asyncio.new_event_loop()
#: jarak antar dua tekanan (detik): yang bersamaan persis saja tidak cukup, celahnya bisa di tengah penulisan
JEDA = (-0.25, -0.12, -0.06, -0.03, 0.0, 0.03, 0.06, 0.12, 0.25)
D = {}


def jalan(kerja):
    return LOOP.run_until_complete(kerja)


@pytest.fixture(scope="module", autouse=True)
def aplikasi():
    import datetime

    import httpx
    KLIEN.drop_database(NAMA)
    import server
    from db import db
    hidup = server.lifespan(server.app)

    async def nyala():
        await hidup.__aenter__()
        D["db"], D["c"] = db, httpx.AsyncClient(transport=httpx.ASGITransport(app=server.app, raise_app_exceptions=False), base_url="http://uji", timeout=120)
        for i, email in enumerate(("admin@kainnusantara.id", "manager@kainnusantara.id")):
            u = await db.users.find_one({"email": email}, {"_id": 0})
            tok = uuid.uuid4().hex
            now = datetime.datetime.now(datetime.timezone.utc)
            await db.sessions.insert_one({"token": tok, "user_id": u["id"], "created_at": now, "expires_at": now + datetime.timedelta(hours=8)})
            D[f"h{i + 1}"] = {"Authorization": f"Bearer {tok}", "X-Entity-Id": "ent_ksc"}
    jalan(nyala())
    yield
    jalan(D["c"].aclose())
    jalan(hidup.__aexit__(None, None, None))
    KLIEN.drop_database(NAMA)


async def _papasan(a, b, jeda):
    async def nanti(kerja, tunda):
        await asyncio.sleep(max(tunda, 0))
        return await kerja()
    return await asyncio.gather(nanti(a, -jeda), nanti(b, jeda))


async def _pesan(h, cus, *items, **kw):
    from pembantu_vp3 import pesan
    return await pesan(D["c"], h, cus, *items, **kw)


async def _utuh(*sid):
    """Yang tertulis di pesanan sama dengan yang dipegang rollnya, tidak ada kunci tertinggal, dan tidak ada campuran tanpa persetujuan."""
    from pembantu_vp3 import baca, pegang
    from services.versi_warna import periksa_data
    for s in sid:
        o = await baca(D["db"], s)
        assert not o.get("saga_lock"), o.get("saga_lock")
        kini = await pegang(D["db"], s)
        assert kini == {i["product_id"]: i["reserved_qty"] for i in o["items"] if i["reserved_qty"]}, (kini, o["items"])
        for i in o["items"]:
            assert abs(i["base_quantity"] - i["reserved_qty"] - i["backorder_qty"]) < 0.01, i
    assert await periksa_data() == []


def _kode(r):
    d = r.json().get("detail")
    return d.get("code") if isinstance(d, dict) else d


# ── dua sales, versi 1 hampir habis ─────────────────────────────────────────────────────────────────────────────────
@pytest.mark.parametrize("boleh_menyusul", [False, True])
def test_dua_sales_warna_yang_sama_versi_satu_hampir_habis(boleh_menyusul):
    async def uji():
        from pembantu_vp3 import SETUJU, baris, isi, so, toko, warna
        for jeda in JEDA:
            a, b = await warna(D["db"], v1=[60, 40], v2=300)
            t1, t2 = await toko(D["db"]), await toko(D["db"])
            r = await _papasan(lambda: _pesan(D["h1"], t1, baris(a, 80), allow_backorder=boleh_menyusul),
                               lambda: _pesan(D["h2"], t2, baris(a, 80), allow_backorder=boleh_menyusul), jeda)
            assert sorted(x.status_code for x in r) == [200, 409], (jeda, [x.text[:300] for x in r])
            menang, kalah = sorted(r, key=lambda x: x.status_code)
            d = kalah.json()["detail"]
            assert d["code"] == "VERSI_TIDAK_CUKUP" and [o["key"] for o in d["options"]] == ["ganti", "split", "approved_mix", "wait"], (jeda, d)
            o1 = await so(D["db"], menang)
            assert isi(o1) == [(a, 80, 80, 0)], (jeda, isi(o1))
            siapa, cus = (D["h1"], t1) if r[0] is kalah else (D["h2"], t2)
            o2 = await so(D["db"], await _pesan(siapa, cus, baris(a, 80), versi_choice="approved_mix", versi_approval=SETUJU))
            assert isi(o2) == [(a, 20, 20, 0), (b, 60, 60, 0)], (jeda, isi(o2))
            await _utuh(o1["id"], o2["id"])
    jalan(uji())


def test_delapan_pesanan_sekaligus_tidak_ada_yang_tercampur_diam_diam():
    async def uji():
        from pembantu_vp3 import baris, isi, so, toko, warna
        a, b = await warna(D["db"], v1=[50, 50], v2=[50, 50, 50])
        ts = [await toko(D["db"]) for _ in range(8)]
        r = await asyncio.gather(*(_pesan(D["h1" if i % 2 else "h2"], t, baris(a, 30), allow_backorder=True) for i, t in enumerate(ts)))
        jadi = [await so(D["db"], x) for x in r if x.status_code == 200]
        assert {_kode(x) for x in r if x.status_code != 200} <= {"VERSI_TIDAK_CUKUP"} and len(jadi) == 3, [x.text[:200] for x in r]
        assert all(isi(o) == [(a, 30, 30, 0)] for o in jadi)
        await _utuh(*(o["id"] for o in jadi))
    jalan(uji())


# ── tekanan berulang tanpa persetujuan ──────────────────────────────────────────────────────────────────────────────
def test_campur_tanpa_persetujuan_ditolak_setiap_kali():
    async def uji():
        from pembantu_vp3 import SETUJU, baris, so, toko, warna
        a, b = await warna(D["db"], v1=100, v2=100)
        cus = await toko(D["db"])
        dua = (baris(a, 60), baris(b, 30))
        kunci = {**D["h1"], "Idempotency-Key": uuid.uuid4().hex}
        semua = [await _pesan(D["h1"], cus, *dua) for _ in range(3)] + [await _pesan(kunci, cus, *dua) for _ in range(3)]
        for jeda in JEDA:
            semua += await _papasan(lambda: _pesan(D["h1"], cus, *dua), lambda: _pesan(D["h2"], cus, *dua, allow_backorder=True), jeda)
        semua += [await _pesan(D["h1"], cus, *dua, versi_choice="approved_mix", versi_approval={"approved_by": x}) for x in ("", "  ", "ab")]
        assert {x.status_code for x in semua[:-3]} == {409} and {_kode(x) for x in semua[:-3]} == {"VERSI_CAMPUR"}
        assert {x.status_code for x in semua[-3:]} == {400}
        assert not await D["db"].sales_orders.count_documents({"customer_id": cus["id"]})
        assert await D["db"].inventory_rolls.count_documents({"product_id": {"$in": [a, b]}, "status": "available", "reserved_ref": None}) == 2
        # disetujui dan ditekan dua kali dengan kunci kiriman yang sama: satu pesanan, satu catatan
        h = {**D["h1"], "Idempotency-Key": uuid.uuid4().hex}
        r = await _papasan(*[lambda: _pesan(h, cus, *dua, versi_choice="approved_mix", versi_approval=SETUJU)] * 2, 0.0)
        assert 200 in {x.status_code for x in r}
        o = await so(D["db"], next(x for x in r if x.status_code == 200))
        assert await D["db"].sales_orders.count_documents({"customer_id": cus["id"]}) == 1 and len(o["versi_approvals"]) == 1
        await _utuh(o["id"])
    jalan(uji())


# ── persetujuan dicabut sebelum dikirim ─────────────────────────────────────────────────────────────────────────────
async def _campur(v1=80, v2=45, qty=100, **kw):
    from pembantu_vp3 import SETUJU, baris, so, toko, warna
    a, b = await warna(D["db"], v1=v1, v2=v2)
    o = await so(D["db"], await _pesan(D["h1"], await toko(D["db"]), baris(a, qty), versi_choice="approved_mix", versi_approval=SETUJU, **kw))
    return a, b, o


async def _cabut(h, o, **kw):
    return await D["c"].post(f"/api/sales-orders/{o['id']}/versi-approval/{o['versi_approvals'][0]['id']}/cabut", headers=h,
                             json={"reason": "Warnanya beda di toko", **kw})


async def _lepas(h, oid):
    out = None
    for langkah, isi in (("review-release", {"note": "uji", "hold": True}), ("approve", None), ("review-release", {})):
        out = await D["c"].post(f"/api/sales-orders/{oid}/{langkah}", headers=h, **({"json": isi} if isi is not None else {}))
    return out


def test_dicabut_dua_orang_bersamaan_dan_potongan_roll_dilepas():
    async def uji():
        from pembantu_vp3 import baca, isi
        for jeda in (-0.06, 0.0, 0.06):
            a, b, o = await _campur()               # versi 2: 20 dari roll 45, jadi yang dicadangkan hanya potongannya
            assert isi(o) == [(a, 80, 80, 0), (b, 20, 20, 0)]
            r = await _papasan(lambda: _cabut(D["h1"], o), lambda: _cabut(D["h2"], o), jeda)
            assert {x.status_code for x in r} == {200} and {x.json()["status"] for x in r} == {"berlaku"}, [x.text for x in r]
            assert isi(await baca(D["db"], o["id"])) == [(a, 100, 80, 20)]
            roll = await D["db"].inventory_rolls.find_one({"product_id": b})
            assert roll["status"] == "available" and not roll.get("length_reservations") and not float(roll.get("length_reserved") or 0)
            await _utuh(o["id"])
    jalan(uji())


def test_dicabut_berpapasan_dengan_pesanan_dilepas_ke_gudang():
    async def uji():
        from pembantu_vp3 import baca, isi
        for jeda in JEDA:
            a, b, o = await _campur(v2=[20, 25])
            r = await _papasan(lambda: _cabut(D["h1"], o), lambda: _lepas(D["h2"], o["id"]), jeda)
            assert r[0].status_code in (200, 409), r[0].text
            if r[0].status_code == 409:            # pesanannya sedang dikerjakan orang lain: ditekan lagi
                r[0] = await _cabut(D["h1"], o)
            akhir = await baca(D["db"], o["id"])
            assert r[0].json()["status"] == "berlaku" and isi(akhir) == [(a, 100, 80, 20)], (jeda, r[0].text, isi(akhir))
            tugas = await D["db"].wms_tasks.distinct("product_id", {"order_id": o["id"], "flow_type": "outbound", "status": {"$ne": "cancelled"}})
            assert b not in tugas, (jeda, tugas)
            await _utuh(o["id"])
    jalan(uji())


def test_dicabut_berpapasan_dengan_barangnya_diambil_dan_dikirim():
    """Barang versi 2 yang sedang diambil atau dimuat: sesudah persetujuannya dicabut tidak ada surat jalan versi 2 yang terbit."""
    async def uji():
        from pembantu_vp3 import baca
        from services import shipment_service as shs
        from services.versi_warna import periksa_data
        for diambil in (False, True):
            for jeda in JEDA:
                a, b, o = await _campur(v2=[20, 25])
                assert (await _lepas(D["h2"], o["id"])).status_code == 200
                t = {x["product_id"]: x async for x in D["db"].wms_tasks.find({"order_id": o["id"], "flow_type": "outbound"}, {"_id": 0})}
                rol = {r["product_id"]: r["id"] async for r in D["db"].inventory_rolls.find({"reserved_ref.id": o["id"]}, {"_id": 0})}

                async def ambil(p):
                    return await D["c"].post(f"/api/outbound/tasks/{t[p]['id']}/scan-pick", headers=D["h2"], params={"roll_id": rol[p]})

                async def kirim(p):
                    try:
                        await shs.dispatch_task(await D["db"].wms_tasks.find_one({"id": t[p]["id"]}, {"_id": 0}), None, "Gudang Uji")
                        return "terkirim"
                    except Exception as exc:  # noqa: BLE001
                        return exc
                if diambil:
                    assert (await ambil(b)).status_code == 200 and (await ambil(a)).status_code == 200
                c, g = await _papasan(lambda: _cabut(D["h1"], o), (lambda: kirim(b)) if diambil else (lambda: ambil(b)), jeda)
                if c.status_code == 409 and "retur" not in c.text:
                    c = await _cabut(D["h1"], o)
                assert c.status_code == 200, c.text
                kini = await baca(D["db"], o["id"])
                tanda = kini["versi_approvals"][0]["dicabut"]
                if not diambil and g.status_code != 200:                # pencabutannya menang: pesanannya satu versi lagi
                    assert [i["product_id"] for i in kini["items"]] == [a], (jeda, g.text)
                    continue
                if g == "terkirim":                                      # berangkat sebelum dicabut: versi itulah yang dipertahankan
                    assert tanda["pertahankan"] == b, (jeda, tanda)
                    assert not isinstance(await kirim(a), str), "versi 1 yang kini ditahan"
                else:
                    assert tanda["pertahankan"] == a, (jeda, tanda)
                    for _ in range(3):
                        x = await kirim(b)
                        assert getattr(x, "status_code", 0) in (400, 409), x
                assert await periksa_data() == [], jeda
    jalan(uji())


# ── tawaran versi lain ──────────────────────────────────────────────────────────────────────────────────────────────
def test_tawaran_versi_lain_ditekan_dua_kali_dan_didahului_orang():
    async def uji():
        from pembantu_vp3 import SETUJU, baca, baris, isi, so, toko, warna
        for jeda in JEDA:
            a, b = await warna(D["db"], v1=80, v2=[20])
            o = await so(D["db"], await _pesan(D["h1"], await toko(D["db"]), baris(a, 100), versi_choice="split"))

            def tawar(h):
                return D["c"].post(f"/api/sales-orders/{o['id']}/versi-approval", headers=h, json={"product_id": a, "to_product_id": b, **SETUJU})
            r = await _papasan(lambda: tawar(D["h1"]), lambda: tawar(D["h2"]), jeda)
            assert sorted(x.status_code for x in r) == [200, 409], [x.text for x in r]
            kini = await baca(D["db"], o["id"])
            assert isi(kini) == [(a, 80, 80, 0), (b, 20, 20, 0)] and len(kini["versi_approvals"]) == 1
            await _utuh(o["id"])
            a, b = await warna(D["db"], v1=80, v2=[20])
            o = await so(D["db"], await _pesan(D["h1"], await toko(D["db"]), baris(a, 100), versi_choice="split"))
            lain = await toko(D["db"])
            r = await _papasan(lambda: tawar(D["h1"]), lambda: _pesan(D["h2"], lain, baris(b, 20)), jeda)
            assert r[0].status_code == 200 or r[1].status_code == 200, [x.text for x in r]
            kini = await baca(D["db"], o["id"])
            assert sum(i["base_quantity"] for i in kini["items"]) == 100
            await _utuh(o["id"], *([r[1].json()["id"]] if r[1].status_code == 200 else []))
    jalan(uji())


# ── temuan tinjauan 28 Des: roll pilihan, akal-akalan ganti, setuju lagi, bagi kiriman ──────────────────────────────
def _baris_roll(pid, rol):
    from pembantu_vp3 import baris
    return baris(pid, sum(r["length_remaining"] for r in rol), purchase_mode="roll", roll_lines=[{"roll_id": r["id"], "take_qty": r["length_remaining"]} for r in rol])


def test_dua_sales_menunjuk_roll_yang_sama():
    """Yang kalah melihat rollnya yang diambil dan yang harus dilakukan, bukan pertanyaan versi yang jawabannya tidak pernah selesai."""
    async def uji():
        from pembantu_vp3 import SETUJU, isi, so, toko, warna
        for jeda in JEDA:
            a, b = await warna(D["db"], v1=[50, 50, 50], v2=70)
            rol = await D["db"].inventory_rolls.find({"product_id": a}).sort("roll_no", 1).to_list(None)
            t1, t2 = await toko(D["db"]), await toko(D["db"])
            r = await _papasan(lambda: _pesan(D["h1"], t1, _baris_roll(a, rol[:2])), lambda: _pesan(D["h2"], t2, _baris_roll(a, rol[1:])), jeda)
            assert sorted(x.status_code for x in r) == [200, 409], (jeda, [x.text[:300] for x in r])
            menang, kalah = sorted(r, key=lambda x: x.status_code)
            siapa, cus, mau = (D["h1"], t1, rol[:2]) if r[0] is kalah else (D["h2"], t2, rol[1:])
            for kw in ({}, {"versi_choice": "split"}, {"versi_choice": "wait"}, {"versi_choice": "approved_mix", "versi_approval": SETUJU}):
                g = await _pesan(siapa, cus, _baris_roll(a, mau), **kw)
                assert g.status_code == 409 and _kode(g) == "ROLL_PILIHAN_DITOLAK" and rol[1]["roll_no"] in g.text and "Hapus" in g.text, (jeda, kw, g.text)
            o1 = await so(D["db"], menang)
            sisa = [x for x in rol if x["id"] not in {y["roll_id"] for y in o1["items"][0]["roll_lines"]}]
            o2 = await so(D["db"], await _pesan(siapa, cus, _baris_roll(a, sisa)))
            assert isi(o1) == [(a, 100, 100, 0)] and isi(o2) == [(a, 50, 50, 0)]
            await _utuh(o1["id"], o2["id"])
    jalan(uji())


def test_versi_diganti_lewat_dua_tombol_bersamaan():
    """Satu orang mengeluarkan warnanya, orang lain memasukkan versi lain di detik yang sama: versi lain tidak pernah masuk tanpa persetujuan toko."""
    async def uji():
        from pembantu_vp3 import SETUJU, baca, baris, so, toko, warna

        async def ubah(h, o, **body):
            r = await D["c"].post(f"/api/sales-orders/{o['id']}/changes", headers=h, json={"note": "uji", **body})
            amd = r.json()
            if r.status_code == 200 and amd["status"] == "pending_approval":
                await D["c"].post(f"/api/amendments/{amd['id']}/decision", headers=D["h1" if h is D["h2"] else "h2"], json={"action": "approve", "note": "boleh"})
            return r
        for jeda in JEDA:
            a, b = await warna(D["db"], v1=80, v2=80)
            (c,) = await warna(D["db"], v1=80)
            o = await so(D["db"], await _pesan(D["h1"], await toko(D["db"]), baris(a, 40), baris(c, 10)))
            hapus = lambda: ubah(D["h1"], o, lines=[{"product_id": a, "remove": True}])                   # noqa: B023,E731
            tambah = lambda **kw: ubah(D["h2"], o, add_items=[{"product_id": b, "quantity": 40}], **kw)   # noqa: B023,E731
            await _papasan(hapus, tambah, jeda)
            for _ in range(2):
                r = await tambah()
                assert r.status_code == 409, (jeda, r.text[:300])
            akhir = await baca(D["db"], o["id"])
            assert b not in {i["product_id"] for i in akhir["items"]} and not akhir.get("versi_approvals"), (jeda, akhir["items"])
            await hapus()
            r = await tambah(versi_approval=SETUJU)
            akhir = await baca(D["db"], o["id"])
            assert r.status_code == 200 and {i["product_id"] for i in akhir["items"]} == {b, c} and [x["jenis"] for x in akhir["versi_approvals"]] == ["ganti"], (jeda, r.text[:300])
            await _utuh(o["id"])
    jalan(uji())


def test_toko_setuju_lagi_berpapasan_dengan_putusan_manajer():
    """Yang lebih dulu menang seluruhnya: penyatuannya berlaku dan tidak ada persetujuan baru, atau persetujuannya tercatat dan versi 2 tetap ada."""
    async def uji():
        from pembantu_vp3 import SETUJU, baca, baris, so, toko, warna
        lihat = set()
        for jeda in JEDA:
            a, b = await warna(D["db"], v1=200, v2=80)
            await D["db"].entity_prices.update_many({"product_id": b}, {"$set": {"sell_price": 45_000}})
            o = await so(D["db"], await _pesan(D["h1"], await toko(D["db"]), baris(a, 40), baris(b, 40), versi_choice="approved_mix", versi_approval=SETUJU))
            assert (await _cabut(D["h1"], o, keep_product_id=a)).json()["status"] == "menunggu"
            amd = await D["db"].doc_amendments.find_one({"doc_id": o["id"], "status": "pending_approval"})

            async def lagi():
                return await D["c"].post(f"/api/sales-orders/{o['id']}/versi-approval", headers=D["h1"],           # noqa: B023
                                         json={"product_id": b, "to_product_id": "", "approved_by": "Pak Joko"})   # noqa: B023

            async def putus():
                return await D["c"].post(f"/api/amendments/{amd['id']}/decision", headers=D["h2"], json={"action": "approve", "note": "boleh"})   # noqa: B023
            r = await _papasan(lagi, putus, jeda)
            akhir = await baca(D["db"], o["id"])
            punya = {i["product_id"] for i in akhir["items"]}
            hidup = [x for x in akhir["versi_approvals"] if x["jenis"] == "campur" and not x.get("dicabut")]
            status = (await D["db"].doc_amendments.find_one({"id": amd["id"]}))["status"]
            assert (punya, len(hidup), status) in (({a}, 0, "applied"), ({a, b}, 1, "rejected")), (jeda, punya, len(hidup), status, [x.text[:250] for x in r])
            lihat.add(status)
            await _utuh(o["id"])
        assert lihat == {"applied", "rejected"}, f"kedua urutannya harus teruji: {lihat}"
    jalan(uji())


def test_bagi_kiriman_yang_kalah_cepat_ditanya_lagi():
    """Dua toko memilih "bagi kiriman" atas versi 1 yang sama: yang kalah tidak menjadi Pending seluruhnya tanpa tahu, dan jawabannya selalu maju."""
    async def uji():
        from pembantu_vp3 import baris, isi, so, toko, warna
        for v2 in (30, 0):
            for jeda in JEDA:
                a, b = await warna(D["db"], v1=[60, 40], v2=v2)
                t = [await toko(D["db"]), await toko(D["db"])]
                r = await _papasan(lambda: _pesan(D["h1"], t[0], baris(a, 150), versi_choice="split"), lambda: _pesan(D["h2"], t[1], baris(a, 150), versi_choice="split"), jeda)
                assert sorted(x.status_code for x in r) == [200, 409], (v2, jeda, [x.text[:300] for x in r])
                menang, kalah = sorted(r, key=lambda x: x.status_code)
                assert isi(await so(D["db"], menang)) == [(a, 150, 100, 50)]
                g = kalah.json()["detail"]
                pilihan = [x["key"] for x in g["options"]]
                assert "split" not in pilihan and pilihan[0] == ("split_lain" if v2 else "wait"), (v2, jeda, g)
                h, cus = (D["h1"], t[0]) if r[0] is kalah else (D["h2"], t[1])
                o2 = await so(D["db"], await _pesan(h, cus, baris(a, 150), versi_choice=pilihan[0]))
                assert isi(o2) == [(b, 150, 30, 120) if v2 else (a, 150, 0, 150)], (v2, jeda, isi(o2))
                await _utuh((await so(D["db"], menang))["id"], o2["id"])
    jalan(uji())
