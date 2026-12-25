"""Admin router: master data import/export, permissions, bulk ops."""
import csv
import io
import os
from typing import Any, Dict, List, Optional, Tuple
from fastapi import APIRouter, File, HTTPException, Request, UploadFile
from fastapi.responses import Response
from pydantic import BaseModel
from db import db
from dependencies import require_permission, audit
from entity_scope import assert_write_entity, entity_ctx
from core_utils import new_id, now_iso, safe_doc, parse_decimal
import domain_registry as _dr        # Fase A · R7 — SSOT domain (stamp defaults)
from schemas import PermissionUpdate
from permissions_config import DEFAULT_PERMISSIONS
from services.demo_seed_service import run_demo_seed
from role_registry import roles_in_category  # PR-T4 — kategori kerja dari sifat peran
from services.kode_produk_service import urai_kode as kps_urai
from services.uom_service import lebar_isian

try:
    import openpyxl
    XLSX_AVAILABLE = True
except ImportError:
    XLSX_AVAILABLE = False

import math
from urllib.parse import urlparse

DEFAULT_PRODUCT_IMG = ("https://images.unsplash.com/photo-1774679817333-decf0d988dd5"
                       "?crop=entropy&cs=srgb&fm=jpg&ixlib=rb-4.1.0&q=85")
_FORMULA_PREFIX = ("=", "+", "-", "@", "\t", "\r")


def _csv_safe(value: Any) -> str:
    """S#074 (IMP-CSV-INJECTION): cegah CSV/formula injection saat EXPORT — sel yang
    diawali =,+,-,@,TAB,CR diberi prefiks apostrof agar tidak dieksekusi Excel/Sheets."""
    s = "" if value is None else str(value)
    return ("'" + s) if s[:1] in _FORMULA_PREFIX else s


def _sanitize_rows(rows: List[Dict[str, Any]], fields: List[str]) -> List[Dict[str, Any]]:
    return [{f: _csv_safe(r.get(f, "")) for f in fields} for r in rows]


def _safe_image_url(raw: str) -> Optional[str]:
    """S#074 (IMP-IMG-XSS): izinkan hanya http/https atau path relatif; tolak
    javascript:/data:/vbscript: dll. Return None bila skema tidak aman."""
    s = (raw or "").strip()
    if not s:
        return ""
    if s.startswith("/"):
        return s
    scheme = (urlparse(s).scheme or "").lower()
    return s if scheme in ("http", "https") else None


router = APIRouter(prefix="/api")


def _parse_csv_or_xlsx(content: bytes, filename: str) -> Tuple[List[str], List[Dict[str, str]]]:
    """Parse CSV or XLSX, return (headers, rows)."""
    if filename.endswith(".xlsx") and XLSX_AVAILABLE:
        try:
            wb = openpyxl.load_workbook(io.BytesIO(content), read_only=True, data_only=True)
        except Exception:
            raise HTTPException(status_code=400, detail="File XLSX tidak valid atau rusak.")
        ws = wb.active
        rows = list(ws.iter_rows(values_only=True))
        if not rows:
            return [], []
        headers = [str(h).strip() for h in rows[0]]
        data = []
        for row in rows[1:]:
            if any(cell is not None for cell in row):
                data.append({headers[i]: str(row[i] or "").strip() for i in range(len(headers))})
        return headers, data
    else:
        try:
            text = content.decode("utf-8-sig")
        except UnicodeDecodeError:
            raise HTTPException(status_code=400,
                                detail="File bukan UTF-8. Simpan ulang sebagai CSV berenkoding UTF-8.")
        reader = csv.DictReader(io.StringIO(text))
        headers = reader.fieldnames or []
        return list(headers), list(reader)


_KOLOM_UKURAN = (("gramasi", ("gramasi", "gsm")), ("lebar", ("lebar", "width")))   # isian → judul kolom di berkas


