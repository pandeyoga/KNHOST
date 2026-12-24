"""LN-083/LN-092 — pengecualian retur (alasan + bukti foto + keputusan berwenang) dan gerbang settle.

G6-C — retur lewat batas disetujui dalam SATU langkah: penyetuju menulis alasannya di dialog Setujui, dan pengecualian batas
waktu tercatat saat itu juga (`periksa_batas` sebelum apa pun disimpan → `catat_batas`). Fotonya diambil dari retur, pengajunya
pembuat retur, dan pagarnya sama dengan `/exceptions/{id}/decide`. Pengecualian yang lebih dulu diajukan dipakai, tidak diganti.
Jalur lama (ajukan lalu putuskan) tetap ada untuk retur yang sudah disetujui sebelum aturan ini.
"""
from typing import Any, Dict, List

from fastapi import HTTPException

from core_utils import new_id, now_iso
from db import db

KINDS = {
    "window": "Di luar batas waktu retur",
    "condition": "Kondisi barang (hangtag hilang / kain dipotong)",
    "discount_no_goods": "Diskon tanpa barang kembali (pengecualian QC fisik Rancamalang)",
}
IMAGE_TYPES = ("image/",)
ALASAN_MIN = 10


def approved(ret: Dict[str, Any], kind: str) -> bool:
    return any(x.get("kind") == kind and x.get("status") == "approved" for x in ret.get("exceptions") or [])


def butuh_batas(ret: Dict[str, Any]) -> bool:
    """Retur lewat batas yang pengecualiannya belum disetujui."""
    return ((ret.get("policy_eligibility") or {}).get("decision") in ("outside_window", "blocked")
            and not approved(ret, "window"))


def _tertunda(ret: Dict[str, Any]) -> Dict[str, Any]:
    return next((x for x in ret.get("exceptions") or [] if x.get("kind") == "window" and x.get("status") == "pending"), {})


def _foto(ret: Dict[str, Any]) -> List[str]:
    return [a["id"] for a in ret.get("attachments") or []
            if not a.get("is_deleted") and (a.get("content_type") or "").startswith(IMAGE_TYPES)]


def _semua_ditolak(ret: Dict[str, Any], putusan: List[Dict[str, Any]]) -> bool:
    items = ret.get("items") or []
    klaim = {rid for it in items for rid in it.get("roll_ids") or []}
    tolak = {str(d.get("roll_id")) for d in putusan or [] if str(d.get("decision") or "").strip().lower() == "reject"}
    return bool(klaim) and klaim <= tolak and all(it.get("roll_ids") or not float(it.get("quantity_returned") or 0) for it in items)


async def _boleh_batas(ret: Dict[str, Any], aktor: Dict[str, Any]) -> str:
    """"" = boleh memberi pengecualian; selain itu kalimat yang menyebut siapa yang bisa."""
    from services import approval_policy_service as aps, dual_control as dc
    res = await aps.can_decide("sales_return_exception", ret.get("entity_id"), 0, aktor, check_permission=False)
    if not res["allowed"]:
        siapa = " atau ".join(res.get("who") or []) or "Admin"
        return f"Retur ini lewat batas waktu. Yang bisa menyetujuinya: {siapa}."
    res = await dc.periksa("pengecualian_retur", ret, aktor, ret.get("entity_id", ""),
                           pengaju=[_tertunda(ret).get("requested_by_id") or ret.get("created_by_id")])
    return res["pesan"]


async def info_batas(ret: Dict[str, Any], aktor: Dict[str, Any]) -> Dict[str, Any]:
    """Untuk dialog Setujui (`GET /sales-returns/{id}` → `window_exception`)."""
    if ret.get("status") != "pending_approval" or not butuh_batas(ret):
        return {"needed": False}
    pesan = await _boleh_batas(ret, aktor)
    return {"needed": True, "allowed": not pesan, "who": pesan, "deadline": ret.get("return_deadline") or "",
            "request_reason": _tertunda(ret).get("reason") or "", "has_photo": bool(_foto(ret))}


async def periksa_batas(ret: Dict[str, Any], alasan: str, putusan: List[Dict[str, Any]], aktor: Dict[str, Any]) -> bool:
    """Dipanggil `POST /sales-returns/{id}/approve` SEBELUM menyimpan apa pun. True = `catat_batas` wajib dijalankan."""
    if ret.get("status") != "pending_approval" or not butuh_batas(ret) or _semua_ditolak(ret, putusan):
        return False
    pesan = await _boleh_batas(ret, aktor)
    if pesan:
        raise HTTPException(status_code=403, detail=pesan)
    if len((alasan or "").strip()) < ALASAN_MIN:
        raise HTTPException(status_code=400, detail={"code": "ALASAN_LEWAT_BATAS", "message": (
            f"Retur ini lewat batas waktu. Tulis alasan tetap menerimanya, minimal {ALASAN_MIN} huruf.")})
    if not _foto(ret):
        raise HTTPException(status_code=400, detail={"code": "FOTO_LEWAT_BATAS", "message": (
            "Retur ini lewat batas waktu dan belum punya foto. Tambahkan foto barangnya di Lampiran, lalu setujui lagi.")})
    return True


