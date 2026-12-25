"""G1-H — kebutuhan persetujuan PO, dinilai dari isi PO yang AKHIRNYA dipakai: jenjang Aturan Persetujuan menurut nilainya, dan
penyimpangan harga terhadap daftar harga pemasok.

Satu penilai untuk PO dari PR, PO dari penawaran, dan revisi PO. Harga atau jumlah yang berubah sesudah dinilai membuat PO
bernilai besar lahir tanpa persetujuan; karena itu semua harga harus sudah final sebelum `nilai` dipanggil."""
from __future__ import annotations

from typing import Any, Dict, List

from services.config_service import build_approval_chain, get_effective_settings


async def nilai(entity_id: str, total_amount: float, supplier_id: str, items: List[Dict[str, Any]], *,
                periksa_harga: bool = True) -> Dict[str, Any]:
    """`{approval_chain, needs_approval, required_role, approval_reason, price_deviation}`. `periksa_harga=False`: harganya hasil
    penawaran yang dimenangkan, jadi tidak dibandingkan dengan daftar harga."""
    from services.supplier_service import assess_price_deviation

    appr = await build_approval_chain("purchase_order", total_amount, entity_id)
    chain, perlu, alasan = appr["approval_chain"], appr["requires_approval"], "amount_threshold" if appr["requires_approval"] else ""
    batas = float((await get_effective_settings(entity_id)).get("purchasing", {}).get("price_deviation_approval_percent", 10.0) or 10.0)
    deviasi = await assess_price_deviation(supplier_id, items, batas) if supplier_id and periksa_harga else \
        {"flagged": False, "threshold_pct": batas, "max_deviation_pct": 0.0, "items": []}
    if deviasi["flagged"]:
        if not chain:
            chain = (await build_approval_chain("purchase_order", total_amount, entity_id, force_level1_role="manager"))["approval_chain"]
        perlu, alasan = True, "+".join(x for x in (alasan, "price_deviation") if x)
    return {"approval_chain": chain, "needs_approval": perlu, "approval_reason": alasan, "price_deviation": deviasi,
            "required_role": (chain[0]["required_role"] if chain else "manager") if perlu else appr["required_role"]}


def kolom(appr: Dict[str, Any], total_amount: float) -> Dict[str, Any]:
    """Isian persetujuan PO yang baru lahir."""
    perlu, chain = appr["needs_approval"], appr["approval_chain"]
    return {"status": "waiting_approval" if perlu else "pending", "approval_required": perlu, "required_approval_role": appr["required_role"],
            "approval_status": "pending" if perlu else "not_required", "approval_chain": chain,
            "approval_level_current": chain[0]["level"] if perlu and chain else 0, "approval_levels_total": len(chain),
            "approval_amount": total_amount, "approval_reason": appr["approval_reason"], "price_deviation": appr["price_deviation"]}
