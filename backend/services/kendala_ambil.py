"""G6-B putaran 4 — putusan atas kendala ambil barang di gudang (barang kurang, rol cacat), yang bisa diteruskan bila servernya mati.

Satu putusan menulis pesanan, roll, nota, jadwal tagihan, dan tugasnya. Dulu isinya ditulis berurutan tanpa catatan: mati di
tengahnya meninggalkan tugas "resolving" yang selalu menolak dan nota yang tidak pernah terbit. Kini (pola G7-T, `services/niat.py`):

  1. PERIKSA   semua syarat, tanpa menulis (`_susun`)
  2. KLAIM     `escalation.status = resolving` dan `saga_lock` beserta niatnya lahir dalam satu tulisan
  3. PESANAN   jumlah, harga, alokasi, dan catatan ber-`putusan_id` dalam SATU tulisan. Di sinilah putusannya berlaku.
  4. TUNTASKAN roll dilepas, nota, nota harga yang sudah dikoreksi, jadwal, tugas, status pesanan, kunci dilepas (`_tuntaskan`);
               tiap langkah aman diulang

Mati sebelum langkah 3 = belum terjadi apa-apa (stok pun belum disentuh): putusannya diperiksa dan dijalankan ulang, atau, bila
keadaannya sudah berubah (pesanan dibayar), tugasnya kembali menunggu keputusan. Mati sesudahnya = tinggal menuntaskan.
PP-27 — mengurangi pesanan di sini mengikuti aturan yang sama dengan Tutup sisa: alasannya wajib, jumlah semula tersimpan di barisnya, sales
dikabari, dan pesanan yang sudah dibayar boleh (kelebihannya menjadi titipan pelanggan). Siapa yang memutus: Aturan Persetujuan
"wms_escalation" (`routers/outbound_picking.py`).

Yang meneruskan: penyapu, tombol Lanjutkan di Kunci Saga, orang yang menekan Putuskan lagi, atau tombol Buka lagi.
"""
from __future__ import annotations

import logging

from typing import Any, Dict, List, Optional, Tuple

from fastapi import HTTPException
from pymongo import ReturnDocument

from core_utils import new_id, now_iso, safe_doc
from db import db
from input_rules import optional_reason, require_qty, require_reason
from services import atomic_claim as saga
from services import baris_pesanan
from services import koreksi_sesudah_retur as ksr
from services import outbound_task_state as ots
from services import pegangan, pintu_status
from services.kunci_pesanan import kunci_pesanan
from services.pesanan_tuntas import ambil_yang_mati, kunci_pesanan as kunci_tuntas

logger = logging.getLogger(__name__)
AKSI, COLL, KERJA = "outbound_escalation_resolve", "wms_tasks", "putusan kendala ambil"
EPS = 0.01
TUTUP = ("resolved", "resolving", "cancelled")
PESAN_LAIN = "Kendala ini sudah atau sedang diselesaikan orang lain. Muat ulang layar."
HARGA = ("total_amount", "items_discount_total", "order_discount_amount", "discount_total", "net_subtotal", "dpp", "ppn_amount", "grand_total")


async def _tugas(task_id: str) -> Dict[str, Any]:
    return safe_doc(await db[COLL].find_one({"id": task_id}, {"_id": 0})) or {}


async def putuskan(task: Dict[str, Any], actor: Dict[str, Any], jumlah: Optional[float], catatan: str, tutup: bool) -> Dict[str, Any]:
    """Putusan supervisor. `jumlah` None = tugasnya kembali ke pekerjaan sebelumnya. Yang terputus diteruskan dulu."""
    async with kunci_tuntas(task.get("order_id") or "", KERJA, kecuali=task["id"]):   # jumlah dan nilai pesanan dibaca dan ditulis di dalamnya
        task = await _tugas(task["id"]) or task
        minta = {"jumlah": jumlah, "catatan": optional_reason(catatan, label="Catatan penyelesaian"), "tutup": bool(tutup)}
        milik = await _ambil_terputus(task)
        if milik:
            if await _berlaku(milik):
                lama, hasil = milik[saga.LOCK]["niat"], await _jaga(milik)
                if _jumlah(task, minta) == lama["minta"]["jumlah"]:
                    return hasil
                raise HTTPException(status_code=409, detail=(
                    f"Putusan sebelumnya oleh {lama['pelaku'].get('name') or 'orang lain'} (jumlah menjadi {hasil.get('quantity') or 0:g}) sudah "
                    "berlaku dan baru saja dituntaskan. Muat ulang layar."))
            task = await _kembali_menunggu(milik)
        return await _mulai(task, minta, actor)


