"""G4-A putaran 3 — keputusan pemilik 2 Sep 2026: sopir melihat pengiriman seluas PT-nya dan menulis hanya pada kiriman yang
ditugaskan kepadanya. Pengaturan `logistik.sopir_hanya_tugasnya` (bawaan mati) mempersempit yang dilihatnya ke tugasnya saja.

Tiap uji berjalan dua kali: pengaturannya tidak pernah disentuh ("bawaan"), dan dinyalakan ("dibatasi")."""
from __future__ import annotations

import pytest

from tests_mem import pembantu_kirim as pk
from tests_mem.pembantu_kirim import KANDA, KSC, ambil_semua, armada, barang, pesan

pytestmark = pytest.mark.anyio
LG, PJ = "/api/logistics", "/api/logistics/perjalanan"
KUNCI = "logistik.sopir_hanya_tugasnya"
HARGA = 12345
#: harga satuan, nilai 50 m, dan nilai berikut PPN 11% / 12%, dengan dan tanpa titik ribuan
UANG = ("12345", "12.345", "617250", "617.250", "685147", "691320", "87654", "87.654")
#: biaya ekspedisi di satu pengiriman; catatan ongkir sendiri tidak pernah terbuka bagi sopir, jadi angka ini pun tidak
BIAYA = 87654


@pytest.fixture(scope="module")
async def d(db, akun, sesi, kepala_admin, klien, tmp_path_factory):
    """Dua truk: satu dibawa Asep berisi pesanan KSC dan pesanan Kanda, satu lagi dibawa Beni (keduanya sopir KSC)."""
    from services import storage_service
    mp = pytest.MonkeyPatch()
    mp.setattr(storage_service, "STORAGE_DIR", tmp_path_factory.mktemp("p3sopir"))
    dunia = await pk.buat_dunia(db, akun, sesi, kepala_admin)
    # peran buatan yang boleh mencetak: ukurannya izin dan cakupan data, bukan nama peran
    r = await klien.post("/api/access/roles", headers=kepala_admin, json={
        "label": "Pengantar Bercetak", "base_role": "", "description": "peran uji", "traits": {"data_scope": "milik_sendiri", "kategori_kerja": "sopir"},
        "permissions": {"logistics": ["view", "update"], "document": ["view", "print"]}})
    assert r.status_code == 200, r.text
    peran = (r.json().get("role") or r.json())["id"]
    asep, beni = dunia["sopir"], await akun(peran, entitas=(KSC,))
    dunia.update(asep=dunia["h_sopir"], beni=await sesi(beni), akun_beni=beni)
    a = await pesan(klien, db, dunia, [(await barang(db, dunia, "Katun Asep", harga=HARGA), 50)])
    b = await pesan(klien, db, dunia, [(await barang(db, dunia, "Katun Asep Kanda", ent=KANDA, harga=HARGA), 50)], ent=KANDA)
    c = await pesan(klien, db, dunia, [(await barang(db, dunia, "Katun Beni", harga=HARGA), 50)])
    dunia["asep_"] = await _truk(klien, db, dunia, [a, b], asep["id"], 0)
    dunia["beni_"] = await _truk(klien, db, dunia, [c], beni["id"], 1)
    dunia["so"] = {"a": a, "b": b, "c": c}
    await db.logistics_deliveries.update_many({}, {"$set": {"shipping_cost": BIAYA}})
    yield dunia
    mp.undo()


