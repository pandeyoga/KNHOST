"""G1-H (tinjauan 3 & 4) — "Tutup sisa" untuk pesanan khusus yang sudah terkirim sebagian, setara BTP-4.

Dulu tutup sisa menunjuk "Batal item Pesanan Khusus", dan batal item menolak karena barangnya sudah terkirim: buntu.
Keputusan: baris terkirim sebagian → Tutup sisa (jenjang persetujuan BTP-4), asal tidak ada order makloon, perintah produksi,
atau PO terbuka untuk barang itu; baris yang belum terkirim sama sekali → Batal item."""
import asyncio
import html as _html
import re

import pytest

from core_utils import now_iso
from pembantu_g1h import KSC, uid
from test_BTP4_tutup_sisa import (HARGA, _bayar, _dibukukan, _ditolak, _jadwal_ikut_nilai, _kirim_sebagian, _setujui, _so, _teks,  # noqa: F401
                                  _titipan, _tutup, siap)

pytestmark = pytest.mark.anyio


def _baris(pid, qty, item="", **lain):
    return {"product_id": pid, "product_name": f"Kain {pid[-4:]}", "sku": pid[-6:], "quantity": qty, "base_quantity": qty, "unit": "meter",
            "base_unit": "meter", "price": HARGA, "special_order_price": True, **({"special_order_item_id": item} if item else {}), **lain}


async def _pesanan_khusus(db, items, status="ready"):
    od = {"id": uid("od"), "number": f"KSC/SORD-{uid('x')[-6:]}", "entity_id": KSC, "status": status, "customer_name": "Toko Uji",
          "title": "Uji tutup sisa", "linked_sales_order_id": uid("so"), "pricing": {"locked": True}, "price_locked": True, "total_amount": 1.0,
          "items": [{"id": i, "line_no": n, "description": f"Kain {n}", "quantity": q, "unit": "meter", "status": "active", "subtotal": 1.0}
                    for n, (i, q) in enumerate(items, 1)], "status_history": [], "created_at": now_iso()}
    await db.special_orders.insert_one(dict(od))
    return od


async def _od(db, od):
    return await db.special_orders.find_one({"id": od["id"]}, {"_id": 0})


async def _satu(klien, db, siap, monkeypatch, **k):
    """Pesanan khusus satu barang 109,36 m; 96 m terkirim (SO-nya tidak membawa id item, seperti kunci harga satu barang)."""
    od = await _pesanan_khusus(db, [(uid("it"), 109.36)])
    k = {"qty": 109.36, "kirim": 96.0, **k}
    hasil = await _kirim_sebagian(klien, db, siap, monkeypatch, id=od["linked_sales_order_id"], source_special_order_id=od["id"],
                                  items=[_baris(siap["pid"], k["qty"], special_order_number=od["number"])], **k)
    return od, hasil


# ── Setara BTP-4 ────────────────────────────────────────────────────────────────────────────────────────────────────
async def test_tempo_nilai_turun_ke_terkirim_dan_pesanan_khusus_dikirim(klien, db, siap, monkeypatch, kepala_admin):
    od, k = await _satu(klien, db, siap, monkeypatch)
    r = await _tutup(klien, siap["hs"], k["so"], "Pelanggan cukup 96 m")
    assert r.status_code == 200, r.text
    o, buku = await _so(db, k["so"]), await _dibukukan(k["so"])
    assert o["status"] == "shipped" and o["items"][0]["base_quantity"] == 96
    assert round(o["grand_total"], 2) == round(buku["revenue"] + buku["ppn"], 2) == 10_656_000   # 96 × 100.000 + PPN 11 %
    kini = await _od(db, od)
    assert kini["status"] == "shipped" and "shipping_progress" not in kini
    assert (kini["closed_short"]["qty"], kini["closed_short"]["unit"]) == (13.36, "meter")
    assert any("Sisa ditutup, kurang 13,36 meter" in (h.get("note") or "") and "Pelanggan cukup 96 m" in h["note"] for h in kini["status_history"])
    r = await klien.get(f"/api/pdf/render/special_order/{od['id']}", headers=kepala_admin, params={"format": "html"})
    teks = re.sub(r"\s+", " ", _html.unescape(re.sub(r"<[^>]+>", " ", r.text)))
    assert "Dikirim" in teks and "ditutup, kurang 13,36 meter" in teks


