"""G4-A putaran 3 — gudang asal perjalanan terisi sendiri.

Perjalanan yang belum berisi barang tidak menyebut gudang mana pun dan tetap terlihat oleh semua petugas gudang. Sejak ALUR-KIRIM satu truk dimuat
di satu tempat, jadi gudang asalnya = tempat muat barang yang dipilih (bukan lagi gudang surat jalan pertamanya) dan tetap itu walau surat jalannya
dibatalkan. Yang dikirim ulang tidak memilih barang, jadi gudangnya tetap diisi dari surat jalannya. Perjalanan lama yang gudangnya kosong dibaca dari
surat jalannya, datanya tidak diubah."""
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
        u = await akun("warehouse", entitas=(KSC, KANDA))
        await db.users.update_one({"id": u["id"]}, {"$set": {"location_warehouse_ids": [w]}})
        dunia["h"][w] = await sesi(u)
    await set_value("wms.location_scope_enforced", True, scope_type="global", actor="Uji", reason="uji pagar gudang")
    location_scope.invalidate()
    yield dunia
    await set_value("wms.location_scope_enforced", False, scope_type="global", actor="Uji", reason="uji selesai")
    location_scope.invalidate()
    mp.undo()


@pytest.fixture(autouse=True)
async def _truk_pulang(db, d):
    """Gudang tanpa gerbang berangkat dalam satu tekan: sopir dan truknya dipulangkan untuk uji berikutnya."""
    yield
    await db.logistics_deliveries.update_many({"status": {"$in": ["prepared", "loaded", "in_transit"]}}, {"$set": {"status": "cancelled"}})
    await db.perjalanan_kirim.update_many({"status": {"$in": ["disusun", "berangkat"]}}, {"$set": {"status": "batal"}})
    await db.fleet_vehicles.update_many({}, {"$set": {"status": "available"}})


async def _pilih(klien, d, pid, w, *so, h=None):
    """Petugas gudang `w` memilih barang siap dimuat di gudangnya untuk truk ini; kiriman lain di truk itu tidak disentuh. → jawaban mentah."""
    p = (await klien.get(f"{PJ}/{pid}", headers=d["h_log"])).json()
    pilih = {s["id"] for s in so}
    muatan = []
    for m in p["muatan"]:
        k = next((k for k in await pk.siap_dimuat(klien, d, m["order_id"])), None) if m["order_id"] in pilih else None
        r = (await pk.rencana(klien, d, m["order_id"]))["rencana"][0]
        muatan.append({"order_id": m["order_id"], "rencana_id": r["id"], "versi": r["versi"], **({"roll_ids": [x["roll_id"] for x in k["rolls"]]} if k else {})})
    return await klien.put(f"{PJ}/{pid}", headers=h or d["h"][w], json={**{k: p[k] for k in ("mode", "vehicle_id", "driver_user_id", "tanggal", "versi")}, "alasan": "Ikut jadwal truk",
                                                                       "warehouse_id": w, "muatan": muatan})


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


async def test_terisi_saat_barangnya_dipilih_dan_tetap_bila_surat_jalannya_dibatalkan(klien, db, d):
    so = await _siap(klien, db, d, "Asal Satu", KSC, d["wid"])
    p = await pk.perjalanan(klien, d, armada(d), await _muat(klien, d, so))
    assert await _asal(klien, db, d, p["id"]) == ("", "", "")
    assert all([await _terlihat(klien, d, p["id"], w) for w in d["h"]])        # belum punya gudang: semua petugas gudang melihatnya
    x = await _pilih(klien, d, p["id"], d["wid"], so)
    assert x.status_code == 200 and x.json()["gudang_asal"] == "Gudang Kopo A", x.text
    x = await pk.terbit_truk(klien, d, p['id'], h=d["h"][d["wid"]], status=None)
    assert x.status_code == 200 and len(x.json()["terbit"]) == 1, x.text
    assert x.json()["perjalanan"]["gudang_asal"] == "Gudang Kopo A"
    assert await _asal(klien, db, d, p["id"]) == (d["wid"], d["wid"], "Gudang Kopo A")
    assert [await _terlihat(klien, d, p["id"], w) for w in (d["wid"], d["lain"], d["jauh"])] == [True, False, False]
    s, = await sj(db, so["id"])
    x = await klien.post(f"{LG}/surat-jalan/{s['id']}/batal", headers=d["h_log"], json={"alasan": "Salah susun truk"})
    assert x.status_code == 200, x.text
    assert await _asal(klien, db, d, p["id"]) == (d["wid"], d["wid"], "Gudang Kopo A"), "barangnya masih di truk ini, jadi tempat muatnya tetap"
    assert [await _terlihat(klien, d, p["id"], w) for w in (d["wid"], d["lain"], d["jauh"])] == [True, False, False]
    # terbit lagi dari pengiriman yang sama: tetap di sana
    x = await pk.kirim_muatan(klien, d, so["id"], pj=p["id"], h=d["h"][d["wid"]])
    assert x.status_code == 200, x.text
    assert (await _asal(klien, db, d, p["id"]))[0] == d["wid"]


