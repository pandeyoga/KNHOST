"""FASE E — SERVICE `supplier_items` (Barang Supplier / katalog versi supplier).

Masalah nyata: supplier menyebut barang dengan **kode & nama sendiri** (mis. `TX-COT-30S`
"Cotton Combed 30s Cone 1,89kg") sementara KN memakai SKU sendiri (`BNG-KTN-001`
"Benang Katun Cone (per Kg)"). Tanpa peta ini, tim purchasing menerjemahkan manual saat
membuat PO & saat menerima barang → salah barang, salah satuan, salah harga.

Fitur:
  * CRUD + pencarian **by SKU supplier** (`lookup`).
  * **Impor massal** CSV/XLSX (pratinjau → commit), **idempotent** upsert by
    (supplier_id, supplier_sku) — jalan 2× ⇒ `created=0`.
  * Konversi satuan supplier → base_unit produk (`conv_factor`) untuk qty PO.
  * `resolve_for_product` → dipakai PR→PO agar PO membawa nama/SKU supplier + grade.

Kunci logis: **(supplier_id, supplier_sku)** unik. `usage_count` naik saat dipakai PO
sehingga penghapusan yang merusak jejak audit ditolak (409 di router).
"""
from __future__ import annotations

import csv
import io
import re
from typing import Any, Dict, List, Optional, Tuple

from core_utils import new_id, now_iso, parse_decimal, safe_doc
from db import db
from pagination import urut_pasti
from services import simpan_usang

try:  # opsional — impor XLSX
    import openpyxl
    XLSX_AVAILABLE = True
except ImportError:  # pragma: no cover
    XLSX_AVAILABLE = False

COLL = "supplier_items"
STATUSES = ("active", "inactive")

# Kolom impor yang dikenali (alias ramah pengguna → nama kanonik).
COLUMN_ALIASES: Dict[str, str] = {
    "supplier_sku": "supplier_sku", "kode_supplier": "supplier_sku",
    "sku_supplier": "supplier_sku", "supplier_code": "supplier_sku",
    "supplier_item_name": "supplier_item_name", "nama_supplier": "supplier_item_name",
    "nama_barang_supplier": "supplier_item_name", "supplier_name_item": "supplier_item_name",
    "supplier_color": "supplier_color", "warna_supplier": "supplier_color", "warna_versi_supplier": "supplier_color",
    "supplier_color_code": "supplier_color_code", "kode_warna_supplier": "supplier_color_code",
    "internal_color_code": "internal_color_code", "kode_warna_internal": "internal_color_code", "kode_warna_kn": "internal_color_code",
    "sku": "sku", "sku_kn": "sku", "kode_kn": "sku",
    "product_id": "product_id",
    "supplier_uom": "supplier_uom", "satuan_supplier": "supplier_uom", "uom": "supplier_uom",
    "conv_factor": "conv_factor", "faktor": "conv_factor", "faktor_konversi": "conv_factor",
    "last_price": "last_price", "harga": "last_price", "harga_terakhir": "last_price",
    "currency": "currency", "mata_uang": "currency",
    "moq": "moq", "min_order": "moq",
    "lead_time_days": "lead_time_days", "lead_time": "lead_time_days",
    "expected_grade": "expected_grade", "grade": "expected_grade",
    "barcode": "barcode",
    "notes": "notes", "catatan": "notes",
}

CSV_TEMPLATE_HEADERS = ["supplier_sku", "supplier_item_name", "supplier_color", "supplier_color_code",
                        "internal_color_code", "sku", "supplier_uom",
                        "conv_factor", "last_price", "currency", "moq",
                        "lead_time_days", "expected_grade", "barcode", "notes"]


class SupplierItemError(Exception):
    """Pelanggaran aturan barang supplier (dipetakan ke HTTP 400/409 di router)."""


async def color_review(supplier_id: str, supplier_color_code: str, internal_color_code: str,
                       prod: Dict[str, Any], exclude_id: str = "") -> List[str]:
    """IMP-13 — alasan pemetaan warna perlu ditinjau (kosong = jelas). Tidak pernah membuat SKU baru."""
    reasons: List[str] = []
    if internal_color_code and not (await db.color_library.find_one({"code": internal_color_code}, {"_id": 0, "id": 1})
                                    or await db.products.find_one({"color_code": internal_color_code}, {"_id": 0, "id": 1})):
        reasons.append(f"Kode warna internal '{internal_color_code}' tidak ada di Pustaka Warna maupun master SKU.")
    pcode = str(prod.get("color_code") or "").strip()
    if internal_color_code and pcode and pcode != internal_color_code:
        reasons.append(f"SKU {prod.get('sku')} berwarna '{pcode}', bukan '{internal_color_code}'.")
    if supplier_color_code:
        flt: Dict[str, Any] = {"supplier_id": supplier_id, "supplier_color_code": supplier_color_code,
                               "internal_color_code": {"$nin": ["", None, internal_color_code]}}
        if exclude_id:
            flt["id"] = {"$ne": exclude_id}
        other = await db[COLL].find_one(flt, {"_id": 0, "internal_color_code": 1})
        if other:
            reasons.append(f"Warna supplier '{supplier_color_code}' sudah dipetakan ke warna internal "
                           f"'{other['internal_color_code']}' pada barang lain supplier ini.")
    if supplier_color_code and not internal_color_code and not pcode:
        reasons.append("Warna supplier belum punya pasangan warna internal.")
    return reasons


def _review_fields(reasons: List[str]) -> Dict[str, Any]:
    return {"review_status": "needs_review" if reasons else "ok", "review_reasons": reasons}


