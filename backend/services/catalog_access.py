"""Pagar bersama template, SKU, media dan relasi R&D. Produk tetap SHARED."""
from fastapi import HTTPException
from db import db
from core_utils import strip_cost_fields
from services import catatan_artikel, line_scope, product_exclusivity


def visible_query(actor, query=None):
    if not actor:
        raise HTTPException(401, "Sesi diperlukan.")
    return line_scope.narrow(line_scope._merge(query or {}, product_exclusivity.visibility_query(actor)), actor)


async def product_for(actor, product_id):
    row = await db.products.find_one(visible_query(actor, {"id": product_id}), {"_id": 0})
    if not row:
        raise HTTPException(404, "Produk tidak ditemukan.")
    return row


def public_product(product, actor, *, manage=False):
    out = catatan_artikel.untuk_layar(strip_cost_fields(dict(product), actor.get("role")), manage=manage)   # INV-PRODUK-01
    out.pop("saga_lock", None)
    media = [dict(m) for m in out.get("media", []) if not m.get("deleted") and (manage or m.get("status") == "approved")]
    for m in media:
        m.pop("path", None)
        m['is_ai'] = bool(m.get('ai'))
        if not manage:
            for key in ("ai", "source", "created_by", "reviewed_by"):
                m.pop(key, None)
    out["media"] = sorted(media, key=lambda m: (m.get("sort_order", 0), m.get("id", "")))
    if not manage:
        for key in ("owner_sales_ids", "spec_id", "design_id", "design_version", "source_special_order_id"):
            out.pop(key, None)
    return out


async def template_for(actor, template_id, *, manage=False, pustaka=None):
    """`pustaka` = Pustaka Warna yang sudah dibaca pemanggil (`warna_varian.pustaka`), supaya daftar induk membacanya sekali."""
    template = await db.product_templates.find_one(visible_query(actor, {"id": template_id}), {"_id": 0})
    if not template:
        raise HTTPException(404, "Induk produk tidak ditemukan.")
    children = await db.products.find(visible_query(actor, {"template_id": template_id}), {"_id": 0}).sort("sku", 1).to_list(10000)
    if not children and not manage:
        raise HTTPException(404, "Induk produk tidak ditemukan.")
    from services.warna_varian import pasang_warna
    await pasang_warna(children, pustaka)
    return susun_induk(template, children, actor, manage=manage, tersembunyi=await sumbu_tersembunyi(actor, manage))


async def sumbu_tersembunyi(actor, manage=False):
    """Atribut pembeda varian yang tidak dikirim kepada pelaku ini. Yang mengubah produk tetap menerimanya: pilihannya disimpan ulang."""
    from services import field_visibility
    return frozenset() if manage or not actor else frozenset(await field_visibility.hidden_for_user(actor))


async def jumlah_tampak(per_induk, actor):
    """{induk: banyaknya baris varian yang dilihat pelaku}. Bagi yang tidak melihat mutu dan asal, varian yang tampak kembar satu baris: cermin
    `mergeHiddenTwins` (`frontend/src/utils/variants.js`), dihitung dari isi yang sudah disamarkan sehingga daftarnya sama dengan rinciannya."""
    import json
    from services import field_visibility as fv
    tersembunyi = await fv.hidden_for_user(actor) if actor else set()
    if not tersembunyi:
        return {tid: len(ps) for tid, ps in per_induk.items()}
    semua = [p for ps in per_induk.values() for p in ps]
    await fv.ensure_product_grades(semua, tersembunyi)
    baris = {}
    for asli, p in zip(semua, fv.redact(semua, tersembunyi)):
        sendiri = p.get("grade") or p.get("origin")
        kunci = asli["id"] if sendiri else (json.dumps(p.get("variant_attrs") or {}, sort_keys=True), p.get("color") or "", p.get("name") or "", p.get("versi_pemasok") or 0)
        baris.setdefault(asli["template_id"], set()).add(kunci)
    return {tid: len(baris.get(tid, ())) for tid in per_induk}


def susun_induk(template, children, actor, *, manage=False, tersembunyi=frozenset()):
    """Induk + varian terlihat seperti yang dikirim ke layar (dipakai `template_for` dan daftar induk massal, G5-D)."""
    out = public_product(template, actor, manage=manage)
    out['variants'] = [public_product(p, actor, manage=manage) for p in children]
    out['variant_count'] = len(children)
    # Opsi milik SKU yang tidak terlihat tidak boleh bocor melalui metadata induk.
    if not manage:
        out['axes'] = [{**a, 'options': [o for o in a.get('options', []) if any(
            (p.get('variant_options') or {}).get(a['key']) == o['code'] or
            str((p.get('variant_attrs') or {}).get(a['key'], p.get(a['key'], ''))) == str(o['label']) for p in children)]} for a in out.get('axes', []) if a.get('key') not in tersembunyi]
    return out