def _validate_and_enrich_product(row: Dict[str, str], idx: int, existing: Optional[Dict[str, Any]] = None) -> Tuple[Optional[Dict], Optional[str]]:
    """Validate a product row. Returns (product_dict, error_msg). KODE — `sku` kosong = baris BARU (kode dibuat dari
    kolom pt/category/asal/pemasok); `sku` terisi = memperbarui produk ber-SKU / ber-kode lama itu (`existing`)."""
    errors = []
    sku = (row.get("sku") or "").strip()
    name = (row.get("name") or "").strip()
    if not name:
        errors.append("Nama wajib diisi")
    try:
        price = float(row.get("price", 0) or 0)
    except ValueError:
        errors.append("Price harus angka")
        price = 0
    if not math.isfinite(price) or price < 0:                     # S#074 IMP-NEG/INF-PRICE
        errors.append("Price harus angka >= 0 dan berhingga")
    raw_img = row.get("image", "").strip()                        # S#074 IMP-IMG-XSS
    img = _safe_image_url(raw_img)
    if img is None:
        errors.append("URL gambar tidak valid (hanya http/https diizinkan)")
    if errors:
        return None, f"Baris {idx + 2}: {', '.join(errors)}"
    prod = {
        "sku": sku, "name": name,
        "category": row.get("category", "Kain").strip() or "Kain",
        "variant": row.get("variant", "Regular").strip() or "Regular",
        "color": row.get("color", "Natural").strip() or "Natural",
        "motif": row.get("motif", "Polos").strip() or "Polos",
        "grade": row.get("grade", "A").strip() or "A",
        "supplier": row.get("supplier", "Internal").strip() or "Internal",
        "base_unit": row.get("base_unit", "meter").strip() or "meter",
        "price": price,
        "image": img or DEFAULT_PRODUCT_IMG,
        "status": "active", "uom_conversions": [], "batch_lot_rolls": [],
        # ── Fase A · PS-01/02/03 — kolom domain tekstil (opsional di file) ──
        "stage": row.get("stage", "").strip(),
        "fabric_type": row.get("fabric_type", "").strip(),
        "yarn_count": row.get("yarn_count", "").strip(),
        "yarn_count_system": row.get("yarn_count_system", "").strip(),
    }
    for num_field, keys in _KOLOM_UKURAN:
        raw = ""
        for k in keys:
            raw = row.get(k, "") or raw
        try:   # G3-C — lebar: "150", "150 cm", dan "1,5" semuanya sah (`lebar_isian`)
            prod[num_field] = lebar_isian(raw, (existing or {}).get("lebar")) if num_field == "lebar" else parse_decimal(str(raw).strip() or 0)
        except ValueError as exc:
            return None, f"Baris {idx + 2}: {exc if num_field == 'lebar' else f'{num_field} harus angka (mis. 180,5)'}"
    try:
        # Normalisasi + lengkapi field domain; TIDAK mengarang GSM/lebar.
        # Kekurangan wajib → produk ditandai needs_review + domain_gaps (D-22).
        _dr.stamp_domain_defaults(prod, source="import_csv")
    except _dr.DomainValidationError as exc:
        return None, f"Baris {idx + 2}: {exc.message}"
    return prod, None


def _teks_galat(detail: Any) -> str:
    return str(detail.get("message") or detail.get("code") or detail) if isinstance(detail, dict) else str(detail)


async def _produk_per_kode(kode: List[str]) -> Dict[str, Dict[str, Any]]:
    """KODE §5.7 — SKU ATAU kode lama (`products.kode_lama`, cocok persis) → produk. SKU persis menang atas kode lama."""
    rows = await db.products.find({"$or": [{"sku": {"$in": kode}}, {"kode_lama": {"$in": kode}}]},
                                  {"_id": 0}).to_list(None)
    out: Dict[str, Dict[str, Any]] = {}
    for p in rows:
        for k in p.get("kode_lama") or []:
            out.setdefault(k, safe_doc(p))
    out.update({p["sku"]: safe_doc(p) for p in rows})
    return out


async def _isian_kode_baris(row: Dict[str, str], prod: Dict[str, Any], ctx) -> Dict[str, str]:
    """Kolom `pt` (kode produk PT mis. KF, atau id PT), `category`, `asal` (lokal/impor/L/I), `pemasok` (kode singkat
    mis. ABC, kode SUP-…, atau id) → isian wajib induk baru. Kurang/tidak dikenal → ValueError berpesan."""
    from services.product_template_service import periksa_kode_artikel
    pt = ""
    pt_raw = (row.get("pt") or "").strip()
    if pt_raw:
        ent = await db.business_entities.find_one({"$or": [{"id": pt_raw}, {"kode_produk": pt_raw.upper()}]},
                                                  {"_id": 0, "id": 1})
        if not ent:
            raise ValueError(f"PT “{pt_raw}” tidak dikenal (isi kode produk PT, mis. KF).")
        pt = ent["id"]
        if pt not in ctx.allowed_entity_ids:
            raise ValueError(f"PT {pt_raw} di luar PT yang ditugaskan ke akun Anda.")
    asal = (row.get("asal") or "").strip().casefold()
    asal = {"l": "lokal", "i": "impor"}.get(asal, asal)
    sid = ""
    sup_raw = (row.get("pemasok") or "").strip()
    if sup_raw:
        # P-10 — kode singkat bersama salinan pemasok grup → satu pemasok (salinan di buku PT pendaftar bila ada).
        from services.kode_produk_service import pemasok_dari_isian
        sup = await pemasok_dari_isian(sup_raw, pt)
        if not sup:
            raise ValueError(f"Pemasok “{sup_raw}” tidak ditemukan (isi kode singkat pemasok, mis. ABC, atau kode SUP-…).")
        sid = sup["id"]
    kurang = await periksa_kode_artikel(pt=pt, kategori=prod["category"], asal=asal, supplier_id=sid)
    if kurang:
        raise ValueError(" ".join(k["pesan"] for k in kurang))
    return {"pt_pendaftar": pt, "category": prod["category"], "asal": asal, "supplier_id": sid}


