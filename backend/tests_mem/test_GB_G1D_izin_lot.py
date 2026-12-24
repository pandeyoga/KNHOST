"""G1-D (gelombang besar, tinjauan) — siapa yang mencatat persetujuan toko, lot apa yang boleh disetujui, dan aturan lot
pada Barang Keluar Manual.

  · Persetujuan toko dicatat oleh yang boleh mengubah pesanan (`order.update`). Yang tidak boleh tidak ditawari pilihan
    itu; kalimatnya "minta sales mencatat persetujuan toko".
  · Nomor lot yang disetujui harus lot nyata milik barang itu.
  · Barang Keluar Manual ke pelanggan: satu dokumen = satu kiriman. Toko wajib satu lot → satu barang satu lot; toko
    "utamakan satu lot" → peringatan; toko boleh campur → tidak ada apa-apa.

    python -m pytest backend/tests_mem/test_GB_G1D_izin_lot.py -n 0 -q
"""
from __future__ import annotations

from typing import Any, Dict

import pytest

import test_ADP2_barang_keluar_manual as bkl
from pembantu_plg import pelanggan
from test_ADP2_barang_keluar_manual import mode_aktif  # noqa: F401 — fixture mode adaptasi PT ent_kanda
from test_GB_G1D_lot import SETUJU, _kain, _masuk, _pegang, _pesan, _so, _toko

pytestmark = pytest.mark.anyio
MINTA = "minta sales mencatat persetujuan toko"


@pytest.fixture
async def h(sesi):
    return await sesi("admin@kainnusantara.id")


@pytest.fixture(scope="module")
async def tanpa_ubah(akun, sesi, peran_tanpa_acuan):
    """Boleh melihat pesanan, membuat pesanan, dan mengganti roll — tetapi tidak boleh mengubah pesanan."""
    peran = await peran_tanpa_acuan({"order": ["view", "create"], "inventory": ["view", "pegging"], "customer": ["view"],
                                     "product": ["view"]})
    return await sesi(await akun(peran))


# ── lot nyata ───────────────────────────────────────────────────────────────────────────────────────────────────────
async def test_lot_yang_disetujui_harus_lot_nyata_barang_itu(klien, db, h):
    pid = await _kain(db, A=50, B=40)
    await _kain(db, LAIN=10)
    so = await _so(db, await _pesan(klien, h, await _toko(db), pid, 50))
    url = f"/api/sales-orders/{so['id']}/lot-approval"
    for lots in (["KARANGAN"], ["B", "KARANGAN"], ["LAIN"]):
        r = await klien.post(url, headers=h, json={"product_id": pid, "lots": lots, **SETUJU})
        assert r.status_code == 400 and lots[-1] in r.json()["detail"] and "tidak ada pada barang ini" in r.json()["detail"], r.text
    assert not (await db.sales_orders.find_one({"id": so["id"]})).get("lot_approvals")
    assert not (await db.sales_orders.find_one({"id": so["id"]})).get("saga_lock")
    r = await klien.post(url, headers=h, json={"product_id": pid, "lots": ["B"], **SETUJU})
    assert r.status_code == 200 and r.json()["approved_lots"] == ["B"], r.text


# ── siapa yang boleh mencatat ───────────────────────────────────────────────────────────────────────────────────────
async def test_ganti_roll_tanpa_izin_ubah_pesanan_hanya_diberi_tahu(klien, db, h, tanpa_ubah):
    pid = await _kain(db, A=50)
    so = await _so(db, await _pesan(klien, h, await _toko(db), pid, 50))
    (a,) = [r async for r in db.inventory_rolls.find({"product_id": pid})]
    b = await _masuk(db, pid, "B", 50)
    url, isi = f"/api/sales-orders/{so['id']}/items/{pid}/reallocate", {"roll_lines": [{"roll_id": a["id"], "take_qty": 20},
                                                                                     {"roll_id": b["id"], "take_qty": 30}]}
    d = (await klien.post(url, headers=tanpa_ubah, json=isi)).json()["detail"]
    assert d["code"] == "LOT_NEEDS_APPROVAL" and d["options"] == [] and MINTA in d["message"], d
    d = (await klien.post(url, headers=h, json=isi)).json()["detail"]
    assert [o["key"] for o in d["options"]] == ["approved_mix"] and MINTA not in d["message"], d
    r = await klien.post(f"/api/sales-orders/{so['id']}/lot-approval", headers=tanpa_ubah, json={"product_id": pid, **SETUJU})
    assert r.status_code == 403
    assert await _pegang(db, so["id"]) == {"A": 50}