async def test_bayar_di_muka_lunas_kelebihan_ke_titipan(klien, db, siap, monkeypatch):
    lunas = 12_138_960   # 109,36 × 100.000 × 1,11
    od, k = await _satu(klien, db, siap, monkeypatch, termin="CBD", bayar_awal=lunas)
    awal = await _titipan(db, k["cus"])
    r = await _tutup(klien, siap["hs"], k["so"])
    assert r.status_code == 202 and "excess" in r.json()["request"]["approval_basis"], r.text   # jenjang BTP-4 tetap berlaku
    assert "closed_short" not in await _od(db, od) and (await _od(db, od))["shipping_progress"]["remaining_qty"] == 13.36
    await _setujui(klien, siap, k["so"])
    assert await _titipan(db, k["cus"]) == round(awal + 1_482_960, 2)   # 13,36 × 100.000 × 1,11
    o = await _so(db, k["so"])
    assert o["payment_status"] == "paid" and round(o["paid_total"], 2) == 10_656_000
    await _jadwal_ikut_nilai(db, k["so"])
    assert (await _od(db, od))["status"] == "shipped" and (await _od(db, od))["closed_short"]["qty"] == 13.36


async def test_dua_kali_kirim_lalu_tutup_sisa(klien, db, siap, monkeypatch):
    from services import shipment_service as shs
    od, k = await _satu(klien, db, siap, monkeypatch, qty=100.0, kirim=40.0, satu_tugas=True)
    await db.wms_tasks.update_one({"id": k["t1"]["id"]}, {"$set": {"picked_qty": 65.0}})
    await shs.dispatch_task(await db.wms_tasks.find_one({"id": k["t1"]["id"]}, {"_id": 0}), 25.0, "Gudang Uji")
    assert (await _od(db, od))["shipping_progress"]["remaining_qty"] == 35
    assert (await _tutup(klien, siap["hs"], k["so"])).status_code == 200
    o, buku = await _so(db, k["so"]), await _dibukukan(k["so"])
    assert o["items"][0]["base_quantity"] == 65 and round(o["grand_total"], 2) == round(buku["revenue"] + buku["ppn"], 2) == 7_215_000
    assert (await _od(db, od))["closed_short"]["qty"] == 35


@pytest.mark.parametrize("per_surat_jalan", [True, False])
async def test_faktur_pajak_sudah_terbit(klien, db, siap, monkeypatch, per_surat_jalan):
    od, k = await _satu(klien, db, siap, monkeypatch)
    await db.tax_invoices.insert_one({"id": uid("fkt"), "number": uid("FKT"), "order_id": k["so"]["id"], "entity_id": KSC, "status": "normal",
                                      "doc_kind": "faktur", "items": [{"product_name": "Kain", "quantity": 96,
                                                                       **({"shipment_id": k["shp"]["id"]} if per_surat_jalan else {})}]})
    if not per_surat_jalan:   # faktur atas seluruh pesanan harus diganti dulu, sama dengan pesanan biasa
        return await _ditolak(klien, db, siap, k["so"], "Faktur Pajak")
    assert (await _tutup(klien, siap["hs"], k["so"])).status_code == 200
    assert (await _od(db, od))["status"] == "shipped"


async def test_dua_permintaan_serentak_hanya_satu_yang_jalan(klien, db, siap, monkeypatch):
    od, k = await _satu(klien, db, siap, monkeypatch)
    hasil = await asyncio.gather(*(_tutup(klien, siap["hs"], k["so"]) for _ in range(2)))
    assert sorted(r.status_code for r in hasil) == [200, 409], [r.text for r in hasil]
    kini = await _od(db, od)
    assert kini["closed_short"]["qty"] == 13.36 and len(kini["closed_short"]["lines"]) == 1
    assert len([h for h in kini["status_history"] if "Sisa ditutup" in (h.get("note") or "")]) == 1


