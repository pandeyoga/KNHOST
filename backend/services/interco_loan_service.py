"""FASE E-7 (E7f) — **PINJAMAN UANG ANTAR-PT** (`<ENT>/ICL-#####`).

Keputusan pemilik (E7.7): dua jalur antar-PT yang MEMANG terjadi dibangun — salah
satunya pinjaman uang. Sebelum ini praktiknya "transfer saja dari rekening PT A ke
PT B", lalu uang itu tercatat sebagai entah apa (atau tidak tercatat), sehingga
utang-piutang antar-PT tidak pernah cocok dan konsolidasi menggelembung.

**Dokumen kembar** (pola G-6): satu baris di PT pemberi (`role="lender"`, piutang) dan
satu di PT penerima (`role="borrower"`, utang), saling menunjuk lewat `pair_id`.
Siklus: `draft` → `disbursed` → (`partially_repaid`) → `repaid` · `cancelled`.

Setiap peristiwa uang = mutasi kas KEMBAR + jurnal di DUA buku:

    Pencairan   pemberi : Dr 1-1250 IC-AR / Cr Kas
                penerima: Dr Kas          / Cr 2-1250 IC-AP
    Angsuran    penerima: Dr 2-1250 IC-AP / Cr Kas
                pemberi : Dr Kas          / Cr 1-1250 IC-AR

Bunga **tidak diakru** sistem (pemilik tidak memintanya). `interest_note` ada supaya
kesepakatannya bisa DITULIS & terbaca — lebih jujur kosong daripada angka karangan.
Saldonya masuk papan pasangan PT sebagai saldo NON-DAGANG dan ikut dieliminasi
otomatis di konsolidasi grup.
"""
from typing import Any, Dict, List, Optional

from db import db
from core_utils import new_id, next_doc_number, now_iso, rupiah, safe_doc, timeline_entry
from services import gl_service
from services import interco_money_service as money
from services.book_date import tanggal_buku   # PK-37

COLL = "interco_loans"
EPS = 0.01

STATUS_DRAFT = "draft"
STATUS_DISBURSED = "disbursed"
STATUS_PARTIAL = "partially_repaid"
STATUS_REPAID = "repaid"
STATUS_CANCELLED = "cancelled"
STATUS_LABEL = {
    STATUS_DRAFT: "Draf (belum dicairkan)",
    STATUS_DISBURSED: "Sudah dicairkan",
    STATUS_PARTIAL: "Diangsur sebagian",
    STATUS_REPAID: "Lunas",
    STATUS_CANCELLED: "Dibatalkan",
}
OPEN_STATUSES = (STATUS_DISBURSED, STATUS_PARTIAL)

#: PK-25 (FX-11) — jenis dokumen kembar di koleksi ini. Dokumen lama tanpa `kind` = pinjaman.
KIND_PINJAMAN = "pinjaman"
KIND_SALAH_TRANSFER = "salah_transfer"
KIND_LABEL = {KIND_PINJAMAN: "Pinjaman antar-PT", KIND_SALAH_TRANSFER: "Titipan salah transfer"}


class LoanError(ValueError):
    """Kesalahan ber-kalimat siap tampil."""


async def _load_pair(pair_id: str) -> Dict[str, Dict[str, Any]]:
    docs = await db[COLL].find({"pair_id": pair_id}, {"_id": 0}).to_list(2)
    if len(docs) != 2:
        raise LoanError("Pasangan dokumen pinjaman tidak lengkap.")
    return {"lender": next(d for d in docs if d.get("role") == "lender"),
            "borrower": next(d for d in docs if d.get("role") == "borrower")}


async def get_pair(pair_id: str) -> Dict[str, Any]:
    p = await _load_pair(pair_id)
    return {"pair_id": pair_id, "lender": safe_doc(p["lender"]),
            "borrower": safe_doc(p["borrower"])}


async def get_one(loan_id: str) -> Optional[Dict[str, Any]]:
    doc = await db[COLL].find_one({"id": loan_id}, {"_id": 0})
    return await get_pair(doc["pair_id"]) if doc else None


