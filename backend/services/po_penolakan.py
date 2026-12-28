"""G1-H — akibat menolak PO yang menunggu persetujuan.

* Yang ditolak PERUBAHANNYA: PO kembali ke isi terakhir yang disetujui (`isi_berlaku`, disalin utuh saat perubahannya mulai
  menunggu); statusnya dihitung lagi dari barang yang sudah diterima.
* PO yang belum pernah berlaku tetapi barangnya telanjur datang: ditutup sebatas yang sudah diterima. Yang diterima bisa ditagih
  atau diretur, sisanya tidak diterima lagi.
* PO yang belum pernah berlaku dan belum ada barangnya: Ditolak.

PO lama yang telanjur "Ditolak" dengan barang diterima memakai jalan yang sama lewat `lanjutkan`.

G7-T3 — ketiga hasilnya ditulis bersama kunci berniat `po_penolakan`; PR, izin membeli lebih, tugas terima barang, dan janji ke
pesanan menyusul di `_akibat`, yang diteruskan penyapu bila prosesnya mati."""
from __future__ import annotations

from typing import Any, Dict, List, Optional

from fastapi import HTTPException

from core_utils import now_iso, safe_doc, timeline_entry
from db import db
from services import niat, pintu_status
from services.atomic_claim import LOCK, kunci_baru, tolak_kalah
from services.po_persetujuan import KOLOM_BAYAR, KOLOM_ISI, MENUNGGU, potret, potret_berlaku

#: Dicatat dari kenyataan (penerimaan, retur) atau penanda baris, jadi tidak ikut mundur bersama isi PO-nya.
KENYATAAN = ("received_qty", "received_rolls", "returned_qty", "replaced_qty", "line_id")
BEDA_RP = 1.0
AKSI = "po_penolakan"


def _angka(x: Any) -> float:
    return float(x or 0)


#: Sebutan di riwayat PO dan di catatan realisasi PR-nya.
KEMBALI = "Perubahan ditolak, kembali ke isi yang disetujui"


def ada_diterima(po: Dict[str, Any]) -> bool:
    return any(_angka(i.get("received_qty")) > 0 for i in po.get("items") or [])


async def _hitung(po: Dict[str, Any], items: List[Dict[str, Any]]) -> Dict[str, Any]:
    """Nilai PO untuk `items`, dengan diskon, pajak, dan potret aturan pajak PO itu sendiri."""
    from services.config_service import compute_order_pricing
    from services.harga_beli import dasar_ppn
    from services.po_pricing import DISKON_DISEPAKATI
    from services.supplier_service import ppn_mode_of
    from services.tax_config_service import potret_dokumen
    h = await compute_order_pricing(items, po.get("entity_id"), po.get("order_discount_percent") or 0, cfg_section="purchasing",
                                    tax_override=po.get("tax_mode") or "", ppn_mode_override=ppn_mode_of(dasar_ppn(po)),
                                    snapshot=potret_dokumen(po), settings=DISKON_DISEPAKATI)
    return {k: h[k] for k in ("items", "total_amount", "items_discount_total", "order_discount_percent", "order_discount_amount", "discount_total",
                              "net_subtotal", "dpp", "ppn_rate", "ppn_mode", "is_pkp", "ppn_amount", "tax_snapshot", "grand_total")}


