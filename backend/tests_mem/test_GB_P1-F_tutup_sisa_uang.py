"""P1-F — uang muka yang berlebih sesudah sisa pesanan ditutup atau satu barang pesanan khusus dibatalkan menjadi titipan pelanggan:
nominalnya tertulis bersama perubahan statusnya, uang lama yang belum bertanda ikut pindah, dan pemindahan yang gagal diteruskan
penyapu atau tombol Lanjutkan di Posting Gagal. Mati di tiap titik: `test_GB_G7-T2_tutup_sisa` dan `test_GB_G6-B_titik_mati`."""
from __future__ import annotations

import importlib

import pytest

from test_BTP4_tutup_sisa import _bayar, _kirim_sebagian, _so, _titipan, _tutup, siap  # noqa: F401  — fixture

_g1h = importlib.import_module("tests_mem.test_GB_G1H_tutup_sisa")
_g7t = importlib.import_module("tests_mem.test_GB_G7T_titik_mati")
pytestmark = pytest.mark.anyio
LUNAS, SISA = 11_100_000, 6_660_000      # 100 m; yang tidak jadi dikirim 60 m


async def _setujui(klien, siap, k):  # noqa: F811
    r = await _tutup(klien, siap["hs"], k["so"])
    assert r.status_code == 202, r.text     # ada kelebihan uang → menunggu persetujuan
    return await klien.post(f"/api/sales-orders/{k['so']['id']}/cancel-request/decision", headers=siap["hf"], json={"decision": "approve", "note": "ok"})


async def test_uang_lama_yang_belum_bertanda_ikut_jadi_titipan(klien, db, siap, monkeypatch):  # noqa: F811
    """Titipan bank yang ditempelkan sebelum ada tanda uang muka (Cr 1-1200) terhitung sejak penilaian, jadi tetap perlu persetujuan."""
    from services import gl_service as gl
    k = await _kirim_sebagian(klien, db, siap, monkeypatch)
    oid = k["so"]["id"]
    await gl.post_bank_holding_allocation(source_id=f"bsl_{oid}:al", entity_id="ent_ksc", amount=LUNAS, label="lama")
    await db.sales_orders.update_one({"id": oid}, {"$set": {"paid_total": LUNAS, "payment_status": "paid", "payments": [{
        "id": f"pay_{oid}", "kind": "titipan_bank", "amount": LUNAS, "receipt_id": f"bsl_{oid}", "alloc_id": "al", "method": "bank_holding"}]}})
    r = await klien.get(f"/api/sales-orders/{oid}/cancel-check", headers=siap["hs"], params={"action": "close_remaining"})
    assert "excess" in r.json()["basis"], r.text
    r = await _setujui(klien, siap, k)
    assert r.status_code == 200 and r.json()["result"]["advance_to_deposit"] == SISA, r.text
    o = await _so(db, k["so"])
    assert await _titipan(db, k["cus"]) == SISA and o["paid_total"] == o["grand_total"] == LUNAS - SISA
    assert o["closed_short"]["excess_to_deposit"] == SISA and await gl.order_advance_unrecognized(o) == 0


async def test_nominalnya_tertulis_bersama_statusnya(klien, db, siap, monkeypatch):  # noqa: F811
    from services import sales_order_helpers as soh
    k = await _kirim_sebagian(klien, db, siap, monkeypatch, termin="CBD", bayar_awal=LUNAS)
    asli, sesudah = soh.so_transition, {}

    async def _catat(oid, *a, **kw):
        out = await asli(oid, *a, **kw)
        sesudah.update(await db.sales_orders.find_one({"id": oid}, {"_id": 0}))
        return out
    monkeypatch.setattr(soh, "so_transition", _catat)
    assert (await _setujui(klien, siap, k)).status_code == 200
    tanda = sesudah["advance_to_deposit"]
    assert sesudah["status"] == "shipped" and (tanda["amount"], tanda["deposit_done"]) == (SISA, False)
    assert await _titipan(db, k["cus"]) == SISA