async def lanjutkan(doc: Dict[str, Any], _aktor: Dict[str, Any]) -> Dict[str, Any]:
    """Pelanjut `niat.PELANJUT_KUNCI`: atas nama yang memutuskan."""
    async with kunci_pesanan(doc.get("order_id") or "", KERJA):
        task = await ambil_yang_mati(COLL, doc, AKSI, doc.get("order_id") or "")
        if await _berlaku(task):
            return await _jaga(task)
        n, task = task[saga.LOCK]["niat"], await _kembali_menunggu(task)
        return await _mulai(task, n["minta"], n["pelaku"]) if task.get("status") == "escalated" else task


async def buka_lagi(task: Dict[str, Any], actor: Dict[str, Any]) -> Dict[str, Any]:
    """Putusan yang terputus dibuka lagi. Yang sudah berlaku tidak bisa dibuka: dituntaskan."""
    async with kunci_tuntas(task.get("order_id") or "", KERJA, kecuali=task["id"]):
        task = await _tugas(task["id"])
        milik = await _ambil_terputus(task)
        if milik:
            return await _jaga(milik) if await _berlaku(milik) else await _kembali_menunggu(milik, oleh=actor["name"])
        if (task.get("escalation") or {}).get("status") != "resolving":   # tugas lama (sebelum ada niatnya) tertinggal di sini
            raise HTTPException(status_code=409, detail="Kendala ini tidak sedang terhenti, jadi tidak ada yang perlu dibuka lagi.")
        return await _kembali_menunggu(task, oleh=actor["name"])