async def catat_batas(ret: Dict[str, Any], alasan: str, aktor: Dict[str, Any]) -> Dict[str, Any]:
    ada = _tertunda(ret)
    if not ada:
        ada = await request(ret, "window", alasan, _foto(ret), {"name": ret.get("created_by", ""), "id": ret.get("created_by_id", "")})
        ret = {**ret, "exceptions": [*(ret.get("exceptions") or []), ada]}
    return await decide(ret, ada["id"], True, alasan, aktor)


async def request(ret: Dict[str, Any], kind: str, reason: str, attachment_ids, actor: Dict[str, Any]) -> Dict[str, Any]:
    if kind not in KINDS or kind == "condition":
        raise ValueError("Jenis pengecualian tidak dikenal" if kind not in KINDS else
                         "Kondisi hangtag/kain dipotong tidak perlu pengecualian (KLR-08): cukup checklist, Finance memutus saat penyelesaian.")
    if len((reason or "").strip()) < ALASAN_MIN:
        raise ValueError(f"Alasan pengecualian minimal {ALASAN_MIN} karakter")
    atts = {a["id"]: a for a in ret.get("attachments") or [] if not a.get("is_deleted")}
    picked = [atts[i] for i in attachment_ids or [] if i in atts]
    if not picked or not any((a.get("content_type") or "").startswith(IMAGE_TYPES) for a in picked):
        raise ValueError("Lampirkan minimal satu foto bukti (unggah di Lampiran retur lalu pilih).")
    if any(x.get("kind") == kind and x.get("status") == "pending" for x in ret.get("exceptions") or []):
        raise ValueError("Masih ada pengajuan pengecualian jenis ini yang menunggu keputusan")
    elig = ret.get("policy_eligibility") or {}
    exc = {"id": new_id("rex"), "kind": kind, "label": KINDS[kind], "reason": reason.strip(),
           "attachment_ids": [a["id"] for a in picked], "status": "pending",
           "requested_by": actor.get("name", ""), "requested_by_id": actor.get("id", ""), "requested_at": now_iso(),
           # tanggal histori TIDAK diubah — hanya potret kondisi saat pengajuan
           "eligibility_snapshot": {k: elig.get(k) for k in ("decision", "deadline", "reference_source", "pending_decisions")}}
    r = await db.sales_returns.update_one(   # dua pengajuan bersamaan: hanya satu yang menunggu per jenis
        {"id": ret["id"], "exceptions": {"$not": {"$elemMatch": {"kind": kind, "status": "pending"}}}},
        {"$push": {"exceptions": exc}, "$set": {"updated_at": now_iso()}})
    if not r.matched_count:
        raise ValueError("Masih ada pengajuan pengecualian jenis ini yang menunggu keputusan")
    return exc


async def decide(ret: Dict[str, Any], exc_id: str, approve: bool, note: str, actor: Dict[str, Any]) -> Dict[str, Any]:
    exc = next((x for x in ret.get("exceptions") or [] if x["id"] == exc_id), None)
    if not exc:
        raise LookupError("Pengecualian tidak ditemukan")
    if exc["status"] != "pending":
        raise ValueError(f"Pengecualian sudah {exc['status']}")
    # KF-T6 — pengaju ≠ pemutus dari `kontrol.pengecualian_retur.*` (403; Admin tetap dua orang secara bawaan).
    from services import dual_control as _dc
    await _dc.tolak_bila_pelaku_sama("pengecualian_retur", {**exc, "number": ret.get("number", "")}, actor,
                                     ret.get("entity_id", ""), pengaju=[exc.get("requested_by_id")],
                                     # G1-A (09-CC-04) — aksi sebenarnya ke jejak putus-sendiri
                                     tindakan="approve" if approve else "reject")
    if not approve and len((note or "").strip()) < 5:
        raise ValueError("Alasan penolakan wajib diisi")
    upd = {"status": "approved" if approve else "rejected", "decided_by": actor.get("name", ""),
           "decided_by_id": actor.get("id", ""), "decided_at": now_iso(), "decision_note": (note or "").strip()}
    res = await db.sales_returns.update_one({"id": ret["id"], "exceptions": {"$elemMatch": {"id": exc_id, "status": "pending"}}},
                                            {"$set": {f"exceptions.$.{k}": v for k, v in upd.items()}})
    if not res.modified_count:
        raise ValueError("Pengecualian sudah diputuskan pihak lain")
    return {**exc, **upd}


def condition_decision(ret: Dict[str, Any], note: str, actor: Dict[str, Any]) -> Dict[str, Any]:
    """KLR-08 — kondisi barang hanya peringatan; keputusan Finance dicatat saat settle (catatan wajib)."""
    flags = ret.get("condition_flags") or {}
    if not (flags.get("hangtag_missing") or flags.get("cut_by_customer")):
        return {}
    if len((note or "").strip()) < 5:
        raise ValueError("Barang ditandai hangtag hilang / kain dipotong: tulis catatan keputusan Finance (min. 5 karakter).")
    return {"checklist": flags, "note": note.strip(), "decided_by": actor.get("name", ""),
            "decided_by_id": actor.get("id", ""), "decided_at": now_iso()}


async def assert_settle_allowed(ret: Dict[str, Any], outcome: str) -> None:
    if butuh_batas(ret):
        raise ValueError("Retur di luar batas waktu. Ajukan pengecualian 'batas waktu' dengan alasan & foto.")
    if outcome == "nego" and (ret.get("compensation") or {}).get("status") != "decided":
        raise ValueError("Penyelesaian cutloss/diskon butuh keputusan nilai dari Finance dulu (KLR-02/KLR-06).")
