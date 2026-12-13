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
