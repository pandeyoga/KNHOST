"""G1-D (gelombang besar) — SATU pintu pencadangan roll untuk pesanan penjualan.

Kenapa ada: aturan lot toko (`customers.lot_policy`: campur / utamakan satu / wajib satu) dulu hanya sampai ke pembuatan
pesanan. Isi kekurangan otomatis, roll pilihan, dan Ganti Roll memanggil mesin roll tanpa toko dan tanpa aturannya, jadi
sisa pesanan toko "wajib satu lot" diam-diam terisi lot lain. Di sini konteks pesanan WAJIB (semua isian
`KonteksPesanan` tanpa bawaan), sehingga pemanggil tidak bisa lupa. Pemanggilan langsung ke mesin roll dari luar berkas
ini ditolak `scripts/guardrails/verify_alokasi_pesanan.py`.

Aturan pemilik (keputusan 7): satu lot dihitung PER KIRIMAN. Bila sisa pesanan hanya ada di lot lain, sisanya ditahan
sampai toko menyetujui (`sales_orders.lot_approvals`: siapa di toko, siapa yang mencatat, kapan).

  dari_pesanan(order)          konteks dari pesanan tersimpan (isi kekurangan, ubah pesanan, Ganti Roll).
  dari_checkout(...)           konteks pesanan yang sedang dibuat.
  pratinjau / cadangkan        hitung / cadangkan otomatis (urut lokasi, lot, tanggal masuk).
  periksa_roll / cadangkan_roll   roll pilihan orang: lot dicampur tanpa persetujuan → 409 `LOT_NEEDS_APPROVAL`.
  baris_kekurangan, tahanan_lot, penanda_lama, penanda_segar   baris kekurangan pesanan + `lot_hold`/`lot_wait`.
Pilihan saat checkout ada di `services/lot_checkout.py`; pencatatan persetujuan toko di `backorder_service.setujui_lot`.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Dict, Iterable, List, Optional, Tuple

from fastapi import HTTPException

from core_utils import new_id, now_iso
from db import db
from services import roll_service

EPS = 0.01
#: Pilihan saat tidak ada satu lot yang cukup (keputusan pemilik: tunggu, bagi kiriman per lot, atau minta persetujuan).
PILIHAN: Tuple[Tuple[str, str, str], ...] = (
    ("split", "Bagi kiriman", "Lot terbesar dikirim dulu. Sisanya menunggu lot yang sama atau persetujuan toko."),
    ("approved_mix", "Toko sudah setuju campur lot", "Semua dicadangkan sekarang. Isi nama orang toko yang setuju."),
    ("wait", "Tunggu satu lot yang cukup", "Belum ada yang dicadangkan sampai satu lot cukup untuk semuanya."),
)
#: status roll yang menentukan "lot kiriman pesanan ini": masih dipegang ATAU sudah dikirim.
STATUS_ACUAN = [*roll_service.ORDER_HELD_STATUSES, "delivered"]


@dataclass(frozen=True)
class KonteksPesanan:
    """Semua yang harus diketahui mesin roll tentang satu pesanan. Sengaja tanpa nilai bawaan."""
    order_id: str
    entity_id: str
    customer_id: str
    kota_pelanggan: str
    kebijakan: Dict[str, Any]                 # hasil `get_allocation_policy(PT, toko)` + `_site_id`/`_kota`
    persetujuan: Tuple[Dict[str, Any], ...]   # `lot_approvals` pesanan
    grade_wajib: Dict[str, str]               # {barang: grade} (Pesanan BS / pengganti retur)

    @property
    def wajib_satu(self) -> bool:
        return roll_service.wajib_satu_lot(self.kebijakan)

    def disetujui(self, product_id: str) -> List[str]:
        return list(dict.fromkeys(x for p in self.persetujuan if p.get("product_id") == product_id
                                  for x in p.get("lots") or []))


async def dari_pesanan(order: Dict[str, Any]) -> KonteksPesanan:
    """Konteks pesanan TERSIMPAN. Aturan lot = aturan toko hari ini (kartu pelanggan), sama dengan ubah pesanan."""
    from services.config_service import get_allocation_policy
    customer = await db.customers.find_one({"id": order.get("customer_id")}, {"_id": 0}) or {}
    policy = await get_allocation_policy(order.get("entity_id") or "", customer)
    bs = (order.get("quality_class") or "") == "bs"
    return KonteksPesanan(
        order_id=order["id"], entity_id=order.get("entity_id") or "", customer_id=order.get("customer_id") or "",
        kota_pelanggan=order.get("customer_city") or "",
        kebijakan={**policy, "_site_id": order.get("fulfillment_site_id") or "", "_kota": order.get("fulfillment_city") or ""},
        persetujuan=tuple(order.get("lot_approvals") or []),
        grade_wajib={it["product_id"]: ("BS" if bs else it.get("required_grade") or "")
                     for it in order.get("items") or [] if it.get("product_id")})


def dari_checkout(*, order_id: str, entity_id: str, customer_id: str, kota_pelanggan: str, kebijakan: Dict[str, Any],
                  grade_wajib: Dict[str, str]) -> KonteksPesanan:
    """Konteks pesanan yang SEDANG dibuat (belum tersimpan, belum ada lot acuan)."""
    return KonteksPesanan(order_id=order_id, entity_id=entity_id, customer_id=customer_id, kota_pelanggan=kota_pelanggan,
                          kebijakan=dict(kebijakan or {}), persetujuan=(), grade_wajib=dict(grade_wajib))


async def lot_acuan(ctx: KonteksPesanan, product_id: str) -> List[str]:
    """Lot yang sudah dipegang atau dikirim pesanan ini untuk barang itu (terbanyak dulu)."""
    if not ctx.order_id:
        return []
    per: Dict[str, float] = {}
    async for r in db.inventory_rolls.find(
            {"product_id": product_id, "$or": [{"reserved_ref.id": ctx.order_id, "status": {"$in": STATUS_ACUAN}},
                                               {"length_reservations.ref.id": ctx.order_id}]},
            {"_id": 0, "lot": 1, "dye_lot": 1, "length_remaining": 1, "reserved_ref": 1, "length_reservations": 1}):
        n = (float(r.get("length_remaining") or 0) if (r.get("reserved_ref") or {}).get("id") == ctx.order_id else
             sum(float(x.get("qty") or 0) for x in r.get("length_reservations") or []
                 if (x.get("ref") or {}).get("id") == ctx.order_id))
        k = roll_service.kelompok_lot(r, ctx.kebijakan)
        per[k] = per.get(k, 0.0) + n
    return sorted(per, key=lambda x: (-per[x], x))


async def _kebijakan(ctx: KonteksPesanan, product_id: str, campur: bool, tunggu: bool) -> Dict[str, Any]:
    return {**ctx.kebijakan, "_lot_acuan": await lot_acuan(ctx, product_id), "_lot_disetujui": ctx.disetujui(product_id),
            "_lot_campur": bool(campur), "_lot_tunggu": bool(tunggu)}


async def pratinjau(ctx: KonteksPesanan, product_id: str, qty: float) -> Dict[str, Any]:
    """Rencana satu baris tanpa mencadangkan. `lot_blocked_qty` > 0 = ada di lot lain, perlu pilihan/persetujuan toko."""
    return await roll_service.preview_line_allocation(
        product_id, qty, ctx.kota_pelanggan, ctx.entity_id, await _kebijakan(ctx, product_id, False, False),
        order_id=ctx.order_id, customer_id=ctx.customer_id, required_grade=ctx.grade_wajib.get(product_id, ""))


async def cadangkan(ctx: KonteksPesanan, product_id: str, qty: float, *, sebagian: bool, campur: bool = False,
                    tunggu: bool = False, makloon_override: bool = False,
                    makloon_prompt: bool = False) -> Tuple[List[Dict[str, Any]], Dict[str, Any]]:
    """Cadangkan otomatis → (alokasi per gudang, angka rencana). `campur` = toko setuju campur untuk pencadangan ini;
    `tunggu` = hanya bila satu lot cukup untuk seluruh `qty`."""
    info: Dict[str, Any] = {"lot_blocked_qty": 0.0, "other_lots": []}
    allocs = await roll_service.allocate_and_reserve_rolls(
        product_id, round(float(qty), 2), ctx.kota_pelanggan, ctx.entity_id, ctx.order_id, allow_partial=sebagian,
        policy=await _kebijakan(ctx, product_id, campur, tunggu), customer_id=ctx.customer_id,
        makloon_override=makloon_override, makloon_prompt=makloon_prompt,
        required_grade=ctx.grade_wajib.get(product_id, ""), info=info)
    return allocs, info


# ── roll pilihan orang ──────────────────────────────────────────────────────────────────────────────────────────────
async def _baris_roll(roll_ids: Iterable[str]) -> List[Dict[str, Any]]:
    ids = [x for x in dict.fromkeys(roll_ids or []) if x]
    rows = {r["id"]: r async for r in db.inventory_rolls.find(
        {"id": {"$in": ids}}, {"_id": 0, "id": 1, "lot": 1, "dye_lot": 1, "length_remaining": 1, "length_reserved": 1})}
    return [rows[x] for x in ids if x in rows]


async def kelompok_roll(ctx: KonteksPesanan, roll_ids: Iterable[str]) -> List[str]:
    return list(dict.fromkeys(roll_service.kelompok_lot(r, ctx.kebijakan) for r in await _baris_roll(roll_ids)))


async def lot_baru(ctx: KonteksPesanan, product_id: str, roll_ids: Iterable[str],
                   acuan: Optional[List[str]] = None) -> List[str]:
    """Lot pada `roll_ids` yang menambah lot baru tanpa persetujuan toko. [] = boleh. `acuan` None = dibaca dari roll."""
    if not ctx.wajib_satu:
        return []
    dasar = await lot_acuan(ctx, product_id) if acuan is None else list(acuan)
    pilihan = await kelompok_roll(ctx, roll_ids)
    setuju = set(ctx.disetujui(product_id))
    if not dasar:   # lot pertama bebas; lot kedua dan seterusnya perlu disetujui
        return pilihan if len([x for x in pilihan if x not in setuju]) > 1 else []
    return [x for x in pilihan if x not in dasar and x not in setuju]


async def periksa_roll(ctx: KonteksPesanan, product_id: str, roll_ids: Iterable[str],
                       acuan: Optional[List[str]] = None) -> None:
    """409 `LOT_NEEDS_APPROVAL` bila roll pilihan mencampur lot tanpa persetujuan toko."""
    lots = await lot_baru(ctx, product_id, roll_ids, acuan)
    if not lots:
        return
    from services.field_visibility import pelaku_boleh_lihat
    p = await db.products.find_one({"id": product_id}, {"_id": 0, "name": 1}) or {}
    sebut = f" ({', '.join(lots)})" if await pelaku_boleh_lihat("lot") else ""
    raise HTTPException(status_code=409, detail={
        "code": "LOT_NEEDS_APPROVAL", "product_id": product_id, "product_name": p.get("name", ""), "lots": lots,
        "message": (f"{p.get('name') or 'Barang ini'}: roll yang dipilih berasal dari lot berbeda{sebut}, "
                    "sedangkan toko ini wajib satu lot. Pilih roll dari satu lot, atau catat persetujuan toko dulu."),
        "options": [opsi("approved_mix")]})


async def cadangkan_roll(ctx: KonteksPesanan, product_id: str, lines: List[Dict[str, Any]], *,
                         acuan: Optional[List[str]] = None, campur: bool = False) -> List[Dict[str, Any]]:
    """Cadangkan roll PILIHAN orang ({roll_id, take_qty}) sesudah aturan lot diperiksa. `campur` = toko setuju campur."""
    if not lines:
        return []
    if not campur:
        await periksa_roll(ctx, product_id, [ln["roll_id"] for ln in lines], acuan)
    return await roll_service.reserve_specific_rolls(lines, {"type": "sales_order", "id": ctx.order_id},
                                                     product_id=product_id)


async def saring_roll(ctx: KonteksPesanan, product_id: str, roll_ids: List[str], qty: float) -> Tuple[List[str], List[str]]:
    """(roll yang boleh langsung dicadangkan, roll yang menunggu persetujuan toko) — untuk barang yang datang khusus
    pesanan ini. Tanpa lot acuan: satu lot yang cukup, bila tidak ada lot terbesar."""
    if not ctx.wajib_satu:
        return list(roll_ids), []
    rows = await _baris_roll(roll_ids)
    grup = {r["id"]: roll_service.kelompok_lot(r, ctx.kebijakan) for r in rows}
    boleh = set(await lot_acuan(ctx, product_id))
    if not boleh and grup:
        per: Dict[str, float] = {}
        for r in rows:
            per[grup[r["id"]]] = per.get(grup[r["id"]], 0.0) + roll_service.free_length(r)
        boleh = {next((x for x in per if per[x] + EPS >= qty), max(per, key=lambda x: per[x]))}
    boleh |= set(ctx.disetujui(product_id))
    return [x for x in roll_ids if grup.get(x) in boleh], [x for x in roll_ids if x in grup and grup[x] not in boleh]


# ── pilihan & persetujuan toko ──────────────────────────────────────────────────────────────────────────────────────
def opsi(key: str) -> Dict[str, str]:
    return next({"key": k, "label": label, "help": bantu} for k, label, bantu in PILIHAN if k == key)


def periksa_penyetuju(data: Optional[Dict[str, Any]]) -> Dict[str, str]:
    """Nama orang toko yang setuju wajib (≥ 3 huruf); catatan opsional."""
    from input_rules import count_letters
    nama = str((data or {}).get("approved_by") or "").strip()
    if count_letters(nama) < 3:
        raise HTTPException(status_code=400, detail="Isi nama orang toko yang menyetujui lot berbeda (minimal 3 huruf).")
    return {"approved_by": nama[:120], "note": str((data or {}).get("note") or "").strip()[:500]}


def catatan_persetujuan(product_id: str, lots: List[str], penyetuju: Dict[str, str], actor: Dict[str, Any],
                        cara: str) -> Dict[str, Any]:
    return {"id": new_id("lota"), "product_id": product_id, "lots": list(lots), **penyetuju, "source": cara,
            "by": actor.get("name", ""), "by_id": actor.get("id", ""), "at": now_iso()}


def tahanan_lot(info: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """Isian `lot_hold` baris kekurangan: ada di lot lain, menunggu persetujuan toko. None = tidak terhalang lot."""
    if float(info.get("lot_blocked_qty") or 0) <= EPS:
        return None
    return {"qty": round(float(info["lot_blocked_qty"]), 2), "lots": list(info.get("other_lots") or []), "at": now_iso()}


async def penanda_segar(ctx: KonteksPesanan, order: Dict[str, Any], product_id: str, kurang: float) -> Dict[str, Any]:
    """Penanda baris kekurangan sesudah roll pesanan diubah orang (Ganti Roll, lepas sebagian): `lot_wait` dibawa,
    `lot_hold` dihitung ulang dari stok sekarang."""
    out = {k: v for k, v in penanda_lama(order, product_id).items() if k == "lot_wait"}
    tahan = tahanan_lot(await pratinjau(ctx, product_id, kurang)) if ctx.wajib_satu and kurang > EPS else None
    return {**out, **({"lot_hold": tahan} if tahan else {})}


def baris_kekurangan(item: Dict[str, Any], entity_id: str, kota: str, dicadangkan: float, kurang: float,
                     penanda: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """Satu bentuk baris `sales_orders.backorders` (dulu disalin di empat tempat)."""
    return {**(penanda or {}), "id": new_id("bo"), "product_id": item["product_id"], "sku": item.get("sku", ""),
            "product_name": item.get("product_name", ""), "entity_id": entity_id, "customer_city": kota,
            "requested_qty": round(float(item.get("base_quantity") or item.get("quantity") or 0), 2),
            "reserved_qty": dicadangkan, "backorder_qty": kurang, "status": "waiting_stock",
            "created_at": now_iso(), "updated_at": now_iso()}


def penanda_lama(order: Dict[str, Any], product_id: str) -> Dict[str, Any]:
    """`lot_wait`/`lot_hold` baris kekurangan yang masih terbuka — dibawa saat baris itu disusun ulang."""
    b = next((x for x in order.get("backorders") or [] if x.get("product_id") == product_id
              and x.get("status") != "fulfilled"), None) or {}
    return {k: b[k] for k in ("lot_wait", "lot_hold") if b.get(k)}


async def lot_menunggu(ctx: KonteksPesanan, product_id: str, qty: float) -> List[str]:
    """Lot yang sekarang bisa dipakai bila toko setuju (terbanyak dulu). Pesanan yang belum memegang lot mana pun: lot
    terbesar ikut disebut, karena yang disetujui toko adalah campuran semua lot itu."""
    plan = await pratinjau(ctx, product_id, qty)
    awal = [] if await lot_acuan(ctx, product_id) else [plan["largest_lot"]]
    return [x for x in dict.fromkeys(awal + [y["lot"] for y in plan["other_lots"]]) if x]
