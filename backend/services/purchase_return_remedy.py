"""FIX-6 (keputusan pemilik 10 Nov 2026, D2 · audit B2a FLW-IN-11) — TOLAK QC + RETUR KE SUPPLIER dipilih PER KASUS.

Saat roll ditolak QC dengan tindakan "retur ke supplier", penolak WAJIB memilih penyelesaiannya (beralasan, K-14,
beraudit) — tercatat di dokumen retur beli (`remedy`) dan dieksekusi saat retur beli DISETUJUI:

* **Ganti barang** (`replace`) — supplier mengirim pengganti. PO DIBUKA LAGI: `received_qty` baris dikurangi qty yang
  diretur (`replaced_qty` mencatatnya), status PO → `partial`, dan tugas terima SISA (`waiting_goods`) lahir untuk qty
  itu (`goods_receipt_close_service.ensure_remainder_task`, ditandai `replacement_for_return`). Hutang TIDAK berubah
  (tagihan tetap untuk qty penuh). Jurnal: PEMBALIK GR-IR Dr GR-IR / Cr Persediaan (neto) — barang pengganti nanti
  diposting GR baru (Dr Persediaan / Cr GR-IR) sehingga GR-IR seimbang dengan tagihan supplier.
* **Potong tagihan** (`bill_cut`) — tidak ada pengganti; tagihan supplier dikurangi lewat dokumen retur beli yang
  sudah ada (Nota Debit): `returned_amount` PO (AP) naik sebesar nilai bruto, `returned_qty` baris mencatat qty yang
  diretur (keterangan di PO). R0 (15 Nov): qty tertagih dikurangi SATU kali oleh aturan PK-28
  (`vendor_bill_service.returned_unbilled_map`, retur ber-dasar GR/IR = belum ditagih), bukan oleh `returned_qty`. Jurnal:
    - PO SUDAH ditagih (tagihan supplier diposting) → Dr Hutang (bruto) / Cr Persediaan (neto) / Cr PPN Masukan (jalur
      Nota Debit lama, `gl_service.post_purchase_return`);
    - PO BELUM ditagih → PEMBALIK GR-IR Dr GR-IR / Cr Persediaan (neto, tanpa PPN — PPN baru diakui saat tagihan).
  PO yang sudah diterima penuh → DITUTUP KURANG (`closed_short`, rekonsiliasi `po_close_settlement_service`); PO yang
  masih menunggu qty lain tetap terbuka (tidak menunggu pengganti untuk qty yang diretur).

Pembalikan saat retur beli DIKOREKSI (reverse): `undo()` mengembalikan `received_qty`/`replaced_qty`/`returned_qty`,
membatalkan tugas pengganti yang belum menerima barang (bila sudah menerima → koreksi DITOLAK), dan memulihkan status
PO sebelum retur. Retur yang DITOLAK sebelum disetujui (`on_reject`): roll tolak QC kembali sebagai barang rusak.
"""
from __future__ import annotations

from typing import Any, Dict, Optional

from core_utils import now_iso
from db import db
from services import pintu_status

REMEDIES: Dict[str, str] = {"replace": "Ganti barang", "bill_cut": "Potong tagihan"}
REMEDY_HINT: Dict[str, str] = {
    "replace": "PO dibuka lagi dengan tugas terima sisa sebesar qty yang diretur; tagihan supplier tetap.",
    "bill_cut": "PO ditutup kurang; tagihan supplier dikurangi (Nota Debit) dengan jurnal pembalik GR-IR.",
}
EPS = 0.001


def validate_choice(choice: Any, reason: Any) -> Dict[str, Any]:
    """Pilihan wajib + alasan K-14 (≥ 5 huruf). ValueError berbahasa Indonesia bila tidak sah."""
    c = str(choice or "").strip().lower()
    if c not in REMEDIES:
        raise ValueError("Pilih penyelesaian retur ke supplier: 'Ganti barang' (PO dibuka lagi, tugas terima sisa) atau "
                         "'Potong tagihan' (PO ditutup kurang, tagihan dikurangi).")
    from input_rules import reason_problem
    msg = reason_problem(reason, label="Alasan pilihan retur ke supplier")
    if msg:
        raise ValueError(msg)
    return {"choice": c, "label": REMEDIES[c], "reason": str(reason).strip()}