async def test_pesanan_baru_tanpa_izin_ubah_pesanan(klien, db, h, tanpa_ubah):
    pid, cus = await _kain(db, A=60, B=40), await _toko(db)
    baris = {"customer_id": cus["id"], "items": [{"product_id": pid, "quantity": 100, "unit": "yard"}]}
    lihat = lambda hh: klien.post("/api/sales-orders/preview-lots", headers=hh, json=baris)  # noqa: E731
    r = await lihat(tanpa_ubah)
    assert r.status_code == 200 and [o["key"] for o in r.json()["lot_options"]] == ["split", "wait"], r.text
    assert MINTA in r.json()["lot_note"].lower()
    r = (await lihat(h)).json()
    assert [o["key"] for o in r["lot_options"]] == ["split", "approved_mix", "wait"] and r["lot_note"] == ""
    d = (await _pesan(klien, tanpa_ubah, cus, pid, 100, allow_backorder=True)).json()["detail"]
    assert d["code"] == "SINGLE_LOT_NOT_ENOUGH" and [o["key"] for o in d["options"]] == ["split", "wait"], d
    assert MINTA in d["message"]
    r = await _pesan(klien, tanpa_ubah, cus, pid, 100, lot_choice="approved_mix", lot_approval=SETUJU)
    assert r.status_code == 403 and MINTA in str(r.json()["detail"]).lower(), r.text
    assert await db.sales_orders.count_documents({"customer_id": cus["id"]}) == 0


# ── Barang Keluar Manual ────────────────────────────────────────────────────────────────────────────────────────────
@pytest.fixture(scope="module")
async def hk(sesi):
    return await sesi("admin@kainnusantara.id", entitas=bkl.PT)


async def _keluar(klien, db, hk, aturan: str, **ubah_kedua: Any) -> Dict[str, Any]:
    wh = await bkl._gudang(db)
    pid = await bkl._produk(db)
    cus = await pelanggan(db, nama="Toko Keluar Manual", ent=bkl.PT)
    await db.customers.update_one({"id": cus["id"]}, {"$set": {"lot_policy": aturan}})
    a = await bkl._roll(db, wh, pid, 50.0)
    b = await bkl._roll(db, wh, ubah_kedua.pop("pid", "") or pid, 40.0, **ubah_kedua)
    d = await bkl._draf(klien, hk, bkl._isi(wh, a["id"], b["id"], customer_id=cus["id"]))
    return {"d": d, "rolls": [a["id"], b["id"]], "post": await bkl._post(klien, hk, d), "url": f"{bkl.URL}/{d['id']}"}


async def test_barang_keluar_manual_toko_wajib_satu_lot(klien, db, hk, mode_aktif):  # noqa: F811
    x = await _keluar(klien, db, hk, "strict_single", lot="LOT 10", dye_lot="")
    assert "wajib satu lot" in x["d"]["peringatan_lot"] and "LOT 10" in x["d"]["peringatan_lot"], x["d"]
    assert x["post"].status_code == 409 and x["post"].json()["detail"]["code"] == "LOT_CAMPUR", x["post"].text
    assert "dokumen terpisah" in x["post"].json()["detail"]["message"]
    assert (await db.manual_issues.find_one({"id": x["d"]["id"]}))["status"] == "draft"
    assert await db.inventory_rolls.count_documents({"id": {"$in": x["rolls"]}, "status": "available"}) == 2


async def test_barang_keluar_manual_satu_lot_atau_beda_barang_lolos(klien, db, hk, mode_aktif):  # noqa: F811
    x = await _keluar(klien, db, hk, "strict_single")
    assert x["post"].status_code == 200 and x["d"]["peringatan_lot"] == "", x["post"].text
    x = await _keluar(klien, db, hk, "strict_single", pid=await bkl._produk(db), lot="LOT 10")     # aturan lot = per barang
    assert x["post"].status_code == 200, x["post"].text


async def test_barang_keluar_manual_utamakan_satu_dan_boleh_campur(klien, db, hk, mode_aktif):  # noqa: F811
    x = await _keluar(klien, db, hk, "prefer_single", lot="LOT 10", dye_lot="")
    assert "mengutamakan satu lot" in x["d"]["peringatan_lot"] and x["post"].status_code == 200, x["post"].text
    x = await _keluar(klien, db, hk, "allow_mixed", lot="LOT 10", dye_lot="")
    assert x["d"]["peringatan_lot"] == "" and x["post"].status_code == 200, x["post"].text