# ── Yang terputus ───────────────────────────────────────────────────────────────────────────────────────────────────
async def _ambil_terputus(task: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """Kunci putusan yang tertinggal di tugas ini, diambil alih. Kunci pesanannya sudah di tangan, jadi pemiliknya pasti sudah
    mati; tugas tanpa pesanan menunggu sampai kuncinya basi (409)."""
    lk = task.get(saga.LOCK) or {}
    if not lk:
        return None
    milik = await saga.ambil_alih(COLL, task["id"], AKSI, paksa=bool(task.get("order_id")))
    if not milik:
        await saga.tolak_kalah(COLL, task["id"])
    return milik


async def _berlaku(task: Dict[str, Any]) -> bool:
    n = task[saga.LOCK]["niat"]
    if ((await _tugas(task["id"])).get("escalation") or {}).get("putusan_id") == n["putusan_id"]:
        return True
    return bool(n["kurang"]) and await db.sales_orders.find_one(
        {"id": task["order_id"], "timeline.putusan_id": n["putusan_id"]}, {"_id": 1}) is not None


async def _kembali_menunggu(task: Dict[str, Any], oleh: str = "") -> Dict[str, Any]:
    """Belum ada yang berlaku: kuncinya dilepas dan kendalanya menunggu keputusan lagi. Tugas yang sudah dibatalkan atau ditutup
    di sela itu cukup dilepas kuncinya."""
    kunci = {f"{saga.LOCK}.token": task[saga.LOCK]["token"]} if saga.LOCK in task else {"escalation.status": "resolving"}
    menunggu = {"escalation.status": "pending_review", **({"escalation.reopened_by": oleh, "escalation.reopened_at": now_iso()} if oleh else {})}
    return safe_doc(await db[COLL].find_one_and_update({"id": task["id"], **kunci}, {
        "$set": {**(menunggu if task.get("status") == "escalated" or saga.LOCK not in task else {}), "updated_at": now_iso()},
        "$unset": {"escalation.resolving_at": "", saga.LOCK: ""}}, projection={"_id": 0}, return_document=ReturnDocument.AFTER)) or task


# ── 1. Periksa ──────────────────────────────────────────────────────────────────────────────────────────────────────
def _jumlah(task: Dict[str, Any], minta: Dict[str, Any]) -> Optional[float]:
    jumlah = max(float(task.get("picked_qty") or 0), float(task.get("shipped_qty") or 0)) if minta["tutup"] else minta["jumlah"]
    return None if jumlah is None else round(require_qty(round(jumlah, 2), label="Qty penyesuaian"), 2)


async def _susun(task: Dict[str, Any], minta: Dict[str, Any], actor: Dict[str, Any]) -> Tuple[Dict[str, Any], Dict[str, Any], Dict[str, Any]]:
    """Semua syarat, tanpa menulis. → (niat, tulisan pesanan, pesanan sebelum diturunkan)."""
    if not task.get("escalation"):
        raise HTTPException(status_code=400, detail="Task tidak dalam status escalation")
    if task["escalation"].get("status") in TUTUP:
        raise HTTPException(status_code=409, detail="Eskalasi sudah/sedang diselesaikan pihak lain (atau ditutup karena pesanan batal). "
                                                    "Muat ulang layar.")
    ots.assert_can(task, "resolve_escalation", status_code=409)
    from services import so_cancel_service   # BTP-3 (A2-4) — tahan selama permintaan batal/tutup sisa menunggu
    await so_cancel_service.assert_not_pending(task.get("order_id"))
    asal, diambil, dikirim = (round(float(task.get(k) or 0), 2) for k in ("quantity", "picked_qty", "shipped_qty"))
    jumlah = _jumlah(task, minta)
    if jumlah is not None:
        if jumlah > asal + EPS:
            raise HTTPException(status_code=400, detail="Qty tidak bisa DINAIKKAN dari eskalasi — amend SO / buat order tambahan.")
        if jumlah + EPS < diambil:
            raise HTTPException(status_code=400, detail=f"Qty penyesuaian ({jumlah:g}) di bawah qty yang sudah di-pick ({diambil:g}).")
        if dikirim > EPS and abs(jumlah - max(diambil, dikirim)) > EPS:
            raise HTTPException(status_code=400, detail=(
                f"Tugas ini sudah terkirim sebagian ({dikirim:g}). Eskalasinya hanya bisa 'tutup sisa' — qty menjadi "
                f"yang sudah diambil ({max(diambil, dikirim):g}); roll yang sudah di Surat Jalan tidak pernah dilepas."))
    status = task["escalation"].get("prev_status")
    if jumlah is not None or status not in ots.TRANSITIONS["resolve_escalation"]["to"]:
        status = ots.derived_status(asal if jumlah is None else jumlah, diambil, dikirim)
    niat = {"putusan_id": new_id("ptk"), "waktu": now_iso(), "pelaku": {k: actor.get(k) for k in ("id", "name", "role")},
            "minta": {**minta, "jumlah": jumlah, "tutup": False, "tutup_sisa": minta["tutup"] or minta.get("tutup_sisa", False)},
            "asal": asal, "status": status, "kurang": 0.0}
    order = safe_doc(await db.sales_orders.find_one({"id": task.get("order_id") or ""}, {"_id": 0})) or {}
    kurang = round(asal - jumlah, 2) if jumlah is not None and order else 0.0
    if kurang <= EPS:
        return niat, {}, order
    return await _susun_pesanan(task, order, {**niat, "kurang": kurang}, dikirim)


async def _susun_pesanan(task: Dict[str, Any], order: Dict[str, Any], niat: Dict[str, Any], dikirim: float) -> tuple:
    niat["minta"]["catatan"] = require_reason(niat["minta"]["catatan"], label="Alasan mengurangi pesanan")
    pid, kurang, jumlah = task.get("product_id"), niat["kurang"], niat["minta"]["jumlah"]
    # G1-H — "tutup sisa" barang pesanan khusus: aturan yang sama dengan Tutup sisa di pesanan penjualan.
    from services import special_order_tutup_sisa as odk
    khusus = any(i.get("product_id") == pid and odk.baris_pesanan_khusus(i) for i in order.get("items") or [])
    if khusus and (niat["minta"]["tutup_sisa"] or dikirim > EPS):
        dok = (await odk.dokumen_terbuka(order, [pid]))[pid]
        if dok:
            raise HTTPException(status_code=409, detail=odk.pesan_dokumen(task.get("product_name") or pid, dok))
    from services import permintaan_perubahan_service as pps   # berfaktur: nilainya turun lewat nota selisih
    faktur = await pps._faktur(order["id"])
    if faktur:
        from services.book_date import periksa_periode_dokumen_409
        await periksa_periode_dokumen_409(order.get("entity_id") or "", None, jenis="nota kredit")
    items = [dict(i) for i in order.get("items") or []]
    # P1-G — barang di beberapa baris: baris alokasi tugas ini dulu, sisanya baris berikutnya
    asal = next((a.get("line_id") for a in order.get("allocations") or [] if a.get("id") == task.get("allocation_id")), "")
    for it, kena in baris_pesanan.ukuran_turun(items, pid, kurang, asal):
        lama = float(it.get("base_quantity", it.get("quantity", 0)) or 0)
        if lama > 0:
            baru = max(round(lama - kena, 2), 0.0)
            it.setdefault("quantity_ordered_original", it.get("quantity"))   # sekali, tidak pernah ditimpa (sama dengan Tutup sisa)
            it.setdefault("base_quantity_ordered_original", lama)
            it["quantity"], it["base_quantity"] = round(baru * float(it.get("quantity") or 0) / lama, 2), baru
            if "reserved_qty" in it:   # invarian L4-BO: base_qty == reserved+backorder+interco
                it["reserved_qty"] = max(round(float(it.get("reserved_qty") or 0) - kena, 2), 0.0)
    from services.config_service import compute_order_pricing
    from services.tax_config_service import potret_dokumen
    harga = await compute_order_pricing(   # KN-A10 — diskon header dipertahankan; TX-T1 — aturan pajak saat pesanan dibuat
        items, order.get("entity_id"), float(order.get("order_discount_percent") or 0),
        tax_override=(order.get("tax_override") or "").strip().lower() or None, snapshot=potret_dokumen(order))
    pegang = await _pegangan(order["id"], pid, task.get("warehouse_id"))
    await _tidak_di_jalan(order, task, pegang, jumlah)
    # FIX-3b (STM-OUT-1) — roll yang sudah dipindai atau di Surat Jalan tidak pernah dilepas
    tetap = [e.get("roll_id") for e in task.get("scan_log") or [] if e.get("roll_id")]
    tetap += [r for e in task.get("scan_log") or [] if e.get("scan_type") == "dispatch" for r in e.get("rolls") or []]
    lepas = min(kurang, round(sum(p["qty"] for p in pegang if p["roll_id"] not in tetap), 2))
    niat.update({"faktur": {k: faktur.get(k) for k in ("id", "number")} if faktur else None, "khusus": khusus, "pegang": pegang, "tetap": tetap,
                 "dari": {k: float(order.get(k) or 0) for k in ("grand_total", "ppn_amount")},
                 "jadi": {k: float(harga[k]) for k in ("grand_total", "ppn_amount")},
                 "harga_berlaku": await ksr.nilai_barang_kurang(order, {pid: kurang})})
    catatan = niat["minta"]["catatan"]
    tulis = {"$set": {**{k: harga[k] for k in ("items", *HARGA)}, "dpp_nilai_lain": harga.get("dpp_nilai_lain", False),
                      "effective_rate": harga.get("effective_rate", harga["ppn_rate"]), "approval_amount": harga["grand_total"]},
             "$push": {"timeline": {
                 "event": "qty_adjusted", "label": "Qty disesuaikan via eskalasi gudang", "actor": niat["pelaku"]["name"], "at": niat["waktu"],
                 "putusan_id": niat["putusan_id"], "grand_total_before": order.get("grand_total"), "grand_total_after": harga["grand_total"],
                 "note": f"{task.get('product_name', pid)}: {niat['asal']:g} → {jumlah:g} (roll dilepas {lepas:g}). {catatan}".strip()}}}
    return niat, tulis, order


async def _tidak_di_jalan(order: Dict[str, Any], task: Dict[str, Any], pegang: List[Dict[str, Any]], jumlah: float) -> None:
    """Roll tugas ini yang sedang di jalan antar gudang tidak bisa dilepas, jadi jumlahnya belum bisa turun di bawahnya: pesanannya akan tetap memegang
    lebih dari yang dipesan. Aturan dan kalimatnya sama dengan Ubah pesanan (`ubah_sebagian.batas`)."""
    from dataclasses import replace
    from services import ubah_sebagian as us
    siap = await us.baca(order)
    jalan = {p["roll_id"]: (task["product_id"], p["qty"]) for p in pegang if p["roll_id"] in siap.jalan}
    if not jalan:
        return
    ini = [replace(t, beku=False, kendala=0.0, diambil=round(max(float(task.get("picked_qty") or 0), t.keluar), 2)) for t in siap.tugas if t.id == task["id"]]
    h = us.batas(us.Siap(tugas=ini, tetap=siap.tetap, jalan=jalan), task["product_id"], task.get("product_name") or "Barang ini", task.get("unit") or "", 1.0, float(jumlah))
    if h and h["code"] == "roll_di_jalan":
        raise HTTPException(status_code=409, detail=h)


async def _pegangan(order_id: str, product_id: Any, warehouse_id: Any) -> List[Dict[str, Any]]:
    """Roll (atau potongannya) yang dipegang pesanan ini di gudang itu: {roll_id, qty, owner, utuh}."""
    out = []
    async for r in db.inventory_rolls.find({"product_id": product_id, "warehouse_id": warehouse_id, "$or": [
            {"reserved_ref.id": order_id}, {"length_reservations.ref.id": order_id}]}, {"_id": 0}):
        out.append({"roll_id": r["id"], "qty": _terikat(r, order_id), "owner": r.get("owner_entity_id"),
                    "utuh": (r.get("reserved_ref") or {}).get("id") == order_id})
    return out


def _terikat(roll: Dict[str, Any], order_id: str) -> float:
    if (roll.get("reserved_ref") or {}).get("id") == order_id:
        return round(float(roll.get("length_remaining") or 0), 2)
    return round(sum(float(x["qty"]) for x in roll.get("length_reservations") or [] if (x.get("ref") or {}).get("id") == order_id), 2)


# ── 2 dan 3. Klaim, lalu pesanan ────────────────────────────────────────────────────────────────────────────────────
async def _mulai(task: Dict[str, Any], minta: Dict[str, Any], actor: Dict[str, Any]) -> Dict[str, Any]:
    niat, tulis, order = await _susun(task, minta, actor)
    # T-01 — hanya satu pemanggil yang lolos
    milik = await db[COLL].find_one_and_update(
        {"id": task["id"], "status": "escalated", "escalation": {"$exists": True}, "escalation.status": {"$nin": list(TUTUP)},
         saga.LOCK: {"$exists": False}},
        {"$set": {"escalation.status": "resolving", "escalation.resolving_at": now_iso(),
                  saga.LOCK: saga.kunci_baru(AKSI, actor.get("name", ""), niat)}},
        projection={"_id": 0}, return_document=ReturnDocument.AFTER)
    if not milik:
        raise HTTPException(status_code=409, detail=PESAN_LAIN)
    pegangan.pegang_kunci(COLL, milik)   # G7-T — didetakkan, dan berhenti menulis bila sudah diteruskan proses lain
    if tulis:
        try:
            await _turunkan_pesanan(order, milik, tulis)
        except Exception:
            if not await _berlaku(milik):
                await _kembali_menunggu(milik)
            raise
    return await _jaga(milik)


async def _turunkan_pesanan(order: Dict[str, Any], task: Dict[str, Any], tulis: Dict[str, Any]) -> None:
    kena = {"id": order["id"]}
    isi = {**tulis["$set"], "updated_at": now_iso()}
    if any(a.get("id") == task.get("allocation_id") for a in order.get("allocations") or []) and task.get("allocation_id"):
        kena["allocations.id"] = task["allocation_id"]
        isi["allocations.$.quantity"] = task[saga.LOCK]["niat"]["minta"]["jumlah"]
    if not (await pintu_status.tulis("sales_orders", kena, {**tulis, "$set": isi}, aktor=task[saga.LOCK]["niat"]["pelaku"])).matched_count:
        raise HTTPException(status_code=409, detail="Pesanannya baru saja berubah. Muat ulang layar lalu putuskan lagi.")


# ── 4. Tuntaskan ────────────────────────────────────────────────────────────────────────────────────────────────────
async def _jaga(task: Dict[str, Any]) -> Dict[str, Any]:
    """`_tuntaskan`; gagal di tengah → kuncinya tertinggal dengan sebabnya (Kunci Saga, tombol Lanjutkan). Yang belum mengubah
    apa pun kembali menunggu keputusan."""
    try:
        return await _tuntaskan(task)
    except Exception as exc:
        if await _berlaku(task):
            await saga.mark_failed(COLL, task["id"], str(getattr(exc, "detail", exc)))
        else:
            await _kembali_menunggu(task)
        raise


async def _tuntaskan(task: Dict[str, Any]) -> Dict[str, Any]:
    from dependencies import audit
    from services.fulfillment_status import recompute_so_status
    n, oid = task[saga.LOCK]["niat"], task.get("order_id") or ""
    if n["kurang"]:
        await _lepas_roll(task, n)
        await _nota(task, n)
        # G2-fix (tinjauan akhir uang M-2) — nilai pesanan berubah → jadwal tagihan & kode bayar disegarkan
        from services import billing_schedule_service as bss
        await bss.kait_aman("qty disesuaikan eskalasi gudang", bss.on_order_changed, oid, n["pelaku"])
    await _tutup_tugas(task, n)
    status = await recompute_so_status(oid) if oid else ""
    # Barangnya belum terkirim sama sekali dan pesanannya masih berjalan → jumlahnya hanya disesuaikan, bukan "Ditutup, kurang …".
    if n.get("khusus") and (status in ("shipped", "done") or await db[COLL].find_one(
            {"order_id": oid, "product_id": task["product_id"], "flow_type": "outbound", "shipped_qty": {"$gt": EPS}}, {"_id": 1})):
        from services.special_order_tutup_sisa import catat_ditutup
        order = await db.sales_orders.find_one({"id": oid}, {"_id": 0})
        lid = next((a.get("line_id") for a in order.get("allocations") or [] if a.get("id") == task.get("allocation_id")), "") or task["product_id"]
        await catat_ditutup(order, {lid: n["kurang"]}, n["pelaku"]["name"],
                            n["minta"]["catatan"], rujukan=n["putusan_id"])
    await audit(n["pelaku"]["name"], "outbound_escalation_resolved", "wms_task", task["id"], {
        "adjusted_qty": n["minta"]["jumlah"], "resolution_notes": n["minta"]["catatan"], "status": n["status"]})
    if n["kurang"]:
        await _kabari_sales(task, n)
        if status == "shipped":
            from services.so_delivery_service import complete_if_all_pod
            await complete_if_all_pod(oid, n["pelaku"]["name"])
    await saga.release(COLL, task["id"], task[saga.LOCK]["token"])
    return await _tugas(task["id"])


async def _kabari_sales(task: Dict[str, Any], n: Dict[str, Any]) -> None:
    """PP-27 (PG-031) — sales memberi tahu tokonya: apa yang kurang, berapa jadinya, dan alasannya. Sekali per putusan."""
    from core_utils import rupiah
    from services import so_override_service as mesin
    order = await db.sales_orders.find_one({"id": task["order_id"]}, {"_id": 0}) or {}
    judul = f"{order.get('number') or ''}: {task.get('product_name') or 'barang'} kurang di gudang"
    if await db.notifications.find_one({"title": judul, "ref": n["putusan_id"]}, {"_id": 1}):
        return
    satuan = task.get("unit") or ""
    try:
        await mesin.notify_sales(order, n["pelaku"], judul, (
            f"{n['asal']:g} menjadi {n['minta']['jumlah']:g} {satuan}, nilai pesanan {rupiah(n['dari']['grand_total'])} menjadi {rupiah(n['jadi']['grand_total'])}. "
            f"Alasan: {n['minta']['catatan']}. Beri tahu tokonya."), ref=n["putusan_id"])
    except Exception as exc:  # noqa: BLE001 — kabar tidak membatalkan putusannya
        logger.warning("[PP-27] kabar barang kurang %s gagal: %s", order.get("number"), exc)


async def _lepas_roll(task: Dict[str, Any], n: Dict[str, Any]) -> None:
    """Roll cadangan yang belum disentuh dilepas sebanyak yang kurang; yang sudah terlepas sebelum prosesnya mati tidak dihitung lagi."""
    if (task[saga.LOCK].get("langkah") or {}).get("roll_dilepas"):
        return
    from services import roll_service as rs
    oid, pid, wid = task["order_id"], task["product_id"], task["warehouse_id"]
    if task[saga.LOCK].get("sejak"):
        n = {**n, "kurang": round(n["kurang"] - await _rapikan_terlepas(task, n), 2)}
    if n["kurang"] > EPS:
        await rs.release_order_rolls_partial(oid, pid, wid, n["kurang"], exclude_roll_ids=n["tetap"], putusan_id=n["putusan_id"])
    if task[saga.LOCK].get("sejak"):
        for owner in {p["owner"] for p in n["pegang"]}:
            await rs.rebuild_balance(pid, wid, owner)
    await saga.catat(COLL, task, roll_dilepas=True)


async def _rapikan_terlepas(task: Dict[str, Any], n: Dict[str, Any]) -> float:
    """Diteruskan: → jumlah yang sudah terlepas. Catatan mutasi dan penanda potong yang belum sempat tertulis dilengkapi."""
    from services import roll_service as rs
    oid, total = task["order_id"], 0.0
    for p in n["pegang"]:
        r = await db.inventory_rolls.find_one({"id": p["roll_id"]}, {"_id": 0}) or {}
        lepas = round(p["qty"] - _terikat(r, oid), 2)
        if lepas <= EPS:
            continue
        total = round(total + lepas, 2)
        if not p["utuh"]:
            continue
        potong = next((x for x in r.get("length_reservations") or [] if (x.get("ref") or {}).get("id") == oid), None)
        if potong:
            await rs.tautkan_potong(oid, r["id"], potong["id"], potong["qty"])
        if not await db.inventory_movements.find_one({"source_document": oid, "roll_id": r["id"], "movement_type": "release_reservation",
                                                      "putusan_id": n["putusan_id"]}, {"_id": 1}):
            await rs.catat_lepas_sebagian(r, lepas, oid, n["putusan_id"])
    return total


async def _nota(task: Dict[str, Any], n: Dict[str, Any]) -> None:
    """Berfaktur → nota selisih; harganya sudah dikoreksi lewat nota → bagian koreksi untuk barang yang kurang ikut ditarik."""
    order = await db.sales_orders.find_one({"id": task["order_id"]}, {"_id": 0})
    if n["faktur"] and abs(n["dari"]["grand_total"] - n["jadi"]["grand_total"]) > EPS:
        from services import permintaan_perubahan_service as pps
        await pps.nota_barang_kurang({**order, **n["dari"]}, n["jadi"], {**task, "quantity": n["asal"]}, n["minta"]["jumlah"], n["faktur"],
                                     n["pelaku"], n["minta"]["catatan"], note_id=f"cn_{n['putusan_id']}")
    if n["harga_berlaku"]:
        await ksr.susulkan_barang_kurang(task["order_id"], n["harga_berlaku"], f"cn_{n['putusan_id']}_harga",
                                         f"{task.get('product_name') or 'Barang'} kurang {n['kurang']:g} saat diambil di gudang", n["pelaku"])
    from services import ar_receipt_service as ars   # P1-F — nilai pesanannya turun: kelebihan uang mukanya menjadi titipan pelanggan
    await ars.kelebihan_harga_turun_ke_titipan(task["order_id"], n["pelaku"], {"id": n["putusan_id"], "reason_label": "barang kurang di gudang"})


async def _tutup_tugas(task: Dict[str, Any], n: Dict[str, Any]) -> None:
    kini = await _tugas(task["id"])
    kendala = {k: v for k, v in (kini.get("escalation") or {}).items() if k != "resolving_at"}
    if kendala.get("putusan_id") == n["putusan_id"] or kini.get("status") != "escalated":   # sudah, atau tugasnya ditutup di sela itu
        return
    # FIX-3b (STM-OUT-2) — CAS: status masih `escalated` dan kuncinya masih milik putusan ini
    if not await ots.transition(
            task["id"], "resolve_escalation", n["status"], actor_name=n["pelaku"]["name"], extra_filter={f"{saga.LOCK}.token": task[saga.LOCK]["token"]},
            set_fields={**({} if n["minta"]["jumlah"] is None else {"quantity": n["minta"]["jumlah"]}), "escalation": {
                **kendala, "status": "resolved", "putusan_id": n["putusan_id"], "resolved_by": n["pelaku"]["name"], "resolved_at": now_iso(),
                "resolution_notes": n["minta"]["catatan"]}},
            note=n["minta"]["catatan"] or "eskalasi diputus", prev_status="escalated"):
        raise HTTPException(status_code=409, detail="Tugas ini baru saja berubah status. Muat ulang layar.")