async def _truk(klien, db, d, so, sopir, i):
    muatan = []
    for s in so:
        r, = (await pk.rencana(klien, d, s["id"]))["rencana"]
        muatan.append({"order_id": s["id"], "rencana_id": r["id"], "versi": r["versi"]})
        await ambil_semua(klien, db, d, s["id"])
    p = await pk.perjalanan(klien, d, armada(d, i, driver_user_id=sopir), muatan)
    x = await klien.post(f"{PJ}/{p['id']}/surat-jalan", headers=d["h_log"])
    assert x.status_code == 200 and not x.json()["belum"], x.text
    kirim = {k["entity_id"]: k async for k in db.logistics_deliveries.find({"perjalanan_id": p["id"]}, {"_id": 0})}
    foto = {}
    for ent, k in kirim.items():
        x = await klien.post(f"{LG}/deliveries/{k['id']}/photos", headers=d["h_log"], files={"file": ("muat.png", pk.PNG, "image/png")}, data={"kind": "load"})
        assert x.status_code == 200, x.text
        foto[ent] = x.json()["id"]
    x = await klien.post(f"{PJ}/{p['id']}/foto", headers=d["h_log"], files={"file": ("truk.png", pk.PNG, "image/png")})
    assert x.status_code == 200, x.text
    return {"id": p["id"], "number": p["number"], "kirim": kirim, "foto": foto, "foto_truk": x.json()["photos"][-1]["id"] if "photos" in x.json() else x.json()["id"]}


@pytest.fixture(params=["bawaan", "dibatasi"])
async def batas(request, d):
    if request.param == "bawaan":
        yield False
        return
    await pk.atur(KUNCI, True, semua_pt=True)
    yield True
    await pk.atur(KUNCI, False, semua_pt=True)


async def _buka(klien, h, jalan, boleh, **kw):
    x = await klien.get(jalan, headers=h, **kw)
    assert (x.status_code == 200) is boleh and (boleh or x.status_code in (403, 404)), (jalan, x.status_code, x.text[:300])
    return x


def _tanpa_uang(x):
    ada = [u for u in UANG if u in x.text]
    assert not ada, (ada, x.request.url, x.text[:600])


async def test_bawaannya_mati(db):
    from config_registry import require
    from services.config_resolver import value_of
    e = require(KUNCI)
    assert await value_of(KUNCI) is False and e["label"] and e["help"] and e["impact"]


async def test_rincian_foto_dan_cetakan(klien, d, batas):
    """Kiriman sopir lain di PT yang sama: terbuka seluas PT, tertutup bila dibatasi. Tugasnya sendiri selalu terbuka, PT mana pun."""
    asep, beni = d["asep_"], d["beni_"]
    for h, truk, boleh in ((d["beni"], beni, True), (d["beni"], asep, not batas), (d["asep"], asep, True), (d["asep"], beni, not batas)):
        for ent, k in truk["kirim"].items():
            ya = boleh and (ent == KSC or h is d["asep"])     # kiriman PT lain hanya bagi yang ditugaskan
            for ujung in ("", "/manifest", f"/photos/{truk['foto'][ent]}"):
                x = await _buka(klien, h, f"{LG}/deliveries/{k['id']}{ujung}", ya)
                if not ujung.startswith("/photos"):
                    _tanpa_uang(x)
            if h is d["beni"]:
                _tanpa_uang(await _buka(klien, h, f"/api/pdf/render/delivery_manifest/{k['id']}", ya, params={"format": "html"}))
        x = await _buka(klien, h, f"{PJ}/{truk['id']}", boleh)
        _tanpa_uang(x)
        await _buka(klien, h, f"{PJ}/{truk['id']}/foto/{truk['foto_truk']}", boleh)
        if h is d["beni"]:
            cetak = await _buka(klien, h, f"/api/pdf/render/trip_recap/{truk['id']}", boleh, params={"format": "html"})
            _tanpa_uang(cetak)
            if boleh and truk is asep:      # bagian PT lain di truk itu tetap tidak disebut
                for y in (x, cetak):
                    assert d["so"]["a"]["number"] in y.text and d["so"]["b"]["number"] not in y.text


