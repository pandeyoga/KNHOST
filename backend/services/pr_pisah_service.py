"""G1-H — keluarkan sebagian baris satu PR ke PR baru; baris lainnya tetap berjalan di PR asalnya.

Dipakai bila satu PR memuat barang sebuah pesanan khusus bersama barang lain dan hanya barang pesanan itu yang diputus: jalurnya
diganti, dokumennya dibatalkan, atau dibeli dari pesanannya. Dulu seluruh PR ikut batal atau ikut disetujui.

Yang dipindah hanya jumlah yang belum dibeli; yang sudah menjadi PO tetap tercatat di PR asal. Pembuat PR baru = pembuat asalnya,
supaya aturan "pengaju bukan pemutus" tidak berubah. PR asal terkunci selama dipisah dan niatnya tersimpan: proses yang mati di
tengah diteruskan `lanjutkan` dengan nomor PR yang sama."""
from __future__ import annotations

from copy import deepcopy
from typing import Any, Dict, Iterable, List, Optional, Tuple

from core_utils import new_id, now_iso, safe_doc, timeline_entry
from db import db
from services import atomic_claim as saga
from services import line_scope, pintu_status, pr_persetujuan
from services import material_reservation_service as cadangan
from services.doc_events import catat_dibuat
from services.pr_sourcing_service import EPS, compute_realization, ensure_line_shape
from services.purchase_requisition_service import PR_TERMINAL, next_pr_number

AKSI = "pr_pisah_baris"


def _belah(pr: Dict[str, Any], line_nos: Iterable[int]) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    """(baris yang tinggal, baris yang pindah). Baris yang sudah dibeli sebagian: hanya sisanya yang pindah."""
    pilih, tinggal, pindah = {int(x) for x in line_nos}, [], []
    for it in deepcopy(pr.get("items") or []):
        sisa = round(float(it.get("quantity") or 0) - float(it.get("realized_qty") or 0), 3)
        if int(it.get("line_no") or 0) not in pilih or sisa <= EPS:
            tinggal.append(it)
        elif float(it.get("realized_qty") or 0) <= EPS:
            pindah.append(it)
        else:
            baru = {**deepcopy(it), "realized_qty": 0.0, "realizations": []}
            tinggal.append(_berjumlah(it, round(float(it["quantity"]) - sisa, 3)))
            pindah.append(_berjumlah(baru, sisa))
    return tinggal, pindah


def _berjumlah(it: Dict[str, Any], jumlah: float) -> Dict[str, Any]:
    lama = float(it.get("quantity") or 0)
    for k, angka in (("quantity_base", 3), ("order_qty", 3), ("extra_qty", 3)):
        if it.get(k) is not None and lama > 0:
            it[k] = round(float(it[k]) * jumlah / lama, angka)
    if it.get("qty_rolls") not in (None, "") and lama > 0:
        it["qty_rolls"] = int(round(int(it["qty_rolls"]) * jumlah / lama))
    it["quantity"], it["subtotal"] = jumlah, round(jumlah * float(it.get("est_price") or 0), 2)
    return it


def _kepala(pr: Dict[str, Any], items: List[Dict[str, Any]]) -> Dict[str, Any]:
    """Isian PR yang diturunkan dari barisnya."""
    ringkas = compute_realization({"items": items})
    jalur = pr.get("restock_route") or {}
    produk = {i.get("product_id") for i in items}
    hidup = [r for i in items for r in i.get("realizations") or [] if not r.get("voided")]
    return {"items": items, "total_est_amount": round(sum(float(i.get("subtotal") or 0) for i in items), 2),
            "line_codes": line_scope.codes_from_items(items), "realization": ringkas, "realization_status": ringkas["realization_status"],
            "po_ids": sorted({r["ref_id"] for r in hidup if r.get("type") == "purchase_order"}),
            "makloon_order_ids": sorted({r["ref_id"] for r in hidup if r.get("type") == "makloon_order"}),
            "over_need": [x for x in pr.get("over_need") or [] if x.get("product_id") in produk],   # alasan membeli lebih ikut barangnya
            **({"restock_route": {**jalur, "routes": [r for r in jalur.get("routes") or [] if r.get("product_id") in produk]}} if jalur else {})}