def _sumbu_impor(rows: List[Tuple[int, Dict[str, str], Dict[str, Any]]]) -> List[Dict[str, Any]]:
    """Sumbu induk baru dari baris impor: warna (opsi per warna) + grade bila ada grade selain A (R-14)."""
    grades = list(dict.fromkeys(str(p.get("grade") or "A") for _, _, p in rows))
    axes = [{"key": "color", "label": "Warna", "options": list({p["color"].casefold(): {
        "label": p["color"], "value": (r.get("color_code") or "").strip()} for _, r, p in rows}.values())}]
    if grades != ["A"]:
        axes.append({"key": "grade", "label": "Grade", "options": [{"label": g, "code": g} for g in grades]})
    return axes


def _doc_varian(tpl: Dict[str, Any], prod: Dict[str, Any]) -> Dict[str, Any]:
    keys = [a["key"] for a in tpl.get("axes") or []]
    return {**prod, "sku": "", "id": new_id("prod"), "template_id": tpl.get("id", ""), "variant_options": {},
            "variant_attrs": {k: prod.get(k) for k in keys}, "created_at": now_iso(), "updated_at": now_iso()}


async def _baris_sah(tpl: Dict[str, Any], rows, results: Dict[str, Any]):
    """Pemeriksaan baris varian TANPA menulis — pemeriksaan yang sama dengan `save_product` (field induk, sumbu,
    kombinasi ganda di induk & di berkas, kunci warna pelanggan). Gagal → galat baris; lolos → `(idx, row, doc)`."""
    from services import catalog_rules, color_lock_service
    from services.product_variant_service import variant_attrs
    ada = set(await db.products.distinct("variant_key", {"template_id": tpl["id"]})) if tpl.get("id") else set()
    sah = []
    for idx, row, prod in rows:
        doc = _doc_varian(tpl, prod)
        try:
            for f in ("fabric_type", "base_unit", "stage"):
                if tpl.get(f) and doc.get(f) and tpl[f] != doc[f]:
                    raise ValueError(f"{f} varian ({doc[f]}) harus sama dengan induknya ({tpl[f]}).")
            if not tpl.get("axes"):
                doc["variant_attrs"], doc["variant_options"] = variant_attrs(doc), {}
            catalog_rules.combination(tpl, doc)
            if doc["variant_key"] in ada:
                raise ValueError(f"kombinasi {doc['variant_label']} ganda — sudah ada di induk ini atau dua kali di berkas.")
            if doc.get("color_code"):
                await color_lock_service.assert_can_use(code=doc["color_code"], context=f"impor baris {idx + 2}")
        except ValueError as exc:
            results["errors"].append(f"Baris {idx + 2}: {exc}")
            continue
        ada.add(doc["variant_key"])
        sah.append((idx, row, doc))
    return sah


async def _simpan_varian(tpl: Dict[str, Any], sah, actor: Dict[str, Any], results: Dict[str, Any]) -> int:
    from services.product_variant_service import save_product
    jumlah = 0
    for idx, _, doc in sah:
        doc = {**doc, "id": new_id("prod"), "sku": "", "template_id": tpl["id"]}
        try:
            saved = await save_product(doc, actor=actor["name"], strict=False)
        except HTTPException as exc:
            results["errors"].append(f"Baris {idx + 2}: {_teks_galat(exc.detail)}")
            continue
        jumlah += 1
        results["created"] += 1
        results["kode_baru"].append({"baris": idx + 2, "sku": saved["sku"], "induk": tpl["sku_prefix"],
                                     "name": saved.get("name", "")})
    return jumlah


