"""G1-D (gelombang besar) — aturan lot toko saat pesanan DIBUAT: pilihan bila tidak ada satu lot yang cukup.

Keputusan pemilik: "tunggu, bagi kiriman per lot, atau minta persetujuan toko". Pilihan dibuat pembuat pesanan SEBELUM
ada roll yang dicadangkan (409 `SINGLE_LOT_NOT_ENOUGH` + lot terbesar yang ada), satu pilihan per pesanan:
  split         lot terbesar dicadangkan, sisanya menunggu (`lot_hold`).
  approved_mix  toko sudah setuju: semua lot dicadangkan, tercatat di `lot_approvals` (nama orang toko wajib).
  wait          baris yang terhalang tidak dicadangkan sampai satu lot cukup (`lot_wait`).
Aturan lama "utamakan satu lot" (konfirmasi campur) juga diperiksa di sini supaya ada satu gerbang lot.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, FrozenSet, Iterable, List

from fastapi import HTTPException

from services import alokasi_pesanan as ap
from services.serempak import serempak

KUNCI = tuple(k for k, _label, _bantu in ap.PILIHAN)
_CARA = {"split": "bagi kiriman", "approved_mix": "minta persetujuan toko untuk campur lot",
         "wait": "tunggu sampai ada satu lot yang cukup"}


@dataclass(frozen=True)
class PilihanLot:
    """Hasil gerbang lot satu pesanan baru, dipakai saat mencadangkan tiap baris."""
    kunci: str = ""
    terhalang: FrozenSet[str] = frozenset()      # barang yang tidak cukup dari satu lot
    penyetuju: Dict[str, str] = field(default_factory=dict)

    @property
    def campur(self) -> bool:
        return self.kunci == "approved_mix"

    def tunggu(self, product_id: str) -> bool:
        return self.kunci == "wait" and product_id in self.terhalang

    def sisa_menunggu(self, product_id: str) -> bool:
        return self.kunci in ("split", "wait") and product_id in self.terhalang


def _satuan(item: Dict[str, Any]) -> str:
    return item.get("base_unit") or item.get("unit") or ""


async def pilihan_layar() -> Dict[str, Any]:
    """Pilihan lot untuk layar pembuatan pesanan: hanya yang boleh dipakai pelakunya, plus kalimat bila ada yang tidak."""
    catat = await ap.boleh_mencatat()
    return {"lot_options": [ap.opsi(k) for k in KUNCI if catat or k != "approved_mix"],
            "lot_note": "" if catat else f"Toko setuju campur lot? {ap.MINTA_SALES[0].upper()}{ap.MINTA_SALES[1:]}."}


async def _tolak(lines: List[Dict[str, Any]], kunci: Iterable[str]) -> HTTPException:
    from services.field_visibility import pelaku_boleh_lihat
    sebut, catat = await pelaku_boleh_lihat("lot"), await ap.boleh_mencatat()
    kunci = [k for k in kunci if catat or k != "approved_mix"]
    bagian = [f"{x['product_name']} {x['requested_qty']:g} {x['unit']}: lot terbesar yang ada "
              f"{x['largest_lot']['lot'] + ' ' if sebut else ''}({x['largest_lot']['qty']:g} {x['unit']})" for x in lines]
    cara = f" Pilih: {', '.join(_CARA[k] for k in kunci[:-1])}{' atau ' if len(kunci) > 1 else ''}{_CARA[kunci[-1]]}." if kunci else ""
    cara += "" if catat else f" Untuk campur lot, {ap.MINTA_SALES}."
    return HTTPException(status_code=409, detail={
        "code": "SINGLE_LOT_NOT_ENOUGH", "lines": lines, "options": [ap.opsi(k) for k in kunci],
        "message": f"Toko ini wajib satu lot per kiriman. {'; '.join(bagian)}.{cara}"})


async def gerbang(ctx: ap.KonteksPesanan, items: List[Dict[str, Any]], payload: Any, *, per_roll: Iterable[str],
                  hanya_stok: Iterable[str]) -> PilihanLot:
    """Periksa aturan lot semua baris sebelum mencadangkan. Baris "beli per roll" diperiksa saat roll dicadangkan;
    baris sample dipotong gudang dari roll yang dipindai. `hanya_stok` = barang yang tidak boleh punya sisa menunggu."""
    pilihan = (payload.lot_choice or "").strip().lower() if ctx.wajib_satu else ""
    if pilihan and pilihan not in KUNCI:
        raise HTTPException(status_code=400, detail="Pilihan lot tidak dikenal.")
    if pilihan == "approved_mix" and not await ap.boleh_mencatat():
        raise HTTPException(status_code=403, detail=f"Anda belum punya akses untuk mencatatnya, {ap.MINTA_SALES}.")
    penyetuju = ap.periksa_penyetuju(payload.lot_approval.model_dump() if payload.lot_approval else None) \
        if pilihan == "approved_mix" else {}
    if not ctx.wajib_satu and payload.confirm_mixed_lot:
        return PilihanLot()
    per_roll, hanya_stok = set(per_roll), set(hanya_stok)
    kurang: List[Dict[str, Any]] = []
    campur: List[Dict[str, Any]] = []
    diperiksa = [it for it in items if it["product_id"] not in per_roll and not it.get("is_sample")]
    for it, plan in zip(diperiksa, await serempak(diperiksa, lambda x: ap.pratinjau(ctx, x["product_id"], x["base_quantity"]))):
        pid = it["product_id"]
        nama = it.get("product_name") or it.get("name") or pid
        if plan["lot_blocked_qty"] > ap.EPS:
            kurang.append({"product_id": pid, "product_name": nama, "unit": _satuan(it), "requested_qty": plan["requested_qty"],
                           "largest_lot": {"lot": plan["largest_lot"], "qty": plan["largest_lot_qty"]},
                           "other_lots_qty": plan["lot_blocked_qty"], "other_lots": plan["other_lots"]})
        elif plan.get("requires_confirmation"):
            campur.append({"product_id": pid, "product_name": nama, "lots_used": plan.get("lots_used", []),
                           "reserved_qty": plan.get("reserved_qty", 0), "backorder_qty": plan.get("backorder_qty", 0),
                           "explanation": plan.get("explanation", "")})
    terhalang = frozenset(x["product_id"] for x in kurang)
    if kurang and (not pilihan or (pilihan != "approved_mix" and terhalang & hanya_stok)):
        raise await _tolak(kurang, ["approved_mix"] if terhalang & hanya_stok else KUNCI)
    if campur and not payload.confirm_mixed_lot:
        raise HTTPException(status_code=409, detail={
            "code": "MIXED_LOT_CONFIRMATION_REQUIRED", "mixed_items": campur,
            "message": "Pesanan akan dipenuhi dari beberapa lot berbeda. Konfirmasi diperlukan."})
    return PilihanLot(pilihan, terhalang, penyetuju)


async def catat_persetujuan(ctx: ap.KonteksPesanan, pilihan: PilihanLot, items: List[Dict[str, Any]],
                            roll_pilihan: Dict[str, List[Dict[str, Any]]], actor: Dict[str, Any]) -> List[Dict[str, Any]]:
    """`lot_approvals` pesanan baru: hanya barang yang benar-benar memakai lebih dari satu lot (sesudah dicadangkan)."""
    if not (pilihan.campur and ctx.wajib_satu):
        return []
    out = []
    for pid in dict.fromkeys(it["product_id"] for it in items if not it.get("is_sample")):
        lots = await ap.lot_acuan(ctx, pid)
        lots += [x for x in await ap.kelompok_roll(ctx, [r["roll_id"] for r in roll_pilihan.get(pid) or []]) if x not in lots]
        if len(lots) > 1:
            out.append(ap.catatan_persetujuan(pid, lots, pilihan.penyetuju, actor, "checkout"))
    return out