async def list_loans(query: Dict[str, Any], limit: int = 300) -> List[Dict[str, Any]]:
    rows = await db[COLL].find(query, {"_id": 0}).sort("created_at", -1).to_list(limit)
    return [safe_doc(r) for r in rows]


async def summary(query: Dict[str, Any]) -> Dict[str, Any]:
    rows = await db[COLL].find(query, {"_id": 0}).to_list(2000)
    by_status: Dict[str, int] = {}
    lent = borrowed = 0.0
    for r in rows:
        by_status[r.get("status", "?")] = by_status.get(r.get("status", "?"), 0) + 1
        if r.get("status") in OPEN_STATUSES:
            if r.get("role") == "lender":
                lent += float(r.get("outstanding") or 0)
            else:
                borrowed += float(r.get("outstanding") or 0)
    return {"total": len(rows), "by_status": by_status,
            "outstanding_lent": round(lent, 2), "outstanding_borrowed": round(borrowed, 2)}


async def create(payload: Dict[str, Any], actor: Dict[str, Any]) -> Dict[str, Any]:
    lender = (payload.get("lender_entity_id") or "").strip()
    borrower = (payload.get("borrower_entity_id") or "").strip()
    snaps = await money.assert_pair(lender, borrower, what="Pinjaman antar-PT")
    principal = round(float(payload.get("principal") or 0), 2)
    if principal <= EPS:
        raise LoanError("Jumlah pinjaman harus lebih dari 0.")
    purpose = (payload.get("purpose") or "").strip()
    if len(purpose) < 5:
        raise LoanError(
            "Tujuan pinjaman wajib diisi (minimal 5 huruf) — uang berpindah antar badan "
            "hukum, jadi sebabnya harus bisa dibaca auditor & pemeriksa pajak.")

    pair_id = new_id("iclp")
    lender_id, borrower_id = new_id("icl"), new_id("icl")
    num_l = await next_doc_number(COLL, "number", "ICL-", entity_id=lender)
    num_b = await next_doc_number(COLL, "number", "ICL-", entity_id=borrower)
    ts = now_iso()
    common = {
        "pair_id": pair_id, "kind": KIND_PINJAMAN,
        "lender_entity_id": lender, "lender_entity_name": snaps["a"]["name"],
        "borrower_entity_id": borrower, "borrower_entity_name": snaps["b"]["name"],
        "principal": principal, "outstanding": principal, "repaid_amount": 0.0,
        "purpose": purpose,
        "interest_note": (payload.get("interest_note") or "").strip(),
        "agreed_return_date": (payload.get("agreed_return_date") or "").strip(),
        "doc_date": (payload.get("doc_date") or tanggal_buku()),   # PK-37 — bawaan hari ini WIB
        "notes": (payload.get("notes") or "").strip(),
        "status": STATUS_DRAFT, "repayments": [],
        "disbursed_at": "", "disbursed_by": "",
        "timeline": [timeline_entry(STATUS_DRAFT, "Pinjaman antar-PT dibuat",
                                   actor.get("name", ""),
                                   f"{rupiah(principal)} · {purpose}")],
        "created_at": ts, "created_by": actor.get("name", ""),
        "updated_at": ts, "updated_by": actor.get("name", ""),
    }
    await db[COLL].insert_many([
        {**common, "id": lender_id, "number": num_l, "role": "lender",
         "entity_id": lender, "counterpart_id": borrower_id, "counterpart_number": num_b},
        {**common, "id": borrower_id, "number": num_b, "role": "borrower",
         "entity_id": borrower, "counterpart_id": lender_id, "counterpart_number": num_l},
    ])
    return await get_pair(pair_id)


def case_pair_id(case_id: str) -> str:
    """Id pasangan dokumen antar-PT yang lahir dari kasus keuangan — tetap per kasus (`iclp_case_{id kasus}`)."""
    return f"iclp_case_{case_id}"