async def _impor_kelompok(rows: List[Tuple[int, Dict[str, str], Dict[str, Any]]], actor: Dict[str, Any], ctx,
                          dry_run: bool, results: Dict[str, Any]) -> None:
    """KODE — baris baru satu kelompok (kolom `induk` sama; kosong = satu baris satu induk) → satu induk berkode baru
    (atau induk berkode baru yang sudah ada bila `induk` = kode artikelnya) + satu varian per baris. Kode dibuat penyusun
    kode (`create_template` + `save_product`) — tidak ada SKU yang diketik. Baris diperiksa DULU (tanpa menulis): induk
    baru hanya dibuat bila minimal satu baris akan tersimpan (nomor artikel tidak terbakar untuk induk kosong), dan uji
    kering hanya menghitung baris yang lolos."""
    from services import line_scope, product_exclusivity
    from services import product_template_service as pts
    from services.catalog_access import template_for

    def gagal(baris, pesan):
        for idx, _, _ in baris:
            results["errors"].append(f"Baris {idx + 2}: {pesan}")

    label = " ".join(str(rows[0][1].get("induk") or "").split())
    tpl = await db.product_templates.find_one({"sku_prefix": label.upper(), "status": "active"}, {"_id": 0}) \
        if label else None
    if tpl:
        if not pts.induk_kode_baru(tpl):
            return gagal(rows, f"Induk {label} masih berkode lama; tambah variannya dari layar induk.")
        try:   # akses sama dengan POST /products: induk terlihat & boleh dikelola akun ini (eksklusivitas, lini)
            await template_for(actor, tpl["id"], manage=True)
            line_scope.assert_can_touch(actor, tpl, what=f"Induk {tpl['sku_prefix']}")
        except HTTPException as exc:
            return gagal(rows, _teks_galat(exc.detail))
        sah = await _baris_sah(tpl, rows, results)
        if dry_run:
            results["created"] += len(sah)
        else:
            await _simpan_varian(tpl, sah, actor, results)
        return
    try:
        isian = await _isian_kode_baris(rows[0][1], rows[0][2], ctx)
        beda = [r for r in rows[1:] if await _isian_kode_baris(r[1], r[2], ctx) != isian]
    except ValueError as exc:
        return gagal(rows, str(exc))
    if beda:
        gagal(beda, f"kolom pt/category/asal/pemasok harus sama dengan baris lain induk “{label}”.")
        rows = [r for r in rows if r not in beda]
    p0, sasaran = rows[0][2], rows   # `sasaran` = baris yang galatnya belum tercatat
    data = {"name": label or p0["name"], "fabric_type": p0.get("fabric_type", ""), "stage": p0.get("stage", ""),
            "yarn_count": p0.get("yarn_count", ""), "yarn_count_system": p0.get("yarn_count_system", ""),
            "motif": p0.get("motif", "Polos"), "image": p0.get("image", ""), "base_unit": p0.get("base_unit", "meter"),
            "base_price": p0.get("price", 0), "gramasi": p0.get("gramasi", 0), "lebar": p0.get("lebar", 0),
            "axes": _sumbu_impor(rows), **isian}
    try:
        await line_scope.normalize_product(data, entity_id=ctx.active_entity_id)
        line_scope.assert_can_order(actor, data)
        await product_exclusivity.normalize(db, data)
        calon = (await pts.susun_induk_baru(data, actor.get("name", "")))["doc"]   # tanpa nomor, tanpa menulis
        sah = await _baris_sah(calon, rows, results)
        sasaran = [r for r in rows if r[0] in {i for i, _, _ in sah}]
        if sah and len(sah) < len(rows):   # sumbu hanya dari baris yang lolos (tanpa opsi warna/grade yatim)
            data["axes"] = _sumbu_impor(sasaran)
            calon = (await pts.susun_induk_baru(data, actor.get("name", "")))["doc"]
            sah = await _baris_sah(calon, sasaran, results)
        if not sah:
            return   # tidak ada baris yang akan tersimpan → induk TIDAK dibuat (nomor artikel tidak dikonsumsi)
        if dry_run:
            results["created"] += len(sah)
            return
        tpl = await pts.create_template(data, actor.get("name", ""))
    except HTTPException as exc:
        return gagal(sasaran, _teks_galat(exc.detail))
    except ValueError as exc:
        return gagal(sasaran, str(exc))
    if not await _simpan_varian(tpl, sah, actor, results) and \
            not await db.products.count_documents({"template_id": tpl["id"]}):
        # Kompensasi: semua varian gagal disimpan sesudah diperiksa → induk kosong dibatalkan (nomornya jadi celah).
        await db.product_templates.delete_one({"id": tpl["id"], "sku_prefix": tpl["sku_prefix"]})
        results.setdefault("induk_dibatalkan", []).append(tpl["sku_prefix"])


