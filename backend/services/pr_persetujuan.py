"""G1-H — persetujuan Permintaan Pembelian (PR): jenjangnya, dan SATU pintu untuk menyetujui.

Halaman Permintaan Pembelian dan tombol Realisasi di pesanan khusus memanggil `setujui` yang sama, sehingga izin, Aturan
Persetujuan, aturan dua orang, jejak persetujuan, dan catatan audit tidak bisa berbeda. PR menyimpan rantai jenjangnya seperti
pesanan pembelian (`approval_chain`, `approval_level_current`); PR lama tanpa rantai mengikuti aturan yang berlaku sekarang."""
from __future__ import annotations

from typing import Any, Dict, List, Optional, Tuple

from fastapi import HTTPException

from core_utils import DEFAULT_ENTITY_ID, now_iso, rupiah
from db import db
from services.config_service import build_approval_chain, current_pending_level

TAHAP = "purchase_request"
JENIS = "purchase_requisition"
AKSI = "permintaan_pembelian"
MENUNGGU = ("draft", "pending_approval")
SUDAH_MENYETUJUI = "Jenjang ini harus disetujui orang lain, karena Anda sudah menyetujui jenjang sebelumnya."


def nilai(pr: Dict[str, Any]) -> float:
    """Nilai yang menentukan penyetujunya. PR hasil pemisahan membawa nilai PR asalnya (`approval_amount`): memecah permintaan
    tidak menurunkan syarat persetujuannya."""
    return max(float(pr.get("total_est_amount") or 0), float(pr.get("approval_amount") or 0))


async def potret(jumlah: float, entity_id: str) -> Dict[str, Any]:
    """Isian persetujuan PR bernilai `jumlah`; jenjangnya mulai dari awal."""
    appr = await build_approval_chain(JENIS, jumlah, entity_id or DEFAULT_ENTITY_ID)
    chain = appr["approval_chain"]
    return {"approval_required": appr["requires_approval"], "required_approval_role": appr["required_role"], "approval_chain": chain,
            "approval_level_current": chain[0]["level"] if chain else 0}