async def record_choice(pret: Dict[str, Any], remedy: Dict[str, Any], actor: Dict[str, Any],
                        task: Dict[str, Any]) -> Dict[str, Any]:
    rec = {**remedy, "hint": REMEDY_HINT[remedy["choice"]], "by": actor.get("name", ""), "by_id": actor.get("id", ""),
           "at": now_iso(), "task_id": task.get("id", ""), "po_applied": False}
    await db.purchase_returns.update_one({"id": pret["id"]}, {"$set": {"remedy": rec}})
    from dependencies import audit
    await audit(actor.get("name", ""), "purchase_return_remedy_chosen", "purchase_return", pret["id"],
                {"number": pret.get("number", ""), "choice": rec["choice"], "po_number": pret.get("po_number", ""),
                 "task_id": rec["task_id"]}, reason=rec["reason"], scope_entity_id=pret.get("entity_id") or "")
    return rec


async def po_billed(po_id: str) -> bool:
    if not po_id:
        return False
    from services.isi_tagihan import saringan_po
    return bool(await db.vendor_bills.find_one({**saringan_po([po_id]), "status": {"$in": ["posted", "paid"]}},
                                               {"_id": 0, "id": 1}))


def _line(ret: Dict[str, Any]) -> Dict[str, Any]:
    it = (ret.get("items") or [{}])[0]
    return {"product_id": it.get("product_id", ""), "qty": round(float(it.get("quantity") or 0), 4),
            "unit": it.get("unit", "")}


def _timeline(event: str, title: str, actor: str, note: str) -> Dict[str, Any]:
    from core_utils import timeline_entry
    return timeline_entry(event, title, actor, note)


async def sekali_di_po(po_id: str, kunci: str, ubah: Dict[str, Any], syarat: Dict[str, Any]) -> bool:
    """G7-T2 — perubahan JUMLAH di PO karena retur, tepat sekali per `kunci` (tercatat di PO pada tulisan yang sama): diulang sesudah
    server mati tidak menghitung dua kali. → benar bila perubahannya sudah ada, sekarang atau sebelumnya."""
    res = await pintu_status.tulis(   # bukan perubahan status; lewat pintunya karena isinya diteruskan pemanggil
        "purchase_orders", {"id": po_id, "retur_tercatat": {"$ne": kunci}, **syarat},
        {**ubah, "$set": {"updated_at": now_iso()}, "$push": {**ubah.get("$push", {}), "retur_tercatat": kunci}})
    return bool(res.modified_count or await db.purchase_orders.find_one({"id": po_id, "retur_tercatat": kunci}, {"_id": 1}))


async def hutang_po_sekali(po_id: str, kunci: str, nilai: float) -> None:
    """Nilai retur yang mengurangi (atau, saat dibatalkan, mengembalikan) hutang PO, lalu status bayarnya."""
    from routers.purchase_orders import recompute_po_payment_status
    await sekali_di_po(po_id, kunci, {"$inc": {"returned_amount": nilai}}, {})
    await recompute_po_payment_status(po_id)


async def _status_po_asal(ret: Dict[str, Any], po: Dict[str, Any]) -> str:
    """Status PO sebelum retur ini mengubahnya; dicatat di returnya dulu karena percobaan yang terputus bisa sudah mengubahnya."""
    asal = (ret.get("remedy") or {}).get("po_status_asal")
    if asal is None:
        asal = po.get("status", "")
        await db.purchase_returns.update_one({"id": ret["id"]}, {"$set": {"remedy.po_status_asal": asal}})
    return asal


