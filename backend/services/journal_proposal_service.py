"""KF-T6 (GL-06) — usulan jurnal manual yang menunggu orang kedua (`journal_proposals`).

Bila `kontrol.jurnal_manual.min_orang` PT itu = 2 (atau nilai jurnal di atas `kontrol.jurnal_manual.batas_nominal`),
`POST /api/gl/journal` tidak menulis `journal_entries`: isi jurnal divalidasi dan periodenya diperiksa dengan aturan
yang sama (`gl_service.create_manual_entry(hanya_periksa=True)`), lalu disimpan di sini sebagai usulan `pending`.
Orang lain yang berwenang menyetujuinya → jurnal diposting lewat jalur yang sama (`create_manual_entry`) dengan
`created_by` = pengusul dan `approved_by` = penyetuju; atau menolaknya dengan alasan.

Status: pending → posting (klaim, sementara) → posted | rejected. Tidak ada jalur sisip lain ke `journal_entries`.
"""
from typing import Any, Dict, List, Optional

from fastapi import HTTPException

from ai_card_context import card_field as _kartu
from core_utils import new_id, now_iso, safe_doc
from db import db
from schemas_finance import JournalEntryCreate
from services import dual_control
from services import gl_service

COLL = "journal_proposals"
SUDAH_DIPUTUSKAN = "Usulan jurnal ini sudah diputuskan."


# Indeks: `indexes.py` — `uq_id` (ID_INDEX_COLLECTIONS) dan (entity_id, status, proposed_at) (INDEX_SPECS).


async def ajukan(payload: JournalEntryCreate, actor: Dict[str, Any], entity_id: str,
                 can_backdate: bool, kas_keluar: float = 0.0) -> Dict[str, Any]:
    """Validasi + periksa periode (melempar `ValueError`/`ClosedPeriodError` seperti jurnal langsung), lalu simpan."""
    cek = await gl_service.create_manual_entry(payload, actor, entity_id=entity_id, can_backdate=can_backdate,
                                               hanya_periksa=True)
    body = payload.model_dump()
    body["entity_id"] = cek["entity_id"]
    doc = {
        "id": new_id("jprop"), "entity_id": cek["entity_id"], "payload": body,
        **_kartu(),   # AG-T5 — usulan jurnal dari kartu tindakan asisten
        "total_debit": cek["total_debit"], "status": "pending", "kas_keluar": kas_keluar,   # PP-14 — jurnal yang mengurangi kas
        "proposed_by_id": actor.get("id", ""), "proposed_by": actor.get("name", ""), "proposed_at": now_iso(),
        "decided_by_id": "", "decided_by": "", "decided_at": "", "reject_reason": "", "journal_id": "",
    }
    await db[COLL].insert_one(dict(doc))
    return safe_doc(doc)


async def ambil(pid: str) -> Optional[Dict[str, Any]]:
    doc = await db[COLL].find_one({"id": pid}, {"_id": 0})
    return safe_doc(doc) if doc else None


async def daftar(scope: Dict[str, Any], status: str = "", page: int = 1, page_size: int = 20) -> Dict[str, Any]:
    q: Dict[str, Any] = dict(scope or {})
    if status:   # G6-A — "pending,draft" = beberapa status (panel Menunggu persetujuan memuat draf berulang)
        st = [x.strip() for x in status.split(",") if x.strip()]
        q["status"] = st[0] if len(st) == 1 else {"$in": st}
    page = max(1, int(page or 1))
    page_size = max(1, min(int(page_size or 20), 100))
    total = await db[COLL].count_documents(q)
    rows = await db[COLL].find(q, {"_id": 0}).sort([("proposed_at", -1), ("id", -1)]).skip((page - 1) * page_size) \
        .to_list(page_size)
    return {"items": [safe_doc(r) for r in rows], "total": total, "page": page, "page_size": page_size,
            "has_more": page * page_size < total}


#: G6-A (VB-3) — status baru: draf usulan jurnal yang lahir dari templat jurnal berulang (belum diajukan siapa pun).
DRAF = "draft"
#: Status yang bisa diputus (setujui / tolak).
BISA_DIPUTUS = ("pending", DRAF)


def pembanding(prop: Dict[str, Any]) -> List[str]:
    """Pembanding orang kedua: pengusul (pembuat templat untuk draf berulang) + setiap pengubah draf."""
    return [x for x in dict.fromkeys([prop.get("proposed_by_id"), *(prop.get("editors") or [])]) if x]


