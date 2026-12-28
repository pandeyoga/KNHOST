"""Satu induk, SKU tetap: jalur bersama untuk seluruh penulis produk.

Mongo standalone: claims serialize family changes; unique indexes close races.
Never infer a legacy family from a similar name. No transaction ID is replaced.
"""
import hashlib
from contextlib import asynccontextmanager
from fastapi import HTTPException
from pymongo.errors import DuplicateKeyError
from db import db
from core_utils import now_iso, safe_doc, new_id
from services import atomic_claim, catalog_rules, rnd_gate


def family_name(product):
    return str(product.get("name") or product.get("sku") or "Produk").strip()


def canonical_color(product):
    return str((product.get("variant_attrs") or {}).get("color") or product.get("color") or product.get("color_name") or "Natural")


def color_code_for(color):
    words = str(color).split()
    return ((words[0][:2] + words[1][:1]) if len(words) > 1 else (words[0][:3] if words else "STD")).upper()


def variant_sku(parent, color, grade="A"):
    return f"{parent.get('sku_prefix') or 'PRD'}-{color_code_for(color)}" + (f"-{grade.upper()}" if grade != "A" else "")


def variant_attrs(product):
    attrs = dict(product.get("variant_attrs") or {})
    if not attrs:
        attrs = {"color": canonical_color(product), "grade": product.get("grade") or "A"}
        if product.get("lebar"):
            attrs["lebar"] = str(product["lebar"])
    return attrs


def variant_label(attrs):
    return " · ".join(str(v) for v in attrs.values()) or "Standar"


async def ensure_indexes():
    await db.products.create_index("sku", unique=True, name="uniq_sku")
    await db.product_templates.create_index("id", unique=True, name="catalog_parent_id")
    # VP-1 — satu kode artikel pendek = satu artikel (`kode_baru` hanya ada di artikel berkode pendek).
    await db.product_templates.create_index("sku_prefix", unique=True, partialFilterExpression={"kode_baru": True}, name="uq_kode_artikel")
    await db.products.create_index("kelompok_jual", partialFilterExpression={"kelompok_jual": {"$type": "string"}}, name="ix_kelompok_jual")
    await db.products.create_index([("template_id", 1), ("variant_key", 1)], unique=True,
                                  partialFilterExpression={"catalog_version": 2}, name="catalog_combination_v2")


async def parent_from_product(product, actor="System"):
    """Additive fallback for legacy/single-SKU/MTO/orphan repair; stable ID, no name merging. KODE — produk biasa BARU
    tidak lagi lewat sini (POST /products & impor wajib induk artikel berkode baru); induk cadangan ini berformat lama."""
    tid = "ptpl_" + hashlib.sha256(product["id"].encode()).hexdigest()[:20]
    fields = ("category", "fabric_type", "motif", "stage", "description", "base_unit", "gramasi", "lebar", "supplier", "yarn_count", "yarn_count_system", "line_code", "exclusivity", "owner_sales_ids")
    doc = {k: product[k] for k in fields if k in product}
    doc.update(id=tid, name=family_name(product), sku_prefix=product.get("sku", ""),
               base_price=product.get("price", 0), image=product.get("image", ""), axes=[],
               status="active", legacy_parent=True, created_by=actor, created_at=now_iso(), updated_at=now_iso())
    await db.product_templates.update_one({"id": tid}, {"$setOnInsert": doc}, upsert=True)
    return await db.product_templates.find_one({"id": tid}, {"_id": 0})


@asynccontextmanager
async def family_lock(template_id, action="catalog_write", actor=""):
    await atomic_claim.claim("product_templates", template_id, action, actor=actor)
    try:
        yield
    finally:
        current = await db.product_templates.find_one({'id': template_id}, {'_id': 0, 'saga_lock': 1}) or {}
        if not (current.get('saga_lock') or {}).get('failed_at'):
            await atomic_claim.release("product_templates", template_id)


#: Nama sehari-hari field identitas yang wajib sama dengan induk (pesan penolakan).
NAMA_IDENTITAS = {"fabric_type": "Jenis kain", "base_unit": "Satuan", "stage": "Tahap"}