async def apply_on_approve(ret: Dict[str, Any], actor: str) -> Dict[str, Any]:
    """Eksekusi pilihan saat retur beli DISETUJUI: AP (potong tagihan) dan efek PO. Idempoten per efek. Jurnalnya
    diposting `purchase_return_service` lewat satu pintu `post_purchase_return` (R0, 15 Nov)."""
    rem = dict(ret.get("remedy") or {})
    choice = rem.get("choice")
    ln = _line(ret)
    po_id = ret.get("po_id") or ""
    gross = round(float(ret.get("grand_total") or (float(ret.get("total_amount") or 0)
                                                    + float(ret.get("ppn_amount") or 0))), 2)
    billed = await po_billed(po_id)
    out: Dict[str, Any] = {"choice": choice}
    # 1) AP — hanya potong tagihan (AP turun sebesar bruto, satu kali).
    if choice == "bill_cut" and po_id and not ret.get("ap_adjusted"):
        await hutang_po_sekali(po_id, f"{ret['id']}:hutang", gross)
        await db.purchase_returns.update_one({"id": ret["id"]}, {"$set": {"ap_adjusted": True}})
    elif choice == "replace":
        await db.purchase_returns.update_one({"id": ret["id"]}, {"$set": {"ap_adjusted": False}})
    # 2) Jurnal — R0 (integrasi dengan PK-28, 15 Nov): TIDAK diposting di sini. `purchase_return_service` memposting satu
    #    kali lewat `gl_service.post_purchase_return` dengan `ap_basis` = `gr_ir` untuk ganti barang / belum ditagih
    #    (pembalik GR-IR neto tanpa PPN, + nilai buku roll PK-27) atau `hutang` untuk potong tagihan yang sudah ditagih
    #    (Nota Debit ke Hutang). `gl_mode` di bawah hanya keterangan untuk layar & uji.
    out["gl_mode"] = "debit_note_ap" if (choice == "bill_cut" and billed) else "grir_reversal_net"
    # 3) PO — sekali (`remedy.po_applied`).
    if po_id and not rem.get("po_applied"):
        out.update(await (_reopen_for_replacement(ret, ln, actor) if choice == "replace"
                          else _close_short_for_bill_cut(ret, ln, actor)))
    elif po_id:
        out.update(rem.get("po_result") or {})
    if po_id:
        await _samakan_permintaan(ret, actor)
    return out


async def _samakan_permintaan(ret: Dict[str, Any], actor: str) -> None:
    """G6-A — barang yang dikembalikan tanpa pengganti terbuka lagi di PR (dan pesanan khusus) asal PO-nya; dibuka atau
    dikoreksi lagi → tertutup lagi. Satu pintu dengan amandemen dan tutup kurang."""
    from services.pr_sourcing_service import samakan_realisasi_po
    from services.special_order_perkiraan import segarkan_dokumen
    await samakan_realisasi_po(ret["po_id"], actor_name=actor, alasan=f"Retur {ret.get('number', '')}")
    from services.alokasi_pesanan import kedatangan_berubah
    po = await db.purchase_orders.find_one({"id": ret["po_id"]}, {
        "_id": 0, "id": 1, "entity_id": 1, "items.product_id": 1, "special_order_id": 1, "special_order_ids": 1})
    await segarkan_dokumen(po)
    await kedatangan_berubah(po)   # G5-B — barang pengganti datang lagi, atau yang dikembalikan tidak diganti


async def _reopen_for_replacement(ret: Dict[str, Any], ln: Dict[str, Any], actor: str) -> Dict[str, Any]:
    from services.goods_receipt_close_service import ensure_remainder_task
    po_id, pid, qty = ret["po_id"], ln["product_id"], ln["qty"]
    po = await db.purchase_orders.find_one({"id": po_id}, {"_id": 0}) or {}
    prev = await _status_po_asal(ret, po)
    if prev in ("cancelled", "rejected"):
        await _mark_applied(ret, {"po_effect": "po_tidak_aktif", "po_prev_status": prev})
        return {"po_effect": "po_tidak_aktif"}
    if not await sekali_di_po(
            po_id, f"{ret['id']}:ganti",
            {"$inc": {"items.$.received_qty": -qty, "items.$.replaced_qty": qty},
             "$push": {"timeline": _timeline("reopened", "PO dibuka lagi — ganti barang",
                                             actor, f"Retur {ret.get('number', '')}: {qty:g} {ln['unit']} diganti supplier")}},
            {"items": {"$elemMatch": {"product_id": pid, "received_qty": {"$gte": qty - EPS}}}}):
        raise ValueError("Qty diterima baris PO lebih kecil dari qty yang diretur — periksa PO sebelum menyetujui.")
    if prev in ("completed", "closed_short", "receiving", "partial", "pending"):
        await pintu_status.tulis("purchase_orders", {"id": po_id, "status": prev}, {"$set": {"status": "partial"}})
    rt = await ensure_remainder_task(po_id, pid, actor, (ret.get("remedy") or {}).get("task_id", ""))
    tid = rt.get("task_id", "")
    if rt.get("reason") == "exists" and tid:
        # Tugas aktif lama (qty lain masih ditunggu) — harapannya ikut naik sebesar sisa baris PO.
        await db.wms_tasks.update_one({"id": tid, "status": {"$in": ["waiting_goods", "receiving"]}},
                                      {"$set": {"expected_qty": rt.get("remaining"), "updated_at": now_iso()}})
    baru = bool(rt.get("created"))
    if tid and not baru and (sejak := (ret.get("saga_lock") or {}).get("sejak")):   # dibuat percobaan yang servernya mati
        baru = bool(await db.wms_tasks.find_one({"id": tid, "created_at": {"$gte": sejak}}, {"_id": 1}))
    if tid:
        await db.wms_tasks.update_one({"id": tid}, {"$set": {"replacement_for_return": {
            "id": ret["id"], "number": ret.get("number", ""), "qty": qty, "created": baru}}})
    eff = {"po_effect": "dibuka_lagi", "po_prev_status": prev, "replacement_task_id": tid,
           "replacement_task_created": baru, "qty": qty}
    await _mark_applied(ret, eff)
    return eff