async def test_dua_gudang_tidak_saling_mengunci(klien, db, d):
    """Truk yang direncanakan untuk barang dua gudang diisi gudang kedua lebih dulu. Satu truk dimuat di satu tempat, jadi barang gudang pertama
    berangkat dengan truknya sendiri; petugas gudang pertama tetap melihat truk bersama itu, dan barangnya tidak ikut tertahan."""
    a, b = await _siap(klien, db, d, "Dua Satu", KSC, d["wid"]), await _siap(klien, db, d, "Dua Dua", KANDA, d["lain"])
    p = await pk.perjalanan(klien, d, armada(d, 1), await _muat(klien, d, a, b))
    x = await _pilih(klien, d, p["id"], d["lain"], b)
    assert x.status_code == 200, x.text
    assert (await _asal(klien, db, d, p["id"]))[0] == d["lain"]
    assert [await _terlihat(klien, d, p["id"], w) for w in (d["wid"], d["lain"], d["jauh"])] == [True, True, False]
    assert (await _pilih(klien, d, p["id"], d["jauh"])).status_code == 403
    x = await _pilih(klien, d, p["id"], d["wid"], a, h=d["h_log"])
    assert x.status_code == 409 and x.json()["detail"]["code"] == "ROLL_BUKAN_DI_SINI", x.text
    # truknya kini milik tempat muatnya: petugas gudang pertama membukanya, mengubahnya lewat logistik atau gudang yang memuatnya
    m = next(m for m in p["muatan"] if m["order_id"] == a["id"])
    for h, jadi in ((d["h"][d["jauh"]], 403), (d["h"][d["wid"]], 403), (d["h"][d["lain"]], 200)):
        x = await klien.post(f"{PJ}/{p['id']}/muatan/{m['id']}/keluarkan", headers=h, json={"alasan": "Naik truk sendiri"})
        assert x.status_code == jadi, x.text
    x = await pk.kirim_muatan(klien, d, a["id"], h=d["h"][d["wid"]])
    assert x.status_code == 200 and len(x.json()["terbit"]) == 1, x.text
    q = x.json()["perjalanan"]
    x = await pk.terbit_truk(klien, d, p["id"], h=d["h"][d["lain"]], status=None)
    assert x.status_code == 200 and len(x.json()["terbit"]) == 1, x.text
    assert [(await _asal(klien, db, d, y))[0] for y in (p["id"], q["id"])] == [d["lain"], d["wid"]]
    for w, y in ((d["lain"], p), (d["wid"], q)):               # ongkir truknya dibuka gudangnya masing-masing
        x = await klien.get(f"{LG}/ongkir/rancang", headers=d["h"][w], params={"jenis": "perjalanan", "sumber_id": y["id"], "amount": 90000})
        assert x.status_code == 200 and x.json()["sumber"]["warehouse_id"] == w, x.text


async def test_gudang_yang_dipilih_orang_tidak_diganti(klien, db, d):
    a, b = await _siap(klien, db, d, "Pilih Satu", KSC, d["wid"]), await _siap(klien, db, d, "Pilih Dua", KANDA, d["lain"])
    p = await pk.perjalanan(klien, d, armada(d, warehouse_id=d["wid"], tanggal=hari(3)), await _muat(klien, d, a, b))
    x = await _pilih(klien, d, p["id"], d["lain"], b)
    assert x.status_code == 403, x.text        # aturan putaran 2: hanya gudang yang dipilih yang mengubahnya
    x = await _pilih(klien, d, p["id"], d["wid"], a)
    assert x.status_code == 200, x.text
    x = await _pilih(klien, d, p["id"], d["lain"], b, h=d["h_log"])
    assert x.status_code == 409 and x.json()["detail"]["code"] == "ROLL_BUKAN_DI_SINI", x.text
    assert (await _asal(klien, db, d, p["id"]))[0] == d["wid"]
    assert (await _pilih(klien, d, p["id"], d["lain"])).status_code == 403


async def test_perjalanan_lama_dibaca_dari_surat_jalannya_tanpa_diubah(klien, db, d):
    so = await _siap(klien, db, d, "Lama Satu", KSC, d["lain"])
    p = await pk.perjalanan(klien, d, armada(d, 1, tanggal=hari(5)), await _muat(klien, d, so))
    assert (await pk.terbit_truk(klien, d, p['id'], h=d["h"][d["lain"]], status=None)).status_code == 200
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
    p = await pk.perjalanan(klien, d, armada(d, tanggal=hari(6)), await _muat(klien, d, so))
    assert (await pk.terbit_truk(klien, d, p['id'], h=d["h_log"], status=None)).status_code == 200
    await klien.post(f"{PJ}/{p['id']}/foto", headers=d["h_log"], files={"file": ("muat.png", pk.PNG, "image/png")})
    x = await klien.post(f"{PJ}/{p['id']}/berangkat", headers=d["h_log"])
    assert x.status_code == 200, x.text
    x = await klien.post(f"{LG}/deliveries/{x.json()['pengiriman'][0]['id']}/transition", headers=d["h_log"], json={"to": "failed", "reason": "Toko sedang tutup"})
    assert x.status_code == 200, x.text
    p2 = await pk.perjalanan(klien, d, armada(d, 1, tanggal=hari(7)), await _muat(klien, d, so))
    assert await _asal(klien, db, d, p2["id"]) == (d["wid"], d["wid"], "Gudang Kopo A")
    assert (await _asal(klien, db, d, p["id"]))[0] == d["wid"]
    # surat jalannya dibatalkan sebelum truk kedua berangkat: gudang yang terisi sendiri kosong lagi
    s, = await sj(db, so["id"])
    x = await klien.post(f"{LG}/surat-jalan/{s['id']}/batal", headers=d["h_log"], json={"alasan": "Barangnya kembali ke rak"})
    assert x.status_code == 200, x.text
    assert await _asal(klien, db, d, p2["id"]) == ("", "", "")