async def setujui(pid: str, actor: Dict[str, Any], can_backdate: bool) -> Dict[str, Any]:
    prop = await ambil(pid)
    if not prop:
        raise HTTPException(status_code=404, detail="Usulan jurnal tidak ditemukan.")
    if prop["status"] not in BISA_DIPUTUS:
        raise HTTPException(status_code=409, detail=SUDAH_DIPUTUSKAN)
    await dual_control.tolak_bila_pelaku_sama("jurnal_manual", prop, actor, prop["entity_id"],
                                              nominal=float(prop.get("total_debit") or 0),
                                              pengaju=pembanding(prop))
    if float(prop.get("kas_keluar") or 0) > 0:   # PP-14 (PG-1138) — dibekukan saat diajukan
        await dual_control.tolak_bila_pelaku_sama("uang_keluar_langsung", prop, actor, prop["entity_id"], nominal=float(prop["kas_keluar"]),
                                                  pengaju=pembanding(prop), dua_orang=True, izin=(("accounting", "create"),))
    # Klaim: dua penyetuju bersamaan → satu yang memposting, lainnya 409. G6-A — draf berulang diklaim dari `draft`
    # dengan syarat versi isi (`updated_at`) supaya ubah di sela tidak terposting dengan isi lama.
    asal = prop["status"]
    claimed = await db[COLL].find_one_and_update(
        {"id": pid, "status": asal, **({"updated_at": prop.get("updated_at")} if asal == DRAF else {})},
        {"$set": {"status": "posting", "updated_at": now_iso()}})
    if not claimed:
        raise HTTPException(status_code=409, detail=SUDAH_DIPUTUSKAN if asal != DRAF else
                            "Draf jurnal baru saja diubah atau diputus orang lain. Muat ulang lalu ulangi.")
    pengusul = {"id": prop.get("proposed_by_id", ""), "name": prop.get("proposed_by", "")}
    try:
        # Periode diperiksa ULANG di sini (bisa sudah ditutup sejak diajukan).
        je = await gl_service.create_manual_entry(
            JournalEntryCreate(**prop["payload"]), pengusul, entity_id=prop["entity_id"], can_backdate=can_backdate,
            disetujui={"id": actor.get("id", ""), "name": actor.get("name", ""), "proposal_id": pid})
    except Exception:
        await db[COLL].update_one({"id": pid, "status": "posting"}, {"$set": {"status": asal}})
        raise
    await db[COLL].update_one({"id": pid}, {"$set": {
        "status": "posted", "journal_id": je["id"], "journal_number": je.get("number", ""),
        "decided_by_id": actor.get("id", ""), "decided_by": actor.get("name", ""), "decided_at": now_iso(),
        "updated_at": now_iso()}})
    return {**(await ambil(pid) or {}), "journal": je}


async def tolak(pid: str, actor: Dict[str, Any], reason: str) -> Dict[str, Any]:
    prop = await ambil(pid)
    if not prop:
        raise HTTPException(status_code=404, detail="Usulan jurnal tidak ditemukan.")
    if not (reason or "").strip():
        raise HTTPException(status_code=400, detail="Alasan penolakan wajib diisi.")
    res = await db[COLL].update_one({"id": pid, "status": {"$in": list(BISA_DIPUTUS)}}, {"$set": {
        "status": "rejected", "reject_reason": reason.strip(), "decided_by_id": actor.get("id", ""),
        "decided_by": actor.get("name", ""), "decided_at": now_iso(), "updated_at": now_iso()}})
    if not res.modified_count:
        raise HTTPException(status_code=409, detail=SUDAH_DIPUTUSKAN)
    return await ambil(pid) or {}


# ─── G6-A (VB-3) — templat jurnal berulang: periksa isi, lahirkan draf, ubah draf ─────────────────────────────────
PESAN_HUTANG_BIAYA = ("Hutang ke pemasok non-produk dicatat lewat Tagihan Berulang (Keuangan › Hutang), bukan jurnal "
                      "berulang.")


def _baris(lines: Any) -> List[Dict[str, Any]]:
    out: List[Dict[str, Any]] = []
    for ln in lines or []:
        d = ln if isinstance(ln, dict) else ln.model_dump()
        out.append({"account_code": str(d.get("account_code") or "").strip(), "debit": float(d.get("debit") or 0),
                    "credit": float(d.get("credit") or 0), "description": str(d.get("description") or "")[:200]})
    return out


async def _periksa(payload: JournalEntryCreate, actor: Dict[str, Any], entity_id: str) -> Dict[str, Any]:
    """Aturan jurnal manual tanpa tulisan (akun ada/aktif/boleh diposting, bukan akun rekening, bukan akun kontrol,
    seimbang, periode). Galat → 400 berkalimat."""
    try:
        return await gl_service.create_manual_entry(payload, actor, entity_id=entity_id, can_backdate=True,
                                                    hanya_periksa=True)
    except gl_service.ControlAccountError as exc:
        raise HTTPException(status_code=400, detail=PESAN_HUTANG_BIAYA if exc.ledger == "hutang_biaya" else str(exc))
    except ValueError as exc:   # JournalValidationError, ClosedPeriodError, galat isi
        raise HTTPException(status_code=400, detail=str(exc)) from exc


