"""L03 LN-030 — item Pesanan Khusus: multi-produk, sumber desain per item, redesign."""
from typing import Any, Dict, List, Optional

from db import db
from core_utils import new_id, now_iso

SOURCE_TYPES: Dict[str, str] = {
    "parent_product": "Induk produk (custom warna)",
    "approved_artwork": "Motif/artwork ACC (belum produk)",
    "customer_reference": "Referensi / desain pelanggan",
    "redesign": "Redesign dari artwork lama",
}
ORIGINS: Dict[str, str] = {"special_order": "Pesanan Khusus", "redesign": "Redesign"}
ARTWORK_USABLE = {"approved", "final_submitted", "active"}
ITEM_TYPES = ("printing", "labdip", "handfeel")


class ItemError(ValueError):
    pass


async def assert_artwork_usable(design_id: str, entity_id: str, customer_id: str = "") -> Dict[str, Any]:
    d = await db.design_gallery.find_one({"id": design_id}, {"_id": 0})
    if not d:
        raise ItemError("Artwork tidak ditemukan di Design Studio.")
    if entity_id and d.get("entity_id") and d["entity_id"] != entity_id:
        raise ItemError(f"Artwork {d.get('code') or design_id} milik badan usaha lain.")
    if (d.get("status") or "draft") not in ARTWORK_USABLE:
        raise ItemError(f"Artwork {d.get('code') or design_id} belum ACC — hanya artwork ACC yang bisa dipilih.")
    if d.get("on_hold"):
        h = d.get("hold") or {}
        raise ItemError(f"Artwork {d.get('code') or design_id} sedang HOLD"
                        + (f" ({h.get('reason')})" if h.get("reason") else "")
                        + " — hanya PIC Designer berwenang yang dapat melepasnya.")
    # UAT 24 Okt (P1.6) — desain customer label milik pelanggan LAIN tidak boleh dipakai pesanan khusus.
    if d.get("ownership") == "customer" and d.get("owner_customer_id") and customer_id             and d["owner_customer_id"] != customer_id:
        raise ItemError(f"Artwork {d.get('code') or design_id} adalah customer label milik "
                        f"{d.get('owner_customer_name') or 'pelanggan lain'} — tidak bisa dipakai pelanggan lain.")
    return d


async def _parent_of(item: Dict[str, Any]) -> Dict[str, str]:
    tid, pid = (item.get("source_template_id") or "").strip(), (item.get("source_product_id") or "").strip()
    if pid:
        p = await db.products.find_one({"id": pid}, {"_id": 0, "id": 1, "name": 1, "sku": 1, "template_id": 1})
        if not p:
            raise ItemError("Produk induk tidak ditemukan.")
        return {"source_product_id": p["id"], "source_template_id": p.get("template_id") or tid,
                "source_label": f"{p.get('sku') or ''} {p.get('name') or ''}".strip()}
    if tid:
        t = await db.product_templates.find_one({"id": tid}, {"_id": 0, "id": 1, "name": 1})
        if not t:
            raise ItemError("Induk produk tidak ditemukan.")
        return {"source_product_id": "", "source_template_id": t["id"], "source_label": t.get("name", "")}
    raise ItemError("Item bersumber induk produk wajib memilih induk/produk.")


SIFAT_KAIN = ("fabric_type", "gramasi", "lebar")


async def sifat_kain(item: Dict[str, Any]) -> Dict[str, Any]:
    """G6-A — jenis kain, gramasi, dan lebar (cm) dari kain dasar yang dipilih; yang kosong di masternya tidak ikut. Master
    menyimpan lebar dalam meter."""
    out: Dict[str, Any] = {}
    for koleksi, kunci in (("products", "source_product_id"), ("product_templates", "source_template_id")):
        dok = await db[koleksi].find_one({"id": item[kunci]}, {"_id": 0, **{k: 1 for k in SIFAT_KAIN}}) if item.get(kunci) else None
        for k in SIFAT_KAIN:
            if (dok or {}).get(k) and not out.get(k):
                out[k] = dok[k]
    if out.get("lebar") and float(out["lebar"]) <= 10:
        out["lebar"] = round(float(out["lebar"]) * 100, 1)
    return out


def lebar_pesanan(nilai: Any, di_mana: str) -> Optional[float]:
    """G3-C — lebar yang diminta, disimpan dalam cm; dibaca dan dibatasi lewat pintu yang sama dengan master produk."""
    from services.uom_service import lebar_isian
    try:
        return round(lebar_isian(nilai) * 100, 1) or None
    except ValueError as exc:
        raise ItemError(f"{di_mana}: {exc}") from exc


