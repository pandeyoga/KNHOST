"""G1-H — kebutuhan persetujuan PO, dinilai dari isi PO yang AKHIRNYA dipakai: jenjang Aturan Persetujuan menurut nilainya, dan
penyimpangan harga terhadap daftar harga pemasok.

Satu penilai untuk PO dari PR, PO dari penawaran, dan revisi PO. Harga atau jumlah yang berubah sesudah dinilai membuat PO
bernilai besar lahir tanpa persetujuan; karena itu semua harga harus sudah final sebelum `nilai` dipanggil."""
from __future__ import annotations

from typing import Any, Dict, List, Optional

from services.config_service import build_approval_chain, get_effective_settings

MENUNGGU = "waiting_approval"


async def batas_penyimpangan(entity_id: str) -> float:
    """Kenaikan harga (persen) yang masih berlaku tanpa persetujuan. Isi 0 dibaca sebagai bawaannya, sesuai penjelasan pengaturannya."""
    from config_registry import default_of
    isi = (await get_effective_settings(entity_id)).get("purchasing") or {}
    return float(isi.get("price_deviation_approval_percent") or default_of("purchasing.price_deviation_approval_percent"))


async def nilai(entity_id: str, total_amount: float, supplier_id: str, items: List[Dict[str, Any]], *,
                periksa_harga: bool = True) -> Dict[str, Any]:
    """`{approval_chain, needs_approval, required_role, approval_reason, price_deviation}`. `periksa_harga=False`: harganya hasil
    penawaran yang dimenangkan, jadi tidak dibandingkan dengan daftar harga."""
    from services.supplier_service import assess_price_deviation

    appr = await build_approval_chain("purchase_order", total_amount, entity_id)
    chain, perlu, alasan = appr["approval_chain"], appr["requires_approval"], "amount_threshold" if appr["requires_approval"] else ""
    batas = await batas_penyimpangan(entity_id)
    deviasi = await assess_price_deviation(supplier_id, items, batas) if supplier_id and periksa_harga else \
        {"flagged": False, "threshold_pct": batas, "max_deviation_pct": 0.0, "items": []}
    if deviasi["flagged"]:
        if not chain:
            chain = (await build_approval_chain("purchase_order", total_amount, entity_id, force_level1_role="manager"))["approval_chain"]
        perlu, alasan = True, "+".join(x for x in (alasan, "price_deviation") if x)
    return {"approval_chain": chain, "needs_approval": perlu, "approval_reason": alasan, "price_deviation": deviasi,
            "required_role": (chain[0]["required_role"] if chain else "manager") if perlu else appr["required_role"]}


def potret(po: Dict[str, Any]) -> Dict[str, Any]:
    """Isi PO sebelum diubah, disimpan di riwayat amandemennya."""
    return {"version": int(po.get("version", 1) or 1), "supplier_id": po.get("supplier_id", ""), "supplier_name": po.get("supplier_name", ""),
            "warehouse_name": po.get("warehouse_name", ""), "expected_delivery_date": po.get("expected_delivery_date", ""), "notes": po.get("notes", ""),
            "items": [{"sku": it.get("sku"), "product_name": it.get("product_name"), "quantity": it.get("quantity"), "unit": it.get("unit"),
                       "price": it.get("price"), "received_qty": it.get("received_qty", 0)} for it in po.get("items") or []],
            "total_amount": po.get("total_amount", 0), "grand_total": po.get("grand_total", 0), "status_before": po.get("status")}


