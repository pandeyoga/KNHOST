"""FASE E — SOURCING PR: routing `purchase|makloon` + realisasi PR → PO / Order Makloon.

Masalah nyata: satu Purchase Requisition sering **campur** — sebagian barang dibeli jadi
(beli-putus ke supplier), sebagian lagi diproduksi lewat **makloon** (kirim bahan ke mitra).
Sebelum Fase E, PR hanya bisa dikonversi 1× menjadi 1 PO untuk SEMUA baris, sehingga tim
purchasing memecah PR manual & jejak kebutuhan → realisasi hilang.

Yang disediakan modul ini:
  * `fulfillment_mode` per BARIS PR (`purchase` | `makloon`), default `purchase`
    (backward-compatible untuk data lama).
  * **Realisasi parsial**: `realize_to_po` (pilih baris) & `realize_to_makloon` (per baris),
    keduanya **idempotent-aman** (baris yang sudah penuh terealisasi ditolak).
  * Status realisasi **turunan** (tidak pernah disimpan ganda):
    `open` → `partially_realized` → `realized` (PR.status jadi `converted` saat penuh).
  * PO hasil realisasi membawa **jejak sourcing**: `contract_id` (kontrak pembelian),
    `supplier_item_id` + `supplier_sku` + nama versi supplier, dan `expected_grade`.
  * `makloon_prefill` — 1 klik dari PR: menurunkan bahan/mitra/kontrak dari **resep proses**
    (reverse lookup output → input) sehingga Wizard Makloon terbuka sudah terisi.

Invarian (verify_data_integrity L4-SRC): INV-SRC-01..05.
"""
from __future__ import annotations

import logging
import math
from typing import Any, Callable, Dict, Iterable, List, Optional

from core_utils import (DEFAULT_ENTITY_ID, new_id, next_doc_number, now_iso, parse_decimal,
                        rupiah, safe_doc, timeline_entry)
from db import db
from services import pintu_status
from services.book_date import tanggal_buku
from services import contract_service as cs
from services import supplier_item_service as sis
from services import uom_rules_service as uomr
from services.config_service import compute_order_pricing
from services import po_persetujuan
from services.special_order_status import angka

logger = logging.getLogger(__name__)

FULFILLMENT_MODES = ("purchase", "makloon")
REALIZATION_STATUSES = ("open", "partially_realized", "realized")
EPS = 0.001
BEDA_MIN = 0.01   # selisih pembulatan konversi satuan, bukan perubahan jumlah


class SourcingError(ValueError):
    """Pelanggaran aturan sourcing PR (dipetakan ke HTTP 400/409 di router).

    Turunan `ValueError` agar jalur lama (`convert_to_po` / router yang menangkap
    `ValueError`) tetap mengembalikan **400 yang bisa ditindak**, bukan 500."""


def belum_disetujui(pr: Dict[str, Any]) -> str:
    from doc_status_registry import label
    return f"{pr.get('number')} {label('purchase_requisition', pr.get('status'), pr).lower()}. Hanya permintaan yang sudah disetujui yang bisa direalisasikan."


class PerluPersetujuan(SourcingError):
    """G1-H — order makloon belum boleh lahir: persetujuan PR-nya tidak mencakup nilainya, dan PR itu kini menunggu."""


# ═══════════════════════════════════════════════════════════════════════════
# 1. NORMALISASI & STATUS TURUNAN
# ═══════════════════════════════════════════════════════════════════════════
def normalize_mode(value: Any) -> str:
    mode = (str(value or "purchase")).strip().lower()
    if mode in ("beli", "buy", "pembelian"):
        mode = "purchase"
    if mode in ("maklon", "subcon", "subkontrak"):
        mode = "makloon"
    if mode not in FULFILLMENT_MODES:
        raise SourcingError(
            f"Mode pemenuhan '{value}' tidak dikenal. Pilihan: {', '.join(FULFILLMENT_MODES)}.")
    return mode


def ensure_line_shape(pr: Dict[str, Any]) -> bool:
    """Isi `line_no` / `fulfillment_mode` / `realized_qty` untuk PR lama (in-place).

    Return True bila ada perubahan (pemanggil yang menyimpan)."""
    changed = False
    for idx, it in enumerate(pr.get("items") or [], start=1):
        if not it.get("line_no"):
            it["line_no"] = idx
            changed = True
        if not it.get("fulfillment_mode"):
            it["fulfillment_mode"] = "purchase"
            changed = True
        if it.get("realized_qty") is None:
            it["realized_qty"] = 0.0
            changed = True
        if it.get("realizations") is None:
            it["realizations"] = []
            changed = True
    return changed


def compute_realization(pr: Dict[str, Any]) -> Dict[str, Any]:
    """Ringkas realisasi PR — SSOT turunan dari `items[].realized_qty`."""
    items = pr.get("items") or []
    total_qty = round(sum(float(it.get("quantity") or 0) for it in items), 3)
    done_qty = round(sum(min(float(it.get("realized_qty") or 0),
                            float(it.get("quantity") or 0)) for it in items), 3)
    lines_done = sum(1 for it in items
                     if float(it.get("realized_qty") or 0) >= float(it.get("quantity") or 0) - EPS
                     and float(it.get("quantity") or 0) > 0)
    if not items or done_qty <= EPS:
        status = "open"
    elif lines_done >= len([i for i in items if float(i.get("quantity") or 0) > 0]):
        status = "realized"
    else:
        status = "partially_realized"
    return {
        "realization_status": status,
        "realized_lines": lines_done, "total_lines": len(items),
        "realized_qty": done_qty, "total_qty": total_qty,
        "realized_pct": round((done_qty / total_qty * 100), 2) if total_qty else 0.0,
        "purchase_lines": sum(1 for it in items if it.get("fulfillment_mode") == "purchase"),
        "makloon_lines": sum(1 for it in items if it.get("fulfillment_mode") == "makloon"),
    }