async def test_sudah_diterima_pelanggan_langsung_selesai(klien, db, siap, monkeypatch):
    od, k = await _satu(klien, db, siap, monkeypatch)
    await db.logistics_deliveries.insert_one({"id": uid("dlv"), "order_id": k["so"]["id"], "status": "delivered", "shipment_ids": [k["shp"]["id"]]})
    assert (await _tutup(klien, siap["hs"], k["so"])).status_code == 200
    kini = await _od(db, od)
    assert kini["status"] == "done" and kini["closed_short"]["qty"] == 13.36


# ── Dokumen yang masih mengerjakan barangnya ────────────────────────────────────────────────────────────────────────
async def _dokumen(db, jenis, od, pid, lewat_pr=False):
    pr, did = uid("pr"), uid("dok")
    nomor = f"{jenis.upper()}-{did[-6:]}"
    tautan = {"special_order_id": od["id"]}
    if lewat_pr:   # dokumen yang lahir dari halaman Permintaan Pembelian tidak menyimpan nomor pesanan khususnya
        await db.purchase_requisitions.insert_one({"id": pr, "number": uid("PR"), "source": "special_order", "source_ref_id": od["id"], "status": "converted"})
        tautan = {"pr_id": pr, "pr_ids": [pr]}
    if jenis == "po":
        await db.purchase_orders.insert_one({"id": did, "po_number": nomor, "entity_id": KSC, "status": "partial", **tautan,
                                             "items": [{"product_id": pid, "quantity": 109.36, "received_qty": 96.0},
                                                       {"product_id": "prd_lain", "quantity": 10, "received_qty": 0}]})
    elif jenis == "mko":
        await db.makloon_orders.insert_one({"id": did, "mko_number": nomor, "entity_id": KSC, "status": "in_progress", **tautan, "final_output_product_id": pid})
    else:
        await db.mfg_work_orders.insert_one({"id": did, "wo_number": nomor, "entity_id": KSC, "status": "released", "output_product_id": pid})
    return {"po": db.purchase_orders, "mko": db.makloon_orders, "wo": db.mfg_work_orders}[jenis], did, nomor


@pytest.mark.parametrize("jenis,lewat_pr", [("po", False), ("po", True), ("mko", False), ("mko", True), ("wo", False)])
async def test_dokumen_terbuka_menahan_dan_disebut_nomornya(klien, db, siap, monkeypatch, jenis, lewat_pr):
    od, k = await _satu(klien, db, siap, monkeypatch)
    kol, did, nomor = await _dokumen(db, jenis, od, siap["pid"], lewat_pr)
    await _ditolak(klien, db, siap, k["so"], nomor)
    if jenis == "po":   # baris barang ini sudah diterima lengkap; yang terbuka tinggal barang lain di PO gabungan
        await kol.update_one({"id": did}, {"$set": {"items.0.received_qty": 109.36}})
    else:
        await kol.update_one({"id": did}, {"$set": {"status": "completed"}})
    try:
        assert (await _tutup(klien, siap["hs"], k["so"])).status_code == 200
    finally:
        await kol.delete_one({"id": did})


async def test_dokumen_pesanan_khusus_lain_tidak_menahan(klien, db, siap, monkeypatch):
    od, k = await _satu(klien, db, siap, monkeypatch)
    kol, did, _ = await _dokumen(db, "mko", {"id": uid("od")}, siap["pid"])
    try:
        assert (await _tutup(klien, siap["hs"], k["so"])).status_code == 200
    finally:
        await kol.delete_one({"id": did})