# ═══════════════════════════════════════════════════════════════════════════
# 1. HELPER
# ═══════════════════════════════════════════════════════════════════════════
async def attach_supplier_codes(products: List[Dict[str, Any]]) -> None:
    """MD-08 — tempel `supplier_codes[]` (kode/nama versi supplier) ke tiap produk (in-place)."""
    ids = [p.get("id") for p in products if p.get("id")]
    if not ids:
        return
    codes: Dict[str, List[Dict[str, str]]] = {}
    async for si in db[COLL].find(
            {"product_id": {"$in": ids}, "status": {"$ne": "inactive"}},
            {"_id": 0, "product_id": 1, "supplier_id": 1, "supplier_sku": 1, "supplier_item_name": 1,
             "supplier_name": 1, "supplier_color": 1, "supplier_color_code": 1}):
        codes.setdefault(si["product_id"], []).append({
            "supplier_id": si.get("supplier_id", ""),
            "supplier_sku": si.get("supplier_sku", ""), "supplier_item_name": si.get("supplier_item_name", ""),
            "supplier_name": si.get("supplier_name", ""), "supplier_color": si.get("supplier_color", ""),
            "supplier_color_code": si.get("supplier_color_code", "")})
    for p in products:
        p["supplier_codes"] = codes.get(p.get("id"), [])
        p["supplier_alias"] = supplier_alias(p)


async def attach_line_aliases(items: List[Dict[str, Any]], supplier_id: str = "") -> None:
    """Baris dokumen (PR/PO/GRN): isi `supplier_item_name` + `supplier_color` (versi supplier) bila belum ada."""
    pids = list({it.get("product_id") for it in items if it.get("product_id")})
    if not pids:
        return
    prods = {p["id"]: p for p in await db.products.find({"id": {"$in": pids}}, {"_id": 0, "id": 1, "source_name": 1,
             "source_color": 1, "supplier_colors": 1, "color_name": 1, "color": 1, "color_code": 1, "name": 1,
             "template_name": 1}).to_list(len(pids))}
    await attach_supplier_codes(list(prods.values()))
    for it in items:
        p = prods.get(it.get("product_id"))
        if not p:
            continue
        mine = next((c for c in p["supplier_codes"] if supplier_id and c.get("supplier_id") == supplier_id), None)
        alias = {"name": mine.get("supplier_item_name", ""), "color": mine.get("supplier_color", ""),
                 "supplier_name": mine.get("supplier_name", "")} if mine else p["supplier_alias"]
        it.setdefault("kn_color", p.get("color_name") or p.get("color") or "")
        if not it.get("supplier_item_name"):
            it["supplier_item_name"] = alias.get("name", "")
        if not it.get("supplier_color"):
            it["supplier_color"] = alias.get("color", "")


def supplier_alias(p: Dict[str, Any]) -> Dict[str, str]:
    """Nama & warna VERSI SUPPLIER (dualisme KN ↔ supplier): Barang Supplier dulu, cadangan kolom asal Excel/master.

    Audit dual name (22 Okt) — kolom asal yang isinya SAMA dengan nama/warna KN (mis. "ALICE KNIT (94139 - 45)" untuk
    SKU "ALICE KNIT (94139 - 45) 10 A") bukan versi supplier; dulu tampil sebagai baris "SUP" sehingga dual name
    terlihat seperti nama KN dua kali. Kini dikosongkan → layar menulis "nama versi supplier belum diisi"."""
    first = next((c for c in p.get("supplier_codes") or [] if c.get("supplier_item_name") or c.get("supplier_color")), {})
    sc = next(iter(p.get("supplier_colors") or []), {}) or {}
    kn_name = " ".join(str(p.get(k) or "") for k in ("name", "template_name")).strip().lower()
    kn_colors = {str(p.get(k) or "").strip().lower() for k in ("color", "color_code", "color_name")} - {""}
    src_name = str(p.get("source_name") or "").strip()
    src_color = str(p.get("source_color") or "").strip()
    if src_name and src_name.lower() in kn_name:
        src_name = ""
    if src_color and src_color.lower() in kn_colors:
        src_color = ""
    return {"name": first.get("supplier_item_name") or src_name,
            "color": first.get("supplier_color") or sc.get("supplier_color_name") or sc.get("supplier_color_code")
            or src_color,
            "supplier_name": first.get("supplier_name") or sc.get("supplier_name") or ""}



async def _supplier_snapshot(supplier_id: str) -> Dict[str, str]:
    sup = await db.suppliers.find_one({"id": supplier_id}, {"_id": 0, "name": 1, "vendor_kind": 1})
    if not sup:
        raise SupplierItemError(f"Supplier {supplier_id} tidak ditemukan.")
    from services import vendor_kind as _vk   # G4-C (VB-1) — barang pemasok hanya untuk pemasok produk
    _vk.tolak_bukan_produk(sup, "barang pemasok")   # G4-C R1 — 409 seragam
    return {"name": sup.get("name", "")}


async def _resolve_product(product_id: str = "", sku: str = "") -> Dict[str, Any]:
    prod = None
    if product_id:
        prod = await db.products.find_one({"id": product_id}, {"_id": 0})
        if not prod:
            raise SupplierItemError(f"Produk {product_id} tidak ditemukan.")
    elif sku:
        prod = await db.products.find_one({"sku": sku.strip()}, {"_id": 0})
        if not prod:   # KODE (spec §5.7) — impor berbasis SKU mengenali kode lama (sesudah ganti kode), cocok persis
            from services.kode_produk_service import kueri_kode_lama
            prod = await db.products.find_one(kueri_kode_lama(sku), {"_id": 0})
        if not prod:
            raise SupplierItemError(f"SKU KN '{sku}' tidak ada di master produk.")
    else:
        raise SupplierItemError("Produk KN wajib: isi `product_id` atau `sku`.")
    return prod