async def periksa_isi_templat(body: Dict[str, Any], entity_id: str, tanggal, actor: Dict[str, Any]) -> Dict[str, Any]:
    """Isi templat jurnal → `{description, lines, total}` setelah diperiksa dengan aturan jurnal manual pada tanggal
    terbit pertama (`recurring_template_service`)."""
    desc = str(body.get("description") or body.get("name") or "").strip()[:200]
    lines = _baris(body.get("lines"))
    cek = await _periksa(JournalEntryCreate(date=str(tanggal), description=desc, lines=lines), actor, entity_id)
    return {"description": desc, "lines": [{**ln, "account_name": next(
        (x.get("account_name", "") for x in cek["lines"] if x.get("account_code") == ln["account_code"]), "")}
        for ln in lines], "total": float(cek["total_debit"])}


async def draf_dari_templat(t: Dict[str, Any], period: str, tanggal: str, *, prop_id: str, recurring_key: str,
                            dipindah_dari: str = "") -> Dict[str, Any]:
    """Draf usulan jurnal dari templat berulang (id tetap; sudah ada → dikembalikan, termasuk yang ditolak). Isi
    diperiksa ulang (akun bisa nonaktif sejak templat disimpan) → galat 400 dilempar ke pemanggil (lahir gagal)."""
    from indexes import is_duplicate_on
    from pymongo.errors import DuplicateKeyError
    from services.periodic_posting import label_periode
    ada = await db[COLL].find_one({"$or": [{"id": prop_id}, {"recurring_key": recurring_key}]}, {"_id": 0})
    if ada:
        return safe_doc(ada)
    pembuat = {"id": t.get("created_by_id", ""), "name": t.get("created_by_name", "")}
    payload = {"date": tanggal, "description": f"{t.get('description') or t.get('name')} · {label_periode(period)}"[:200],
               "entity_id": t["entity_id"], "lines": _baris(t.get("lines"))}
    cek = await _periksa(JournalEntryCreate(**payload), pembuat, t["entity_id"])
    now = now_iso()
    doc = {"id": prop_id, "entity_id": t["entity_id"], "payload": payload, "total_debit": float(cek["total_debit"]),
           "status": DRAF, "proposed_by_id": pembuat["id"], "proposed_by": pembuat["name"], "proposed_at": now,
           "editors": [x for x in dict.fromkeys([pembuat["id"], *(t.get("editors") or [])]) if x],
           "decided_by_id": "", "decided_by": "", "decided_at": "", "reject_reason": "", "journal_id": "",
           "recurring_template_id": t["id"], "recurring_key": recurring_key, "recurring_name": t.get("name", ""),
           "period": period, "nominal_mode": t.get("nominal_mode") or "tetap", "dipindah_dari": dipindah_dari,
           "riwayat": [{"at": now, "aksi": "lahir", "oleh": "Sistem", "total": float(cek["total_debit"]),
                        **({"dipindah_dari": dipindah_dari} if dipindah_dari else {})}],
           "created_at": now, "updated_at": now}
    try:
        await db[COLL].insert_one(dict(doc))
    except DuplicateKeyError as exc:   # pemanggil serentak (`uq_recurring_key` / id tetap) — selain itu dilempar
        if not (is_duplicate_on(exc, "recurring_key") or is_duplicate_on(exc, "id")):
            raise
        menang = await db[COLL].find_one({"$or": [{"id": prop_id}, {"recurring_key": recurring_key}]}, {"_id": 0})
        if not menang:
            raise
        return safe_doc(menang)
    return safe_doc(doc)


async def ubah_draf(pid: str, payload: JournalEntryCreate, actor: Dict[str, Any]) -> Dict[str, Any]:
    """Ubah draf usulan jurnal (tanggal, uraian, baris). Pengubah dicatat sebagai pembanding orang kedua; jejak memuat
    total sebelum & sesudah (nilai templat vs nilai draf)."""
    from pymongo import ReturnDocument
    prop = await ambil(pid)
    if not prop:
        raise HTTPException(status_code=404, detail="Usulan jurnal tidak ditemukan.")
    if prop["status"] != DRAF:
        raise HTTPException(status_code=409, detail="Hanya draf usulan jurnal yang bisa diubah.")
    body = {"date": payload.date or prop["payload"].get("date"), "description": (payload.description or "").strip()
            or prop["payload"].get("description", ""), "entity_id": prop["entity_id"], "lines": _baris(payload.lines)}
    cek = await _periksa(JournalEntryCreate(**body), actor, prop["entity_id"])
    baru = await db[COLL].find_one_and_update(
        {"id": pid, "status": DRAF, "updated_at": prop.get("updated_at")},
        {"$set": {"payload": body, "total_debit": float(cek["total_debit"]), "updated_at": now_iso()},
         "$addToSet": {"editors": actor.get("id", "")},
         "$push": {"riwayat": {"at": now_iso(), "aksi": "ubah", "oleh": actor.get("name", ""),
                               "oleh_id": actor.get("id", ""), "sebelum": float(prop.get("total_debit") or 0),
                               "sesudah": float(cek["total_debit"])}}},
        projection={"_id": 0}, return_document=ReturnDocument.AFTER)
    if not baru:
        raise HTTPException(status_code=409, detail="Draf jurnal baru saja diubah atau diputus orang lain. Muat ulang.")
    return safe_doc(baru)
