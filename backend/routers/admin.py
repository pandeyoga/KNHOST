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


def _validate_and_enrich_product(row: Dict[str, str], idx: int) -> Tuple[Optional[Dict], Optional[str]]:
    """Validate a product row. Returns (product_dict, error_msg)."""
    errors = []
    sku = row.get("sku", "").strip()
    name = row.get("name", "").strip()
    if not sku:
        errors.append("SKU wajib diisi")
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
    for num_field, keys in (("gramasi", ("gramasi", "gsm")), ("lebar", ("lebar", "width"))):
        raw = ""
        for k in keys:
            raw = row.get(k, "") or raw
        try:
            prod[num_field] = parse_decimal(str(raw).strip() or 0)
        except ValueError:
            return None, f"Baris {idx + 2}: {num_field} harus angka (mis. 180,5)"
    try:
        # Normalisasi + lengkapi field domain; TIDAK mengarang GSM/lebar.
        # Kekurangan wajib → produk ditandai needs_review + domain_gaps (D-22).
        _dr.stamp_domain_defaults(prod, source="import_csv")
    except _dr.DomainValidationError as exc:
        return None, f"Baris {idx + 2}: {exc.message}"
    return prod, None


@router.post("/master-data/import-products")
async def import_products(
    request: Request,
    file: UploadFile = File(...),
    dry_run: bool = False
) -> Dict[str, Any]:
    actor = await require_permission(request, "product", "import")
    content = await file.read()
    _, rows = _parse_csv_or_xlsx(content, file.filename or "")
    if not rows:
        raise HTTPException(status_code=400, detail="File kosong atau format tidak dikenal")
    results = {"total": len(rows), "created": 0, "updated": 0, "errors": [], "dry_run": dry_run}
    parsed = [(idx, *_validate_and_enrich_product(row, idx)) for idx, row in enumerate(rows)]
    # T-04: satu query $in untuk semua SKU (bukan find_one per baris).
    skus = list({p["sku"] for _, p, err in parsed if not err})
    by_sku = {p["sku"]: safe_doc(p) for p in await db.products.find({"sku": {"$in": skus}}, {"_id": 0}).to_list(len(skus) + 1)}
    for idx, product_data, error in parsed:
        if error:
            results["errors"].append(error)
            continue
        existing = by_sku.get(product_data["sku"])
        if dry_run:
            if existing:
                results["updated"] += 1
            else:
                results["created"] += 1
                by_sku[product_data["sku"]] = product_data
            continue
        if existing:
            # Never overwrite R&D-approved identity or managed media from a flat CSV.
            if existing.get('spec_id'):
                results['errors'].append(f"Baris {idx + 2}: SKU R&D harus diubah melalui alur spesifikasi.")
                continue
            from services.product_variant_service import save_product
            from services import line_scope
            line_scope.assert_can_touch(actor, existing)
            update = {**existing, **product_data}
            if existing.get('media'):
                update['image'] = existing.get('image', '')
            try:
                by_sku[product_data["sku"]] = await save_product(update, actor=actor['name'], existing=existing, strict=False)
                results["updated"] += 1
            except HTTPException as exc:
                results['errors'].append(f"Baris {idx + 2}: {exc.detail}")
        else:
            product_data.update({"id": new_id("prod"), "created_at": now_iso(), "updated_at": now_iso()})
            from services.product_variant_service import save_product
            try:
                by_sku[product_data["sku"]] = await save_product(product_data, actor=actor['name'], strict=False)
                results["created"] += 1
            except HTTPException as exc:
                results['errors'].append(f"Baris {idx + 2}: {exc.detail}")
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
    from services.field_visibility import KEYS, hidden_for_user
    hidden = await hidden_for_user(actor)
    drop = set().union(*(KEYS[h] for h in hidden)) if hidden else set()
    return [f for f in fields if f not in drop]


@router.get("/master-data/export-products")
async def export_products(request: Request) -> Response:
    actor = await require_permission(request, "product", "export")
    from services.catalog_access import visible_query
    products = await db.products.find(visible_query(actor), {"_id": 0}).to_list(10000)
    fields = ["id", "sku", "name", "category", "variant", "color", "motif", "grade",
              "supplier", "base_unit", "price", "status"]
    fields = await _visible_fields(actor, fields)
    out = io.StringIO()
    writer = csv.DictWriter(out, fieldnames=fields, extrasaction="ignore")
    writer.writeheader()
    writer.writerows(_sanitize_rows(products, fields))
    return Response(content=out.getvalue(), media_type="text/csv",
                    headers={"Content-Disposition": "attachment; filename=products.csv"})


@router.get("/master-data/export-yarn")
async def export_yarn(request: Request) -> Response:
    """MD-02/08 — katalog BENANG + kode versi supplier (CSV untuk dibagikan ke pabrik)."""
    actor = await require_permission(request, "product", "export")
    from services.supplier_item_service import attach_supplier_codes
    from services.catalog_access import visible_query
    rows = await db.products.find(visible_query(actor, {"stage": "yarn"}), {"_id": 0}).to_list(10000)
    await attach_supplier_codes(rows)
    for r in rows:
        r["supplier_skus"] = " | ".join(c.get("supplier_sku", "") for c in r.get("supplier_codes", []) if c.get("supplier_sku"))
        r["supplier_item_names"] = " | ".join(c.get("supplier_item_name", "") for c in r.get("supplier_codes", []) if c.get("supplier_item_name"))
        r["supplier_names"] = " | ".join(sorted({c.get("supplier_name", "") for c in r.get("supplier_codes", []) if c.get("supplier_name")}))
    fields = ["sku", "name", "category", "grade", "yarn_count", "yarn_count_system", "yarn_material",
              "yarn_ply", "yarn_twist", "yarn_dye_status", "color", "base_unit", "price", "supplier",
              "supplier_skus", "supplier_item_names", "supplier_names", "status"]
    fields = await _visible_fields(actor, fields)
    out = io.StringIO()
    writer = csv.DictWriter(out, fieldnames=fields, extrasaction="ignore")
    writer.writeheader()
    writer.writerows(_sanitize_rows(rows, fields))
    return Response(content=out.getvalue(), media_type="text/csv",
                    headers={"Content-Disposition": "attachment; filename=katalog_benang.csv"})


@router.get("/master-data/export-customers")
async def export_customers(request: Request) -> Response:
    actor = await require_permission(request, "customer", "export")
    ctx = await entity_ctx(request)   # hanya pelanggan PT yang berhak (dulu lintas-PT)
    # PLG-T10 — cakupan baris sama dengan daftar CRM (`scope_query`: sales = tokonya + pelanggan umum PT); toko yang
    # sudah digabung tidak ikut. Kursor tanpa batas (RP-01: dulu 20.000 baris pertama, sisanya hilang diam-diam).
    from services.customer_service import scope_query
    q = scope_query(actor, {"entity_id": {"$in": list(ctx.allowed_entity_ids or [])}, "status": {"$ne": "merged"}})
    customers = [c async for c in db.customers.find(q, {"_id": 0})]
    users = {u["id"]: u async for u in db.users.find({"role": {"$in": roles_in_category("sales")}},
                                                     {"_id": 0, "id": 1, "name": 1, "email": 1})}
    for c in customers:   # kolom sama dengan format impor → ekspor bisa langsung diimpor ulang
        u = users.get(c.get("assigned_sales_id") or "") or {}
        c["sales_email"], c["sales_name"] = u.get("email", ""), c.get("assigned_sales_name") or u.get("name", "")
        c["address"] = next((a.get("address", "") for a in c.get("addresses") or [] if a.get("is_primary")), "")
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
