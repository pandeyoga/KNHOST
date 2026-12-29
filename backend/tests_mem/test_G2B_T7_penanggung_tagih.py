"""G2-B T7 (10-DP-02, DP-03; keputusan pemilik M2, O1-6) — satu aturan penanggung jawab tagih untuk daftar tagih,
buka pesanan & Lapor Bayar, dan notifikasi bayar.

Fixture (pola `test_MEJA_gate_cakupan_tagih.py`, alur jadwal tagihan + surat jalan + jurnal pendapatan): pelanggan X
dulu milik Ani, kini milik Budi. SO-1 dibuat Ani dengan tim Ani (PIC 70 %) + Cici (co 30 %); SO-2 dibuat Budi. Keduanya
terkirim dan lewat jatuh tempo.

  U1 Ani aktif → daftar tagih Ani = {SO-1}; Budi = {SO-2} (dulu Budi memuat SO-1 juga); Cici = {SO-1} bertanda
     co-sales (dulu tidak melihat).
  U2 Ani nonaktif → Budi = {SO-1, SO-2}, SO-1 penanggung jawab Budi; Budi boleh membuka SO-1 dan daftar Lapor Bayarnya
     (dulu 403).
  U3 notifikasi bayar SO-1: Ani aktif → Ani + Cici; Ani nonaktif → Budi + Cici.
"""
from __future__ import annotations

import uuid

import pytest

pytestmark = pytest.mark.anyio

KSC = "ent_ksc"


def _id(awal: str) -> str:
    return f"{awal}_g2bt7_{uuid.uuid4().hex[:8]}"


def _jam(tanggal: str) -> str:
    return f"{tanggal}T03:00:00+00:00"


async def _pesanan(db, cid: str, sales: dict, team: list) -> dict:
    from services import billing_schedule_service as bss
    from services import gl_service as gl
    so = {"id": _id("so"), "number": f"SO-G2BT7-{uuid.uuid4().hex[:12]}", "entity_id": KSC, "customer_id": cid,
          "customer_name": "Toko X", "status": "shipped", "grand_total": 1_000_000.0, "total_amount": 1_000_000.0,
          "ppn_amount": 0.0, "payments": [], "paid_total": 0.0, "payment_status": "unpaid",
          "payment_term_code": "NET30", "payment_term_days": 30, "items": [], "sales_id": sales["id"],
          "sales_name": sales["name"], "sales_team": team, "created_at": _jam("2026-08-25"),
          "confirmed_at": _jam("2026-08-25")}
    await db.sales_orders.insert_one(dict(so))
    await bss.on_order_confirmed(so["id"])
    shid, nomor = _id("shp"), f"SJ-{so['number'][-5:]}"
    await db.shipments.insert_one({"id": shid, "shipment_no": nomor, "order_id": so["id"], "entity_id": KSC,
                                   "status": "dispatched", "created_at": _jam("2026-09-01")})
    await gl._insert_entry(lines=[{"account_code": "1-1200", "debit": 1_000_000.0, "credit": 0.0},
                                  {"account_code": "4-1000", "debit": 0.0, "credit": 1_000_000.0}],
                           description=f"Pengakuan penjualan {so['number']} · {nomor}", date=_jam("2026-09-01"),
                           source_type="shipment_revenue", source_id=shid, entity_id=KSC, created_by="system",
                           source_label=nomor, ref={"order_id": so["id"], "order_number": so["number"]})
    await bss.on_shipment_posted(so["id"], nomor)
    return so


@pytest.fixture(scope="module")
async def d(db, akun):
    ani, budi, cici = [await akun("sales", entitas=(KSC,)) for _ in range(3)]
    cid = _id("cus")
    await db.customers.insert_one({"id": cid, "name": "Toko X", "entity_id": KSC, "status": "active",
                                   "payment_profile": {}, "deposit_balance": 0.0, "assigned_sales_id": budi["id"],
                                   "sales_team": [{"sales_id": budi["id"], "role": "pic", "split_pct": 100.0}]})
    so1 = await _pesanan(db, cid, ani, [{"sales_id": ani["id"], "role": "pic", "split_pct": 70.0},
                                        {"sales_id": cici["id"], "role": "co", "split_pct": 30.0}])
    so2 = await _pesanan(db, cid, budi, [{"sales_id": budi["id"], "role": "pic", "split_pct": 100.0}])
    return {"ani": ani, "budi": budi, "cici": cici, "so1": so1["id"], "so2": so2["id"]}


def _peta(rows) -> dict:
    return {r["order_id"]: r for r in rows}


async def test_G2B_T7_U1_pemilik_aktif_menagih_cosales_melihat(d):
    from services.customer_service import collection_worklist
    ani = _peta(await collection_worklist(d["ani"], entity_ids=[KSC]))
    budi = _peta(await collection_worklist(d["budi"], entity_ids=[KSC]))
    cici = _peta(await collection_worklist(d["cici"], entity_ids=[KSC]))
    assert (set(ani), set(budi), set(cici)) == ({d["so1"]}, {d["so2"]}, {d["so1"]})
    assert ani[d["so1"]]["peran_tagih"] == "penanggung_jawab" and cici[d["so1"]]["peran_tagih"] == "co_sales"
    assert cici[d["so1"]]["penanggung_jawab_id"] == d["ani"]["id"]


async def test_G2B_T7_U3a_notifikasi_ke_penanggung_jawab_dan_cosales(d, db):
    from services.penanggung_tagih import penerima_kabar
    so1 = await db.sales_orders.find_one({"id": d["so1"]}, {"_id": 0})
    assert await penerima_kabar(so1) == [d["ani"]["id"], d["cici"]["id"]]


async def test_G2B_T7_U2_pemilik_nonaktif_pindah_ke_sales_pelanggan(klien, sesi, db, d):
    from services.customer_service import collection_worklist
    await db.users.update_one({"id": d["ani"]["id"]}, {"$set": {"status": "inactive"}})
    h = await sesi(d["budi"], entitas=KSC)
    r = await klien.get(f"/api/sales-orders/{d['so1']}", headers=h)
    assert r.status_code == 200, r.text
    r = await klien.get(f"/api/sales-orders/{d['so1']}/payment-reports", headers=h)
    assert r.status_code == 200, r.text
    budi = _peta(await collection_worklist(d["budi"], entity_ids=[KSC]))
    assert set(budi) == {d["so1"], d["so2"]}
    assert budi[d["so1"]]["penanggung_jawab_id"] == d["budi"]["id"]
    assert budi[d["so1"]]["peran_tagih"] == "penanggung_jawab"


async def test_G2B_T7_U3b_notifikasi_sesudah_pemilik_nonaktif(db, d):
    from services import notification_service as ns
    from services.penanggung_tagih import penerima_kabar
    so1 = await db.sales_orders.find_one({"id": d["so1"]}, {"_id": 0})
    assert await penerima_kabar(so1) == [d["budi"]["id"], d["cici"]["id"]]
    notes = await ns.notify_bayar_masuk_mutasi(so1, amount=500_000, receipt_number="KW-T7", keadaan="admin",
                                               line_id="bl_g2bt7")
    assert {n.get("recipient_user") for n in notes} == {d["budi"]["id"], d["cici"]["id"]}


async def test_G2B_T7_U4_sales_lain_tetap_ditolak(klien, akun, sesi, d):
    lain = await akun("sales", entitas=(KSC,))
    r = await klien.get(f"/api/sales-orders/{d['so1']}", headers=await sesi(lain, entitas=KSC))
    assert r.status_code == 403