def yang_berlaku(po: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """Isi terakhir yang sudah disetujui, atau yang memang berlaku tanpa persetujuan. None = PO ini belum pernah berlaku. Selama PO
    menunggu persetujuan, isinya sekarang belum berlaku: yang berlaku adalah potret sebelum perubahan yang membuatnya menunggu."""
    if po.get("status") != MENUNGGU:
        return potret(po)
    lama = next((p for p in ((a.get("snapshot_before") or {}) for a in reversed(po.get("amendments") or []))
                 if p.get("status_before") != MENUNGGU), {})
    return lama if lama.get("status_before") else None


def jumlah_berlaku(po: Dict[str, Any]) -> Dict[str, float]:
    """SKU → jumlah di isi yang berlaku."""
    return {i.get("sku"): float(i.get("quantity") or 0) for i in (yang_berlaku(po) or po).get("items") or []}


def _isi(dok: Dict[str, Any]) -> tuple:
    """Yang disetujui orang: barang, jumlah, satuan, harga, dan nilainya. Tanggal, gudang, dan catatan tidak termasuk."""
    return (sorted((str(i.get("sku") or ""), round(float(i.get("quantity") or 0), 3), str(i.get("unit") or "").strip().lower(),
                    round(float(i.get("price") or 0), 2)) for i in dok.get("items") or []),
            round(float(dok.get("total_amount") or 0), 2), round(float(dok.get("grand_total") or 0), 2))


def _dikembalikan(baru: Dict[str, Any], berlaku: Optional[Dict[str, Any]]) -> bool:
    if not berlaku:
        return False
    pemasok = "supplier_id" if "supplier_id" in berlaku else "supplier_name"   # potret lama hanya menyimpan namanya
    return (baru.get(pemasok) or "") == (berlaku.get(pemasok) or "") and _isi(baru) == _isi(berlaku)


async def nilai_perubahan(po: Dict[str, Any], baru: Dict[str, Any], entity_id: str) -> Dict[str, Any]:
    """`nilai` untuk PO yang diubah menjadi `baru` {supplier_id, supplier_name, items, total_amount, grand_total}.

    * Baris yang barangnya sudah diterima lalu jumlahnya diturunkan ke yang diterima selalu butuh persetujuan, berapa pun nilainya
      (G3 V3-PO-02), dibandingkan dengan isi yang berlaku.
    * PO yang masih menunggu persetujuan tetap menunggu apa pun perubahan susulannya, kecuali isinya dikembalikan ke yang berlaku.
      Dulu pembandingnya versi terakhir, jadi mengubah catatan saja menghapus persetujuan yang belum diberikan."""
    appr = await nilai(entity_id, baru["total_amount"], baru["supplier_id"], baru["items"])
    alasan = [x for x in appr["approval_reason"].split("+") if x]
    dulu = jumlah_berlaku(po)
    for i in baru["items"]:
        terima, jumlah = float(i.get("received_qty") or 0), float(i.get("quantity") or 0)
        if terima > 0 and abs(jumlah - terima) <= 0.001 and abs(jumlah - dulu.get(i.get("sku"), 0)) > 0.001:
            alasan.append("qty_to_received")
    tertunda = po.get("status") == MENUNGGU and not _dikembalikan(baru, yang_berlaku(po))
    if tertunda:
        alasan += str(po.get("approval_reason") or "").split("+")
    alasan = list(dict.fromkeys(x for x in alasan if x))
    if (alasan or tertunda) and not appr["needs_approval"]:
        paksa = await build_approval_chain("purchase_order", baru["total_amount"], entity_id, force_level1_role="manager")
        appr.update(needs_approval=True, approval_chain=paksa["approval_chain"], required_role=paksa["required_role"] or "manager")
    return {**appr, "approval_reason": "+".join(alasan)}


def kolom(appr: Dict[str, Any], total_amount: float) -> Dict[str, Any]:
    """Isian persetujuan PO yang baru lahir."""
    perlu, chain = appr["needs_approval"], appr["approval_chain"]
    return {"status": "waiting_approval" if perlu else "pending", "approval_required": perlu, "required_approval_role": appr["required_role"],
            "approval_status": "pending" if perlu else "not_required", "approval_chain": chain,
            "approval_level_current": chain[0]["level"] if perlu and chain else 0, "approval_levels_total": len(chain),
            "approval_amount": total_amount, "approval_reason": appr["approval_reason"], "price_deviation": appr["price_deviation"]}