@router.post("/master-data/import-products")
async def import_products(
    request: Request,
    file: UploadFile = File(...),
    dry_run: bool = False
) -> Dict[str, Any]:
    """Impor master produk. KODE (spec 2026-12-22 §5.4/§5.7): baris ber-`sku` (SKU atau kode lama) memperbarui produk itu
    (SKU tidak pernah berubah); baris tanpa `sku` = produk BARU — kode dibuat dari kolom `pt`, `category`, `asal`,
    `pemasok` (kolom `induk` sama = satu artikel beberapa warna). SKU yang tidak dikenal ditolak (tidak diketik bebas)."""
    actor = await require_permission(request, "product", "import")
    content = await file.read()
    _, rows = _parse_csv_or_xlsx(content, file.filename or "")
    if not rows:
        raise HTTPException(status_code=400, detail="File kosong atau format tidak dikenal")
    ctx = await entity_ctx(request)
    results = {"total": len(rows), "created": 0, "updated": 0, "errors": [], "dry_run": dry_run, "kode_baru": []}
    # T-04: satu query $in untuk semua SKU (bukan find_one per baris).
    by_sku = await _produk_per_kode(sorted({k for row in rows if (k := (row.get("sku") or "").strip())}))
    parsed = [(idx, row, *_validate_and_enrich_product(row, idx, by_sku.get((row.get("sku") or "").strip()))) for idx, row in enumerate(rows)]
    kelompok: Dict[str, List[Tuple[int, Dict[str, str], Dict[str, Any]]]] = {}
    for idx, row, product_data, error in parsed:
        if error:
            results["errors"].append(error)
            continue
        if not product_data["sku"]:
            label = " ".join(str(row.get("induk") or "").split()).casefold()
            kelompok.setdefault(label or f"#baris{idx}", []).append((idx, row, product_data))
            continue
        existing = by_sku.get(product_data["sku"])
        if not existing:
            results["errors"].append(
                f"Baris {idx + 2}: SKU/kode lama “{product_data['sku']}” tidak ditemukan. Untuk produk baru kosongkan "
                "kolom sku — kode dibuat dari kolom pt, category, asal, dan pemasok.")
            continue
        product_data["sku"] = existing["sku"]   # baris menyebut kode lama → produk itu, SKU-nya tetap
        if kps_urai(existing["sku"]):
            product_data.pop("supplier", None)  # pemasok produk berkode baru = master pemasok induknya
        if dry_run:
            results["updated"] += 1
            continue
        # Never overwrite R&D-approved identity or managed media from a flat CSV.
        if existing.get('spec_id'):
            results['errors'].append(f"Baris {idx + 2}: SKU R&D harus diubah melalui alur spesifikasi.")
            continue
        from services.product_variant_service import save_product
        from services import line_scope
        line_scope.assert_can_touch(actor, existing)
        # G3-C — kolom ukuran yang kosong di berkas tidak menghapus ukuran yang sudah tercatat.
        kosong = {f for f, keys in _KOLOM_UKURAN if not any(str(row.get(k) or "").strip() for k in keys)}
        update = {**existing, **{k: v for k, v in product_data.items() if k not in kosong}}
        _dr.stamp_domain_defaults(update, source="import_csv", existing=existing)   # kelengkapannya dinilai dari hasil gabungan, bukan dari barisnya saja
        if existing.get('media'):
            update['image'] = existing.get('image', '')
        try:
            by_sku[product_data["sku"]] = await save_product(update, actor=actor['name'], existing=existing, strict=False)
            results["updated"] += 1
        except HTTPException as exc:
            results['errors'].append(f"Baris {idx + 2}: {_teks_galat(exc.detail)}")
    for baris in kelompok.values():
        await _impor_kelompok(baris, actor, ctx, dry_run, results)
    results["errors"].sort(key=lambda e: int(e.split(":")[0].split()[-1]) if e.startswith("Baris ") else 0)
    if not dry_run:
        await audit(actor["name"], "products_imported", "product", "bulk",
                    {"total": results["total"], "created": results["created"],
                     "updated": results["updated"], "errors": len(results["errors"])})
    return results


