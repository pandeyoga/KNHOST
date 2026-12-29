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
  periksa_roll / cadangkan_roll   roll pilihan orang: lot dicampur tanpa persetujuan → 409 `LOT_NEEDS_APPROVAL`; mutunya di bawah
                               batas toko → 409 `GRADE_DITOLAK` (LN-012, `stok_pilih_roll.alasan_batas`).
  baris_kekurangan, tahanan_lot, tahanan_mutu, penanda_lama, penanda_segar   baris kekurangan pesanan + `lot_hold`/`lot_wait`/`mutu_tahan`.
  simpan_pesanan               SATU pintu tulis `sales_orders.backorders`: roll yang ditahan menunggu persetujuan toko
                               dilepas begitu kekurangannya hilang atau mengecil (dijaga penjaga yang sama).
  layak / syarat_barang        aturan kelayakan yang sama, dipakai janji kedatangan dan `hak_roll` (G5-B).
  ikat_kedatangan              kekurangan yang bisa ditutup barang yang akan datang diikat ke dokumennya (G5-B).
  bagikan_ulang                pesanan batal, berkurang, atau pindah kota: ikatan pesanan lain atas barang yang sama dihitung
                               ulang, dan roll yang janjinya sudah tiba langsung diberikan ke pemiliknya.
  kedatangan_berubah           PO lahir, disetujui, berubah, atau batal: ikatan semua pesanan yang menunggu barangnya
                               dihitung ulang, dan sales pesanan yang janjinya gugur diberi tahu.
