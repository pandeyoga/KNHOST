"""G4-A — perjalanan dan surat jalan dipagari gudang tempat petugas bekerja, dan barang yang sudah ada di sebuah gudang selalu bisa
dikirim keluar. Ini dasar tiga pembebasan `logistik_rencana.py` di `scripts/audit_warehouse_scope.py`."""
from __future__ import annotations

import pytest

from tests_mem import pembantu_kirim as pk
from tests_mem.pembantu_kirim import KANDA, KSC, ambil_semua, armada, barang, pesan, sj, uid

pytestmark = pytest.mark.anyio
LG = "/api/logistics"


@pytest.fixture(scope="module")
async def d(db, akun, sesi, kepala_admin):
    """Dua gudang, dan satu petugas di tiap gudang."""
    from core_utils import now_iso
    from services import location_scope
    from services.config_resolver import set_value
    dunia = await pk.buat_dunia(db, akun, sesi, kepala_admin)
    lain = uid("wh")
    await db.warehouses.insert_one({"id": lain, "name": "Gudang Rancaekek", "entity_id": KANDA, "city": "Bandung", "site_id": uid("site"),
                                    "is_active": True, "created_at": now_iso()})
    dunia["lain"] = lain
    await db.users.update_one({"id": dunia["gdg"]["id"]}, {"$set": {"location_warehouse_ids": [dunia["wid"], lain]}})      # penyiap barang di keduanya
    dunia["h"] = {}
    for w in (dunia["wid"], lain):
        u = await akun("warehouse", entitas=(KSC, KANDA))
        await db.users.update_one({"id": u["id"]}, {"$set": {"location_warehouse_ids": [w]}})
        dunia["h"][w] = await sesi(u)
    await set_value("wms.location_scope_enforced", True, scope_type="global", actor="Uji", reason="uji pagar gudang")
    location_scope.invalidate()
    yield dunia
    await set_value("wms.location_scope_enforced", False, scope_type="global", actor="Uji", reason="uji selesai")
    location_scope.invalidate()


async def _siap(klien, db, d, nama, ent, wid):
    """Pesanan yang barangnya sudah diambil di gudang `wid`."""
    a = await barang(db, {**d, "wid": wid}, nama, ent=ent)
    so = await pesan(klien, db, d, [(a, 50)], ent=ent)
    await ambil_semua(klien, db, d, so["id"])
    return so, (await pk.rencana(klien, d, so["id"]))["rencana"][0]


def _muat(so, r):
    return {"order_id": so["id"], "rencana_id": r["id"], "versi": r["versi"]}


async def test_petugas_hanya_dari_gudangnya(klien, db, d):
    so, r = await _siap(klien, db, d, "Pagar Satu", KSC, d["wid"])
    h = d["h"][d["lain"]]
    isi = {"warehouse_id": d["wid"], "rencana_id": r["id"]}
    for jalan, badan in ((f"{LG}/surat-jalan/{so['id']}/rancang", isi), (f"{LG}/surat-jalan/{so['id']}/terbit", isi),
                         (f"{LG}/perjalanan", {**armada(d, warehouse_id=d["wid"]), "muatan": [_muat(so, r)]})):
        x = await klien.post(jalan, headers=h, json=badan)
        assert x.status_code == 403 and "Gudang Kopo A" in x.text, (jalan, x.status_code, x.text)
    assert not await sj(db, so["id"]) and not await db.perjalanan_kirim.find_one({"muatan.order_id": so["id"]})
    # menyebut gudangnya sendiri untuk barang gudang lain: tidak ada tugas ambil di sana, jadi tidak ada yang keluar
    x = await klien.post(f"{LG}/surat-jalan/{so['id']}/terbit", headers=h, json={**isi, "warehouse_id": d["lain"]})
    assert x.status_code in (400, 409) and not await sj(db, so["id"]), x.text
    x = await klien.post(f"{LG}/surat-jalan/{so['id']}/terbit", headers=d["h"][d["wid"]], json=isi)
    assert x.status_code == 200 and len(await sj(db, so["id"])) == 1, x.text


async def test_stok_tidak_terkurung_di_gudang_khusus_pt_lain(klien, db, d):
    """Gudangnya baru dikhususkan untuk PT lain: barang yang sudah di dalamnya tetap bisa dikirim, juga dengan truk gudang PT lain."""
    so, r = await _siap(klien, db, d, "Khusus Satu", KSC, d["wid"])
    so2, r2 = await _siap(klien, db, d, "Khusus Dua", KANDA, d["lain"])
    await db.warehouses.update_one({"id": d["wid"]}, {"$set": {"sharing_mode": "dedicated", "entity_ids": [KANDA]}})
    await db.warehouses.update_one({"id": d["lain"]}, {"$set": {"sharing_mode": "dedicated", "entity_ids": [KSC]}})
    try:
        p = await pk.perjalanan(klien, d, armada(d, warehouse_id=d["wid"]), [_muat(so, r), _muat(so2, r2)])
        x = await klien.post(f"{LG}/surat-jalan/{so['id']}/rancang", headers=d["h"][d["wid"]], json={"warehouse_id": d["wid"], "rencana_id": r["id"]})
        assert x.status_code == 200, x.text
        for w, s in ((d["wid"], so), (d["lain"], so2)):
            x = await klien.post(f"{LG}/perjalanan/{p['id']}/surat-jalan", headers=d["h"][w])
            assert x.status_code == 200 and len(x.json()["terbit"]) == 1 and len(await sj(db, s["id"])) == 1, x.text
    finally:
        await db.warehouses.update_many({"id": {"$in": [d["wid"], d["lain"]]}}, {"$unset": {"sharing_mode": "", "entity_ids": ""}})


async def test_perjalanan_dibuka_gudang_yang_barangnya_ikut_dan_diubah_gudang_asalnya(klien, db, d):
    so, r = await _siap(klien, db, d, "Buka Satu", KSC, d["wid"])
    so2, r2 = await _siap(klien, db, d, "Buka Dua", KANDA, d["lain"])
    berdua = await pk.perjalanan(klien, d, armada(d, 1, warehouse_id=d["wid"]), [_muat(so, r), _muat(so2, r2)])
    h = d["h"][d["lain"]]
    assert (await klien.get(f"{LG}/perjalanan/{berdua['id']}", headers=h)).status_code == 200
    ubah = {**armada(d, 1, warehouse_id=d["lain"]), "versi": berdua["versi"], "muatan": [_muat(so, r), _muat(so2, r2)]}
    for cara, jalan, badan in (("put", "", ubah), ("post", "/batal", {"alasan": "Salah susun truk"})):
        x = await getattr(klien, cara)(f"{LG}/perjalanan/{berdua['id']}{jalan}", headers=h, json=badan)
        assert x.status_code == 403, x.text
    # gudang perjalanan ditetapkan saat dibuat: mengubah isinya tidak memindahkannya ke gudang lain
    r, r2 = [(await pk.rencana(klien, d, s["id"]))["rencana"][0] for s in (so, so2)]
    x = await klien.put(f"{LG}/perjalanan/{berdua['id']}", headers=d["h_log"], json={**ubah, "muatan": [_muat(so, r)]})
    assert x.status_code == 200 and x.json()["warehouse_id"] == d["wid"], x.text
    # barang gudang kedua sudah dikeluarkan: perjalanannya bukan urusannya lagi
    assert (await klien.get(f"{LG}/perjalanan/{berdua['id']}", headers=h)).status_code == 403