async def _susun_ulang(po: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """Isi yang berlaku dari potret ringkas di riwayat revisi (perubahan sebelum `isi_berlaku` ada). None = belum pernah berlaku,
    atau hasil susunannya tidak sama nilainya dengan yang dulu disetujui, jadi tidak ditebak."""
    from services import uom_rules_service as uomr
    lama = potret_berlaku(po)
    if not lama:
        return None
    pemasok = "supplier_id" if "supplier_id" in lama else "supplier_name"
    if (lama.get(pemasok) or "") != (po.get(pemasok) or "") or (lama.get("warehouse_name") or "") != (po.get("warehouse_name") or ""):
        return None
    kini, mesin, items = {i.get("sku"): i for i in po.get("items") or []}, await uomr.load_engine(po.get("entity_id") or ""), []
    for b in lama.get("items") or []:
        produk = await db.products.find_one({"id": (kini.get(b.get("sku")) or {}).get("product_id")} if b.get("sku") in kini else {"sku": b.get("sku")}, {"_id": 0})
        if not produk:
            return None
        dasar = kini.get(b["sku"]) or {"product_id": produk["id"], "sku": produk.get("sku"), "product_name": produk.get("name", ""),
                                       "base_unit": produk.get("base_unit", "meter"), "discount_percent": 0.0}
        satuan = b.get("unit") or produk.get("base_unit", "meter")
        try:   # U1 — jumlah dasar dan jejak satuannya ikut jumlah yang dikembalikan
            jumlah = await uomr.isian_dasar(produk, b.get("quantity"), satuan, lama=dasar, engine=mesin, context="purchase_order")
        except uomr.UomRuleError:
            jumlah = {"quantity_base": _angka(b.get("quantity")), "uom_trail": {}}
        items.append({**dasar, "quantity": _angka(b.get("quantity")), "unit": satuan, "price": _angka(b.get("price")), **jumlah})
    h = await _hitung(po, items)
    if any(abs(_angka(h[k]) - _angka(lama.get(k))) > BEDA_RP for k in ("total_amount", "grand_total")):
        return None
    return {**h, "expected_delivery_date": lama.get("expected_delivery_date") or "", "notes": lama.get("notes") or "", "approval_required": False,
            "approval_status": "approved" if po.get("approved_by") else "not_required", "approval_chain": [], "approval_level_current": 0,
            "approval_levels_total": 0, "approval_amount": h["total_amount"], "approval_reason": ""}


async def _dengan_kenyataan(po: Dict[str, Any], isi: Dict[str, Any]) -> Dict[str, Any]:
    """`isi` + penerimaan dan retur yang tercatat sampai sekarang. Barang yang hanya ada di perubahan yang ditolak tetapi telanjur
    datang tetap menjadi baris, sebatas yang diterima."""
    kini = {i.get("product_id"): i for i in po.get("items") or []}
    items = [{**{k: v for k, v in i.items() if k not in KENYATAAN or k == "line_id"},
              **{k: kini[i["product_id"]][k] for k in KENYATAAN if k in kini.get(i.get("product_id"), {})}} for i in isi["items"]]
    for i in items:
        i.setdefault("received_qty", 0.0)
    ada = {i.get("product_id") for i in items}
    telanjur = [{**i, "quantity": _angka(i.get("received_qty")), "qty_rolls": i.get("received_rolls")}
                for p, i in kini.items() if p not in ada and _angka(i.get("received_qty")) > 0]
    if not telanjur:
        return {**isi, "items": items}
    return {**isi, **await _hitung({**po, **{k: isi[k] for k in ("order_discount_percent", "tax_mode", "tax_snapshot") if k in isi}}, items + telanjur)}


def _kunci(hasil: str, aktor: Dict[str, Any], jejak: Dict[str, Any]) -> Dict[str, Any]:
    return kunci_baru(AKSI, aktor["name"], {"hasil": hasil, "jejak": jejak, "pelaku": niat.pelaku(aktor)})


async def _kembalikan(po: Dict[str, Any], isi: Dict[str, Any], aktor: Dict[str, Any], *, jejak: Dict[str, Any]) -> Dict[str, Any]:
    from services.po_amendment_service import diff_po_items
    isi = await _dengan_kenyataan(po, isi)
    # Isian yang belum ada di PO saat disetujui (mis. catatan) dan baru muncul di perubahannya ikut dihapus.
    muncul = [k for k in KOLOM_ISI if k in po and k not in isi and k not in KOLOM_BAYAR] if po.get("isi_berlaku") else []
    versi, alasan = int(po.get("version") or 1) + 1, jejak["reason"]
    judul = KEMBALI
    revisi = {"version": versi, "reason": f"{judul}: {alasan}" if alasan else judul, "changes": diff_po_items(po.get("items") or [], isi["items"]),
              "snapshot_before": potret(po), "amended_by": jejak["by"], "amended_by_id": jejak.get("by_id", ""), "amended_at": now_iso(), "ditolak": True}
    if abs(_angka(po.get("grand_total")) - _angka(isi.get("grand_total"))) > 0.01:
        revisi["changes"].append({"field": "grand_total", "label": "Grand Total", "from": po.get("grand_total", 0), "to": isi["grand_total"]})
    updated = await pintu_status.ambil("purchase_orders", _syarat(po), {
        "$set": {**isi, LOCK: _kunci("dikembalikan", aktor, jejak), "status": "partial" if ada_diterima(isi) else "pending", "version": versi, "perubahan_ditolak": {**jejak, "version": versi},
                 "rejected_by": jejak["by"], "rejection_reason": alasan, "rejected_at": jejak["at"], "updated_at": now_iso(),
                 "outstanding": round(max(_angka(isi["grand_total"]) - _angka(po.get("amount_paid")) - _angka(po.get("returned_amount")), 0), 2)},
        "$unset": {k: "" for k in ("isi_berlaku", *muncul)},
        "$push": {"amendments": revisi, "timeline": timeline_entry("change_rejected", judul, aktor["name"], alasan)}}, aktor=aktor, catatan=f"{judul}: {alasan}")
    if not updated:
        await tolak_kalah("purchase_orders", po["id"])
    return updated


async def _akibat_kembali(po: Dict[str, Any], aktor: Dict[str, Any], jejak: Dict[str, Any]) -> None:
    from routers.purchase_orders import _create_inbound_tasks_for_po, _settle_after_revision
    from services import po_variance_task_service as pvt
    from services.pr_sourcing_service import hidupkan_realisasi_po, samakan_realisasi_po
    from services.special_order_beli import segarkan_tautan_po, tautkan_po
    from services.special_order_perkiraan import segarkan_dokumen
    await pvt.buka_lagi(po["id"], jejak["reason"])
    await _create_inbound_tasks_for_po(po)
    await hidupkan_realisasi_po(po["id"], actor_name=aktor["name"])
    await samakan_realisasi_po(po["id"], actor_name=aktor["name"], alasan=KEMBALI)
    if po.get("special_order_ids"):   # jumlah dan tautan di pesanan khususnya ikut kembali, lewat pintu yang sama dengan perubahan PO
        await segarkan_tautan_po(po["id"])
        await tautkan_po(po, "", aktor)
    await segarkan_dokumen(po)
    await _settle_after_revision(po["id"])


async def _tutup(po: Dict[str, Any], aktor: Dict[str, Any], *, jejak: Dict[str, Any]) -> Dict[str, Any]:
    from routers.purchase_orders_extra import short_close_po
    return await short_close_po(po, aktor, _sebab_tutup(jejak), syarat=_syarat(po), judul="Ditolak, ditutup sebatas yang sudah diterima",
                                isian={"approval_status": "rejected", "rejected_by": jejak["by"], "rejection_reason": jejak["reason"], "rejected_at": jejak["at"]},
                                kunci=_kunci("ditutup", aktor, jejak))


def _sebab_tutup(jejak: Dict[str, Any]) -> str:
    return f"PO ditolak: {jejak['reason']}" if jejak["reason"] else "PO ditolak"


async def _akibat_tutup(po: Dict[str, Any], aktor: Dict[str, Any], jejak: Dict[str, Any]) -> None:
    from routers.purchase_orders_extra import akibat_tutup
    from services import po_variance_task_service as pvt
    from services.pr_sourcing_service import hidupkan_realisasi_po, samakan_realisasi_po
    await pvt.buka_lagi(po["id"], jejak["reason"])   # ikut diputuskan bersama penutupannya
    await akibat_tutup(po, aktor, _sebab_tutup(jejak))
    await hidupkan_realisasi_po(po["id"], actor_name=aktor["name"])
    await samakan_realisasi_po(po["id"], actor_name=aktor["name"], alasan=jejak["reason"])


async def _tolak_saja(po: Dict[str, Any], aktor: Dict[str, Any], *, jejak: Dict[str, Any]) -> Dict[str, Any]:
    alasan = jejak["reason"]
    updated = await pintu_status.ambil("purchase_orders", _syarat(po), {
        "$set": {LOCK: _kunci("ditolak", aktor, jejak), "status": "rejected", "approval_status": "rejected", "rejected_by": jejak["by"], "rejection_reason": alasan, "rejected_at": jejak["at"],
                 "updated_at": now_iso()}, "$push": {"timeline": timeline_entry("rejected", "Ditolak", aktor["name"], alasan)}}, aktor=aktor, catatan=alasan)
    if not updated:
        await tolak_kalah("purchase_orders", po["id"])
    return updated


async def _akibat_tolak(po: Dict[str, Any], aktor: Dict[str, Any], jejak: Dict[str, Any]) -> None:
    from services.special_order_perkiraan import segarkan_dokumen
    from services.pr_sourcing_service import release_po_realizations, samakan_catatan_pesanan
    await release_po_realizations(po["id"], actor_name=aktor["name"], reason=jejak["reason"], event="ditolak")   # Audit UI tahap 2 (G4-12)
    await samakan_catatan_pesanan(po, actor_name=aktor["name"], event="ditolak")
    await segarkan_dokumen(po)   # G6-A — perkiraan pesanan khususnya dihitung ulang saat itu juga


async def _akibat(po: Dict[str, Any], n: Dict[str, Any]) -> None:
    """Semua yang mengikuti penolakan, dari PO yang statusnya sudah tertulis. Tiap langkahnya aman diulang."""
    from services.alokasi_pesanan import kedatangan_berubah
    await {"dikembalikan": _akibat_kembali, "ditutup": _akibat_tutup, "ditolak": _akibat_tolak}[n["hasil"]](po, n["pelaku"], n["jejak"])
    kini = await db.purchase_orders.find_one({"id": po["id"]}, {"_id": 0})
    await kedatangan_berubah(kini)   # G5-B — janji mengikuti isi yang sekarang
    from services.po_susun import sesudah_berubah
    await sesudah_berubah(kini, lama=po)   # PP-07


async def teruskan(doc: Dict[str, Any], actor: Dict[str, Any]) -> Any:
    """G7-T3 — pelanjut `po_penolakan`."""
    return await niat.teruskan("purchase_orders", doc, AKSI, _akibat)


def _syarat(po: Dict[str, Any]) -> Dict[str, Any]:
    """P20 DOC-03 — tolak dan setujui bersamaan, atau sesudah diubah: keputusan yang basi ditolak 409."""
    return {"id": po["id"], "status": po["status"], LOCK: {"$exists": False}, **{k: po[k] for k in ("approval_level_current", "version") if k in po}}


def _pesan(po: Dict[str, Any], hasil: str) -> str:
    from services.grir_service import po_status_label
    nomor, status = po.get("po_number") or "PO", po_status_label(po.get("status") or "")
    label = {"partial": "Diterima sebagian"}.get(po.get("status"), status[:1].upper() + status[1:])
    return {"dikembalikan": f"Perubahan {nomor} ditolak. PO kembali ke isi yang terakhir disetujui, statusnya {label}.",
            "ditutup": f"{nomor} ditolak. Barang yang sudah diterima tetap bisa ditagih atau diretur; sisanya tidak diterima lagi.",
            "ditolak": f"{nomor} ditolak."}[hasil]


async def _selesai(po: Dict[str, Any], hasil: str) -> Dict[str, Any]:
    tuntas = await niat.akibat("purchase_orders", po, _akibat)
    kini = await db.purchase_orders.find_one({"id": po["id"]}, {"_id": 0, LOCK: 0}) or {}
    return {**safe_doc(kini), "hasil_penolakan": hasil,
            "pesan": _pesan(kini, hasil) + ("" if tuntas else " Catatan di permintaan pembelian dan gudang menyusul beberapa menit lagi.")}


async def tolak(po: Dict[str, Any], aktor: Dict[str, Any], alasan: str) -> Dict[str, Any]:
    """Tolak PO yang menunggu persetujuan. Wewenangnya sudah diperiksa pemanggil. Mengembalikan PO + `pesan`."""
    jejak = {"by": aktor["name"], "by_id": aktor.get("id", ""), "at": now_iso(), "reason": (alasan or "").strip()}
    isi = po.get("isi_berlaku") or await _susun_ulang(po)
    if isi:
        return await _selesai(await _kembalikan(po, isi, aktor, jejak=jejak), "dikembalikan")
    if ada_diterima(po):
        return await _selesai(await _tutup(po, aktor, jejak=jejak), "ditutup")
    return await _selesai(await _tolak_saja(po, aktor, jejak=jejak), "ditolak")


async def _masih_dibutuhkan(po: Dict[str, Any]) -> bool:
    """False = sisa PO ini sudah dibeli lewat dokumen lain (atau PR-nya batal) sejak PO ini ditolak; menunggunya lagi berarti
    membeli dua kali."""
    ids = [x for x in [*(po.get("pr_ids") or []), po.get("pr_id"), po.get("source_pr_id")] if x]
    async for pr in db.purchase_requisitions.find({"$or": [{"items.realizations.ref_id": po["id"]}, {"id": {"$in": ids}}]}, {"_id": 0, "status": 1, "items": 1}):
        for it in pr.get("items") or []:
            dulu = [_angka(r.get("qty")) for r in it.get("realizations") or [] if r.get("ref_id") == po["id"] and r.get("voided")][-1:]
            if not dulu and po.get("source_rfq_id") and it.get("product_id") in {i.get("product_id") for i in po.get("items") or []}:
                dulu = [_angka(it.get("quantity"))]   # PO hasil RFQ lahir tanpa catatan di barisnya
            if dulu and (pr.get("status") not in ("approved", "converted") or
                         _angka(it.get("quantity")) - _angka(it.get("realized_qty")) + 0.001 < min(dulu[0], _angka(it.get("quantity")))):
                return False
    return True


async def lanjutkan(po: Dict[str, Any], aktor: Dict[str, Any]) -> Dict[str, Any]:
    """PO yang sudah berstatus Ditolak padahal barangnya sudah diterima (aturan lama) → akibat yang sama dengan `tolak`, atas nama
    penolak aslinya. Bukan persetujuan: isi yang ditolak tidak pernah berlaku."""
    if po.get("status") == MENUNGGU or po.get("status") != "rejected" or not ada_diterima(po):
        raise HTTPException(status_code=409, detail="Hanya PO yang ditolak dan barangnya sudah diterima yang bisa dilanjutkan.")
    jejak = {"by": po.get("rejected_by") or "", "at": po.get("rejected_at") or now_iso(), "reason": po.get("rejection_reason") or ""}
    isi = po.get("isi_berlaku") or await _susun_ulang(po)
    if isi and await _masih_dibutuhkan(po):
        return await _selesai(await _kembalikan(po, isi, aktor, jejak=jejak), "dikembalikan")
    return await _selesai(await _tutup(po, aktor, jejak=jejak), "ditutup")