async def _save_realization(pr: Dict[str, Any], *, extra: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    summary = compute_realization(pr)
    sets: Dict[str, Any] = {
        "items": pr["items"],
        "realization": summary,
        "realization_status": summary["realization_status"],
        "po_ids": sorted({r["ref_id"] for it in pr["items"] for r in (it.get("realizations") or [])
                          if r.get("type") == "purchase_order" and not r.get("voided")}),   # G4-12
        "makloon_order_ids": sorted({r["ref_id"] for it in pr["items"] for r in (it.get("realizations") or [])
                                     if r.get("type") == "makloon_order" and not r.get("voided")}),
        "timeline": pr.get("timeline") or [],
        "updated_at": now_iso(),
    }
    if summary["realization_status"] == "realized":
        sets["status"] = "converted"
        sets["converted_at"] = pr.get("converted_at") or now_iso()
    if extra:
        sets.update(extra)
    # KN-B03 — tulisan akhir sekaligus mencabut kunci saga (bila ada) supaya realisasi
    # berikutnya bisa berjalan; tanpa kunci pun `$unset` tidak berdampak.
    # G2-C — status PR hanya berpindah dari status yang dibaca (PR yang dibatalkan di sela tidak hidup lagi).
    r = await pintu_status.tulis("purchase_requisitions", {"id": pr["id"], **({"status": pr.get("status")} if "status" in sets else {})},
                                 {"$set": sets, "$unset": {"saga_lock": ""}})
    if not r.matched_count:
        from services.atomic_claim import tolak_kalah
        await tolak_kalah("purchase_requisitions", pr["id"])
    return safe_doc(await db.purchase_requisitions.find_one({"id": pr["id"]}, {"_id": 0}))


async def _load_pr(pr_id: str) -> Dict[str, Any]:
    pr = await db.purchase_requisitions.find_one({"id": pr_id}, {"_id": 0})
    if not pr:
        raise SourcingError("PR tidak ditemukan.")
    ensure_line_shape(pr)
    return pr


def _so_ids_of_pr(pr: Dict[str, Any]) -> List[str]:
    """Pesanan penjualan yang MELAHIRKAN permintaan pembelian ini (P-0).

    Sumbernya jejak yang sudah ada — bukan tebakan: `restock_service` menulis
    `source="so_repeat"` + `source_ref_id=<so_id>` di kepala PR, dan baris PR bisa
    membawa `source_ref_id` sendiri untuk PR campur. Dikembalikan sebagai daftar
    tanpa duplikat supaya papan PO bisa merunut Nama Sales tanpa mengetik apa pun.
    """
    out: List[str] = []
    kepala = (pr.get("source_ref_id") or "").strip()
    if kepala and (pr.get("source") or "") in ("so_repeat", "so"):
        out.append(kepala)
    for it in pr.get("items") or []:
        sid = (it.get("source_ref_id") or "").strip()
        if sid and sid not in out:
            out.append(sid)
    return out


async def _sales_of_so_ids(so_ids: List[str]) -> Dict[str, str]:
    """Runut **Nama Sales** dari pesanan penjualan yang melahirkan PO ini (P-0).

    Ini bagian yang membuat rantai PO→PR→SO ADA GUNANYA: papan PO (FASE P) memuat
    kolom **Nama Sales**, dan sebelum ini kolom itu mustahil diisi tanpa mengetik
    ulang — terukur **0/14** PO menyimpan `pr_id` (DRIFT D3).

    DUA ATURAN YANG SENGAJA:
    1. **Di-snapshot saat PO lahir**, bukan dihitung saat dibaca. Kalau akun sales
       kelak dinonaktifkan atau namanya berubah, PO lama tetap menyebut siapa yang
       benar-benar menjual — prinsip "snapshot historis" yang sama dipakai kategori
       & harga di dokumen lain.
    2. **KOSONG kalau memang tidak ada**, bukan diisi nama pembuat PO. PO pembelian
       rutin (stok menipis, reorder) TIDAK punya sales — memaksa isinya akan membuat
       papan PO berbohong, dan itu lebih buruk daripada sel kosong yang jujur.

    `sales_orders` menyimpan `created_by` = **id pengguna** (bukan nama) dan
    `sales_name` = nama tampilan; keduanya dipakai apa adanya, tidak ditebak.
    """
    if not so_ids:
        return {"sales_user_id": "", "sales_name": ""}
    rows = await db.sales_orders.find(
        {"id": {"$in": list(so_ids)}},
        {"_id": 0, "id": 1, "created_by": 1, "sales_name": 1, "created_at": 1},
    ).to_list(50)
    if not rows:
        return {"sales_user_id": "", "sales_name": ""}
    # Kalau satu PR menggabungkan beberapa SO, pakai yang TERTUA (pesanan pemicu).
    rows.sort(key=lambda r: str(r.get("created_at") or ""))
    for r in rows:
        nama = (r.get("sales_name") or "").strip()
        uid = (r.get("created_by") or "").strip()
        if nama or uid:
            return {"sales_user_id": uid, "sales_name": nama}
    return {"sales_user_id": "", "sales_name": ""}


#: Field asal-dokumen yang WAJIB ada di SETIAP PO, apa pun jalur lahirnya (P-0).
#: Ditulis eksplisit supaya papan PO (FASE P) tidak perlu membedakan "field tidak ada"
#: dari "tidak ada sales-nya" — dua hal yang tampak sama di layar tetapi beda artinya.
PO_ORIGIN_EMPTY: Dict[str, Any] = {
    "pr_id": "", "pr_number": "", "source": "", "source_so_ids": [],
    "sales_user_id": "", "sales_name": "",
}


async def po_origin_from_pr(pr: Optional[Dict[str, Any]], *,
                            source: str = "pr") -> Dict[str, Any]:
    """SATU definisi "PO ini asalnya dari mana & siapa sales-nya" (P-0).

    Dipakai KETIGA jalur lahirnya PO — realisasi PR (`realize_to_po`), award RFQ
    (`rfq_service.award`), dan PO manual (`routers/purchase_orders`) — supaya
    ketiganya tidak bisa diam-diam berbeda. Sebelum P-0 hanya jalur PR yang menulis
    `pr_id`, jadi isi kolom papan PO bergantung pintu masuknya: cacat yang gejalanya
    bukan galat melainkan **kolom yang kosong untuk sebagian dokumen saja**.

    `pr` None/kosong → seluruh field ADA tetapi kosong (bukan tidak ada).
    """
    if not pr:
        return dict(PO_ORIGIN_EMPTY)
    so_ids = _so_ids_of_pr(pr)
    return {
        "pr_id": pr.get("id", ""), "pr_number": pr.get("number", ""),
        "source": source, "source_so_ids": so_ids,
        **await _sales_of_so_ids(so_ids),
        # G1-A — PR dari pesanan khusus: isi pesanannya (catatan, spesifikasi, warna, foto) ikut ke PO.
        **({"order_briefs": list(pr["order_briefs"])} if pr.get("order_briefs") else {}),
    }



def _open_lines(pr: Dict[str, Any], mode: str, line_nos: Optional[List[int]] = None) -> List[Dict[str, Any]]:
    want = {int(n) for n in (line_nos or [])}
    out = []
    for it in pr.get("items") or []:
        if it.get("fulfillment_mode") != mode:
            continue
        remaining = float(it.get("quantity") or 0) - float(it.get("realized_qty") or 0)
        if remaining <= EPS:
            continue
        if want and int(it.get("line_no") or 0) not in want:
            continue
        out.append(it)
    return out


def _baris_terkunci(pr: Dict[str, Any], terkunci: Dict[str, Any], dipilih: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """G6-A — PR dibaca dan dihitung SEBELUM dikunci. Sesudah terkunci, sisa baris yang dipilih harus masih sama: status PR
    saja tidak cukup, karena PR yang baru dibeli sebagian tetap "Disetujui". `pr` diganti isinya dengan yang terkunci supaya
    perubahan orang lain pada baris lain tidak tertimpa. Mengembalikan baris yang sama dari dokumen yang terkunci."""
    def ringkas(baris: Dict[str, Any]) -> tuple:
        return (baris.get("product_id"), baris.get("fulfillment_mode"), round(float(baris.get("quantity") or 0), 3),
                round(float(baris.get("realized_qty") or 0), 3))
    ensure_line_shape(terkunci)
    kini = {int(it.get("line_no") or 0): it for it in terkunci.get("items") or []}
    baris = [kini.get(int(it.get("line_no") or 0)) for it in dipilih]
    if any(b is None or ringkas(b) != ringkas(a) for a, b in zip(dipilih, baris)):
        from fastapi import HTTPException
        raise HTTPException(status_code=409, detail={
            "code": "STATE_CHANGED", "current_status": terkunci.get("status"),
            "message": f"{pr.get('number') or 'Permintaan ini'} baru saja dibeli atau diubah orang lain. Muat ulang untuk melihat sisanya."})
    pr.clear()
    pr.update(terkunci)
    return baris


def _record(it: Dict[str, Any], *, kind: str, ref_id: str, ref_number: str,
            qty: float, actor: str, **tambahan: Any) -> None:
    it.setdefault("realizations", []).append({
        "type": kind, "ref_id": ref_id, "ref_number": ref_number,
        "qty": round(float(qty), 3), "at": now_iso(), "by": actor, **tambahan,
    })
    it["realized_qty"] = round(float(it.get("realized_qty") or 0) + float(qty), 3)


# ═══════════════════════════════════════════════════════════════════════════
# 2. REALISASI → PURCHASE ORDER (baris `purchase`)
# ═══════════════════════════════════════════════════════════════════════════
async def resolve_line_sourcing(*, supplier_id: str, product_id: str, qty: float,
                                entity_id: str, est_price: float = 0.0,
                                unit: str = "") -> Dict[str, Any]:
    """Gabungkan kontrak pembelian + barang supplier → harga, satuan, nama & grade.

    Prioritas harga: **kontrak pembelian** → est_price PR → barang supplier (`last_price`)
    → price-list supplier → harga produk. Semua langkah dicatat di `explain[]` agar auditable.
    """
    explain: List[str] = []
    out: Dict[str, Any] = {"price": 0.0, "unit": unit or "", "source": "",
                           "contract_id": "", "contract_number": "",
                           "supplier_item_id": "", "supplier_sku": "",
                           "supplier_item_name": "", "supplier_uom": "",
                           "supplier_conv_factor": 0, "expected_grade": "", "explain": explain}
    contract = await cs.resolve_active(partner_id=supplier_id, contract_type="purchase",
                                       product_id=product_id, entity_id=entity_id)
    sup_item = await sis.resolve_for_product(supplier_id=supplier_id, product_id=product_id,
                                            entity_id=entity_id)
    if sup_item:
        out.update({"supplier_item_id": sup_item["id"], "supplier_sku": sup_item["supplier_sku"],
                    "supplier_item_name": sup_item.get("supplier_item_name", ""),
                    # FASE F-1 — satuan & faktor versi supplier diteruskan ke baris PO
                    # supaya penerimaan bisa menerima qty dalam satuan supplier.
                    "supplier_uom": sup_item.get("supplier_uom", ""),
                    "supplier_conv_factor": sup_item.get("conv_factor", 0)})
        if sup_item.get("expected_grade"):
            out["expected_grade"] = sup_item["expected_grade"]
        explain.append(f"Barang supplier: {sup_item['supplier_sku']} — "
                       f"{sup_item.get('supplier_item_name') or '-'} "
                       f"(1 {sup_item.get('supplier_uom')} = {sup_item.get('conv_factor')} "
                       f"{sup_item.get('base_unit')})")
    if contract:
        rate = parse_decimal(contract.get("tariff_rate"), 2)
        out.update({"contract_id": contract["id"], "contract_number": contract.get("contract_number", "")})
        if contract.get("expected_grade"):
            out["expected_grade"] = contract["expected_grade"]
        if rate > 0:
            out.update({"price": rate, "source": "contract",
                        "unit": contract.get("tariff_basis") or out["unit"]})
            explain.append(f"Harga dari kontrak {contract.get('contract_number')}: "
                           f"{rupiah(rate)} / {contract.get('tariff_basis')}")
        moq = parse_decimal(contract.get("moq"))
        if moq > 0 and qty < moq:
            explain.append(f"⚠️ Qty {qty:g} di bawah MOQ kontrak {moq:g} — konfirmasi ke supplier.")
            out["below_moq"] = True
    if out["price"] <= 0 and est_price > 0:
        out.update({"price": round(est_price, 2), "source": "pr_estimate"})
        explain.append(f"Harga memakai estimasi PR: {rupiah(est_price)}")
    if out["price"] <= 0 and sup_item and parse_decimal(sup_item.get("last_price"), 2) > 0:
        out.update({"price": parse_decimal(sup_item["last_price"], 2), "source": "supplier_item",
                    "unit": sup_item.get("supplier_uom") or out["unit"]})
        explain.append(f"Harga terakhir barang supplier: {rupiah(out['price'])} / {out['unit']}")
    if out["price"] <= 0:
        from services.supplier_service import resolve_price
        resolved = await resolve_price(supplier_id, product_id, qty)
        # Hanya entri price-list sungguhan; fallback master produk di resolve_price ditangani langkah berikut (berkonversi).
        if resolved.get("found") and float(resolved.get("price", 0) or 0) > 0:
            out.update({"price": round(float(resolved["price"]), 2), "source": "price_list"})
            if resolved.get("unit"):
                out["unit"] = resolved["unit"]
            explain.append(f"Harga dari price-list supplier: {rupiah(out['price'])}")
    if out["price"] <= 0:
        prod = await db.products.find_one({"id": product_id}, {"_id": 0}) or {}
        fallback = float(prod.get("harga_pokok") or 0) or float(prod.get("price") or 0)
        base_unit = prod.get("base_unit") or "meter"
        # Trial 22 Okt (D3) — harga master = per SATUAN DASAR; baris PO memakai satuan dokumen → konversi.
        if fallback > 0 and out["unit"] and out["unit"] != base_unit:
            from services import uom_rules_service as _uomr
            try:
                f = float((await _uomr.convert_with_trail(prod, 1, out["unit"], base_unit))["factor"])
                explain.append(f"Harga master {rupiah(fallback)}/{base_unit} → {rupiah(fallback * f)}/{out['unit']}")
                fallback = fallback * f
            except _uomr.UomRuleError:
                out["unit"] = base_unit   # tanpa faktor: biarkan per satuan dasar (pemanggil mengonversi qty)
        out.update({"price": round(fallback, 2), "source": "product_master"})
        explain.append(f"Harga dari master produk: {rupiah(fallback)} / {out['unit'] or base_unit}")
    return out


async def price_in_unit(prod: Dict[str, Any], price: float, price_unit: str, doc_unit: str,
                        explain: Optional[List[str]] = None) -> float:
    """Trial 22 Okt (D3) — harga per `price_unit` → harga per `doc_unit` (satuan baris PO). 400-style error via
    UomRuleError bila tak ada faktor; pemanggil memutuskan pesan."""
    if price <= 0 or not price_unit or not doc_unit or price_unit == doc_unit:
        return price
    from services import uom_rules_service as _uomr
    f = float((await _uomr.convert_with_trail(prod, 1, doc_unit, price_unit))["factor"])
    if explain is not None:
        explain.append(f"Harga {rupiah(price)}/{price_unit} → {rupiah(price * f)}/{doc_unit}")
    return round(price * f, 2)


async def realize_to_po(pr_id: str, *, supplier_id: str, actor: Dict[str, Any],
                        warehouse_id: str = "", line_nos: Optional[List[int]] = None,
                        expected_delivery_date: str = "", notes: str = "", supplier_reason: str = "",
                        over_reason: str = "", dari_pesanan: bool = False) -> Dict[str, Any]:
    """Realisasikan baris PR ber-mode `purchase` menjadi **satu PO** (kasus satu PR dari `realize_many_to_po`).

    Baris `makloon` DIABAIKAN (dipenuhi via Order Makloon) sehingga PR campur tidak
    lagi harus dipecah manual. PR menjadi `converted` hanya bila SEMUA baris terealisasi.
    """
    return await realize_many_to_po([{"pr_id": pr_id, "line_nos": line_nos or []}], supplier_id=supplier_id,
                                    actor=actor, warehouse_id=warehouse_id,
                                    expected_delivery_date=expected_delivery_date, notes=notes,
                                    supplier_reason=supplier_reason, over_reason=over_reason, dari_pesanan=dari_pesanan)


async def merge_suggestions(query: Dict[str, Any]) -> List[Dict[str, Any]]:
    """UAT 24 Okt (P15.2) — kelompok PR approved yang masih punya baris PEMBELIAN terbuka, per (badan usaha, lokasi
    tujuan, supplier). Supplier = `preferred_supplier_id` PR, atau supplier yang layak untuk SEMUA barangnya (kontrak
    aktif / barang supplier) bila PR belum menyebut supplier. Hanya kelompok ≥ 2 PR yang disarankan."""
    from fastapi import HTTPException as _HE
    from services import site_receiving_service as srs
    today = tanggal_buku()   # G1-I (X1-13) — tanggal WIB
    groups: Dict[tuple, Dict[str, Any]] = {}
    # UAT 24 Okt (audit UI tahap 2) — G4-10: supplier badan usaha grup (partner_kind=entity) TIDAK disarankan —
    # PO gabungannya pasti ditolak `assert_supplier_not_group_entity` (dulu saran "CV Cipta Sandang" membuka
    # pop-up gabung dengan supplier kosong). Dokumen supplier di-cache sekali untuk nama & kode.
    sup_cache: Dict[str, Dict[str, Any]] = {}

    async def _sup(sid: str) -> Dict[str, Any]:
        if sid not in sup_cache:
            sup_cache[sid] = (await db.suppliers.find_one(
                {"id": sid}, {"_id": 0, "name": 1, "code": 1, "partner_kind": 1, "group_entity_id": 1,
                              "status": 1})) or {}
        return sup_cache[sid]

    def _buyable(doc: Dict[str, Any]) -> bool:
        return bool(doc) and doc.get("partner_kind") != "entity" and not doc.get("group_entity_id") \
            and doc.get("status") != "inactive"

    async for pr in db.purchase_requisitions.find({**query, "status": {"$in": ["approved", "converted"]}}, {"_id": 0}):
        ensure_line_shape(pr)
        lines = _open_lines(pr, "purchase")
        lines = [it for it in lines if it.get("product_id")]
        if not lines:
            continue
        ent = pr.get("entity_id") or DEFAULT_ENTITY_ID
        try:
            dest = await srs.resolve_destination(ent, pr.get("ship_to_site_id", ""), pr.get("warehouse_id", ""))
        except _HE:
            continue
        sups = [pr["preferred_supplier_id"]] if pr.get("preferred_supplier_id") else []
        if not sups:
            pids = [it["product_id"] for it in lines]
            sets = []
            for pid in pids:
                ok = {c["partner_id"] async for c in db.supplier_contracts.find(
                    {"product_id": pid, "status": "active", "contract_type": "purchase",
                     "$or": [{"valid_to": {"$in": [None, ""]}}, {"valid_to": {"$gte": today}}]}, {"_id": 0, "partner_id": 1})}
                ok |= {si["supplier_id"] async for si in db.supplier_items.find({"product_id": pid, "status": "active"},
                                                                               {"_id": 0, "supplier_id": 1})}
                sets.append(ok)
            sups = sorted(set.intersection(*sets)) if sets else []
        sups = [sid for sid in sups if _buyable(await _sup(sid))]
        if not sups:
            continue
        value = round(sum((float(it["quantity"]) - float(it.get("realized_qty") or 0)) * float(it.get("est_price") or 0)
                          for it in lines), 2)
        row = {"pr_id": pr["id"], "number": pr.get("number", ""), "needed_by_date": pr.get("needed_by_date", ""),
               "lines": len(lines), "est_value": value, "preferred": bool(pr.get("preferred_supplier_id")),
               "skus": sorted({it.get("sku") or it["product_id"] for it in lines})}
        for sid in sups:
            g = groups.setdefault((ent, dest["warehouse"]["id"], sid), {
                "entity_id": ent, "warehouse_id": dest["warehouse"]["id"], "site_id": dest.get("site_id", ""),
                "site_name": dest.get("site_name") or dest["warehouse"].get("name", ""),
                # G4-10 — nama gudang tujuan = pembeda dua saran berlokasi sama (kunci kelompok memakai gudang).
                "warehouse_name": dest["warehouse"].get("name", ""), "supplier_id": sid, "prs": []})
            g["prs"].append(row)
    out = []
    for (ent, wid, sid), g in groups.items():
        if len(g["prs"]) < 2:
            continue
        sdoc = await _sup(sid)
        dates = sorted(d for d in (p["needed_by_date"] for p in g["prs"]) if d)
        shared_sku = len({s for p in g["prs"] for s in p["skus"]}) < sum(len(p["skus"]) for p in g["prs"])
        g.update({"supplier_name": sdoc.get("name") or sid, "supplier_code": sdoc.get("code", ""),
                  "pr_count": len(g["prs"]),
                  "est_value": round(sum(p["est_value"] for p in g["prs"]), 2),
                  "needed_from": dates[0] if dates else "", "needed_to": dates[-1] if dates else "",
                  "shared_sku": shared_sku,
                  "score": len(g["prs"]) * 10 + (5 if shared_sku else 0) + sum(1 for p in g["prs"] if p["preferred"])})
        out.append(g)
    out.sort(key=lambda g: (-g["score"], -g["est_value"]))
    return out


async def realize_many_to_po(pr_refs: List[Dict[str, Any]], *, supplier_id: str, actor: Dict[str, Any],
                             warehouse_id: str = "", ship_to_site_id: str = "",
                             expected_delivery_date: str = "", notes: str = "", supplier_reason: str = "",
                             over_reason: str = "", dari_pesanan: bool = False) -> Dict[str, Any]:
    """Beberapa PR → SATU PO (`_lahirkan_po`), selagi barang pesanan khususnya terkunci: dua pembelian bersamaan untuk barang
    yang sama tidak sama-sama lolos."""
    from services import special_order_permintaan as _minta
    async with _minta.kunci_beli(pr_refs or [], actor.get("name", ""), dari_pesanan=dari_pesanan):
        return await _lahirkan_po(pr_refs, supplier_id=supplier_id, actor=actor, warehouse_id=warehouse_id, ship_to_site_id=ship_to_site_id,
                                  expected_delivery_date=expected_delivery_date, notes=notes, supplier_reason=supplier_reason,
                                  over_reason=over_reason, dari_pesanan=dari_pesanan)


async def _lahirkan_po(pr_refs: List[Dict[str, Any]], *, supplier_id: str, actor: Dict[str, Any], warehouse_id: str,
                       ship_to_site_id: str, expected_delivery_date: str, notes: str, supplier_reason: str, over_reason: str,
                       dari_pesanan: bool) -> Dict[str, Any]:
    """UAT 24 Okt (P15.1) — GABUNG beberapa PR (badan usaha, lokasi tujuan & supplier sama) menjadi SATU PO.

    G1-H — barang pesanan khusus: PO tertaut ke barangnya, pemasok yang bukan pemenang butuh `supplier_reason`, dan
    peringatannya ikut dikembalikan (`warnings`). Yang melebihi kebutuhan pesanannya butuh `over_reason`. `dari_pesanan` = tombol realisasi di pesanannya: pemasoknya pasti pemenang
    dan harga PO-nya harga kontrak pemenang itu.
    Baris SKU kembar dari PR berbeda dilebur menjadi SATU baris PO (KN-B15) ber-`pr_allocations[]`; tiap PR mencatat
    realisasinya sebesar alokasinya dan menaut ke PO. Semua PR diklaim atomik (gagal satu → semua dilepas).
    """
    from routers.purchase_orders import _create_inbound_tasks_for_po
    from services import grade_service
    from services import po_board_service as _board      # FASE P — papan PO per lini

    seen_ids: List[str] = []
    for ref in pr_refs or []:
        if ref.get("pr_id") and ref["pr_id"] not in seen_ids:
            seen_ids.append(ref["pr_id"])
    if not seen_ids:
        raise SourcingError("Pilih minimal satu PR.")
    want_lines = {r["pr_id"]: list(r.get("line_nos") or []) for r in pr_refs if r.get("pr_id")}
    multi = len(seen_ids) > 1
    from services import special_order_fulfillment as _ful
    from services import special_order_link as _odl
    prs: List[Dict[str, Any]] = []
    lines_by_pr: Dict[str, List[Dict[str, Any]]] = {}
    for pid in seen_ids:
        pr = await segarkan_realisasi(pid)   # G6-A — PO yang sudah berubah sejak dicatat dihitung menurut keadaannya kini
        # PR dari Pesanan Khusus yang lahir sebelum SKU R&D ada → baris diisi SKU hasil R&D (bukan "non-katalog").
        if await _odl.repair_pr_lines(pr):
            pr = await _load_pr(pid)
        tag = f"{pr.get('number')}: " if multi else ""
        if pr.get("status") not in ("approved", "converted"):
            raise SourcingError(f"{tag}{belum_disetujui(pr)}")
        plines = _open_lines(pr, "purchase", want_lines.get(pid))
        if not plines:
            raise SourcingError(f"{tag}Tidak ada baris PEMBELIAN yang masih perlu direalisasikan "
                                "(sudah terealisasi, atau semua barisnya lewat makloon).")
        if [it for it in plines if not it.get("product_id")]:
            raise SourcingError(f"{tag}Ada baris tanpa produk katalog. Bila berasal dari Pesanan Khusus, selesaikan ACC "
                                "spesifikasi di R&D agar SKU lahir; selain itu pilih produk untuk baris tersebut dulu.")
        prs.append(pr)
        lines_by_pr[pid] = plines
    pr = prs[0]
    if multi:
        ents = {p.get("entity_id") or DEFAULT_ENTITY_ID for p in prs}
        if len(ents) > 1:
            raise SourcingError("PR yang dipilih milik badan usaha berbeda — satu PO hanya untuk satu badan usaha.")
        prefs = {p.get("preferred_supplier_id") for p in prs if p.get("preferred_supplier_id")}
        if not supplier_id and len(prefs) == 1:
            supplier_id = next(iter(prefs))
        if supplier_id and prefs - {supplier_id}:
            others = ", ".join(p["number"] for p in prs if p.get("preferred_supplier_id") not in ("", None, supplier_id))
            raise SourcingError(f"PR {others} ditujukan ke supplier lain — gabung hanya PR untuk supplier yang sama.")

    supplier_id = supplier_id or pr.get("preferred_supplier_id", "")
    if not supplier_id:
        raise SourcingError("Supplier wajib dipilih untuk realisasi ke PO.")
    supplier = await db.suppliers.find_one({"id": supplier_id}, {"_id": 0})
    if not supplier:
        raise SourcingError("Supplier tidak ditemukan.")
    # FASE E-7 (E7.2) — KEBOCORAN yang terbukti sesi 2026-08-11: `POST /purchase-orders`
    # sudah dipagari, tetapi PR → `convert-to-po`/`realize-po` memanggil fungsi INI
    # langsung sehingga PO biasa ke badan usaha grup tetap lahir (bukti: KSC/PO-00013).
    # Pagar dipasang di lapis service supaya SEMUA pintu (router PR, convert, realisasi
    # per-baris) ikut terjaga — bukan ditambal satu-satu di setiap router.
    # HTTPException 409 SENGAJA (bukan SourcingError) supaya kalimat menuntunnya utuh
    # sampai ke pengguna; router hanya menangkap SourcingError.
    from services import vendor_kind as _vk   # G4-C (VB-1) — + vendor non-produk
    await _vk.assert_pemasok_produk(supplier, doc_label="Pesanan Pembelian (PO) hasil realisasi PR")
    from services import special_order_beli as _odb
    barang = [b for p in prs for b in await _odb.barang_dari_pr(p, [it.get("line_no") for it in lines_by_pr[p["id"]]])]
    if not dari_pesanan:
        _odb.periksa_pemasok(barang, supplier, supplier_reason)
    from services import special_order_permintaan as _minta
    lebih = await _minta.periksa_po(prs, lines_by_pr, over_reason, actor.get("name", ""), dari_pesanan=dari_pesanan)
    entity_id = pr.get("entity_id") or DEFAULT_ENTITY_ID
    # UAT 24 Okt (P9) — tujuan PO = lokasi PR (atau lokasi gudang pilihan) → gudang penerimaan aktif lokasi itu.
    from fastapi import HTTPException as _HE
    from services import site_receiving_service as srs
    async def _dest_of(p: Dict[str, Any]) -> Dict[str, Any]:
        try:
            if ship_to_site_id or warehouse_id:
                return await srs.resolve_destination(entity_id, ship_to_site_id if not warehouse_id else "", warehouse_id)
            return await srs.resolve_destination(entity_id, p.get("ship_to_site_id", ""), p.get("warehouse_id", ""))
        except _HE as exc:
            raise SourcingError(str(exc.detail) if exc.status_code != 400 or "wajib" not in str(exc.detail)
                                else "Lokasi kirim wajib dipilih untuk realisasi ke PO.")
    _dest = await _dest_of(pr)
    if multi and not (ship_to_site_id or warehouse_id):
        for p in prs[1:]:
            d2 = await _dest_of(p)
            if d2["warehouse"]["id"] != _dest["warehouse"]["id"]:
                raise SourcingError(f"PR {pr['number']} dikirim ke {_dest.get('site_name') or _dest['warehouse']['name']}, "
                                    f"{p['number']} ke {d2.get('site_name') or d2['warehouse']['name']} — satu PO hanya "
                                    "untuk satu lokasi tujuan.")
    warehouse = _dest["warehouse"]
    warehouse_id = warehouse["id"]
    raw_items: List[Dict[str, Any]] = []
    used_contracts: set = set()
    used_items: List[tuple] = []
    # P15.1 — baris dari banyak PR dilebur per produk (satu produk = satu baris PO, KN-B15), alokasi per PR dicatat.
    merged: Dict[str, Dict[str, Any]] = {}
    for p in prs:
        for it in lines_by_pr[p["id"]]:
            q = round(float(it["quantity"]) - float(it.get("realized_qty") or 0), 3)
            m = merged.setdefault(it["product_id"], {"product_id": it["product_id"], "unit": it.get("unit") or "",
                                                     "est_price": 0.0, "qty": 0.0, "allocations": [], "line_no": it.get("line_no"),
                                                     "rolls": 0})
            # A2 (pelatihan 18 Nov) — rencana roll baris PR ikut ke baris PO (dulu hilang → tugas gudang tanpa "rencana N
            # roll" dan tombol "Buat N roll" di form penerimaan tidak muncul). Realisasi sebagian = sebanding sisa qty;
            # satu baris PR tanpa rencana roll → baris PO tanpa rencana (bukan angka tebakan).
            _rolls, _q_line = it.get("qty_rolls"), float(it.get("quantity") or 0)
            if m["rolls"] is not None and _rolls not in (None, "") and _q_line > 0:
                m["rolls"] += int(round(int(_rolls) * q / _q_line))
            else:
                m["rolls"] = None
            if (it.get("unit") or "") != m["unit"]:
                raise SourcingError(f"{it.get('sku') or it['product_id']}: satuan di {p['number']} ({it.get('unit')}) beda dari "
                                    f"PR lain ({m['unit']}) — samakan satuannya atau realisasikan terpisah.")
            m["qty"] = round(m["qty"] + q, 3)
            m["est_price"] = m["est_price"] or float(it.get("est_price") or 0)
            m["allocations"].append({"pr_id": p["id"], "pr_number": p.get("number", ""), "line_no": it.get("line_no"),
                                     "qty": q})
    for it in merged.values():
        prod = await db.products.find_one({"id": it["product_id"]}, {"_id": 0})
        if not prod:
            raise SourcingError(f"Produk {it['product_id']} tidak ditemukan.")
        qty = it["qty"]
        base_unit = prod.get("base_unit") or "meter"
        doc_unit = it.get("unit") or base_unit
        src = await resolve_line_sourcing(
            supplier_id=supplier_id, product_id=prod["id"], qty=qty, entity_id=entity_id,
            est_price=float(it.get("est_price") or 0), unit=doc_unit)
        # Trial 22 Okt (D1/D4) — baris PO tetap dalam SATUAN PR (dulu label satuan ikut sumber harga, mis. satuan
        # supplier, sementara angkanya masih qty PR → 1.000 yard berlabel meter). Harga per satuan sumber dikonversi
        # ke satuan baris; satuan & qty dasar + jejak konversi disimpan seperti PO manual.
        from services import uom_rules_service as _uomr
        try:
            price = await price_in_unit(prod, float(src["price"] or 0), src["unit"] or doc_unit, doc_unit, src["explain"])
            trail = await _uomr.convert_with_trail(prod, qty, doc_unit, base_unit, context="purchase_order")
        except _uomr.UomRuleError as exc:
            raise SourcingError(f"{prod.get('sku', '')}: {exc}") from exc
        row = {
            "product_id": prod["id"], "sku": prod["sku"], "product_name": prod["name"],
            "quantity": qty, "unit": doc_unit,
            "base_unit": base_unit, "quantity_base": trail["base_qty"], "uom_trail": trail,
            "price": price, "discount_percent": 0, "received_qty": 0.0,
            # FASE U — dua satuan: rencana roll dari PR (turunan `received_rolls` diisi penerimaan nyata).
            "qty_rolls": it["rolls"] or None, "received_rolls": None,
            # FASE E — jejak sourcing pada baris PO
            "contract_id": src["contract_id"], "contract_number": src["contract_number"],
            "supplier_item_id": src["supplier_item_id"], "supplier_sku": src["supplier_sku"],
            "supplier_item_name": src["supplier_item_name"],
            "supplier_uom": src.get("supplier_uom", ""),
            "supplier_conv_factor": src.get("supplier_conv_factor", 0),
            "price_source": src["source"], "sourcing_explain": src["explain"],
            "pr_line_no": it.get("line_no"),
            "pr_allocations": it["allocations"],
            "pr_ids": sorted({a["pr_id"] for a in it["allocations"]}),
        }
        if src["expected_grade"]:
            row["expected_grade"] = src["expected_grade"]
            row["expected_grade_source"] = "supplier_contract" if src["contract_id"] else "supplier_item"
        # G1-H — harga pemenang dipasang DI SINI, sebelum persetujuan, pajak, dan anggaran PO dihitung.
        pemenang = await _odb.harga_pemenang(barang, row) if dari_pesanan else {}
        row.update(pemenang)
        raw_items.append(row)
        if row["contract_id"]:
            used_contracts.add(row["contract_id"])
        if src["supplier_item_id"] and not pemenang:
            used_items.append((src["supplier_item_id"], src["price"]))   # harga per satuan barang supplier

    from services.po_line_guard import duplicate_line_message
    _dup_msg = duplicate_line_message([r["product_id"] for r in raw_items])  # KN-B15 jalur PR→PO
    if _dup_msg:
        raise SourcingError(_dup_msg)
    pricing = await compute_order_pricing(raw_items, entity_id, 0.0, cfg_section="purchasing")
    items = pricing["items"]
    total_amount = pricing["total_amount"]
    grand_total = pricing["grand_total"]

    # G1-H — harga dan jumlahnya sudah final: sesudah ini tidak ada yang mengubah isi PO tanpa menilai ulang.
    appr = await po_persetujuan.nilai(entity_id, total_amount, supplier_id, items)
    needs_approval, required_role, price_deviation = appr["needs_approval"], appr["required_role"], appr["price_deviation"]

    sup_contact = " | ".join([x for x in [supplier.get("pic_name", ""), supplier.get("phone", "")] if x])
    now = now_iso()
    actor_name = actor.get("name", "Admin")
    # P-0 — runut asal dokumen & Nama Sales SEBELUM PO dibentuk, lewat SATU definisi
    # bersama (`po_origin_from_pr`) yang juga dipakai jalur award RFQ & PO manual.
    _origin = await po_origin_from_pr(pr, source="pr")
    so_union = sorted({s for p in prs for s in _so_ids_of_pr(p)})
    if multi:
        _origin.update({"source_so_ids": so_union, **await _sales_of_so_ids(so_union)})
        _briefs = [b for p in prs for b in p.get("order_briefs") or []]   # G1-A — isi semua pesanan yang digabung
        _origin.update({"order_briefs": _briefs} if _briefs else {})
    numbers = [p["number"] for p in prs]
    po = {
        "id": new_id("po"),
        "po_number": await next_doc_number("purchase_orders", "po_number", "PO-", entity_id=entity_id),
        "supplier_id": supplier_id, "supplier_name": supplier.get("name", ""),
        "supplier_contact": sup_contact, "supplier_npwp": supplier.get("npwp", ""),
        "warehouse_id": warehouse_id, "warehouse_name": warehouse["name"],
        "warehouse_city": warehouse.get("city", ""),
        "ship_to_site_id": _dest["site_id"], "ship_to_site_name": _dest["site_name"],
        "items": items, "total_amount": total_amount, "entity_id": entity_id,
        "items_discount_total": pricing["items_discount_total"],
        "order_discount_percent": pricing["order_discount_percent"],
        "order_discount_amount": pricing["order_discount_amount"],
        "discount_total": pricing["discount_total"],
        "net_subtotal": pricing["net_subtotal"],
        "dpp": pricing["dpp"], "ppn_rate": pricing["ppn_rate"],
        "ppn_mode": pricing["ppn_mode"], "is_pkp": pricing["is_pkp"],
        "ppn_amount": pricing["ppn_amount"], "grand_total": grand_total, "tax_mode": "",
        "tax_snapshot": pricing["tax_snapshot"],   # TX-T1 (D3) — aturan pajak saat PO dibuat
        "expected_delivery_date": expected_delivery_date or pr.get("needed_by_date", ""),
        "notes": notes or f"Dari {', '.join(numbers)}",
        **po_persetujuan.kolom(appr, total_amount),
        "amount_paid": 0.0, "returned_amount": 0.0, "outstanding": round(grand_total, 2),
        "payment_status": "unpaid", "payments": [],
        "source_pr_id": pr["id"], "source_pr_number": pr["number"],
        "source_pr_line_nos": [it.get("line_no") for it in lines_by_pr[pr["id"]]],
        # P15.1 — PO gabungan: SEMUA PR asal (`pr_id` tetap PR pertama demi pembaca lama).
        "pr_ids": [p["id"] for p in prs], "pr_numbers": numbers,
        "source_pr_lines": {p["id"]: [it.get("line_no") for it in lines_by_pr[p["id"]]] for p in prs},
        "merged_from_prs": multi,
        # P-0 (prasyarat FASE P, 2026-08-20) — nama field KANONIK untuk rantai
        # PO → PR → SO. Sebelum ini hanya ada `source_pr_*` yang **tidak pernah
        # dibaca siapa pun**, sehingga papan PO tidak bisa menjawab "PO ini untuk
        # pesanan siapa" dan kolom Nama Sales akan selamanya kosong.
        # `source_so_ids` diturunkan dari PR (PR hasil "ulangi pesanan" menyimpan
        # `source="so_repeat"` + `source_ref_id`), bukan diketik.
        "pr_id": pr["id"], "pr_number": pr["number"], "source": "pr",
        "source_so_ids": so_union,
        # P-0 — kolom "Nama Sales" papan PO: DIRUNUT dari SO asal, tidak diketik.
        # Sengaja KOSONG untuk PO pembelian rutin (lihat `_sales_of_so_ids`).
        **_origin,
        **await _ful.tautan_po_dari_pr(prs),   # G6-A — QC, status Siap, dan surat jalan membaca pesanan khusus PO
        # FASE P — papan PO per lini: progres tahap ADA sejak PO lahir (kosong).
        **_board.PO_BOARD_EMPTY,
        "contract_ids": sorted(used_contracts),
        # R6.3 — Budget Control: tag anggaran (default akun Persediaan bila tak di-tag)
        "budget_dimension": "", "budget_key": "",
        "version": 1, "amendments": [],
        "timeline": (
            [timeline_entry("created", f"PO dibuat dari {', '.join(numbers)}", actor_name,
                            f"{len(items)} item · {rupiah(total_amount)}")]
            + ([timeline_entry("submitted_for_approval", f"Menunggu persetujuan {required_role}",
                               actor_name,
                               f"deviasi harga +{price_deviation['max_deviation_pct']}%"
                               if price_deviation["flagged"] else "nilai melebihi batas")]
               if needs_approval else [])
        ),
        "created_by": actor_name, "created_by_id": actor.get("id", ""),
        "created_at": now, "updated_at": now,
    }
    # Fase A · PS-09/D-19 — grade: hormati grade dari kontrak/barang supplier, sisanya diturunkan.
    await grade_service.stamp_expected_grade(po["items"], allow_derive=True, context="PO dari PR")
    # R6.3 — Budget Control: PO hasil realisasi PR WAJIB tunduk aturan anggaran yang sama
    #        dengan PO manual (mode off/warn/block per entitas).
    from services import budget_service
    try:
        budget_check = await budget_service.enforce_po_budget(po, "po_create", actor)
    except ValueError as exc:
        raise SourcingError(str(exc)) from exc
    po["budget_check"] = budget_check
    if budget_check.get("warnings"):
        po["timeline"].append(timeline_entry(
            "budget_warning", "Peringatan anggaran", actor_name,
            " · ".join(budget_check["warnings"])[:400]))
    # KN-B03 — klaim ATOMIK PR sebelum PO nyata dibuat: dua realisasi bersamaan → tepat
    # satu PO (yang lain 409), bukan dua PO + tugas gudang ganda dengan PR mencatat satu.
    from services import atomic_claim as _saga
    claimed: List[tuple] = []
    niat = {"po_id": po["id"], "supplier_reason": supplier_reason, "lebih": lebih,   # G7-T (KB-11)
            "pelaku": {k: actor.get(k) or "" for k in ("id", "name", "email")}}
    try:
        for p in prs:
            got = await _saga.claim("purchase_requisitions", p["id"], "pr_realize_to_po",
                                    precondition={"status": p.get("status")}, actor=actor.get("name", ""),
                                    niat=niat)
            claimed.append((p["id"], (got.get(_saga.LOCK) or {}).get("token", "")))
            lines_by_pr[p["id"]] = _baris_terkunci(p, got, lines_by_pr[p["id"]])
    except Exception:
        for cid, tok in claimed:   # P15.1 — gagal klaim satu PR → lepas semua yang sudah diklaim
            await _saga.release("purchase_requisitions", cid, tok)
        raise
    from services import line_scope as _lines            # FASE L
    await _lines.stamp_doc(db, po)
    await db.purchase_orders.insert_one(dict(po))
    # FASE G-4 — PO hasil realisasi PR menaut ke PR-nya (dua arah).
    from services import doc_refs_service as _refs
    for p in prs:
        await _refs.safe_link(("purchase_order", po["id"]),
                              ("purchase_requisition", p["id"]), "parent",
                              note="realisasi permintaan pembelian" + (" (PO gabungan)" if multi else ""))
    if not needs_approval:
        await _create_inbound_tasks_for_po(po)
        from services.alokasi_pesanan import kedatangan_berubah
        await kedatangan_berubah(po)   # G5-B — pesanan yang menunggu barangnya langsung terikat ke PO ini
    else:
        from services.notification_service import notify_po_awaiting_approval
        await notify_po_awaiting_approval(po)

    for cid in used_contracts:
        await cs.mark_used(cid)
    for sid, price in used_items:
        await sis.mark_used(sid, price)

    for p in prs:
        plines = lines_by_pr[p["id"]]
        for it in plines:
            _record(it, kind="purchase_order", ref_id=po["id"], ref_number=po["po_number"],
                    qty=float(it["quantity"]) - float(it.get("realized_qty") or 0), actor=actor_name)
        p.setdefault("timeline", []).append(timeline_entry(
            "realized_po", f"{len(plines)} baris direalisasi ke {po['po_number']}"
            + (f" (gabungan {', '.join(numbers)})" if multi else ""), actor_name, f"{rupiah(total_amount)}"))
        p["over_need"] = [*(p.get("over_need") or []), *lebih.get(p["id"], [])]
    # G1-H / G7-T — selagi SEMUA PR masih terkunci: yang mati di sini diteruskan `lanjutkan_realisasi` dengan tautan yang sama.
    peringatan = await _odb.tautkan_po(po, supplier_reason, actor, prs=prs)
    updated_all: List[Dict[str, Any]] = []
    for p in prs:
        updated_all.append(await _save_realization(p, extra={
            "po_id": p.get("po_id") or po["id"],
            "po_number": p.get("po_number") or po["po_number"],
            "converted_by": actor_name, "over_need": p["over_need"],
        }))
    updated_all = [await sesudah_kunci_lepas(p["id"], actor_name) for p in updated_all]
    return {"pr": updated_all[0], "prs": updated_all, "po": safe_doc(po), "warnings": peringatan}


async def lanjutkan_realisasi(doc: Dict[str, Any], _aktor: Dict[str, Any]) -> Dict[str, Any]:
    """G7-T (KB-11) — realisasi PR yang prosesnya mati. PO-nya belum lahir → tidak pernah terjadi, kunci dilepas. Sudah
    lahir → baris PR dicatat terealisasi ke PO ITU, bukan dibiarkan terbuka lalu melahirkan PO kedua."""
    from routers.purchase_orders import _create_inbound_tasks_for_po
    from services import atomic_claim as _saga
    from services import doc_refs_service as _refs
    from services import niat as _niat
    lk = await _niat.ambil_kunci("purchase_requisitions", doc, "pr_realize_to_po")
    kunci = lk[_saga.LOCK]
    po = await db.purchase_orders.find_one({"id": kunci["niat"]["po_id"]}, {"_id": 0})
    if not po:
        await _saga.release("purchase_requisitions", lk["id"], kunci["token"])
        return {}
    pr = await _load_pr(lk["id"])
    await _refs.safe_link(("purchase_order", po["id"]), ("purchase_requisition", pr["id"]), "parent",
                          note="realisasi permintaan pembelian")
    if po["status"] == "pending":
        await _create_inbound_tasks_for_po(po)   # idempoten per baris
    elif po["status"] == "waiting_approval":
        from services.notification_service import notify_po_awaiting_approval
        await notify_po_awaiting_approval(po)
    catat = 0
    for a in [a for i in po["items"] for a in i.get("pr_allocations") or [] if a["pr_id"] == pr["id"]]:
        for it in pr["items"]:
            if it.get("line_no") == a["line_no"] and not any(r.get("ref_id") == po["id"] for r in it.get("realizations") or []):
                _record(it, kind="purchase_order", ref_id=po["id"], ref_number=po["po_number"], qty=a["qty"], actor=kunci["by"])
                catat += 1
    if catat:
        pr.setdefault("timeline", []).append(timeline_entry(
            "realized_po", f"{catat} baris direalisasi ke {po['po_number']}", kunci["by"], rupiah(po.get("total_amount") or 0)))
    if po["status"] not in PO_DEAD_STATUSES:
        from services import special_order_beli as _odb
        niat = kunci["niat"]
        pr["over_need"] = [*(pr.get("over_need") or []), *(niat.get("lebih") or {}).get(pr["id"], [])]
        await _odb.tautkan_po(po, niat.get("supplier_reason") or "", niat.get("pelaku") or {"name": kunci["by"]}, prs=[pr])
    pr = await _save_realization(pr, extra={"po_id": pr.get("po_id") or po["id"], "po_number": pr.get("po_number") or po["po_number"],
                                            "converted_by": kunci["by"], "over_need": pr.get("over_need") or []})
    if po["status"] in PO_DEAD_STATUSES:   # PO-nya keburu dibatalkan/ditolak: baris PR terbuka kembali
        await release_po_realizations(po["id"], actor_name=kunci["by"])
    return await sesudah_kunci_lepas(pr["id"], kunci["by"])   # PO ini atau PO lain milik PR-nya keburu dikurangi


# UAT 24 Okt (audit UI tahap 2) — G4-12: PO yang DIBATALKAN/DITOLAK dulu tidak mengembalikan baris PR-nya,
# sehingga PR tetap "Jadi PO" menunjuk PO mati (terbukti: route `POST /purchase-orders/{id}/cancel` hanya
# mengubah PO & tugas gudang). Dua fungsi di bawah membalik realisasinya; router PO perlu memanggil
# `release_po_realizations` setelah PO batal/ditolak (lihat laporan G4 — berkas router bukan milik G4).
PO_DEAD_STATUSES = ("cancelled", "rejected")


def _void_po_realizations(pr: Dict[str, Any], ref_id: str, *, actor: str, reason: str,
                          kind: str = "purchase_order") -> tuple:
    """Tandai realisasi baris PR ke dokumen `ref_id` (PO, atau order makloon bila `kind="makloon_order"`) sebagai batal
    (`voided`) & kurangi `realized_qty`. Murni (tanpa DB) — dikembalikan (jumlah baris, qty dilepas, nomor dokumen)."""
    lines, qty, number = 0, 0.0, ""
    for it in pr.get("items") or []:
        for r in it.get("realizations") or []:
            if r.get("type") != kind or r.get("ref_id") != ref_id or r.get("voided"):
                continue
            q = float(r.get("qty") or 0)
            it["realized_qty"] = round(max(float(it.get("realized_qty") or 0) - q, 0.0), 3)
            r.update({"voided": True, "voided_at": now_iso(), "voided_by": actor, "voided_reason": reason})
            lines += 1
            qty += q
            number = r.get("ref_number") or number
    return lines, round(qty, 3), number


async def _ubah_terkunci(pr_id: str, ubah: Callable[[Dict[str, Any]], Optional[Dict[str, Any]]], *,
                         actor_name: str) -> Optional[Dict[str, Any]]:
    """G6-A — ubah catatan realisasi satu PR di bawah kunci yang sama dengan pembuatan PO/order makloon, supaya keduanya
    tidak saling menimpa. `ubah(pr)` mengembalikan isian tambahan untuk disimpan, atau None bila tidak ada yang berubah."""
    from services import atomic_claim as _saga
    # G7-T — selagi terkunci belum ada tulisan lain, jadi kunci yang tertinggal proses mati boleh diambil alih siapa pun.
    pr = await _saga.ambil_alih("purchase_requisitions", pr_id, "pr_sesuaikan_realisasi") or await _saga.claim_tunggu(
        "purchase_requisitions", pr_id, "pr_sesuaikan_realisasi", actor=actor_name, niat={})
    token = pr.pop(_saga.LOCK)["token"]
    try:
        ensure_line_shape(pr)
        extra = ubah(pr)
        if extra is None:
            await _saga.release("purchase_requisitions", pr_id, token)
            return None
        if pr.get("status") == "converted" and compute_realization(pr)["realization_status"] != "realized":
            extra["status"] = "approved"
        return await _save_realization(pr, extra=extra)
    except Exception:
        await _saga.release("purchase_requisitions", pr_id, token)
        raise


async def lanjutkan_penyesuaian(doc: Dict[str, Any], _aktor: Dict[str, Any]) -> Dict[str, Any]:
    """G7-T — penyesuaian yang prosesnya mati: kuncinya dilepas, lalu catatannya disamakan dengan dokumennya."""
    from services import atomic_claim as _saga
    from services import niat as _niat
    lk = await _niat.ambil_kunci("purchase_requisitions", doc, "pr_sesuaikan_realisasi")
    await _saga.release("purchase_requisitions", doc["id"], lk[_saga.LOCK]["token"])
    return await segarkan_realisasi(doc["id"])


async def _sesudah_berubah(pr: Dict[str, Any], po_id: str, catatan: str, actor_name: str) -> None:
    from services import special_order_fulfillment as _ful
    await _ful.samakan_dokumen_po(pr, po_id, catatan, actor_name)


async def samakan_catatan_pesanan(po: Dict[str, Any], *, actor_name: str = "Sistem", event: str = "berubah") -> None:
    """G7-T3 — PR-nya sudah sama tetapi prosesnya mati sebelum pesanan khususnya ikut. Yang sudah sama tidak disentuh."""
    for pr in await db.purchase_requisitions.find({"items.realizations.ref_id": po["id"]}, {"_id": 0}).to_list(100) if po.get("special_order_ids") else []:
        await _sesudah_berubah(pr, po["id"], f"{po.get('po_number') or 'PO'} {event}", actor_name)


async def release_po_realizations(po_id: str, *, actor_name: str = "Sistem", reason: str = "",
                                  event: str = "dibatalkan") -> List[Dict[str, Any]]:
    """PO batal/ditolak → baris PR yang direalisasikan ke PO itu kembali TERBUKA; PR `converted` kembali
    `approved` (bisa direalisasikan lagi) dengan catatan di riwayat. Idempoten (realisasi `voided` dilewati).
    Juga menangani PR lama hasil award RFQ yang hanya menyimpan `po_id` tanpa catatan realisasi baris."""
    def lepas(pr: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        lines, _qty, number = _void_po_realizations(pr, po_id, actor=actor_name, reason=reason)
        if not lines and pr.get("po_id") != po_id:
            return None
        number = number or pr.get("po_number") or "PO"
        pr.setdefault("timeline", []).append(timeline_entry(
            "po_released", f"{number} {event} — "
            + (f"{lines} baris kembali terbuka" if lines else "PR kembali bisa direalisasikan"),
            actor_name, reason or ""))
        extra: Dict[str, Any] = {}
        if pr.get("po_id") == po_id:
            alive = [r for it in pr["items"] for r in it.get("realizations") or []
                     if r.get("type") == "purchase_order" and not r.get("voided")]
            extra["po_id"] = alive[-1]["ref_id"] if alive else ""
            extra["po_number"] = alive[-1].get("ref_number", "") if alive else ""
        return extra
    out: List[Dict[str, Any]] = []
    for pr_id in await db.purchase_requisitions.distinct("id", {"$or": [{"items.realizations.ref_id": po_id}, {"po_id": po_id}]}):
        pr = await _ubah_terkunci(pr_id, lepas, actor_name=actor_name)
        if pr:
            out.append(pr)
            await _sesudah_berubah(pr, po_id, f"PO {event}", actor_name)
    return out


async def hidupkan_realisasi_po(po_id: str, *, actor_name: str = "Sistem") -> int:
    """G1-H — PO yang sempat ditolak kini berlaku lagi: catatannya di PR dibuka dengan jumlah 0, lalu `samakan_realisasi_po`
    mengisinya sebatas sisa yang masih terbuka. → jumlah PR yang catatannya dibuka."""
    def buka(pr: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        n = 0
        for it in pr.get("items") or []:
            milik = [r for r in it.get("realizations") or [] if r.get("type") == "purchase_order" and r.get("ref_id") == po_id]
            if milik and all(r.get("voided") for r in milik):
                milik[-1].update({"qty_awal": milik[-1].get("qty_awal", milik[-1].get("qty")), "qty": 0.0, "voided": False, "dibuka_at": now_iso(), "dibuka_oleh": actor_name})
                n += 1
        return {} if n else None
    ids = await db.purchase_requisitions.distinct("id", {"items.realizations": {"$elemMatch": {"ref_id": po_id, "voided": True}}})
    return sum([bool(await _ubah_terkunci(pr_id, buka, actor_name=actor_name)) for pr_id in ids])


# ─── G6-A: catatan realisasi = PO yang masih berlaku ─────────────────────────
def jumlah_tercatat(pr: Dict[str, Any], ref_id: str) -> float:
    """Jumlah baris PR ini yang tercatat dibeli/dikerjakan lewat satu PO atau order makloon."""
    return round(sum(float(r.get("qty") or 0) for it in pr.get("items") or [] for r in it.get("realizations") or []
                     if r.get("ref_id") == ref_id and not r.get("voided")), 3)


def jumlah_berlaku(po: Dict[str, Any], it: Dict[str, Any]) -> float:
    """Jumlah satu baris PO yang masih akan (atau sudah) menjadi barang, satuan baris PO: PO batal/ditolak 0, PO ditutup
    kurang = yang sudah diterima, selain itu yang dipesan. Barang yang dikembalikan dengan potong tagihan tidak dihitung."""
    if po.get("status") in PO_DEAD_STATUSES:
        return 0.0
    dasar = it.get("received_qty") if po.get("status") == "closed_short" else it.get("quantity")
    return round(max(float(dasar or 0) - float(it.get("returned_qty") or 0), 0.0), 3)


async def _berlaku_di_satuan(po: Dict[str, Any], baris: Dict[str, Any], prod: Dict[str, Any]) -> Optional[float]:
    """Jumlah PO yang masih berlaku untuk barang baris PR ini, dalam satuan baris PR; None = satuannya tidak bisa disamakan
    (dibiarkan seperti tercatat, tidak ditebak 1:1)."""
    total = 0.0
    for it in po.get("items") or []:
        if it.get("product_id") != baris.get("product_id"):
            continue
        q, q_pr = jumlah_berlaku(po, it), float(baris.get("quantity") or 0)
        if q and (it.get("unit") or "") != (baris.get("unit") or ""):
            try:
                dasar_pr = await uomr.jumlah_dasar(baris, prod)
                q = await uomr.jumlah_dasar(it, prod, q) * q_pr / dasar_pr if dasar_pr else 0.0
            except uomr.UomRuleError as exc:
                logger.warning("[realisasi] satuan %s dan PR tidak bisa disamakan: %s", po.get("po_number"), exc)
                return None
        total += q
    return round(total, 3)


async def dengan_po_belum_tercatat(pr: Dict[str, Any], po_id: str) -> Dict[str, Any]:
    """Salinan PR seolah satu PO sudah tercatat di barisnya, untuk PO yang lahir dari proses yang belum selesai mencatat (RFQ
    yang baru dimenangkan, PO dari PR). Jumlahnya milik PO itu, bukan seluruh kebutuhan; tidak disimpan."""
    po, items = await db.purchase_orders.find_one({"id": po_id}, {"_id": 0}) or {}, []
    jatah = [a for i in po.get("items") or [] for a in i.get("pr_allocations") or [] if a.get("pr_id") == pr["id"]]
    for it in pr.get("items") or []:
        prod = await db.products.find_one({"id": it.get("product_id") or ""}, {"_id": 0}) or {}
        batas = sum(float(a.get("qty") or 0) for a in jatah if a.get("line_no") == it.get("line_no")) if jatah else float(it.get("quantity") or 0)
        qty = min(await _berlaku_di_satuan(po, it, prod) or 0.0, batas)
        items.append({**it, "realizations": [*(it.get("realizations") or []), {"type": "purchase_order", "ref_id": po_id, "qty": qty}]})
    return {**pr, "items": items}


def _sumber_rfq(po: Dict[str, Any], pr: Dict[str, Any]) -> bool:
    return bool(po.get("source_rfq_id")) and pr["id"] in (po.get("pr_id"), po.get("source_pr_id"))


def _bagi(prs: List[Dict[str, Any]], po: Dict[str, Any], berlaku: Dict[tuple, Optional[float]], actor: str) -> Dict[str, List[str]]:
    """Samakan catatan realisasi `prs` (urutan pelayanan) dengan jumlah PO yang masih berlaku. PO gabungan melayani PR pertama
    dulu; satu catatan tidak pernah melebihi sisa barisnya. Kembalian: {pr_id: keterangan perubahan}."""
    sisa: Dict[str, float] = {}
    ubah: Dict[str, List[str]] = {}
    for pr in prs:
        # Baris jalur beli didahulukan: barang yang sama di jalur makloon tidak ikut menyerap PO hasil RFQ.
        for it in sorted(pr.get("items") or [], key=lambda x: x.get("fulfillment_mode") == "makloon"):
            pid, hidup = it.get("product_id"), berlaku.get((pr["id"], it.get("line_no")))
            milik = [r for r in it.get("realizations") or [] if r.get("type") == "purchase_order" and r.get("ref_id") == po["id"]]
            rekam = next((r for r in milik if not r.get("voided")), None)
            if not pid or hidup is None or (rekam is None and (milik or not _sumber_rfq(po, pr))):
                continue   # baris ini tidak dibeli lewat PO tersebut
            tersedia = sisa.setdefault(pid, hidup)
            buka = max(float(it.get("quantity") or 0) - float(it.get("realized_qty") or 0), 0.0)
            dulu = float((rekam or {}).get("qty") or 0)
            kini = round(min(tersedia, buka + dulu), 3)
            sisa[pid] = round(tersedia - kini, 3)
            if abs(kini - dulu) <= BEDA_MIN:
                continue
            if rekam is None:   # PO hasil RFQ: satu-satunya PO yang lahir tanpa menulis catatan di sini
                _record(it, kind="purchase_order", ref_id=po["id"], ref_number=po.get("po_number", ""), qty=kini, actor=actor)
            else:
                rekam.setdefault("qty_awal", dulu)
                rekam.update({"qty": kini, "disamakan_at": now_iso(), "disamakan_oleh": actor})
                it["realized_qty"] = round(max(float(it.get("realized_qty") or 0) + kini - dulu, 0.0), 3)
            ubah.setdefault(pr["id"], []).append(
                f"{it.get('sku') or it.get('product_name') or 'Barang'} {angka(kini)} {it.get('unit') or ''}".strip())
    return ubah


async def _samakan(po_id: str, actor: str, alasan: str) -> List[Dict[str, Any]]:
    async def baca() -> tuple:
        po = await db.purchase_orders.find_one({"id": po_id}, {"_id": 0})
        if not po or po.get("status") in PO_DEAD_STATUSES:
            return None, [], {}
        urut = [x for x in [*(po.get("pr_ids") or []), po.get("pr_id"), po.get("source_pr_id")] if x]
        prs = await db.purchase_requisitions.find({"$or": [{"items.realizations.ref_id": po_id}, {"id": {"$in": urut}}]},
                                                  {"_id": 0}).to_list(100)
        prs.sort(key=lambda p: urut.index(p["id"]) if p["id"] in urut else len(urut))
        berlaku, barang = {}, {}
        for pr in prs:
            ensure_line_shape(pr)
            for it in pr.get("items") or []:
                pid = it.get("product_id")
                if pid and pid not in barang:
                    barang[pid] = await db.products.find_one({"id": pid}, {"_id": 0}) or {}
                if pid:
                    berlaku[(pr["id"], it.get("line_no"))] = await _berlaku_di_satuan(po, it, barang[pid])
        return po, prs, berlaku
    po, prs, berlaku = await baca()
    if not po or not _bagi(prs, po, berlaku, actor):
        return []
    from services import atomic_claim as _saga
    kunci: Dict[str, str] = {}
    out: List[Dict[str, Any]] = []
    try:
        for pr_id in sorted(p["id"] for p in prs):
            got = await _saga.claim_tunggu("purchase_requisitions", pr_id, "pr_sesuaikan_realisasi", actor=actor, niat={})
            kunci[pr_id] = got[_saga.LOCK]["token"]
        po, prs, berlaku = await baca()   # dibaca ulang sesudah terkunci: PO dan PR bisa sudah berubah lagi
        ubah = _bagi(prs, po, berlaku, actor) if po else {}
        for pr in prs:
            if pr["id"] not in ubah or pr["id"] not in kunci:
                continue
            pr.setdefault("timeline", []).append(timeline_entry(
                "po_disamakan", f"{po.get('po_number')} kini {', '.join(ubah[pr['id']])}", actor, alasan or ""))
            extra = {"po_id": pr.get("po_id") or po["id"], "po_number": pr.get("po_number") or po.get("po_number", "")}
            if pr.get("status") not in ("approved", "converted"):   # PR yang dibatalkan tidak dihidupkan lagi
                extra["status"] = pr.get("status")
            elif compute_realization(pr)["realization_status"] != "realized":
                extra["status"] = "approved"
            out.append(await _save_realization(pr, extra=extra))
            kunci.pop(pr["id"])
    finally:
        for pr_id, token in kunci.items():
            await _saga.release("purchase_requisitions", pr_id, token)
    for pr in out:
        await _sesudah_berubah(pr, po_id, f"{po.get('po_number')} kini {', '.join(ubah[pr['id']])}", actor)
    return out


async def samakan_realisasi_po(po_id: str, *, actor_name: str = "Sistem", alasan: str = "") -> List[Dict[str, Any]]:
    """SATU pintu: sesudah jumlah satu PO berubah (diamandemen, ditutup kurang, potong tagihan), catatan realisasi PR-nya dan
    catatan dokumen di pesanan khususnya mengikuti jumlah yang masih berlaku. Sisanya terbuka lagi: PR kembali Disetujui dan
    bisa dibeli lewat halaman PR maupun tombol di pesanan. PO dinaikkan lagi ikut naik, tidak melebihi PR-nya. Idempoten.
    Kegagalannya tidak membatalkan perubahan PO: `segarkan_realisasi` mengulang sebelum PR itu dibeli lagi."""
    try:
        return await _samakan(po_id, actor_name, alasan)
    except Exception as exc:  # noqa: BLE001
        logger.warning("[realisasi] PR milik PO %s belum disamakan: %s", po_id, getattr(exc, "detail", None) or exc)
        return []


async def segarkan_realisasi(pr_id: str, *, actor_name: str = "Sistem") -> Dict[str, Any]:
    """Sebelum PR dibeli/dikerjakan lagi: samakan dulu dengan semua dokumen yang pernah lahir darinya, termasuk data lama (PO
    dikurangi sebelum aturan ini, PO hasil RFQ tanpa catatan) dan penyamaan yang dulu gagal."""
    pr = await _load_pr(pr_id)
    def rujukan(kind: str) -> set:
        return {r.get("ref_id") for it in pr["items"] for r in it.get("realizations") or []
                if r.get("type") == kind and not r.get("voided")}
    rfq = {"$or": [{"pr_id": pr_id}, {"source_pr_id": pr_id}], "source_rfq_id": {"$nin": ["", None]}}
    po_ids = rujukan("purchase_order") | set(await db.purchase_orders.distinct("id", rfq))
    mko_ids = rujukan("makloon_order")
    for po in await db.purchase_orders.find({"id": {"$in": sorted(po_ids)}}, {"_id": 0, "id": 1, "status": 1}).to_list(200) if po_ids else []:
        if po.get("status") in PO_DEAD_STATUSES:
            await release_po_realizations(po["id"], actor_name=actor_name, event="sudah tidak berlaku")
        else:
            await samakan_realisasi_po(po["id"], actor_name=actor_name)
    for mko_id in await db.makloon_orders.distinct("id", {"id": {"$in": sorted(mko_ids)}, "status": "cancelled"}) if mko_ids else []:
        await release_mko_realizations(mko_id, reason="order makloon sudah batal")
    return await _load_pr(pr_id)


async def sesudah_kunci_lepas(pr_id: str, actor_name: str) -> Dict[str, Any]:
    """Dipanggil pemegang kunci PR begitu kuncinya lepas. Selama terkunci, perubahan jumlah PO mana pun milik PR itu bisa
    menyerah menunggu; semuanya disamakan di sini, bukan hanya PO pemegang kuncinya. Yang masih gagal menunggu penyapu berkala."""
    try:
        return await segarkan_realisasi(pr_id, actor_name=actor_name)
    except Exception as exc:  # noqa: BLE001 — dokumennya sudah lahir, tidak dibatalkan oleh catatannya
        logger.warning("[realisasi] PR %s belum disamakan: %s", pr_id, getattr(exc, "detail", None) or exc)
        return await _load_pr(pr_id)


async def sapu_realisasi(sejak: str) -> int:
    """Penyapu berkala (`niat.sapu`): PO yang berubah sejak `sejak` tetapi belum tercatat di PR-nya, karena prosesnya mati atau
    kunci PR-nya terlalu lama tertahan. Yang sudah sama tidak disentuh. → jumlah PR yang dibetulkan."""
    dari_pr = {"$or": [{"pr_ids.0": {"$exists": True}}, {"pr_id": {"$nin": ["", None]}}, {"source_pr_id": {"$nin": ["", None]}}]}
    beres = 0
    async for po in db.purchase_orders.find({"updated_at": {"$gt": sejak}, **dari_pr}, {"_id": 0, "id": 1, "status": 1}):
        try:
            beres += len(await (release_po_realizations if po.get("status") in PO_DEAD_STATUSES else samakan_realisasi_po)(po["id"]))
        except Exception as exc:  # noqa: BLE001 — satu kegagalan tidak menghentikan sisanya; dicoba lagi putaran berikutnya
            logger.warning("[realisasi] PO %s belum disapu: %s", po["id"], getattr(exc, "detail", None) or exc)
    return beres


# ─── G6-A: PO hasil RFQ ─────────────────────────────────────────────────────
async def sisa_beli(pr_id: str) -> List[tuple]:
    """[(baris PR, sisa yang belum dibeli, rencana rollnya)] untuk baris jalur beli."""
    out = []
    for it in _open_lines(await segarkan_realisasi(pr_id), "purchase"):
        q, penuh = round(float(it["quantity"]) - float(it.get("realized_qty") or 0), 3), float(it["quantity"])
        rolls = it.get("qty_rolls")
        out.append((it, q, rolls if rolls in (None, "") or q >= penuh - EPS else int(round(int(rolls) * q / penuh))))
    return out


def _baris_rfq(pr: Dict[str, Any], ln: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Baris PR yang ditenderkan satu baris RFQ; RFQ lama tidak menyimpan nomor barisnya → dicocokkan dari barangnya."""
    sama = [it for it in pr.get("items") or [] if it.get("product_id") == ln.get("product_id")]
    return [it for it in sama if ln.get("pr_line_no") and it.get("line_no") == ln["pr_line_no"]] or sama


def periksa_sisa_rfq(pr: Dict[str, Any], baris: List[Dict[str, Any]], milik: Iterable[str] = ()) -> None:
    """Yang dimenangkan masih ada sisanya di PR asalnya; sudah dibeli lewat PO lain → 409 menyebut PO itu. `milik` = PO
    penetapan pemenang ini sendiri (kelanjutan yang terputus), tidak dihitung sebagai pembelian lain."""
    from fastapi import HTTPException
    milik = set(milik)
    ensure_line_shape(pr)
    for ln in baris:
        asal = _baris_rfq(pr, ln)
        total = sum(float(it.get("quantity") or 0) for it in asal)
        sisa = sum(max(float(it.get("quantity") or 0) - float(it.get("realized_qty") or 0), 0.0) for it in asal)
        sisa += sum(float(r.get("qty") or 0) for it in asal for r in it.get("realizations") or []
                    if r.get("ref_id") in milik and not r.get("voided"))
        if not asal or sisa + BEDA_MIN >= min(float(ln.get("quantity") or 0), total):
            continue
        nomor = ", ".join(dict.fromkeys(r.get("ref_number") or "" for it in asal for r in it.get("realizations") or []
                                        if not r.get("voided") and float(r.get("qty") or 0) > 0))
        raise HTTPException(status_code=409, detail=(
            f"{ln.get('product_name') or ln.get('sku')} di {pr.get('number')} sudah dibeli lewat {nomor}, sisanya "
            f"{angka(sisa)} dari {angka(total)} {asal[0].get('unit') or ''}. Batalkan RFQ ini, lalu buat RFQ baru dari "
            "permintaannya bila sisanya masih perlu dibeli."))


async def kunci_pr_rfq(rfq: Dict[str, Any], baris: List[Dict[str, Any]], actor: str, po_ids: Iterable[str] = ()) -> Optional[Dict[str, Any]]:
    """Kunci PR asal RFQ sebelum PO-nya lahir dan pastikan yang dimenangkan belum dibeli lewat PO lain. Dulu PR hanya
    ditandai "Jadi PO" tanpa jumlahnya, sehingga barang yang sama bisa dibeli dua kali. None = tidak ada PR yang dicatat.
    G7-T3 — `po_ids` = PO milik penetapan pemenang ini sendiri: pada kelanjutan yang terputus, kunci PR-nya diambil alih dan
    jumlah yang sudah tercatat lewat PO itu tidak dihitung sebagai pembelian lain."""
    from services import atomic_claim as _saga
    pr = await db.purchase_requisitions.find_one({"id": rfq.get("pr_id") or ""}, {"_id": 0, "id": 1, "status": 1})
    if not pr or pr.get("status") not in ("approved", "converted"):
        return None
    lanjutan = await _saga.ambil_alih("purchase_requisitions", pr["id"], "rfq_award", paksa=True, rfq_id=rfq["id"])
    if not lanjutan:   # G6-A — sisa PR dihitung dari PO yang masih berlaku, seperti realisasi PO biasa
        await segarkan_realisasi(pr["id"])
    pr = lanjutan or await _saga.claim("purchase_requisitions", pr["id"], "rfq_award", precondition={
        "status": {"$in": ["approved", "converted"]}}, actor=actor, niat={"rfq_id": rfq["id"]})
    try:
        periksa_sisa_rfq(pr, baris, po_ids)
        return pr
    except Exception:
        await _saga.release("purchase_requisitions", pr["id"], pr[_saga.LOCK]["token"])
        raise


async def catat_po_rfq(pr: Optional[Dict[str, Any]], pos: List[Dict[str, Any]], actor: Dict[str, Any],
                       lebih: Iterable[Dict[str, Any]] = ()) -> None:
    """Catat PO hasil RFQ di PR-nya (sudah dikunci `kunci_pr_rfq`) dengan catatan yang sama seperti PO biasa, lalu di pesanan
    khusus asalnya. RFQ tanpa PR (G7-T3): langsung di pesanan khususnya. `lebih` = catatan membeli lebih untuk PR itu."""
    from services import special_order_beli as _odb
    if not pos:
        return
    nama = actor.get("name", "Admin")
    if not pr:
        for po in pos:
            await _odb.tautkan_po(po, f"Pemenang permintaan penawaran {po.get('source_rfq_number') or ''}".strip(), actor)
        return
    for po in pos:
        berlaku = {}
        for it in pr["items"]:
            prod = await db.products.find_one({"id": it.get("product_id") or ""}, {"_id": 0}) or {}
            berlaku[(pr["id"], it.get("line_no"))] = await _berlaku_di_satuan(po, it, prod)
        _bagi([pr], po, berlaku, nama)
    kalimat = f"Direalisasi ke {', '.join(p['po_number'] for p in pos)} lewat {pos[0].get('source_rfq_number') or 'RFQ'}"
    if not any(kalimat == t.get("label") for t in pr.get("timeline") or []):   # kelanjutan (G7-T3): sudah tercatat
        pr.setdefault("timeline", []).append(timeline_entry("realized_po", kalimat, nama, ""))
    hidup = {r["ref_id"] for it in pr["items"] for r in it.get("realizations") or []
             if r.get("type") == "purchase_order" and not r.get("voided")}
    lama = pr.get("po_id") if pr.get("po_id") in hidup else ""
    baru = await _save_realization(pr, extra={
        "po_id": lama or pos[0]["id"], "po_number": pr.get("po_number") if lama else pos[0]["po_number"], "converted_by": nama,
        **({"over_need": [*(pr.get("over_need") or []), *(x for x in lebih if x not in (pr.get("over_need") or []))]} if lebih else {})})
    for po in pos:
        await _odb.tautkan_po(po, f"Pemenang permintaan penawaran {po.get('source_rfq_number') or ''}".strip(), actor, prs=[baru])
    await sesudah_kunci_lepas(pr["id"], nama)


async def release_mko_realizations(mko_id: str, *, actor_name: str = "Sistem", reason: str = "") -> List[Dict[str, Any]]:
    """G1-H (X1-01) — order makloon batal → baris PR-nya terbuka lagi, sama seperti PO batal (G4-12). Dulu baris itu tetap
    "terealisasi penuh" menunjuk order yang sudah batal, jadi kebutuhannya tidak bisa direalisasikan ulang. Idempoten."""
    def lepas(pr: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        lines, _qty, number = _void_po_realizations(pr, mko_id, actor=actor_name, reason=reason, kind="makloon_order")
        if not lines:
            return None
        pr.setdefault("timeline", []).append(timeline_entry(
            "makloon_released", f"{number or 'Order makloon'} dibatalkan — {lines} baris kembali terbuka",
            actor_name, reason or ""))
        return {}
    out: List[Dict[str, Any]] = []
    for pr_id in await db.purchase_requisitions.distinct("id", {"items.realizations.ref_id": mko_id}):
        try:
            pr = await _ubah_terkunci(pr_id, lepas, actor_name=actor_name)
        except Exception as exc:  # noqa: BLE001 — ordernya sudah batal; `segarkan_realisasi` mengulang pelepasannya
            logger.warning("[realisasi] PR %s belum dilepas dari order makloon %s: %s", pr_id, mko_id, getattr(exc, "detail", None) or exc)
            continue
        if pr:
            out.append(pr)
    return out


async def reconcile_dead_po_realizations(query: Optional[Dict[str, Any]] = None, *,
                                         actor_name: str = "Sistem (rekonsiliasi PR)") -> List[str]:
    """Perbaikan data lama: PR yang masih menunjuk PO batal/ditolak dilepas lewat `release_po_realizations`.
    Mengembalikan nomor PR yang berubah."""
    dead = {p["id"]: p.get("status") async for p in db.purchase_orders.find(
        {"status": {"$in": list(PO_DEAD_STATUSES)}}, {"_id": 0, "id": 1, "status": 1})}
    if not dead:
        return []
    changed: List[str] = []
    flt = {**(query or {}), "$or": [{"items.realizations": {"$elemMatch": {
        "type": "purchase_order", "ref_id": {"$in": list(dead)}, "voided": {"$ne": True}}}},
        {"po_id": {"$in": list(dead)}}]}
    po_ids: set = set()
    async for pr in db.purchase_requisitions.find(flt, {"_id": 0, "po_id": 1, "items.realizations": 1}):
        if pr.get("po_id") in dead:
            po_ids.add(pr["po_id"])
        for it in pr.get("items") or []:
            for r in it.get("realizations") or []:
                if r.get("type") == "purchase_order" and r.get("ref_id") in dead and not r.get("voided"):
                    po_ids.add(r["ref_id"])
    for pid in sorted(po_ids):
        ev = "ditolak" if dead[pid] == "rejected" else "dibatalkan"
        for doc in await release_po_realizations(pid, actor_name=actor_name, event=ev,
                                                 reason="PO sudah tidak berlaku (rekonsiliasi)"):
            changed.append(doc.get("number", ""))
    return changed


# ═══════════════════════════════════════════════════════════════════════════
# 3. REALISASI → ORDER MAKLOON (baris `makloon`)
# ═══════════════════════════════════════════════════════════════════════════
async def _sisa_dasar(line: Dict[str, Any], prod: Dict[str, Any], sisa: float) -> float:
    """G1-H (X1-03) — sisa baris PR (satuan dokumen) → satuan dasar barang: satuan yang dipakai rute, resep, dan order."""
    try:
        return await uomr.jumlah_dasar(line, prod, sisa)
    except uomr.UomRuleError as exc:
        raise SourcingError(str(exc)) from exc


async def makloon_prefill(pr_id: str, line_no: int) -> Dict[str, Any]:
    """Turunkan payload Wizard Makloon dari baris PR (1 klik dari PR).

    Cara kerja: baris PR menyebut **produk yang dibutuhkan** (output). Resep proses
    di-cari terbalik (`output_product_id == produk baris`) untuk mendapat bahan input,
    jenis proses, mitra default & yield → qty bahan dihitung dari target output.
    """
    pr = await _load_pr(pr_id)
    line = next((it for it in pr["items"] if int(it.get("line_no") or 0) == int(line_no)), None)
    if not line:
        raise SourcingError(f"Baris {line_no} tidak ada pada {pr['number']}.")
    if line.get("fulfillment_mode") != "makloon":
        raise SourcingError(f"Baris {line_no} dibeli dari pemasok, bukan dikerjakan mitra makloon. Realisasikan ke PO.")
    if not line.get("product_id"):
        raise SourcingError("Baris non-katalog tidak bisa diprefill — tentukan produk output dulu.")
    remaining = round(float(line["quantity"]) - float(line.get("realized_qty") or 0), 3)
    if remaining <= EPS:
        raise SourcingError(f"Baris {line_no} sudah terealisasi penuh.")
    from services.hpp_perkiraan import tanpa_harga
    pre = await rencana_makloon(pr, line, remaining)
    bahan = (pre.get("payload") or {}).get("material_product_id")
    return {**pre, "bahan_tanpa_hpp": await tanpa_harga(bahan, pr.get("entity_id") or DEFAULT_ENTITY_ID) if bahan else None}


async def rencana_makloon(pr: Dict[str, Any], line: Dict[str, Any], remaining: float) -> Dict[str, Any]:
    """Isi `makloon_prefill` untuk satu baris PR; `pr` boleh belum tersimpan (G1-H: kesiapan diperiksa sebelum PR lahir)."""
    pr_id, line_no = pr["id"], line["line_no"]
    entity_id = pr.get("entity_id") or DEFAULT_ENTITY_ID
    # MP-T2 — rute makloon barang (beberapa langkah, mitra/kontrak/resep per langkah) lebih dulu; resep tunggal = cadangan.
    from services import product_route_service as _routes
    from services import special_order_fulfillment as _ful
    menang = await _ful.kontrak_pemenang(pr, line_no)   # G1-H (X1-02) — pemenang sample pesanan khususnya didahulukan
    out_prod = await db.products.find_one({"id": line["product_id"]}, {"_id": 0}) or {}
    # G1-H (X1-03) — target dihitung di satuan dasar; dulu 100 meter diminta sebagai 100 yard.
    target, satuan = await _sisa_dasar(line, out_prod, remaining), out_prod.get("base_unit") or line.get("unit") or ""
    plan = await _routes.plan_makloon(line["product_id"], target, entity_id, kontrak_pilihan=menang)
    if plan.get("ready"):
        plan["payload"]["from_warehouse_id"] = pr.get("warehouse_id") or ""
        plan["payload"]["target_warehouse_id"] = pr.get("warehouse_id") or ""
        plan["payload"]["notes"] = f"Dari {pr['number']} baris {line_no}"
        return {"pr_id": pr_id, "pr_number": pr["number"], "line_no": line_no, **plan,
                "target_output_unit": satuan, "contract": {"id": "", "number": ""}}
    explain: List[str] = [f"Kebutuhan {pr['number']} baris {line_no}: "
                          f"{remaining:g} {line.get('unit') or satuan} {out_prod.get('name')}"
                          + (f" = {target:g} {satuan}" if target != remaining else "")]
    recipe = await db.process_recipes.find_one(
        {"output_product_id": line["product_id"], "status": "active",
         "entity_id": {"$in": [entity_id, "", None]}}, {"_id": 0})
    if not recipe:
        recipe = await db.process_recipes.find_one(
            {"output_product_id": line["product_id"]}, {"_id": 0})
    if not recipe:
        return {
            "pr_id": pr_id, "pr_number": pr["number"], "line_no": line_no,
            "ready": False,
            # G1-H — rutenya ada tetapi belum lengkap: sebutkan yang kurang di rute itu, jangan menyuruh membuat resep.
            "reason": plan["reason"] if plan.get("route") and plan.get("reason") else (
                       f"Belum ada Resep Proses yang menghasilkan '{out_prod.get('name')}'. "
                       "Buat resep dulu (Pembelian → Master Pembelian → Resep Proses) "
                       "agar bahan, mitra & yield bisa dihitung otomatis."),
            "target_output_qty": target, "target_output_unit": satuan, "output_product_id": line["product_id"],
            "explain": explain,
        }

    yield_factor = parse_decimal(recipe.get("yield_factor")) or 1.0
    waste_pct = parse_decimal(recipe.get("waste_pct"))
    effective = yield_factor * (1 - waste_pct / 100.0)
    if effective <= 0:
        effective = yield_factor or 1.0
    # P05 ACC-33 — bulatkan ke ATAS dari nilai mentah; round() lebih dulu bisa membulatkan ke bawah
    material_qty = round(math.ceil(round(target / effective * 100, 6)) / 100, 2)
    explain.append(f"Resep '{recipe.get('name')}': yield {yield_factor:g} × susut {waste_pct:g}% "
                   f"→ faktor efektif {effective:.4f}")
    explain.append(f"Bahan dibutuhkan ≈ {target:g} ÷ {effective:.4f} = {material_qty:g}")

    in_prod = await db.products.find_one({"id": recipe.get("input_product_id")}, {"_id": 0}) or {}
    makloon_id = recipe.get("default_makloon_id") or ""
    process_type = recipe.get("process_type") or ""
    pilihan = await _routes.kontrak_langkah({"process_type": process_type, "partner_id": makloon_id},
                                            line["product_id"], entity_id, menang)
    if pilihan:
        makloon_id = pilihan.get("partner_id") or makloon_id
    contract = pilihan or (await cs.resolve_active(
        partner_id=makloon_id, contract_type="makloon", process_type=process_type, product_id=line["product_id"],
        input_product_id=recipe.get("input_product_id") or "", entity_id=entity_id) if makloon_id else None)
    if contract:
        explain.append(f"Kontrak aktif {contract.get('contract_number')} — tarif "
                       f"{contract.get('tariff_basis')} @ {rupiah(parse_decimal(contract.get('tariff_rate')))}"
                       f" · susut {parse_decimal(contract.get('shrinkage_pct')):g}%")
    else:
        explain.append("Belum ada kontrak aktif untuk mitra default — tarif/susut memakai resep/kebijakan.")

    makloon_name = ""
    if makloon_id:
        mk = await db.makloons.find_one({"id": makloon_id}, {"_id": 0, "name": 1})
        makloon_name = (mk or {}).get("name", "")
    byp_prod: Dict[str, Any] = {}
    if recipe.get("byproduct_product_id"):
        byp_prod = await db.products.find_one(
            {"id": recipe.get("byproduct_product_id")}, {"_id": 0, "name": 1}) or {}
    return {
        "pr_id": pr_id, "pr_number": pr["number"], "line_no": line_no, "ready": True,
        "target_output_qty": target, "target_output_unit": satuan,
        "recipe": {"id": recipe.get("id"), "name": recipe.get("name"),
                   "process_type": process_type, "yield_factor": yield_factor,
                   "waste_pct": waste_pct},
        "contract": {"id": (contract or {}).get("id", ""),
                     "number": (contract or {}).get("contract_number", ""),
                     "tariff_basis": (contract or {}).get("tariff_basis", ""),
                     "tariff_rate": parse_decimal((contract or {}).get("tariff_rate"), 2)} if contract
        else {"id": "", "number": ""},
        "explain": explain,
        # Payload siap kirim ke POST /api/makloon-orders (bisa diedit user di wizard)
        "payload": {
            "mode": "process_only",
            "material_product_id": recipe.get("input_product_id") or "",
            "material_sku": in_prod.get("sku", ""),
            "material_name": in_prod.get("name", ""),
            "material_qty": material_qty,
            "material_unit": in_prod.get("base_unit", ""),
            "material_stage": in_prod.get("stage", ""),   # MP-T2 — wizard menyaring tahap langkah 1
            "from_warehouse_id": pr.get("warehouse_id") or "",
            "target_warehouse_id": pr.get("warehouse_id") or "",
            "entity_id": entity_id,
            "pr_id": pr_id, "pr_number": pr["number"], "pr_line_no": line_no,
            "notes": f"Realisasi {pr['number']} baris {line_no} — {out_prod.get('name')}",
            "steps": [{
                "process_type": process_type,
                "makloon_id": makloon_id, "makloon_name": makloon_name,
                "recipe_id": recipe.get("id") or "",
                "contract_id": (contract or {}).get("id", ""),
                "input_product_id": recipe.get("input_product_id") or "",
                # Nama/satuan disertakan agar Wizard Makloon bisa MENAMPILKAN produk
                # hasil yang sudah ter-prefill (tanpa ini kolom "Produk Hasil" tampak
                # kosong & ringkasan rantai menampilkan "?" walau data sudah benar).
                "input_name": in_prod.get("name", ""),
                "input_sku": in_prod.get("sku", ""),
                "input_unit": in_prod.get("base_unit", ""),
                "output_product_id": line["product_id"],
                "output_name": out_prod.get("name", ""),
                "output_sku": out_prod.get("sku", ""),
                "output_unit": out_prod.get("base_unit") or line.get("unit") or "",
                "byproduct_product_id": recipe.get("byproduct_product_id") or "",
                "byproduct_name": byp_prod.get("name", ""),
            }],
        },
    }


def isian_order(pre: Dict[str, Any]) -> Dict[str, Any]:
    """Isian order makloon dari rencananya; yang datanya belum cukup ditolak dengan sebabnya."""
    if not pre.get("ready"):
        raise SourcingError(pre.get("reason") or "Prefill makloon tidak tersedia.")
    if pre.get("qty_ready") is False:   # G1-D MK-0 (N12-02) — rencana rute tanpa GSM/lebar: qty bahan tidak ditebak
        raise SourcingError(" ".join(pre.get("warnings") or []) or
                            "Qty bahan tidak bisa dihitung dari rute — isi lewat Wizard Order Makloon.")
    return dict(pre["payload"])


def _baris_makloon(pr: Dict[str, Any], line_no: int) -> Dict[str, Any]:
    """Baris PR yang masih boleh direalisasikan ke order makloon; selain itu ditolak dengan alasannya."""
    if pr.get("status") not in ("approved", "converted"):
        raise SourcingError(belum_disetujui(pr))
    line = next((it for it in pr["items"] if int(it.get("line_no") or 0) == int(line_no)), None)
    if not line:
        raise SourcingError(f"Baris {line_no} tidak ada pada {pr['number']}.")
    if line.get("fulfillment_mode") != "makloon":
        raise SourcingError(f"Baris {line_no} dibeli dari pemasok, bukan dikerjakan mitra makloon. Realisasikan ke PO.")
    if float(line["quantity"]) - float(line.get("realized_qty") or 0) <= EPS:
        raise SourcingError(f"Baris {line_no} sudah terealisasi penuh.")
    return line


async def realize_to_makloon(pr_id: str, line_no: int, payload: Dict[str, Any],
                             actor: Dict[str, Any]) -> Dict[str, Any]:
    """Buat Order Makloon dari baris PR ber-mode `makloon` & catat realisasinya.

    G1-H (X1-01) — PR diklaim dulu lalu dibaca ulang (pola yang sama dengan realisasi ke PO), sehingga dua realisasi
    bersamaan (halaman PR dan tombol di pesanan khusus) melahirkan satu order. PR milik pesanan khusus: ordernya langsung
    ditautkan ke pesanan itu, dari pintu mana pun realisasinya."""
    from services import atomic_claim as _saga

    awal = await segarkan_realisasi(pr_id)
    _baris_makloon(awal, line_no)
    got = await _saga.claim("purchase_requisitions", pr_id, "pr_realize_to_makloon",
                            precondition={"status": awal["status"]}, actor=actor.get("name", ""),
                            niat={"line_no": int(line_no)})   # G7-T
    token = (got.get(_saga.LOCK) or {}).get("token", "")
    try:
        pr = await _load_pr(pr_id)
        pr.pop(_saga.LOCK, None)
        line = _baris_makloon(pr, line_no)
        order = await _lahirkan_mko(pr, line, payload, actor, token=token)
    except Exception:   # order belum lahir → kunci dilepas, bisa diulang
        await _saga.release("purchase_requisitions", pr_id, token)
        raise
    try:
        from services import special_order_fulfillment as _ful
        await _ful.catat_mko_dari_pr(pr, order, actor)   # G7-T: sebelum kunci dilepas, supaya ikut diteruskan
        out = await _catat_mko(pr, line, order, actor)
    except Exception as exc:   # order SUDAH lahir → kunci ditinggal terlihat, tidak menulis dua kali
        await _saga.mark_failed("purchase_requisitions", pr_id, str(exc))
        raise
    return out


async def lanjutkan_realisasi_makloon(doc: Dict[str, Any], _aktor: Dict[str, Any]) -> Dict[str, Any]:
    """G7-T — realisasi PR ke order makloon yang prosesnya mati. Ordernya belum lahir → tidak pernah terjadi, kunci
    dilepas. Sudah lahir → order ITU yang dicatat di baris PR dan pesanan khususnya."""
    from services import atomic_claim as _saga
    from services import niat as _niat
    from services import special_order_fulfillment as _ful
    from services.makloon_order_service import taut_dokumen_order
    lk = await _niat.ambil_kunci("purchase_requisitions", doc, "pr_realize_to_makloon")
    kunci, line_no = lk[_saga.LOCK], lk[_saga.LOCK]["niat"]["line_no"]
    order = await db.makloon_orders.find_one({"pr_id": lk["id"], "pr_line_no": line_no, "status": {"$ne": "cancelled"},
                                              "created_at": {"$gte": kunci["sejak"]}}, {"_id": 0})
    if not order:
        await _saga.release("purchase_requisitions", lk["id"], kunci["token"])
        return {}
    actor = {"name": kunci["by"]}
    await taut_dokumen_order(order)
    pr = await _load_pr(lk["id"])
    pr.pop(_saga.LOCK, None)
    await _ful.catat_mko_dari_pr(pr, order, actor)
    return await _catat_mko(pr, next(it for it in pr["items"] if int(it.get("line_no") or 0) == line_no), order, actor)


async def nilai_ulang_makloon(pr: Dict[str, Any], line_no: int, actor: Dict[str, Any]) -> Dict[str, Any]:
    """G1-H — samakan nilai PR dengan order makloon yang akan lahir dari satu barisnya, sebelum PR itu disetujui dari halaman
    lain. Tidak ada order yang lahir; yang dikembalikan PR terbaru."""
    ensure_line_shape(pr)
    line = next((it for it in pr["items"] if int(it.get("line_no") or 0) == int(line_no)), None)
    if line and line.get("fulfillment_mode") == "makloon" and float(line["quantity"]) - float(line.get("realized_qty") or 0) > EPS:
        try:
            await _lahirkan_mko(pr, line, {}, actor, periksa_saja=True)
        except PerluPersetujuan:
            pass   # PR-nya sudah bernilai sebenarnya; persetujuannya dilanjutkan pemanggil
    return await _load_pr(pr["id"])


async def _lahirkan_mko(pr: Dict[str, Any], line: Dict[str, Any], payload: Dict[str, Any], actor: Dict[str, Any], *,
                        token: str = "", periksa_saja: bool = False) -> Dict[str, Any]:
    """Satu-satunya jalan dari PR ke order makloon. Nilai ordernya dinilai terhadap persetujuan PR tepat sebelum lahir
    (`pr_nilai_makloon`), apa pun isian yang dikirim. `token` = kunci saga PR yang sedang dipegang."""
    from services import pr_nilai_makloon as pnm
    from services.makloon_order_service import create_makloon_order
    pr_id, line_no = pr["id"], int(line["line_no"])
    body = dict(payload or {})
    if not body.get("steps"):
        body = isian_order(await makloon_prefill(pr_id, line_no))
    entity_id = body.get("entity_id") or pr.get("entity_id") or DEFAULT_ENTITY_ID
    body.update({"pr_id": pr_id, "pr_number": pr["number"], "pr_line_no": line_no})
    # Output akhir rantai WAJIB = produk baris PR (jejak kebutuhan → realisasi tak putus).
    last_out = (body["steps"][-1] or {}).get("output_product_id")
    if last_out and last_out != line.get("product_id"):
        raise SourcingError(
            "Output langkah terakhir harus sama dengan produk yang diminta PR "
            f"(baris {line_no}: {line.get('product_name')}).")

    async def _penilai(rencana: Dict[str, Any]) -> Dict[str, Any]:
        harga = await pnm.harga_bahan_order(rencana)
        nilai = await pnm.nilai_order(rencana, harga)
        hasil = parse_decimal(rencana["steps"][-1].get("expected_output_qty"), 3)
        pesan = await pnm.tinjau(pr, line_no, nilai, await _tercakup(line, hasil), actor, token=token)
        if pesan:
            raise PerluPersetujuan(pesan)
        return {"approval_amount": nilai, "material_est_price": harga}   # nilai yang dicakup persetujuan PR-nya
    if not periksa_saja:
        from services import material_reservation_service as _mres
        await _mres.reserve_for_pr(pr_id, actor.get("name", ""))   # W2-REQ-07 — PR lama tanpa reservasi
    from dependencies import has_permission   # G2-E (O11-3) — izin menyimpang dari rantai artikel milik aktor
    from services import special_order_fulfillment as _ful
    return await create_makloon_order(body, entity_id=entity_id,
                                      actor_name=actor.get("name", "Admin"),
                                      pesanan_khusus=await _ful.tautan_dari_pr(pr, line["line_no"]), penilai=_penilai, periksa_saja=periksa_saja,
                                      can_deviate=await has_permission(actor or {}, "makloon_order", "deviate_route"))


async def _tercakup(line: Dict[str, Any], expected: float) -> float:
    """Jumlah baris PR (satuan baris) yang ditutup order makloon berestimasi hasil `expected` (satuan dasar)."""
    remaining = round(float(line["quantity"]) - float(line.get("realized_qty") or 0), 3)
    # G1-H (X1-03) — estimasi hasil order = satuan dasar barang, sisa baris = satuan dokumen: dibandingkan di satuan dasar,
    # dicatat di satuan dokumen. Dulu 100 yard dianggap melunasi 100 meter.
    prod = await db.products.find_one({"id": line.get("product_id") or ""}, {"_id": 0}) or {}
    sisa_dasar = await _sisa_dasar(line, prod, remaining)
    if sisa_dasar == remaining:
        return min(remaining, expected) if expected > 0 else remaining
    # selisih ≤ 0,01 = pembulatan konversi satuan
    return remaining if expected <= 0 or expected >= sisa_dasar - 0.01 else round(expected * remaining / sisa_dasar, 3)


async def _catat_mko(pr: Dict[str, Any], line: Dict[str, Any], order: Dict[str, Any],
                     actor: Dict[str, Any]) -> Dict[str, Any]:
    """Pindahkan cadangan bahan ke order makloon yang baru lahir, lalu catat realisasinya di baris PR."""
    from services import material_reservation_service as _mres
    line_no = int(line["line_no"])
    await _mres.transfer_to_mko(pr["id"], line_no, order)
    await _mres.reserve_for_mko(order, actor.get("name", ""))   # P05 — PR tanpa resep: kunci saat MKO lahir
    expected = parse_decimal((order.get("forecast") or {}).get("expected_finished_qty"), 3)
    covered = await _tercakup(line, expected)
    _record(line, kind="makloon_order", ref_id=order["id"], ref_number=order.get("mko_number", ""),
            qty=covered, actor=actor.get("name", "Admin"),
            **({"est_value": order["approval_amount"]} if order.get("approval_amount") is not None else {}))
    pr.setdefault("timeline", []).append(timeline_entry(
        "realized_makloon", f"Baris {line_no} direalisasi ke {order.get('mko_number')}",
        actor.get("name", "Admin"),
        f"estimasi {expected:g} {order.get('final_output_unit') or ''}"))
    updated = await _save_realization(pr, extra={"converted_by": actor.get("name", "Admin")})
    updated = await sesudah_kunci_lepas(updated["id"], actor.get("name", "Admin"))
    return {"pr": updated, "makloon_order": order,
            "covered_qty": covered, "expected_output_qty": expected}


# ═══════════════════════════════════════════════════════════════════════════
# 4. RINGKASAN UNTUK UI
# ═══════════════════════════════════════════════════════════════════════════
async def sourcing_view(pr_id: str) -> Dict[str, Any]:
    """Ringkasan realisasi + aksi yang tersedia per baris (dipakai panel detail PR)."""
    pr = await _load_pr(pr_id)
    lines = []
    for it in pr["items"]:
        remaining = round(float(it.get("quantity") or 0) - float(it.get("realized_qty") or 0), 3)
        lines.append({
            "line_no": it.get("line_no"), "product_id": it.get("product_id"),
            "sku": it.get("sku"), "product_name": it.get("product_name"),
            "quantity": float(it.get("quantity") or 0), "unit": it.get("unit"),
            "fulfillment_mode": it.get("fulfillment_mode") or "purchase",
            "realized_qty": float(it.get("realized_qty") or 0),
            "remaining_qty": max(remaining, 0.0),
            "realizations": it.get("realizations") or [],
            "can_realize": remaining > EPS and pr.get("status") in ("approved", "converted"),
        })
    return {"pr_id": pr_id, "number": pr.get("number"), "status": pr.get("status"),
            "summary": compute_realization(pr), "lines": lines}
