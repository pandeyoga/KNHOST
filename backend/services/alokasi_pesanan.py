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
  pratinjau / cadangkan        hitung / cadangkan otomatis (urut kota, lot, tanggal masuk).
  stok_layak / sebab_tidak_layak   angka & roll untuk layar pemenuhan, dengan aturan kelayakan yang sama.
  periksa_roll / cadangkan_roll   roll pilihan orang: lot dicampur tanpa persetujuan → 409 `LOT_NEEDS_APPROVAL`.
  baris_kekurangan, tahanan_lot, penanda_lama, penanda_segar   baris kekurangan pesanan + `lot_hold`/`lot_wait`.
  simpan_pesanan               SATU pintu tulis `sales_orders.backorders`: roll yang ditahan menunggu persetujuan toko
                               dilepas begitu kekurangannya hilang atau mengecil (dijaga penjaga yang sama).
  roll_kota_lain / lepas_kota_lain   roll di luar kota pesanan sesudah alamat atau cara ambilnya berubah (G6-B).
Pilihan saat checkout ada di `services/lot_checkout.py`; pencatatan persetujuan toko di `backorder_service.setujui_lot`.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Dict, Iterable, List, Optional, Tuple

from fastapi import HTTPException
from pymongo import ReturnDocument

from core_utils import new_id, now_iso
from db import db
from services import roll_service
from services.kota import sama_kota

EPS = 0.01
#: Pilihan saat tidak ada satu lot yang cukup (keputusan pemilik: tunggu, bagi kiriman per lot, atau minta persetujuan).
PILIHAN: Tuple[Tuple[str, str, str], ...] = (
    ("split", "Bagi kiriman", "Lot terbesar dikirim dulu. Sisanya menunggu lot yang sama atau persetujuan toko."),
    ("approved_mix", "Toko sudah setuju campur lot", "Semua dicadangkan sekarang. Isi nama orang toko yang setuju."),
    ("wait", "Tunggu satu lot yang cukup", "Belum ada yang dicadangkan sampai satu lot cukup untuk semuanya."),
)
#: Kalimat bagi yang tidak boleh mencatat persetujuan toko (pilihannya sendiri tidak ditawarkan kepadanya).
MINTA_SALES = "minta sales mencatat persetujuan toko"
#: status roll yang menentukan "lot kiriman pesanan ini": masih dipegang ATAU sudah dikirim.
STATUS_ACUAN = [*roll_service.ORDER_HELD_STATUSES, "delivered"]


@dataclass(frozen=True)
class KonteksPesanan:
    """Semua yang harus diketahui mesin roll tentang satu pesanan. Sengaja tanpa nilai bawaan."""
    order_id: str
    entity_id: str
    customer_id: str
    kota_pelanggan: str
    kebijakan: Dict[str, Any]                 # hasil `get_allocation_policy(PT, toko)` + `tempat(...)`
    persetujuan: Tuple[Dict[str, Any], ...]   # `lot_approvals` pesanan
    grade_wajib: Dict[str, str]               # {barang: grade} (Pesanan BS / pengganti retur)

    @property
    def wajib_satu(self) -> bool:
        return roll_service.wajib_satu_lot(self.kebijakan)

    def disetujui(self, product_id: str) -> List[str]:
        return list(dict.fromkeys(x for p in self.persetujuan if p.get("product_id") == product_id
                                  for x in p.get("lots") or []))


def tempat(kota: str, site_id: str, metode: Any) -> Dict[str, Any]:
    """Isian tempat pada kebijakan: kota pilihan, lokasi (bila pasti), dan apakah toko mengambil sendiri — ambil sendiri
    hanya boleh memakai stok kota itu; dikirim = kota itu dulu, baru kota lain."""
    return {"_kota": kota or "", "_site_id": site_id or "", "_ambil": str(metode or "").strip().lower() == "ambil"}


def kota_kirim(order: Dict[str, Any]) -> str:
    """Kota tujuan barang. `customer_city` = domisili toko (G2-A), hanya dipakai bila pesanan lama tanpa kota kirim."""
    return order.get("shipping_city") or order.get("customer_city") or ""


