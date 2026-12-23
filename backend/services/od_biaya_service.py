"""G1-H (X1-04) — biaya satu barang pesanan khusus per SATUAN DASAR barangnya: dasar laba, lantai nego, harga pokok SKU,
dan estimasi permintaan. Satu pintu; tidak ada rumus kedua.

* Jalur makloon: bahan + jasa dari rencana makloon yang sama dengan order-nya (rute, kontrak pemenang, susut) — tarif
  borongan dibagi jumlah pesanan. Dulu hanya ongkos jasanya yang dibaca sebagai biaya barang, tanpa melihat satuan tarif.
* Jalur beli: harga kontrak pemenang, dikonversi dari satuan kontraknya.

Bagian yang belum diketahui tidak ditebak: `cost_incomplete` = True dan `cost_note` menyebut yang kurang. `cost_price` lalu
berisi bagian yang sudah pasti (batas bawah: cukup untuk peringatan rugi dan lantai nego, bukan untuk menghitung laba)."""
from __future__ import annotations

from typing import Any, Dict, Optional

from core_utils import parse_decimal
from services import contract_service as cs
from services import uom_rules_service as uomr

#: Keterangan biaya yang ikut disimpan saat harga dikunci (disamarkan bersama `cost_price`, `nominal_registry`).
KUNCI = ("cost_kind", "material_cost_unit", "service_cost_unit", "cost_incomplete", "cost_note")


def lewat_makloon(n: Dict[str, Any]) -> bool:
    """Jalur yang dipilih di pemenuhan; belum dipilih → pemenang sample-nya mitra makloon, atau bawaan artikelnya."""
    return (n.get("route") or ("makloon" if n.get("partner_kind") == "makloon" else n.get("default_route"))) == "makloon"


async def _harga_kontrak(n: Dict[str, Any], prod: Dict[str, Any], kontrak: Optional[Dict[str, Any]]) -> float:
    """Harga pemenang per satuan dasar barang (kontrak bisa per meter untuk barang ber-yard)."""
    harga = float(n.get("cost_price") or 0)
    basis = uomr.normalize_unit((kontrak or {}).get("tariff_basis") or "")
    dasar = uomr.normalize_unit(prod.get("base_unit") or "")
    if harga <= 0 or not dasar or basis in ("", dasar) or basis not in cs.BASIS_UNIT_MAP:
        return harga
    from services.pr_sourcing_service import price_in_unit
    try:
        return round(await price_in_unit(prod, harga, basis, dasar), 2)
    except uomr.UomRuleError:
        return harga


async def biaya_barang(n: Dict[str, Any], prod: Optional[Dict[str, Any]], entity_id: str) -> Dict[str, Any]:
    """`n` = baris kebutuhan (`special_order_fulfillment.needs`): barang, jumlah, jalur, kontrak & harga pemenang."""
    harga = float(n.get("cost_price") or 0)
    out: Dict[str, Any] = {"cost_price": harga, "cost_kind": "kontrak", "material_cost_unit": None,
                           "service_cost_unit": None, "cost_incomplete": False, "cost_note": ""}
    kontrak = await cs.get_contract(n["contract_id"]) if n.get("contract_id") else None
    if not lewat_makloon(n):
        return {**out, "cost_price": await _harga_kontrak(n, prod, kontrak) if prod else harga}
    qty = float((n.get("quantity_base") if prod else None) or n.get("quantity") or 0)
    r: Dict[str, Any] = {"bahan": None, "jasa": None, "kurang": ["barang hasilnya belum lahir"]}
    if prod and qty > 0:
        from services import makloon_perkiraan_service as mper
        r = await mper.biaya_per_satuan(prod["id"], qty, entity_id=entity_id, kontrak_pilihan=n.get("contract_id") or "")
    if (r["bahan"] is None or r["jasa"] is None) and n.get("partner_kind") == "supplier":
        # pemenangnya pemasok barang jadi: harga pemenang = harga barang, bukan jasa
        return {**out, "cost_price": await _harga_kontrak(n, prod, kontrak) if prod else harga}
    if r["jasa"] is None:
        r["jasa"] = await _jasa_pemenang(harga, qty, prod, kontrak)
    kurang = "; ".join(dict.fromkeys(r["kurang"]))
    return {"cost_price": round((r["bahan"] or 0) + (r["jasa"] or 0), 2), "cost_kind": "makloon",
            "material_cost_unit": r["bahan"], "service_cost_unit": r["jasa"], "cost_incomplete": bool(kurang),
            "cost_note": f"Biaya belum lengkap: {kurang}" if kurang else ""}


async def _jasa_pemenang(harga: float, qty: float, prod: Optional[Dict[str, Any]],
                         kontrak: Optional[Dict[str, Any]]) -> float:
    """Jasa per satuan bila rencana makloon belum bisa dihitung: tarif kontrak pemenang untuk jumlah pesanan ÷ jumlah."""
    basis = str((kontrak or {}).get("tariff_basis") or "").lower()
    if qty > 0 and kontrak and prod:
        try:
            plan = await cs.compute_tariff(product=prod, qty_base=qty, contract=kontrak, label="biaya pesanan khusus")
            return round(parse_decimal(plan.get("amount"), 2) / qty, 2)
        except (cs.ContractError, uomr.UomRuleError):
            pass
    if qty > 0 and basis in ("lot", "lumpsum", "custom"):
        return round(harga / qty, 2)
    return round(harga, 2)
