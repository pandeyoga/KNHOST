"""P1-E (G-9) — kabar barang datang yang tidak sesuai: ke yang boleh memutus saat dilaporkan, ke pelapornya saat diputus.

Kabar tidak pernah menggagalkan pekerjaannya: laporan dan putusannya sudah tersimpan sebelum kabar dikirim.
"""
import logging
from typing import Any, Dict

from services.makloon_wip_service import angka

log = logging.getLogger(__name__)
IZIN = ("wms", "approve")


def _datang(task: Dict[str, Any]) -> str:
    return (f"{task.get('product_name') or 'Barang'}: datang {angka(task.get('received_qty') or 0)} dari "
            f"{angka(task.get('expected_qty') or 0)} {task.get('unit') or ''}").strip()


async def kabari_pemutus(task: Dict[str, Any], pelapor: Dict[str, Any]) -> None:
    from services import notification_service as ns
    kendala = task.get("escalation") or {}
    try:
        await ns.create_addressed(
            permission=IZIN, exclude_users=(pelapor.get("id") or "",), warehouse_id=task.get("warehouse_id") or "",
            entity_id=task.get("entity_id") or None, notif_type="inbound_escalation",
            ref=f"inbound_escalation:{task['id']}:{kendala.get('escalated_at') or ''}",
            title=f"Barang {task.get('po_number') or 'masuk'} tidak sesuai, minta keputusan",
            body=f"{_datang(task)}. {kendala.get('reason') or ''}"[:400], severity="warning", link="escalations")
    except Exception:  # noqa: BLE001
        log.warning("kabar barang tidak sesuai gagal dikirim (%s)", task.get("id"), exc_info=True)


async def kabari_pelapor(task: Dict[str, Any], pemutus: Dict[str, Any]) -> None:
    from services import notification_service as ns
    kendala = task.get("escalation") or {}
    uid = kendala.get("escalated_by_id") or ""
    if not uid or uid == pemutus.get("id"):
        return
    try:
        await ns.create_notification(
            notif_type="inbound_escalation_resolved", ref=f"inbound_escalation_resolved:{task['id']}:{kendala.get('escalated_at') or ''}",
            title=f"Barang {task.get('po_number') or 'masuk'} sudah diputuskan, lanjutkan penerimaan",
            body=f"{_datang(task)}. {kendala.get('resolution_notes') or ''}"[:400], link="inbound",
            entity_id=task.get("entity_id") or None, recipient_role="", recipient_user=uid)
    except Exception:  # noqa: BLE001
        log.warning("kabar putusan barang tidak sesuai gagal dikirim (%s)", task.get("id"), exc_info=True)