async def test_daftar_dan_angka(klien, d, batas):
    milik = {"asep": {k["id"] for k in d["asep_"]["kirim"].values()}, "beni": {k["id"] for k in d["beni_"]["kirim"].values()}}
    kanda = d["asep_"]["kirim"][KANDA]["id"]
    for nama, lain in (("asep", "beni"), ("beni", "asep")):
        h = d[nama]
        harus = milik[nama] | (set() if batas else milik[lain] - {kanda})
        x = await klien.get(f"{LG}/deliveries", headers=h)
        assert {k["id"] for k in x.json()} == harus, nama
        _tanpa_uang(x)
        x = await klien.get(f"{LG}/deliveries", headers=h, params={"mine": True})
        assert {k["id"] for k in x.json()} == milik[nama]
        x = (await klien.get(f"{LG}/summary", headers=h)).json()
        assert x["total"] == len(harus), (nama, x)
        x = await klien.get(f"{LG}/dashboard", headers=h)
        assert {k["id"] for k in x.json()["active"]} == harus, nama
        _tanpa_uang(x)
    for jenis, sasaran in (("delivery_manifest", {n: {k["id"] for k in d[f"{n}_"]["kirim"].values()} - {kanda} for n in ("asep", "beni")}),
                           ("trip_recap", {n: {d[f"{n}_"]["id"]} for n in ("asep", "beni")})):
        x = await klien.get(f"/api/pdf/documents/{jenis}", headers=d["beni"])
        assert x.status_code == 200, x.text
        ids = {r.get("source_id") or r.get("id") for r in x.json()["documents"]}
        assert sasaran["beni"] <= ids and (sasaran["asep"] <= ids) is (not batas) and kanda not in ids, (jenis, ids)
        _tanpa_uang(x)


async def test_riwayat(klien, db, d, batas, monkeypatch):
    """Penggabung MongoDB riwayat (`$substrCP`) tidak dikenal tiruannya: di sini hanya saringan dan isi jawabannya. Hitungannya diuji di MongoDB asli."""
    from routers import logistics as pintu

    async def tiruan(saring, *_a, **_k):
        rows = await db.logistics_deliveries.find({**saring, "status": "failed"}, {"_id": 0, "photos": 0, "timeline": 0, "positions": 0}).to_list(50)
        return {"rows": rows, "total": len(rows), "stats": {"total": len(rows), "shipping_cost_total": sum(r["shipping_cost"] for r in rows)}}
    monkeypatch.setattr(pintu.lg, "history", tiruan)
    ids = [d["asep_"]["kirim"][KSC]["id"], d["beni_"]["kirim"][KSC]["id"]]
    await db.logistics_deliveries.update_many({"id": {"$in": ids}}, {"$set": {"status": "failed", "fail_reason": "Toko tutup"}})
    try:
        for nama, milik in (("asep", ids[0]), ("beni", ids[1])):
            x = await klien.get(f"{LG}/history", headers=d[nama])
            assert {k["id"] for k in x.json()["rows"]} == ({milik} if batas else set(ids)), nama
            assert "shipping_cost_total" not in x.json()["stats"]
            _tanpa_uang(x)
        x = (await klien.get(f"{LG}/history", headers=d["h_log"])).json()      # bagian logistik tetap melihat biayanya
        assert x["rows"][0]["shipping_cost"] == BIAYA and x["stats"]["shipping_cost_total"] >= 2 * BIAYA
    finally:
        await db.logistics_deliveries.update_many({"id": {"$in": ids}}, {"$set": {"status": "prepared", "fail_reason": ""}})


async def test_daftar_perjalanan(klien, d, batas):
    dua = {"asep": d["asep_"]["id"], "beni": d["beni_"]["id"]}
    for nama in dua:
        x = await klien.get(PJ, headers=d[nama])
        assert {p["id"] for p in x.json()["items"]} == ({dua[nama]} if batas else set(dua.values())), nama
        _tanpa_uang(x)
        x = (await klien.get(PJ, headers=d[nama], params={"saya": True})).json()       # layar "Perjalanan saya" di HP
        assert [p["id"] for p in x["items"]] == [dua[nama]] and x["total"] == 1, nama
    bagian = next(p for p in (await klien.get(PJ, headers=d["beni"])).json()["items"] + [None] if not p or p["id"] == dua["asep"])
    assert batas or [m["order_number"] for m in bagian["muatan"]] == [d["so"]["a"]["number"]]