async def _close_short_for_bill_cut(ret: Dict[str, Any], ln: Dict[str, Any], actor: str) -> Dict[str, Any]:
    po_id, pid, qty = ret["po_id"], ln["product_id"], ln["qty"]
    await sekali_di_po(po_id, f"{ret['id']}:potong", {"$inc": {"items.$.returned_qty": qty}}, {"items.product_id": pid})
    po = await db.purchase_orders.find_one({"id": po_id}, {"_id": 0}) or {}
    prev = await _status_po_asal(ret, po)
    eff: Dict[str, Any] = {"po_prev_status": prev, "qty": qty}
    if prev == "completed":
        reason = f"Potong tagihan — retur {ret.get('number', '')}: {(ret.get('remedy') or {}).get('reason', '')}"
        done = await pintu_status.tulis(
            "purchase_orders", {"id": po_id, "status": "completed"},
            {"$set": {"status": "closed_short", "short_close_reason": reason, "short_closed_by": actor,
                      "short_closed_at": now_iso(), "short_close_source": {"type": "purchase_return", "id": ret["id"],
                                                                           "number": ret.get("number", "")}},
             "$push": {"timeline": _timeline("closed_short", "PO ditutup kurang — potong tagihan", actor, reason)}})
        if done.modified_count or (po.get("short_close_source") or {}).get("id") == ret["id"]:
            eff["po_effect"] = "ditutup_kurang"
            try:
                from services import po_close_settlement_service as _pcs
                fresh = await db.purchase_orders.find_one({"id": po_id}, {"_id": 0})
                await _pcs.record_on_close(fresh, actor)
            except Exception:   # noqa: BLE001 — rekonsiliasi tindak lanjut, bukan syarat sahnya retur
                pass
    else:
        eff["po_effect"] = "po_tetap_terbuka" if prev not in ("closed_short", "cancelled") else f"po_{prev}"
    await _mark_applied(ret, eff)
    return eff


async def _mark_applied(ret: Dict[str, Any], eff: Dict[str, Any]) -> None:
    await db.purchase_returns.update_one({"id": ret["id"]}, {"$set": {
        "remedy.po_applied": True, "remedy.po_applied_at": now_iso(), "remedy.po_result": eff}})


async def assert_can_undo(ret: Dict[str, Any]) -> None:
    """Guard koreksi: tugas pengganti yang SUDAH menerima barang tidak bisa dibatalkan otomatis."""
    t = await db.wms_tasks.find_one({"id": await tugas_qc(ret) or "-"}, {"_id": 0, "saga_lock": 1})
    if t and t.get("saga_lock"):
        raise ValueError("Keputusan QC lain untuk penerimaan ini sedang diproses. Coba lagi sebentar lagi.")
    rem = ret.get("remedy") or {}
    res = rem.get("po_result") or {}
    if rem.get("choice") == "replace" and res.get("replacement_task_id"):
        t = await db.wms_tasks.find_one({"id": res["replacement_task_id"]}, {"_id": 0, "status": 1, "received_qty": 1})
        if t and (t.get("status") not in ("waiting_goods", "cancelled") or float(t.get("received_qty") or 0) > EPS):
            raise ValueError("Barang pengganti untuk retur ini sudah mulai diterima — koreksi otomatis tidak aman. "
                             "Selesaikan penerimaan pengganti, lalu koreksi selisihnya lewat retur/opname.")