@router.post("/master-data/import-customers")
async def import_customers(
    request: Request,
    file: UploadFile = File(...),
    dry_run: bool = False
) -> Dict[str, Any]:
    actor = await require_permission(request, "customer", "import")
    content = await file.read()
    _, rows = _parse_csv_or_xlsx(content, file.filename or "")
    if not rows:
        raise HTTPException(status_code=400, detail="File kosong")
    # FASE E-0 (L17) — impor pelanggan WAJIB masuk ke satu entitas (dulu lahir tanpa `entity_id`).
    ctx = await entity_ctx(request)
    ent = assert_write_entity(ctx, "mengimpor pelanggan")
    # PLG-T5 — cocok/ubah/buat lewat pintu tulis pelanggan (`customer_import_service`); impor tidak menimpa pemilik/PIC/HP.
    from services.customer_import_service import impor_pelanggan
    results = await impor_pelanggan(rows, actor, ent, dry_run=dry_run)
    if not dry_run:
        await audit(actor["name"], "customers_imported", "customer", "bulk",
                    {"total": results["total"], "created": results["created"], "updated": results["updated"],
                     "errors": len(results["errors"]), "perlu_ditinjau": len(results["perlu_ditinjau"]),
                     "selisih_pemilik": len(results["selisih_pemilik"])})
    return results


@router.post("/master-data/import-warehouses")
async def import_warehouses(
    request: Request,
    file: UploadFile = File(...),
    dry_run: bool = False
) -> Dict[str, Any]:
    actor = await require_permission(request, "warehouse", "import")
    content = await file.read()
    _, rows = _parse_csv_or_xlsx(content, file.filename or "")
    if not rows:
        raise HTTPException(status_code=400, detail="File kosong")
    results = {"total": len(rows), "created": 0, "updated": 0, "errors": [], "dry_run": dry_run}
    for idx, row in enumerate(rows):
        code = row.get("code", "").strip()
        name = row.get("name", "").strip()
        if not code or not name:
            results["errors"].append(f"Baris {idx + 2}: Code dan nama wajib")
            continue
        if dry_run:
            existing = await db.warehouses.find_one({"code": code}, {"_id": 0})
            if existing:
                results["updated"] += 1
            else:
                results["created"] += 1
            continue
        existing = safe_doc(await db.warehouses.find_one({"code": code}, {"_id": 0}))
        if existing:
            await db.warehouses.update_one(
                {"code": code},
                {"$set": {"name": name, "city": row.get("city", "").strip(), "updated_at": now_iso()}}
            )
            results["updated"] += 1
        else:
            wh_id = new_id("wh")
            await db.warehouses.insert_one({
                "id": wh_id, "code": code, "name": name, "city": row.get("city", "").strip(),
                "lat": None, "lng": None,
                "zones": [{"id": new_id("zone"), "name": "Zone A",
                           "racks": [{"id": new_id("rack"), "name": "Rack A1",
                                      "bins": [{"id": new_id("bin"), "code": "A1-01", "capacity": 1000}]}]}],
                "active": True, "created_at": now_iso()
            })
            results["created"] += 1
    if not dry_run:
        await audit(actor["name"], "warehouses_imported", "warehouse", "bulk",
                    {"total": results["total"], "created": results["created"]})
    return results


async def _visible_fields(actor, fields):
    """Kolom yang terlihat + penyamar barisnya: unduhan memuat kode dan nama barang yang sama dengan yang tampil di layar."""
    from services.field_visibility import KEYS, hidden_for_user, redact
    hidden = await hidden_for_user(actor)
    drop = set().union(*(KEYS[h] for h in hidden)) if hidden else set()
    return [f for f in fields if f not in drop], lambda r: redact(r, hidden)


@router.get("/master-data/export-products")
async def export_products(request: Request) -> Response:
    actor = await require_permission(request, "product", "export")
    from services.catalog_access import visible_query
    fields = ["id", "sku", "name", "category", "variant", "color", "motif", "grade",
              "supplier", "base_unit", "price", "status"]
    fields, samarkan = await _visible_fields(actor, fields)
    out = io.StringIO()
    writer = csv.DictWriter(out, fieldnames=fields, extrasaction="ignore")
    writer.writeheader()
    # G5-D — semua barang, ditulis mengalir dengan kolom seperlunya (dulu berhenti di 10.000 tanpa pemberitahuan).
    async for p in db.products.find(visible_query(actor), {"_id": 0, "grade": 1, "variant_attrs": 1, **{f: 1 for f in fields}}):
        writer.writerows(_sanitize_rows([samarkan(p)], fields))
    return Response(content=out.getvalue(), media_type="text/csv",
                    headers={"Content-Disposition": "attachment; filename=products.csv"})


