"""P2-B butir 2 — pesanan dilepas ke gudang beserta SEMUA tugas ambilnya, atau belum sama sekali.

Dulu server yang mati di tengah konfirmasi meninggalkan pesanan 3 barang dengan 1 tugas. Tugas itu dikirim, pesanannya dianggap terkirim
penuh, lalu ditagih 300 m padahal yang keluar 100 m; sisa rollnya tertahan selamanya.

    python -m pytest "backend/tests_mem/test_GB_P2-B_ke_gudang.py" -n 0 -q
"""
from __future__ import annotations

import asyncio
import importlib
import uuid

import pytest

from core_utils import now_iso

_g7t = importlib.import_module("tests_mem.test_GB_G7T_titik_mati")
_ps = importlib.import_module("tests_mem.test_GB_G7-T2_pesanan_stok")
mesin = _g7t.mesin
pytestmark = pytest.mark.anyio
KSC = "ent_ksc"


async def _pesanan(db, *, status="approved", **lain):
    """Dua alokasi di dua gudang (50 + 50) dan satu baris contoh (2): tiga tugas ambil."""
    t = uuid.uuid4().hex[:8]
    pid, w1, w2, so = f"prd_{t}", f"wa_{t}", f"wb_{t}", f"so_{t}"
    await _ps._produk(db, pid)
    await _ps._gudang(db, w1, w2)
    ref = {"status": "committed", "reserved_ref": {"type": "sales_order", "id": so}}
    alok = [{"id": f"al{i}_{t}", "product_id": pid, "warehouse_id": w, "quantity": 50, "roll_ids": await _ps._rolls(db, pid, w, (50.0,), **ref, **{
        "id": f"r{i}_{t}", "roll_no": f"T{i}{t}".upper()})} for i, w in enumerate((w1, w2))]
    await db.sales_orders.insert_one({
        "id": so, "number": f"SO/{t}", "entity_id": KSC, "customer_id": "cus_x", "customer_name": "Toko", "status": status, "has_sample": True,
        "verification": {"status": "verified"}, "payment_term_code": "NET30", "grand_total": 5_000_000.0,
        "items": [{"product_id": pid, "quantity": 100, "unit": "yard", "base_quantity": 100, "base_unit": "yard", "price": 50_000.0},
                  {"product_id": pid, "quantity": 2, "unit": "yard", "base_quantity": 2, "base_unit": "yard", "is_sample": True,
                   "suggested_warehouse_id": w1}],
        "allocations": alok, "backorders": [], "created_at": now_iso(), **lain})
    return so


async def _lihat(db, so):
    d = await db.sales_orders.find_one({"id": so}, {"_id": 0})
    return ("saga_lock" in d, d["status"], (d.get("fulfillment") or {}).get("total_qty"), d.get("stage"),
            sorted([(x["quantity"], x.get("task_subtype") or "", x["status"], len(x.get("refs") or x.get("doc_refs") or []))
                    async for x in db.wms_tasks.find({"order_id": so})]),
            await db.payment_plans.count_documents({"doc_id": so}))


@pytest.mark.parametrize("jalur,langkah", [("sales-orders", "review-release"), ("sample-orders", "confirm")])
async def test_konfirmasi_mati_di_tengah(klien, kepala_admin, db, mesin, jalur, langkah):
    async def siapkan():
        return await _pesanan(db, **({"order_type": "sample", "sample_billing": "free"} if jalur == "sample-orders" else {}))
    await _g7t._tiap_titik(db, klien, kepala_admin, mesin, siapkan, lambda c: (f"/api/{jalur}/{c}/{langkah}", {}), lambda c: _lihat(db, c))


async def test_dua_orang_menekan_konfirmasi(klien, kepala_admin, db):
    so = await _pesanan(db)
    r = await asyncio.gather(*(klien.post(f"/api/sales-orders/{so}/review-release", headers=kepala_admin, json={}) for _ in range(3)))
    assert sorted(x.status_code for x in r) == [200, 409, 409], [x.text[:200] for x in r]
    assert (await _lihat(db, so))[:3] == (False, "confirmed", 102) and await db.wms_tasks.count_documents({"order_id": so}) == 3


