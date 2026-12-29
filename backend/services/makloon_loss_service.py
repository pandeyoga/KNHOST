"""L01 (keputusan owner 2026-10-16) — SUSUT / HILANG BAHAN DI MITRA untuk MKO batal.

Bahan yang tidak kembali dari mitra dicatat per roll:
  * Dalam toleransi wajar → beban perusahaan otomatis: Dr 5-9500 / Cr 1-1350 WIP.
  * Di atas toleransi → WAJIB persetujuan; sesudah disetujui kelebihannya jadi klaim ke
    mitra (Dr 1-1260 Piutang Klaim Mitra) dan bagian dalam toleransi tetap beban.
Toleransi = `step.tolerance_pct` (kontrak mitra × jenis proses → fallback pengaturan kontrak).
Hak terpisah: `makloon_order.record_loss` (catat) dan `makloon_order.approve_loss` (setujui);
pencatat ≠ pemutus diatur `kontrol.susut_makloon.*` (KF-T6; bawaan dua orang, Admin pun).
"""
from typing import Any, Dict, List, Optional

from fastapi import HTTPException

from core_utils import from_cents, new_id, now_iso, safe_doc
from db import db
from services import pintu_status
from services import atomic_claim as _claim
from services import gl_service as gl
from services import stock_bucket_service as sb

EPS = 1e-6


def _find_step(order: Dict[str, Any], seq: int) -> Dict[str, Any]:
    for s in order.get("steps", []):
        if int(s.get("seq", 0)) == int(seq):
            return s
    raise HTTPException(status_code=404, detail=f"Step {seq} tidak ada pada order")


async def nilai_roll_di_mitra(issue_ref: str) -> Dict[str, Dict[str, Any]]:
    """Tinjauan akhir G6 I-1 — roll bahan yang MASIH di mitra untuk langkah ini → `{roll_id: {qty, sen}}`; `sen` =
    `roll_service.roll_value_cents` (pemilik angka buku pembantu WIP, sama dengan rekon MK-1 dan konsumsi kiriman).
    Retur dan susut bahan SPK batal dinilai dari roll yang benar-benar bergerak. Dulu dari `material_value` (nilai bahan
    saat DIKIRIM) dikurangi retur/susut — bahan yang sudah keluar dari WIP lewat kiriman per kiriman (G6-B O9-4) ikut
    terbalik dua kali (1-1300 lebih, klaim mitra berlebih)."""
    from services.roll_service import roll_value_cents
    rows = await db.inventory_rolls.find({"bucket_ref.id": issue_ref, "status": "subcon"},
                                         {"_id": 0, "id": 1, "length_remaining": 1, "unit_cost": 1,
                                          "base_unit_cost": 1}).to_list(None)
    return {r["id"]: {"qty": float(r.get("length_remaining") or 0), "sen": roll_value_cents(r)} for r in rows}


def _tol_used(step: Dict[str, Any]) -> float:
    return sum(float(x.get("within_qty") or 0) for x in step.get("material_losses") or []
               if x["status"] in ("posted", "pending_approval"))


async def _locked(mko_id: str, actor: str, susun):
    """`susun(order)` memeriksa dan menyusun rencananya; sesudah rencana tersimpan di kunci barulah roll, tagihan, dan jurnal
    berubah (`_jalankan`). G7-T3 — mati di tengah = diteruskan `lanjutkan` dari rencana yang sama."""
    lk = await _claim.claim("makloon_orders", mko_id, "material_loss", precondition={"status": "cancelled"},
                            actor=actor, niat={"pelaku": actor})
    try:
        rencana = await susun({k: v for k, v in lk.items() if k != _claim.LOCK})
        await _claim.rencanakan("makloon_orders", lk, rencana)
    except Exception:
        await _claim.release("makloon_orders", mko_id, lk[_claim.LOCK]["token"])
        raise
    return await _jalankan(lk, rencana)