@router.get("/master-data/export-yarn")
async def export_yarn(request: Request) -> Response:
    """MD-02/08 — katalog BENANG + kode versi supplier (CSV untuk dibagikan ke pabrik)."""
    actor = await require_permission(request, "product", "export")
    from services.supplier_item_service import attach_supplier_codes
    from services.catalog_access import visible_query
    rows = await db.products.find(visible_query(actor, {"stage": "yarn"}), {"_id": 0}).to_list(None)
    await attach_supplier_codes(rows)
    for r in rows:
        r["supplier_skus"] = " | ".join(c.get("supplier_sku", "") for c in r.get("supplier_codes", []) if c.get("supplier_sku"))
        r["supplier_item_names"] = " | ".join(c.get("supplier_item_name", "") for c in r.get("supplier_codes", []) if c.get("supplier_item_name"))
        r["supplier_names"] = " | ".join(sorted({c.get("supplier_name", "") for c in r.get("supplier_codes", []) if c.get("supplier_name")}))
    fields = ["sku", "name", "category", "grade", "yarn_count", "yarn_count_system", "yarn_material",
              "yarn_ply", "yarn_twist", "yarn_dye_status", "color", "base_unit", "price", "supplier",
              "supplier_skus", "supplier_item_names", "supplier_names", "status"]
    fields, samarkan = await _visible_fields(actor, fields)
    out = io.StringIO()
    writer = csv.DictWriter(out, fieldnames=fields, extrasaction="ignore")
    writer.writeheader()
    writer.writerows(_sanitize_rows([samarkan(r) for r in rows], fields))
    return Response(content=out.getvalue(), media_type="text/csv",
                    headers={"Content-Disposition": "attachment; filename=katalog_benang.csv"})


@router.get("/master-data/export-customers")
async def export_customers(request: Request) -> Response:
    actor = await require_permission(request, "customer", "export")
    ctx = await entity_ctx(request)   # hanya pelanggan PT yang berhak (dulu lintas-PT)
    # PLG-T10 — cakupan baris sama dengan daftar CRM (`scope_query`: sales = tokonya + pelanggan umum PT); toko yang
    # sudah digabung tidak ikut. Kursor tanpa batas (RP-01: dulu 20.000 baris pertama, sisanya hilang diam-diam).
    from services.customer_identity import alamat_utama
    from services.customer_service import scope_query
    q = scope_query(actor, {"entity_id": {"$in": list(ctx.allowed_entity_ids or [])}, "status": {"$ne": "merged"}})
    customers = [c async for c in db.customers.find(q, {"_id": 0})]
    users = {u["id"]: u async for u in db.users.find({"role": {"$in": roles_in_category("sales")}},
                                                     {"_id": 0, "id": 1, "name": 1, "email": 1})}
    for c in customers:   # kolom sama dengan format impor → ekspor bisa langsung diimpor ulang
        u = users.get(c.get("assigned_sales_id") or "") or {}
        c["sales_email"], c["sales_name"] = u.get("email", ""), c.get("assigned_sales_name") or u.get("name", "")
        c["address"] = (alamat_utama(c) or {}).get("address", "")
        c["segment"] = c.get("segment") or c.get("type") or ""   # data belum dirapikan: `type` lama (impor memetakannya)
    # PLG-AKHIR (M4) — kolom `segment` (dulu `type`, dibuang skrip perapian langkah `segmen`); impor membaca `segment`
    fields = ["id", "code", "name", "pic_name", "phone", "email", "segment", "city", "address", "status",
              "sales_email", "sales_name", "npwp"]
    out = io.StringIO()
    writer = csv.DictWriter(out, fieldnames=fields, extrasaction="ignore")
    writer.writeheader()
    writer.writerows(_sanitize_rows(customers, fields))
    return Response(content=out.getvalue(), media_type="text/csv",
                    headers={"Content-Disposition": "attachment; filename=customers.csv"})


@router.get("/master-data/export-warehouses")
async def export_warehouses(request: Request) -> Response:
    await require_permission(request, "warehouse", "export")
    warehouses = await db.warehouses.find({}, {"_id": 0}).to_list(100)
    fields = ["id", "code", "name", "city", "active"]
    out = io.StringIO()
    writer = csv.DictWriter(out, fieldnames=fields, extrasaction="ignore")
    writer.writeheader()
    writer.writerows(_sanitize_rows(warehouses, fields))
    return Response(content=out.getvalue(), media_type="text/csv",
                    headers={"Content-Disposition": "attachment; filename=warehouses.csv"})


