"""FASE D — SELISIH & KLAIM MAKLOON (PS-11 · keputusan **D-09**).

SSOT (KN_18 §5.3): klaim disimpan **di dalam** `makloon_orders.steps[].claim`
(bukan koleksi baru) — turunannya: vendor bill (potong bon) + jurnal GL.

Keputusan pemilik: **semua tindakan tersedia** dan **wajib approval manager/admin**:
  * `potong_bon`     — kurangi tagihan jasa mitra → Dr Hutang Usaha / Cr Pendapatan Klaim.
  * `tagih_ganti`    — tagih ganti rugi → Dr Piutang Klaim Mitra / Cr Pendapatan Klaim.
  * `terima_catatan` — diterima apa adanya: TIDAK ada jurnal baru karena kerugian sudah
    terserap ke HPP output saat penerimaan (WIP di-clear penuh ke persediaan). Alasan
    wajib dicatat agar audit jelas.

Alur status: `open` (otomatis saat selisih lewat toleransi) → `pending_approval`
(diajukan dengan tindakan+nilai) → `approved` (dieksekusi) | `rejected`.
"""
from __future__ import annotations
import logging

from typing import Any, Dict, List, Optional

import domain_registry as dr
from core_utils import now_iso, parse_decimal, qty_num_id, rupiah, safe_doc
from db import db
from services import atomic_claim as _saga
from services import pintu_status
from services import contract_service as cs
from services import gl_service as gl
from services import notification_service as notif
logger = logging.getLogger(__name__)


COLL = "makloon_orders"

CLAIM_STATUSES = ("none", "open", "pending_approval", "approved", "rejected")
ACTIONS = tuple(a["value"] for a in dr.CLAIM_ACTIONS)   # potong_bon|tagih_ganti|terima_catatan


class ClaimError(Exception):
    """Pelanggaran aturan klaim (dipetakan ke HTTP 400/403 di router)."""


class ClaimConflict(ClaimError):
    """Klaimnya sudah berubah sejak dibaca pemakai (HTTP 409)."""


def _find_step(order: Dict[str, Any], seq: int) -> Dict[str, Any]:
    for s in order.get("steps", []):
        if int(s.get("seq")) == int(seq):
            return s
    raise ClaimError(f"Langkah {seq} tidak ada pada order makloon ini.")


async def _get_order(mko_id: str) -> Dict[str, Any]:
    o = await db[COLL].find_one({"id": mko_id}, {"_id": 0})
    if not o:
        raise ClaimError("Order makloon tidak ditemukan.")
    return o


