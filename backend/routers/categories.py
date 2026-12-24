"""Product Categories router (EPIC2) — Master Kategori Produk.

Koleksi kanonik: `product_categories` (prefix cat_).
Master kategori dipakai sebagai sumber dropdown di form produk dan basis
snapshot kategori pada SO line (untuk laporan & insentif per kategori).

Kontrak KN3: respons ARRAY/OBJEK telanjang (tanpa envelope). PATCH memakai
GenericPatch (`{data:{...}}`) agar konsisten dengan adminPatch FE.

KODE (spec kode produk baru §5.1) — `kode2` = kode kategori 2 huruf di kode produk (`KF-WV26000001-L-ABC`), unik, terkunci
sesudah dipakai satu kode artikel (`kode_produk_service.kunci_bila_dipakai`). Field `code` lama tidak berubah.
"""
import re
from typing import Any, Dict, List

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field
from pymongo import ReturnDocument
from pymongo.errors import DuplicateKeyError

from db import db
from services import master_status
from dependencies import require_permission, audit
from core_utils import new_id, now_iso, safe_doc

router = APIRouter(prefix="/api")


class CategoryPayload(BaseModel):
    code: str = ""
    kode2: str = ""          # KODE — kode kategori 2 huruf di kode produk baru (kosong = belum diisi)
    name: str
    base_unit: str = "meter"
    description: str = ""
    sort_order: int = 0
    status: str = "active"


class GenericPatch(BaseModel):
    data: Dict[str, Any] = Field(default_factory=dict)


_SLUG_RE = re.compile(r"[^a-z0-9]+")


def _slug_code(name: str) -> str:
    base = _SLUG_RE.sub("-", (name or "").strip().lower()).strip("-")
    return (base or "kategori").upper()[:24]


