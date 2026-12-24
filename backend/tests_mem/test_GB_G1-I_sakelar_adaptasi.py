"""G1-I putaran 4 butir 2 — mode adaptasi tidak bisa dinyalakan lagi sesudah saldo awal persediaan dicatat.

Dulu sesudah saldo awal dan satu opname berjurnal, mode bisa dinyalakan lagi: opname berikutnya tanpa jurnal, dan
selisih stok dengan buku besar menetap karena saldo awal hanya boleh dicatat sekali. Sekarang ditahan di sakelarnya.

* U1  ditolak dengan alasan dan jalan yang benar, lewat layar maupun layanan; mematikan tetap boleh.
* U2  beberapa PT sekaligus: semua PT yang menahan disebut dan tidak ada satu pun yang tersimpan.
* U3  belum bersaldo awal, saldo awalnya dibatalkan, atau modenya memang masih menyala: tidak ditahan.
* U4  menyalakan tidak bisa dijadwalkan (saldo awal bisa dicatat sebelum tanggalnya tiba).
* U5  kartu pengaturan menyebutkan akibatnya sebelum disimpan.
"""
from __future__ import annotations

import itertools
from datetime import datetime, timedelta, timezone
from typing import Any, Dict

import pytest

from pembantu import pt_uji
from pembantu_bsk import gudang, roll, uid

pytestmark = pytest.mark.anyio
KUNCI = "inventory.mode_adaptasi"
_no = itertools.count(1)


async def _pt(db, *, saldo_awal: bool = True) -> str:
    from services import gl_service as gl
    from services.entity_lifecycle_service import invalidate_status_cache
    e = await pt_uji(f"G1IS{next(_no)}")
    invalidate_status_cache()
    await roll(db, e, length=50)
    if saldo_awal:
        await gl.post_inventory_opening_balance("uji", reason="mulai keuangan", entity_ids=[e])
    return e


async def _nama(db, e: str) -> str:
    return (await db.business_entities.find_one({"id": e}))["legal_name"]


def _butir(e: str, nilai: bool, **lain: Any) -> Dict[str, Any]:
    return {"key": KUNCI, "value": nilai, "scope_type": "entity", "scope_id": e, "reason": "uji sakelar", **lain}


async def _simpan(klien, kepala, *butir: Dict[str, Any]):
    return await klien.put("/api/config/values", headers=kepala, json={"items": list(butir)})


async def _nyala(e: str) -> bool:
    from services.adaptasi_service import mode_aktif
    return await mode_aktif(e)


async def test_G1I_P4_2_U1_ditahan_sesudah_saldo_awal(klien, db, kepala_admin):
    from services import config_resolver as cr, gl_service as gl, stock_count_service as sc
    e = await _pt(db)
    r = await db.inventory_rolls.find_one({"owner_entity_id": e}, {"_id": 0})

    async def opname() -> None:
        await sc.apply_line({"id": uid("cc"), "name": "Opname", "warehouse_id": await gudang(db, e)},
                            {"id": "l1", "product_id": r["product_id"], "owner_entity_id": e, "sku": "x", "bin_id": ""},
                            -1, "uji")
    await opname()
    j = await _simpan(klien, kepala_admin, _butir(e, True))
    assert j.status_code == 400, j.text
    assert j.json()["detail"] == (
        f"Mode adaptasi tidak bisa dinyalakan lagi untuk {await _nama(db, e)}: saldo awal persediaannya sudah dicatat, "
        "jadi penyesuaian stok tanpa jurnal membuat nilai stok berbeda dari buku besar. Betulkan stoknya lewat Stock "
        "Opname biasa; selisihnya langsung masuk buku.")
    with pytest.raises(cr.ConfigWriteError):      # pintu lain (skrip, salin pengaturan) memakai fungsi yang sama
        await cr.set_value(KUNCI, True, scope_type="entity", scope_id=e, reason="uji", actor="uji")
    assert not await _nyala(e) and await db.config_values.count_documents({"key": KUNCI, "scope_id": e}) == 0
    await opname()
    assert (await gl.inventory_reconciliation([e]))["rows"][0]["difference"] == 0
    assert (await _simpan(klien, kepala_admin, _butir(e, False))).status_code == 200