async def create_from_case(*, case: Dict[str, Any], owner_entity_id: str, receiver_entity_id: str,
                           amount: float, actor: Dict[str, Any]) -> Dict[str, Any]:
    """PK-25 (FX-11) — pelanggan membayar ke PT yang salah: sepasang dokumen antar-PT `kind="salah_transfer"`.

    PT pemilik tagihan = pemberi (`role="lender"`, piutang 1-1250), PT penerima uang = peminjam (`role="borrower"`,
    utang 2-1250); `status="disbursed"`, `outstanding = amount`. TANPA kas dan TANPA jurnal pencairan: uangnya sudah di
    PT penerima dan jurnal kedua buku diterbitkan penyelesaian kasus (jurnal kembar `finance_case`). Id dokumen dan
    `pair_id` tetap per kasus → sisip bersyarat (`$setOnInsert`), panggilan ulang mengembalikan pasangan yang sama tanpa
    memakai nomor baru. Sesudahnya saldo pasangan PT + eliminasi disegarkan (`_after_change`). Pelunasannya memakai
    `repay` yang ada (kas kembar + jurnal di dua buku)."""
    pair_id = case_pair_id(case["id"])
    if await db[COLL].count_documents({"pair_id": pair_id}) >= 2:
        return await get_pair(pair_id)
    snaps = await money.assert_pair(owner_entity_id, receiver_entity_id, what="Dokumen antar-PT salah transfer")
    amount = round(float(amount or 0), 2)
    if amount <= EPS:
        raise LoanError("Nominal dokumen antar-PT harus lebih dari 0.")
    lender_id, borrower_id = f"icl_case_{case['id']}_l", f"icl_case_{case['id']}_b"
    ada = {d["id"]: d async for d in db[COLL].find({"id": {"$in": [lender_id, borrower_id]}}, {"_id": 0})}
    num_l = (ada.get(lender_id) or {}).get("number") or await next_doc_number(
        COLL, "number", "ICL-", entity_id=owner_entity_id)
    num_b = (ada.get(borrower_id) or {}).get("number") or await next_doc_number(
        COLL, "number", "ICL-", entity_id=receiver_entity_id)
    num_case = case.get("number") or case["id"]
    ts = now_iso()
    who = actor.get("name", "") if isinstance(actor, dict) else str(actor or "")
    common = {
        "pair_id": pair_id, "kind": KIND_SALAH_TRANSFER,
        "origin": {"kind": "finance_case", "id": case["id"], "number": num_case},
        "lender_entity_id": owner_entity_id, "lender_entity_name": snaps["a"]["name"],
        "borrower_entity_id": receiver_entity_id, "borrower_entity_name": snaps["b"]["name"],
        "principal": amount, "outstanding": amount, "repaid_amount": 0.0,
        "purpose": f"Pelanggan membayar ke PT yang salah — kasus {num_case}",
        "interest_note": "", "agreed_return_date": "", "doc_date": tanggal_buku(), "notes": "",
        "status": STATUS_DISBURSED, "repayments": [],
        "disbursed_at": ts, "disbursed_by": who,
        "timeline": [timeline_entry(STATUS_DISBURSED, "Dokumen antar-PT lahir dari kasus keuangan", who,
                                    f"{rupiah(amount)} · pelanggan membayar ke {snaps['b']['name']}, tagihannya milik "
                                    f"{snaps['a']['name']} (kasus {num_case})")],
        "created_at": ts, "created_by": who, "updated_at": ts, "updated_by": who,
    }
    for doc in ({**common, "id": lender_id, "number": num_l, "role": "lender", "entity_id": owner_entity_id,
                 "counterpart_id": borrower_id, "counterpart_number": num_b},
                {**common, "id": borrower_id, "number": num_b, "role": "borrower", "entity_id": receiver_entity_id,
                 "counterpart_id": lender_id, "counterpart_number": num_l}):
        await db[COLL].update_one({"id": doc["id"]}, {"$setOnInsert": doc}, upsert=True)
    await _after_change(pair_id)
    return await get_pair(pair_id)


async def _set_pair(pair_id: str, upd: Dict[str, Any],
                    event: Optional[Dict[str, Any]] = None) -> None:
    ops: Dict[str, Any] = {"$set": {**upd, "updated_at": now_iso()}}
    if event:
        ops["$push"] = {"timeline": event}
    await db[COLL].update_many({"pair_id": pair_id}, ops)