async def tugas_qc(ret: Dict[str, Any]) -> str:
    """Tugas penerimaan yang QC-nya melahirkan retur ini (kosong = bukan dari tolak QC)."""
    if ret.get("source") != "qc_reject":
        return ""
    if tid := (ret.get("remedy") or {}).get("task_id"):
        return tid
    r = await db.inventory_rolls.find_one({"returned_ref.id": ret["id"], "grn_task_id": {"$nin": [None, ""]}}, {"_id": 0, "grn_task_id": 1})
    return (r or {}).get("grn_task_id") or ""


async def buka_lagi_qc(ret: Dict[str, Any], tugas: str, actor: str, reason: str) -> None:
    """P2-A (temuan 11) — retur dari tolak QC dibatalkan: rollnya kembali ke karantina, jadi tugas QC-nya menunggu keputusan lagi. Dulu
    tugasnya tetap selesai dan roll itu tidak punya jalan keluar. Keputusan tolaknya tetap tercatat, tetapi tidak lagi dihitung.
    Aman diulang: keputusan yang sudah ditandai retur ini tidak ditandai lagi."""
    from services import inbound_task_state as _its
    for _ in range(3):
        t = await db.wms_tasks.find_one({"id": tugas}, {"_id": 0})
        if not t:
            return
        putusan = [dict(d) for d in t.get("qc_decisions") or []] or [{   # tugas lama belum mencatat keputusannya satu per satu
            "at": t.get("qc_at", ""), "by": t.get("qc_by", ""), "accepted_qty": t.get("qc_accept_qty") or 0,
            "rejected_qty": t.get("qc_reject_qty") or 0, "disposition": "return"}]
        if any((d.get("retur_dibatalkan") or {}).get("id") == ret["id"] for d in putusan):
            return
        ditolak = [i for i, d in enumerate(putusan) if d.get("disposition") == "return" and float(d.get("rejected_qty") or 0) > EPS]
        i = next((i for i in ditolak if ret["id"] == f"pret_qc_{tugas}_{i}"), ditolak[-1] if ditolak else None)
        if i is not None:
            putusan[i].update(rejected_qty=0.0, retur_dibatalkan={
                "id": ret["id"], "number": ret.get("number", ""), "qty": putusan[i]["rejected_qty"], "by": actor, "at": now_iso()})
        if await _its.transition(
                tugas, "reopen_qc", "qc_pending", actor_name=actor, from_status=[t.get("status")], prev_status=t.get("status"),
                extra_filter={"saga_lock": {"$exists": False}, "updated_at": t.get("updated_at")},
                note=f"Retur {ret.get('number', '')} dibatalkan, rollnya menunggu keputusan QC lagi: {reason}", set_fields={
                    "qc_decisions": putusan, "qc_accept_qty": round(sum(float(d.get("accepted_qty") or 0) for d in putusan), 2),
                    "qc_reject_qty": round(sum(float(d.get("rejected_qty") or 0) for d in putusan), 2),
                    **({} if t.get("status") == "qc_pending" else {"qc_status": "pending"})}):
            return
    raise ValueError("Keputusan QC lain untuk penerimaan ini sedang diproses. Tekan Lanjutkan sebentar lagi.")