async def _kurang(db, status, kirim=True):
    """Pesanan lama yang tugasnya hanya lahir satu (dari alokasi pertama)."""
    so = await _pesanan(db, status=status)
    d = await db.sales_orders.find_one({"id": so})
    a = d["allocations"][0]
    await db.wms_tasks.insert_one({"id": f"wms_{so}", "entity_id": KSC, "flow_type": "outbound", "order_id": so, "allocation_id": a["id"], "product_id": a["product_id"],
                                   "warehouse_id": a["warehouse_id"], "quantity": 50, "picked_qty": 50 * kirim, "shipped_qty": 50 * kirim, "status": "dispatched" if kirim else "created",
                                   "scan_log": [], "created_at": now_iso()})
    return so


async def test_tugas_kurang_tidak_pernah_terkirim_penuh(db):
    """50 dari 102 terkirim lewat satu-satunya tugas: "Dikirim sebagian", bukan "Dikirim" 50/50."""
    from services.fulfillment_status import recompute_so_status
    so = await _kurang(db, "confirmed")
    assert await recompute_so_status(so) == "partially_shipped"
    f = (await db.sales_orders.find_one({"id": so}))["fulfillment"]
    assert (f["total_qty"], f["shipped_qty"], f["remaining_qty"]) == (102, 50, 52)


@pytest.mark.parametrize("status", ["confirmed", "partially_shipped", "shipped"])
async def test_buat_tugas_melengkapi_pesanan_lama(db, status):
    from services.fulfillment_status import lahirkan_tugas
    so = await _kurang(db, status, kirim=status != "confirmed")
    r = await asyncio.gather(*(lahirkan_tugas(so, {"id": "u", "name": "Uji"}) for _ in range(2)))
    assert sorted(len(x) for x in r) == [0, 2]
    st, tugas = (await _lihat(db, so))[1], await db.wms_tasks.find({"order_id": so}).to_list(None)
    assert st == ("confirmed" if status == "confirmed" else "partially_shipped") and sorted(t["quantity"] for t in tugas) == [2, 50, 50]
    assert len({t["allocation_id"] for t in tugas}) == 3


async def test_pesanan_terkirim_penuh_tidak_dibuka_lagi(db):
    from services.fulfillment_status import kurang_tugas, lahirkan_tugas
    so = await _kurang(db, "shipped")
    await db.sales_orders.update_one({"id": so}, [{"$set": {"allocations": {"$slice": ["$allocations", 1]}, "items": {"$slice": ["$items", 1]}, "has_sample": False}}])
    assert not await kurang_tugas(await db.sales_orders.find_one({"id": so}))
    assert await lahirkan_tugas(so, {"id": "u", "name": "Uji"}) == []
    assert (await _lihat(db, so))[1] == "shipped" and await db.wms_tasks.count_documents({"order_id": so}) == 1


async def test_tugas_lama_tanpa_tanda_alokasi_dianggap_sudah_ada(db):
    """Data lama: tugasnya tidak menyebut alokasi mana. Yang tertutup menurut barang dan jumlahnya tidak dibuat lagi."""
    from services.fulfillment_status import belum_bertugas
    so = {"allocations": [{"id": "a", "product_id": "p", "quantity": 50}, {"id": "b", "product_id": "p", "quantity": 30},
                          {"id": "c", "product_id": "p", "quantity": 2, "source": "sample_cut"}, {"id": "d", "product_id": "q", "quantity": 7}]}
    t = {"product_id": "p", "status": "created"}
    assert [a["id"] for a in belum_bertugas(so, [{**t, "quantity": 80}])[0]] == ["d"]
    assert [a["id"] for a in belum_bertugas(so, [{**t, "quantity": 50}, {**t, "quantity": 7, "product_id": "q"}])[0]] == ["b"]
    assert [a["id"] for a in belum_bertugas(so, [{**t, "quantity": 0, "status": "cancelled", "allocation_id": "a"}, {**t, "quantity": 30, "allocation_id": "b"}])[0]] == ["d"]


