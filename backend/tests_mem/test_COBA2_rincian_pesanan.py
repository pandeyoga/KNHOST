"""Rincian pesanan: tagihan dari termin tampil walau belum ada rencana, satu surat jalan dihitung satu, dan tugas yang barangnya pindah ke Transit
tidak disebut dibatalkan. FIXTURE, bukan alur."""
from __future__ import annotations

import uuid

import pytest

from core_utils import now_iso

pytestmark = pytest.mark.anyio
KSC = "ent_ksc"


@pytest.fixture(scope="module")
async def so(db, akun, sesi, aplikasi):
    t = uuid.uuid4().hex[:6].upper()
    oid = f"so_{t}"
    await db.sales_orders.insert_one({"id": oid, "number": f"KSC/SO-{t}", "entity_id": KSC, "customer_id": f"c_{t}", "customer_name": "Toko Uji", "status": "done",
                                      "payment_status": "unpaid", "grand_total": 900000, "items": [], "created_at": now_iso()})
    await db.payment_plans.insert_one({"id": f"pp_{t}", "number": f"JT-{t}", "doc_type": "sales_order", "doc_id": oid, "order_id": oid, "entity_id": KSC, "origin": "term",
                                       "status": "active", "created_at": now_iso(), "lines": [
                                           {"seq": 1, "line_id": f"ppl_{t}", "kind": "shipment", "label": f"Surat jalan SJ-{t}", "amount": 900000, "due_date": "2027-01-28",
                                            "billed_at": "2026-12-01", "source_type": "shipment", "source_id": f"SJ-{t}"}]})
    await db.shipments.insert_many([{"id": f"shp{i}_{t}", "shipment_no": f"SJ-{t}", "order_id": oid, "entity_id": KSC, "product_name": f"Kain {i}", "qty": 50 + i, "unit": "yard",
                                     "status": "delivered", "warehouse_name": "Transit", "created_at": now_iso()} for i in range(2)])
    await db.wms_tasks.insert_many([
        {"id": f"asal_{t}", "task_number": f"PICK-{t}-1", "flow_type": "outbound", "order_id": oid, "entity_id": KSC, "status": "cancelled", "dibawa_ke": "wh_transit", "created_at": now_iso()},
        {"id": f"batal_{t}", "task_number": f"PICK-{t}-2", "flow_type": "outbound", "order_id": oid, "entity_id": KSC, "status": "cancelled", "created_at": now_iso()}])
    from services import doc_refs_service as refs
    for jenis, i in (("picking_task", f"asal_{t}"), ("picking_task", f"batal_{t}"), ("shipment", f"shp0_{t}"), ("shipment", f"shp1_{t}")):
        await refs.link((jenis, i), ("sales_order", oid), "parent")
    return {"t": t, "id": oid, "h": {**await sesi(await akun("admin")), "X-Entity-Id": KSC}}


async def test_tagihan_dari_termin_ikut_dijawab(klien, so):
    r = await klien.get(f"/api/payment-plans/by-doc/sales_order/{so['id']}", headers=so["h"])
    assert r.status_code == 200, r.text
    d = r.json()
    assert d["plan"] is None
    assert [(x["label"], x["amount"], x["outstanding"], x["due_date"]) for x in d["tagihan"]] == [(f"Surat jalan SJ-{so['t']}", 900000, 900000, "2027-01-28")]


async def test_satu_surat_jalan_dihitung_satu(klien, so):
    r = await klien.get(f"/api/documents/relations/sales_order/{so['id']}", headers=so["h"])
    assert r.status_code == 200, r.text
    kirim, = [s for s in r.json()["stages"] if s["key"] == "shipment"]
    assert [(d["number"], d["title"], d["meta"]) for d in kirim["docs"]] == [(f"SJ-{so['t']}", "Kain 0 dan 1 barang lain · Transit", "50 yard, 51 yard")]


async def test_tugas_yang_pindah_ke_transit_bukan_dibatalkan(so):
    from services import doc_refs_service as refs
    rows = (await refs.refs_of("sales_order", so["id"]))["refs"]
    t = so["t"]
    label = {r["doc_id"]: r.get("status_label", "") for r in rows if r["doc_type"] == "picking_task"}
    assert label == {f"asal_{t}": "Dibawa ke Transit", f"batal_{t}": ""}
    assert [r["doc_number"] for r in rows if r["doc_type"] == "shipment"] == [f"SJ-{t}"]


async def test_nominal_jadwal_disamarkan_tanpa_menghapus_isiannya(klien, db, so, kepala_admin, akun, sesi):
    """Akun tanpa akses harga jual tetap tahu tagihannya ada dan kapan jatuh temponya; angkanya tertutup, juga di rencana buatan orang."""
    from nominal_registry import MASK
    from tests_mem.test_G3C_FX_M5_sapuan_semua_get import _peran_tanpa_harga
    u = await akun(await _peran_tanpa_harga(klien, kepala_admin, f"AS tanpa harga {so['t']}"), entitas=(KSC,))
    h = {**await sesi(u, entitas=KSC), "X-Entity-Id": KSC}
    await db.sales_orders.update_one({"id": so["id"]}, {"$set": {"sales_id": u["id"], "created_by_id": u["id"]}})

    async def buka():
        r = await klien.get(f"/api/payment-plans/by-doc/sales_order/{so['id']}", headers=h)
        assert r.status_code == 200, r.text
        return r.json()
    x, = (await buka())["tagihan"]
    assert (x["label"], x["due_date"], x["amount"], x["paid_amount"], x["outstanding"]) == (f"Surat jalan SJ-{so['t']}", "2027-01-28", MASK, MASK, MASK)
    rencana = f"pp_orang_{so['t']}"
    await db.payment_plans.update_one({"id": f"pp_{so['t']}"}, {"$set": {"status": "void"}})
    await db.payment_plans.insert_one({"id": rencana, "number": "RPB-1", "doc_type": "sales_order", "doc_id": so["id"], "entity_id": KSC, "origin": "manual", "status": "active", "mode": "milestone",
                                       "total_amount": 900000, "paid_total": 0, "created_at": now_iso(),
                                       "lines": [{"seq": 1, "label": "Lunas akhir bulan", "amount": 900000, "paid_amount": 0, "due_date": "2027-01-31", "status": "open"}]})
    d = await buka()
    assert "900000" not in str(d) and d["plan"]["total_amount"] == d["plan"]["lines"][0]["amount"] == d["next_due"]["amount"] == MASK
    assert d["plan"]["lines"][0]["due_date"] == "2027-01-31" and d["plan"]["lines"][0]["label"] == "Lunas akhir bulan"


def test_jumlah_barang_di_posisi_pesanan_tidak_ikut_tertutup():
    """`posisi` hanya memuat jumlah barang: penyamar harga tidak menutupnya di jalur mana pun yang membawanya."""
    from nominal_registry import FLAG
    from services import nominal
    from tests_mem.test_C6_posisi_kirim import _hitung, _sj, _so
    barang = {"product_id": "p", "product_name": "Katun", "quantity": 300, "base_quantity": 300, "unit": "yard", "base_unit": "yard"}
    x = {"posisi": _hitung(_so(items=[barang]), sj=[_sj("s1", [("r1", 50)])])}
    for jenis in ("dokumen_penjualan", "kartu_pesanan"):
        assert {k: v for k, v in nominal.samarkan(x, jenis, frozenset({"harga_jual", "piutang"})).items() if k != FLAG} == x, jenis
    assert nominal.samarkan_gudang(x, "/api/logistics/shipments/s1") == x