async def prepare(product, actor="System", *, allow_orphan_repair=False, opsi_baru=None):
    """`opsi_baru` (G1-H X1-05) = nilai sumbu yang AKAN ditambahkan ke induk: ikut diperiksa tanpa ditulis lebih dulu."""
    tid = str(product.get("template_id") or "").strip()
    parent = await db.product_templates.find_one({"id": tid}, {"_id": 0}) if tid else None
    if tid and not parent and not allow_orphan_repair:
        raise HTTPException(400, "Induk produk tidak ditemukan. Pilih induk yang masih aktif.")
    if not parent:
        parent = await parent_from_product(product, actor)
    if parent.get("status") != "active":
        raise HTTPException(409, "Induk produk sudah diarsipkan.")
    if opsi_baru:
        parent = {**parent, "axes": [{**a, "options": [*(a.get("options") or []), opsi_baru[a["key"]]]}
                                     if a.get("key") in opsi_baru else a for a in parent.get("axes") or []]}
    for field in ("fabric_type", "base_unit", "stage"):
        if parent.get(field) and product.get(field) and parent[field] != product[field]:
            raise HTTPException(400, f"{NAMA_IDENTITAS[field]} barang ini ({product[field]}) harus sama dengan induknya "
                                     f"({parent[field]}).")
    product["template_id"] = parent["id"]
    product["template_name"] = parent["name"]
    if parent.get('line_code'):
        if product.get('line_code') and product['line_code'] != parent['line_code']:
            raise HTTPException(400, 'Lini SKU harus sesuai induknya.')
        product['line_code'] = parent['line_code']
    if parent.get('exclusivity') == 'sales_tertentu':
        parent_owners = set(parent.get('owner_sales_ids') or [])
        owners = set(product.get('owner_sales_ids') or []) if product.get('exclusivity') == 'sales_tertentu' else parent_owners
        owners &= parent_owners
        if not owners:
            raise HTTPException(400, 'Pemilik SKU harus termasuk pemilik induk eksklusif.')
        product['exclusivity'] = 'sales_tertentu'
        product['owner_sales_ids'] = sorted(owners)
    from services import base_fabric
    if product.get("base_fabric_template_id"):
        try:
            product.update(await base_fabric.snapshot(product["base_fabric_template_id"], exclude_id=parent["id"]))
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc
    else:
        base_fabric.inherit(product, parent)
    if parent.get("design_id") and not product.get("design_id"):
        product["design_id"] = parent["design_id"]   # UAT 24 Okt (P1.2/P6.1) — desain induk diwarisi varian
    from services import varian_pemasok_service as vps
    if not parent.get("axes"):
        product["variant_attrs"] = variant_attrs(product)
        product["variant_options"] = {k: v for k, v in (product.get("variant_options") or {}).items() if k == vps.SUMBU_PEMASOK} \
            if vps.pemasok_di_varian(parent) else {}
    if vps.pemasok_di_varian(parent):   # VP-1 — pemasok varian dipasang sebelum kombinasinya dihitung
        await vps.siapkan(parent, product)
    try:
        catalog_rules.combination(parent, product)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    product["catalog_version"] = 2
    return parent


async def check_duplicate(product):
    others = await db.products.find({"template_id": product["template_id"], "id": {"$ne": product["id"]}}, {"_id": 0}).to_list(10000)
    for other in others:
        same = other.get("variant_key") == product["variant_key"]
        if not same and not other.get("variant_key"):
            parent = await db.product_templates.find_one({"id": product["template_id"]}, {"_id": 0})
            try:
                catalog_rules.combination(parent, other)
                same = other.get("variant_key") == product["variant_key"]
            except ValueError:
                same = False
        if same:
            raise HTTPException(409, f"Kombinasi sudah dimiliki SKU {other.get('sku')}. Gunakan SKU tersebut.")