async def _approval_gate(entity_id: str, amount: float, actor: Dict[str, Any]) -> None:
    """Siapa yang boleh mencairkan — KP-T4: Aturan Persetujuan jenis `interco_loan` (dulu ambang & peran
    `antar_entitas.*` dengan peta peringkat pribadi {manager, admin}; kini baris bawaannya). Izin `interco.approve`
    diperiksa router."""
    from services import approval_policy_service as _aps
    res = await _aps.can_decide("interco_loan", entity_id or None, float(amount or 0), actor or {},
                                check_permission=False)
    if not res["allowed"]:
        raise LoanError(res["message"] + " Minta orang dengan wewenang itu yang mencairkan.")


async def disburse(loan_id: str, actor: Dict[str, Any]) -> Dict[str, Any]:
    doc = await db[COLL].find_one({"id": loan_id}, {"_id": 0})
    if not doc:
        raise LoanError("Pinjaman tidak ditemukan.")
    if doc["status"] != STATUS_DRAFT:
        raise LoanError(f"Hanya draf yang bisa dicairkan (status sekarang: "
                        f"{STATUS_LABEL.get(doc['status'], doc['status'])}).")
    lender, borrower = doc["lender_entity_id"], doc["borrower_entity_id"]
    await money.assert_pair(lender, borrower, what="Pencairan pinjaman antar-PT")
    amount = round(float(doc["principal"]), 2)
    await _approval_gate(lender, amount, actor)

    kas = await money.twin_cash(
        out_entity=lender, in_entity=borrower, amount=amount,
        category="pinjaman antar-PT",
        description=f"Pencairan pinjaman ke {doc['borrower_entity_name']} — {doc['purpose']}",
        ref_type="interco_loan", ref_id=doc["pair_id"], actor=actor.get("name", "system"))
    # Kas & Bank 1 — akun kas tiap buku = akun rekening kas kembarnya (`akun_kas`; PT belum aktif: akun lama)
    await money.twin_je(
        source_type="interco_loan", pair_id=doc["pair_id"], suffix="disburse",
        entity_a=lender,
        lines_a=money.pair_line(gl_service.ACC_IC_AR, await money.akun_kas_dokumen(kas["out"]), amount,
                                f"Pinjaman kepada {doc['borrower_entity_name']}"),
        entity_b=borrower,
        lines_b=money.pair_line(await money.akun_kas_dokumen(kas["in"]), gl_service.ACC_IC_AP, amount,
                                f"Pinjaman dari {doc['lender_entity_name']}"),
        label=f"Pinjaman antar-PT {doc.get('number', '')}")

    await _set_pair(doc["pair_id"], {
        "status": STATUS_DISBURSED, "outstanding": amount,
        "disbursed_at": now_iso(), "disbursed_by": actor.get("name", "")},
        timeline_entry(STATUS_DISBURSED, "Pinjaman dicairkan", actor.get("name", ""),
                       f"{rupiah(amount)} berpindah dari {doc['lender_entity_name']} ke "
                       f"{doc['borrower_entity_name']}"))
    await _after_change(doc["pair_id"])
    return await get_pair(doc["pair_id"])