async def rantai(pr: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Jenjang PR ini. Di bawah batas persetujuan tetap satu jenjang (persetujuan atas permintaan yang tidak mewajibkannya)."""
    return [dict(x) for x in pr.get("approval_chain") or (await potret(nilai(pr), pr.get("entity_id") or ""))["approval_chain"]
            or [{"level": 1, "label": "Persetujuan", "roles": [], "status": "pending"}]]


async def giliran(pr: Dict[str, Any], actor: Dict[str, Any]) -> Tuple[List[Dict[str, Any]], Optional[Dict[str, Any]], List[Dict[str, Any]]]:
    """(rantai, jenjang yang sedang berjalan, jenjang yang masih harus diputus orang lain sesudahnya). Admin memutus semua jenjang
    sekaligus, sama dengan pesanan pembelian."""
    from services import approval_matrix_service as amx
    chain = await rantai(pr)
    kini = current_pending_level(chain)
    return chain, kini, [] if amx.is_admin(actor) else [x for x in chain if x.get("status") != "approved" and x is not kini]


async def penilaian(pr: Dict[str, Any], actor: Dict[str, Any], action: str = "approve") -> Dict[str, Any]:
    """Tanpa efek samping: `{pesan, tingkat, sisa}`. `pesan` kosong = pelaku boleh memutus jenjang yang sedang berjalan."""
    from services import approval_policy_service as aps
    from services import dual_control as dc
    ent = pr.get("entity_id") or ""
    chain, kini, sisa = await giliran(pr, actor)
    if kini is None:
        return {"pesan": f"{pr.get('number')} sudah disetujui semua jenjangnya.", "tingkat": None, "sisa": []}
    res = await aps.can_decide(JENIS, ent, nilai(pr), actor, int(kini["level"]), action=action, check_permission=False,
                               snapshot_roles=kini.get("roles"))
    pesan = "" if res["allowed"] else res["message"]
    # Pengaju bukan pemutus, dan satu orang tidak menandatangani dua jenjang: aturan yang sama (`kontrol.permintaan_pembelian.*`).
    for pengaju in ((None, penandatangan(chain)) if action == "approve" else (None,)):
        if not pesan:
            cek = await dc.periksa(AKSI, pr, actor, ent, nominal=nilai(pr), pengaju=pengaju)
            pesan = (cek["pesan"] if pengaju is None else SUDAH_MENYETUJUI) if cek["ditolak"] else ""
    return {"pesan": pesan, "tingkat": kini, "sisa": sisa}


def penandatangan(chain: List[Dict[str, Any]]) -> List[str]:
    return [x.get("approved_by_id") or "" for x in chain if x.get("status") == "approved"]


async def siapa(pr: Dict[str, Any], tingkat: Dict[str, Any]) -> str:
    """Nama peran yang memutus satu jenjang, untuk kalimat di layar."""
    from services import approval_policy_service as aps
    nama = await aps.who_can_decide(JENIS, pr.get("entity_id"), nilai(pr), int(tingkat["level"]))
    if len(nama) > 2:
        return f"{', '.join(nama[:-1])}, atau {nama[-1]}"
    return " atau ".join(nama) or "penyetuju jenjang itu"


async def penunggu(pr: Dict[str, Any]) -> str:
    """Yang bisa memutus jenjang yang sedang berjalan, untuk kalimat "menunggu persetujuan …"."""
    kini = current_pending_level(await rantai(pr))
    nama = await siapa(pr, kini) if kini else ""
    return "siapa pun yang punya akses menyetujui permintaan pembelian" if nama == "Semua pemegang akses" else nama


async def keputusan(pr: Dict[str, Any], actor: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """Tombol putusan PR untuk pengguna ini: yang bukan gilirannya melihat siapa yang ditunggu. None = tidak sedang menunggu."""
    from dependencies import has_permission
    if pr.get("status") != "pending_approval":
        return None
    boleh = {x: await has_permission(actor, JENIS, x) and not (await penilaian(pr, actor, x))["pesan"] for x in ("approve", "reject")}
    alasan = "" if boleh["approve"] or not await has_permission(actor, JENIS, "approve") else (await penilaian(pr, actor))["pesan"]
    return {"can_approve": boleh["approve"], "can_reject": boleh["reject"], "waiting_for": await penunggu(pr), "message": alasan}


async def jaga(pr: Dict[str, Any], actor: Dict[str, Any], action: str) -> Dict[str, Any]:
    """Izin, Aturan Persetujuan jenjang berjalan, dan aturan dua orang: 403 bila ditolak (penolakannya dicatat)."""
    from dependencies import denied, has_permission
    from services import approval_matrix_service as amx
    from services import dual_control as dc
    if not await has_permission(actor, JENIS, action):
        raise denied([(JENIS, action)])
    chain, ent = await rantai(pr), pr.get("entity_id", "")
    ev = await amx.guard(TAHAP, actor, pr, ent, amount=nilai(pr), level=current_pending_level(chain) or chain[-1], action=action)
    if action == "approve" and penandatangan(chain):
        try:
            await dc.tolak_bila_pelaku_sama(AKSI, pr, actor, ent, nominal=nilai(pr), pengaju=penandatangan(chain), tindakan=action)
        except HTTPException as exc:
            raise HTTPException(status_code=exc.status_code, detail=SUDAH_MENYETUJUI) from exc
    return ev


async def tandatangani(pr: Dict[str, Any], actor: Dict[str, Any]) -> Tuple[List[Dict[str, Any]], Optional[Dict[str, Any]], List[Dict[str, Any]]]:
    """(rantai sesudah tanda tangan pelaku, jenjang yang ditandatanganinya, jenjang yang masih menunggu orang lain)."""
    chain, kini, sisa = await giliran(pr, actor)
    for x in [kini] if sisa else chain:   # jenjang terakhir (atau Admin): semua yang tersisa
        if x.get("status") != "approved":
            x.update({"status": "approved", "approved_by": actor.get("name", "Admin"), "approved_by_id": actor.get("id", ""), "approved_at": now_iso()})
    return chain, kini, sisa


async def _muat(pr_id: str) -> Dict[str, Any]:
    pr = await db.purchase_requisitions.find_one({"id": pr_id}, {"_id": 0})
    if not pr:
        raise LookupError("Purchase Requisition tidak ditemukan")
    return pr


async def setujui(pr_id: str, actor: Dict[str, Any], notes: str = "") -> Dict[str, Any]:
    """Setujui jenjang yang sedang berjalan (Admin: semua jenjang sekaligus). PR baru berstatus disetujui sesudah jenjang
    terakhirnya."""
    from dependencies import audit
    from services import approval_matrix_service as amx
    from services import purchase_requisition_service as svc
    pr = await _muat(pr_id)
    ev = await jaga(pr, actor, "approve")
    doc = await svc.approve_requisition(pr_id, actor, notes=notes)
    await amx.record(stage=TAHAP, action="approve", actor=actor, doc=pr, entity_id=pr.get("entity_id", ""), level=ev.get("level", 1),
                     level_label=ev.get("level_label", ""), outcome="disetujui", note=notes or "", enforced=ev.get("enforced", True))
    tuntas = doc.get("status") == "approved"
    await audit(actor.get("name", ""), "pr_approved" if tuntas else "pr_approved_level", JENIS, pr_id,
                {"number": doc["number"], **({} if tuntas else {"level": ev.get("level", 1)})})
    return doc


async def tolak(pr_id: str, actor: Dict[str, Any], notes: str = "") -> Dict[str, Any]:
    from dependencies import audit
    from services import approval_matrix_service as amx
    from services import purchase_requisition_service as svc
    pr = await _muat(pr_id)
    ev = await jaga(pr, actor, "reject")
    doc = await svc.reject_requisition(pr_id, actor, reason=notes)
    await amx.record(stage=TAHAP, action="reject", actor=actor, doc=pr, entity_id=pr.get("entity_id", ""), level=ev.get("level", 1),
                     level_label=ev.get("level_label", ""), outcome="ditolak", note=notes or "", enforced=ev.get("enforced", True))
    await audit(actor.get("name", ""), "pr_rejected", JENIS, pr_id, {"reason": notes})
    return doc


async def halangan_langsung_setuju(pr: Dict[str, Any], actor: Dict[str, Any], *, otomatis: bool = False) -> Optional[str]:
    """Alasan PR ini belum bisa disetujui TUNTAS oleh pelaku dari halaman lain; None = bisa. Yang ditolak pintunya melempar 403
    dengan aturan dan jejak yang sama seperti halaman PR, tetapi menyebut nomor PR dan siapa yang bisa menyetujuinya; `otomatis`
    (tidak ada orang yang menekan tombol) hanya mengembalikan kalimatnya."""
    from dependencies import has_permission
    izin = await has_permission(actor, JENIS, "approve")
    hasil = await penilaian(pr, actor)
    if not izin or hasil["pesan"]:
        tunggu = f"{pr.get('number')} menunggu persetujuan {await penunggu(pr)}."
        if otomatis:
            return f"{tunggu} Sesudah disetujui, tekan Realisasi di pesanannya."
        try:
            await jaga(pr, actor, "approve")   # menolak dengan jejaknya
        except HTTPException as exc:
            sebab = exc.detail if izin else "Anda belum punya akses menyetujui permintaan pembelian. Sesudah disetujui, ulangi realisasi."
            raise HTTPException(status_code=exc.status_code, detail=f"{tunggu} {sebab}", headers=exc.headers) from exc
        return hasil["pesan"]
    if not hasil["sisa"]:
        return None
    urut = ", lalu ".join([f"{x.get('label') or 'Jenjang ' + str(x['level'])} ({await siapa(pr, x)})" for x in [hasil["tingkat"], *hasil["sisa"]]])
    return (f"{pr.get('number')} belum disetujui. Permintaan senilai {rupiah(nilai(pr))} ini perlu disetujui berurutan: {urut}. "
            "Setujui lewat Permintaan Pembelian, lalu ulangi realisasi.")