# ── Beberapa barang: terkirim sebagian → Tutup sisa, belum terkirim → Batal item ────────────────────────────────────
async def _dua(klien, db, siap, monkeypatch, status_roll="committed", **lain):
    """Barang A 109,36 m (40 terkirim) + barang B 54,68 m (belum terkirim, stoknya sudah dipesan) → sisa 124,04 m."""
    a, b, pb = uid("it"), uid("it"), uid("prd")
    await db.products.insert_one({"id": pb, "name": "Kain B", "sku": pb[-6:], "base_unit": "meter", "harga_pokok": 60_000, "price": HARGA, "is_active": True})
    od = await _pesanan_khusus(db, [(a, 109.36), (b, 54.68)])
    k = await _kirim_sebagian(klien, db, siap, monkeypatch, id=od["linked_sales_order_id"], source_special_order_id=od["id"], qty=109.36, kirim=40.0,
                              items=[_baris(siap["pid"], 109.36, a), _baris(pb, 54.68, b)], **lain)
    sid = k["so"]["id"]
    roll, tugas = uid("roll"), uid("wt")
    await db.inventory_rolls.insert_one({"id": roll, "roll_no": roll[-6:], "product_id": pb, "warehouse_id": siap["wid"], "owner_entity_id": KSC,
                                         "status": status_roll, "length_remaining": 54.68, "unit": "meter", "reserved_ref": {"type": "sales_order", "id": sid}})
    await db.wms_tasks.insert_one({"id": tugas, "flow_type": "outbound", "order_id": sid, "product_id": pb, "quantity": 54.68, "picked_qty": 0.0,
                                   "shipped_qty": 0.0, "status": "created", "warehouse_id": siap["wid"], "entity_id": KSC})
    from services.fulfillment_status import recompute_so_status
    from services import special_order_phase2 as p2
    await recompute_so_status(sid)
    await p2.on_shipment_dispatched(sid)
    return od, k, a, b, roll, tugas


async def _batal(klien, h, od, item):
    return await klien.post(f"/api/special-orders/{od['id']}/items/{item}/cancel", headers=h, json={"reason": "Pelanggan membatalkan barang ini"})


@pytest.mark.parametrize("status_roll", ["reserved", "committed"])
async def test_belum_terkirim_dibatalkan_per_item_lalu_sisanya_ditutup(klien, db, siap, monkeypatch, status_roll):
    od, k, a, b, roll, tugas = await _dua(klien, db, siap, monkeypatch, status_roll)
    assert (await _od(db, od))["shipping_progress"]["remaining_qty"] == 124.04
    # Tutup sisa: barang B menunjuk Batal item di pesanan khusus yang mana.
    r = await _tutup(klien, siap["hs"], k["so"])
    assert r.status_code == 409 and "Batal item" in _teks(r) and od["number"] in _teks(r), _teks(r)
    # Batal item A: sudah terkirim sebagian → menunjuk Tutup sisa di pesanan penjualannya, bukan retur.
    r = await _batal(klien, siap["h"], od, a)
    assert r.status_code == 409 and "Tutup sisa" in _teks(r) and k["so"]["number"] in _teks(r), _teks(r)
    # Batal item B jalan (stoknya baru dipesan, belum diambil) dan angka sisanya ikut turun.
    r = await _batal(klien, siap["h"], od, b)
    assert r.status_code == 200, r.text
    p = (await _od(db, od))["shipping_progress"]
    assert (p["shipped_qty"], p["total_qty"], p["remaining_qty"]) == (40, 109.36, 69.36)
    x = await db.inventory_rolls.find_one({"id": roll}, {"_id": 0})
    assert x["status"] == "available" and not x.get("reserved_ref")
    assert (await db.wms_tasks.find_one({"id": tugas}))["status"] == "cancelled"
    assert (await _so(db, k["so"]))["fulfillment"]["remaining_qty"] == 69.36
    # Sesudah itu sisa A bisa ditutup.
    r = await _tutup(klien, siap["hs"], k["so"])
    assert r.status_code == 200, r.text
    kini = await _od(db, od)
    assert kini["status"] == "shipped" and kini["closed_short"]["qty"] == 69.36


async def test_batal_item_terakhir_yang_belum_terkirim_menuntaskan_pesanan(klien, db, siap, monkeypatch):
    """A terkirim penuh, B dibatalkan → tidak ada sisa lagi: pesanan penjualan dan pesanan khusus "Dikirim"."""
    od, k, _a, b, _r, _t = await _dua(klien, db, siap, monkeypatch)
    await db.wms_tasks.update_one({"id": k["t2"]["id"]}, {"$set": {"status": "dispatched", "picked_qty": 69.36, "shipped_qty": 69.36}})
    assert (await _batal(klien, siap["h"], od, b)).status_code == 200
    assert (await _so(db, k["so"]))["status"] == "shipped"
    kini = await _od(db, od)
    assert kini["status"] == "shipped" and "shipping_progress" not in kini and "closed_short" not in kini