async def periksa_kunci_warna(sumber: Dict[str, Any], customer_id: str, di_mana: str) -> None:
    """S-12 — warna milik pelanggan lain butuh izin manajer (`color_lock_service`, aturan yang sama dengan R&D dan master barang).
    Kode Pustaka yang diketik sebagai nama warna ikut diperiksa."""
    from services import color_lock_service as kunci
    from services.special_order_brief import baris_warna
    for r in baris_warna(sumber):
        kode = [{"color_id": r["color_id"]}] if r.get("color_id") else [{"code": str(r[k])} for k in ("code", "name", "pantone_code") if r.get(k)]
        for k in kode:
            try:
                await kunci.assert_can_use(**k, target_customer_id=customer_id, context="pesanan khusus")
            except kunci.ColorLockError as exc:
                raise ItemError(f"{di_mana}: {exc}") from exc


async def periksa_kunci_pesanan(od: Dict[str, Any]) -> None:
    """Semua warna satu pesanan yang sudah tersimpan (spesifikasi dan barang yang masih berjalan)."""
    cid = od.get("customer_id") or ""
    await periksa_kunci_warna(od.get("spec") or {}, cid, "Spesifikasi")
    for n, i in enumerate(od.get("items") or [], start=1):
        if is_active_item(i):
            await periksa_kunci_warna(i, cid, f"Item {i.get('line_no') or n}")


async def rapikan_warna(sumber: Dict[str, Any], types: List[str], di_mana: str, customer_id: str) -> Dict[str, Any]:
    """G1-A — warna yang diminta pada satu item (atau spesifikasi pesanan): warna Pustaka (`color_id`) dan/atau warna bebas
    (`{name, hex, pantone_code, note}`). Hasil: `color_targets[]` terpotret + `color_id` = warna Pustaka pertama."""
    from services.color_service import warna_target
    from services.special_order_brief import baris_warna
    out: List[Dict[str, Any]] = []
    for r in baris_warna(sumber):
        try:
            w = await warna_target(r)
        except ValueError as exc:
            raise ItemError(f"{di_mana}: {exc}") from exc
        if w and w not in out:
            out.append(w)
    await periksa_kunci_warna({"color_targets": out}, customer_id, di_mana)
    if "labdip" in types and len(out) > 1:
        raise ItemError(f"{di_mana}: labdip hanya untuk satu warna — tambahkan item lain untuk warna berikutnya.")
    return {"color_targets": out, "color_id": next((w["color_id"] for w in out if w["color_id"]), "")}


CLIENT_SOURCES = ("parent_product", "approved_artwork", "customer_reference")


async def build_items(raw: List[Dict[str, Any]], entity_id: str, customer_id: str = "") -> List[Dict[str, Any]]:
    """Validasi & normalisasi item. Tidak membuat produk apa pun (artwork ACC dipakai apa adanya).
    Sumber `redesign` hanya lahir dari POST /special-orders/{id}/redesign."""
    out: List[Dict[str, Any]] = []
    for i, r in enumerate(raw, start=1):
        st = (r.get("source_type") or "").strip()
        if st not in CLIENT_SOURCES:
            raise ItemError(f"Item {i}: sumber harus salah satu dari {', '.join(CLIENT_SOURCES)}. "
                            "Redesign dibuat lewat tombol 'Ubah motif' pada pesanan asal.")
        qty = float(r.get("quantity") or 0)
        if qty <= 0:
            raise ItemError(f"Item {i}: jumlah wajib > 0.")
        types = [t for t in (r.get("request_types") or []) if t in ITEM_TYPES]
        if not types:
            raise ItemError(f"Item {i}: pilih minimal satu jenis uji/permintaan (printing/labdip/handfeel).")
        item: Dict[str, Any] = {
            "id": new_id("soi"), "line_no": i, "source_type": st, "source_type_label": SOURCE_TYPES[st],
            "description": (r.get("description") or "").strip() or f"Item {i}",
            "request_types": types, "quantity": qty, "unit": r.get("unit") or "meter",
            "target_price": float(r.get("target_price") or 0), **await rapikan_warna(r, types, f"Item {i}", customer_id),
            "fabric_type": (r.get("fabric_type") or "").strip().lower(), "gramasi": r.get("gramasi"),
            "lebar": lebar_pesanan(r.get("lebar"), f"Item {i}"),
            "notes": (r.get("notes") or "").strip(), "source_product_id": "", "source_template_id": "",
            "source_design_id": "", "source_design_code": "", "source_label": "",
            "design_request_id": "", "sample_ids": [],
        }
        if st == "parent_product":
            item.update(await _parent_of(r))
        elif st == "approved_artwork":
            did = (r.get("source_design_id") or "").strip()
            if not did:
                raise ItemError(f"Item {i}: pilih artwork sumber.")
            d = await assert_artwork_usable(did, entity_id, customer_id)
            # G6-A — motif jadi di atas kain dasar yang sudah dipilih: kainnya ikut ke R&D dan dasar harga.
            kain = await _parent_of(r) if (r.get("source_template_id") or r.get("source_product_id")) else {}
            item.update({**kain, "source_design_id": d["id"], "source_design_code": d.get("code", ""),
                         "source_label": " · ".join(x for x in (f"{d.get('code') or ''} {d.get('title') or ''}".strip(),
                                                                kain.get("source_label", "")) if x)})
        item.update(await sifat_kain(item))   # G6-A — kain dasar yang menentukan; isian form hanya melengkapi yang kosong
        item["subtotal"] = round(qty * item["target_price"], 2)
        out.append(item)
    return out