async def test_menulis_hanya_pada_tugasnya(klien, db, d, batas):
    """Yang terlihat bukan berarti boleh diurus: foto, posisi, tahapan, serah terima, dan keberangkatan truk orang lain ditolak."""
    semula = {n: await db.logistics_deliveries.find_one({"id": d[n]["kirim"][KSC]["id"]}, {"_id": 0}) for n in ("asep_", "beni_")}
    for nama, lain in (("asep", "beni_"), ("beni", "asep_")):
        h, k = d[nama], semula[lain]["id"]
        foto = {"files": {"file": ("a.png", pk.PNG, "image/png")}, "data": {"kind": "load"}}
        for cara, jalan, isi in (
                ("post", f"{LG}/deliveries/{k}/photos", foto), ("post", f"{LG}/deliveries/{k}/positions", {"json": {"location": "Tol Pasteur"}}),
                ("post", f"{LG}/deliveries/{k}/transition", {"json": {"to": "loaded"}}),
                ("post", f"{LG}/deliveries/{k}/pickup-handover", {"json": {"pickup_code": "123456", "picker_name": "Bu Rina", "picker_id_no": "3273010101010001"}}),
                ("delete", f"{LG}/deliveries/{k}/photos/{d[lain]['foto'][KSC]}", {}),
                ("post", f"{PJ}/{d[lain]['id']}/foto", {"files": foto["files"]}), ("post", f"{PJ}/{d[lain]['id']}/berangkat", {})):
            x = await getattr(klien, cara)(jalan, headers=h, **isi)
            assert x.status_code in ((403, 404) if batas else (403,)), (jalan, x.status_code, x.text)
        x = await klien.post(f"{LG}/my-route", headers=h, json={"ids": [k]})
        assert x.status_code == 400, x.text
    for n, isi in semula.items():
        assert await db.logistics_deliveries.find_one({"id": isi["id"]}, {"_id": 0}) == isi
    # kiriman PT lain yang ditugaskan kepadanya tetap bisa diurus
    x = await klien.post(f"{LG}/deliveries/{d['asep_']['kirim'][KANDA]['id']}/photos", headers=d["asep"],
                         files={"file": ("terpal.png", pk.PNG, "image/png")}, data={"kind": "load"})
    assert x.status_code == 200, x.text


async def test_layar_tahu_mana_yang_boleh_diurus(klien, d, batas):
    """Tombol foto, posisi, dan tahapan hanya tampil pada kiriman yang akan diterima server."""
    x = await klien.get(f"{LG}/deliveries/{d['beni_']['kirim'][KSC]['id']}", headers=d["beni"])
    assert x.json()["boleh_diurus"] is True
    x = await klien.get(f"{LG}/deliveries/{d['beni_']['kirim'][KSC]['id']}", headers=d["h_log"])
    assert x.json()["boleh_diurus"] is True
    x = await klien.get(f"{LG}/deliveries/{d['asep_']['kirim'][KSC]['id']}", headers=d["beni"])
    assert x.status_code == 404 if batas else x.json()["boleh_diurus"] is False


async def test_sales_tetap_hanya_perjalanan_pesanannya(klien, db, d, batas):
    """Pilihan ini milik petugas antar: sales tetap hanya membuka perjalanan yang membawa pesanannya."""
    dua = (await klien.get("/api/auth/me", headers=d["h_sales2"])).json()
    dua = dua.get("user") or dua
    x = await klien.get(f"{PJ}/{d['beni_']['id']}", headers=d["h_sales2"])
    assert x.status_code == 403, (dua["id"], x.text)
    assert (await klien.get(PJ, headers=d["h_sales2"])).json()["items"] == []