async def test_barang_sedang_dikirim_atau_terkirim_penuh_pesannya_tidak_menunjuk_balik(klien, db, siap, monkeypatch):
    """G7-T2 — aturan "sudah diambil = ditolak" diganti: barang yang sudah diambil tetapi belum dikirim boleh dibatalkan dan rollnya
    kembali ke rak (`test_GB_G7-T2_tutup_sisa`). Yang tetap ditolak: sedang keluar gudang, dan yang sudah terkirim."""
    od, k, a, b, roll, tugas = await _dua(klien, db, siap, monkeypatch)
    await db.inventory_rolls.update_one({"id": roll}, {"$set": {"status": "in_transit_sales"}})
    r = await _batal(klien, siap["h"], od, b)
    assert r.status_code == 409 and "sedang dikirim" in _teks(r), _teks(r)
    await db.wms_tasks.update_one({"id": k["t2"]["id"]}, {"$set": {"status": "dispatched", "picked_qty": 69.36, "shipped_qty": 69.36}})
    r = await _batal(klien, siap["h"], od, a)
    assert r.status_code == 409 and "sudah terkirim semua" in _teks(r) and "retur" in _teks(r) and "Tutup sisa" not in _teks(r), _teks(r)


async def test_data_lama_terlanjur_dikirim_masih_bisa_batal_item(klien, db, siap, monkeypatch):
    """Pesanan khusus yang dulu ditandai "Dikirim" saat kiriman pertama: barang yang belum terkirim tetap bisa dibatalkan."""
    od, k, _a, b, _r, _t = await _dua(klien, db, siap, monkeypatch)
    await db.special_orders.update_one({"id": od["id"]}, {"$set": {"status": "shipped"}, "$unset": {"shipping_progress": ""}})
    assert (await _batal(klien, siap["h"], od, b)).status_code == 200
    assert (await _tutup(klien, siap["hs"], k["so"])).status_code == 200


# ── Eskalasi gudang "tutup sisa" ────────────────────────────────────────────────────────────────────────────────────
async def _eskalasi(klien, db, siap, k):
    await db.wms_tasks.update_one({"id": k["t1"]["id"]}, {"$set": {"status": "escalated", "escalation": {
        "status": "open", "prev_status": "partially_shipped", "reason": "stok kurang"}}})
    return await klien.post(f"/api/outbound/tasks/{k['t1']['id']}/resolve-escalation", headers=siap["h"],
                            params={"close_remainder": "true", "resolution_notes": "Roll kurang"})


async def test_eskalasi_tutup_sisa_menyamakan_pesanan_khusus(klien, db, siap, monkeypatch):
    od, k = await _satu(klien, db, siap, monkeypatch, satu_tugas=True)
    r = await _eskalasi(klien, db, siap, k)
    assert r.status_code == 200, r.text
    assert (await _so(db, k["so"]))["status"] == "shipped"
    kini = await _od(db, od)
    assert kini["status"] == "shipped" and "shipping_progress" not in kini and kini["closed_short"]["qty"] == 13.36


async def test_eskalasi_tutup_sisa_ditahan_dokumen_terbuka(klien, db, siap, monkeypatch):
    od, k = await _satu(klien, db, siap, monkeypatch, satu_tugas=True)
    kol, did, nomor = await _dokumen(db, "mko", od, siap["pid"])
    try:
        r = await _eskalasi(klien, db, siap, k)
        assert r.status_code == 409 and nomor in _teks(r), r.text
        assert (await db.wms_tasks.find_one({"id": k["t1"]["id"]}))["status"] == "escalated"
        assert (await _so(db, k["so"]))["status"] == "partially_shipped"
    finally:
        await kol.delete_one({"id": did})