@router.get("/permissions")
async def get_permissions(request: Request) -> Dict[str, Any]:
    await require_permission(request, "permission", "view")
    record = safe_doc(await db.permission_settings.find_one({"id": "default"}, {"_id": 0}))
    return {"matrix": record.get("matrix", DEFAULT_PERMISSIONS) if record else DEFAULT_PERMISSIONS,
            "version": int((record or {}).get("version") or 0)}


@router.put("/permissions")
async def update_permissions(payload: PermissionUpdate, request: Request) -> Dict[str, Any]:
    actor = await require_permission(request, "permission", "update")
    # AUTH-05 — tanpa versi, dua admin yang menyimpan bersamaan saling menimpa seluruh matriks.
    if payload.version is None:
        raise HTTPException(status_code=400, detail="Versi matriks izin wajib dikirim — muat ulang halaman lalu simpan lagi.")
    prev = await db.permission_settings.find_one({"id": "default"}, {"_id": 0}) or {}
    own = actor.get("role")
    if own != "admin" and (payload.matrix or {}).get(own) != (prev.get("matrix") or {}).get(own):
        raise HTTPException(status_code=403, detail="Anda tidak bisa mengubah hak akses peran Anda sendiri — minta Admin.")
    match = [{"version": payload.version}] + ([{"version": {"$exists": False}}] if payload.version == 0 else [])
    res = await db.permission_settings.update_one(
        {"id": "default", "$or": match},
        {"$set": {"matrix": payload.matrix, "updated_at": now_iso()}, "$inc": {"version": 1}},
        upsert=not prev)
    if not res.matched_count and not res.upserted_id:
        raise HTTPException(status_code=409, detail="Matriks izin sudah diubah admin lain sejak Anda membukanya. Muat ulang lalu ulangi perubahan Anda.")
    from services.field_visibility import invalidate
    invalidate()
    from services.custom_role_service import sync_registry   # PR-T2 — himpunan COST_SAFE_ROLES ikut matriks baru
    await sync_registry()
    await audit(actor["name"], "permissions_updated", "permission_settings", "default", payload.matrix,
                before=prev.get("matrix"))
    return {"matrix": payload.matrix, "version": payload.version + 1}


# =============================================================================
# DEMO SEED ENDPOINT
# =============================================================================
# Endpoint admin-only untuk reset & re-populate database dengan data demo.
# Diproteksi dengan:
#   1. Role admin (via require_permission)
#   2. Confirm token wajib di body (mencegah accidental call)
#   3. Optional env var SEED_DEMO_ENABLED — bila di-set ke "false", endpoint
#      akan menolak request (untuk safety di production setelah data real masuk)
# =============================================================================

class SeedDemoRequest(BaseModel):
    confirm: str  # Harus = "YES_CLEAR_AND_SEED_DEMO_DATA"


@router.post("/admin/seed-demo")
async def seed_demo(payload: SeedDemoRequest, request: Request) -> Dict[str, Any]:
    """
    DESTRUCTIVE: Hapus semua data operasional dan isi ulang dengan demo data.
    Hanya untuk admin. Wajib kirim confirm token agar tidak terjadi accidental call.
    """
    actor = await require_permission(request, "permission", "update")

    # Safety check 1 — feature flag
    # T-08 (audit 2026-09) — bawaan MATI; dev/demo menyalakan lewat SEED_DEMO_ENABLED=true.
    enabled = os.environ.get("SEED_DEMO_ENABLED", "false").lower()
    if enabled in ("false", "0", "no"):
        raise HTTPException(
            status_code=403,
            detail="Seed demo endpoint dinonaktifkan via SEED_DEMO_ENABLED=false"
        )

    # Safety check 2 — explicit confirm token
    expected_token = "YES_CLEAR_AND_SEED_DEMO_DATA"
    if payload.confirm != expected_token:
        raise HTTPException(
            status_code=400,
            detail=(
                f"Confirm token tidak sesuai. Wajib kirim body "
                f'{{"confirm": "{expected_token}"}} untuk konfirmasi reset+seed.'
            )
        )

    # Run seed pipeline
    try:
        summary = await run_demo_seed(db)
    except Exception as exc:
        raise HTTPException(
            status_code=500,
            detail=f"Seed gagal dijalankan: {type(exc).__name__}: {exc}"
        )

    # Audit log
    await audit(
        actor["name"],
        "demo_seed_executed",
        "database",
        "all_operational_collections",
        summary
    )

    return {
        "status": "ok",
        "executed_by": actor["name"],
        "summary": summary,
        "note": (
            "Database telah di-reset dan diisi ulang dengan demo data. "
            "Login dengan akun demo: admin / sales / manager / warehouse (password: demo12345)."
        ),
    }