async def lanjutkan(doc: Dict[str, Any], actor: Dict[str, Any]) -> Any:
    """G7-T3 — pelanjut `material_loss`."""
    from services import niat
    return await niat.teruskan_rencana("makloon_orders", doc, "material_loss", _jalankan)


def _issued_total(step: Dict[str, Any], at_partner: float) -> float:
    """Bahan yang dikirim ke mitra (dasar toleransi susut) = kembali + masih di mitra + susut terposting + dipakai
    kiriman per kiriman (tinjauan akhir G6 I-1: bagian itu sudah keluar dari roll di mitra, bukan berkurang dari yang
    dikirim)."""
    from services.makloon_kiriman_service import kiriman_per_kiriman
    lost = sum(float(x.get("qty") or 0) for x in step.get("material_losses") or [] if x["status"] == "posted")
    dipakai = sum(float(k.get("consumed_qty") or 0) for k in kiriman_per_kiriman(step))
    return float(step.get("returned_qty") or 0) + at_partner + lost + dipakai


async def deductible_bills(mko_id: str, seq: int) -> List[Dict[str, Any]]:
    """Tagihan jasa mitra yang masih terbuka (badan usaha sama) — bisa dipotong klaim susut."""
    order = await db.makloon_orders.find_one({"id": mko_id}, {"_id": 0})
    if not order:
        raise HTTPException(status_code=404, detail="Order makloon tidak ditemukan.")
    step = _find_step(order, seq)
    rows = await db.vendor_bills.find(
        {"makloon_id": step.get("makloon_id") or "__none__", "entity_id": order.get("entity_id"),
         "status": {"$in": ["posted", "approved", "awaiting_invoice"]}},   # MP-T4b (K-82) — + menunggu faktur
        {"_id": 0, "id": 1, "bill_number": 1, "grand_total": 1, "total_amount": 1, "amount_paid": 1, "ap_variance_closed": 1, "status": 1, "mko_id": 1}
    ).sort("created_at", -1).to_list(None)
    from services.vendor_bill_service import bill_financials   # PP-22 — sisa tagihan satu rumus
    out = []
    for b in rows:
        b["remaining"] = bill_financials(b)["outstanding"]
        if b["remaining"] > EPS:
            out.append(b)
    return out


async def _deduct(bill_id: str, amount: float, actor: str, reason: str, mko_id: str, seq: int,
                  loss_id: str) -> Dict[str, Any]:
    """Potong tagihan jasa (bersyarat sisa cukup), sekali per catatan susut. → tagihan SEBELUM dipotong (status menentukan
    akun debit jurnal: `awaiting_invoice` = GR/IR, selain itu hutang — MP-T4b K-82)."""
    b = await db.vendor_bills.find_one({"id": bill_id}, {"_id": 0}) or {}
    sudah = next((d for d in b.get("deductions") or [] if d.get("loss_id") == loss_id), None)
    if sudah:   # G7-T3 — dipotong sebelum prosesnya mati
        return {**b, "status": sudah.get("bill_status") or b.get("status")}
    ok = b.get("status") in ("posted", "approved", "awaiting_invoice") and await db.vendor_bills.find_one_and_update(
        {"id": bill_id, "status": b["status"], _claim.LOCK: {"$exists": False}, "deductions.loss_id": {"$ne": loss_id},
         "$expr": {"$lte": [{"$add": [{"$ifNull": ["$amount_paid", 0]}, amount]},
                            {"$add": [{"$ifNull": ["$grand_total", 0]}, 0.01]}]}},
        {"$inc": {"net_amount": -amount, "grand_total": -amount, "claim_deduction": amount,
                  **({"outstanding": -amount} if b.get("outstanding") is not None else {})},
         "$set": {"updated_at": now_iso()},
         "$push": {"deductions": {"at": now_iso(), "amount": amount, "by": actor, "reason": reason, "bill_status": b["status"],
                                  "mko_id": mko_id, "step_seq": seq, "loss_id": loss_id}}})
    if not ok:
        if (await db.vendor_bills.find_one({"id": bill_id}, {_claim.LOCK: 1}) or {}).get(_claim.LOCK):   # sedang dibayar
            await _claim.tolak_kalah("vendor_bills", bill_id)
        raise HTTPException(status_code=409, detail="Sisa tagihan jasa tidak cukup untuk dipotong (atau baru "
                                                    "berubah). Pilih tagihan lain atau tagih ganti rugi.")
    return ok