def _jaga_identitas_kode(doc, parent, existing):
    """KODE — kode varian format baru = induk + nomor warna + grade, dan kode tidak berubah sesudah dibuat. Jadi varian
    berkode baru tidak boleh pindah induk, berganti warna, atau berganti grade (409 `IDENTITAS_VARIAN_TETAP`: buat varian
    baru). Keluarga berkode baru hanya berisi kode dari penyusun: SKU lain tidak bisa ditautkan ke induk berkode baru
    (400 `KODE_INDUK_BEDA`; SKU lama diganti kodenya lewat alat ganti kode)."""
    if not existing:
        return
    from services import kode_produk_service as kps
    from services.product_template_service import induk_kode_baru
    lama = kps.urai_kode(str(existing.get("sku") or ""))
    if lama and lama["warna"]:
        warna_lama = (existing.get("variant_options") or {}).get("color")
        berubah = []
        if doc.get("template_id") != existing.get("template_id"):
            berubah.append("induk")
        if warna_lama is not None and (doc.get("variant_options") or {}).get("color") != warna_lama:
            berubah.append("warna")
        if str(doc.get("grade") or "A").strip().upper() != (lama["grade"] or "A"):
            berubah.append("grade")
        if berubah:
            raise HTTPException(409, {"code": "IDENTITAS_VARIAN_TETAP", "message": (
                f"Kode {existing['sku']} terikat pada {' & '.join(berubah)} varian ini, jadi {' & '.join(berubah)} tidak "
                "bisa diganti sesudah kode terbit. Buat varian baru dari induknya.")})
    if induk_kode_baru(parent) and not str(existing.get("sku") or "").startswith(f"{parent['sku_prefix']}-"):
        raise HTTPException(400, {"code": "KODE_INDUK_BEDA", "message": (
            f"SKU {existing.get('sku')} bukan kode artikel {parent['sku_prefix']}; SKU lain tidak bisa ditautkan ke induk "
            "berkode baru. Ganti kode SKU lama lewat alat ganti kode produk, atau buat varian baru di induk ini.")})


async def periksa_ubahan(product, existing):
    """G2-D — pemeriksaan `save_product` atas ubahan SKU yang sudah ada TANPA menulis (pratinjau impor) → dokumen jadinya."""
    from services import varian_pemasok_service as vps
    doc = dict(product)
    vps.bawa(doc, existing)
    if existing.get("saga_lock"):
        raise HTTPException(409, "SKU sedang diproses. Tunggu sebelum mengubah identitasnya.")
    for field in ("price", "harga_pokok", "gramasi", "lebar", "kg_per_meter"):
        if doc.get(field) is not None:
            doc[field] = catalog_rules.finite_number(doc[field], field)
    if doc.get("template_id"):   # tanpa induk: induknya baru dibuat saat disimpan, belum ada yang bisa bentrok
        parent = await prepare(doc)
        _jaga_identitas_kode(doc, parent, existing)
        await check_duplicate(doc)
    return doc