async def test_lepas_otomatis_dari_dalam_kunci_sendiri(db):
    """Persetujuan terakhir dan pengisian stok memegang kunci pesanannya saat melepasnya ke gudang: kunci itu digantikan. Kunci
    proses lain tidak pernah ditimpa: pesanannya tetap Disetujui."""
    from services import atomic_claim as saga
    from services import pegangan
    from services import so_release_service as rel
    diminta = {"release": {"requested": True, "by": "Admin"}}
    so = await _pesanan(db, **diminta)
    await saga.claim("sales_orders", so, "so_approval_decide:x", actor="Manajer")
    assert await rel.auto_release(so, {"id": "u", "name": "Manajer"})
    d = await db.sales_orders.find_one({"id": so})
    assert d["status"] == "confirmed" and "saga_lock" not in d and d["release"]["released_at"] and d["release"]["released_by"]
    so = await _pesanan(db, **diminta)
    with pegangan.lingkup():
        await saga.claim("sales_orders", so, "order_cancel", actor="Orang lain", niat={"x": 1})
    assert await rel.auto_release(so, {"id": "u", "name": "Manajer"}) is None
    d = await db.sales_orders.find_one({"id": so})
    assert d["status"] == "approved" and d["saga_lock"]["action"] == "order_cancel"


async def test_stok_masuk_lalu_dilepas_mati_di_tengah(klien, kepala_admin, db, mesin):
    """Pesanan yang menunggu stok dan sudah diperiksa Admin Sales: barangnya tiba, terisi, lalu dilepas ke gudang."""
    from services import niat, pegangan
    from services.backorder_service import auto_fulfill_backorders

    async def siapkan():
        t = uuid.uuid4().hex[:8]
        pid, wid, so = f"prd_{t}", f"wa_{t}", f"so_{t}"
        await _ps._produk(db, pid)
        await _ps._gudang(db, wid)
        await _ps._rolls(db, pid, wid, (50.0, 50.0))
        await db.sales_orders.insert_one({
            "id": so, "number": f"SO/{t}", "entity_id": KSC, "customer_id": "cus_x", "customer_name": "Toko", "status": "waiting_stock",
            "verification": {"status": "verified"}, "payment_term_code": "NET30", "grand_total": 5_000_000.0, "has_backorder": True,
            "release": {"requested": True, "by": "Admin"}, "pending_approvals": [{"id": f"ap_{t}", "type": "nilai", "status": "approved"}],
            "items": [{"product_id": pid, "quantity": 100, "unit": "yard", "base_quantity": 100, "base_unit": "yard", "price": 50_000.0}],
            "allocations": [], "backorders": [{"id": f"bo_{t}", "product_id": pid, "requested_qty": 100, "reserved_qty": 0, "backorder_qty": 100,
                                               "status": "open", "created_at": now_iso()}], "created_at": now_iso()})
        return {"so": so, "pid": pid}

    async def lihat(c):
        d = await db.sales_orders.find_one({"id": c["so"]}, {"_id": 0})
        return ("saga_lock" in d, d["status"], round(sum(a["quantity"] for a in d["allocations"]), 2), (d.get("fulfillment") or {}).get("total_qty"),
                round(sum([t["quantity"] async for t in db.wms_tasks.find({"order_id": c["so"]})]), 2),
                await db.audit_logs.count_documents({"entity_id": c["so"], "action": "backorder_auto_fulfilled"}))

    async def isi(c, k=0):
        mesin.update(aktif=True, n=0, k=k)
        try:
            with pegangan.lingkup():   # satu proses sendiri, seperti satu permintaan
                await auto_fulfill_backorders(c["pid"], KSC)
        except BaseException:  # noqa: BLE001 — proses mati
            pass
        finally:
            mesin.update(aktif=False)
    c = await siapkan()
    await isi(c)
    utuh, banyak, rusak = await lihat(c), mesin["n"], []
    assert utuh == (False, "confirmed", 100, 100, 100, 1), utuh
    for k in range(1, banyak + 1):
        c = await siapkan()
        beku = await _g7t.sampai_titik(mesin, isi(c, k))
        await _g7t._tuakan(db)
        await niat.sapu()
        if beku:
            await _g7t.bangunkan(mesin, beku)
        await auto_fulfill_backorders(c["pid"], KSC)
        if await lihat(c) != utuh:
            rusak.append((k, await lihat(c)))
    assert not rusak, f"{len(rusak)}/{banyak} utuh={utuh}\n" + "\n".join(map(str, rusak))
