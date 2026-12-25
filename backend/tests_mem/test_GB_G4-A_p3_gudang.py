"""G4-A putaran 3 — gudang asal perjalanan terisi sendiri dari surat jalannya.

Perjalanan yang belum punya surat jalan tidak menyebut gudang mana pun dan tetap terlihat oleh semua petugas gudang. Begitu surat
jalan pertamanya terbit, gudang surat jalan itu menjadi gudang asalnya. Perjalanan lama yang gudangnya kosong dibaca dari surat
jalannya, datanya tidak diubah."""
from __future__ import annotations

import pytest

from tests_mem import pembantu_kirim as pk
from tests_mem.pembantu_kirim import KANDA, KSC, ambil_semua, armada, barang, hari, pesan, sj, uid

pytestmark = pytest.mark.anyio
LG, PJ = "/api/logistics", "/api/logistics/perjalanan"


@pytest.fixture(scope="module")
async def d(db, akun, sesi, kepala_admin, tmp_path_factory):
    """Tiga gudang, satu petugas di tiap gudang, pagar lokasi menyala. `lain` = gudang kedua yang barangnya ikut, `jauh` = tidak ikut."""
    from core_utils import now_iso
    from services import location_scope, storage_service
    from services.config_resolver import set_value
    mp = pytest.MonkeyPatch()
    mp.setattr(storage_service, "STORAGE_DIR", tmp_path_factory.mktemp("p3gudang"))
    dunia = await pk.buat_dunia(db, akun, sesi, kepala_admin)
    for kunci, nama in (("lain", "Gudang Rancaekek"), ("jauh", "Gudang Soreang")):
        dunia[kunci] = uid("wh")
        await db.warehouses.insert_one({"id": dunia[kunci], "name": nama, "entity_id": KANDA, "city": "Bandung", "site_id": uid("site"),
                                        "is_active": True, "created_at": now_iso()})
    await db.users.update_one({"id": dunia["gdg"]["id"]}, {"$set": {"location_warehouse_ids": [dunia["wid"], dunia["lain"]]}})
    dunia["h"] = {}
    for w in (dunia["wid"], dunia["lain"], dunia["jauh"]):
        u = await akun("warehouse_admin", entitas=(KSC, KANDA))
        await db.users.update_one({"id": u["id"]}, {"$set": {"location_warehouse_ids": [w]}})
        dunia["h"][w] = await sesi(u)
    await set_value("wms.location_scope_enforced", True, scope_type="global", actor="Uji", reason="uji pagar gudang")
    location_scope.invalidate()
    yield dunia
    await set_value("wms.location_scope_enforced", False, scope_type="global", actor="Uji", reason="uji selesai")
    location_scope.invalidate()
    mp.undo()


async def _siap(klien, db, d, nama, ent, wid):
    a = await barang(db, {**d, "wid": wid}, nama, ent=ent)
    so = await pesan(klien, db, d, [(a, 50)], ent=ent)
    await ambil_semua(klien, db, d, so["id"])
    return so


async def _muat(klien, d, *so):
    out = []
    for s in so:
        r = (await pk.rencana(klien, d, s["id"]))["rencana"][0]
        out.append({"order_id": s["id"], "rencana_id": r["id"], "versi": r["versi"]})
    return out


async def _terlihat(klien, d, pid, w):
    """Daftar dan rinciannya selalu sepakat."""
    buka = (await klien.get(f"{PJ}/{pid}", headers=d["h"][w])).status_code == 200
    ada = pid in {p["id"] for p in (await klien.get(PJ, headers=d["h"][w], params={"page_size": 100})).json()["items"]}
    assert buka is ada, (buka, ada)
    return buka


async def _asal(klien, db, d, pid):
    """(tersimpan, terbaca di rincian, namanya, terbaca di daftar)"""
    p = await db.perjalanan_kirim.find_one({"id": pid}, {"_id": 0})
    x = (await klien.get(f"{PJ}/{pid}", headers=d["h_log"])).json()
    y = next(r for r in (await klien.get(PJ, headers=d["h_log"], params={"page_size": 100})).json()["items"] if r["id"] == pid)
    assert (x["warehouse_id"], x["gudang_asal"]) == (y["warehouse_id"], y["gudang_asal"])
    return p.get("warehouse_id") or "", x["warehouse_id"], x["gudang_asal"]