async def save_product(product, *, actor="System", existing=None, entity_id="", strict=True):
    from services import varian_pemasok_service as vps
    doc = dict(product)
    doc.pop("_id", None); doc.pop("saga_lock", None)
    vps.bawa(doc, existing)
    if not doc.get("id"):
        doc["id"] = new_id("prod")
    if not doc.get("lifecycle"):
        doc["lifecycle"] = await rnd_gate.default_new_lifecycle(entity_id)
    doc["updated_at"] = now_iso()
    if not existing:
        doc["created_at"] = now_iso()
    else:
        doc['created_at'] = existing.get('created_at', doc.get('created_at'))
        if existing.get('saga_lock'):
            raise HTTPException(409, 'SKU sedang diproses. Tunggu sebelum mengubah identitasnya.')
    if doc.get("color_code") and (not existing or existing.get("color_code") != doc.get("color_code")
                                  or (existing.get("exclusive_customer_id") or "") != (doc.get("exclusive_customer_id") or "")):
        from services import color_lock_service as _lock
        try:
            await _lock.assert_can_use(code=doc["color_code"], target_customer_id=doc.get("exclusive_customer_id") or "",
                                       context=f"produk {doc.get('sku', '')}")
        except _lock.ColorLockError as exc:
            raise HTTPException(409, str(exc))
    parent = await prepare(doc, actor)
    _jaga_identitas_kode(doc, parent, existing)
    from services import product_template_service as pts
    async with family_lock(parent["id"], actor=actor):
        # Revalidate after claim: editor/archive cannot change parent between check and write.
        parent = await prepare(doc, actor)
        for field in ('price', 'harga_pokok', 'hpp_perkiraan', 'gramasi', 'lebar', 'kg_per_meter'):
            if doc.get(field) is not None:
                doc[field] = catalog_rules.finite_number(doc[field], field)
        if strict:
            import domain_registry as dr
            dr.apply_normalization(doc)
            checked = dr.validate_product(doc, existing or {"lebar": parent.get("lebar")})
            if checked['errors']:
                raise HTTPException(400, ' '.join(checked['errors']))
            alasan = [*(rnd_gate.alasan_menunggu_harga(existing) if existing else []), *checked['needs_review_reasons']]   # PG-085 — dilepas lewat harganya
            doc.update(needs_review=bool(alasan), needs_review_reasons=alasan)
        await check_duplicate(doc)
        # KODE (satu pintu) — SKU baru di induk berkode baru SELALU dari penyusun kode (isian `sku` pemanggil tidak
        # dipakai), sesudah semua validasi, di dalam kunci induk; kategori, pemasok & asal diwarisi dari induk.
        kode_baru = not existing and pts.induk_kode_baru(parent)
        if kode_baru:
            doc.update(pts.warisan_kode(parent))
            if vps.pemasok_di_varian(parent):
                await vps.daftarkan(parent, doc)
            await pts.tetapkan_kode_varian(parent, [doc])
        if doc.get("sku") and (not existing or existing.get("sku") != doc.get("sku")):
            # KODE (Task 4) — kode lama produk yang sudah diganti kodenya tetap menunjuk produk itu (cari/lookup/impor):
            # tidak boleh lahir lagi sebagai SKU produk lain.
            from services import kode_produk_service as kps
            lama = await kps.pemilik_kode_lama(doc["sku"], kecuali_id=doc["id"])
            if lama:
                raise HTTPException(409, {"code": "SKU_KODE_LAMA", "message": kps.pesan_kode_lama(doc["sku"], lama)})
        for percobaan in range(3):
            try:
                if existing:
                    # Optimistic concurrency for SKU edits; do not replace concurrent media changes.
                    fields = {k: v for k, v in doc.items() if k not in {"media", "media_revision", "saga_lock"}}
                    match = {"id": doc["id"], "updated_at": existing.get("updated_at"), 'saga_lock': {'$exists': False}}
                    res = await db.products.update_one(match, {"$set": fields})
                    if not res.matched_count:   # P1-C — diubah orang lain di antara baca dan tulis: sebut isian dan orangnya
                        from services import simpan_usang
                        kini = await db.products.find_one({"id": doc["id"]}, {"_id": 0}) or {}
                        await simpan_usang.tolak_bila_berubah(kini, existing, [k for k in fields if fields[k] != existing.get(k)])
                        raise HTTPException(409, "Produk berubah. Muat ulang sebelum menyimpan.")
                else:
                    await db.products.insert_one(dict(doc))
                break
            except DuplicateKeyError as exc:
                # KODE — SKU susunan sudah dimiliki produk lain → nomor warna berikutnya (maks. 3 percobaan).
                if kode_baru and percobaan < 2 and await pts.sku_bentrok([doc]):
                    await pts.ulang_kode_varian(parent, [doc])
                    continue
                raise HTTPException(409, "SKU atau kombinasi varian sudah digunakan.") from exc
    if doc.get("design_id"):
        # UAT 24 Okt (P1.2/P6.1) — SKU ber-desain: kode/kategori/tag & kepemilikan desain tersalin saat lahir.
        from services import design_ownership_service as _own
        await _own.sync_products(doc["design_id"])
    return safe_doc(await db.products.find_one({"id": doc["id"]}, {"_id": 0}))


async def ensure_parent(product, actor="System"):
    doc = dict(product)
    parent = await prepare(doc, actor, allow_orphan_repair=True)
    await check_duplicate(doc)
    fields = {k: doc[k] for k in ("template_id", "template_name", "variant_attrs", "variant_options", "variant_key", "variant_label", "catalog_version")}
    await db.products.update_one({"id": doc["id"]}, {"$set": fields})
    product.update(fields)
    return parent


async def count_orphans():
    live = set(await db.product_templates.distinct("id"))
    return await db.products.count_documents({"template_id": {"$nin": list(live)}})