async def pisahkan(pr: Dict[str, Any], line_nos: Iterable[int], isian: Dict[str, Any], *, actor_name: str, alasan: str,
                   batal: bool = False) -> Optional[Dict[str, Any]]:
    """PR baru berisi baris itu (`isian` = kolom tambahannya, mis. tautan ke barang pesanannya). `batal`: PR barunya langsung
    lahir batal. None = tidak ada jumlah yang masih bisa dipindah."""
    lk = await saga.claim_tunggu("purchase_requisitions", pr["id"], AKSI, precondition={"status": {"$nin": list(PR_TERMINAL)}},
                                 actor=actor_name, niat={"baris": [int(x) for x in line_nos], "isian": isian, "alasan": alasan, "batal": batal,
                                                         "id": new_id("pr"), "nomor": await next_pr_number(pr.get("entity_id") or None)})
    try:
        ensure_line_shape(lk)
        if not _belah(lk, line_nos)[1]:
            await saga.release("purchase_requisitions", pr["id"], lk[saga.LOCK]["token"])
            return None
        return await _tulis(lk)
    except Exception as exc:   # yang sudah tertulis diteruskan pelanjutnya, bukan diulang dengan nomor lain
        await saga.mark_failed("purchase_requisitions", pr["id"], str(getattr(exc, "detail", None) or exc))
        raise


async def _tulis(lk: Dict[str, Any]) -> Dict[str, Any]:
    from services.special_order_beli import kepala_pesanan
    kunci = lk.pop(saga.LOCK)
    niat, oleh, kini = kunci["niat"], kunci.get("by") or "Sistem", now_iso()
    ensure_line_shape(lk)
    tinggal, pindah = _belah(lk, niat["baris"])
    # Kedua PR tetap diputus seperti permintaan asalnya: memecahnya tidak menurunkan syarat persetujuan. Yang batal tidak dihitung.
    asal = {} if niat["batal"] else {"approval_amount": pr_persetujuan.nilai(lk)}
    ada = await db.purchase_requisitions.find_one({"id": niat["id"]}, {"_id": 0})
    if not ada:
        baris = [{**it, "line_no": n} for n, it in enumerate(pindah, start=1)]
        ada = {**lk, **_kepala(lk, baris), **asal, "id": niat["id"], "number": niat["nomor"], "po_id": "", "po_number": "",
               "split_from": {"id": lk["id"], "number": lk.get("number", "")}, "created_at": kini, "updated_at": kini, "refs": [], "split_to": [],
               "timeline": [timeline_entry("split", f"Dipisah dari {lk.get('number')}", oleh, niat["alasan"])], **niat["isian"]}
        if niat["batal"]:
            ada.update({"status": "cancelled", "cancel_reason": niat["alasan"][:500], "cancelled_by": oleh, "cancelled_at": kini})
        await db.purchase_requisitions.insert_one(dict(ada))
    await catat_dibuat("purchase_requisitions", ada, oleh)   # bisa lahir langsung batal; pemisahnya bukan pembuat PR asalnya
    makloon = lk.get("status") in ("approved", "converted") and any(i.get("fulfillment_mode") == "makloon" for i in [*lk["items"], *ada["items"]])
    if not any(x["id"] == ada["id"] for x in lk.get("split_to") or []):   # diteruskan: baris asalnya sudah dikurangi sebelum terputus
        isi = {**_kepala(lk, tinggal), **asal, **await kepala_pesanan({**lk, "items": tinggal}), "updated_at": kini}
        if lk.get("status") == "approved" and isi["realization_status"] == "realized":
            isi.update({"status": "converted", "converted_at": lk.get("converted_at") or kini})
        nama = ", ".join(dict.fromkeys(i.get("sku") or i.get("product_name") or "barang" for i in pindah)) or "Baris"
        catatan = timeline_entry("split", f"{nama} {'dikeluarkan dan dibatalkan' if niat['batal'] else 'dipisah'} lewat {ada['number']}", oleh, niat["alasan"])
        await pintu_status.tulis("purchase_requisitions", {"id": lk["id"], f"{saga.LOCK}.token": kunci["token"]}, {"$set": isi, "$push": {
            "timeline": catatan, "split_to": {"id": ada["id"], "number": ada["number"]}}}, aktor=oleh)
    if makloon:   # cadangan bahan dihitung ulang dari baris yang tinggal
        await cadangan.release(lk["id"], f"baris dipisah ke {ada['number']}", oleh)
        await cadangan.reserve_for_pr(lk["id"], oleh)
        if not niat["batal"]:
            await cadangan.reserve_for_pr(ada["id"], oleh)
    await saga.release("purchase_requisitions", lk["id"], kunci["token"])
    return safe_doc(ada)


async def lanjutkan(doc: Dict[str, Any], _aktor: Dict[str, Any]) -> Dict[str, Any]:
    """G7-T — pemisahan yang prosesnya mati: diteruskan dari awal dengan PR baru yang sama."""
    from services.niat import ambil_kunci
    return await _tulis(await ambil_kunci("purchase_requisitions", doc, AKSI))
