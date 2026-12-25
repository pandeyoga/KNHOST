"""G4-A — membatalkan surat jalan yang barangnya belum berangkat (salah muat, salah alamat, batal kirim).

Surat jalan lama tetap tersimpan sebagai batal beserta alasannya; nomornya tidak dipakai lagi. Barangnya kembali tercatat di
gudang untuk pesanan yang sama dengan status sebelum dimuat, jadi bisa langsung diterbitkan lagi. Surat jalan pengganti bernomor baru dan saling menyebut
dengan yang lama (`shipments.batal.pengganti` ↔ `shipments.menggantikan`, `terbit_sj.digantikan_oleh`).

Yang ikut dibalik: roll dan mutasinya, tugas gudang, jurnal penjualan & harga pokok surat jalan itu, uang muka yang sudah
dipindah ke piutang karenanya, baris tagihan, draf faktur pajak, dan pengiriman logistiknya.

DITOLAK bila truknya sudah berangkat (pakai Gagal kirim atau Retur), faktur pajaknya sudah terbit, uangnya sudah dibayar
langsung ke piutang, atau jurnalnya masih dalam proses.

TAHAN MATI. Satu niat (`batal_sj`) di bawah kunci pesanan; tiap langkah aman diulang dan meneruskan dari mana pun berhentinya.
"""
from __future__ import annotations

from typing import Any, Dict, List

from fastapi import HTTPException

from core_utils import now_iso
from db import db
from services import atomic_claim as saga
from services import outbound_task_state as ots
from services import pintu_status
from services import rencana_kirim as rk
from services.doc_events import catat_di_pesanan
from services.kunci_pesanan import kunci_pesanan

JENIS = "batal_sj"
MATI = ("cancelled", "void")
EPS = 0.01


async def _baris(order_id: str, shipment_no: str, *, hidup: bool = True) -> List[Dict[str, Any]]:
    q: Dict[str, Any] = {"order_id": order_id, "shipment_no": shipment_no}
    if hidup:
        q["status"] = {"$nin": list(MATI)}
    return await db.shipments.find(q, {"_id": 0}).sort([("created_at", 1), ("id", 1)]).to_list(500)


# ── boleh atau tidak ────────────────────────────────────────────────────────────────────────────────────────────────
async def periksa(baris: List[Dict[str, Any]]) -> None:
    """409 berkalimat bila surat jalan ini tidak boleh dibatalkan lagi. Belum menulis apa pun."""
    from services import gl_service as gl
    kepala = baris[0]
    nomor, order_id = kepala["shipment_no"], kepala["order_id"]
    lg_ids = {s["logistics_id"] for s in baris if s.get("logistics_id")}
    jalan = await db.logistics_deliveries.find_one({"id": {"$in": list(lg_ids)}, "status": {"$nin": ["prepared", "loaded", "failed",
                                                                                                     "cancelled"]}},
                                                   {"_id": 0, "number": 1, "status": 1})
    if jalan:
        raise rk.galat("SUDAH_BERANGKAT", (
            f"{nomor} sudah dalam perjalanan ({jalan['number']}). Bila barangnya dibawa pulang, tandai Gagal kirim dulu, baru batalkan."
            if jalan["status"] == "in_transit" else f"{nomor} sudah diterima toko ({jalan['number']}). Barang yang kembali dicatat sebagai retur."), 409)
    lanjut = await db.logistics_deliveries.find_one({"id": {"$in": list(lg_ids)}, "digantikan": {"$ne": None}}, {"_id": 0, "digantikan": 1})
    if lanjut:    # surat jalannya sedang dipindah ke truk berikutnya
        raise rk.galat("SEDANG_BERANGKAT", f"Truk yang membawa {nomor} sedang diberangkatkan. Tekan Berangkat lagi di perjalanan "
                                           f"{lanjut['digantikan'].get('perjalanan', '')} sampai selesai.", 409)
    # Server mati di tengah keberangkatan: truknya sudah tercatat berangkat, kirimannya belum. Tuntaskan dulu.
    pj = {s["perjalanan_id"] for s in baris if s.get("perjalanan_id")}
    if pj and await db.perjalanan_kirim.find_one({"id": {"$in": list(pj)}, "status": "berangkat"}, {"_id": 1}) and await db.logistics_deliveries.find_one(
            {"id": {"$in": list(lg_ids)}, "status": {"$in": ["prepared", "loaded"]}, "departed_at": {"$in": [None, ""]}}, {"_id": 1}):
        raise rk.galat("SEDANG_BERANGKAT", f"Truk yang membawa {nomor} sedang diberangkatkan. Tekan Berangkat lagi di perjalanannya sampai selesai.", 409)
    if any(s.get("status") != "dispatched" for s in baris):
        raise rk.galat("SUDAH_DITERIMA", f"{nomor} sudah diterima toko. Barang yang kembali dicatat sebagai retur.", 409)
    if await db.sales_returns.find_one({"order_id": order_id, "status": {"$nin": ["cancelled", "rejected"]},
                                        "items.roll_ids": {"$in": _roll(baris)}}, {"_id": 1}):
        raise rk.galat("ADA_RETUR", f"Sebagian barang {nomor} sudah masuk retur, jadi surat jalannya tidak bisa dibatalkan.", 409)
    faktur = await db.tax_invoices.find_one({"order_id": order_id, "shipment_no": nomor, "trigger": "surat_jalan",
                                             "status": {"$nin": ["draf", "batal"]}}, {"_id": 0, "number": 1, "status": 1})
    if faktur:
        raise rk.galat("FAKTUR_PAJAK_TERBIT", f"Faktur pajak {faktur.get('number') or ''} untuk {nomor} sudah terbit. Minta bagian "
                                              "pajak membatalkannya dulu, baru surat jalannya.", 409)
    if any(s.get("gl_status") == "pending" for s in baris):
        raise rk.galat("MASIH_DIPROSES", f"{nomor} baru saja terbit dan pencatatannya belum selesai. Coba lagi sebentar lagi.", 409)
    await _uang_tidak_menggantung(order_id, baris)
    try:
        await gl.preflight_posting(kepala.get("entity_id") or "")
    except Exception as exc:
        raise rk.galat("PERIODE_TERTUTUP", str(exc), 409)


