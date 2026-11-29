"""Kain dasar — rujukan induk master data (mis. kain polos woven yang menjadi bahan printing)."""
from typing import Any, Dict

from db import db

FIELDS = ("base_fabric_template_id", "base_fabric_name", "base_fabric_sku_prefix")
EMPTY: Dict[str, Any] = {k: "" for k in FIELDS}


async def snapshot(template_id: Any, *, exclude_id: str = "") -> Dict[str, Any]:
    tid = str(template_id or "").strip()
    if not tid:
        return dict(EMPTY)
    if exclude_id and tid == exclude_id:
        raise ValueError("Kain dasar tidak boleh merujuk induk itu sendiri.")
    row = await db.product_templates.find_one({"id": tid}, {"_id": 0, "name": 1, "sku_prefix": 1, "status": 1})
    if not row or row.get("status") == "archived":
        raise ValueError("Kain dasar tidak ditemukan di master data atau sudah diarsipkan.")
    return {"base_fabric_template_id": tid, "base_fabric_name": row.get("name", ""),
            "base_fabric_sku_prefix": row.get("sku_prefix", "")}


def inherit(product: Dict[str, Any], parent: Dict[str, Any]) -> None:
    if not product.get("base_fabric_template_id") and parent.get("base_fabric_template_id"):
        for k in FIELDS:
            product[k] = parent.get(k, "")


# ─── G2-E (MK-3, keputusan pemilik O11-2) — kain dasar pengganti terdaftar ───────────────────────────────────────────
# "Satu artikel jadi boleh punya greige pengganti, asal terdaftar di master": daftar induk lain yang sah menjadi bahan
# artikel ini selain kain dasar utamanya. Disimpan di induk saja (satu sumber; varian membacanya dari induk). Dibaca
# `services/article_chain_service.leluhur` (rantai artikel).
ALT_IDS, ALT_SNAP = "base_fabric_alt_template_ids", "base_fabric_alts"
ALT_MAX = 10


async def alt_snapshot(ids: Any, *, exclude_id: str = "", main_id: str = "") -> Dict[str, Any]:
    """Validasi + potret nama kain dasar pengganti. Urutan dipertahankan, kembar dibuang."""
    seen = []
    for raw in ids or []:
        tid = str(raw or "").strip()
        if tid and tid not in seen:
            seen.append(tid)
    if len(seen) > ALT_MAX:
        raise ValueError(f"Kain dasar pengganti paling banyak {ALT_MAX} induk.")
    snaps = []
    for tid in seen:
        if exclude_id and tid == exclude_id:
            raise ValueError("Kain dasar pengganti tidak boleh merujuk induk itu sendiri.")
        if main_id and tid == main_id:
            raise ValueError("Induk itu sudah menjadi kain dasar utama — tidak perlu didaftarkan sebagai pengganti.")
        row = await db.product_templates.find_one({"id": tid}, {"_id": 0, "name": 1, "sku_prefix": 1, "status": 1})
        if not row:
            raise ValueError("Kain dasar pengganti tidak ditemukan di master data.")
        if row.get("status") == "archived":
            raise ValueError(f"Kain dasar pengganti {row.get('name') or tid} sudah diarsipkan.")
        snaps.append({"template_id": tid, "name": row.get("name", ""), "sku_prefix": row.get("sku_prefix", "")})
    return {ALT_IDS: seen, ALT_SNAP: snaps}