async def test_terisi_saat_surat_jalan_terbit_dan_kosong_lagi_bila_dibatalkan(klien, db, d):
    so = await _siap(klien, db, d, "Asal Satu", KSC, d["wid"])
    p = await pk.perjalanan(klien, d, armada(d), await _muat(klien, d, so))
    assert await _asal(klien, db, d, p["id"]) == ("", "", "")
    assert all([await _terlihat(klien, d, p["id"], w) for w in d["h"]])        # belum punya gudang: semua petugas gudang melihatnya
    x = await klien.post(f"{PJ}/{p['id']}/surat-jalan", headers=d["h"][d["wid"]])
    assert x.status_code == 200 and len(x.json()["terbit"]) == 1, x.text
    assert x.json()["perjalanan"]["gudang_asal"] == "Gudang Kopo A"
    assert await _asal(klien, db, d, p["id"]) == (d["wid"], d["wid"], "Gudang Kopo A")
    assert [await _terlihat(klien, d, p["id"], w) for w in (d["wid"], d["lain"], d["jauh"])] == [True, False, False]
    s, = await sj(db, so["id"])
    x = await klien.post(f"{LG}/surat-jalan/{s['id']}/batal", headers=d["h_log"], json={"alasan": "Salah susun truk"})
    assert x.status_code == 200, x.text
    assert await _asal(klien, db, d, p["id"]) == ("", "", "")
    # terbit lagi, kali ini dari papan Rencana kirim: tetap terisi
    r = (await pk.rencana(klien, d, so["id"]))["rencana"][0]
    x = await klien.post(f"{LG}/surat-jalan/{so['id']}/terbit", headers=d["h"][d["wid"]], json={"warehouse_id": d["wid"], "rencana_id": r["id"]})
    assert x.status_code == 200, x.text
    assert (await _asal(klien, db, d, p["id"]))[0] == d["wid"]


async def test_dua_gudang_tidak_saling_mengunci(klien, db, d):
    """Gudang kedua lebih dulu menerbitkan surat jalannya. Petugas gudang pertama tetap bisa membuka, menerbitkan, dan mengubah truknya."""
    a, b = await _siap(klien, db, d, "Dua Satu", KSC, d["wid"]), await _siap(klien, db, d, "Dua Dua", KANDA, d["lain"])
    p = await pk.perjalanan(klien, d, armada(d, 1), await _muat(klien, d, a, b))
    x = await klien.post(f"{PJ}/{p['id']}/surat-jalan", headers=d["h"][d["lain"]])
    assert x.status_code == 200 and len(x.json()["terbit"]) == 1, x.text
    assert (await _asal(klien, db, d, p["id"]))[0] == d["lain"]
    assert [await _terlihat(klien, d, p["id"], w) for w in (d["wid"], d["lain"], d["jauh"])] == [True, True, False]
    versi = (await klien.get(f"{PJ}/{p['id']}", headers=d["h_log"])).json()["versi"]
    ubah = {**armada(d, 1, tanggal=hari(2)), "versi": versi, "muatan": await _muat(klien, d, a, b)}
    assert (await klien.put(f"{PJ}/{p['id']}", headers=d["h"][d["jauh"]], json=ubah)).status_code == 403
    x = await klien.put(f"{PJ}/{p['id']}", headers=d["h"][d["wid"]], json=ubah)
    assert x.status_code == 200 and x.json()["tanggal"] == hari(2), x.text
    x = await klien.post(f"{PJ}/{p['id']}/surat-jalan", headers=d["h"][d["wid"]])
    assert x.status_code == 200 and len(x.json()["terbit"]) == 1, x.text
    assert (await _asal(klien, db, d, p["id"]))[0] == d["lain"]        # yang pertama terbit tetap gudang asalnya
    for w in (d["wid"], d["lain"]):               # ongkir truk bersama: kedua gudang tetap bisa membukanya
        x = await klien.get(f"{LG}/ongkir/rancang", headers=d["h"][w], params={"jenis": "perjalanan", "sumber_id": p["id"], "amount": 90000})
        assert x.status_code == 200 and x.json()["sumber"]["warehouse_id"] == "", x.text