def _roll(baris: List[Dict[str, Any]]) -> List[str]:
    return [r["roll_id"] for s in baris for r in s.get("rolls") or [] if r.get("roll_id")]


async def _uang_tidak_menggantung(order_id: str, baris: List[Dict[str, Any]]) -> None:
    """Pembayaran atau nota kredit yang mengurangi piutang surat jalan ini membuat piutangnya minus bila surat jalannya dibatalkan."""
    from services import gl_service as gl
    order = await db.sales_orders.find_one({"id": order_id}, {"_id": 0}) or {}
    langsung = gl.order_direct_ar_paid(order)
    sisa = round((await gl.order_revenue_recognized(order_id, order))["ar"] - await _piutang_sj(baris), 2)
    if sisa < -EPS:   # nota kredit koreksi sudah mengurangi piutang surat jalan ini
        raise rk.galat("ADA_NOTA_KOREKSI", f"Harga barang di surat jalan ini sudah dikoreksi lewat nota kredit pesanan {order.get('number', '')}, "
                                           "jadi surat jalannya tidak bisa dibatalkan. Barang yang kembali dicatat sebagai retur.", 409)
    if langsung <= EPS:
        return
    if langsung > sisa + EPS:
        raise rk.galat("SUDAH_DIBAYAR", f"Pesanan {order.get('number', '')} sudah dibayar sesudah surat jalan ini terbit. Minta bagian "
                                        "keuangan membatalkan penerimaan uangnya dulu, baru surat jalannya.", 409)


async def _piutang_sj(baris: List[Dict[str, Any]]) -> float:
    from services.gl_mapping_service import known_codes
    kode = set(await known_codes("penjualan.piutang", baris[0].get("entity_id") or None))
    total = 0.0
    async for je in db.journal_entries.find({"source_type": "shipment_revenue", "source_id": {"$in": [s["id"] for s in baris]},
                                             "status": {"$ne": "void"}, "reversed": {"$ne": True}}, {"_id": 0, "lines": 1}):
        total += sum(float(x.get("debit") or 0) for x in je.get("lines") or [] if x.get("account_code") in kode)
    return round(total, 2)