def items_of(od: Dict[str, Any]) -> List[Dict[str, Any]]:
    return list(od.get("items") or [])


# FE-01 lanjutan — keputusan owner 2026-10-21: item OD dapat dibatalkan SATU PER SATU. Item batal
# tidak dihapus (jejak & alasannya tetap), tetapi tidak lagi ikut harga, pengadaan, ACC, maupun SO.
ITEM_CANCELLED = "cancelled"


def is_active_item(item: Dict[str, Any]) -> bool:
    return (item or {}).get("status") != ITEM_CANCELLED


def active_items(od: Dict[str, Any]) -> List[Dict[str, Any]]:
    return [i for i in od.get("items") or [] if is_active_item(i)]


async def _design_of_request(req_id: str) -> Dict[str, Any]:
    req = await db.design_requests.find_one({"id": req_id}, {"_id": 0, "design_id": 1, "gallery_ids": 1}) if req_id else None
    ids = ([req.get("design_id")] if (req or {}).get("design_id") else []) + list(reversed((req or {}).get("gallery_ids") or []))
    for gid in ids:
        d = await db.design_gallery.find_one({"id": gid}, {"_id": 0})
        if d:
            return d
    return {}


async def artwork_of(od: Dict[str, Any], item_id: str = "") -> tuple:
    """Item + artwork lamanya (sumber artwork atau hasil permintaan desain) untuk redesign."""
    items = items_of(od)
    if items:
        item = next((i for i in items if i.get("id") == item_id), None) if item_id else (items[0] if len(items) == 1 else None)
        if not item:
            raise ItemError("Pilih item yang motifnya akan diubah.")
    else:
        item = {"id": "", "description": (od.get("custom_item") or {}).get("description", ""),
                **{k: (od.get("custom_item") or {}).get(k) for k in ("quantity", "unit", "target_price")},
                "design_request_id": od.get("design_request_id", "")}
    design: Dict[str, Any] = {}
    if item.get("source_design_id"):
        design = await db.design_gallery.find_one({"id": item["source_design_id"]}, {"_id": 0}) or {}
    if not design:
        design = await _design_of_request(item.get("design_request_id") or "")
    if not design:
        raise ItemError("Item ini belum punya artwork — redesign hanya untuk item yang sudah punya artwork.")
    return item, design


async def item_chain(od: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Rantai per item: permintaan desain + sample yang membawa `special_order_item_id`."""
    samples: Dict[str, List[Dict[str, Any]]] = {}
    async for s in db.md_samples.find({"special_order_id": od["id"]},
                                      {"_id": 0, "id": 1, "number": 1, "status": 1, "sample_types": 1,
                                       "special_order_item_id": 1, "design_id": 1, "created_at": 1}):
        samples.setdefault(s.get("special_order_item_id") or "", []).append(s)
    req_ids = [i.get("design_request_id") for i in items_of(od) if i.get("design_request_id")]
    reqs = {r["id"]: r async for r in db.design_requests.find(
        {"id": {"$in": req_ids}}, {"_id": 0, "id": 1, "number": 1, "status": 1, "design_id": 1, "gallery_ids": 1})}
    out = []
    for i in items_of(od):
        out.append({**i, "design_request": reqs.get(i.get("design_request_id") or ""),
                    "samples": sorted(samples.get(i["id"], []), key=lambda s: s.get("created_at") or ""),
                    "can_redesign": bool(i.get("source_design_id") or (reqs.get(i.get("design_request_id") or "") or {}).get("gallery_ids"))})
    return out


async def set_item_links(od_id: str, item_id: str, design_request_id: str = "", sample_id: str = "") -> None:
    upd: Dict[str, Any] = {"$set": {"updated_at": now_iso()}}
    if design_request_id:
        upd["$set"]["items.$.design_request_id"] = design_request_id
    if sample_id:
        upd["$addToSet"] = {"items.$.sample_ids": sample_id}
    await db.special_orders.update_one({"id": od_id, "items.id": item_id}, upd)