def _norm_row(raw: Dict[str, Any]) -> Dict[str, str]:
    """Normalisasi header impor (case-insensitive + alias Indonesia)."""
    out: Dict[str, str] = {}
    for key, val in (raw or {}).items():
        canon = COLUMN_ALIASES.get(str(key or "").strip().lower().replace(" ", "_"))
        if canon and canon not in out:
            out[canon] = "" if val is None else str(val).strip()
    return out


# ═══════════════════════════════════════════════════════════════════════════
# 2. CRUD
# ═══════════════════════════════════════════════════════════════════════════
def _clean_label_pattern(raw: Any) -> Optional[Dict[str, Any]]:
    """FASE SL — pola label per Barang Supplier; None/{} = ikut pola supplier."""
    if not isinstance(raw, dict) or not raw:
        return None
    from services import label_decoder_service as ldec
    return ldec.normalize_pattern(raw)


async def label_pattern_candidates(*, supplier_id: str, product_id: str,
                                   entity_id: str = "") -> List[Dict[str, Any]]:
    """Barang Supplier aktif (supplier × produk) yang punya pola label sendiri — dicoba lebih dulu saat scan."""
    if not (supplier_id and product_id):
        return []
    flt: Dict[str, Any] = {"supplier_id": supplier_id, "product_id": product_id, "status": "active",
                           "label_pattern": {"$type": "object"}}
    if entity_id:
        flt["entity_id"] = {"$in": [entity_id, "", None]}
    rows = await db[COLL].find(flt, {"_id": 0}).sort("updated_at", -1).to_list(20)
    return [safe_doc(r) for r in rows]



def _mata_uang(nilai: Any) -> str:
    from services.supplier_service import periksa_mata_uang
    try:
        return periksa_mata_uang(nilai)
    except ValueError as exc:
        raise SupplierItemError(str(exc)) from exc


async def _isi_per_satuan(prod: Dict[str, Any], satuan: str) -> float:
    """PP-07 — isi per satuan pemasok yang tidak diketik: menurut aturan satuan. Tanpa aturan = 1, dan layarnya menandai "periksa"
    (`tandai_konversi`)."""
    from services import uom_rules_service as uomr
    dasar = prod.get("base_unit") or "meter"
    try:
        return parse_decimal((await uomr.convert_with_trail(prod, 1, satuan or dasar, dasar))["factor"], 6)
    except uomr.UomRuleError:
        return parse_decimal(1, 6)


async def create_item(payload: Dict[str, Any], *, entity_id: str,
                      actor: str = "") -> Dict[str, Any]:
    doc = await susun_item(payload, entity_id=entity_id, actor=actor)
    await db[COLL].insert_one(dict(doc))
    return safe_doc(doc)


async def susun_item(payload: Dict[str, Any], *, entity_id: str, actor: str = "", tanpa_kode: bool = False) -> Dict[str, Any]:
    """Isi Barang Pemasok yang lengkap (PT, satuan, isi per satuan), belum disimpan. Dipakai form, surat jalan, keputusan sample, dan
    impor data klien; dulu impor menulis sendiri tanpa ketiganya, jadi barangnya dipakai PO tetapi tidak tampil di layar."""
    supplier_id = (payload.get("supplier_id") or "").strip()
    supplier_sku = (payload.get("supplier_sku") or "").strip()
    if not supplier_id:
        raise SupplierItemError("Supplier wajib dipilih.")
    if not supplier_sku and not tanpa_kode:   # impor data klien boleh hanya memetakan warnanya
        raise SupplierItemError("Kode barang supplier (supplier_sku) wajib diisi.")
    status = (payload.get("status") or "active").strip().lower()
    if status not in STATUSES:
        raise SupplierItemError(f"Status harus salah satu: {', '.join(STATUSES)}.")
    if supplier_sku and await db[COLL].find_one({"supplier_id": supplier_id, "supplier_sku": supplier_sku}, {"_id": 0, "id": 1}):
        raise SupplierItemError(
            f"Kode supplier '{supplier_sku}' sudah terdaftar untuk supplier ini "
            "(kunci unik supplier + kode). Gunakan ubah/impor untuk memperbarui.")
    snap = await _supplier_snapshot(supplier_id)
    prod = await _resolve_product(payload.get("product_id") or "", payload.get("sku") or "")
    satuan = (payload.get("supplier_uom") or "").strip() or prod.get("base_unit", "")
    conv = parse_decimal(payload["conv_factor"], 6) if payload.get("conv_factor") not in (None, "") else await _isi_per_satuan(prod, satuan)
    if conv <= 0:
        raise SupplierItemError("Faktor konversi harus lebih besar dari 0.")
    doc: Dict[str, Any] = {
        "id": new_id("sit"),
        "entity_id": entity_id or "",
        "supplier_id": supplier_id, "supplier_name": snap["name"],
        "product_id": prod["id"], "sku": prod.get("sku", ""),
        "product_name": prod.get("name", ""),
        "base_unit": prod.get("base_unit", ""),
        "supplier_sku": supplier_sku,
        "supplier_item_name": (payload.get("supplier_item_name") or "").strip() or prod.get("source_name") or prod.get("name", ""),
        "supplier_color": (payload.get("supplier_color") or "").strip() or prod.get("source_color") or "",
        "supplier_color_code": (payload.get("supplier_color_code") or "").strip(),
        "internal_color_code": (payload.get("internal_color_code") or "").strip() or str(prod.get("color_code") or ""),
        "supplier_uom": satuan,
        "conv_factor": conv,
        "last_price": parse_decimal(payload.get("last_price"), 2),
        "currency": _mata_uang(payload.get("currency")),
        "moq": parse_decimal(payload.get("moq")),
        "lead_time_days": int(payload.get("lead_time_days") or 0),
        "expected_grade": (payload.get("expected_grade") or "").strip(),
        "barcode": (payload.get("barcode") or "").strip(),
        "notes": payload.get("notes") or "",
        "status": status,
        "label_pattern": _clean_label_pattern(payload.get("label_pattern")),
        "usage_count": 0,
        "created_at": now_iso(), "created_by": actor,
        "updated_at": now_iso(), "updated_by": actor,
    }
    doc.update(_review_fields(await color_review(supplier_id, doc["supplier_color_code"],
                                                 doc["internal_color_code"], prod)))
    return doc