# ── membatalkan ─────────────────────────────────────────────────────────────────────────────────────────────────────
async def batalkan(shipment_id: str, alasan: str, actor: Dict[str, Any]) -> Dict[str, Any]:
    """Batalkan satu NOMOR surat jalan (semua baris barangnya). → `{shipment_no, order_id, baris, qty}`."""
    from input_rules import require_reason
    from services import amendment_service
    from services import niat as _niat
    alasan = require_reason(alasan, label="Alasan membatalkan surat jalan")
    satu = await db.shipments.find_one({"id": shipment_id or "__none__"}, {"_id": 0, "order_id": 1, "shipment_no": 1})
    if not satu:
        raise HTTPException(status_code=404, detail="Surat jalan tidak ditemukan.")
    order_id, nomor = satu["order_id"], satu["shipment_no"]
    async with kunci_pesanan(order_id, "membatalkan surat jalan"):
        terhenti = await db[_niat.COLL].find_one({"jenis": JENIS, "isi.order_id": order_id, "isi.shipment_no": nomor,
                                                  "gl_status": {"$in": ["pending", "failed"]}}, {"_id": 0, "id": 1})
        if terhenti:   # kunci pesanan di tangan: proses sebelumnya sudah mati, yang itu diteruskan
            return await _niat.lanjutkan(terhenti["id"], actor, paksa=True)
        await amendment_service.tolak_bila_belum_tuntas(order_id)
        baris = await _baris(order_id, nomor)
        if not baris:
            raise rk.galat("SUDAH_BATAL", f"{nomor} sudah dibatalkan.", 409)
        await periksa(baris)
        await _tahan_terbit(order_id, nomor)
        n = await _niat.mulai(JENIS, order_id, entity_id=baris[0].get("entity_id") or "", number=nomor, actor=actor, isi={
            "order_id": order_id, "shipment_no": nomor, "shipment_ids": [s["id"] for s in baris], "alasan": alasan,
            "oleh": actor.get("name", ""), "pada": now_iso()})
        try:
            return await _jalankan(n, actor)
        except Exception as exc:
            await _niat.gagal(n, exc)
            raise


async def _tahan_terbit(order_id: str, nomor: str) -> None:
    """Surat jalan yang penerbitannya sendiri belum tuntas tidak dibatalkan di tengahnya."""
    from services import niat as _niat
    from services.terbit_sj import JENIS as TERBIT
    if await db[_niat.COLL].find_one({"jenis": TERBIT, "isi.order_id": order_id, "gl_status": {"$in": ["pending", "failed"]}}, {"_id": 1}):
        raise rk.galat("MASIH_DIPROSES", f"Penerbitan surat jalan pesanan ini belum selesai. Selesaikan dulu, baru batalkan {nomor}.", 409)


async def lanjutkan(n: Dict[str, Any], actor: Dict[str, Any]) -> Dict[str, Any]:
    async with kunci_pesanan(n["isi"]["order_id"], "meneruskan pembatalan surat jalan"):
        return await _jalankan(n, actor)


async def _jalankan(n: Dict[str, Any], actor: Dict[str, Any]) -> Dict[str, Any]:
    from services import logistics_service as lg
    from services import niat as _niat
    from services import perjalanan_service
    isi = n["isi"]
    order_id, nomor, ids = isi["order_id"], isi["shipment_no"], isi["shipment_ids"]
    baris = await db.shipments.find({"id": {"$in": ids}}, {"_id": 0}).to_list(None)
    # 1. pengirimannya dilepas dulu: truk yang sempat berangkat sesudah diperiksa menggagalkan pembatalan sebelum ada yang ditulis
    for did in dict.fromkeys(s["logistics_id"] for s in baris if s.get("logistics_id")):
        try:
            await lg.keluarkan_sj(did, [s["id"] for s in baris if s.get("logistics_id") == did], actor, f"{nomor} dibatalkan: {isi['alasan']}")
        except ValueError as exc:
            await _niat.tutup(n, batal=True)
            raise rk.galat("SUDAH_BERANGKAT", str(exc), 409)
    # 2. surat jalan batal (nomor tidak dipakai lagi), 3. barang & tugas gudang kembali
    for s in baris:
        await pintu_status.tulis("shipments", {"id": s["id"], "status": {"$nin": list(MATI)}}, {"$set": {
            "status": "cancelled", "updated_at": now_iso(),
            "batal": {"alasan": isi["alasan"], "oleh": isi["oleh"], "pada": isi["pada"], "pengganti": []}}},
            aktor=actor, catatan=isi["alasan"])
        await _kembalikan_roll(s, isi)
        await _mundurkan_tugas(s, isi, actor)
    # 4. jurnal, uang muka, tagihan, draf pajak
    await _balik_uang(order_id, baris, n, actor)
    # 5. keadaan pesanan
    from services.customer_activity import segarkan_pesanan
    from services.fulfillment_status import recompute_so_status
    await recompute_so_status(order_id)
    await segarkan_pesanan(order_id)
    await _pesanan_khusus(order_id, nomor, actor)
    await perjalanan_service.isi_gudang_sj(baris)
    await catat_di_pesanan(order_id, "sj_batal", nomor, f"{nomor}: {isi['alasan']}. Barangnya kembali ke gudang.", aktor=isi["oleh"])
    await _niat.tutup(n)
    return {"shipment_no": nomor, "order_id": order_id, "baris": len(baris), "qty": round(sum(float(s.get("qty") or 0) for s in baris), 2),
            "alasan": isi["alasan"]}