async def test_G1I_P4_2_U2_beberapa_pt_semua_penahan_disebut(klien, db, kepala_admin):
    a, bebas, c = await _pt(db), await _pt(db, saldo_awal=False), await _pt(db)
    j = await _simpan(klien, kepala_admin, _butir(bebas, True), _butir(a, True), _butir(c, True))
    assert j.status_code == 400, j.text
    teks = j.json()["detail"]
    assert f"{await _nama(db, a)} dan {await _nama(db, c)}" in teks and await _nama(db, bebas) not in teks
    assert await db.config_values.count_documents({"key": KUNCI, "scope_id": {"$in": [a, bebas, c]}}) == 0
    semua = await _simpan(klien, kepala_admin, {"key": KUNCI, "value": True, "scope_type": "global", "scope_id": "",
                                                "reason": "uji semua PT"})
    assert semua.status_code == 400
    assert all(n in semua.json()["detail"] for n in [await _nama(db, a), await _nama(db, c)]), semua.text


async def test_G1I_P4_2_U3_yang_tidak_ditahan(klien, db, kepala_admin):
    baru = await _pt(db, saldo_awal=False)
    assert (await _simpan(klien, kepala_admin, _butir(baru, True))).status_code == 200 and await _nyala(baru)
    # saldo awal dicatat selagi mode masih menyala: menyimpan nilai yang sama tidak mengubah apa pun, jadi tidak ditolak
    from services import gl_service as gl
    await gl.post_inventory_opening_balance("uji", reason="mulai keuangan", entity_ids=[baru])
    assert (await _simpan(klien, kepala_admin, _butir(baru, True))).status_code == 200
    assert (await _simpan(klien, kepala_admin, _butir(baru, False))).status_code == 200
    assert (await _simpan(klien, kepala_admin, _butir(baru, True))).status_code == 400
    await db.journal_entries.update_many({"entity_id": baru, "source_type": "inventory_opening"},
                                         {"$set": {"reversed": True}})
    assert (await _simpan(klien, kepala_admin, _butir(baru, True))).status_code == 200 and await _nyala(baru)


async def test_G1I_P4_2_U4_menyalakan_tidak_bisa_dijadwalkan(klien, db, kepala_admin):
    e = await _pt(db, saldo_awal=False)
    besok = (datetime.now(timezone.utc) + timedelta(days=1)).isoformat()
    j = await _simpan(klien, kepala_admin, _butir(e, True, effective_from=besok))
    assert j.status_code == 400 and "tidak bisa dijadwalkan" in j.json()["detail"], j.text
    assert await db.config_values.count_documents({"key": KUNCI, "scope_id": e}) == 0
    assert (await _simpan(klien, kepala_admin, _butir(e, True))).status_code == 200
    assert (await _simpan(klien, kepala_admin, _butir(e, False, effective_from=besok))).status_code == 200


async def test_G1I_P4_2_U5_kartu_menyebut_akibatnya(klien, db, sesi):
    e = await _pt(db, saldo_awal=False)
    h, n = await sesi("admin@kainnusantara.id", entitas=e), await _nama(db, e)

    async def kartu() -> Dict[str, Any]:
        r = await klien.get("/api/config/effective", params={"group": "stok", "entity_id": e}, headers=h)
        assert r.status_code == 200, r.text
        return next(i for i in r.json()["items"] if i["key"] == KUNCI)
    assert (await _simpan(klien, h, _butir(e, True))).status_code == 200
    from services import gl_service as gl
    await gl.post_inventory_opening_balance("uji", reason="mulai keuangan", entity_ids=[e])
    b = await kartu()
    assert b["catatan"] == (f"Saldo awal persediaan {n} sudah dicatat, tetapi mode ini masih menyala: penyesuaian stok "
                            "berikutnya tidak masuk buku. Matikan bila keuangannya sudah berjalan.")
    assert b["peringatan_ubah"] == {"nilai": False, "teks": (
        f"Sesudah dimatikan, mode ini tidak bisa dinyalakan lagi untuk {n} karena saldo awal persediaannya sudah "
        "dicatat. Selesaikan dulu barang masuk dan keluar manual yang masih diposting.")}
    assert (await _simpan(klien, h, _butir(e, False))).status_code == 200
    b = await kartu()
    assert not b.get("catatan") and b["peringatan_ubah"]["nilai"] is True
    assert (await _simpan(klien, h, _butir(e, True))).json()["detail"] == b["peringatan_ubah"]["teks"]
