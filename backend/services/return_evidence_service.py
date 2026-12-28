"""L08 LN-080-T03 — kewajiban bukti (lampiran) retur per tahap, dapat dikonfigurasi per badan usaha."""
from typing import Any, Dict, List, Optional

from db import db

STAGES = {
    "submit": "diajukan untuk persetujuan",
    "approve": "disetujui",
    "inspect": "inspeksi diselesaikan",
    "settle": "diselesaikan",
}


#: KF-T2 — kunci Pusat Pengaturan per tahap ditulis utuh (dulu dirangkai `f"returns.evidence_required_{s}"`), supaya
#: pembacanya terlacak Kesehatan Konfigurasi dan audit wiring — rujukan pemakai keempat kunci tidak lagi "basi".
KUNCI_BUKTI = {
    "submit": "returns.evidence_required_submit",
    "approve": "returns.evidence_required_approve",
    "inspect": "returns.evidence_required_inspect",
    "settle": "returns.evidence_required_settle",
}


async def policy(entity_id: Optional[str]) -> Dict[str, bool]:
    from services import config_resolver
    ctx = {"entity_id": entity_id} if entity_id and entity_id != "all" else None
    return {s: bool(await config_resolver.value_of(KUNCI_BUKTI[s], ctx)) for s in STAGES}


def evidence_count(doc: Dict[str, Any]) -> int:
    return sum(1 for a in (doc.get("attachments") or []) if not a.get("is_deleted"))


def foto_periksa(spk: Dict[str, Any]) -> int:
    """Foto yang diambil pemeriksa di baris SPK Inspeksi."""
    from services.inspection_foto import KOLOM
    return sum(len(ln.get(k) or []) for ln in spk.get("lines") or [] for k in KOLOM)


async def describe(doc: Dict[str, Any]) -> Dict[str, Any]:
    pol = await policy(doc.get("entity_id"))
    n = evidence_count(doc)
    kurang = [s for s, on in pol.items() if on and n == 0]
    if "inspect" in kurang:   # foto di hasil periksa juga bukti inspeksi (`pastikan_bukti_inspeksi`)
        from services.inspection_service import KIND_RETURN_CUSTOMER
        async for spk in db.inspections.find({"kind": KIND_RETURN_CUSTOMER, "ref_doc_id": doc.get("id")}, {"_id": 0, "lines": 1}):
            if foto_periksa(spk):
                kurang.remove("inspect")
                break
    return {"required": pol, "count": n, "missing_for": kurang}


async def assert_evidence(doc: Dict[str, Any], stage: str) -> None:
    pol = await policy(doc.get("entity_id"))
    if pol.get(stage) and evidence_count(doc) == 0:
        raise ValueError(
            f"Bukti foto wajib sebelum retur {STAGES[stage]}. Unggah minimal satu foto/dokumen "
            "di panel Lampiran bukti, lalu ulangi.")


async def pastikan_bukti_inspeksi(spk: Dict[str, Any]) -> None:
    """PP-02 — sakelar "bukti foto wajib saat inspeksi" dijaga di penutupan SPK Inspeksi retur, satu-satunya pintu yang menutup
    inspeksinya. Bukti = foto di hasil periksa SPK atau lampiran retur."""
    ret = await db.sales_returns.find_one({"id": spk.get("ref_doc_id")}, {"_id": 0, "number": 1, "entity_id": 1, "attachments": 1})
    if not ret or foto_periksa(spk) or evidence_count(ret) or not (await policy(ret.get("entity_id"))).get("inspect"):
        return
    raise ValueError(f"Bukti foto wajib sebelum inspeksi retur ditutup. Tambahkan minimal satu foto di hasil periksa roll atau di "
                     f"Lampiran bukti retur {ret.get('number') or ''}, lalu tutup lagi.")


def stages_requiring(pol: Dict[str, bool]) -> List[str]:
    return [s for s, on in pol.items() if on]