async def resolve_orphans(actor="System", dry_run=False):
    live = set(await db.product_templates.distinct("id"))
    fixed, conflicts = 0, []
    async for product in db.products.find({}, {"_id": 0}):
        if product.get("template_id") in live and product.get("catalog_version") == 2:
            continue
        if dry_run:
            fixed += 1
            continue
        try:
            await ensure_parent(product, actor)
            fixed += 1
        except (HTTPException, ValueError, DuplicateKeyError) as exc:
            conflicts.append({"sku": product.get("sku"), "reason": str(getattr(exc, "detail", exc))})
    return {"products_linked": fixed, "dry_run": dry_run, "conflicts": conflicts, "orphans_left": await count_orphans()}


async def family_summary(template_id, actor, ctx, manage=False):
    from services.catalog_access import template_for
    tpl = await template_for(actor, template_id, manage=manage)
    variants = tpl.pop("variants")
    # FIX-2 (B3a STK-1, P0) — dulu menjumlah `b.get('available')`/`b.get('reserved')` yang TIDAK ADA di saldo
    # (field sebenarnya `available_qty`/`reserved_qty`) → 17/17 varian selalu 0; `rolls` menghitung roll segala status
    # (termasuk terkirim/subcon). Kini SATU layanan (`stock_figures`): Tersedia = definisi tunggal K-04 di cakupan daftar
    # (PT aktif / mode gabungan × lokasi kerja), Dipesan = dipesan + dialokasikan, roll = roll tersedia; ditambah dua
    # angka {LOKAL, GLOBAL} per varian.
    from entity_scope import resolve_scope_ids
    from services import stock_figures as _sf
    ids = [v["id"] for v in variants if v.get("id")]
    segs = await _sf.segments(ids)
    owners = set(resolve_scope_ids(ctx))
    loc = getattr(ctx, "warehouse_ids", None)
    scope = await _sf.viewer_scope(ctx)
    figs = await _sf.angka_artikel(ids, scope, segs)
    rows = []
    for v in variants:
        mine = [x for x in segs if x["product_id"] == v["id"] and x["owner_entity_id"] in owners
                and (loc is None or x["warehouse_id"] in loc)]
        t = _sf.sum_segments(mine)
        v['available'] = t["available_qty"]
        v['reserved'] = round(t["reserved_qty"] + t["committed_qty"] + t["picked_qty"] + t["packed_qty"], 2)
        v['rolls'] = int(t["available_rolls"])
        v['on_hand'] = round(t["on_hand_qty"], 2)
        v['stock_figures'] = figs.get(v["id"])
        rows.append(v)
    # M28 (pemilik 16 Nov: "apakah master produk menyimpan HPP?") — HPP yang ditampilkan = HITUNGAN stok (rata-rata
    # tertimbang biaya roll hidup, `costing_service`), bukan `harga_pokok` manual. Per varian + induk (tertimbang qty
    # berbiaya). Field biaya dibuang router untuk peran tanpa izin HPP (`strip_cost_fields`).
    hpp_val = hpp_qty = 0.0
    try:
        from services.costing_service import wac_for_products
        wac = await wac_for_products(rows)
    except Exception:  # noqa: BLE001 — ringkasan stok tetap tampil walau HPP gagal dihitung
        wac = {}
    for v in rows:
        w = wac.get(v["id"]) or {}
        v["hpp"] = w.get("wac")
        v["hpp_source"] = w.get("source", "")
        v["hpp_qty_costed"] = w.get("qty_costed", 0)
        if w.get("source") in ("roll", "roll_partial") and float(w.get("qty_costed") or 0) > 0:
            hpp_val += float(w["wac"] or 0) * float(w["qty_costed"])
            hpp_qty += float(w["qty_costed"])
    family_hpp = round(hpp_val / hpp_qty, 2) if hpp_qty > 0 else None
    # Quantity totals must never add kg and meter. Family base_unit is enforced.
    return {"template": tpl, "variants": rows, "scope": _sf.scope_public(scope), "totals": {"variants": len(rows), "available": round(sum(v['available'] for v in rows), 2), "reserved": round(sum(v['reserved'] for v in rows), 2), "rolls": sum(v['rolls'] for v in rows),
                                                         "hpp": family_hpp, "hpp_source": "roll" if family_hpp is not None else "none",
                                                         "hpp_qty_costed": round(hpp_qty, 2)}}