async def _hitung(step: Dict[str, Any], loss: Dict[str, Any], rolls: List[Dict[str, Any]], *, settle: str = "tagih_ganti",
                  bill_id: str = "") -> Dict[str, Any]:
    """Nilai susut `rolls` (`{id, qty, sen}`, yang masih di mitra) sebelum ada yang berubah: beban, klaim, dan sisa WIP-nya.
    Tinjauan akhir G6 I-1 — nilai = roll yang benar-benar hilang, bukan `material_value`."""
    qty = sum(float(x["qty"]) for x in rolls)
    if qty <= EPS:
        raise HTTPException(status_code=409, detail="Roll yang dicatat hilang sudah tidak berada di mitra "
                                                    "(mungkin sudah diretur). Catat ulang.")
    semua = await nilai_roll_di_mitra(step["issue_ref"])
    value_sen = sum(x["sen"] for x in rolls)
    value, within_qty = from_cents(value_sen), min(float(loss["within_qty"]), qty)
    within_value = round(value * within_qty / qty, 2)
    return {"rolls": rolls, "qty": round(qty, 2), "within_qty": round(within_qty, 2), "over_qty": round(qty - within_qty, 2), "value": value,
            "expense": within_value, "claim": round(value - within_value, 2), "terbuka": from_cents(sum(x["sen"] for x in semua.values()) - value_sen),
            "settle": settle, "bill_id": bill_id if settle == "potong_bon" else ""}


async def _jalankan(lk: Dict[str, Any], r: Dict[str, Any], *, lanjut: bool = False) -> Dict[str, Any]:
    """Rencana susut `r` = `{seq, pelaku, loss, potong, hitung?, ditolak?}`; tanpa `hitung` rollnya tidak bergerak (baru diajukan,
    atau ditolak)."""
    mko_id, token, order = lk["id"], lk[_claim.LOCK]["token"], {k: v for k, v in lk.items() if k != _claim.LOCK}
    step, loss = _find_step(order, r["seq"]), r["loss"]
    try:
        await sb.potong_di_mitra(step["issue_ref"], r["potong"], lanjut=lanjut)
        if r.get("hitung"):
            tagihan = {}
            if r["hitung"]["bill_id"] and r["hitung"]["claim"] > EPS:
                tagihan = await _deduct(r["hitung"]["bill_id"], r["hitung"]["claim"], r["pelaku"], loss.get("reason", ""), mko_id, r["seq"], loss["id"])
    except HTTPException:   # potongan di mitra tidak mengubah milik siapa pun; tagihannya belum terpotong
        await _claim.release("makloon_orders", mko_id, token)
        raise
    if r.get("hitung"):
        await _habiskan(order, step, loss, r["hitung"], r["pelaku"], tagihan, lanjut)
    elif not r.get("ditolak"):
        order.setdefault("timeline", []).append({
            "at": now_iso(), "event": "material_loss_pending",
            "note": f"Step {r['seq']}: susut/hilang {loss['qty']} (di atas toleransi {loss['tolerance_pct']}% sebesar {loss['over_qty']}) "
                    f"menunggu persetujuan — {loss['reason']}"})
    tercatat = step.get("material_losses") or []
    step["material_losses"] = [loss if x["id"] == loss["id"] else x for x in tercatat] + ([] if any(x["id"] == loss["id"] for x in tercatat) else [loss])
    order["updated_at"] = now_iso()
    await pintu_status.ganti("makloon_orders", {"id": mko_id, f"{_claim.LOCK}.token": token}, order)
    return safe_doc(order)