Pilihan saat checkout ada di `services/lot_checkout.py`; pencatatan persetujuan toko di `backorder_service.setujui_lot`.
"""
from __future__ import annotations

import asyncio
import logging
from contextlib import asynccontextmanager
from contextvars import ContextVar
from dataclasses import dataclass
from typing import Any, Dict, Iterable, List, Optional, Tuple

from fastapi import HTTPException

from core_utils import new_id, now_iso
from db import db
from services import baca_sekali
from services import pintu_status
from services import roll_service
from services import stok_pilih_roll
from services.kota import kota_dari_lokasi, nama_kota, sama_kota
from services.roll_state import ditahan
from services.serempak import serempak

logger = logging.getLogger(__name__)
EPS = 0.01
#: Pilihan saat tidak ada satu lot yang cukup (keputusan pemilik: tunggu, bagi kiriman per lot, atau minta persetujuan).
PILIHAN: Tuple[Tuple[str, str, str], ...] = (
    ("split", "Bagi kiriman", "Lot terbesar dikirim dulu. Sisanya menunggu lot yang sama atau persetujuan toko."),
    ("approved_mix", "Toko sudah setuju campur lot", "Semua dicadangkan sekarang. Isi nama orang toko yang setuju."),
    ("wait", "Tunggu satu lot yang cukup", "Belum ada yang dicadangkan sampai satu lot cukup untuk semuanya."),
)
#: Kalimat bagi yang tidak boleh mencatat persetujuan toko (pilihannya sendiri tidak ditawarkan kepadanya).
MINTA_SALES = "minta sales mencatat persetujuan toko"
#: Nilai `tunggu`: hanya bila SELURUH jumlahnya ada (VP-3, toko menunggu satu versi warna yang cukup). True = satu lot yang cukup (G1-D).
PENUH = "penuh"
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
    mutu_minimum: str                         # mutu terendah toko (LN-012); tidak berlaku di barang ber-`grade_wajib`

    @property
    def wajib_satu(self) -> bool:
        return roll_service.wajib_satu_lot(self.kebijakan)

    def disetujui(self, product_id: str) -> List[str]:
        return list(dict.fromkeys(x for p in self.persetujuan if p.get("product_id") == product_id
                                  for x in p.get("lots") or []))


def tempat(kota: str, site_id: str, metode: Any, per_barang: Optional[Dict[str, Dict[str, Any]]] = None) -> Dict[str, Any]:
    """Isian tempat pada kebijakan: kota pilihan, lokasi (bila pasti), dan apakah toko mengambil sendiri — ambil sendiri
    hanya boleh memakai stok kota itu; dikirim = kota itu dulu, baru kota lain. G4-A — `per_barang` = barang yang diambil
    sendiri pada pesanan yang sisanya dikirim (`rencana_kirim.tempat_barang`)."""
    return {"_kota": kota or "", "_site_id": site_id or "", "_ambil": str(metode or "").strip().lower() == "ambil",
            "_per_barang": per_barang or {}}


def _tempat_barang(ctx: "KonteksPesanan", product_id: str) -> Dict[str, Any]:
    """Kebijakan dengan isian tempat untuk barang itu."""
    return {**ctx.kebijakan, **((ctx.kebijakan.get("_per_barang") or {}).get(product_id) or {})}


def kota_kirim(order: Dict[str, Any]) -> str:
    """Kota tujuan barang. `customer_city` = domisili toko (G2-A), hanya dipakai bila pesanan lama tanpa kota kirim."""
    return order.get("shipping_city") or order.get("customer_city") or ""


async def dari_pesanan(order: Dict[str, Any]) -> KonteksPesanan:
    """Konteks pesanan TERSIMPAN. Aturan lot = aturan toko hari ini (kartu pelanggan), sama dengan ubah pesanan."""
    from services.config_service import get_allocation_policy
    customer = await db.customers.find_one({"id": order.get("customer_id")}, {"_id": 0}) or {}
    return _konteks(order, await get_allocation_policy(order.get("entity_id") or "", customer),
                    await stok_pilih_roll.minimum_toko(order.get("customer_id") or ""))


async def dari_banyak(orders: Iterable[Dict[str, Any]]) -> Dict[str, KonteksPesanan]:
    """`dari_pesanan` untuk banyak pesanan sekaligus → {id: konteks}. Toko, pengaturan PT, urutan kota cadangan, dan kota lokasi
    dibaca sekali; hasilnya sama."""
    from services.config_service import get_allocation_policy, get_effective_settings
    from services.kota import baris_cadangan
    semua = {o["id"]: o for o in orders}
    toko = {c["id"]: c async for c in db.customers.find(
        {"id": {"$in": sorted({o.get("customer_id") or "" for o in semua.values()})}}, {"_id": 0})} if semua else {}
    atur = {pt: (await get_effective_settings(pt), await baris_cadangan(pt)) for pt in {o.get("entity_id") or "" for o in semua.values()}}
    lokasi = {x: await kota_dari_lokasi(x) for x in {o["fulfillment_site_id"] for o in semua.values()
                                                    if o.get("fulfillment_site_id") and not o.get("fulfillment_city")}}
    kebijakan = {k: {**await get_allocation_policy(k[0], toko.get(k[1]) or {}, settings=atur[k[0]][0]), "_cadangan": atur[k[0]][1]}
                 for k in {(o.get("entity_id") or "", o.get("customer_id") or "") for o in semua.values()}}
    batas = await stok_pilih_roll.minimum_banyak(o.get("customer_id") or "" for o in semua.values())
    return {oid: _konteks({**o, "fulfillment_city": o.get("fulfillment_city") or lokasi.get(o.get("fulfillment_site_id") or "", "")},
                          kebijakan[(o.get("entity_id") or "", o.get("customer_id") or "")], batas.get(o.get("customer_id") or "", ""))
            for oid, o in semua.items()}


def _konteks(order: Dict[str, Any], policy: Dict[str, Any], mutu_minimum: str) -> KonteksPesanan:
    bs = (order.get("quality_class") or "") == "bs"
    from services import rencana_kirim as rk
    return KonteksPesanan(
        order_id=order["id"], entity_id=order.get("entity_id") or "", customer_id=order.get("customer_id") or "",
        kota_pelanggan=kota_kirim(order),
        kebijakan={**policy, **tempat(order.get("fulfillment_city"), order.get("fulfillment_site_id"),
                                      order.get("fulfillment_method"), rk.tempat_barang(rk.baca(order)))},
        persetujuan=tuple(order.get("lot_approvals") or []),
        grade_wajib={it["product_id"]: ("BS" if bs else it.get("required_grade") or "")
                     for it in order.get("items") or [] if it.get("product_id")}, mutu_minimum=mutu_minimum)


def dari_checkout(*, order_id: str, entity_id: str, customer_id: str, kota_pelanggan: str, kebijakan: Dict[str, Any],
                  grade_wajib: Dict[str, str], mutu_minimum: str) -> KonteksPesanan:
    """Konteks pesanan yang SEDANG dibuat (belum tersimpan, belum ada lot acuan). `mutu_minimum` = `stok_pilih_roll.minimum_toko`."""
    return KonteksPesanan(order_id=order_id, entity_id=entity_id, customer_id=customer_id, kota_pelanggan=kota_pelanggan,
                          kebijakan=dict(kebijakan or {}), persetujuan=(), grade_wajib=dict(grade_wajib),
                          mutu_minimum=mutu_minimum)


async def kota_ambil(ctx: KonteksPesanan, product_id: str = "") -> str:
    """Kota tempat toko mengambil sendiri; "" = pesanan dikirim (atau pesanan lama tanpa kota): semua kota boleh."""
    k = _tempat_barang(ctx, product_id)
    return (k.get("_kota") or await kota_dari_lokasi(k.get("_site_id") or "")) if k.get("_ambil") else ""


async def gudang_luar(ctx: KonteksPesanan, product_id: str = "") -> Dict[str, str]:
    """{id gudang: nama kotanya} yang TIDAK boleh melayani pesanan ini: ambil sendiri hanya memakai stok kota tempat
    ambilnya. {} = tidak ada larangan. Satu-satunya aturan kota untuk roll yang ditunjuk (layar pemenuhan, Ganti Roll,
    beli per roll) dan untuk melepas roll saat pesanan jadi ambil sendiri; pencadangan otomatis menyaringnya di
    `roll_service._build_allocation_plan`."""
    kota = await kota_ambil(ctx, product_id)
    return await gudang_di_luar(kota) if kota else {}


async def gudang_di_luar(kota: str, whs: Optional[Dict[str, Dict[str, Any]]] = None) -> Dict[str, str]:
    """{id gudang: nama kotanya} untuk gudang di luar `kota`; `whs` = `roll_service._gudang_alokasi()` yang sudah dibaca."""
    return {wid: nama_kota(w.get("_kota")) or w.get("name") or "kota lain"
            for wid, w in (whs or await roll_service._gudang_alokasi()).items() if not sama_kota(w.get("_kota"), kota)}


async def layak(ctx: KonteksPesanan, product_id: str, rolls: List[Dict[str, Any]], whs: Dict[str, Dict[str, Any]],
                baris_bs: bool) -> List[Dict[str, Any]]:
    """Roll (sudah dibaca) yang boleh dipakai pesanan ini, aturan yang sama dengan `cadangkan`: PT, kota ambil, mutu, penyisihan,
    asal retur. Lotnya diputuskan perencana. Dipakai `hak_roll` supaya janji tidak menahan roll yang tidak bisa diambilnya."""
    kota = await kota_ambil(ctx, product_id)
    luar = await gudang_di_luar(kota, whs) if kota else {}
    return await roll_service.saring_layak(
        [r for r in rolls if (r.get("owner_entity_id") or "") == ctx.entity_id and r.get("warehouse_id") not in luar],
        product_id, ctx.entity_id, ctx.order_id, ctx.customer_id, ctx.grade_wajib.get(product_id, ""), baris_bs, ctx.mutu_minimum)


async def layak_pt_lain(order_id: str, product_id: str, pt_asal: str, rolls: List[Dict[str, Any]]) -> Tuple[List[Dict[str, Any]], float, float]:
    """Roll PT `pt_asal` yang dipilih sistem untuk pesanan ini (transfer antar-PT yang hanya menyebut jumlah): saringan yang sama dengan pencadangan
    otomatis. Kotanya tidak diperiksa, rollnya berpindah pemilik di tempat. → (yang layak, panjang yang mutunya di bawah batas toko, panjang yang grade-nya belum diisi)."""
    from services.bs_penjualan import baris_bs
    order = await db.sales_orders.find_one({"id": order_id}, {"_id": 0}) if order_id else None
    if not order:
        return rolls, 0.0, 0.0
    ctx = await dari_pesanan(order)
    item = next((i for i in order.get("items") or [] if i.get("product_id") == product_id), {})
    boleh = await roll_service.saring_layak(rolls, product_id, pt_asal, ctx.order_id, ctx.customer_id, ctx.grade_wajib.get(product_id, ""),
                                            baris_bs(order, item), ctx.mutu_minimum)
    sebab = await _sebab_mutu(ctx, product_id, rolls)
    kosong = sum(roll_service.free_length(r) for r in rolls if sebab.get(r["id"]) == stok_pilih_roll.BELUM_DIISI)
    return boleh, round(sum(roll_service.free_length(r) for r in rolls if r["id"] in sebab) - kosong, 2), round(kosong, 2)


async def syarat_barang(order: Dict[str, Any], product_id: str, lokasi: Optional[Dict[str, str]] = None) -> Dict[str, str]:
    """{"kota": tempat ambil ("" = dikirim, semua kota), "grade": grade wajib} satu barang, dari pesanan tersimpan. Versi ringan
    `dari_pesanan` untuk menghitung banyak pesanan sekaligus; `lokasi` = {id lokasi: kotanya} yang sudah dibaca."""
    from services import rencana_kirim as rk
    k = tempat(order.get("fulfillment_city"), order.get("fulfillment_site_id"), order.get("fulfillment_method"))
    if len(order.get("rencana_kirim") or []) > 1:
        k = {**k, **(rk.tempat_barang(rk.baca(order)).get(product_id) or {})}
    kota, site, lokasi = k["_kota"], k["_site_id"], {} if lokasi is None else lokasi
    if k["_ambil"] and not kota and site:
        if site not in lokasi:
            lokasi[site] = await kota_dari_lokasi(site)
        kota = lokasi[site]
    grade = "BS" if order.get("quality_class") == "bs" else next(
        (i.get("required_grade") or "" for i in order.get("items") or [] if i.get("product_id") == product_id), "")
    return {"kota": kota if k["_ambil"] else "", "grade": grade}


async def lot_acuan(ctx: KonteksPesanan, product_id: str, tanpa: Iterable[str] = ()) -> List[str]:
    """Lot yang sudah dipegang atau dikirim pesanan ini untuk barang itu (terbanyak dulu). `tanpa` = roll yang akan
    dilepas, jadi tidak ikut mengikat."""
    if not ctx.order_id:
        return []
    return lot_dipegang(ctx, product_id, await db.inventory_rolls.find(
        {"id": {"$nin": list(tanpa)}, "product_id": product_id, "$or": [{"reserved_ref.id": ctx.order_id, "status": {"$in": STATUS_ACUAN}},
                                                                        {"length_reservations.ref.id": ctx.order_id}]},
        {"_id": 0, "product_id": 1, "status": 1, "lot": 1, "dye_lot": 1, "length_remaining": 1, "reserved_ref": 1,
         "length_reservations": 1}).to_list(None))


def lot_dipegang(ctx: KonteksPesanan, product_id: str, rolls: Iterable[Dict[str, Any]]) -> List[str]:
    """`lot_acuan` dari roll yang sudah dibaca (`pasokan_bebas.roll_dipegang`); roll pesanan atau barang lain dilewati."""
    per: Dict[str, float] = {}
    for r in rolls:
        utuh = (r.get("reserved_ref") or {}).get("id") == ctx.order_id and r.get("status") in STATUS_ACUAN
        if r.get("product_id") != product_id or not (utuh or any(
                (x.get("ref") or {}).get("id") == ctx.order_id for x in r.get("length_reservations") or [])):
            continue
        n = (float(r.get("length_remaining") or 0) if utuh else
             sum(float(x.get("qty") or 0) for x in r.get("length_reservations") or []
                 if (x.get("ref") or {}).get("id") == ctx.order_id))
        k = roll_service.kelompok_lot(r, ctx.kebijakan)
        per[k] = per.get(k, 0.0) + n
    return sorted(per, key=lambda x: (-per[x], x))


async def lot_barang(ctx: KonteksPesanan, product_id: str) -> set:
    """Semua lot nyata barang itu milik PT pesanan (termasuk yang sudah dipegang atau dikirim)."""
    return {roll_service.kelompok_lot(r, ctx.kebijakan) async for r in db.inventory_rolls.find(
        {"product_id": product_id, "owner_entity_id": ctx.entity_id}, {"_id": 0, "lot": 1, "dye_lot": 1})}


def tunggu_dari(penanda: Dict[str, Any]) -> Any:
    """`tunggu` untuk mengisi baris kekurangan ini (penandanya `lot_wait` / `versi_wait`)."""
    return PENUH if penanda.get("versi_wait") else bool(penanda.get("lot_wait"))


async def _kebijakan(ctx: KonteksPesanan, product_id: str, campur: bool, tunggu: Any, tanpa: Iterable[str] = (),
                     acuan: Optional[List[str]] = None) -> Dict[str, Any]:
    return {**_tempat_barang(ctx, product_id), "_lot_acuan": await lot_acuan(ctx, product_id, tanpa) if acuan is None else acuan,
            "_lot_disetujui": ctx.disetujui(product_id),
            "_lot_campur": bool(campur), "_lot_tunggu": bool(tunggu), "_tunggu_penuh": tunggu == PENUH}


async def pratinjau(ctx: KonteksPesanan, product_id: str, qty: float, tanpa: Iterable[str] = (),
                    tunggu: Any = False) -> Dict[str, Any]:
    """Rencana satu baris tanpa mencadangkan. `lot_blocked_qty` > 0 = ada di lot lain, perlu pilihan/persetujuan toko.
    `tanpa` = roll pesanan ini yang akan dilepas; `tunggu` seperti `cadangkan`."""
    return await roll_service.preview_line_allocation(
        product_id, qty, ctx.kota_pelanggan, ctx.entity_id, await _kebijakan(ctx, product_id, False, tunggu, tanpa),
        order_id=ctx.order_id, customer_id=ctx.customer_id, required_grade=ctx.grade_wajib.get(product_id, ""), mutu_minimum=ctx.mutu_minimum)


async def stok_layak(ctx: KonteksPesanan, product_id: str, qty: float, tanpa: Iterable[str] = (),
                     tunggu: Any = False) -> Dict[str, Any]:
    """Stok sendiri yang BENAR-BENAR bisa dicadangkan pesanan ini (kelayakan roll, cadangan makloon, dan kota ambil sama
    dengan `cadangkan`) untuk layar pemenuhan: `available`, `by_warehouse` (jumlahnya sama), `rolls`, `usable_qty` &
    `lot_blocked_qty` (aturan lot toko untuk `qty`), `stock_elsewhere`, `city_note`."""
    plan = await pratinjau(ctx, product_id, qty, tanpa, tunggu)
    rolls = await roll_service.roll_layak(product_id, ctx.entity_id, ctx.order_id, ctx.customer_id,
                                          ctx.grade_wajib.get(product_id, ""), mutu_minimum=ctx.mutu_minimum)
    whs = await roll_service._gudang_alokasi()
    luar = await gudang_luar(ctx, product_id)
    rolls = [r for r in rolls if r["warehouse_id"] not in luar]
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
    if r.get("status") in ("hold", "blocked") or ditahan(r):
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
    luar = await gudang_luar(ctx, product_id)
    if r["warehouse_id"] in luar:
        return kalimat_kota(luar[r["warehouse_id"]], await kota_ambil(ctx, product_id))
    layak = {x["id"] for x in await roll_service.roll_layak(product_id, ctx.entity_id, ctx.order_id, ctx.customer_id,
                                                            ctx.grade_wajib.get(product_id, ""), mutu_minimum=ctx.mutu_minimum)}
    if roll_id in layak:
        return ""
    if batas := (await _sebab_mutu(ctx, product_id, [r])).get(roll_id):
        return f"{BELUM_DIISI}, isi dulu sebelum dipakai toko ini" if batas == BELUM_DIISI else f"{DI_BAWAH_BATAS}{await _rinci_mutu(batas)}"
    from services import hak_roll   # G5-B — seluruh sisanya sudah dijanjikan ke pesanan lain
    hak = await hak_roll.hitung([product_id], ctx.entity_id)
    if hak.lain(roll_id, ctx.order_id) + EPS >= roll_service.free_length(r):
        return f"sudah dijanjikan ke {' dan '.join(hak.nomor(roll_id, ctx.order_id))}"
    from services import return_identity_service as rid
    if rid.blocked_for(r, ctx.customer_id) and await rid.block_policy_on(ctx.entity_id):
        return "berasal dari retur toko ini sendiri"
    return f"grade {r.get('grade') or 'kosong'} tidak cocok untuk baris ini"


async def cadangkan(ctx: KonteksPesanan, product_id: str, qty: float, *, sebagian: bool, campur: bool = False,
                    tunggu: Any = False, makloon_override: bool = False, makloon_prompt: bool = False,
                    hanya_janji: bool = False) -> Tuple[List[Dict[str, Any]], Dict[str, Any]]:
    """Cadangkan otomatis → (alokasi per gudang, angka rencana). `campur` = toko setuju campur untuk pencadangan ini;
    `tunggu` = hanya bila satu lot cukup untuk seluruh `qty`, atau (`PENUH`) bila seluruh `qty` ada; `hanya_janji` = hanya roll dari kedatangan yang sudah dijanjikan ke
    pesanan ini. Bagian yang dijanjikan ke pesanan lain tidak pernah ikut (`hak_roll`)."""
    info: Dict[str, Any] = {"lot_blocked_qty": 0.0, "other_lots": [], "stock_elsewhere": []}
    allocs = await roll_service.allocate_and_reserve_rolls(
        product_id, round(float(qty), 2), ctx.kota_pelanggan, ctx.entity_id, ctx.order_id, allow_partial=sebagian,
        policy={**await _kebijakan(ctx, product_id, campur, tunggu), "_hanya_janji": hanya_janji}, customer_id=ctx.customer_id,
        makloon_override=makloon_override, makloon_prompt=makloon_prompt,
        required_grade=ctx.grade_wajib.get(product_id, ""), info=info, mutu_minimum=ctx.mutu_minimum)
    return allocs, info


# ── roll pilihan orang ──────────────────────────────────────────────────────────────────────────────────────────────
async def _baris_roll(roll_ids: Iterable[str]) -> List[Dict[str, Any]]:
    ids = [x for x in dict.fromkeys(roll_ids or []) if x]
    rows = {r["id"]: r async for r in db.inventory_rolls.find(
        {"id": {"$in": ids}}, {"_id": 0, "id": 1, "lot": 1, "dye_lot": 1, "length_remaining": 1, "length_reserved": 1})}
    return [rows[x] for x in ids if x in rows]


async def kelompok_roll(ctx: KonteksPesanan, roll_ids: Iterable[str]) -> List[str]:
    return list(dict.fromkeys(roll_service.kelompok_lot(r, ctx.kebijakan) for r in await _baris_roll(roll_ids)))


def kalimat_kota(di: str, ambil: str) -> str:
    return f"ada di {di}, sedangkan toko mengambil sendiri di {nama_kota(ambil)}"


async def periksa_kota(ctx: KonteksPesanan, product_id: str, roll_ids: Iterable[str]) -> None:
    """409 `ROLL_OTHER_CITY` bila roll pilihan (stok sendiri) ada di luar kota tempat ambil. Roll PT lain tidak diperiksa:
    ia dipindah dulu lewat Keputusan Pemenuhan."""
    luar = await gudang_luar(ctx, product_id)
    ids = [x for x in roll_ids or [] if x]
    if not (luar and ids):
        return
    salah = [r async for r in db.inventory_rolls.find(
        {"id": {"$in": ids}, "owner_entity_id": ctx.entity_id, "warehouse_id": {"$in": list(luar)}},
        {"_id": 0, "id": 1, "roll_no": 1, "warehouse_id": 1})]
    if not salah:
        return
    p, kota = await db.products.find_one({"id": product_id}, {"_id": 0, "name": 1}) or {}, await kota_ambil(ctx, product_id)
    di = " dan ".join(dict.fromkeys(luar[r["warehouse_id"]] for r in salah))
    raise HTTPException(status_code=409, detail={
        "code": "ROLL_OTHER_CITY", "product_id": product_id, "roll_ids": [r["id"] for r in salah],
        "message": (f"{p.get('name') or 'Barang ini'}: roll {', '.join(r.get('roll_no') or r['id'] for r in salah)} "
                    f"{kalimat_kota(di, kota)}. Pilih roll di {nama_kota(kota)}.")})


DI_BAWAH_BATAS, BELUM_DIISI = "di bawah batas mutu toko ini", stok_pilih_roll.BELUM_DIISI


async def _sebab_mutu(ctx: KonteksPesanan, product_id: str, rolls: Iterable[Dict[str, Any]]) -> Dict[str, str]:
    """{roll: sebabnya} untuk roll yang tidak memenuhi batas mutu toko (`id`, `grade`)."""
    if not ctx.mutu_minimum or ctx.grade_wajib.get(product_id):
        return {}
    kode = (await stok_pilih_roll.kode_mutu([product_id])).get(product_id)
    return {r["id"]: a for r in rolls if (a := stok_pilih_roll.alasan_batas(ctx.mutu_minimum, r.get("grade"), kode))}


async def _rinci_mutu(alasan: str) -> str:
    """Mutunya hanya disebut kepada yang boleh melihat mutu (sales tidak)."""
    from services.field_visibility import pelaku_boleh_lihat
    return f" ({alasan})" if await pelaku_boleh_lihat("grade") else ""


async def periksa_mutu(ctx: KonteksPesanan, product_id: str, roll_ids: Iterable[str]) -> None:
    """LN-012 — 409 `GRADE_DITOLAK` bila roll yang ditunjuk orang bermutu di bawah batas toko, milik PT mana pun."""
    ids = [x for x in roll_ids or [] if x]
    if not (ctx.mutu_minimum and ids):
        return
    rolls = [r async for r in db.inventory_rolls.find({"id": {"$in": ids}}, {"_id": 0, "id": 1, "roll_no": 1, "grade": 1})]
    sebab = await _sebab_mutu(ctx, product_id, rolls)
    if not sebab:
        return
    p = await db.products.find_one({"id": product_id}, {"_id": 0, "name": 1}) or {}

    def nomor(kosong: bool) -> str:
        return ", ".join(r.get("roll_no") or r["id"] for r in rolls if r["id"] in sebab and (sebab[r["id"]] == BELUM_DIISI) == kosong)
    rendah, kosong = nomor(False), nomor(True)
    rinci = await _rinci_mutu("; ".join(dict.fromkeys(a for a in sebab.values() if a != BELUM_DIISI))) if rendah else ""
    raise HTTPException(status_code=409, detail={
        "code": "GRADE_DITOLAK", "product_id": product_id, "roll_ids": list(sebab),
        "message": " ".join([f"{p.get('name') or 'Barang ini'}:", *([f"roll {rendah} {DI_BAWAH_BATAS}{rinci}. Pilih roll lain."] if rendah else []),
                             *([f"roll {kosong} {BELUM_DIISI}, sedangkan toko ini meminta batas mutu. Minta gudang atau QC mengisinya, atau pilih roll lain."] if kosong else [])])})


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
                       acuan: Optional[List[str]] = None, campur: bool = False, kembali: bool = False) -> None:
    """Satu pemeriksaan roll yang ditunjuk orang: mutu terendah toko (409 `GRADE_DITOLAK`), kota tempat ambil (409 `ROLL_OTHER_CITY`), lalu
    lot toko (409 `LOT_NEEDS_APPROVAL` bila mencampur lot tanpa persetujuan). `campur` = toko sudah setuju campur; `kembali` = roll yang
    tadinya memang dipegang pesanan ini, jadi mutunya tidak diperiksa ulang."""
    await periksa_mutu(ctx, product_id, () if kembali else roll_ids)
    await periksa_kota(ctx, product_id, roll_ids)
    lots = [] if campur else await lot_baru(ctx, product_id, roll_ids, acuan)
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
                         acuan: Optional[List[str]] = None, campur: bool = False,
                         kembali: bool = False) -> List[Dict[str, Any]]:
    """Cadangkan roll PILIHAN orang ({roll_id, take_qty}) sesudah `periksa_roll`. `campur` = toko setuju campur. Bagian roll yang
    sudah dijanjikan ke pesanan lain ditolak (409 `ROLL_DIJANJIKAN`), kecuali `kembali` = mengembalikan roll yang tadinya
    memang dipegang pesanan ini (perubahannya gagal)."""
    if not lines:
        return []
    await periksa_roll(ctx, product_id, [ln["roll_id"] for ln in lines], acuan, campur, kembali)
    return await roll_service.reserve_specific_rolls(lines, {"type": "sales_order", "id": ctx.order_id},
                                                     product_id=product_id, periksa_janji=not kembali, pelanggan=ctx.customer_id)


async def saring_roll(ctx: KonteksPesanan, product_id: str, roll_ids: List[str], qty: float) -> Tuple[List[str], List[str]]:
    """(roll yang boleh langsung dicadangkan, roll yang menunggu persetujuan toko) — untuk barang yang datang khusus
    pesanan ini. Tanpa lot acuan: satu lot yang cukup, bila tidak ada lot terbesar. Yang tiba di luar kota tempat ambil
    tidak dicadangkan dan tidak ditahan (kekurangannya tetap terlihat di layar pemenuhan), begitu juga yang mutunya di bawah batas toko."""
    luar = await gudang_luar(ctx, product_id)
    if ctx.mutu_minimum:
        rendah = await _sebab_mutu(ctx, product_id, [r async for r in db.inventory_rolls.find({"id": {"$in": list(roll_ids)}}, {"_id": 0, "id": 1, "grade": 1})])
        roll_ids = [x for x in roll_ids if x not in rendah]
    if luar:
        di_luar = {r["id"] async for r in db.inventory_rolls.find(
            {"id": {"$in": list(roll_ids)}, "warehouse_id": {"$in": list(luar)}}, {"_id": 0, "id": 1})}
        roll_ids = [x for x in roll_ids if x not in di_luar]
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


def periksa_penyetuju(data: Optional[Dict[str, Any]], hal: str = "lot berbeda") -> Dict[str, str]:
    """Nama orang toko yang setuju wajib (≥ 3 huruf); catatan opsional."""
    from input_rules import count_letters
    nama = str((data or {}).get("approved_by") or "").strip()
    if count_letters(nama) < 3:
        raise HTTPException(status_code=400, detail=f"Isi nama orang toko yang menyetujui {hal} (minimal 3 huruf).")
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


async def tahanan_mutu(ctx: KonteksPesanan, product_id: str, kurang: float) -> Dict[str, Any]:
    """LN-012 — {"mutu_tahan": {qty, belum_diisi, at}} untuk baris kekurangan: kainnya ada, tetapi mutunya di bawah batas toko (`qty`) atau grade-nya
    belum diisi. {} = bukan itu sebabnya."""
    if kurang <= EPS or not ctx.mutu_minimum or ctx.grade_wajib.get(product_id):
        return {}
    n, kosong = await roll_service.mutu_tertahan(product_id, ctx.entity_id, ctx.order_id, ctx.customer_id, ctx.mutu_minimum,
                                         await gudang_luar(ctx, product_id))
    return {"mutu_tahan": {"qty": round(min(n, kurang), 2), "belum_diisi": round(min(kosong, kurang), 2), "at": now_iso()}} if n + kosong > EPS else {}


async def penanda_segar(ctx: KonteksPesanan, order: Dict[str, Any], product_id: str, kurang: float) -> Dict[str, Any]:
    """Penanda baris kekurangan sesudah roll pesanan diubah orang (Ganti Roll, lepas sebagian): `lot_wait` dan kedatangan
    yang sudah dijanjikan dibawa, `lot_hold` dan `mutu_tahan` dihitung ulang dari stok sekarang."""
    out = {k: v for k, v in penanda_lama(order, product_id).items() if k != "lot_hold"}
    tahan = tahanan_lot(await pratinjau(ctx, product_id, kurang)) if ctx.wajib_satu and kurang > EPS else None
    return {**out, **({"lot_hold": tahan} if tahan else {}), **await tahanan_mutu(ctx, product_id, kurang)}


def baris_kekurangan(item: Dict[str, Any], entity_id: str, kota: str, dicadangkan: float, kurang: float,
                     penanda: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """Satu bentuk baris `sales_orders.backorders` (dulu disalin di empat tempat)."""
    return {**(penanda or {}), "id": new_id("bo"), "product_id": item["product_id"], "sku": item.get("sku", ""),
            "product_name": item.get("product_name", ""), "entity_id": entity_id, "customer_city": kota,
            "requested_qty": round(float(item.get("base_quantity") or item.get("quantity") or 0), 2),
            "reserved_qty": dicadangkan, "backorder_qty": kurang, "status": "waiting_stock",
            "created_at": now_iso(), "updated_at": now_iso()}


def penanda_lama(order: Dict[str, Any], product_id: str) -> Dict[str, Any]:
    """Penanda baris kekurangan yang masih terbuka, dibawa saat baris itu disusun ulang: `lot_wait`, `versi_wait`, `lot_hold`, `kedatangan`, dan
    (sesudah rollnya dilepas orang) `stok_sejak` = hanya roll yang bebas sesudah saat itu yang mengisinya sendiri."""
    b = next((x for x in order.get("backorders") or [] if x.get("product_id") == product_id
              and x.get("status") != "fulfilled"), None) or {}
    return {k: b[k] for k in ("lot_wait", "versi_wait", "lot_hold", "kedatangan", "stok_sejak") if b.get(k)}


#: Isian pesanan yang ikut menentukan barang mana yang boleh dijanjikan kepadanya.
_MENGUBAH_JANJI = {"backorders", "fulfillment_method", "fulfillment_site_id", "fulfillment_city", "rencana_kirim"}


async def simpan_pesanan(saring: Dict[str, Any], ubah: Dict[str, Any], *, aktor: Any = None,
                         catatan: str = "", bagikan: bool = True,
                         hanya_dari: Any = pintu_status._BEBAS) -> Optional[Dict[str, Any]]:
    """Tulis satu pesanan yang kekurangannya ikut berubah → pesanan sesudahnya (None = tidak ada yang cocok, tidak ada yang
    ditulis). Baris kekurangan yang dihapus, terisi, ditutup, atau mengecil melepas roll tahanannya di sini, supaya tidak
    ada jalan yang lupa (dulu Ubah Pesanan dan Ganti Roll meninggalkan roll tertahan). G5-B — ikatan kedatangannya dan
    ikatan pesanan LAIN atas barang yang sama ikut dihitung ulang (`bagikan_ulang`). `bagikan=False`: orangnya masih memilih
    rollnya sendiri sesudah ini, jadi yang bebas belum diisikan (haknya tetap dihitung). `hanya_dari`: lihat `pintu_status`."""
    from services import syarat_kirim
    from services.backorder_service import ACTIVE, ISI_TERTUNDA, isi_yang_dilepas
    ubah = await syarat_kirim.cabut_bila_berakhir(saring, ubah)   # C5 — pesanan yang berakhir tidak menunggu syarat bayar lagi
    isi = ubah.get("$set") or {}
    berubah = bool(_MENGUBAH_JANJI & isi.keys()) or (isi.get("status") or ACTIVE[0]) not in ACTIVE
    dulu = await db.sales_orders.find_one(saring, {"_id": 0, "items.product_id": 1, "backorders.product_id": 1}) if berubah else None
    order = await pintu_status.ambil("sales_orders", saring, ubah, aktor=aktor, catatan=catatan, hanya_dari=hanya_dari)
    if order and berubah:
        await rapikan_tahanan(order)
        await bagikan_ulang(order, dulu, bagikan)
    if order and "allocations" in isi and order.get(syarat_kirim.TERTAHAN):   # C5 — barang yang menunggu mungkin sudah keluar dari pesanannya
        from services.fulfillment_status import cabut_tanda_basi
        await cabut_tanda_basi(order["id"])
    if order and order.get(ISI_TERTUNDA) and "saga_lock" in (ubah.get("$unset") or {}):   # kuncinya lepas di tulisan ini
        await isi_yang_dilepas([order["id"]])
    return order


async def rapikan(order: Dict[str, Any]) -> None:
    """Ekor `simpan_pesanan` untuk pesanan yang tersimpan tetapi prosesnya mati sebelum sampai ke sini (aman diulang)."""
    await rapikan_tahanan(order)
    await bagikan_ulang(order)


async def bagikan_ulang(order: Dict[str, Any], dulu: Optional[Dict[str, Any]] = None, bagikan: bool = True) -> None:
    """G5-B — kekurangan atau roll pesanan ini berubah: ikatan semua pesanan yang menunggu barang yang sama dihitung ulang, dan
    roll yang bebas diisikan ke pemiliknya (`pembagian`: sesudah permintaannya dijawab). Dulu pesanan yang batal atau dikurangi
    hanya mengurus dirinya sendiri: layar pesanan lain menulis "cukup" tetapi janjinya tidak pernah tersimpan, lalu hilang tanpa
    kabar saat PO ditutup. `dulu` = isinya sebelum berubah (barang yang dihapus ikut). `order["backorders"]` diperbarui."""
    from services import pembagian
    ids = {x.get("product_id") for o in (order, dulu or {}) for f in ("items", "backorders") for x in o.get(f) or []} - {None, ""}
    kumpul = _kumpulan.get()
    if kumpul is not None:
        kumpul.setdefault(order.get("entity_id") or "", set()).update(ids)
        return
    pt = order.get("entity_id") or ""
    if order.get("backorders"):   # ikatannya sendiri ikut tampil di jawaban
        await segarkan_ikatan(pt, ids)
    if bagikan:
        await pembagian.tawarkan((pt, x) for x in sorted(ids))
    if order.get("backorders"):
        order["backorders"] = (await db.sales_orders.find_one({"id": order["id"]}, {"_id": 0, "backorders": 1}) or {}
                               ).get("backorders") or []


#: Barang yang ikatannya dihitung ulang sekaligus di akhir `segarkan_sekali` ({PT: {barang}}).
_kumpulan: ContextVar[Optional[Dict[str, set]]] = ContextVar("ikatan_dikumpulkan", default=None)


@asynccontextmanager
async def segarkan_sekali():
    """Mengisi banyak pesanan berturut-turut: ikatannya cukup dihitung ulang sekali di akhir. Di antaranya janji yang tersimpan
    boleh basi: yang sudah dipegang pesanannya tidak lagi dihitung sebagai janji (`hak_roll.tersisa`)."""
    if _kumpulan.get() is not None:
        yield
        return
    kumpul: Dict[str, set] = {}
    tanda = _kumpulan.set(kumpul)
    try:
        yield
    finally:
        _kumpulan.reset(tanda)
        for pt, ids in kumpul.items():
            await segarkan_ikatan(pt, ids)


@asynccontextmanager
async def _kunci_kedatangan(entity_id: str, product_ids: Iterable[str]):
    """Satu per satu per barang × PT (mutex yang sama dengan cadangan makloon, kedaluwarsa sendiri)."""
    from services.makloon_roll_lock import _acquire, _release_mutex
    pegang: List[str] = []
    try:
        for pid in sorted(set(product_ids)):
            await _acquire(f"datang:{entity_id}:{pid}")
            pegang.append(f"datang:{entity_id}:{pid}")
        yield
    finally:
        await serempak(pegang, _release_mutex)


async def ikat_kedatangan(order: Dict[str, Any]) -> List[Dict[str, Any]]:
    """G5-B — pesanan baru: ikat bagian kekurangannya yang bisa ditutup barang yang akan datang, supaya barang yang sama tidak
    dijanjikan dua kali. Pembagiannya dari `pasokan_bebas.baris` (satu hitungan), dicatat di baris kekurangannya (`kedatangan`,
    lihat `_tulis_ikatan`) di bawah kunci per barang × PT: dua pesanan bersamaan dilayani bergiliran dan yang kedua hanya
    mendapat sisanya. Ikut hilang bersama baris itu (batal, dilepas, terisi). Selebihnya tetap Pending "belum ada pasokan".
    Tidak pernah menggagalkan pesanan: kalau tidak sempat mengikat, kekurangannya tetap di antrean. →
    `pasokan_bebas.pasokan_pesanan`; `order["backorders"]` diperbarui."""
    from services import pasokan_bebas as pb
    if not pb.kekurangan_pesanan(order):
        return []
    rows = await segarkan_ikatan(order.get("entity_id") or "", pb.kekurangan_pesanan(order))
    try:
        order["backorders"] = (await db.sales_orders.find_one({"id": order["id"]}, {"_id": 0, "backorders": 1}) or {}
                               ).get("backorders") or []
        return await pb.pasokan_pesanan(order, rows)
    except Exception as exc:  # noqa: BLE001 — pesanan sudah tersimpan
        logger.warning("[alokasi] pasokan %s belum terbaca: %s", order.get("number"), exc)
        return []


async def kedatangan_berubah(dok: Optional[Dict[str, Any]], *product_ids: str) -> None:
    """Pasokan sebuah dokumen berubah (PO lahir, disetujui, naik, mundur, ditutup kurang, batal, atau hasil periksa mutunya
    keluar) → ikatan pesanan yang menunggu barangnya mengikuti saat itu juga, menurut antrean yang berlaku. Dulu PO yang
    dibuat sesudah pesanan disimpan tetap "perkiraan" sampai pesanannya disimpan lagi. Tidak pernah menggagalkan aksinya."""
    if not dok:
        return
    ids = {*product_ids, *(i.get("product_id") for i in dok.get("items") or [])}
    async for so in db.sales_orders.find({"has_backorder": True, "backorders.kedatangan.doc_id": dok["id"]},
                                         {"_id": 0, "backorders.product_id": 1, "backorders.kedatangan.doc_id": 1}):
        ids |= {b["product_id"] for b in so["backorders"] if any(k["doc_id"] == dok["id"] for k in b.get("kedatangan") or [])}
    await barang_berubah(dok.get("entity_id") or "", ids)


async def pindahan_berubah(transfer: Optional[Dict[str, Any]]) -> None:
    """G5-B — tugas pindah barang (antar-gudang atau antar-PT) berangkat, tiba, ditolak, atau batal: rollnya berpindah tempat atau
    bebas lagi, jadi janji di PT pengirim dan penerima dihitung ulang. Dipanggil sesudah kunci tugasnya lepas."""
    t = transfer or {}
    if t.get("interco_return_pair_id") and t.get("status") in ("rejected", "cancelled"):   # P1-A — returnya tetap berlaku
        from services.interco_return_roll_service import sesudah_tugas_gugur
        await sesudah_tugas_gugur(t)
    ids = {t.get("product_id"), *(i.get("product_id") for i in t.get("items") or [])} - {None, ""}
    for pt in dict.fromkeys(t.get(k) for k in ("entity_id", "owner_entity_id", "source_entity_id", "dest_entity_id")):
        if pt and ids:
            await barang_berubah(pt, ids)


async def barang_berubah(entity_id: str, product_ids: Iterable[str]) -> None:
    """G5-B — roll barang itu ditahan, rusak, hilang, dikoreksi, dikembalikan, atau bebas lagi (`hak_roll.sesudah_fakta`): janji
    pindah ke barang yang masih ada, dan yang baru bebas ditawarkan ke pesanan yang menunggu."""
    from services import pembagian
    await pembagian.tawarkan((entity_id, x) for x in sorted(p for p in set(product_ids) if p))


@baca_sekali.selama_jalan
async def segarkan_ikatan(entity_id: str, product_ids: Iterable[str]) -> Optional[List[Dict[str, Any]]]:
    """Hitung ulang ikatan SEMUA pesanan PT itu yang menunggu barang-barang ini, sekali jalan di bawah kunci yang sama
    dengan simpan pesanan. Permintaan yang datang selagi hitungan lain berjalan digabung: cukup satu hitungan yang dimulai
    sesudahnya (`giliran`: `minta` = nomor permintaan terakhir, `selesai` = nomor yang sudah tercakup). → baris pasokan yang
    dipakai, None bila sudah tercakup hitungan lain atau tidak sempat."""
    from services import pasokan_bebas as pb
    ids = [p for p in dict.fromkeys(product_ids) if p]
    try:
        kurang = {p for o in await pb.pesanan_menunggu(ids, entity_id) for p in pb.kekurangan_pesanan(o)} if ids else set()
        ids = [p for p in ids if p in kurang]
        if not ids:
            return None
        giliran = {p: f"giliran:{entity_id}:{p}" for p in ids}
        await serempak(giliran.values(), lambda g: db.material_reservation_locks.update_one({"_id": g}, {"$inc": {"minta": 1}}, upsert=True))
        gugur: List[Dict[str, Any]] = []
        hasil: Dict[str, List[Dict[str, Any]]] = {}
        async with _kunci_kedatangan(entity_id, ids):
            for _ in range(2):   # yang meminta selagi ini menghitung (mungkin sudah menyerah menunggu) ikut dikerjakan
                isi = {d["_id"]: d async for d in db.material_reservation_locks.find({"_id": {"$in": list(giliran.values())}})}
                sampai = {p: isi[g]["minta"] for p, g in giliran.items() if g in isi and isi[g].get("selesai", 0) < isi[g]["minta"]}
                if not sampai:
                    break
                for ulang in range(6):   # dibaca ulang bila keadaan rollnya berubah selagi dihitung
                    await asyncio.sleep(0.15 * ulang)
                    pesanan = await pb.pesanan_menunggu(sampai, entity_id)
                    pegang = await pb.roll_dipegang(sampai, [o["id"] for o in pesanan])
                    dulu = await pb.sidik(list(sampai))
                    rows = await pb.baris(sampai, pesanan=pesanan, pegang=pegang)
                    if await pb.sidik(list(sampai)) == dulu:
                        break
                else:   # yang sedang mengubahnya menghitung ulang sendiri begitu selesai
                    raise RuntimeError("roll barangnya terus berubah")
                hasil.update({p: [r for r in rows if r["product_id"] == p] for p in sampai})
                gugur += await _tulis_ikatan([(o, [p for p in await pb.pasokan_pesanan(o, rows) if p["product_id"] in sampai])
                                              for o in pesanan], pegang)
                await serempak(sampai.items(), lambda x: db.material_reservation_locks.update_one(
                    {"_id": giliran[x[0]]}, {"$max": {"selesai": x[1]}}))
        await _kabari_gugur(gugur)
        return [r for d in hasil.values() for r in d] if len(hasil) == len(ids) else None
    except Exception as exc:  # noqa: BLE001 — dokumennya sudah tersimpan; job "Barang Pending Siap" mengulang
        logger.warning("[alokasi] ikatan kedatangan PT %s belum disegarkan: %s", entity_id, exc)
        return None


async def _tulis_ikatan(daftar: List[Tuple[Dict[str, Any], List[Dict[str, Any]]]],
                        roll_dipegang: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Satu-satunya penulis `sales_orders.backorders[].kedatangan`, dipanggil di bawah `_kunci_kedatangan`:
    [{source, doc_id, label, number, eta, qty, at, dipegang}] satu per dokumen. `dipegang` = roll dokumen itu yang sudah di
    tangan pesanan saat DIHITUNG (`roll_dipegang` = potret yang dipakai menghitung `pasokan`); yang bertambah sesudahnya berarti
    janjinya dipenuhi, bukan gugur. → janji yang gugur."""
    from services import pasokan_bebas as pb
    dok = {(k["source"], k["doc_id"]) for o, pasokan in daftar for k in
           [*(k for b in o["backorders"] for k in b.get("kedatangan") or []), *(k for p in pasokan for k in p["kedatangan"])]}
    pegang = await pb.dipegang(dok, {p["product_id"] for _, ps in daftar for p in ps}, [o["id"] for o, _ in daftar], roll_dipegang) if dok else {}
    gugur: List[Dict[str, Any]] = []
    for order, pasokan in daftar:
        for p in pasokan:
            # stok bebas yang sudah menjadi bagiannya (`hak_roll`) bukan kedatangan: tidak ditulis, dan bukan janji yang gugur
            pid, sisa = p["product_id"], [dict(k) for k in p["kedatangan"] if k["doc_id"]]
            dari_stok = round(sum(k["qty"] for k in p["kedatangan"] if not k["doc_id"]), 2)
            lama: Dict[Tuple[str, str], Dict[str, Any]] = {}
            baru: Dict[Tuple[str, str], Dict[str, Any]] = {}
            for b in order["backorders"]:
                butuh = float(b.get("backorder_qty") or 0)
                if b.get("product_id") != pid or b.get("status") == "fulfilled" or butuh <= EPS or not b.get("id"):
                    continue
                dulu = {(k["source"], k["doc_id"]): k for k in b.get("kedatangan") or []}
                isi: Dict[Tuple[str, str], Dict[str, Any]] = {}
                for k in sisa:
                    n, d = round(min(k["qty"], butuh), 2), (k["source"], k["doc_id"])
                    if n <= EPS:
                        continue
                    k["qty"], butuh = round(k["qty"] - n, 2), round(butuh - n, 2)
                    x = isi.setdefault(d, {**{f: k[f] for f in ("source", "doc_id", "label", "number", "eta")}, "qty": 0.0,
                                           "at": (dulu.get(d) or {}).get("at") or now_iso(),
                                           "dipegang": round(pegang.get((order["id"], pid, d), 0.0), 2)})
                    x.update(qty=round(x["qty"] + n, 2), **({f: k[f] for f in ("label", "eta")} if k["eta"] else {}))
                if list(isi.values()) != (b.get("kedatangan") or []):
                    res = await db.sales_orders.update_one(
                        {"id": order["id"], "backorders": {"$elemMatch": {"id": b["id"], "backorder_qty": b["backorder_qty"]}}},
                        {"$set": {"backorders.$.kedatangan": list(isi.values())}})
                    if not res.matched_count:   # pesanannya baru saja diubah: penyimpannya sendiri yang mengikat
                        continue
                    b["kedatangan"] = list(isi.values())
                for semua, bagian in ((lama, dulu), (baru, isi)):
                    for d, k in bagian.items():
                        semua[d] = {**k, "qty": round((semua.get(d) or {}).get("qty", 0.0) + k["qty"], 2)}
            for d, k in lama.items():   # yang sudah sampai ke tangan pesanan bukan janji lagi
                k["qty"] = round(k["qty"] - max(pegang.get((order["id"], pid, d), 0.0) - float(k.get("dipegang") or 0), 0.0), 2)
            masih = sum(min(max(k["qty"], 0.0), (baru.get(d) or {}).get("qty", 0.0)) for d, k in lama.items())
            hilang = round(min(sum(max(k["qty"], 0.0) for k in lama.values()), p["kurang"] - p["ditahan_lot"] - dari_stok) - masih, 2)
            if hilang > EPS:
                beda = {d: round((baru.get(d) or {}).get("qty", 0.0) - (lama.get(d) or {}).get("qty", 0.0), 2) for d in {**lama, **baru}}
                gugur.append({"order": order, "product_id": pid, "qty": hilang,
                              "dari": [k["number"] or k["label"] for d, k in lama.items() if beda[d] < -EPS],
                              "pengganti": [{**k, "qty": min(beda[d], hilang)} for d, k in baru.items() if beda[d] > EPS]})
    return gugur