@pytest.mark.parametrize("lewat", ["penyapu", "tombol"])
@pytest.mark.parametrize("putus", ["withdraw", "titipan"])
async def test_pemindahan_yang_gagal_diteruskan(klien, db, siap, monkeypatch, putus, lewat):  # noqa: F811
    """Sambungan putus saat uangnya dipindah: pesanannya tetap tertutup, uangnya tampil di Posting Gagal lalu dituntaskan sekali."""
    from services import ar_allocation_service as aas
    from services import ar_receipt_service as ars
    from services import niat
    k = await _kirim_sebagian(klien, db, siap, monkeypatch, termin="CBD", bayar_awal=LUNAS)
    oid = k["so"]["id"]

    async def _putus(*_a, **_k):
        raise RuntimeError("sambungan putus")
    with monkeypatch.context() as m:
        m.setattr(*((aas, "withdraw") if putus == "withdraw" else (ars, "_adjust_deposit")), _putus)
        r = await _setujui(klien, siap, k)
    assert r.status_code == 200 and r.json()["result"]["advance_to_deposit_error"], r.text
    assert (await _so(db, k["so"]))["status"] == "shipped" and await _titipan(db, k["cus"]) == 0
    await _g7t._tuakan(db)
    await db.sales_orders.update_one({"id": oid}, {"$set": {f: niat.batas_basi(20) for f in ("created_at", "updated_at")}})
    r = await klien.get("/api/finance/posting-failures", headers=siap["h"])
    [baris] = [b for b in r.json()["items"] if b["id"] == oid]
    assert (baris["amount"], baris["terhenti"]) == (SISA, True), baris
    for _ in "12":
        if lewat == "penyapu":
            await niat.sapu()
        else:
            await klien.post(f"/api/finance/posting-failures/{baris['kind']}/{oid}/retry", headers=siap["h"])
        o = await _so(db, k["so"])
        assert await _titipan(db, k["cus"]) == SISA and o["advance_to_deposit"]["deposit_done"] and o["paid_total"] == o["grand_total"]
        assert len([p for p in o["payments"] if p.get("moved_to_deposit")]) == 1
    r = await klien.get("/api/finance/posting-failures", headers=siap["h"])
    assert not [b for b in r.json()["items"] if b["id"] == oid]


# ── Batal satu barang pesanan khusus ────────────────────────────────────────────────────────────────────────────────
@pytest.mark.parametrize("putus", [False, True], ids=["utuh", "titipannya putus dulu"])
async def test_batal_barang_pesanan_khusus_kelebihannya_jadi_titipan(klien, db, siap, monkeypatch, putus):  # noqa: F811
    """A 109,36 m (40 terkirim) + B 54,68 m, lunas. B dibatalkan: uangnya jadi titipan sekali, piutang dan nota tidak berubah arah."""
    from services import ar_receipt_service as ars
    od, k, _a, b, _roll, _tugas = await _g1h._dua(klien, db, siap, monkeypatch)
    so = await _so(db, k["so"])
    await _bayar(klien, siap, so, so["grand_total"])
    if putus:
        async def _putus(*_a, **_k):
            raise RuntimeError("sambungan putus")
        with monkeypatch.context() as m:
            m.setattr(ars, "_adjust_deposit", _putus)
            assert (await _g1h._batal(klien, siap["h"], od, b)).status_code == 500
        assert await _titipan(db, k["cus"]) == 0 and (await _so(db, so))["saga_lock"]["failed_at"]
        r = await klien.post(f"/api/saga-locks/sales_orders/{so['id']}/resume", headers=siap["h"], json={})
        assert r.status_code == 200, r.text
    r = await _g1h._batal(klien, siap["h"], od, b)
    assert r.status_code == 200 or putus, r.text
    o = await _so(db, so)
    lebih = round(so["grand_total"] - o["grand_total"], 2)
    assert lebih > 6_000_000 and "saga_lock" not in o
    assert await _titipan(db, k["cus"]) == lebih and o["paid_total"] == o["grand_total"], (await _titipan(db, k["cus"]), lebih)
    [nota] = await db.credit_notes.find({"order_id": so["id"]}, {"_id": 0}).to_list(None)
    assert nota["status"] == "pending_finance" and nota["gross_amount"] == lebih