async def _habiskan(order: Dict[str, Any], step: Dict[str, Any], loss: Dict[str, Any], h: Dict[str, Any], actor: str,
                    tagihan: Dict[str, Any], lanjut: bool) -> None:
    ref, ids = step["issue_ref"], [x["id"] for x in h["rolls"]]
    habis = await sb.keluar_dari_ember(ref, "subcon_loss", h["rolls"]) if lanjut else []
    if sisa := [x for x in ids if x not in habis]:
        habis += (await sb.consume_subcon_by_ref(ref, "subcon_loss", roll_ids=sisa))["roll_ids"]
    if set(habis) != set(ids):
        raise HTTPException(status_code=409, detail="Sebagian roll yang dicatat hilang berubah di proses lain. Periksa rollnya di mitra.")
    left = await sb.subcon_qty_by_ref(ref)
    potong_bon = h["settle"] == "potong_bon"
    je = await gl.post_makloon_material_loss(
        mko_id=order["id"], step_seq=int(step["seq"]), part=loss["id"], entity_id=order["entity_id"],
        expense=h["expense"], claim=h["claim"], label=f"{order.get('mko_number')} step{step['seq']}",
        claim_account=("" if not potong_bon else
                       gl.ACC_GRIR if tagihan.get("status") == "awaiting_invoice" else gl.ACC_HUTANG),
        grir_mko_id=tagihan.get("makloon_order_id") or "") or await db.journal_entries.find_one(
        {"source_type": "makloon_material_loss", "source_id": f"{order['id']}:{int(step['seq'])}:{loss['id']}", "status": {"$ne": "void"}}, {"_id": 0, "id": 1})
    step["material_value_open"] = h["terbuka"]
    loss.update({"settle": h["settle"] if h["claim"] > EPS else "", "bill_id": h["bill_id"],
                 "status": "posted", "qty": h["qty"], "within_qty": h["within_qty"],
                 "over_qty": h["over_qty"], "value": h["value"], "expense_value": h["expense"],
                 "claim_value": h["claim"], "consumed_roll_ids": ids,
                 "journal_id": (je or {}).get("id", ""), "posted_at": now_iso(), "posted_by": actor})
    if left <= EPS:
        step.update({"status": "returned", "awaiting_return": False, "returned_at": now_iso(),
                     "return_reason": "ditutup dengan susut/hilang di mitra", "returned_by": actor})
    order["material_at_partner"] = any(s.get("awaiting_return") for s in order.get("steps", []))
    order.setdefault("timeline", []).append({
        "at": now_iso(), "event": "material_loss",
        "note": f"Step {step['seq']}: susut/hilang {h['qty']} {step.get('input_unit') or ''} di "
                f"{step.get('makloon_name') or 'mitra'} — beban {h['expense']:,.0f}, "
                + (f"potong tagihan jasa {h['bill_id']} {h['claim']:,.0f}" if potong_bon else f"klaim mitra {h['claim']:,.0f}")})