async def dari_pesanan(order: Dict[str, Any]) -> KonteksPesanan:
    """Konteks pesanan TERSIMPAN. Aturan lot = aturan toko hari ini (kartu pelanggan), sama dengan ubah pesanan."""
    from services.config_service import get_allocation_policy
    customer = await db.customers.find_one({"id": order.get("customer_id")}, {"_id": 0}) or {}
    policy = await get_allocation_policy(order.get("entity_id") or "", customer)
    bs = (order.get("quality_class") or "") == "bs"
    return KonteksPesanan(
        order_id=order["id"], entity_id=order.get("entity_id") or "", customer_id=order.get("customer_id") or "",
        kota_pelanggan=kota_kirim(order),
        kebijakan={**policy, **tempat(order.get("fulfillment_city"), order.get("fulfillment_site_id"),
                                      order.get("fulfillment_method"))},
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


async def lot_barang(ctx: KonteksPesanan, product_id: str) -> set:
    """Semua lot nyata barang itu milik PT pesanan (termasuk yang sudah dipegang atau dikirim)."""
    return {roll_service.kelompok_lot(r, ctx.kebijakan) async for r in db.inventory_rolls.find(
        {"product_id": product_id, "owner_entity_id": ctx.entity_id}, {"_id": 0, "lot": 1, "dye_lot": 1})}


async def _kebijakan(ctx: KonteksPesanan, product_id: str, campur: bool, tunggu: bool) -> Dict[str, Any]:
    return {**ctx.kebijakan, "_lot_acuan": await lot_acuan(ctx, product_id), "_lot_disetujui": ctx.disetujui(product_id),
            "_lot_campur": bool(campur), "_lot_tunggu": bool(tunggu)}


async def pratinjau(ctx: KonteksPesanan, product_id: str, qty: float) -> Dict[str, Any]:
    """Rencana satu baris tanpa mencadangkan. `lot_blocked_qty` > 0 = ada di lot lain, perlu pilihan/persetujuan toko."""
    return await roll_service.preview_line_allocation(
        product_id, qty, ctx.kota_pelanggan, ctx.entity_id, await _kebijakan(ctx, product_id, False, False),
        order_id=ctx.order_id, customer_id=ctx.customer_id, required_grade=ctx.grade_wajib.get(product_id, ""))


async def stok_layak(ctx: KonteksPesanan, product_id: str, qty: float) -> Dict[str, Any]:
    """Stok sendiri yang BENAR-BENAR bisa dicadangkan pesanan ini (kelayakan roll, cadangan makloon, dan kota ambil sama
    dengan `cadangkan`) untuk layar pemenuhan: `available`, `by_warehouse` (jumlahnya sama), `rolls`, `usable_qty` &
    `lot_blocked_qty` (aturan lot toko untuk `qty`), `stock_elsewhere`, `city_note`."""
    plan = await pratinjau(ctx, product_id, qty)
    rolls = await roll_service.roll_layak(product_id, ctx.entity_id, ctx.order_id, ctx.customer_id,
                                          ctx.grade_wajib.get(product_id, ""))
    whs = await roll_service._gudang_alokasi()
    if ctx.kebijakan.get("_ambil") and ctx.kebijakan.get("_kota"):
        rolls = [r for r in rolls if sama_kota(whs.get(r["warehouse_id"], {}).get("_kota"), ctx.kebijakan["_kota"])]
    guard = await roll_service.makloon_guard(product_id, ctx.entity_id, plan["total_available"], qty)
    per: Dict[str, float] = {}
    for r in rolls:
        per[r["warehouse_id"]] = round(per.get(r["warehouse_id"], 0.0) + float(r["length_remaining"]), 2)
    potong = round(plan["total_available"] - guard["sellable"], 2)   # cadangan makloon: gudang bertersedia terbesar dulu
    for wid in sorted(per, key=lambda x: (-per[x], x)):
        ambil = min(per[wid], potong)
        per[wid], potong = round(per[wid] - ambil, 2), round(potong - ambil, 2)
    return {"available": guard["sellable"], "rolls": rolls,
            "by_warehouse": [{"warehouse_id": w, "warehouse_name": whs.get(w, {}).get("name") or w, "available_qty": per[w]}
                             for w in sorted(per, key=lambda x: (-per[x], x)) if per[w] > EPS],
            "usable_qty": round(min(plan["reserved_qty"], guard["sellable"]), 2),
            **{k: plan[k] for k in ("lot_blocked_qty", "stock_elsewhere", "city_note")}}


async def sebab_tidak_layak(ctx: KonteksPesanan, product_id: str, roll_id: str) -> str:
    """Sebab satu roll tidak bisa dipakai pesanan ini, dalam bahasa sehari-hari (aturan = `roll_service.roll_layak`);
    "" = layak."""
    from services.stock_figures import warehouse_map
    r = await db.inventory_rolls.find_one({"id": roll_id}, {"_id": 0}) or {}
    if r.get("product_id") != product_id or r.get("owner_entity_id") != ctx.entity_id:
        return "bukan stok barang ini milik PT penjual"
    if r.get("status") == "hold":
        return "sedang ditahan"
    if r.get("status") != "available" or roll_service.free_length(r) <= EPS:
        return "sudah dipakai atau dicadangkan"
    if r.get("active_movement"):
        return "sedang dipindahkan"
    w = await db.warehouses.find_one({"id": r.get("warehouse_id")}, {"_id": 0, "roles": 1, "name": 1}) or {}
    if "return" in (w.get("roles") or []):
        return f"ada di gudang retur ({w.get('name')}), pakai Ganti Roll bila memang mau dikirim"
    if not ((await warehouse_map()).get(r.get("warehouse_id")) or {}).get("counted"):
        return "ada di gudang yang sudah tidak dipakai"
    sisih = r.get("earmarked_for") or {}
    if sisih.get("id") and sisih["id"] not in (ctx.order_id, ctx.customer_id):
        return f"sudah disisihkan untuk {sisih.get('name') or 'pesanan lain'}"
    if ctx.kebijakan.get("_ambil") and ctx.kebijakan.get("_kota") and not sama_kota(
            ((await roll_service._gudang_alokasi()).get(r["warehouse_id"]) or {}).get("_kota"), ctx.kebijakan["_kota"]):
        return "ada di kota lain, sedangkan toko mengambil sendiri. Ubah dulu tempat ambilnya"
    layak = {x["id"] for x in await roll_service.roll_layak(product_id, ctx.entity_id, ctx.order_id, ctx.customer_id,
                                                            ctx.grade_wajib.get(product_id, ""))}
    if roll_id in layak:
        return ""
    from services import return_identity_service as rid
    if rid.blocked_for(r, ctx.customer_id) and await rid.block_policy_on(ctx.entity_id):
        return "berasal dari retur toko ini sendiri"
    return f"grade {r.get('grade') or 'kosong'} tidak cocok untuk baris ini"


async def cadangkan(ctx: KonteksPesanan, product_id: str, qty: float, *, sebagian: bool, campur: bool = False,
                    tunggu: bool = False, makloon_override: bool = False,
                    makloon_prompt: bool = False) -> Tuple[List[Dict[str, Any]], Dict[str, Any]]:
    """Cadangkan otomatis → (alokasi per gudang, angka rencana). `campur` = toko setuju campur untuk pencadangan ini;
    `tunggu` = hanya bila satu lot cukup untuk seluruh `qty`."""
    info: Dict[str, Any] = {"lot_blocked_qty": 0.0, "other_lots": [], "stock_elsewhere": []}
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


async def boleh_mencatat() -> bool:
    """Boleh mencatat persetujuan toko = boleh mengubah pesanan (syarat `POST …/lot-approval`). Pilihan "toko sudah setuju"
    hanya ditawarkan kepada yang boleh. Di luar permintaan pengguna (job) → True."""
    from dependencies import has_permission
    from request_context import get_actor
    actor = get_actor()
    return not actor or await has_permission(actor, "order", "update")


async def periksa_roll(ctx: KonteksPesanan, product_id: str, roll_ids: Iterable[str],
                       acuan: Optional[List[str]] = None) -> None:
    """409 `LOT_NEEDS_APPROVAL` bila roll pilihan mencampur lot tanpa persetujuan toko."""
    lots = await lot_baru(ctx, product_id, roll_ids, acuan)
    if not lots:
        return
    from services.field_visibility import pelaku_boleh_lihat
    p = await db.products.find_one({"id": product_id}, {"_id": 0, "name": 1}) or {}
    sebut, catat = f" ({', '.join(lots)})" if await pelaku_boleh_lihat("lot") else "", await boleh_mencatat()
    raise HTTPException(status_code=409, detail={
        "code": "LOT_NEEDS_APPROVAL", "product_id": product_id, "product_name": p.get("name", ""), "lots": lots,
        "message": (f"{p.get('name') or 'Barang ini'}: roll yang dipilih berasal dari lot berbeda{sebut}, "
                    "sedangkan toko ini wajib satu lot. Pilih roll dari satu lot, atau "
                    f"{'catat persetujuan toko' if catat else MINTA_SALES} dulu."),
        "options": [opsi("approved_mix")] if catat else []})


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


async def simpan_pesanan(saring: Dict[str, Any], ubah: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """Tulis satu pesanan yang kekurangannya ikut berubah → pesanan sesudahnya (None = tidak ada yang cocok, tidak ada yang
    ditulis). Baris kekurangan yang dihapus, terisi, ditutup, atau mengecil melepas roll tahanannya di sini, supaya tidak
    ada jalan yang lupa (dulu Ubah Pesanan dan Ganti Roll meninggalkan roll tertahan)."""
    from services.so_approvals import DEAD_TRANSITIONS
    order = await db.sales_orders.find_one_and_update(saring, ubah, projection={"_id": 0},
                                                      return_document=ReturnDocument.AFTER)
    isi = ubah.get("$set") or {}
    if order and ("backorders" in isi or isi.get("status") in DEAD_TRANSITIONS):
        await rapikan_tahanan(order)
    return order


async def roll_kota_lain(order_id: str, kota: str) -> List[Dict[str, Any]]:
    """G6-B — roll yang dipegang pesanan di luar `kota` → [{product_id, warehouse_id, kota, qty}] (termasuk potongan yang
    belum dipotong). Dipakai saat alamat atau cara ambil pesanan berubah."""
    whs = await roll_service._gudang_alokasi()
    per: Dict[Tuple[str, str], float] = {}
    async for r in db.inventory_rolls.find(
            {"reserved_ref.id": order_id, "status": {"$in": roll_service.RELEASABLE_HELD_STATUSES}},
            {"_id": 0, "product_id": 1, "warehouse_id": 1, "length_remaining": 1}):
        k = (r["product_id"], r["warehouse_id"])
        per[k] = per.get(k, 0.0) + float(r.get("length_remaining") or 0)
    for p in await roll_service.pending_cuts(order_id):
        k = (p["product_id"], p["warehouse_id"])
        per[k] = per.get(k, 0.0) + float(p.get("qty") or 0)
    return [{"product_id": pid, "warehouse_id": wid, "kota": (whs.get(wid) or {}).get("_kota") or "", "qty": round(n, 2)}
            for (pid, wid), n in sorted(per.items())
            if n > EPS and not sama_kota((whs.get(wid) or {}).get("_kota"), kota)]


async def lepas_kota_lain(order_id: str, kota: str, barang: Iterable[str]) -> List[str]:
    """Lepas roll `barang` yang dipegang pesanan di luar `kota` → barang yang berkurang (pemanggil mencadangkan lagi)."""
    barang, out = set(barang), []
    for b in await roll_kota_lain(order_id, kota):
        if b["product_id"] in barang and await roll_service.release_order_rolls_partial(
                order_id, b["product_id"], b["warehouse_id"], b["qty"]) > EPS:
            out.append(b["product_id"])
    return list(dict.fromkeys(out))


async def rapikan_tahanan(order: Dict[str, Any]) -> int:
    """Lepas roll tahanan lot yang tidak lagi dibutuhkan: per barang, yang tetap ditahan cukup menutup kekurangan yang masih
    terbuka (lot terkecil dilepas dulu). Penyisihan oleh orang (`/pegging`) tidak disentuh. → jumlah roll yang dilepas."""
    from services.so_approvals import DEAD_TRANSITIONS
    kurang: Dict[str, float] = {}
    for b in [] if order.get("status") in DEAD_TRANSITIONS else order.get("backorders") or []:
        if b.get("status") not in ("fulfilled", "closed"):
            kurang[b.get("product_id")] = kurang.get(b.get("product_id"), 0.0) + float(b.get("backorder_qty") or 0)
    per: Dict[str, List[Dict[str, Any]]] = {}
    async for r in db.inventory_rolls.find(
            {"earmarked_for.id": order["id"], "earmarked_for.source": roll_service.TAHAN_LOT},
            {"_id": 0, "id": 1, "product_id": 1, "lot": 1, "dye_lot": 1, "length_remaining": 1, "length_reserved": 1}):
        per.setdefault(r["product_id"], []).append(r)
    lepas: List[str] = []
    for pid, rolls in per.items():
        lot: Dict[str, float] = {}
        for r in rolls:
            lot[r.get("lot") or ""] = lot.get(r.get("lot") or "", 0.0) + roll_service.free_length(r)
        total, butuh = sum(lot.values()), kurang.get(pid, 0.0)
        for r in sorted(rolls, key=lambda x: (lot[x.get("lot") or ""], -roll_service.free_length(x), x["id"])):
            n = roll_service.free_length(r)
            if butuh <= EPS or total - n + EPS >= butuh:
                lepas.append(r["id"])
                total -= n
    return await roll_service.lepas_tahanan_lot(order["id"], lepas) if lepas else 0


async def lot_menunggu(ctx: KonteksPesanan, product_id: str, qty: float) -> List[str]:
    """Lot yang sekarang bisa dipakai bila toko setuju (terbanyak dulu). Pesanan yang belum memegang lot mana pun: lot
    terbesar ikut disebut, karena yang disetujui toko adalah campuran semua lot itu."""
    plan = await pratinjau(ctx, product_id, qty)
    awal = [] if await lot_acuan(ctx, product_id) else [plan["largest_lot"]]
    return [x for x in dict.fromkeys(awal + [y["lot"] for y in plan["other_lots"]]) if x]
