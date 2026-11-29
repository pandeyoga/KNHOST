"""G2-E (MK-3) — rantai artikel teratur: benang A → greige A → PFD/PFP A → jadi A.

Keputusan pemilik 29 Nov 2026 (§O11, `docs/keputusan/2026-11-29_DAFTAR_PERTANYAAN_TERBUKA.md`):
  * O11-1 — "A yang sama" = satu keluarga lewat isian **kain dasar** di master: induk tahap lanjut menunjuk induk tahap
    sebelumnya (`base_fabric_template_id`), jadi ← PFD/PFP ← greige ← benang.
  * O11-2 — satu greige boleh menjadi beberapa artikel jadi (banyak induk boleh menunjuk satu kain dasar); satu artikel
    jadi boleh punya greige pengganti **asal terdaftar di master** (`base_fabric_alt_template_ids` di induk).
  * O11-3 — SPK yang menyimpang dari rute boleh dengan alasan + izin khusus (`makloon_order.deviate_route`), tercatat.
  * O11-4 — produk lama tanpa tahap/kain dasar dilengkapi MD dulu; sistem menyiapkan daftar yang belum lengkap.

Satu tempat untuk semua aturan rantai; dipakai Rute Produk (`product_route_service.validate`), SPK
(`makloon_order_service.create_makloon_order`), pratinjau Wizard, daftar "Data rantai artikel", dan skrip lapor.
Penegakan diatur pengaturan `makloon.rantai_artikel` (off | warn | block, bawaan off = perilaku sebelum paket ini) dan
`makloon.tolak_produk_tanpa_tahap` (bawaan mati).
"""
from typing import Any, Dict, Iterable, List, Optional, Set

import domain_registry as dr
from db import db

KUNCI_MODE = "makloon.rantai_artikel"
KUNCI_TANPA_TAHAP = "makloon.tolak_produk_tanpa_tahap"
MODES = ("off", "warn", "block")
#: Batas kedalaman penelusuran kain dasar (benang → greige → PFD/PFP → jadi = 3; ruang untuk tahap tambahan).
_MAKS_TINGKAT = 8


async def mode(entity_id: str) -> str:
    """Mode penegakan rantai artikel untuk satu PT (`off` bila nilai tersimpan tidak dikenal)."""
    from services import config_resolver
    import config_registry
    try:
        v = await config_resolver.value_of(KUNCI_MODE, {"entity_id": entity_id or ""})
    except Exception:  # noqa: BLE001 — galat baca → bawaan registri (KF-06), bukan nilai cadangan lain
        v = config_registry.require(KUNCI_MODE)["default"]
    return v if v in MODES else "off"


async def tolak_tanpa_tahap(entity_id: str) -> bool:
    """N11-03 — SPK berbahan/berhasil produk tanpa tahap ditolak (pengaturan per PT, bawaan mati)."""
    from services import config_resolver
    import config_registry
    try:
        return bool(await config_resolver.value_of(KUNCI_TANPA_TAHAP, {"entity_id": entity_id or ""}))
    except Exception:  # noqa: BLE001
        return bool(config_registry.require(KUNCI_TANPA_TAHAP)["default"])


def _ids(v: Any) -> List[str]:
    return [str(x).strip() for x in (v or []) if str(x or "").strip()]


async def _induk(ids: Iterable[str]) -> Dict[str, Dict[str, Any]]:
    want = sorted({i for i in ids if i})
    if not want:
        return {}
    return {t["id"]: t async for t in db.product_templates.find(
        {"id": {"$in": want}}, {"_id": 0, "id": 1, "name": 1, "sku_prefix": 1, "stage": 1, "status": 1,
                                "base_fabric_template_id": 1, "base_fabric_alt_template_ids": 1})}


async def leluhur(template_id: str, product: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """Keluarga ke atas satu artikel: kain dasar utama + kain dasar pengganti, transitif (O11-1, O11-2).

    Kain dasar utama varian (`products.base_fabric_template_id`) menimpa milik induk — sama dengan
    `product_variant_service` yang mewariskannya; kain dasar pengganti selalu dari induk (satu sumber). → `{"ids": set,
    "filled": bool}`; `filled` = artikel ini sendiri punya kain dasar atau pengganti (bila tidak, keluarganya belum
    bisa diperiksa — data belum lengkap)."""
    tpl = (await _induk([template_id])).get(template_id) or {}
    main = str((product or {}).get("base_fabric_template_id") or tpl.get("base_fabric_template_id") or "").strip()
    first = ([main] if main else []) + [i for i in _ids(tpl.get("base_fabric_alt_template_ids")) if i != main]
    seen: Set[str] = set()
    frontier = [i for i in first if i != template_id]
    for _ in range(_MAKS_TINGKAT):
        frontier = [i for i in frontier if i not in seen]
        if not frontier:
            break
        seen.update(frontier)
        rows = await _induk(frontier)
        nxt: List[str] = []
        for i in frontier:
            r = rows.get(i) or {}
            nxt += ([r["base_fabric_template_id"]] if r.get("base_fabric_template_id") else []) \
                + _ids(r.get("base_fabric_alt_template_ids"))
        frontier = nxt
    return {"ids": seen, "filled": bool(first)}


def stage_of(prod: Optional[Dict[str, Any]]) -> str:
    return dr.normalize_stage((prod or {}).get("stage")) or ""