async def _with_counts(rows: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Lampirkan product_count (jumlah produk memakai kategori ini, by name) + `kode2_kunci` (KODE — kode kategori
    sudah dipakai kode artikel → layar menampilkan isiannya non-aktif beserta alasan)."""
    from services import kode_produk_service as _kode
    out = []
    for row in rows:
        doc = safe_doc(row)
        doc["product_count"] = await db.products.count_documents({"category": doc.get("name")})
        doc["kode2_kunci"] = await _kode.info_kunci("kategori", doc.get("id", ""))
        out.append(doc)
    return out


@router.get("/product-categories")
async def list_categories(request: Request) -> List[Dict[str, Any]]:
    await require_permission(request, "product", "view")
    rows = await db.product_categories.find({}, {"_id": 0}).to_list(500)
    rows.sort(key=lambda c: (c.get("sort_order", 0), c.get("name", "")))
    return await _with_counts(rows)


@router.get("/product-motifs")
async def list_motifs(request: Request) -> Dict[str, Any]:
    """Pilihan motif tanpa ketik bebas: Polos + motif yang sudah dipakai induk/SKU + Master Desain (motif)."""
    await require_permission(request, "product", "view")
    seen: Dict[str, Dict[str, str]] = {"polos": {"value": "Polos", "label": "Polos", "source": "baku"}}
    for coll, src in (("product_templates", "induk"), ("products", "sku")):
        for m in await db[coll].distinct("motif"):
            key = str(m or "").strip()
            if key and key != "-" and key.casefold() not in seen:
                seen[key.casefold()] = {"value": key, "label": key, "source": src}
    # Gate F0-C — galeri desain adalah koleksi SCOPED: motif hanya dari badan usaha yang boleh dilihat akun.
    from entity_scope import entity_ctx, resolve_list_scope
    _q = resolve_list_scope("design_gallery", {"design_type": "motif", "status": {"$ne": "retired"}},
                            await entity_ctx(request), None)
    async for d in db.design_gallery.find(_q, {"_id": 0, "title": 1, "code": 1}):
        key = str(d.get("title") or "").strip()
        if key and key.casefold() not in seen:
            seen[key.casefold()] = {"value": key, "label": f"{key}{' · ' + d['code'] if d.get('code') else ''}", "source": "desain"}
    items = sorted(seen.values(), key=lambda x: (x["value"] != "Polos", x["value"].casefold()))
    return {"items": items}


@router.post("/product-categories")
async def create_category(payload: CategoryPayload, request: Request) -> Dict[str, Any]:
    actor = await require_permission(request, "product", "create")
    name = (payload.name or "").strip()
    if not name:
        raise HTTPException(status_code=400, detail="Nama kategori wajib diisi")
    if await db.product_categories.find_one({"name": name}, {"_id": 0}):
        raise HTTPException(status_code=409, detail="Nama kategori sudah digunakan")
    code = (payload.code or "").strip().upper() or _slug_code(name)
    if await db.product_categories.find_one({"code": code}, {"_id": 0}):
        raise HTTPException(status_code=409, detail="Kode kategori sudah digunakan")
    from services import kode_produk_service as _kode
    kode2 = _kode.normalisasi_kode("kategori", payload.kode2)
    if not kode2:   # KODE §5.1 — kategori BARU wajib punya kode kategori (kategori lama yang kosong tetap sah)
        raise HTTPException(status_code=400, detail=("Kode kategori (2 huruf A–Z, mis. WV) wajib diisi untuk kategori "
                                                     "baru — dipakai di kode produk."))
    await _kode.tolak_kode_ganda("kategori", kode2)
    category = payload.model_dump()
    category.update({
        "id": new_id("cat"),
        "name": name,
        "code": code,
        "kode2": kode2,
        "created_at": now_iso(),
        "updated_at": now_iso(),
    })
    try:
        await db.product_categories.insert_one(category)
    except DuplicateKeyError:   # indeks unik `uq_kode2` — balapan dua penyimpan kode yang sama
        raise HTTPException(status_code=409, detail=f"Kode kategori “{kode2}” sudah dipakai kategori lain.") from None
    await audit(actor["name"], "category_created", "product", category["id"], category)
    return (await _with_counts([category]))[0]


@router.delete("/product-categories/{category_id}")
async def delete_category(category_id: str, request: Request) -> Dict[str, Any]:
    actor = await require_permission(request, "product", "delete")
    existing = await db.product_categories.find_one({"id": category_id}, {"_id": 0})
    if not existing:
        raise HTTPException(status_code=404, detail="Kategori tidak ditemukan")
    in_use = await db.products.count_documents({"category": existing.get("name")})
    if in_use > 0:
        raise HTTPException(
            status_code=409,
            detail=f"Kategori dipakai {in_use} produk — nonaktifkan tidak diizinkan. Pindahkan produk dulu.",
        )
    category = await db.product_categories.find_one_and_update(
        {"id": category_id},
        {"$set": {"status": "inactive", "updated_at": now_iso()}},
        projection={"_id": 0}, return_document=ReturnDocument.AFTER,
    )
    await audit(actor["name"], "category_deactivated", "product", category_id, category)
    return safe_doc(category)


@router.patch("/product-categories/{category_id}")
async def update_category(category_id: str, payload: GenericPatch, request: Request) -> Dict[str, Any]:
    actor = await require_permission(request, "product", "update")
    allowed = ["code", "kode2", "name", "base_unit", "description", "sort_order", "status"]
    data = {k: v for k, v in payload.data.items() if k in allowed}
    await master_status.periksa("product_categories", data, category_id)
    if "name" in data:
        data["name"] = (data["name"] or "").strip()
        if not data["name"]:
            raise HTTPException(status_code=400, detail="Nama kategori tidak boleh kosong")
        dup = await db.product_categories.find_one(
            {"name": data["name"], "id": {"$ne": category_id}}, {"_id": 0})
        if dup:
            raise HTTPException(status_code=409, detail="Nama kategori sudah digunakan")
    if "code" in data:
        data["code"] = (data["code"] or "").strip().upper()
    existing = await db.product_categories.find_one({"id": category_id}, {"_id": 0})
    if not existing:
        raise HTTPException(status_code=404, detail="Kategori tidak ditemukan")
    if "kode2" in data:   # KODE §5.1 — format → kunci sesudah dipakai → keunikan
        from services import kode_produk_service as _kode
        data["kode2"] = _kode.normalisasi_kode("kategori", data["kode2"])
        if data["kode2"] == str(existing.get("kode2") or ""):
            data.pop("kode2")
        else:
            # Periksa-lalu-tulis tidak atomik (kode bisa lahir di antaranya) — diterima: tindakan admin jarang.
            await _kode.kunci_bila_dipakai("kategori", category_id)
            await _kode.tolak_kode_ganda("kategori", data["kode2"], kecuali_id=category_id)
    from services import kategori_rujukan as _ruj
    berganti = bool(data.get("name")) and data["name"] != existing.get("name")
    if berganti:   # G1-F (SSOT-09) — pemakai nama yang tidak bisa ikut diganti → ditolak sebelum apa pun ditulis
        await _ruj.tolak_bila_bentrok(existing.get("name") or "", data["name"])
    # Klaim atomik SESUDAH validasi: rename kategori menyentuh product_categories + products
    # (update_many). Klik ganda / balapan → 409 SAGA_IN_PROGRESS, bukan dua rename beruntun.
    from services import atomic_claim as _saga
    await _saga.claim("product_categories", category_id, "category_update", actor=actor["name"],
                      precondition={"name": existing.get("name")})
    data["updated_at"] = now_iso()
    # KODE — kategori ditulis DULU (indeks unik `uq_kode2` bisa menolak), baru nama produk diganti: kode ganda tidak
    # pernah meninggalkan produk yang sudah berganti nama kategori.
    try:
        await db.product_categories.update_one({"id": category_id}, {"$set": data, **(
            {"$addToSet": {"nama_lama": existing.get("name")}} if berganti and existing.get("name") else {})})
    except DuplicateKeyError:   # balapan dua penyimpan kode yang sama
        await _saga.release("product_categories", category_id)
        raise HTTPException(status_code=409,
                            detail=f"Kode kategori “{data.get('kode2', '')}” sudah dipakai kategori lain.") from None
    except Exception:  # noqa: BLE001 — belum ada produk yang diubah: kunci dilepas
        await _saga.release("product_categories", category_id)
        raise
    try:
        if "name" in data:   # G1-F (SSOT-09) — semua pemakai nama; juga menyelesaikan perbaruan yang pernah terputus
            await _ruj.perbarui_rujukan(await db.product_categories.find_one({"id": category_id}, {"_id": 0}))
    except Exception as e:  # noqa: BLE001
        await _saga.mark_failed("product_categories", category_id, str(e))
        raise
    category = await db.product_categories.find_one_and_update(
        {"id": category_id}, _saga.finish_set({"updated_at": data["updated_at"]}),
        projection={"_id": 0}, return_document=ReturnDocument.AFTER,
    )
    await audit(actor["name"], "category_updated", "product", category_id, category)
    return (await _with_counts([category]))[0]