async def _rencana_potong(step: Dict[str, Any], partial: List[Dict[str, Any]], pending: set) -> List[Dict[str, Any]]:
    """L04 (keputusan owner 2026-10-16) — susut SEBAGIAN panjang roll: potongannya jadi roll anak yang tetap di mitra
    (bucket sama), lalu roll anak itulah yang dicatat susut. → `[{roll_id, id, qty, sen}]`; `id` = roll itu sendiri bila seluruhnya."""
    from services.roll_service import roll_value_cents
    out = []
    for p in partial:
        rid, q = str(p.get("roll_id") or ""), round(float(p.get("qty") or 0), 2)
        r = await db.inventory_rolls.find_one({"id": rid, "bucket_ref.id": step["issue_ref"], "status": "subcon"},
                                              {"_id": 0, "length_remaining": 1, "unit_cost": 1, "base_unit_cost": 1})
        if not r or rid in pending:
            raise HTTPException(status_code=409, detail="Roll yang dipilih tidak (lagi) berada di mitra atau sedang menunggu persetujuan.")
        panjang = float(r["length_remaining"])
        if q <= 0 or q > panjang + EPS:
            raise HTTPException(status_code=400, detail=f"Qty susut sebagian harus > 0 dan ≤ sisa roll {r['length_remaining']:g}.")
        utuh = q >= panjang - 0.01
        out.append({"roll_id": rid, "id": rid if utuh else new_id("roll"), "qty": panjang if utuh else q,
                    "sen": roll_value_cents(r if utuh else {**r, "length_remaining": q})})
    return out


async def record_loss(mko_id: str, seq: int, *, roll_ids: Optional[List[str]], reason: str,
                      actor: Dict[str, Any], partial: Optional[List[Dict[str, Any]]] = None) -> Dict[str, Any]:
    if len((reason or "").strip()) < 5:
        raise HTTPException(status_code=400, detail="Keterangan susut/hilang wajib (min. 5 karakter).")
    name = actor.get("name", "")
    from services.niat import kunci_niat
    kirim = kunci_niat("susut_bahan", [mko_id, seq, roll_ids, partial])
    if kirim and (kini := await db.makloon_orders.find_one({"id": mko_id, "steps.material_losses.kirim": kirim}, {"_id": 0})):
        return safe_doc(kini)   # G7-T3 — permintaan yang sama, sudah dituntaskan sesudah prosesnya mati

    async def susun(order):
        step = _find_step(order, seq)
        if step.get("status") != "issued" or not step.get("awaiting_return"):
            raise HTTPException(status_code=409, detail=f"Langkah {seq} tidak punya bahan yang masih di mitra.")
        pending = {r for x in step.get("material_losses") or [] if x["status"] == "pending_approval" for r in x["roll_ids"]}
        di_mitra = {k: v for k, v in (await nilai_roll_di_mitra(step["issue_ref"])).items() if k not in pending}
        ids = list(roll_ids) if roll_ids is not None else None
        tidak_ada = HTTPException(status_code=409, detail="Roll yang dipilih tidak (lagi) berada di mitra atau sedang menunggu persetujuan.")
        if ids and partial is not None and set(ids) - set(di_mitra):
            raise tidak_ada
        potong: List[Dict[str, Any]] = []
        if partial is not None:
            pids = [str(p.get("roll_id") or "") for p in partial]
            if len(set(pids + (ids or []))) != len(pids) + len(ids or []):
                raise HTTPException(status_code=400, detail="Satu roll hanya boleh muncul sekali (pilih utuh ATAU sebagian).")
            potong = await _rencana_potong(step, partial, pending)
            ids = ids or []
        if ids is not None and not ids and not potong:
            raise HTTPException(status_code=400, detail="Pilih minimal satu roll yang susut/hilang.")
        rolls = [{"id": r, **di_mitra[r]} for r in dict.fromkeys(di_mitra if ids is None else ids) if r in di_mitra] + [
            {k: c[k] for k in ("id", "qty", "sen")} for c in potong]
        if not rolls:
            raise tidak_ada
        qty = round(sum(float(r["qty"]) for r in rolls), 2)
        at_partner = await sb.subcon_qty_by_ref(step["issue_ref"])
        pct = float(step.get("tolerance_pct") or 0)
        tol_total = _issued_total(step, at_partner) * pct / 100.0
        within = round(max(0.0, min(qty, tol_total - _tol_used(step))), 2)
        loss = {"id": new_id("mloss"), "roll_ids": [r["id"] for r in rolls], "qty": qty, "within_qty": within,
                "over_qty": round(qty - within, 2), "tolerance_pct": pct, "reason": reason.strip(),
                "recorded_by": name, "recorded_by_id": actor.get("id", ""), "recorded_at": now_iso(),
                "status": "pending_approval" if qty - within > EPS else "auto", **({"kirim": kirim} if kirim else {})}
        rencana = {"seq": int(seq), "pelaku": name, "loss": loss, "potong": [c for c in potong if c["id"] != c["roll_id"]]}
        if loss["status"] == "auto":
            # PK-37 (K-03) — susut dalam toleransi langsung dijurnal: PERIKSA periode (belum ada yang disimpan).
            from services.book_date import periksa_periode_dokumen_409
            await periksa_periode_dokumen_409(order.get("entity_id") or "", None, jenis="klaim makloon")
            rencana["hitung"] = await _hitung(step, loss, rolls)
        return rencana
    return await _locked(mko_id, name, susun)


