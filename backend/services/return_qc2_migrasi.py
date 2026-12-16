"""RQC — migrasi sekali jalan retur QC dua tahap (spec §11 M4; dipanggil `bootstrap.run_bootstrap`, idempoten).

* `migrate_rqc_post_permission` (M4 c, RQC-T4) — izin baru `sales_return.post` (proses uang retur qc2, spec §9): setiap
  peran TERSIMPAN (bawaan yang matriksnya diubah Admin maupun kustom) yang memegang `sales_return.approve` diberi
  `sales_return.post` bila belum punya — hari pertama sama (keputusan perancang P5). Pasangan bawaan
  (`permissions_config.RQC_DEFAULT_PAIRS`) dicatat di `defaults_applied` supaya `sync_permission_modules` tidak
  meneruskannya lagi: pencabutan Admin sesudahnya bertahan. Penanda `rqc:izin-proses-uang-retur` di
  `permission_settings.migrations_applied`. Pola `custom_role_service.migrate_g5c_kas_kecil_permission`; dipanggil
  SEBELUM `sync_permission_modules`.
* `migrate_rqc_salah_pesan` (M4 b, RQC-T6) — alasan keluhan `salah_pesan` (ongkir ditanggung pelanggan, spec §6.3) disisip
  SEKALI ke lapisan global master `complaint_reasons` bila belum ada; baris lain tidak diubah (tanpa `ongkir_ditanggung`
  = `kn`). Hanya bila lapisan global master sudah HIDUP (ada baris global): master kosong dilayani benih
  `domain_registry.COMPLAINT_REASONS` yang sudah memuat `salah_pesan` — menyisip satu baris global ke master kosong
  justru menutup semua benih. Penanda `rqc:alasan-salah-pesan` di `migrations` (dihapus Admin → tidak disisip lagi).
"""
from typing import Any, Dict, List

from core_utils import now_iso
from db import db

MIGRATION_ID = "rqc:izin-proses-uang-retur"
#: izin lama → izin baru (pemegang izin lama otomatis mendapatkannya)
TURUNAN = ((("sales_return", "approve"), ("sales_return", "post")),)


async def migrate_rqc_post_permission() -> Dict[str, Any]:
    from access_modules import levels_of
    from permissions_config import RQC_DEFAULT_PAIRS
    record = await db.permission_settings.find_one({"id": "default"}, {"_id": 0})
    if not record or record.get("migrations_applied") is None or \
            MIGRATION_ID in (record.get("migrations_applied") or []):
        return {"diberi": []}
    matrix: Dict[str, Any] = record.get("matrix") or {}
    granted: List[str] = []
    for rid, perms in matrix.items():
        if not isinstance(perms, dict):
            continue
        tambah = False
        for (r_lama, a_lama), (r_baru, a_baru) in TURUNAN:
            cur = list(perms.get(r_baru) or [])
            if a_lama in (perms.get(r_lama) or []) and a_baru not in cur:
                perms[r_baru] = cur + [a_baru]
                tambah = True
        if tambah:
            granted.append(rid)
    patch: Dict[str, Any] = {}
    applied = record.get("defaults_applied")
    if applied is not None:   # None = instalasi sebelum L01: garis dasar dibuat dari bawaan oleh sync_permission_modules
        for rid, mods in RQC_DEFAULT_PAIRS.items():
            done = applied.setdefault(rid, {})
            for res, acts in mods.items():
                cur = list(done.get(res) or [])
                done[res] = cur + [a for a in acts if a not in cur]
        patch["defaults_applied"] = applied
    if granted:
        patch.update({"matrix": matrix, "updated_at": now_iso()})
    update: Dict[str, Any] = {"$addToSet": {"migrations_applied": MIGRATION_ID}}
    if patch:
        update["$set"] = patch
    await db.permission_settings.update_one({"id": "default"}, update)
    customs = {c["id"]: c for c in await db.custom_roles.find({"id": {"$in": granted}}, {"_id": 0}).to_list(500)}
    for cid in granted:
        c = customs.get(cid)
        if not c:
            continue
        pending = {k: [a for a in v if not (k == "sales_return" and a == "post")]
                   for k, v in (c.get("pending_defaults") or {}).items()}
        await db.custom_roles.update_one({"id": cid}, {"$set": {
            "levels": {k: v["level"] for k, v in levels_of(matrix.get(cid) or {}).items()},
            "pending_defaults": {k: v for k, v in pending.items() if v}, "updated_at": now_iso()}})
    if granted:
        from dependencies import audit
        await audit("Sistem (migrasi RQC)", "role_return_post_permission_migrated", "permission_settings", "default",
                    {"izin": "sales_return.post", "peran": granted},
                    reason="Retur QC dua tahap — proses uang retur kini izin sendiri (sales_return.post); pemegang "
                           "izin putus retur (sales_return.approve) mendapatkannya")
    return {"diberi": granted}


# ─── RQC-T6 — alasan keluhan `salah_pesan` (spec §6.3, §11 M4 b) ───────────────────────────────────────────────────
MIGRATION_ALASAN = "rqc:alasan-salah-pesan"
KODE_SALAH_PESAN = "salah_pesan"


async def migrate_rqc_salah_pesan() -> Dict[str, Any]:
    """Sisip `salah_pesan` ke lapisan global `complaint_reasons` (lihat docstring modul). → `{"disisip": bool}`."""
    import domain_registry as dr
    from services import master_registry as mr
    from services.entity_master_service import GLOBAL_VALUES
    if await db.migrations.find_one({"id": MIGRATION_ALASAN}, {"_id": 1}):
        return {"disisip": False}
    glob = {"entity_id": {"$in": list(GLOBAL_VALUES)}}
    if not await db.complaint_reasons.find_one(glob, {"_id": 1}):
        return {"disisip": False}   # master global belum hidup → benih (sudah memuat salah_pesan) yang berlaku
    ada = await db.complaint_reasons.find_one({**glob, "code": KODE_SALAH_PESAN}, {"_id": 1})
    if not ada:
        benih = next(r for r in dr.enum_items("complaint_reason") if r["value"] == KODE_SALAH_PESAN)
        await db.complaint_reasons.insert_one({
            "id": f"creas_{KODE_SALAH_PESAN}", "code": KODE_SALAH_PESAN, "name": benih["name"], "entity_id": "all",
            "seq": benih["seq"], "active": True, "needs_inspection": False, "claimable": False,
            "applies_to_lines": [], "ongkir_ditanggung": "pelanggan", "notes": benih["notes"],
            "created_by": "Sistem (migrasi RQC)", "created_at": now_iso(), "updated_at": now_iso()})
        mr.invalidate("complaint-reasons")
    await db.migrations.insert_one({"id": MIGRATION_ALASAN, "applied_at": now_iso(), "inserted": not ada})
    return {"disisip": not ada}