async def undo(ret: Dict[str, Any], actor: str, reason: str) -> Dict[str, Any]:
    """Balik efek PO pilihan tolak QC (dipanggil `purchase_return_service.reverse_settlement` sesudah guard)."""
    rem = ret.get("remedy") or {}
    res = rem.get("po_result") or {}
    po_id = ret.get("po_id") or ""
    if po_id and rem.get("undone_at"):   # G7-T2 — sudah dibalik sebelum server mati; tinggal permintaannya
        await _samakan_permintaan(ret, actor)
        return rem.get("undo_result") or {}
    if not rem.get("po_applied") or not po_id:
        return {}
    ln = _line(ret)
    qty = float(res.get("qty") or ln["qty"])
    out: Dict[str, Any] = {}
    if rem.get("choice") == "replace":
        tid = res.get("replacement_task_id")
        if tid and res.get("replacement_task_created"):
            from services import inbound_task_state as _its
            if await db.wms_tasks.find_one({"id": tid, "status": {"$ne": "cancelled"}}, {"_id": 1}):
                await _its.transition(tid, "cancel", "cancelled", actor_name=actor, from_status=["waiting_goods"],
                                  set_fields={"cancel_reason": f"Retur {ret.get('number', '')} dikoreksi: {reason}",
                                              "cancelled_by": actor, "cancelled_at": now_iso()},
                                  note=reason, prev_status="waiting_goods")
        await sekali_di_po(
            po_id, f"{ret['id']}:balik",
            {"$inc": {"items.$.received_qty": qty, "items.$.replaced_qty": -qty},
             "$push": {"timeline": _timeline("reopen_reversed", "Ganti barang dibatalkan", actor, reason)}},
            {"items.product_id": ln["product_id"]})
        prev = res.get("po_prev_status")
        if prev and prev != "partial":
            await pintu_status.tulis("purchase_orders", {"id": po_id, "status": "partial"}, {"$set": {"status": prev}})
        out = {"po_restored": prev, "replacement_task_cancelled": bool(tid and res.get("replacement_task_created"))}
    else:
        await sekali_di_po(po_id, f"{ret['id']}:balik", {"$inc": {"items.$.returned_qty": -qty}}, {"items.product_id": ln["product_id"]})
        if res.get("po_effect") == "ditutup_kurang":
            await pintu_status.tulis(
                "purchase_orders", {"id": po_id, "status": "closed_short", "short_close_source.id": ret["id"]},
                {"$set": {"status": res.get("po_prev_status") or "completed"},
                 "$unset": {"short_close_source": "", "close_settlement": ""},
                 "$push": {"timeline": _timeline("closed_short_reversed", "Tutup kurang dibatalkan", actor, reason)}})
        out = {"po_restored": res.get("po_prev_status")}
    await db.purchase_returns.update_one({"id": ret["id"]}, {"$set": {"remedy.po_applied": False,
                                                                     "remedy.undone_at": now_iso(),
                                                                     "remedy.undo_result": out}})
    await _samakan_permintaan(ret, actor)
    return out


async def on_reject(ret: Dict[str, Any], actor: str, reason: str) -> int:
    """Retur dari TOLAK QC ditolak SEBELUM disetujui: roll yang sudah dipisah `returned_supplier` kembali ke gudang
    sebagai barang RUSAK (tetap persediaan; jurnal retur belum pernah ada → subledger kembali = GL)."""
    if ret.get("source") != "qc_reject" or not ret.get("stock_adjusted"):
        return 0
    from services.return_intake_service import catat_mutasi
    from services.roll_service import rebuild_balance
    n, segs = 0, set()
    from services import roll_state as _rs   # FIX-10 (SSOT-1)
    # P2-A — aman diulang: mutasinya ber-id tetap dan ditulis lebih dulu; roll yang sudah kembali sebelum server mati tetap dihitung.
    async for r in db.inventory_rolls.find({"$or": [{"status": "returned_supplier", "returned_ref.id": ret["id"]},
                                                    {"qc_return_rejected.return_id": ret["id"]}]}, {"_id": 0}):
        segs.add((r.get("product_id"), r.get("warehouse_id"), r.get("owner_entity_id")))
        n += 1
        if (r.get("qc_return_rejected") or {}).get("return_id") == ret["id"]:
            continue
        await catat_mutasi({
            "product_id": r.get("product_id"), "warehouse_id": r.get("warehouse_id"),
            "owner_entity_id": r.get("owner_entity_id"), "type": "qc_return_rejected_back",
            "movement_type": "qc_return_rejected_back", "direction": "in",
            "quantity": round(float(r.get("length_remaining") or 0), 2), "unit": r.get("unit", ""), "roll_id": r["id"],
            "qty_rolls": 1, "ref_type": "purchase_return", "ref_id": ret["id"], "source_document": ret.get("number", ""),
            "notes": f"Retur beli {ret.get('number', '')} ditolak — barang tolak QC tetap di gudang sebagai rusak",
            "timestamp": now_iso()}, (ret["id"], r["id"], "tolak"))
        if not await _rs.transition(
                r["id"], "damaged", from_="returned_supplier", actor=actor, action="purchase_return_rejected",
                reason=f"retur beli {ret.get('number', '')} ditolak — barang tolak QC tetap di gudang sebagai rusak",
                ref={"type": "purchase_return", "id": ret["id"], "no": ret.get("number", "")},
                extra_set={"returned_ref": None, "qc_return_rejected": {
                    "return_id": ret["id"], "number": ret.get("number", ""), "reason": reason, "by": actor,
                    "at": now_iso()}}, rebuild=False):   # saldo dibangun ulang di bawah (segs)
            raise ValueError(f"Roll {r.get('roll_no') or r['id']} baru saja berubah — tekan Lanjutkan.")
    for pid, wid, eid in segs:
        await rebuild_balance(pid, wid, eid)
    return n