async def decide_loss(mko_id: str, seq: int, loss_id: str, *, approve: bool, note: str,
                      actor: Dict[str, Any], settle: str = "tagih_ganti", bill_id: str = "") -> Dict[str, Any]:
    name = actor.get("name", "")
    if settle not in ("tagih_ganti", "potong_bon"):
        raise HTTPException(status_code=400, detail="Cara penyelesaian: tagih_ganti atau potong_bon.")
    if approve and settle == "potong_bon" and not bill_id:
        raise HTTPException(status_code=400, detail="Pilih tagihan jasa mitra yang akan dipotong.")
    if approve:   # PK-37 (K-03) — PERIKSA periode buku hari ini sebelum order dikunci & susut dijurnal
        from services.book_date import periksa_periode_dokumen_409
        _o = await db.makloon_orders.find_one({"id": mko_id}, {"_id": 0, "entity_id": 1}) or {}
        await periksa_periode_dokumen_409(_o.get("entity_id") or "", None, jenis="klaim makloon")

    async def susun(order):
        step = _find_step(order, seq)
        loss = next((x for x in step.get("material_losses") or [] if x["id"] == loss_id), None)
        if not loss:
            raise HTTPException(status_code=404, detail="Catatan susut tidak ditemukan.")
        if loss["status"] != "pending_approval":
            raise HTTPException(status_code=409, detail="Catatan susut ini sudah diputuskan.")
        # KF-T6 — pencatat ≠ pemutus dari `kontrol.susut_makloon.*` (Admin tetap dua orang: `admin_tetap_dua_orang`).
        from services import dual_control as _dc
        await _dc.tolak_bila_pelaku_sama("susut_makloon", {**loss, "id": loss_id}, actor,
                                         order.get("entity_id", ""), nominal=float(loss.get("value") or 0),
                                         pengaju=[loss.get("recorded_by_id")],
                                         # G1-A (09-CC-04) — aksi sebenarnya ke jejak putus-sendiri
                                         tindakan="approve" if approve else "reject")
        loss.update({"decided_by": name, "decided_at": now_iso(), "decision_note": (note or "").strip()})
        if approve:
            if settle == "potong_bon":
                ok = {b["id"] for b in await deductible_bills(mko_id, seq)}
                if bill_id not in ok:
                    raise HTTPException(status_code=400, detail="Tagihan bukan milik mitra ini / sudah lunas.")
            di_mitra = await nilai_roll_di_mitra(step["issue_ref"])
            hitung = await _hitung(step, loss, [{"id": r, **di_mitra[r]} for r in loss["roll_ids"] if r in di_mitra], settle=settle, bill_id=bill_id)
        elif len((note or "").strip()) < 5:
            raise HTTPException(status_code=400, detail="Alasan menolak wajib (min. 5 karakter).")
        else:
            loss["status"] = "rejected"
        return {"seq": int(seq), "pelaku": name, "loss": loss, "potong": [], **({"hitung": hitung} if approve else {"ditolak": True})}
    return await _locked(mko_id, name, susun)