async def _pegang(order: Dict[str, Any], aksi: str, actor: str, niat: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """G2-C — klaim hidup di dalam order dan disimpan bersama seluruh isinya, jadi ordernya dipegang sebelum tulisan pertama (tagihan,
    jurnal, order). Dua putusan bersamaan: satu berhasil, yang lain 409 tanpa mengubah apa pun."""
    return await _saga.claim_terbaca(COLL, order, aksi, actor=actor, sebutan="Order makloon ini", niat=niat)


def _periksa_dilihat(claim: Dict[str, Any], dilihat: Optional[Dict[str, Any]]) -> None:
    """G2-C — `dilihat` = klaim seperti di layar pemakai (`status`, `action`, `amount`; hanya yang dikirim yang diperiksa).
    Diajukan ulang dengan nilai lain di antaranya → 409: yang diputus harus yang dibaca pemutusnya."""
    d = {k: v for k, v in (dilihat or {}).items() if v is not None}
    beda = ("status" in d and d["status"] != (claim.get("status") or "none")) or \
        ("action" in d and d["action"] != (claim.get("action") or "")) or \
        ("amount" in d and abs(float(d["amount"]) - float(claim.get("amount") or 0)) > 0.005)
    if beda:
        kini = (f" Pengajuan sekarang: {dr.label_of('claim_action', claim.get('action'))} {rupiah(claim.get('amount') or 0)}."
                if claim.get("status") == "pending_approval" else "")
        raise ClaimConflict(f"Klaim ini sudah berubah sejak Anda buka.{kini} Muat ulang lalu periksa lagi.")


def _potongan(mko_id: str, seq: int) -> Dict[str, Any]:
    """Tanda potongan bon klaim langkah ini di tagihan jasanya (potongan bahan hilang punya `loss_id`)."""
    return {"mko_id": mko_id, "step_seq": seq, "loss_id": {"$exists": False}}


async def _berefek(order: Dict[str, Any], step: Dict[str, Any]) -> bool:
    """Persetujuan klaim langkah ini sudah menulis tagihan, biaya roll, atau jurnal (mungkin terhenti sebelum ordernya tersimpan)."""
    mko_id, seq = order["id"], int(step["seq"])
    ids = [x.get("roll_id") for x in step.get("lots") or [] if x.get("roll_id")]
    return bool(await db.vendor_bills.find_one({"id": step.get("service_bill_id") or "", "deductions": {"$elemMatch": _potongan(mko_id, seq)}}, {"_id": 1})
                or await db.journal_entries.find_one({"source_type": "makloon_claim", "source_id": f"{mko_id}:{seq}", "status": {"$ne": "void"}}, {"_id": 1})
                or ids and await db.inventory_rolls.find_one({"$or": [{"id": {"$in": ids}}, {"root_roll_id": {"$in": ids}}],
                                                              "claim_refs": f"{mko_id}:{seq}"}, {"_id": 1}))


async def _tolak_bila_berjalan(order: Dict[str, Any], step: Dict[str, Any]) -> None:
    """Persetujuannya terhenti di tengah: uangnya sudah tercatat, jadi hanya bisa dituntaskan, tidak diganti atau ditolak."""
    if (step.get("claim") or {}).get("status") != "approved" and await _berefek(order, step):
        raise ClaimConflict("Persetujuan klaim ini sudah berjalan dan tagihan atau jurnalnya sudah tercatat, tetapi belum tuntas. "
                            "Tekan Setujui sekali lagi untuk menuntaskannya (tidak dipotong dua kali).")


def blank_claim() -> Dict[str, Any]:
    return {"status": "none", "required": False, "action": "", "amount": 0.0,
            "amount_suggested": 0.0, "reason": "", "history": []}


def build_claim_from_variance(variance: Dict[str, Any], *, auto_open: bool = True) -> Dict[str, Any]:
    """Bentuk objek klaim dari hasil evaluasi selisih (dipakai saat receive)."""
    claim = blank_claim()
    claim.update({
        "variance_qty": variance.get("variance_qty"),
        "variance_pct": variance.get("variance_pct"),
        "tolerance_pct": variance.get("tolerance_pct"),
        "shortfall_qty": variance.get("shortfall_qty"),
        "unit": variance.get("unit", ""),
        "unit_value": variance.get("unit_value", 0.0),
        "amount_suggested": variance.get("shortfall_value", 0.0),
        "message": variance.get("message", ""),
    })
    if variance.get("claim_required"):
        claim["required"] = True
        claim["status"] = "open" if auto_open else "none"
        claim["opened_at"] = now_iso()
        claim["history"] = [{"at": now_iso(), "event": "opened", "actor": "system",
                             "note": variance.get("message", "")}]
    return claim


async def notify_claim_opened(order: Dict[str, Any], step: Dict[str, Any]) -> None:
    """Eskalasi ke penyetuju (mesin notifikasi R6.5/R6.6) — best-effort."""
    claim = step.get("claim") or {}
    roles = await _approver_roles(order, claim)   # KP-T4 — penerima = peran tercantum di Aturan Persetujuan
    for role in roles:
        try:
            await notif.create_notification(
                notif_type="makloon_claim",
                title=f"Selisih makloon {order.get('mko_number')} langkah {step.get('seq')}",
                body=(f"{step.get('makloon_name') or 'Mitra'} · {claim.get('message') or ''} "
                      f"Perlu keputusan: potong bon / tagih ganti rugi / terima dengan catatan."),
                severity="warning", link="makloon-orders",
                entity_id=order.get("entity_id"), recipient_role=role,
                ref=f"{order.get('id')}:{step.get('seq')}",
                action_type="makloon_claim", action_id=order.get("id"), action_role=role)
        except Exception as exc:  # noqa: BLE001 — notifikasi tidak boleh menggagalkan transaksi
            logger.warning("[notify_claim_opened] efek samping gagal diabaikan: %s", exc)  # KN-C10


async def propose_claim(mko_id: str, seq: int, *, action: str, amount: Any = None,
                        reason: str = "", actor: str = "system", actor_id: str = "",
                        dilihat: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """Ajukan tindakan klaim (butuh persetujuan manager/admin sebelum dieksekusi)."""
    action = (action or "").strip().lower()
    if action not in ACTIONS:
        raise ClaimError(f"Tindakan klaim harus salah satu: {', '.join(ACTIONS)}.")
    order = await _get_order(mko_id)
    step = _find_step(order, seq)
    claim = step.get("claim") or blank_claim()
    if claim.get("status") == "approved":
        raise ClaimConflict("Klaim langkah ini sudah disetujui & dieksekusi.")
    _periksa_dilihat(claim, dilihat)
    await _tolak_bila_berjalan(order, step)
    # MP-T4a — klaim menyangkut HASIL langkah; bahan yang hilang di mitra memakai "Catat susut/hilang".
    if step.get("status") != "received":
        raise ClaimError(f"Klaim hanya untuk langkah yang hasilnya sudah diterima (langkah {seq} masih "
                         f"'{step.get('status') or '-'}'). Bahan yang hilang di mitra dicatat lewat susut/hilang bahan.")
    if not reason.strip():
        raise ClaimError("Alasan klaim wajib diisi (jejak audit D-09).")
    amt = parse_decimal(amount if amount is not None else claim.get("amount_suggested") or 0, 2)
    if action != "terima_catatan" and amt <= 0:
        raise ClaimError("Nilai klaim harus lebih besar dari 0 untuk potong bon / ganti rugi.")
    if action == "terima_catatan":
        amt = 0.0
        # G6-B (O9-5) — PT ber-pengaturan susut di atas toleransi ke beban tanpa akun beban susut: tolak dini (H4).
        from services import makloon_ap_service as _ap
        await _ap.siapkan_susut_abnormal(order, step, claim)
    if action == "potong_bon":   # MP-T4a — dulu baru diperiksa saat persetujuan
        bill = await db.vendor_bills.find_one({"id": step.get("service_bill_id") or ""},
                                              {"_id": 0, "grand_total": 1, "amount_paid": 1, "status": 1})
        if not bill or bill.get("status") in ("void", "cancelled"):
            raise ClaimError("Tagihan jasa langkah ini belum ada — pilih ganti rugi (tagih) atau terima dengan catatan.")
        sisa = round(parse_decimal(bill.get("grand_total"), 2) - parse_decimal(bill.get("amount_paid"), 2), 2)
        if amt - sisa > 0.005:
            raise ClaimError(f"Potong bon {rupiah(amt)} melebihi sisa tagihan jasa {rupiah(sisa)}. "
                             "Kurangi nilainya atau pakai ganti rugi (tagih) untuk selisihnya.")
    order = await _pegang(order, "mko_claim_propose", actor)
    step = _find_step(order, seq)
    claim = step.get("claim") or blank_claim()
    claim.update({"status": "pending_approval", "action": action, "amount": amt,
                  "reason": reason.strip(), "proposed_by": actor, "proposed_at": now_iso(),
                  "proposed_by_id": actor_id})   # KF-T6 — pengusul andal untuk kontrol dua orang
    claim.setdefault("history", []).append(
        {"at": now_iso(), "event": "proposed", "actor": actor,
         "note": f"{dr.label_of('claim_action', action)} · {rupiah(amt)} · {reason.strip()}"})
    step["claim"] = claim
    await _save(order)
    for role in await _approver_roles(order, claim):   # KP-T4 — dari Aturan Persetujuan
        try:
            await notif.create_notification(
                notif_type="makloon_claim_approval",
                title=f"Persetujuan klaim makloon {order.get('mko_number')} langkah {seq}",
                body=f"{dr.label_of('claim_action', action)} · {rupiah(amt)} · {reason.strip()}",
                severity="warning", link="makloon-orders", entity_id=order.get("entity_id"),
                recipient_role=role, ref=f"claimapv:{mko_id}:{seq}",
                action_type="makloon_claim_approve", action_id=mko_id, action_role=role)
        except Exception as exc:  # noqa: BLE001
            logger.warning("[propose_claim] efek samping gagal diabaikan: %s", exc)  # KN-C10
    return safe_doc(order)


async def _approver_roles(order: Dict[str, Any], claim: Dict[str, Any]) -> List[str]:
    """Peran tujuan notifikasi persetujuan klaim (KP-T4: Aturan Persetujuan jenis `makloon_claim`)."""
    from services import approval_policy_service as _aps
    roles = await _aps.roles_allowed("makloon_claim", order.get("entity_id") or None,
                                     float(parse_decimal(claim.get("amount"), 2) or 0))
    return roles or ["manager", "admin"]


async def _assert_policy(order: Dict[str, Any], claim: Dict[str, Any], actor_role: str, action: str) -> None:
    """KP-T4 — peran pemutus klaim dari Aturan Persetujuan (dulu `makloon.claim_approval_roles`, nama persis). Izin
    `makloon_order.claim_approve` diperiksa router; tanpa peran (panggilan sistem) tidak dinilai, seperti dulu."""
    if not actor_role:
        return
    from services import approval_policy_service as _aps
    res = await _aps.can_decide("makloon_claim", order.get("entity_id") or None,
                                float(parse_decimal(claim.get("amount"), 2) or 0), {"role": actor_role},
                                action=action, check_permission=False)
    if not res["allowed"]:
        raise ClaimError(res["message"])


async def approve_claim(mko_id: str, seq: int, *, actor: str = "system",
                        actor_role: str = "", note: str = "", dilihat: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """Setujui & EKSEKUSI klaim (GL + potong tagihan). Hanya peran penyetuju (Aturan Persetujuan).

    G2-C — tahan ulang dan tahan mati: potongan bon hanya sekali per klaim (ditandai di tagihannya), biaya roll dan jurnal sekali per
    langkah. Terhenti di tengah → ordernya tetap dipegang; Setujui lagi atau penyapu (`lanjutkan_setuju`) menuntaskannya."""
    order = await _get_order(mko_id)
    step = _find_step(order, seq)
    claim = step.get("claim") or blank_claim()
    await _assert_policy(order, claim, actor_role, "approve")
    if claim.get("status") != "pending_approval":
        raise ClaimConflict("Tidak ada pengajuan klaim yang menunggu persetujuan pada langkah ini.")
    _periksa_dilihat(claim, dilihat)
    # PK-37 (K-03) — PERIKSA periode buku hari ini sebelum tagihan dipotong / jurnal klaim (HTTP 409; ClaimError = 400).
    from services.book_date import periksa_periode_dokumen_409
    await periksa_periode_dokumen_409(order.get("entity_id") or "", None, jenis="klaim makloon")
    return await _tuntaskan(await _saga.ambil_alih(COLL, mko_id, AKSI_SETUJU, seq=int(seq)) or await _pegang(
        order, AKSI_SETUJU, actor, {"seq": int(seq), "note": note, "waktu": now_iso(), "pelaku": {"name": actor}}))


AKSI_SETUJU = "mko_claim_approve"


async def _tuntaskan(order: Dict[str, Any]) -> Dict[str, Any]:
    """Jalankan persetujuan yang sedang dipegang. Galat sebelum ada yang tercatat → pegangan dilepas; sesudahnya → pegangan tinggal
    dengan sebabnya supaya hanya bisa dituntaskan."""
    mko_id, kunci = order["id"], order[_saga.LOCK]
    n = kunci["niat"]
    try:
        return await _setujui(order, n["seq"], actor=(n.get("pelaku") or {}).get("name", ""), note=n.get("note") or "", waktu=n["waktu"])
    except Exception as exc:
        kini = await _get_order(mko_id)
        step = _find_step(kini, n["seq"])
        if (step.get("claim") or {}).get("status") != "approved" and await _berefek(kini, step):
            await _saga.mark_failed(COLL, mko_id, str(getattr(exc, "detail", "") or exc))
        else:
            await _saga.release(COLL, mko_id, kunci["token"])
        raise


async def lanjutkan_setuju(doc: Dict[str, Any], _aktor: Dict[str, Any]) -> Dict[str, Any]:
    """Pelanjut `niat.PELANJUT_KUNCI`: persetujuan klaim yang prosesnya mati di tengah."""
    from dependencies import audit
    from services import niat as _niat
    lk = await _niat.ambil_kunci(COLL, doc, AKSI_SETUJU)
    n = dict(lk[_saga.LOCK]["niat"])
    if _find_step(lk, n["seq"]).get("claim", {}).get("status") != "pending_approval":
        await _saga.release(COLL, lk["id"], lk[_saga.LOCK]["token"])
        return lk
    res = await _tuntaskan(lk)
    await audit((n.get("pelaku") or {}).get("name", ""), "makloon_claim_approved", "makloon_order", lk["id"],
                {"step_seq": n["seq"], "note": n.get("note") or "", "dilanjutkan": True})
    return res


async def _setujui(order: Dict[str, Any], seq: int, *, actor: str, note: str, waktu: str) -> Dict[str, Any]:
    """Isi `approve_claim`, dijalankan sambil memegang ordernya (`_save` sekaligus melepasnya). Tiap langkah aman diulang."""
    mko_id = order["id"]
    step = _find_step(order, seq)
    claim = step.get("claim") or blank_claim()
    action = claim.get("action")
    amount = parse_decimal(claim.get("amount"), 2)
    effect: Dict[str, Any] = {"action": action, "amount": amount, "journal_id": "",
                              "bill_id": "", "accounting_effect": "none"}

    # MP-T4b (K-64, K-79, K-80) — mode tagihan jasa (dipotret di tagihan; tanpa tagihan → sakelar PT).
    from services import makloon_ap_service as _ap
    _bill = await db.vendor_bills.find_one({"id": step.get("service_bill_id") or ""}, {"_id": 0}) or {}
    mode = _bill.get("ap_mode") or await _ap.ap_mode(order.get("entity_id") or "")
    ref = f"{mko_id}:{seq}"
    sudah = next((x for x in _bill.get("deductions") or [] if x.get("mko_id") == mko_id and x.get("step_seq") == seq
                  and not x.get("loss_id")), None) if action == "potong_bon" else None
    if sudah and abs(float(sudah.get("amount") or 0) - amount) > 0.005:
        raise ClaimConflict(f"Tagihan jasa langkah ini sudah dipotong {rupiah(sudah.get('amount'))} untuk klaim ini, berbeda dari "
                            f"pengajuan {rupiah(amount)}. Minta Keuangan memeriksa tagihannya.")
    # Pembagian ke roll dipotret sebelum tulisan pertama: diteruskan sesudah terhenti = angka yang sama walau rollnya sudah bergerak.
    split = None
    if mode == _ap.MODE_FAKTUR and action in ("potong_bon", "tagih_ganti"):
        split = (sudah or {}).get("split") or (order[_saga.LOCK].get("langkah") or {}).get("pembagian")
        if not split:
            split = await _ap.claim_split(step, amount)
            await _saga.catat(COLL, order, pembagian=split)
    if split:
        effect["claim_split"] = {k: split[k] for k in ("rate", "inventory_amount", "wip_amount", "income_amount")}

    if action == "potong_bon":
        bill_id = step.get("service_bill_id") or ""
        if not bill_id:
            raise ClaimError("Tidak ada tagihan jasa pada langkah ini — potong bon tidak bisa "
                             "dijalankan. Pilih 'tagih ganti rugi' atau 'terima dengan catatan'.")
        bill = await db.vendor_bills.find_one({"id": bill_id}, {"_id": 0})
        if not bill:
            raise ClaimError("Tagihan jasa makloon tidak ditemukan.")
        grand = parse_decimal(bill.get("grand_total"), 2)
        paid = parse_decimal(bill.get("amount_paid"), 2)
        max_deduct = round(grand - paid, 2)
        if amount > max_deduct and not sudah:
            raise ClaimError(f"Potongan {rupiah(amount)} melebihi sisa tagihan {rupiah(max_deduct)}.")
        # W2-005 — potongan diklaim ATOMIK pada saldo bill TERKINI (amount_paid + potongan ≤ grand)
        # sebelum jurnal; pembayaran bersamaan tidak bisa lolos melebihi grand baru.
        # G2-C — dan hanya bila klaim ini belum memotongnya: percobaan ulang meneruskan jurnalnya, bukan memotong lagi.
        claimed = bill if sudah else await db.vendor_bills.find_one_and_update(
            {"id": bill_id, "$nor": [{"deductions": {"$elemMatch": _potongan(mko_id, seq)}}],
             "status": {"$in": ["posted", "approved", "draft", "pending_approval", "awaiting_invoice"]},
             "$expr": {"$lte": [{"$add": [{"$ifNull": ["$amount_paid", 0]}, amount]},
                                {"$add": [{"$ifNull": ["$grand_total", 0]}, 0.01]}]}},
            {"$inc": {"net_amount": -amount, "grand_total": -amount, "claim_deduction": amount},
             "$set": {"updated_at": now_iso()},
             "$push": {"deductions": {"at": now_iso(), "amount": amount, "by": actor,
                                      "reason": claim.get("reason", ""),
                                      "mko_id": mko_id, "step_seq": seq, **({"split": split} if split else {})}}},
            projection={"_id": 0, "grand_total": 1}, return_document=True)
        if not claimed:
            raise ClaimError("Tagihan jasa baru saja berubah (pembayaran/potongan lain) — sisa tagihan tidak cukup. Muat ulang.")
        try:
            if split:
                await _ap.apply_claim_to_rolls(ref, split["per_roll"], actor=actor)
            je = await gl.post_makloon_claim(mko_id=mko_id, step_seq=seq,
                                             entity_id=order.get("entity_id", ""), action=action,
                                             amount=amount,
                                             label=f"{order.get('mko_number')} step{seq}", split=split, date=waktu,
                                             debit_account=("2-1150" if split and bill.get("status") == "awaiting_invoice"
                                                            else ""))
        except Exception:
            await db.vendor_bills.update_one({"id": bill_id, "deductions": {"$elemMatch": _potongan(mko_id, seq)}}, {
                "$inc": {"net_amount": amount, "grand_total": amount, "claim_deduction": -amount},
                "$pull": {"deductions": _potongan(mko_id, seq)}})
            if split:
                await _ap.apply_claim_to_rolls(ref, split["per_roll"], actor=actor, undo=True)
            raise
        effect.update({"journal_id": await _id_jurnal(je, ref), "bill_id": bill_id,
                       "accounting_effect": "ap_reduced",
                       "bill_new_total": round(float(claimed.get("grand_total") or 0), 2)})
    elif action == "tagih_ganti":
        if split:
            await _ap.apply_claim_to_rolls(ref, split["per_roll"], actor=actor)
        try:
            je = await gl.post_makloon_claim(mko_id=mko_id, step_seq=seq,
                                             entity_id=order.get("entity_id", ""), action=action,
                                             amount=amount, date=waktu,
                                             label=f"{order.get('mko_number')} step{seq}", split=split)
        except Exception:
            if split:
                await _ap.apply_claim_to_rolls(ref, split["per_roll"], actor=actor, undo=True)
            raise
        effect.update({"journal_id": await _id_jurnal(je, ref),
                       "accounting_effect": "claim_receivable"})
    else:  # terima_catatan
        # G6-B (O9-5) — PERIKSA perlakuan susut di atas toleransi (pengaturan PT pada tanggal terima, akun, periode)
        # sebelum tulisan apa pun; potretnya disimpan di efek klaim, jurnalnya lewat resep langkah sesudah tersimpan.
        sa = await _ap.siapkan_susut_abnormal(order, step, claim)
        effect["susut_abnormal"] = {**sa, "at": now_iso()}
        if sa["perlakuan"] == "ke_beban" and sa.get("per_roll"):
            effect["accounting_effect"] = "abnormal_loss_expense"
            effect["note"] = (f"Susut di atas toleransi {qty_num_id(sa['abnormal_qty'])} {step.get('output_unit') or ''} senilai "
                              f"{rupiah(sa['value'])} dibebankan sebagai kerugian: nilai roll yang masih ada turun "
                              f"{rupiah(float(sa['inventory_amount']) + float(sa['wip_amount']))}; bagian yang sudah "
                              "terjual tetap di harga pokok penjualan.").replace("  ", " ")
        else:
            effect["accounting_effect"] = "none"
            effect["note"] = ("Kerugian sudah terserap ke HPP output saat penerimaan "
                              "(WIP di-clear penuh) — tidak ada jurnal tambahan.")

    claim.update({"status": "approved", "approved_by": actor, "approved_at": now_iso(),
                  "approval_note": note, "effect": effect})
    claim.setdefault("history", []).append(
        {"at": now_iso(), "event": "approved", "actor": actor,
         "note": note or dr.label_of("claim_action", action)})
    step["claim"] = claim
    await _save(order, lepas_bila_galat=False)
    sa = effect.get("susut_abnormal") or {}
    if sa.get("perlakuan") == "ke_beban" and sa.get("per_roll"):   # G6-B (O9-5) — EFEK biaya roll + JURNAL tahan-gagal
        await _ap.terapkan_ke_roll(sa["ref"], sa["per_roll"], naik=False, actor=actor, alasan="makloon_susut_abnormal")
        from services import posting_registry as _preg
        await _preg.durable_makloon_step(await _get_order(mko_id), int(seq))
        order = await _get_order(mko_id)
    await _close_claim_notices(mko_id, "disetujui", actor)
    if order.get("special_order_id"):   # G1-H — order yang tertahan klaim kini selesai: pesanannya ikut bergerak
        from services import special_order_phase2 as _p2
        from services.roll_hold_service import HOLD_STATUS
        tugas = await db.wms_tasks.distinct("id", {"flow_type": "inbound", "mko_id": mko_id})
        tunggu_qc = await db.inventory_rolls.find_one({"qc_task_id": {"$in": tugas}, "status": {"$in": ["quarantine", HOLD_STATUS]}}, {"_id": 1})
        await _p2.sesudah_mko_selesai(order, "Sistem (klaim makloon diputus)", siapkan_kirim=not tunggu_qc)
    return safe_doc(order)


async def _id_jurnal(je: Optional[Dict[str, Any]], ref: str) -> str:
    """Id jurnal klaim: yang baru terbit, atau yang sudah ada dari percobaan sebelumnya."""
    ada = je or await db.journal_entries.find_one({"source_type": "makloon_claim", "source_id": ref, "status": {"$ne": "void"}},
                                                  {"_id": 0, "id": 1})
    return (ada or {}).get("id", "")


async def reject_claim(mko_id: str, seq: int, *, reason: str, actor: str = "system",
                       actor_role: str = "", dilihat: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    if not (reason or "").strip():
        raise ClaimError("Alasan penolakan wajib diisi.")
    order = await _get_order(mko_id)
    step = _find_step(order, seq)
    claim = step.get("claim") or blank_claim()
    await _assert_policy(order, claim, actor_role, "reject")   # KP-T4
    if claim.get("status") != "pending_approval":
        raise ClaimConflict("Tidak ada pengajuan klaim yang menunggu persetujuan pada langkah ini.")
    _periksa_dilihat(claim, dilihat)
    await _tolak_bila_berjalan(order, step)
    order = await _pegang(order, "mko_claim_reject", actor)
    step = _find_step(order, seq)
    claim = step.get("claim") or blank_claim()
    # MP-T4a — menolak PENGAJUAN tidak menyelesaikan selisihnya: klaim kembali "perlu tindakan" (SPK tetap Sebagian)
    # sampai ada keputusan yang disetujui (potong bon, ganti rugi, atau terima dengan catatan). Dulu `rejected`
    # dianggap beres sehingga SPK langsung Selesai.
    claim.update({"status": "open", "rejected_by": actor, "rejected_at": now_iso(),
                  "rejected_reason": reason.strip(), "rejected_action": claim.get("action", ""),
                  "rejected_amount": claim.get("amount", 0.0)})
    claim.setdefault("history", []).append(
        {"at": now_iso(), "event": "rejected", "actor": actor, "note": reason.strip()})
    step["claim"] = claim
    await _save(order)
    await _close_claim_notices(mko_id, "ditolak", actor)
    return safe_doc(order)


async def open_from_qc(mko_id: str, seq: int, *, rejected_qty: float, unit: str, reason: str, task_id: str = "",
                       actor: str = "system", putusan: int = 0) -> None:
    """MP-T4a — tolak QC hasil makloon membuka (atau menambah) klaim langkah itu ke mitra. Klaim yang sedang menunggu
    persetujuan atau sudah disetujui tidak ditimpa — penolakan QC hanya dicatat supaya pemutus melihatnya. Satu keputusan QC
    (`task_id` + urutan `putusan`) dicatat sekali walau diteruskan sesudah prosesnya mati."""
    _find_step(await _get_order(mko_id), seq)
    order = await _saga.claim_tunggu(COLL, mko_id, "mko_claim_qc", actor=actor)
    step = _find_step(order, seq)
    claim = step.get("claim") or blank_claim()
    if task_id and any((x.get("task_id"), x.get("putusan")) == (task_id, putusan) for x in claim.get("qc_rejects") or []):
        return await _saga.release(COLL, mko_id, order[_saga.LOCK]["token"])
    entry = {"at": now_iso(), "qty": round(float(rejected_qty or 0), 3), "unit": unit or "", "reason": reason or "",
             "task_id": task_id, "putusan": putusan, "actor": actor}
    claim.setdefault("qc_rejects", []).append(entry)
    if claim.get("status") in ("none", "", None, "open"):
        claim.update({"status": "open", "required": True})
    claim.setdefault("history", []).append(
        {"at": now_iso(), "event": "qc_reject", "actor": actor,
         "note": f"Tolak QC {qty_num_id(entry['qty'])} {entry['unit']}: {entry['reason']}".strip()})
    step["claim"] = claim
    await _save(order)


async def _close_claim_notices(mko_id: str, outcome: str, actor: str) -> None:
    """Padamkan notifikasi klaim yang sudah diputus (lonceng tidak boleh berbohong)."""
    for atype in ("makloon_claim_approve", "makloon_claim"):
        try:
            await notif.resolve_action(atype, mko_id, outcome=outcome, actor=actor)
        except Exception:  # noqa: BLE001
            continue


async def _save(order: Dict[str, Any], *, lepas_bila_galat: bool = True) -> None:
    """Simpan order yang sedang dipegang; tulisannya sekaligus melepas pegangan. Gagal menghitung → pegangan tetap dilepas, kecuali
    persetujuan: tagihan dan jurnalnya sudah tercatat, jadi pemanggilnya yang memutus (`_tuntaskan`)."""
    kunci = (order.pop(_saga.LOCK, None) or {}).get("token", "")
    try:
        await _tulis(order, kunci)
    except Exception:
        if lepas_bila_galat:
            await _saga.release(COLL, order["id"], kunci)
        raise


async def _tulis(order: Dict[str, Any], kunci: str) -> None:
    # T7 — keputusan klaim bisa MEMBUKA kunci penyelesaian SPK (Sebagian → Selesai).
    from services.makloon_order_service import _recompute_status_and_costing
    before = order.get("status")
    _recompute_status_and_costing(order)
    if before != order.get("status") and order.get("status") == "completed":
        order.setdefault("timeline", []).append({
            "at": now_iso(), "event": "completed",
            "note": "Klaim selisih diputus — SPK selesai (status Sebagian dibuka)."})
    order["updated_at"] = now_iso()
    order["claim_summary"] = summarize(order)
    r = await pintu_status.ganti("makloon_orders", {"id": order["id"], f"{_saga.LOCK}.token": kunci}, order)
    if not r.matched_count:
        await _saga.tolak_kalah(COLL, order["id"])


def summarize(order: Dict[str, Any]) -> Dict[str, Any]:
    open_n = pending = approved = rejected = 0
    amount = 0.0
    for s in order.get("steps", []):
        c = s.get("claim") or {}
        st = c.get("status")
        if st == "open":
            open_n += 1
        elif st == "pending_approval":
            pending += 1
        elif st == "approved":
            approved += 1
            amount += parse_decimal(c.get("amount"), 2)
        elif st == "rejected":
            rejected += 1
    return {"open": open_n, "pending_approval": pending, "approved": approved,
            "rejected": rejected, "approved_amount": round(amount, 2),
            "needs_action": open_n + pending}


async def list_claims(query: Dict[str, Any], *, status: str = "",
                      limit: Optional[int] = 200) -> List[Dict[str, Any]]:
    """Daftar klaim lintas order (layar persetujuan manajer)."""
    flt = dict(query or {})
    rows = await db[COLL].find(flt, {"_id": 0}).sort("created_at", -1).to_list(None)
    out: List[Dict[str, Any]] = []
    for o in rows:
        for s in o.get("steps", []):
            c = s.get("claim") or {}
            if c.get("status") in (None, "", "none"):
                continue
            if status and c.get("status") != status:
                continue
            out.append({
                "mko_id": o.get("id"), "mko_number": o.get("mko_number"),
                "entity_id": o.get("entity_id"), "step_seq": s.get("seq"),
                "process_type": s.get("process_type"),
                "makloon_id": s.get("makloon_id"), "makloon_name": s.get("makloon_name"),
                "output_name": s.get("output_name"), "output_unit": s.get("output_unit"),
                "expected_output_qty": s.get("expected_output_qty"),
                "actual_output_qty": s.get("actual_output_qty"),
                "contract_id": s.get("contract_id", ""),
                "contract_number": s.get("contract_number", ""),
                "service_bill_id": s.get("service_bill_id", ""),
                "claim": c, "received_at": s.get("received_at", ""),
            })
            if limit and len(out) >= limit:
                return out
    return out


async def claim_stats(query: Dict[str, Any]) -> Dict[str, Any]:
    rows = await list_claims(query, limit=None)   # PP-05 — jumlah dan nilainya dari semua klaim
    total_amount = round(sum(parse_decimal((r["claim"] or {}).get("amount"), 2)
                             for r in rows if (r["claim"] or {}).get("status") == "approved"), 2)
    return {
        "total": len(rows),
        "open": len([r for r in rows if r["claim"].get("status") == "open"]),
        "pending_approval": len([r for r in rows if r["claim"].get("status") == "pending_approval"]),
        "approved": len([r for r in rows if r["claim"].get("status") == "approved"]),
        "rejected": len([r for r in rows if r["claim"].get("status") == "rejected"]),
        "approved_amount": total_amount,
    }


async def partner_scorecard(entity_filter: Optional[Dict[str, Any]] = None,
                            limit: int = 50) -> List[Dict[str, Any]]:
    """Skor mitra: jumlah langkah, rata-rata selisih, klaim, nilai klaim (PS-11)."""
    rows = await db[COLL].find(entity_filter or {}, {"_id": 0}).to_list(2000)
    acc: Dict[str, Dict[str, Any]] = {}
    for o in rows:
        for s in o.get("steps", []):
            mid = s.get("makloon_id") or ""
            if not mid or s.get("status") != "received":
                continue
            a = acc.setdefault(mid, {"makloon_id": mid, "makloon_name": s.get("makloon_name", ""),
                                     "steps": 0, "variance_sum": 0.0, "variance_n": 0,
                                     "claims": 0, "claim_amount": 0.0, "on_target": 0})
            a["steps"] += 1
            c = s.get("claim") or {}
            pct = c.get("variance_pct")
            if pct is not None:
                a["variance_sum"] += float(pct)
                a["variance_n"] += 1
                if abs(float(pct)) <= float(c.get("tolerance_pct") or 0):
                    a["on_target"] += 1
            if c.get("status") in ("open", "pending_approval", "approved"):
                a["claims"] += 1
            if c.get("status") == "approved":
                a["claim_amount"] += parse_decimal(c.get("amount"), 2)
    out = []
    for a in acc.values():
        avg = round(a["variance_sum"] / a["variance_n"], 2) if a["variance_n"] else None
        out.append({**a, "avg_variance_pct": avg,
                    "claim_amount": round(a["claim_amount"], 2),
                    "on_target_pct": round(a["on_target"] / a["steps"] * 100, 1) if a["steps"] else None})
    out.sort(key=lambda r: (-(r["claims"] or 0), -(r["steps"] or 0)))
    return out[:limit]
