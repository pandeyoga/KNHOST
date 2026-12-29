"""P1-B — perjalanan yang belum punya gudang asal: yang mengubahnya petugas gudang barangnya, atau pemegang hak semua lokasi.
Melihatnya tidak berubah."""
from __future__ import annotations

import pytest

from tests_mem import pembantu_kirim as pk
from tests_mem.pembantu_kirim import PNG, ambil_semua, armada, barang, pesan, uid

PJ = "/api/logistics/perjalanan"


@pytest.fixture
async def d(db, akun, sesi, kepala_admin):
    """Dua gudang, satu petugas di tiap gudang, pagar lokasi menyala. `h_log` memegang semua lokasi."""
    from core_utils import now_iso
    from services import location_scope
    from services.config_resolver import set_value
    dunia = await pk.buat_dunia(db, akun, sesi, kepala_admin)
    dunia["jauh"] = uid("wh")
    await db.warehouses.insert_one({"id": dunia["jauh"], "name": "Gudang Soreang", "entity_id": pk.KSC, "city": "Bandung", "site_id": uid("site"),
                                    "is_active": True, "created_at": now_iso()})
    await db.users.update_one({"id": dunia["gdg"]["id"]}, {"$set": {"location_warehouse_ids": [dunia["wid"]]}})
    dunia["h"] = {}
    for w in (dunia["wid"], dunia["jauh"]):
        u = await akun("warehouse", entitas=(pk.KSC, pk.KANDA))
        await db.users.update_one({"id": u["id"]}, {"$set": {"location_warehouse_ids": [w]}})
        dunia["h"][w] = await sesi(u)
    await set_value("wms.location_scope_enforced", True, scope_type="global", actor="Uji", reason="uji pagar gudang")
    location_scope.invalidate()
    yield dunia
    await set_value("wms.location_scope_enforced", False, scope_type="global", actor="Uji", reason="uji selesai")
    location_scope.invalidate()


async def _susun(klien, db, d, i=0):
    so = await pesan(klien, db, d, [(await barang(db, d, f"Katun Lokasi {uid('x')}", rol=(50,)), 50)])
    await ambil_semua(klien, db, d, so["id"])
    r = (await pk.rencana(klien, d, so["id"]))["rencana"][0]
    p = await pk.perjalanan(klien, d, armada(d, i), [{"order_id": so["id"], "rencana_id": r["id"], "versi": r["versi"]}])
    assert not (await db.perjalanan_kirim.find_one({"id": p["id"]})).get("warehouse_id")
    return p


async def _semua_pintu(klien, d, p, h):
    """Kode jawaban setiap pintu yang mengubah perjalanan ini."""
    isi = {**armada(d), "versi": p["versi"], "muatan": [{k: m[k] for k in ("order_id", "rencana_id")} for m in p["muatan"]]}
    return {
        "ubah": (await klien.put(f"{PJ}/{p['id']}", headers=h, json=isi)).status_code,
        "foto": (await klien.post(f"{PJ}/{p['id']}/foto", headers=h, files={"file": ("a.png", PNG, "image/png")})).status_code,
        "surat jalan": (await klien.post(f"{PJ}/{p['id']}/berangkat", headers=h, json={"tahap": "surat_jalan"})).status_code,
        "berangkat": (await klien.post(f"{PJ}/{p['id']}/berangkat", headers=h, json={})).status_code,
        "batal": (await klien.post(f"{PJ}/{p['id']}/batal", headers=h, json={"alasan": "Truknya tidak jadi dipakai"})).status_code,
    }


async def test_petugas_gudang_lain_tidak_mengubah_perjalanan_tanpa_gudang_asal(klien, db, d):
    p = await _susun(klien, db, d)
    assert set((await _semua_pintu(klien, d, p, d["h"][d["jauh"]])).values()) == {403}
    kini = await db.perjalanan_kirim.find_one({"id": p["id"]}, {"_id": 0})
    assert (kini["status"], kini["versi"], kini["photos"]) == ("disusun", p["versi"], [])
    assert (await klien.get(f"{PJ}/{p['id']}", headers=d["h"][d["jauh"]])).status_code == 200      # melihatnya tetap boleh
    x = await klien.post(f"{PJ}/{p['id']}/batal", headers=d["h"][d["wid"]], json={"alasan": "Truknya tidak jadi dipakai"})
    assert x.status_code == 200, x.text                                                            # gudang barangnya boleh


async def test_tanpa_gudang_sama_sekali_hanya_pemegang_semua_lokasi(klien, db, d):
    p = await _susun(klien, db, d)
    await db.wms_tasks.update_many({"order_id": p["muatan"][0]["order_id"]}, {"$set": {"warehouse_id": ""}})
    await db.perjalanan_kirim.update_one({"id": p["id"]}, {"$set": {"gudang_ids": []}})
    for w in (d["wid"], d["jauh"]):
        x = await klien.post(f"{PJ}/{p['id']}/batal", headers=d["h"][w], json={"alasan": "Truknya tidak jadi dipakai"})
        assert x.status_code == 403 and "semua lokasi" in x.text, x.text
    x = await klien.post(f"{PJ}/{p['id']}/batal", headers=d["h_log"], json={"alasan": "Truknya tidak jadi dipakai"})
    assert x.status_code == 200, x.text


async def test_perjalanan_tanpa_barang_tetap_bisa_diurus_lokasi_pembuatnya(klien, db, d):
    """Hanya menjemput retur: tidak ada gudang barang, jadi yang mengurusnya petugas lokasi yang menyusunnya."""
    p = await _susun(klien, db, d)
    await db.wms_tasks.update_many({"order_id": p["muatan"][0]["order_id"]}, {"$set": {"warehouse_id": ""}})
    x = await klien.post(PJ, headers=d["h"][d["wid"]], json={**armada(d, 1), "muatan": []})
    if x.status_code != 200:                                    # perjalanan kosong ditolak: pakai yang tersimpan, seperti jemput retur
        await db.perjalanan_kirim.update_one({"id": p["id"]}, {"$set": {"gudang_ids": [], "gudang_pembuat": [d["wid"]]}})
    else:
        p = x.json()
        assert (await db.perjalanan_kirim.find_one({"id": p["id"]}))["gudang_pembuat"] == [d["wid"]]
    for w, kode in ((d["jauh"], 403), (d["wid"], 200)):
        x = await klien.post(f"{PJ}/{p['id']}/batal", headers=d["h"][w], json={"alasan": "Truknya tidak jadi dipakai"})
        assert x.status_code == kode, x.text
