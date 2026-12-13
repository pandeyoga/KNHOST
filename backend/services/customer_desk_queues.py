"""PLB-T6 — pembangun baris antrean meja Admin Sales untuk kasus pelanggan (Task 6, 8, 9). Dipanggil
`work_desk_service.sales_admin_desk` lewat satu baris `_queue(...)` per antrean; berkas ini tidak diimpor di tingkat atas
oleh meja (impor `_row` dilakukan saat dipanggil, menghindari impor melingkar)."""
from typing import Any, Dict, List

from db import db
from services import customer_dormancy_cases as kasus

LIMIT = 200


async def baris_toko_tanpa_belanja(scope: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Kasus `terbuka` PT dalam cakupan meja → baris aksi `dormancy_decide` (dialog keputusan di meja)."""
    from services.work_desk_service import _age_days, _row
    saring = {**dict(scope or {}), "status": "terbuka"}
    rows = await db[kasus.COLL].find(saring, {"_id": 0}).sort("created_at", 1).to_list(LIMIT)
    return [_row(ref_type="customer_dormancy_case", ref_id=k["id"], number=k.get("customer_code") or "—",
                 title=k.get("customer_name") or "—",
                 subtitle=f"Dipegang {k.get('owner_sales_name') or '—'} · {k.get('days_without_order') or 0} hari tanpa belanja",
                 value=1, age_days=_age_days(k.get("created_at")), at=k.get("created_at"),
                 badge=f"batas {k.get('batas') or 0} hari", action="Putuskan", action_kind="dormancy_decide",
                 entity_id=k.get("entity_id") or "",
                 extra={"customer_id": k.get("customer_id", ""), "sales_id": k.get("owner_sales_id", ""),
                        "sales_name": k.get("owner_sales_name", ""), "days_without_order": k.get("days_without_order", 0),
                        "batas": k.get("batas", 0)}) for k in rows]


async def baris_permintaan_pegang(scope: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Permintaan pegang `diajukan` PT dalam cakupan meja → baris aksi `claim_decide` (dialog setujui/tolak di meja)."""
    from services import customer_claims as klaim
    from services.work_desk_service import _age_days, _row
    saring = {**dict(scope or {}), "status": "diajukan"}
    rows = await db[klaim.COLL].find(saring, {"_id": 0}).sort("created_at", 1).to_list(LIMIT)
    return [_row(ref_type="customer_claim_request", ref_id=r["id"], number=r.get("requested_by_name") or "—",
                 title=r.get("customer_name") or "—",
                 subtitle=f"Diajukan {r.get('requested_by_name') or '—'} · {r.get('reason') or ''}",
                 value=1, age_days=_age_days(r.get("created_at")), at=r.get("created_at"),
                 badge="toko lepas", action="Putuskan", action_kind="claim_decide",
                 entity_id=r.get("entity_id") or "",
                 extra={"customer_id": r.get("customer_id", ""), "requested_by_id": r.get("requested_by_id", ""),
                        "requested_by_name": r.get("requested_by_name", ""), "reason": r.get("reason", "")})
            for r in rows]


async def baris_verifikasi_toko(scope: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Toko berstatus verifikasi `menunggu` PT dalam cakupan meja → baris aksi `verify_decide` (dialog foto + lokasi di
    meja). Baris tidak memuat foto/koordinat — dialog memuat fotonya lewat `GET /customers/{id}/verification/photo`."""
    from services.work_desk_service import _age_days, _row
    saring = {**dict(scope or {}), "verification.status": "menunggu"}
    rows = await db.customers.find(saring, {"_id": 0}).sort("verification.submitted_at", 1).to_list(LIMIT)
    return [_row(ref_type="customer", ref_id=c["id"], number=c.get("code") or "—", title=c.get("name") or "—",
                 subtitle=f"Foto dari {(c.get('verification') or {}).get('captured_by_name') or '—'}",
                 value=1, age_days=_age_days((c.get("verification") or {}).get("submitted_at")),
                 at=(c.get("verification") or {}).get("submitted_at"), badge="menunggu foto",
                 action="Putuskan", action_kind="verify_decide", entity_id=c.get("entity_id") or "",
                 extra={"customer_id": c["id"], "captured_by_name": (c.get("verification") or {}).get("captured_by_name", ""),
                        "has_location": (c.get("verification") or {}).get("lat") is not None})
            for c in rows]