async def termasuk_tanpa_pt(saring: Dict[str, Any]) -> Dict[str, Any]:
    """Saringan daftar menurut PT, ditambah barang lama yang lahir tanpa PT: miliknya PT pemasoknya. Dulu tidak tampil di PT mana pun,
    padahal kodenya tetap dipakai PO dan label."""
    if "entity_id" not in saring:
        return saring
    pt = saring["entity_id"]
    pemasok = await db.suppliers.distinct("id", {"entity_id": pt})
    lain = {k: v for k, v in saring.items() if k != "entity_id"}
    return {**lain, "$or": [{"entity_id": pt}, {"entity_id": {"$in": ["", None]}, "supplier_id": {"$in": pemasok}}]}


async def get_item(sid: str) -> Optional[Dict[str, Any]]:
    return safe_doc(await db[COLL].find_one({"id": sid}, {"_id": 0}))


async def patch_item(sid: str, payload: Dict[str, Any], actor: str = "", dilihat: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    cur = await db[COLL].find_one({"id": sid}, {"_id": 0})
    if not cur:
        raise SupplierItemError("Barang supplier tidak ditemukan.")
    payload = await simpan_usang.periksa(cur, payload, dilihat, uang=("last_price",))   # P1-C
    upd: Dict[str, Any] = {}
    if payload.get("supplier_sku") not in (None, ""):
        new_sku = str(payload["supplier_sku"]).strip()
        if new_sku != cur["supplier_sku"]:
            dup = await db[COLL].find_one(
                {"supplier_id": cur["supplier_id"], "supplier_sku": new_sku, "id": {"$ne": sid}},
                {"_id": 0, "id": 1})
            if dup:
                raise SupplierItemError(f"Kode supplier '{new_sku}' sudah dipakai supplier ini.")
        upd["supplier_sku"] = new_sku
    if payload.get("product_id") not in (None, "") or payload.get("sku") not in (None, ""):
        prod = await _resolve_product(payload.get("product_id") or "", payload.get("sku") or "")
        upd.update({"product_id": prod["id"], "sku": prod.get("sku", ""),
                    "product_name": prod.get("name", ""), "base_unit": prod.get("base_unit", "")})
    if payload.get("conv_factor") not in (None, ""):
        conv = parse_decimal(payload["conv_factor"], 6)
        if conv <= 0:
            raise SupplierItemError("Faktor konversi harus lebih besar dari 0.")
        upd["conv_factor"] = conv
    if payload.get("status") not in (None, ""):
        st = str(payload["status"]).strip().lower()
        if st not in STATUSES:
            raise SupplierItemError(f"Status harus salah satu: {', '.join(STATUSES)}.")
        upd["status"] = st
    for key, cast in (("supplier_item_name", str), ("supplier_color", str), ("supplier_uom", str), ("currency", str),
                      ("supplier_color_code", str), ("internal_color_code", str),
                      ("expected_grade", str), ("barcode", str), ("notes", str)):
        if payload.get(key) is not None:
            upd[key] = cast(payload[key]).strip() if cast is str else payload[key]
    for key in ("last_price", "moq"):
        if payload.get(key) is not None:
            upd[key] = parse_decimal(payload[key], 2)
    if "last_price" in upd and upd["last_price"] != cur.get("last_price"):
        upd.update(LEPAS_PAKET)
    if "currency" in upd:
        upd["currency"] = _mata_uang(upd["currency"])
    if payload.get("lead_time_days") is not None:
        upd["lead_time_days"] = int(payload["lead_time_days"] or 0)
    if "label_pattern" in payload and payload["label_pattern"] is not None:
        upd["label_pattern"] = _clean_label_pattern(payload["label_pattern"])  # {} → None = ikut supplier
    if not upd:
        return safe_doc(cur)
    if any(k in upd for k in ("supplier_color_code", "internal_color_code", "product_id")):
        merged = {**cur, **upd}
        prod = await db.products.find_one({"id": merged["product_id"]}, {"_id": 0}) or {}
        upd.update(_review_fields(await color_review(cur["supplier_id"], merged.get("supplier_color_code", ""),
                                                     merged.get("internal_color_code", ""), prod, exclude_id=sid)))
    upd.update({"updated_at": now_iso(), "updated_by": actor})
    return safe_doc(await simpan_usang.tulis_isian(COLL, cur, upd))


async def delete_item(sid: str) -> Dict[str, Any]:
    cur = await db[COLL].find_one({"id": sid}, {"_id": 0})
    if not cur:
        raise SupplierItemError("Barang supplier tidak ditemukan.")
    pakai = max(await dipakai_po(cur), int(cur.get("usage_count") or 0))
    if pakai > 0:
        raise SupplierItemError(
            f"Barang supplier '{cur.get('supplier_sku')}' sudah dipakai "
            f"{pakai}× pada PO — tidak bisa dihapus. Ubah status ke 'inactive'.")
    await db[COLL].delete_one({"id": sid})
    return {"deleted": True, "id": sid}


def _rx(term: str) -> Dict[str, Any]:
    import re as _re
    return {"$regex": _re.escape(term), "$options": "i"}


async def list_items(query: Dict[str, Any], *, q: str = "", limit: int = 200,
                     skip: int = 0, sort: str = "-created_at") -> List[Dict[str, Any]]:
    flt = dict(query or {})
    if q:
        from services.cari_dokumen import saring_cari
        flt = await saring_cari(COLL, flt, q, ("supplier_sku", "supplier_item_name", "sku", "product_name", "barcode"))
    field = sort.lstrip("-") or "created_at"
    direction = -1 if sort.startswith("-") else 1
    rows = await db[COLL].find(flt, {"_id": 0}).sort(urut_pasti(field, direction)).skip(skip).limit(limit).to_list(limit)
    return [safe_doc(r) for r in rows]


def teks_cari(r: Dict[str, Any]) -> List[Any]:
    """Isian yang dicari kotak cari layar Barang Pemasok."""
    return [r.get(k) for k in ("supplier_sku", "supplier_item_name", "sku", "product_name", "barcode", "supplier_name",
                               "supplier_color_code", "internal_color_code")]


def status_tampil(r: Dict[str, Any]) -> List[str]:
    perlu = r.get("review_status") == "needs_review" or bool(r.get("konversi_catatan"))
    return [r.get("status") or "active"] + (["perlu"] if perlu else [])


async def tandai_konversi(rows: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """`konversi_catatan` = alasan konversi satuan patut diperiksa ("" = wajar). Hanya tanda; angkanya tidak diubah.

    Janggal: satuan sama tetapi isinya bukan 1 · satuan sejenis (panjang/berat) tetapi isinya beda >1% dari master satuan ·
    satuan beda jenis (mis. yard dan kg) tetapi isinya 1 banding 1 (nilai bawaan saat konversi belum diisi)."""
    from services import uom_service as us
    vocab = await us.load_vocab(active_only=False)
    angka = lambda x: f"{round(x, 4):g}".replace(".", ",")
    for r in rows:
        dari, ke = str(r.get("supplier_uom") or "").strip().lower(), str(r.get("base_unit") or "").strip().lower()
        a, b = vocab.get(dari) or {}, vocab.get(ke) or {}
        isi, catatan = float(r.get("conv_factor") or 0), ""
        fa, fb = float(a.get("factor_to_base") or 0), float(b.get("factor_to_base") or 0)
        sejenis = a.get("base_type") in ("length", "weight") and a.get("base_type") == b.get("base_type") and fa and fb
        if not dari or not ke:
            catatan = "Satuannya belum lengkap."
        elif dari == ke or (a and a.get("id") == b.get("id")):
            catatan = "" if abs(isi - 1) < 1e-6 else f"Satuannya sama-sama {ke}, jadi isinya seharusnya 1."
        elif sejenis:
            wajar = fa / fb
            catatan = "" if abs(isi - wajar) <= wajar * 0.01 else f"1 {dari} seharusnya {angka(wajar)} {ke}."
        elif abs(isi - 1) < 1e-6:
            catatan = f"1 {dari} ditulis sama dengan 1 {ke}. Isi berapa {ke} dalam 1 {dari}."
        r["konversi_catatan"] = catatan
    return rows


async def count_items(query: Dict[str, Any]) -> int:
    return await db[COLL].count_documents(dict(query or {}))


async def stats(query: Dict[str, Any]) -> Dict[str, Any]:
    rows = await db[COLL].find(dict(query or {}), {"_id": 0}).to_list(20000)
    suppliers = {r.get("supplier_id") for r in rows if r.get("supplier_id")}
    return {
        "total": len(rows),
        "active": sum(1 for r in rows if r.get("status") == "active"),
        "inactive": sum(1 for r in rows if r.get("status") != "active"),
        "suppliers": len(suppliers),
        "mapped_products": len({r.get("product_id") for r in rows if r.get("product_id")}),
        "needs_review": sum(1 for r in rows if r.get("review_status") == "needs_review"),
    }


async def resolve_review(sid: str, actor: str = "", note: str = "") -> Dict[str, Any]:
    cur = await db[COLL].find_one({"id": sid}, {"_id": 0})
    if not cur:
        raise SupplierItemError("Barang supplier tidak ditemukan.")
    await db[COLL].update_one({"id": sid}, {"$set": {
        "review_status": "ok", "review_resolved": {"by": actor, "at": now_iso(), "note": note,
                                                  "reasons": cur.get("review_reasons") or []},
        "review_reasons": [], "updated_at": now_iso(), "updated_by": actor}})
    return safe_doc(await db[COLL].find_one({"id": sid}, {"_id": 0}))


# ═══════════════════════════════════════════════════════════════════════════
# 3. PENCARIAN / RESOLVER
# ═══════════════════════════════════════════════════════════════════════════
async def lookup(*, supplier_sku: str, supplier_id: str = "",
                 entity_id: str = "") -> Optional[Dict[str, Any]]:
    """Cari barang KN dari **kode supplier** (kasus nyata: operator hanya pegang kode supplier)."""
    if not (supplier_sku or "").strip():
        raise SupplierItemError("Kode supplier (supplier_sku) wajib diisi untuk pencarian.")
    flt: Dict[str, Any] = {"supplier_sku": (supplier_sku or "").strip(), "status": "active"}
    if supplier_id:
        flt["supplier_id"] = supplier_id
    if entity_id:
        flt["entity_id"] = {"$in": [entity_id, "", None]}
    row = await db[COLL].find_one(flt, {"_id": 0})
    if not row:  # fallback: case-insensitive
        flt["supplier_sku"] = _rx((supplier_sku or "").strip())
        row = await db[COLL].find_one(flt, {"_id": 0})
    return safe_doc(row)


async def resolve_for_product(*, supplier_id: str, product_id: str,
                              entity_id: str = "") -> Optional[Dict[str, Any]]:
    """Barang supplier aktif untuk (supplier × produk) — dipakai saat PR→PO."""
    if not (supplier_id and product_id):
        return None
    flt: Dict[str, Any] = {"supplier_id": supplier_id, "product_id": product_id,
                           "status": "active"}
    if entity_id:
        flt["entity_id"] = {"$in": [entity_id, "", None]}
    rows = await db[COLL].find(flt, {"_id": 0}).sort("updated_at", -1).to_list(20)
    return safe_doc(rows[0]) if rows else None


async def segarkan_harga_terakhir(supplier_id: str, product_ids: Any) -> None:
    """PP-07 — `last_price`, `usage_count`, dan `last_used_at` Barang Pemasok = salinan dari PO yang sah, dibaca ulang tiap PO-nya lahir,
    disetujui, diubah, atau batal. Harganya dalam SATUAN PEMASOK (dulu harga per satuan permintaan ditulis apa adanya ke kolom ini).
    Barang yang belum pernah di-PO tidak disentuh: catatan lamanya masih dipakai (`harga_beli`)."""
    rows = await db[COLL].find({"supplier_id": supplier_id, "product_id": {"$in": [p for p in product_ids if p]}}, {"_id": 0}).to_list(None)
    for r in rows:
        await db[COLL].update_one({"id": r["id"]}, {"$set": await isi_dari_po(r)})


#: Harga yang diketik atau diimpor bukan lagi salinan PO: tidak membawa asal, diskon, dan dasar PPN PO itu.
LEPAS_PAKET = {"last_price_discount_percent": 0.0, "last_price_includes_ppn": None, "last_price_po_id": "", "last_price_po": ""}


async def isi_dari_po(r: Dict[str, Any]) -> Dict[str, Any]:
    """Kolom Barang Pemasok yang disalin dari PO yang sah, dihitung tanpa menulis (dipakai juga `scripts/backfill_harga_terakhir_pemasok.py`)."""
    from services.harga_beli import harga_terakhir, ke_satuan
    from services.uom_rules_service import UomRuleError
    prod = await db.products.find_one({"id": r["product_id"]}, {"_id": 0})
    akhir = await harga_terakhir(prod, r["supplier_id"], r.get("entity_id") or "") if prod else None
    upd: Dict[str, Any] = {"usage_count": await dipakai_po(r)}
    if akhir and not akhir["ragu"]:
        satuan = r.get("supplier_uom") or prod.get("base_unit") or ""
        upd.update({"last_used_at": akhir["tanggal"], "last_price_po_id": akhir["po_id"], "last_price_po": akhir["rujukan"], "last_price_at": akhir["tanggal"],
                    "last_price_discount_percent": akhir["diskon"], "last_price_includes_ppn": akhir["termasuk_ppn"]})   # satu paket dengan harganya
        try:
            upd["last_price"] = await ke_satuan(prod, akhir["harga"], akhir["per"], satuan, barang_pemasok=r)
        except UomRuleError:   # tidak bisa dihitung ke satuan pemasok: harga lamanya bukan harga PO ini, jadi dikosongkan
            upd["last_price"] = 0.0
    elif r.get("last_price_po_id"):   # PO yang mengisinya batal dan tidak ada PO lain: tidak ada harga terakhir lagi
        upd.update({"last_price": 0.0, "last_price_at": "", **LEPAS_PAKET})
    return upd


async def dipakai_po(item: Dict[str, Any]) -> int:
    """Berapa PO yang masih berlaku memakai barang pemasok ini, dari pintu mana pun lahirnya."""
    return await db.purchase_orders.count_documents({
        "status": {"$nin": ["cancelled", "rejected"]}, "supplier_id": item.get("supplier_id"),
        "$or": [{"items.supplier_item_id": item["id"]}, {"items": {"$elemMatch": {"product_id": item.get("product_id"), "supplier_item_id": {"$in": ["", None]}}}}]})


# ═══════════════════════════════════════════════════════════════════════════
# 4. IMPOR MASSAL (E-01/E-02) — pratinjau & commit idempotent
# ═══════════════════════════════════════════════════════════════════════════
def csv_template() -> str:
    """Template CSV siap unduh (header + 1 baris contoh)."""
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(CSV_TEMPLATE_HEADERS)
    contoh = {"supplier_sku": "TX-COT-30S", "supplier_item_name": "Cotton Combed 30s Cone", "sku": "BNG-KTN-001",
              "supplier_uom": "cone", "conv_factor": "1.89", "last_price": "68000", "currency": "IDR", "moq": "10",
              "lead_time_days": "7", "expected_grade": "A", "notes": "harga per cone 1,89 kg"}
    writer.writerow([contoh.get(k, "") for k in CSV_TEMPLATE_HEADERS])
    return buf.getvalue()


def parse_file(content: bytes, filename: str = "") -> List[Dict[str, Any]]:
    """Parse CSV atau XLSX → list dict mentah (header apa adanya)."""
    name = (filename or "").lower()
    if name.endswith((".xlsx", ".xlsm")):
        if not XLSX_AVAILABLE:
            raise SupplierItemError("Impor XLSX belum tersedia di server — pakai CSV.")
        try:
            wb = openpyxl.load_workbook(io.BytesIO(content), read_only=True, data_only=True)
        except Exception as exc:  # noqa: BLE001
            raise SupplierItemError("Berkas XLSX tidak valid atau rusak.") from exc
        ws = wb.active
        rows = list(ws.iter_rows(values_only=True))
        if not rows:
            return []
        headers = [str(h or "").strip() for h in rows[0]]
        out: List[Dict[str, Any]] = []
        for row in rows[1:]:
            if any(c is not None and str(c).strip() != "" for c in row):
                out.append({headers[i]: row[i] for i in range(min(len(headers), len(row)))})
        return out
    return parse_csv_text(content.decode("utf-8-sig", errors="replace"))


def parse_csv_text(text: str) -> List[Dict[str, Any]]:
    body = (text or "").strip()
    if not body:
        return []
    # Deteksi pemisah (Excel Indonesia sering memakai ';').
    first = body.splitlines()[0]
    delim = ";" if first.count(";") > first.count(",") else ","
    return list(csv.DictReader(io.StringIO(body), delimiter=delim))


LABEL_IMPOR = {"product_id": "Barang", "supplier_item_name": "Nama di pemasok", "supplier_color": "Warna di pemasok",
               "supplier_color_code": "Kode warna pemasok", "internal_color_code": "Kode warna internal",
               "supplier_uom": "Satuan pemasok", "conv_factor": "Faktor konversi", "last_price": "Harga terakhir",
               "currency": "Mata uang", "moq": "Pesanan minimum", "lead_time_days": "Lama kirim (hari)",
               "expected_grade": "Grade", "barcode": "Barcode", "notes": "Catatan"}
_IMPOR_TEKS = ("supplier_item_name", "supplier_color", "supplier_color_code", "internal_color_code", "supplier_uom",
               "currency", "expected_grade", "barcode", "notes")
_IMPOR_WARNA = {"product_id", "supplier_color_code", "internal_color_code"}   # penentu "perlu ditinjau"


def _angka_impor(row: Dict[str, str], currency: str) -> Dict[str, Any]:
    """Kolom angka yang berisi. `ValueError` berkalimat bila tidak sah."""
    from services import impor_master as impor
    from services.csv_money import RupiahMeragukan
    out: Dict[str, Any] = {}
    if (t := impor.isian(row, "conv_factor")):
        if re.fullmatch(r"[1-9]\d{0,2}\.\d{3}", t):   # P1-D — faktor salah 1.000 kali = stok salah; di berkas tidak ada yang melihatnya
            raise ValueError(f"Faktor konversi '{t}' bisa berarti ribuan atau pecahan. Tulis pecahan dengan koma, contoh 1,094.")
        try:
            out["conv_factor"] = parse_decimal(t, 6)
        except ValueError:
            out["conv_factor"] = 0
        if out["conv_factor"] <= 0:
            raise ValueError(f"Faktor konversi tidak valid ('{t}') — harus > 0.")
    if (t := impor.isian(row, "last_price")):
        try:   # rupiah: satu cara baca dengan impor lain ("68.000" = 68000); mata uang lain memakai titik desimal
            out["last_price"] = round(impor.uang(t) if currency.upper() == "IDR" else parse_decimal(t, 2), 2)
        except RupiahMeragukan:
            raise
        except ValueError as exc:
            raise ValueError(f"Harga tidak valid ('{t}').") from exc
        if out["last_price"] < 0:
            raise ValueError("Harga tidak boleh negatif.")
    if (t := impor.isian(row, "moq")):
        try:
            out["moq"] = parse_decimal(t)
        except ValueError as exc:
            raise ValueError(f"Pesanan minimum tidak valid ('{t}').") from exc
    if (t := impor.isian(row, "lead_time_days")):
        try:
            out["lead_time_days"] = int(float(t))
        except ValueError as exc:
            raise ValueError(f"Lead time tidak valid ('{t}').") from exc
    return out


async def validate_rows(rows: List[Dict[str, Any]], *, supplier_id: str,
                        entity_id: str = "") -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    """Validasi tiap baris → (baris_valid, kesalahan). TIDAK menulis apa pun.

    G2-D — barang yang sudah ada: kolom yang tidak ada atau kosong = tidak diubah (`ubah` = isian yang berubah saja, `lama`
    = nilainya sekarang seperti yang tampil bagi pengimpor); nilai bawaan hanya untuk barang baru."""
    from services import impor_master as impor, isian_tersembunyi
    if not supplier_id:
        raise SupplierItemError("Supplier wajib dipilih sebelum impor.")
    await _supplier_snapshot(supplier_id)      # pastikan supplier ada
    existing = {r["supplier_sku"]: r for r in await db[COLL].find(
        {"supplier_id": supplier_id}, {"_id": 0}).to_list(20000)}
    mata = await isian_tersembunyi.mata("/api/supplier-items/impor")
    seen: Dict[str, int] = {}
    ok: List[Dict[str, Any]] = []
    errors: List[Dict[str, Any]] = []
    for idx, raw in enumerate(rows, start=2):        # baris 1 = header
        row = {k: impor.sel(v) for k, v in _norm_row(raw).items()}
        sup_sku = row.get("supplier_sku", "")
        if not sup_sku:
            errors.append({"row": idx, "supplier_sku": "", "error": "Kolom supplier_sku wajib diisi."})
            continue
        if sup_sku in seen:
            errors.append({"row": idx, "supplier_sku": sup_sku,
                           "error": f"Duplikat di dalam berkas (baris {seen[sup_sku]})."})
            continue
        seen[sup_sku] = idx
        prev = existing.get(sup_sku)
        try:
            pid, sku = impor.isian(row, "product_id"), impor.isian(row, "sku")
            prod = await _resolve_product(pid or ("" if sku or not prev else prev.get("product_id", "")), sku)
            isi: Dict[str, Any] = {k: v for k in _IMPOR_TEKS if (v := impor.isian(row, k))}
            if isi.get("currency") and isi["currency"].upper() != str((prev or {}).get("currency") or "").upper():
                _mata_uang(isi["currency"])   # PP-07 — harga beli hanya rupiah; baris lama yang tidak diubah dibiarkan
            isi.update(_angka_impor(row, isi.get("currency") or (prev or {}).get("currency") or "IDR"))
            if prev:
                if prod["id"] != prev.get("product_id"):
                    isi["product_id"] = prod["id"]
                isi = {k: v for k, v in (await mata.isian(isi, prev)).items() if not impor.sama(prev.get(k), v)}
        except (SupplierItemError, ValueError) as exc:
            errors.append({"row": idx, "supplier_sku": sup_sku, "error": str(exc)})
            continue
        dasar = prev or {
            "supplier_item_name": prod.get("name", ""), "supplier_color": "", "supplier_color_code": "",
            "internal_color_code": str(prod.get("color_code") or ""), "supplier_uom": prod.get("base_unit", ""),
            "conv_factor": 1.0, "last_price": 0.0, "currency": "IDR", "moq": 0.0, "lead_time_days": 0,
            "expected_grade": "", "barcode": "", "notes": ""}
        hasil = {k: isi.get(k, dasar.get(k)) for k in LABEL_IMPOR}
        ubah = dict(isi)
        if not prev or _IMPOR_WARNA & set(isi):
            ubah.update(_review_fields(await color_review(
                supplier_id, hasil["supplier_color_code"] or "", hasil["internal_color_code"] or "", prod,
                exclude_id=(prev or {}).get("id", ""))))
        if not prev or "product_id" in isi:
            ubah.update(sku=prod.get("sku", ""), product_name=prod.get("name", ""), base_unit=prod.get("base_unit", ""))
        ok.append({
            "row": idx, "action": "update" if prev else "create", "existing_id": (prev or {}).get("id", ""),
            "supplier_id": supplier_id, "entity_id": (prev or {}).get("entity_id", "") if prev else entity_id or "",
            "supplier_sku": sup_sku, **hasil,
            "review_status": ubah.get("review_status", (prev or {}).get("review_status", "ok")),
            "review_reasons": ubah.get("review_reasons", (prev or {}).get("review_reasons", [])),
            "product_id": prod["id"], "sku": prod.get("sku", ""), "product_name": prod.get("name", ""),
            "base_unit": prod.get("base_unit", ""),
            "berubah": sorted(isi) if prev else [], "_ubah": ubah if prev else {}, "_isi": isi,
            "_lama": await mata.tampak(prev) if prev and isi else {},
        })
    return ok, errors


async def import_rows(rows: List[Dict[str, Any]], *, supplier_id: str, entity_id: str = "",
                      actor: str = "", dry_run: bool = True) -> Dict[str, Any]:
    """Pratinjau (`dry_run=True`) atau commit impor. Commit **idempotent**:
    upsert by (supplier_id, supplier_sku) ⇒ jalan ke-2 `created=0`, `updated=N` (semuanya `tidak_berubah`)."""
    from services import impor_master as impor
    valid, errors = await validate_rows(rows, supplier_id=supplier_id, entity_id=entity_id)
    catat = impor.Catatan(LABEL_IMPOR, harga="last_price")
    for r in valid:
        if r["action"] == "update":
            if r["_isi"]:
                catat.ubah(r["row"], r["supplier_sku"], r["supplier_item_name"] or "", r["_lama"], r["_isi"])
            else:
                catat.tetap()
    tampil = [{k: v for k, v in r.items() if not k.startswith("_")} for r in valid]
    result: Dict[str, Any] = catat.ke({
        "total": len(rows), "valid": len(valid), "invalid": len(errors),
        "created": 0, "updated": 0, "dry_run": bool(dry_run),
        "errors": errors[:200], "preview": tampil[:50],
    })
    if dry_run:
        result["will_create"] = sum(1 for r in valid if r["action"] == "create")
        result["will_update"] = sum(1 for r in valid if r["action"] == "update")
        result["needs_review"] = sum(1 for r in valid if r.get("review_status") == "needs_review")
        return result
    snap = await _supplier_snapshot(supplier_id)
    for r, bersih in zip(valid, tampil):
        if r["action"] == "update":
            if r["_ubah"]:
                await db[COLL].update_one({"id": r["existing_id"]}, {"$set": {
                    **r["_ubah"], **(LEPAS_PAKET if "last_price" in r["_ubah"] else {}), "supplier_name": snap["name"], "updated_at": now_iso(), "updated_by": actor}})
            result["updated"] += 1
        else:
            body = {k: v for k, v in bersih.items() if k not in ("row", "action", "existing_id", "berubah")}
            body.update({"id": new_id("sit"), "supplier_name": snap["name"], "status": "active", "usage_count": 0,
                         "created_at": now_iso(), "created_by": actor, "updated_at": now_iso(), "updated_by": actor})
            await db[COLL].insert_one(dict(body))
            result["created"] += 1
    return result