async def _pesanan_khusus(order_id: str, nomor: str, actor: Dict[str, Any]) -> None:
    """Pesanan khusus yang sudah tercatat Dikirim kembali Siap bila barangnya belum semua terkirim lagi."""
    so = await db.sales_orders.find_one({"id": order_id}, {"_id": 0, "status": 1}) or {}
    if so.get("status") in ("shipped", "done"):
        return
    kini = now_iso()
    await pintu_status.tulis("special_orders", {"linked_sales_order_id": order_id, "status": "shipped"}, {
        "$set": {"status": "ready", "updated_at": kini},
        "$push": {"status_history": {"status": "ready", "timestamp": kini, "user": actor.get("name", ""), "note": f"{nomor} dibatalkan"}}},
        aktor=actor, catatan=f"{nomor} dibatalkan")


def _status_asal(roll: Dict[str, Any]) -> str:
    """Status roll tepat sebelum surat jalannya terbit, dari jejak statusnya sendiri."""
    for e in reversed(roll.get("status_history") or []):
        if e.get("status") == "in_transit_sales":
            return e["from"] if e.get("from") in ("reserved", "committed", "picked", "packed") else "committed"
    return "committed"


async def _kembalikan_roll(s: Dict[str, Any], isi: Dict[str, Any]) -> None:
    """Roll surat jalan ini kembali ke gudang asalnya, tetap dicadangkan untuk pesanannya."""
    from services import roll_state as rs
    from services.roll_service import rebuild_balance
    ref = {"type": "sales_order", "id": s["order_id"]}
    segmen = set()
    async for r in db.inventory_rolls.find({"id": {"$in": _roll([s])}}, {"_id": 0}):
        if r.get("status") == "in_transit_sales" and r.get("ship_ref") in (s["id"], None, ""):
            ok = await rs.transition(r["id"], _status_asal(r), from_="in_transit_sales", action="ship_cancelled", ref=ref,
                                     reason=f"{s['shipment_no']} dibatalkan: {isi['alasan']}", unset=["shipped_at", "ship_ref"], rebuild=False)
            if not ok:
                raise rk.galat("ROLL_BERUBAH", f"Roll {r.get('roll_no') or r['id']} baru saja berubah. Coba batalkan lagi.", 409)
        qty = next(float(x.get("length") or 0) for x in s["rolls"] if x.get("roll_id") == r["id"])
        mov = f"mov_{s['id']}_{r['id']}"
        await db.inventory_movements.update_one({"id": f"{mov}_batal"}, {"$setOnInsert": {
            "id": f"{mov}_batal", "product_id": s["product_id"], "warehouse_id": s["warehouse_id"], "owner_entity_id": r.get("owner_entity_id"),
            "movement_type": "outbound_ship_cancelled", "quantity": round(qty, 2), "unit": s.get("unit") or r.get("unit", "meter"),
            "lot": r.get("lot", ""), "roll_id": r["id"], "qty_rolls": 1, "source_document": s["order_id"], "reverses_movement_id": mov,
            "reason": isi["alasan"], "timestamp": now_iso()}}, upsert=True)
        await db.inventory_movements.update_one({"id": mov}, {"$set": {"dibatalkan": True}})   # tidak lagi dihitung sebagai penjualan
        segmen.add((r["product_id"], r["warehouse_id"], r["owner_entity_id"]))
    for p, w, o in segmen:
        await rebuild_balance(p, w, o)