async def test_gudang_yang_dipilih_orang_tidak_diganti(klien, db, d):
    a, b = await _siap(klien, db, d, "Pilih Satu", KSC, d["wid"]), await _siap(klien, db, d, "Pilih Dua", KANDA, d["lain"])
    p = await pk.perjalanan(klien, d, armada(d, warehouse_id=d["wid"], tanggal=hari(3)), await _muat(klien, d, a, b))
    x = await klien.post(f"{PJ}/{p['id']}/surat-jalan", headers=d["h"][d["lain"]])
    assert x.status_code == 200 and len(x.json()["terbit"]) == 1, x.text
    assert (await _asal(klien, db, d, p["id"]))[0] == d["wid"]
    versi = (await klien.get(f"{PJ}/{p['id']}", headers=d["h_log"])).json()["versi"]
    x = await klien.put(f"{PJ}/{p['id']}", headers=d["h"][d["lain"]], json={**armada(d, tanggal=hari(4)), "versi": versi, "muatan": await _muat(klien, d, a, b)})
    assert x.status_code == 403, x.text        # aturan putaran 2: hanya gudang yang dipilih yang mengubahnya


async def test_perjalanan_lama_dibaca_dari_surat_jalannya_tanpa_diubah(klien, db, d):
    so = await _siap(klien, db, d, "Lama Satu", KSC, d["lain"])
    p = await pk.perjalanan(klien, d, armada(d, 1, tanggal=hari(5)), await _muat(klien, d, so))
    assert (await klien.post(f"{PJ}/{p['id']}/surat-jalan", headers=d["h"][d["lain"]])).status_code == 200
    # bentuk data sebelum gudang asal diisi otomatis
    await db.perjalanan_kirim.update_one({"id": p["id"]}, {"$set": {"warehouse_id": ""}, "$unset": {"gudang_otomatis": "", "gudang_ids": ""}})
    semula = await db.perjalanan_kirim.find_one({"id": p["id"]})
    assert await _asal(klien, db, d, p["id"]) == ("", d["lain"], "Gudang Rancaekek")
    assert all([await _terlihat(klien, d, p["id"], w) for w in d["h"]])
    x = await klien.get(f"{LG}/ongkir/rancang", headers=d["h_log"], params={"jenis": "perjalanan", "sumber_id": p["id"], "amount": 50000})
    assert x.status_code == 200 and x.json()["sumber"]["warehouse_id"] == d["lain"], x.text
    x = await klien.get(f"/api/pdf/render/trip_recap/{p['id']}", headers=d["h_log"], params={"format": "html"})
    assert x.status_code == 200 and "Gudang Rancaekek" in x.text
    assert await db.perjalanan_kirim.find_one({"id": p["id"]}) == semula


async def test_kirim_ulang_langsung_menyebut_gudangnya(klien, db, d):
    """Surat jalannya sudah ada sejak truk pertama gagal: gudang asal truk kedua terisi saat perjalanannya dibuat."""
    so = await _siap(klien, db, d, "Ulang Satu", KSC, d["wid"])
    p = await pk.perjalanan(klien, d, armada(d, driver_user_id="", tanggal=hari(6)), await _muat(klien, d, so))
    assert (await klien.post(f"{PJ}/{p['id']}/surat-jalan", headers=d["h_log"])).status_code == 200
    await klien.post(f"{PJ}/{p['id']}/foto", headers=d["h_log"], files={"file": ("muat.png", pk.PNG, "image/png")})
    x = await klien.post(f"{PJ}/{p['id']}/berangkat", headers=d["h_log"])
    assert x.status_code == 200, x.text
    x = await klien.post(f"{LG}/deliveries/{x.json()['pengiriman'][0]['id']}/transition", headers=d["h_log"], json={"to": "failed", "reason": "Toko sedang tutup"})
    assert x.status_code == 200, x.text
    p2 = await pk.perjalanan(klien, d, armada(d, 1, driver_user_id="", tanggal=hari(7)), await _muat(klien, d, so))
    assert await _asal(klien, db, d, p2["id"]) == (d["wid"], d["wid"], "Gudang Kopo A")
    assert (await _asal(klien, db, d, p["id"]))[0] == d["wid"]