async def _kabari_gugur(gugur: List[Dict[str, Any]]) -> None:
    """Di luar kunci: pemberitahuan tidak boleh menahan pesanan lain."""
    from services import alert_ops_service as ops
    for g in gugur:
        try:
            await ops.notify_pasokan_gugur(**g)
        except Exception as exc:  # noqa: BLE001
            logger.warning("[alokasi] kabar pasokan %s gagal diabaikan: %s", g["order"].get("number"), exc)


async def rapikan_tahanan(order: Dict[str, Any]) -> int:
    """Lepas roll tahanan lot atau roll alihan (`lepas_reservasi`) yang tidak lagi dibutuhkan: per barang, yang tetap ditahan cukup menutup kekurangan yang masih
    terbuka (lot terkecil dilepas dulu); yang ada di luar kota tempat ambil dilepas semua. Penyisihan oleh orang
    (`/pegging`) tidak disentuh. → jumlah roll yang dilepas."""
    from services.so_approvals import DEAD_TRANSITIONS
    kurang: Dict[str, float] = {}
    for b in [] if order.get("status") in DEAD_TRANSITIONS else order.get("backorders") or []:
        if b.get("status") not in ("fulfilled", "closed"):
            kurang[b.get("product_id")] = kurang.get(b.get("product_id"), 0.0) + float(b.get("backorder_qty") or 0)
    per: Dict[str, List[Dict[str, Any]]] = {}
    lepas: List[str] = []
    luar: Optional[Dict[str, str]] = None
    async for r in db.inventory_rolls.find(
            {"earmarked_for.id": order["id"], "earmarked_for.source": {"$in": roll_service.TAHAN_OTOMATIS}},
            {"_id": 0, "id": 1, "product_id": 1, "lot": 1, "dye_lot": 1, "length_remaining": 1, "length_reserved": 1,
             "warehouse_id": 1}):
        luar = await gudang_luar(await dari_pesanan(order)) if luar is None else luar
        if r.get("warehouse_id") in luar:
            lepas.append(r["id"])
        else:
            per.setdefault(r["product_id"], []).append(r)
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