async def _mundurkan_tugas(s: Dict[str, Any], isi: Dict[str, Any], actor: Dict[str, Any]) -> None:
    """Tugas gudang kembali ke "siap kirim" sebesar surat jalan ini. Tanda pindai kirimnya ditandai batal, jadi mengulang
    langkah ini tidak mengurangi dua kali."""
    for _ in range(5):
        t = await db.wms_tasks.find_one({"id": s.get("task_id") or "__none__"}, {"_id": 0})
        kirim = next((e for e in (t or {}).get("scan_log") or [] if e.get("scan_type") == "dispatch" and e.get("shipment_id") == s["id"]), None)
        if not kirim:
            return
        if t.get(saga.LOCK):
            raise rk.galat("TUGAS_DIPAKAI", f"Tugas gudang {s.get('product_name', '')} sedang diproses. Coba lagi sebentar lagi.", 409)
        dikirim = round(max(0.0, float(t.get("shipped_qty") or 0) - float(kirim.get("actual_qty") or 0)), 2)
        status = ots.derived_status(t.get("quantity"), t.get("picked_qty"), dikirim)
        res = await pintu_status.tulis(
            "wms_tasks", {"id": t["id"], "status": t["status"], "shipped_qty": t.get("shipped_qty"), saga.LOCK: {"$exists": False},
                          "scan_log": {"$elemMatch": {"id": kirim["id"], "scan_type": "dispatch"}}},
            {"$set": {"scan_log.$.scan_type": "dispatch_batal", "scan_log.$.batal_pada": isi["pada"], "shipped_qty": dikirim, "status": status,
                      "updated_at": now_iso()},
             "$push": {"status_history": ots.history_entry(status, isi["oleh"], "sj_batal", f"{s['shipment_no']}: {isi['alasan']}")}},
            aktor=actor, catatan=f"{s['shipment_no']} dibatalkan")
        if res.modified_count:
            return
    raise rk.galat("TUGAS_DIPAKAI", "Tugas gudangnya terus berubah. Coba lagi sebentar lagi.", 409)


async def _balik_uang(order_id: str, baris: List[Dict[str, Any]], n: Dict[str, Any], actor: Dict[str, Any]) -> None:
    from services import billing_schedule_service as bss
    from services import gl_service as gl
    from services import tax_invoice_service as pajak
    isi = n["isi"]
    nama = actor.get("name") or isi["oleh"] or "system"
    for s in baris:
        await gl.post_durable(   # penandanya sendiri: `gl_status` surat jalan batal tidak boleh memicu posting ulang penjualannya
            "shipments", s["id"],
            lambda s=s: gl.reverse_document("shipment_revenue", s["id"], extra_source_types=["shipment_cogs"], actor_name=nama,
                                            reason=f"{isi['shipment_no']} dibatalkan: {isi['alasan']}"),
            source_type=gl.jenis_pembalik("shipment_revenue"), source_id=s["id"], field="batal_gl_status", raise_on_fail=True)
        await db.shipments.update_one({"id": s["id"]}, {"$set": {"gl_status": "not_required", "gl_error": "", "billing_status": "done"}})
    # uang muka yang sudah dipindah ke piutang kini melebihi piutangnya → selisihnya kembali jadi uang muka
    order = await db.sales_orders.find_one({"id": order_id}, {"_id": 0}) or {}
    piutang = max(0.0, (await gl.order_revenue_recognized(order_id, order))["ar"] - gl.order_direct_ar_paid(order))
    lebih = round(await gl.order_advance_reclassed(order_id) - min(gl.order_advance_total(order), piutang), 2)
    if lebih > EPS:
        await gl.post_durable(
            "shipments", baris[0]["id"], lambda: gl.post_advance_reclass_reversal(order, n["id"], lebih, label=isi["shipment_no"]),
            source_type="advance_reclass_reversal", source_id=f"{order_id}:{n['id']}", field="reclass_void_gl_status", raise_on_fail=True)
    # draf faktur pajak surat jalan ini tidak berlaku lagi
    async for f in db.tax_invoices.find({"order_id": order_id, "shipment_no": isi["shipment_no"], "trigger": "surat_jalan", "status": "draf"},
                                        {"_id": 0, "id": 1}):
        await pajak.discard_draft(f["id"], f"{isi['shipment_no']} dibatalkan: {isi['alasan']}", actor)
    await bss.sync_order(order_id, alasan=f"{isi['shipment_no']} dibatalkan", actor=actor)


def tanda_batal(s: Dict[str, Any]) -> str:
    """Kalimat di cetakan dan layar surat jalan yang dibatalkan; "" bila masih berlaku."""
    b = s.get("batal") or {}
    if s.get("status") not in MATI:
        return ""
    ganti = ", ".join(x.get("shipment_no", "") for x in b.get("pengganti") or [])
    return f"DIBATALKAN{': ' + b['alasan'] if b.get('alasan') else ''}" + (f". Diganti {ganti}" if ganti else "")