async def repay(loan_id: str, actor: Dict[str, Any], amount: float,
                note: str = "") -> Dict[str, Any]:
    doc = await db[COLL].find_one({"id": loan_id}, {"_id": 0})
    if not doc:
        raise LoanError("Pinjaman tidak ditemukan.")
    if doc["status"] not in OPEN_STATUSES:
        raise LoanError(f"Hanya pinjaman yang sudah dicairkan bisa diangsur (status "
                        f"sekarang: {STATUS_LABEL.get(doc['status'], doc['status'])}).")
    amount = round(float(amount or 0), 2)
    out = round(float(doc.get("outstanding") or 0), 2)
    if amount <= EPS:
        raise LoanError("Nominal angsuran harus lebih dari 0.")
    if amount > out + EPS:
        raise LoanError(f"Angsuran {rupiah(amount)} melebihi sisa pinjaman ({rupiah(out)}).")
    lender, borrower = doc["lender_entity_id"], doc["borrower_entity_id"]
    seq = len(doc.get("repayments") or []) + 1
    ref_id = f"{doc['pair_id']}:rp{seq}"

    kas = await money.twin_cash(
        out_entity=borrower, in_entity=lender, amount=amount,
        category="angsuran pinjaman antar-PT",
        description=(f"Angsuran #{seq} pinjaman ke {doc['lender_entity_name']}"
                     + (f" — {note}" if note else "")),
        ref_type="interco_loan_repayment", ref_id=ref_id, actor=actor.get("name", "system"))
    await money.twin_je(
        source_type="interco_loan_repayment", pair_id=doc["pair_id"], suffix=f"rp{seq}",
        entity_a=borrower,
        lines_a=money.pair_line(gl_service.ACC_IC_AP, await money.akun_kas_dokumen(kas["out"]), amount,
                                f"Angsuran pinjaman ke {doc['lender_entity_name']}"),
        entity_b=lender,
        lines_b=money.pair_line(await money.akun_kas_dokumen(kas["in"]), gl_service.ACC_IC_AR, amount,
                                f"Terima angsuran dari {doc['borrower_entity_name']}"),
        label=f"Angsuran pinjaman antar-PT #{seq}")

    new_out = round(max(out - amount, 0.0), 2)
    status = STATUS_REPAID if new_out <= EPS else STATUS_PARTIAL
    await db[COLL].update_many({"pair_id": doc["pair_id"]}, {
        "$set": {"outstanding": new_out,
                 "repaid_amount": round(float(doc.get("repaid_amount") or 0) + amount, 2),
                 "status": status, "updated_at": now_iso(),
                 "updated_by": actor.get("name", "")},
        "$push": {"repayments": {"seq": seq, "amount": amount, "at": now_iso(),
                                 "by": actor.get("name", ""), "note": (note or "").strip()},
                  "timeline": timeline_entry(
                      status, f"Angsuran #{seq} diterima", actor.get("name", ""),
                      f"{rupiah(amount)} · sisa {rupiah(new_out)}")}})
    await _after_change(doc["pair_id"])
    return await get_pair(doc["pair_id"])


async def cancel(loan_id: str, actor: Dict[str, Any], reason: str = "") -> Dict[str, Any]:
    doc = await db[COLL].find_one({"id": loan_id}, {"_id": 0})
    if not doc:
        raise LoanError("Pinjaman tidak ditemukan.")
    if doc["status"] != STATUS_DRAFT:
        raise LoanError(
            "Hanya draf yang bisa dibatalkan. Pinjaman yang uangnya SUDAH berpindah tidak "
            "dihapus — ia dilunasi lewat angsuran supaya jejak uangnya utuh.")
    await _set_pair(doc["pair_id"], {"status": STATUS_CANCELLED, "outstanding": 0.0},
                    timeline_entry(STATUS_CANCELLED, "Pinjaman dibatalkan",
                                   actor.get("name", ""), (reason or "").strip()))
    return await get_pair(doc["pair_id"])


async def _after_change(pair_id: str) -> None:
    """Saldo pasangan PT + eliminasi konsolidasi disegarkan otomatis (bukan tugas manual)."""
    lender = (await _load_pair(pair_id))["lender"]
    await money.refresh_pair_exposure(lender["lender_entity_id"], lender["borrower_entity_id"])
    for _ in range(3):   # G7-T (UANG-11) — sisanya berubah selama ditulis (angsuran lain) → tulis ulang dengan yang terkini
        await money.sync_non_trade_elimination(
            source_key=f"loan:{pair_id}", pair_id=pair_id,
            from_entity=lender["lender_entity_id"], to_entity=lender["borrower_entity_id"],
            outstanding=float(lender.get("outstanding") or 0),
            label=f"pinjaman {lender.get('number', '')}",
            extra_note=f"Tujuan: {lender.get('purpose', '')}")
        kini = (await _load_pair(pair_id))["lender"]
        if kini.get("outstanding") == lender.get("outstanding"):
            break
        lender = kini
