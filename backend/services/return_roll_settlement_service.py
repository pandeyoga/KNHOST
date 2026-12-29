"""UAT 23 Okt (permintaan pemilik) — PENYELESAIAN RETUR PER ROLL, boleh bertahap.

Tiap roll klaim diputus sendiri:
  · Pengembalian Dana / Store Credit / Tukar Barang — roll kembali ke stok (karantina) dengan qty aktual QC;
  · Cutloss — qty cacat dari catatan MD per roll (potongan baik kembali ke pelanggan lewat pecah roll MD);
  · Diskon — nominal keputusan Finance; kain tetap / dikirim balik ke pelanggan;
  · Tolak klaim — tanpa kompensasi; kain dikirim balik ke pelanggan.
Satu PENYELESAIAN (event) boleh mencampur outcome dan tidak harus memuat semua roll — sisanya diputus di penyelesaian
berikutnya. Retur baru berstatus selesai bila semua roll sudah diputus (seragam → status lama, campuran → `settled`).

Uang per penyelesaian = SATU Nota Kredit berbaris per roll. Nilainya memotong sisa tagihan SO asal lebih dulu (LN-091,
urutan: nego → pengembalian dana → store credit → tukar barang, supaya saldo tukar barang tersisa paling akhir),
sisanya ke tujuan outcome-nya: refund kas · saldo pelanggan · pengurang piutang. Jurnal per penyelesaian
(source_id `<retur>:<penyelesaian>`), mutasi kas & saldo ber-ref yang sama → idempoten & bisa dibalik per penyelesaian.
"""
from typing import Any, Dict, List, Optional, Tuple

from core_utils import new_id, now_iso, rupiah
import penjaga_isian
from db import db
from services import pintu_status
from services import gl_service
from services import return_qc2_flow as qflow   # RQC-T4 — cabang retur pemeriksaan dua tahap (`flow="qc2"`)
from services import return_state as st
from services.doc_events import catat_dibuat
from services.kunci_uang_retur import kas_retur_ditahan, klaim_uang, terputus, uang_retur_terkunci

OUTCOMES: Dict[str, Dict[str, Any]] = {
    "refund": {"label": "Pengembalian Dana", "group": "refund", "family": "refund", "stock": True},
    "store_credit": {"label": "Saldo pelanggan", "group": "store_credit", "family": "credit", "stock": True},
    "exchange": {"label": "Tukar Barang", "group": "exchange", "family": "credit", "stock": True},
    "cutloss": {"label": "Cutloss", "group": "nego", "family": "nego", "stock": False},
    "discount": {"label": "Diskon", "group": "nego", "family": "nego", "stock": False},
    "reject": {"label": "Tolak klaim", "group": "", "family": "reject", "stock": False},
}
FAMILY_STATE = {"refund": st.REFUND_SETTLED, "credit": st.CREDIT_SETTLED, "nego": st.NEGO_SETTLED}
FAMILY_OUTCOME = {"refund": st.OUTCOME_REFUND, "credit": st.OUTCOME_STORE_CREDIT, "nego": st.OUTCOME_NEGO}
# Urutan pemotongan sisa tagihan SO asal (LN-091): saldo tukar barang dipertahankan paling akhir.
#: G6-C — aksi klaim dokumen retur (nama yang tampil di Kunci Saga); "Lengkapi" meneruskan tinggalan keduanya
SELESAIKAN, LENGKAPI, BALIK = "sales_return_roll_settle", "sales_return_roll_settle_complete", "sales_return_roll_reverse"
LENGKAPI_DARI = (SELESAIKAN, LENGKAPI)
BILL_ORDER = ("nego", "refund", "store_credit", "exchange")
OPEN_STATUSES = ("inspected", "approved")


class RollSettlementError(ValueError):
    pass


def is_roll_mode(ret: Dict[str, Any]) -> bool:
    """Penyelesaian per roll berlaku bila SEMUA baris retur menunjuk roll klaim (retur lama tanpa roll = jalur lama)."""
    items = ret.get("items") or []
    return bool(items) and all(it.get("roll_ids") for it in items)


async def roll_rows(ret: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Roll klaim + pilihan outcome yang SAH saat ini (dengan alasan bila belum bisa)."""
    from services.return_journey_service import physical_warehouse
    comp = ret.get("compensation") or {}
    decided = comp.get("status") == "decided"
    comp_lines = comp.get("lines") or [] if decided else []
    allowed_types = (ret.get("policy_snapshot") or {}).get("allowed_return_types")
    exchange_ok = not allowed_types or "penggantian" in allowed_types
    settled = ret.get("roll_outcomes") or {}
    status = ret.get("status")
    ids = [r for it in ret.get("items") or [] for r in (it.get("roll_ids") or [])]
    nos = {r["id"]: r async for r in db.inventory_rolls.find({"id": {"$in": ids}},
                                                              {"_id": 0, "id": 1, "roll_no": 1, "status": 1})}
    cut_by_roll: Dict[str, List[Dict[str, Any]]] = {}
    for c in ret.get("cutloss") or []:
        if c.get("roll_id"):
            cut_by_roll.setdefault(c["roll_id"], []).append(c)
    # G7-T2 (M2) — retur dua tahap tetap `approved` sesudah QC Rancamalang; selesainya QC dibaca per roll
    selesai_qc = await qflow.qc_done_rolls(ret, db) if qflow.is_qc2(ret) else frozenset()
    rows: List[Dict[str, Any]] = []
    for i, it in enumerate(ret.get("items") or []):
        insp = it.get("inspection") or {}
        results = insp.get("roll_results") or {}
        pid = it.get("product_id", "")
        for rid in it.get("roll_ids") or []:
            rr = results.get(rid) or {}
            claim = round(float((it.get("roll_qtys") or {}).get(rid) or 0), 4)
            actual = round(float(rr["actual_qty"]) if rr.get("actual_qty") is not None else claim, 4)
            wh = physical_warehouse(ret, rid)
            cuts = cut_by_roll.get(rid, [])
            cut_qty = round(sum(float(c.get("qty_base") or 0) for c in cuts), 4)
            split_done = any((c.get("split") or {}).get("status") == "done" for c in cuts)
            prev = settled.get(rid) or {}
            qc_ok = bool(rr) and status == "inspected"
            stock_why = ("Roll sudah dipecah (cutloss) — hanya bisa diselesaikan sebagai Cutloss." if split_done else
                         "Barang roll ini belum diterima gudang (scan Terima/Tiba)." if not wh else
                         "QC roll ini belum selesai." if not qc_ok else "")
            cut_line = any(x.get("product_id") == pid and x.get("kind") == "cutloss" for x in comp_lines)
            disc_line = next((x for x in comp_lines if x.get("product_id") == pid and x.get("kind") == "discount"), None)
            cut_why = ("Catat qty cacat roll ini dulu (MD, panel Cutloss & diskon)." if cut_qty <= 0 else
                       "Nilai cutloss belum diputus Finance." if not cut_line else
                       "QC roll ini belum selesai." if status != "inspected" else "")
            disc_why = ("Roll sudah dipecah (cutloss) — hanya bisa diselesaikan sebagai Cutloss." if split_done else
                        "Nominal diskon barang ini belum diputus Finance." if not disc_line else
                        "Diskon barang ini sudah dipakai di penyelesaian sebelumnya." if (disc_line or {}).get("used_by") else
                        "Sebelum QC hanya diskon dari foto/video (bukti terlampir di keputusan Finance)."
                        if status == "approved" and rid not in selesai_qc and not (disc_line or {}).get("evidence_ids") else "")
            opts = []
            for v, why in (("refund", stock_why), ("store_credit", stock_why),
                           ("exchange", stock_why or ("" if exchange_ok else "Kebijakan retur tidak mengizinkan tukar barang.")),
                           ("cutloss", cut_why), ("discount", disc_why),
                           ("reject", "Roll sudah dipecah (cutloss) — hanya bisa diselesaikan sebagai Cutloss." if split_done else "")):
                opts.append({"value": v, "label": OUTCOMES[v]["label"], "ok": not why, "why": why})
            if qflow.is_qc2(ret):   # RQC-T4 — Finance sebelum QC: qty = klaim disetujui, pilihan qc2 (spec §5.5(3))
                from services.return_qc2_stock import qc2_options
                actual, opts = claim, qc2_options(opts, exchange_ok)
            rows.append({
                "roll_id": rid, "roll_no": rr.get("roll_no") or (nos.get(rid) or {}).get("roll_no", rid),
                "item_index": i, "product_id": pid, "product_name": it.get("product_name", ""), "unit": it.get("unit", ""),
                "claim_qty": claim, "actual_qty": actual, "grade": rr.get("grade", ""),
                "condition": rr.get("condition") or it.get("condition", "ok"), "received_at": wh,
                "cut_qty": cut_qty, "cut_treatment": next((c.get("treatment") for c in cuts if c.get("treatment")), ""),
                "split_done": split_done, "settled": prev, "options": [] if prev else opts})
    return rows


async def _net_price(order: Dict[str, Any], pid: str, roll_id: str) -> float:
    from services.harga_berlaku import harga_item, harga_pesanan
    return harga_item(await harga_pesanan(order), {"product_id": pid, "roll_ids": [roll_id]})


async def _bagi_uang(ret: Dict[str, Any], order: Dict[str, Any], group_net: Dict[str, float], net: float, ppn: float,
                     gross: float, payout: str, refund_account_code: str, *, terpotong: Optional[float] = None,
                     ongkir_tetap: Optional[Dict[str, Any]] = None, lebih_ke_saldo: bool = False) -> Dict[str, Any]:
    """Pembagian SATU nota: potong sisa tagihan SO asal → tunai / saldo menurut hasil tiap roll (− ongkir pelanggan qc2).
    Dipakai rencana baru (`plan_event`) dan penilaian ulang rencana yang basi (`_nilai_ulang`):
    `terpotong` = tagihan yang sudah dipotong nota ini (nominalnya tetap); `ongkir_tetap` = potongan ongkir yang sudah
    dicatat; `lebih_ke_saldo` = kompensasi "kurangi tagihan" yang tidak lagi muat menjadi saldo pelanggan."""
    eid = ret.get("entity_id", "")
    frac = (ppn / net) if net > 0 else 0.0
    group_gross: Dict[str, float] = {}
    for g in BILL_ORDER:
        group_gross[g] = round(group_net[g] * (1 + frac), 2)
    resid = round(gross - sum(group_gross.values()), 2)
    if resid and gross > 0:   # selisih pembulatan PPN ke kelompok terbesar
        top = max(group_gross, key=group_gross.get)
        group_gross[top] = round(group_gross[top] + resid, 2)

    from services.credit_note_service import outstanding_terkirim   # barang yang belum dikirim belum menjadi tagihan
    open_amt = await outstanding_terkirim(order) if order else 0.0
    from services.return_policy_service import return_assumptions
    bill_first = terpotong is not None or bool((await return_assumptions(eid)).get("bill_first", True))
    cap = (open_amt if terpotong is None else round(terpotong, 2)) if order else 0.0
    bill: Dict[str, float] = {}
    for g in BILL_ORDER:
        eligible = (g == "nego" and payout == "") or bill_first
        take = round(min(group_gross[g], cap), 2) if eligible and group_gross[g] > 0 else 0.0
        bill[g], cap = take, round(cap - take, 2)
    rest = {g: round(group_gross[g] - bill[g], 2) for g in BILL_ORDER}
    nego_dest = {"": "store_credit" if lebih_ke_saldo else "ar", "refund": "cash", "store_credit": "store_credit"}[payout]
    cash = rest["refund"] + (rest["nego"] if nego_dest == "cash" else 0.0)
    saldo = rest["store_credit"] + rest["exchange"] + (rest["nego"] if nego_dest == "store_credit" else 0.0)
    ar_rest = rest["nego"] if nego_dest == "ar" else 0.0
    bill_total = round(sum(bill.values()), 2)
    q6: Dict[str, Any] = {}
    if qflow.is_qc2(ret):   # RQC-T6 — ongkir tanggungan pelanggan dipotong: tunai → saldo → potong piutang (RQ-3d)
        from services import return_qc2_ongkir as _ong
        cash, saldo, bill_total, q6 = await _ong.plan_deduction(ret, cash, saldo, bill_total, tetap=ongkir_tetap)
        rest["exchange"] = min(rest["exchange"], round(saldo, 2))
    problem = ""
    if ar_rest > 0.01:
        problem = (f"Sisa tagihan {ret.get('order_number') or 'SO asal'} hanya {rupiah(open_amt)} — kompensasi "
                   f"cutloss/diskon {rupiah(group_gross['nego'])} melebihinya. Pilih 'Jadi saldo' atau 'Refund tunai'.")
    # Kas & Bank 1 — kode pemilih refund (jenis kas) disimpan di rencana; akun jurnal = `cash_ledger.akun_refund` saat
    # posting (`_settlement_credits`, rekening penerima diisi `execute`). Pratinjau di sini belum tahu rekeningnya.
    from services import cash_ledger as _cl
    cash_acc = (await _cl.akun_refund(eid, "", refund_account_code))["kode_pilihan"]
    split = [x for x in (
        {"kind": "source_bill", "label": f"Potong sisa tagihan {ret.get('order_number') or 'SO asal'}", "amount": bill_total},
        {"kind": "cash", "label": "Refund tunai ke pelanggan", "amount": round(cash, 2)},
        {"kind": "store_credit", "label": "Jadi saldo pelanggan" + (" (termasuk saldo tukar barang)" if rest["exchange"] > 0 else ""),
         "amount": round(saldo, 2)},
    ) if x["amount"] > 0] + q6.pop("_split", [])   # RQC-T6 — "Dipotong ongkir retur (ditanggung pelanggan)"
    credits = [(gl_service.ACC_PIUTANG, bill_total + ar_rest, "Pengurang piutang"),
               (cash_acc, cash, "Refund tunai"),
               (gl_service.ACC_STORE_CREDIT, saldo, "Saldo pelanggan")] + q6.pop("_credits", [])
    return {"split": split, "credits": credits, "problem": problem,
            "refund_account_code": cash_acc if cash > 0 else "", "bill_total": bill_total, "cash_total": round(cash, 2),
            "saldo_total": round(saldo, 2), "ar_rest": round(ar_rest, 2), "exchange_credit": rest["exchange"],
            "source_open": open_amt, **q6}


async def _jurnal_pratinjau(ret: Dict[str, Any], lines: List[Dict[str, Any]], net: float, ppn: float, cogs: float,
                            credits: List[Any]) -> Tuple[List[Dict[str, Any]], Dict[str, Any]]:
    """→ (baris jurnal untuk dibaca orang, pembagian HPP perkiraan)."""
    eid, qc2 = ret.get("entity_id", ""), qflow.is_qc2(ret)
    hpp: Dict[str, Any] = {"cogs": cogs}
    if qc2:   # RQC-T4 — perkiraan pratinjau: roll di karantina retur → persediaan, belum di gudang KN → transit
        from services.return_qc2_stock import estimate_split
        hpp = await estimate_split(ret, lines, cogs)
    raw = gl_service.sales_return_settlement_lines(net=net, ppn=ppn, credits=credits,
                                                   label="(nomor Nota Kredit saat terbit)", **hpp)
    from services import gl_mapping_service as _glm
    journal = await _glm.remap_lines(raw, eid, "sales_return")
    names = await gl_service._account_names([ln["account_code"] for ln in journal])
    cost_codes = {await gl_service.account_for("persediaan.persediaan", eid), await gl_service.account_for("persediaan.hpp", eid)}
    cost_codes |= {hpp["transit_account"]} if qc2 else set()   # RQC-T4 — baris transit = baris biaya
    for ln in journal:
        ln["account_name"] = names.get(ln["account_code"], "")
        ln["cost"] = ln["account_code"] in cost_codes
    return journal, hpp


async def plan_event(ret: Dict[str, Any], decisions: List[Dict[str, Any]], payout: str = "",
                     refund_account_code: str = "") -> Dict[str, Any]:
    """Hitung satu penyelesaian TANPA menulis apa pun: baris per roll, Nota Kredit, pembagian, jurnal."""
    from services import return_service as rs
    if ret.get("status") not in OPEN_STATUSES:
        raise RollSettlementError(f"Retur berstatus '{ret.get('status')}' — penyelesaian hanya sesudah disetujui/QC.")
    if not is_roll_mode(ret):
        raise RollSettlementError("Retur ini tidak menunjuk roll — pakai penyelesaian per barang.")
    rows = {r["roll_id"]: r for r in await roll_rows(ret)}
    chosen: List[Tuple[Dict[str, Any], str]] = []
    for d in decisions or []:
        rid, oc = d.get("roll_id", ""), (d.get("outcome") or "").strip()
        if not oc:
            continue   # roll ini belum diputus pada penyelesaian ini
        row = rows.get(rid)
        if not row:
            raise RollSettlementError("Roll bukan roll klaim retur ini.")
        if row["settled"]:
            raise RollSettlementError(f"Roll {row['roll_no']} sudah diputus di penyelesaian ke-{row['settled'].get('seq')}.")
        opt = next((o for o in row["options"] if o["value"] == oc), None)
        if not opt:
            raise RollSettlementError(f"Outcome '{oc}' tidak dikenal.")
        if not opt["ok"]:
            raise RollSettlementError(f"{row['roll_no']}: {opt['why']}")
        chosen.append((row, oc))
    if not chosen:
        raise RollSettlementError("Pilih outcome minimal untuk satu roll.")
    if payout not in ("", "refund", "store_credit"):
        raise RollSettlementError("Kompensasi cutloss/diskon: refund | store_credit | kosong (kurangi piutang SO asal).")

    order = await db.sales_orders.find_one({"id": ret["order_id"]}, {"_id": 0}) or {}
    comp_lines = (ret.get("compensation") or {}).get("lines") or []
    # Diskon Finance per barang dibagi ke roll diskon barang itu menurut qty aktual.
    disc_rolls: Dict[str, List[Dict[str, Any]]] = {}
    for row, oc in chosen:
        if oc == "discount":
            disc_rolls.setdefault(row["product_id"], []).append(row)
    eff: List[Tuple[Dict[str, Any], str, Dict[str, Any]]] = []
    for row, oc in chosen:
        if oc == "reject":
            continue
        item = {"product_id": row["product_id"], "product_name": row["product_name"], "unit": row["unit"],
                "condition": row["condition"], "reason": OUTCOMES[oc]["label"], "roll_ids": [row["roll_id"]]}
        if OUTCOMES[oc]["stock"]:
            item["quantity_returned"] = row["actual_qty"]
        elif oc == "cutloss":
            price = await _net_price(order, row["product_id"], row["roll_id"])
            item.update(quantity_returned=row["cut_qty"], credit_amount=round(row["cut_qty"] * price, 2))
        else:
            line = next(x for x in comp_lines if x.get("product_id") == row["product_id"] and x.get("kind") == "discount")
            peers = disc_rolls[row["product_id"]]
            tot = sum(r["actual_qty"] for r in peers) or len(peers)
            share = (row["actual_qty"] or 1) / tot
            item.update(quantity_returned=round(float(line["qty"]) * share, 4),
                        credit_amount=round(float(line["amount"]) * share, 2))
        if float(item["quantity_returned"] or 0) <= 0:
            raise RollSettlementError(f"{row['roll_no']}: qty penyelesaian 0 — periksa qty aktual / qty cacat.")
        eff.append((row, oc, item))

    fig = await rs._cn_figures(ret, [x[2] for x in eff], post_stock=False) if eff else \
        {"order": order, "lines": [], "net": 0.0, "ppn": 0.0, "gross": 0.0, "ppn_rate": float(order.get("ppn_rate") or 0)}
    group_net: Dict[str, float] = {g: 0.0 for g in BILL_ORDER}
    lines, cogs, sources = [], 0.0, []
    costs: Dict[str, Tuple[float, float]] = {}   # RQC-T4 — biaya nota per roll (qc2: nilai roll sejak nota kredit)
    for (row, oc, item), ln in zip(eff, fig["lines"]):
        c = 0.0
        if OUTCOMES[oc]["stock"] and row["condition"] != "damaged":
            # PK-27 (IV-08) — biaya roll ini saat dijual (potret surat jalan), fungsi yang sama dengan restock roll.
            uc, _base, src = await rs.return_unit_cost(ret, {**item, "roll_ids": [row["roll_id"]]}, roll_id=row["roll_id"])
            c = round(row["actual_qty"] * uc, 2)
            sources.append(src)
            costs[row["roll_id"]] = (uc, _base)
        cogs += c
        group_net[OUTCOMES[oc]["group"]] += ln["line_total"]
        lines.append({**ln, "roll_id": row["roll_id"], "roll_no": row["roll_no"], "outcome": oc,
                      "outcome_label": OUTCOMES[oc]["label"], "cogs": c})
    net, ppn, gross = fig["net"], fig["ppn"], fig["gross"]
    qc2 = qflow.is_qc2(ret)
    uang = await _bagi_uang(ret, order, group_net, net, ppn, gross, payout, refund_account_code)
    journal, hpp = await _jurnal_pratinjau(ret, lines, net, ppn, cogs, uang.pop("credits"))
    per_roll = []
    by_roll_line = {ln["roll_id"]: ln for ln in lines}
    for row, oc in chosen:
        ln = by_roll_line.get(row["roll_id"]) or {}
        back = 0.0
        if oc == "cutloss":
            back = round(max(row["actual_qty"] - row["cut_qty"], 0.0), 4)
        elif oc in ("discount", "reject") and row["received_at"]:
            back = row["actual_qty"]
        per_roll.append({"roll_id": row["roll_id"], "roll_no": row["roll_no"], "item_index": row["item_index"],
                         "product_id": row["product_id"], "product_name": row["product_name"], "unit": row["unit"],
                         "outcome": oc, "outcome_label": OUTCOMES[oc]["label"], "actual_qty": row["actual_qty"],
                         "qty_stock": row["actual_qty"] if OUTCOMES[oc]["stock"] else 0.0,
                         "qty_cut": row["cut_qty"] if oc == "cutloss" else 0.0, "cut_treatment": row["cut_treatment"],
                         "qty_back": back, "credit_qty": ln.get("quantity", 0.0), "unit_price": ln.get("unit_price", 0.0),
                         "credit_amount": ln.get("line_total", 0.0), "cogs": ln.get("cogs", 0.0),
                         "received_at": row["received_at"], "condition": row["condition"]})
    q2: Dict[str, Any] = {}
    if qc2:   # RQC-T4 — biaya nota per roll + perkiraan pembagian HPP (ditetapkan ulang di langkah stok `_apply`)
        from services.return_qc2_stock import BASIS_QC2
        for p in per_roll:
            p["unit_cost"], p["base_unit_cost"] = costs.get(p["roll_id"], (0.0, 0.0))
        q2 = {"cogs_stock": hpp["cogs"], "cogs_transit": hpp["cogs_transit"], "basis": BASIS_QC2}
    return {"rolls": per_roll, "lines": lines, "net_amount": net, "ppn_amount": ppn, "gross_amount": gross,
            "ppn_rate": fig.get("ppn_rate", 0.0), "cogs_amount": round(cogs, 2), "cogs_source": rs.cogs_source_of(sources),
            "journal": journal, "payout": payout, "order_number": ret.get("order_number", ""),
            "source_bill_checked": True, "post_stock": any(r["qty_stock"] > 0 for r in per_roll),
            "basis": "Harga transaksi neto efektif SO asal × qty aktual QC (stok) · qty cacat (cutloss) · nominal Finance (diskon)",
            **q2, **uang}   # RQC-T4 · RQC-T6 (`ongkir_potong`, `ongkir_sisa`, `ongkir_entries`)


def _final_status(ret: Dict[str, Any], outcomes: Dict[str, Dict[str, Any]]) -> Tuple[Optional[str], str]:
    """(status akhir, outcome) bila SEMUA roll klaim sudah diputus; (None, "") bila masih ada yang belum."""
    ids = [r for it in ret.get("items") or [] for r in (it.get("roll_ids") or [])]
    if any(r not in outcomes for r in ids):
        return None, ""
    fams = {OUTCOMES[o["outcome"]]["family"] for o in outcomes.values()} - {"reject"}
    if not fams:
        return st.REJECTED, st.OUTCOME_REJECT
    if len(fams) == 1:
        f = next(iter(fams))
        return FAMILY_STATE[f], FAMILY_OUTCOME[f]
    return st.SETTLED_MIXED, "mixed"


async def _tanya_uang_keluar(ret: Dict[str, Any], actor: Dict[str, Any], tunai: float) -> None:
    """PP-14 — sebelum tulisan pertama: aturan orang kedua retur ditanya lagi saat uangnya keluar."""
    from services import uang_keluar
    await uang_keluar.periksa_uang_retur(actor, ret, tunai)


@uang_retur_terkunci
async def execute(return_id: str, decisions: List[Dict[str, Any]], actor: Dict[str, Any], *, payout: str = "",
                  refund_account_code: str = "", decision_note: str = "", notes: str = "",
                  attachment_ids: Optional[List[str]] = None, refund_account_id: str = "") -> Dict[str, Any]:
    from services import atomic_claim as saga
    ret = await db.sales_returns.find_one({"id": return_id}, {"_id": 0})
    if not ret:
        raise RollSettlementError("Retur tidak ditemukan")
    if any(e.get("status") == "posting" for e in ret.get("settlements") or []):
        raise RollSettlementError("Ada penyelesaian yang belum tuntas — tekan 'Lengkapi' dulu.")
    plan = await plan_event(ret, decisions, payout, refund_account_code)
    if plan["problem"]:
        raise RollSettlementError(plan["problem"])
    if plan["gross_amount"] > 0:
        # PK-32 (FX-12) — batas total nota kredit pesanan diperiksa SEBELUM klaim/stok/nota (409 tanpa tulisan)
        from services import credit_note_service as _cns
        await _cns.assert_cap({"id": ret["order_id"]}, plan["gross_amount"])
    if plan["cash_total"] > 0:
        # PK-20 — rekening penerima refund tunai diperiksa SEBELUM klaim/stok/nota kredit; tersimpan di rencana supaya
        # "Lengkapi" memakai rekening yang sama.
        from services import cash_ledger as _cl
        plan["refund_account_id"] = (await _cl.periksa_rekening(
            ret.get("entity_id", ""), refund_account_id,
            _cl.cash_type_for(plan["refund_account_code"])))["account_id"]
        await _tanya_uang_keluar(ret, actor, plan["cash_total"])
    seq = int(ret.get("settlement_seq") or 0) + 1
    event = {"id": new_id("rst"), "seq": seq, "status": "posting", "at": now_iso(), "by": actor.get("name", ""),
             "by_role": actor.get("role", ""), "decision_note": (decision_note or "").strip(), "notes": notes or "",
             "attachment_ids": list(attachment_ids or []), "payout": payout, "plan": plan, "restocked": [],
             # G6-C — pilihan orangnya tetap diingat walau rencana ini belum mengeluarkan tunai (`_nilai_ulang`)
             "refund_pilihan": {"account_id": refund_account_id or "", "code": refund_account_code or ""}}
    # Niatnya = penyelesaian ini; rencananya tersimpan di `settlements`. Klaim tinggalan proses mati boleh diganti di sini:
    # tidak ada baris `posting` (diperiksa di atas), jadi uangnya belum disentuh atau sudah tuntas.
    await klaim_uang(return_id, SELESAIKAN, niat={"settlement_id": event["id"]}, actor=actor.get("name", ""),
                     penerus_dari=LENGKAPI_DARI,
                     precondition={"status": ret["status"], "settlement_seq": ret.get("settlement_seq")})
    await db.sales_returns.update_one({"id": return_id}, {"$push": {"settlements": event},
                                                         "$set": {"settlement_seq": seq, "updated_at": now_iso()}})
    try:
        return await _apply(return_id, event["id"], actor)
    except Exception as exc:   # noqa: BLE001 — kunci dibiarkan (terlihat di Kunci Saga), penyelesaian bisa dilengkapi
        await saga.mark_failed("sales_returns", return_id, str(getattr(exc, "detail", "") or exc))
        raise


@uang_retur_terkunci
async def complete(return_id: str, settlement_id: str, actor: Dict[str, Any], *,
                   refund_account_id: str = "") -> Dict[str, Any]:
    """Lengkapi penyelesaian yang terhenti di tengah (efek idempoten: stok, Nota Kredit, tagihan, jurnal, kas, saldo).
    Bagian yang belum tertulis dinilai ulang dulu terhadap sisa tagihan SEKARANG (`_nilai_ulang`); tunai yang baru muncul
    di situ keluar dari `refund_account_id` atau rekening yang dulu dipilih."""
    ret = await db.sales_returns.find_one({"id": return_id}, {"_id": 0})
    ev = next((e for e in (ret or {}).get("settlements") or [] if e["id"] == settlement_id), None)
    if not ev:
        raise RollSettlementError("Penyelesaian tidak ditemukan")
    if ev.get("status") == "done" and terputus(ret, LENGKAPI_DARI):   # mati di pekerjaan akhirnya
        await _penutup(return_id, settlement_id, actor)
    if ev.get("status") == "done" and qflow.is_qc2(ret) and ev.get("credit_note_id"):
        # RQC-T4 — retur qc2: "Lengkapi" juga menuntaskan jurnal nota kredit yang gagal (02 §1 ULANG; idempoten)
        from services import credit_note_service as _cns
        await _cns.settle(ev["credit_note_id"], actor)
        return await db.sales_returns.find_one({"id": return_id}, {"_id": 0})
    if ev.get("status") == "done":
        return ret
    from services import atomic_claim as saga
    await klaim_uang(return_id, LENGKAPI, niat={"settlement_id": settlement_id}, actor=actor.get("name", ""),
                     penerus_dari=LENGKAPI_DARI)
    try:
        await _nilai_ulang(return_id, settlement_id, actor, refund_account_id=refund_account_id)
        return await _apply(return_id, settlement_id, actor, diteruskan=True)
    except Exception as exc:   # noqa: BLE001 — sama dengan `execute`: tetap terlihat di Kunci Saga dan bisa dilengkapi lagi
        await saga.mark_failed("sales_returns", return_id, str(getattr(exc, "detail", "") or exc))
        raise


async def lanjutkan(doc: Dict[str, Any], aktor: Dict[str, Any]) -> Dict[str, Any]:
    """Pelanjut `niat.PELANJUT_KUNCI`: penyelesaian yang servernya mati di tengah dituntaskan sama dengan "Lengkapi"
    (rencananya dinilai ulang). Bila rekening tunainya harus dipilih orang, penyelesaiannya menunggu tombol Lengkapi."""
    return await _lanjutkan(doc["id"], aktor)


@uang_retur_terkunci
async def _lanjutkan(return_id: str, aktor: Dict[str, Any]) -> Dict[str, Any]:
    from services import atomic_claim as saga
    ret = await db.sales_returns.find_one({"id": return_id}, {"_id": 0}) or {}
    kunci = ret.get(saga.LOCK) or {}
    if not terputus(ret, LENGKAPI_DARI):
        from fastapi import HTTPException
        raise HTTPException(status_code=409, detail="Proses ini masih berjalan atau sudah tuntas. Muat ulang sebentar lagi.")
    sid = (kunci.get("niat") or {}).get("settlement_id") or ""
    if any(e["id"] == sid for e in ret.get("settlements") or []):
        return await complete(return_id, sid, aktor)
    await saga.release("sales_returns", return_id, kunci.get("token") or "")   # mati sebelum ada yang ditulis
    return await db.sales_returns.find_one({"id": return_id}, {"_id": 0})


async def _penutup(return_id: str, settlement_id: str, actor: Dict[str, Any]) -> None:
    """Pekerjaan sesudah uangnya tuntas: SPK QC yang tidak perlu ditutup, tahap barang dihitung ulang, lalu kuncinya
    dilepas (terakhir, supaya yang mati di sini masih diteruskan). Aman diulang."""
    from services import atomic_claim as saga
    ret = await db.sales_returns.find_one({"id": return_id}, {"_id": 0}) or {}
    ev = next((e for e in ret.get("settlements") or [] if e["id"] == settlement_id), {})
    try:
        if ev.get("tanpa_qc"):
            from services import inspection_service as ins
            await ins.close_unneeded_return_spk(return_id, actor, "Diselesaikan tanpa QC fisik (diskon dari foto/video / klaim ditolak)")
        if qflow.is_qc2(ret):   # RQC-T4 — keputusan "Diskon" mengubah roll yang ditunggu (penulis tunggal, INV-RQC-01)
            await qflow.refresh_goods_stage(return_id)
    finally:
        kunci = ret.get(saga.LOCK) or {}
        if kunci.get("action") in LENGKAPI_DARI:
            await saga.release("sales_returns", return_id, kunci["token"])


async def _nota_penyelesaian(return_id: str, settlement_id: str) -> Optional[Dict[str, Any]]:
    return await db.credit_notes.find_one({"return_id": return_id, "settlement_id": settlement_id,
                                           "status": {"$ne": "void"}}, {"_id": 0})


async def _harga_ulang(ret: Dict[str, Any], order: Dict[str, Any], plan: Dict[str, Any]) -> Dict[str, Any]:
    """Nilai nota yang BELUM terbit dihitung ulang: harga baris pesanan bisa sudah dipakai nota retur lain di sela. Jumlah
    barang, hasil tiap roll, nominal diskon Finance, dan harga modalnya tetap."""
    from services import return_service as rs
    pakai = [p for p in plan["rolls"] if p["outcome"] != "reject"]
    items = []
    for p in pakai:
        item = {"product_id": p["product_id"], "product_name": p["product_name"], "unit": p["unit"],
                "condition": p["condition"], "reason": p["outcome_label"], "quantity_returned": p["credit_qty"],
                "roll_ids": [p["roll_id"]]}
        if OUTCOMES[p["outcome"]]["stock"]:
            item["quantity_returned"] = p["qty_stock"]
        elif p["outcome"] == "cutloss":
            item.update(quantity_returned=p["qty_cut"],
                        credit_amount=round(p["qty_cut"] * await _net_price(order, p["product_id"], p["roll_id"]), 2))
        else:
            item["credit_amount"] = p["credit_amount"]
        items.append(item)
    fig = await rs._cn_figures(ret, items, post_stock=False)
    lama = {ln["roll_id"]: ln for ln in plan["lines"]}
    lines = [{**lama.get(p["roll_id"], {}), **ln} for p, ln in zip(pakai, fig["lines"])]
    per = {ln["roll_id"]: ln for ln in lines}
    rolls = [{**p, "unit_price": per[p["roll_id"]]["unit_price"], "credit_amount": per[p["roll_id"]]["line_total"]}
             if p["roll_id"] in per else p for p in plan["rolls"]]
    return {"lines": lines, "rolls": rolls, "net_amount": fig["net"], "ppn_amount": fig["ppn"], "gross_amount": fig["gross"]}


async def _nilai_ulang(return_id: str, settlement_id: str, actor: Dict[str, Any], *,
                       refund_account_id: str = "") -> Dict[str, Any]:
    """G6-C — rencana penyelesaian yang belum tuntas dicocokkan dengan tagihan SEKARANG (di bawah kunci pesanan). → rencana.

    * Jurnalnya sudah terbit → angkanya resmi, tidak diubah.
    * Tagihan sudah dipotong nota ini → nominal potongan itu tetap; hanya sisanya yang dibagi ulang bila berbeda.
    * Nota sudah ada tetapi belum memotong → nilainya tetap, pembagiannya dihitung ulang, notanya disesuaikan.
    * Nota belum ada → harga dan pembagiannya dihitung ulang.
    Yang tidak lagi muat di tagihan mengikuti hasil tiap roll (tunai / saldo); kompensasi "kurangi tagihan" menjadi saldo.
    Rencana sebelumnya disimpan di `rencana_lama` penyelesaian itu."""
    from fastapi import HTTPException
    from services import ar_allocation_service as aas
    from services import cash_ledger as _cl
    from services import credit_note_service as cns
    ret = await db.sales_returns.find_one({"id": return_id}, {"_id": 0})
    ev = next(e for e in ret.get("settlements") or [] if e["id"] == settlement_id)
    plan = ev["plan"]
    if plan["gross_amount"] <= 0:
        return plan
    cn = await _nota_penyelesaian(return_id, settlement_id)
    if await gl_service._already_posted("sales_return", f"{return_id}:{settlement_id}"):
        return plan
    order = await db.sales_orders.find_one({"id": ret["order_id"]}, {"_id": 0}) or {}
    terpotong: Optional[float] = None
    if cn:
        pid = aas.payment_id("nota_kredit", cn["id"], ret["order_id"], "")
        baris = next((p for p in order.get("payments") or [] if p.get("id") == pid), None)
        if baris or cns._effects_of(cn)["allocation"] in ("done", "skipped"):
            terpotong = round(float((baris or {}).get("amount") or 0), 2)
    if terpotong is not None and abs(terpotong - plan["bill_total"]) <= cns.EPS:
        return plan
    nilai = {} if cn else await _harga_ulang(ret, order, plan)
    baru = {**plan, **nilai}
    if terpotong is None and qflow.is_qc2(ret):   # potongan ongkir dibagi ulang; ditandai lagi oleh `_apply`
        from services import return_qc2_ongkir as _ong
        await _ong.undo_deductions(return_id, [settlement_id])
        ret = await db.sales_returns.find_one({"id": return_id}, {"_id": 0})
    kelompok = {g: 0.0 for g in BILL_ORDER}
    for ln in baru["lines"]:
        kelompok[OUTCOMES[ln["outcome"]]["group"]] += ln["line_total"]
    pilihan = ev.get("refund_pilihan") or {}
    uang = await _bagi_uang(ret, order, kelompok, baru["net_amount"], baru["ppn_amount"], baru["gross_amount"],
                            plan.get("payout") or "", plan.get("refund_account_code") or pilihan.get("code") or "",
                            terpotong=terpotong, ongkir_tetap=plan if terpotong is not None else None, lebih_ke_saldo=True)
    baru["journal"], _hpp = await _jurnal_pratinjau(ret, baru["lines"], baru["net_amount"], baru["ppn_amount"],
                                                    plan["cogs_amount"], uang.pop("credits"))
    for k in ("ongkir_potong", "ongkir_sisa", "ongkir_entries", "refund_account_id"):
        baru.pop(k, None)
    baru.update(uang)
    if baru["cash_total"] > 0:
        rekening = refund_account_id or plan.get("refund_account_id") or pilihan.get("account_id") or ""
        try:
            baru["refund_account_id"] = (await _cl.periksa_rekening(
                ret.get("entity_id", ""), rekening, _cl.cash_type_for(baru["refund_account_code"])))["account_id"]
        except _cl.CashRejected as exc:
            raise HTTPException(status_code=409, detail={
                "code": "PILIH_REKENING_REFUND", "amount": baru["cash_total"],
                "cash_type": _cl.cash_type_for(baru["refund_account_code"]),
                "message": f"Sisa tagihan {ret.get('order_number') or 'pesanan asal'} sudah berubah, jadi "
                           f"{rupiah(baru['cash_total'])} dari retur ini dikembalikan tunai. Pilih rekening kas/bank yang "
                           f"mengeluarkan uangnya, lalu tekan Lengkapi lagi. ({exc.detail})"}) from exc
    if baru["cash_total"] > float(plan.get("cash_total") or 0) + 0.005:   # tunai yang baru muncul belum pernah ditanya
        await _tanya_uang_keluar(ret, actor, baru["cash_total"])
    angka = ("gross_amount", "bill_total", "cash_total", "saldo_total", "ongkir_potong", "refund_account_id")
    if any((baru.get(k) or 0) != (plan.get(k) or 0) for k in angka) or baru["ar_rest"] != plan["ar_rest"]:
        await db.sales_returns.update_one({"id": return_id, "settlements.id": settlement_id}, {
            "$set": {"settlements.$.plan": baru, "updated_at": now_iso()},
            "$push": {"settlements.$.rencana_lama": {**{k: plan.get(k) for k in angka}, "split": plan.get("split") or [],
                                                     "diganti_at": now_iso(), "diganti_by": actor.get("name", "")}}})
    else:
        baru = plan
    if cn and round(float(cn.get("allocation_amount") or 0), 2) != baru["bill_total"]:
        await cns.ubah_potongan_retur(cn["id"], baru["bill_total"], _uang_nota(baru))
    return baru


def _uang_nota(plan: Dict[str, Any]) -> Dict[str, Any]:
    """Field pembagian uang di nota kredit satu penyelesaian (saat terbit dan saat rencananya dinilai ulang)."""
    return {"split": plan["split"], "refund_account_code": plan["refund_account_code"],
            "excess_amount": round(plan["gross_amount"] - plan["bill_total"]
                                   - float(plan.get("ongkir_potong") or 0), 2)}   # RQC-T6 — − potongan ongkir


async def _settlement_credits(ret: Dict[str, Any], plan: Dict[str, Any]) -> List[Any]:
    """Sisi kredit jurnal satu penyelesaian. Kas & Bank 1 — akun kas refund = `cash_ledger.akun_refund` (rekening
    penerima rencana: sub-akun rekening bila PT sudah memakai akun per rekening, selain itu kode pemilih)."""
    from services import cash_ledger as _cl
    kas = (await _cl.akun_refund(ret.get("entity_id", ""), plan.get("refund_account_id", ""),
                                 plan.get("refund_account_code", "")))["account_code"]
    from services import return_qc2_ongkir as _ong   # RQC-T6 — Cr pendapatan penggantian ongkir (potongan rencana qc2)
    return [(gl_service.ACC_PIUTANG, plan["bill_total"] + plan["ar_rest"], "Pengurang piutang"),
            (kas, plan["cash_total"], "Refund tunai"),
            (gl_service.ACC_STORE_CREDIT, plan["saldo_total"], "Saldo pelanggan")] + \
        (_ong.credit_lines(plan) if qflow.is_qc2(ret) else [])


async def post_settlement_gl(ret: Dict[str, Any], cn: Dict[str, Any], *, plan: Optional[Dict[str, Any]] = None,
                             raise_on_fail: bool = False) -> Dict[str, Any]:
    """PK-18 — jurnal satu penyelesaian per roll lewat `post_durable` (hasil di nota kredit). `plan` kosong = dibaca dari
    penyelesaian `cn.settlement_id` di retur (Ulang Posting panel). Jurnal terbit → kas refund & saldo pelanggan yang
    belum bertaut jurnal ditautkan."""
    sid = cn["settlement_id"]
    if plan is None:
        ev = next((e for e in ret.get("settlements") or [] if e.get("id") == sid), None)
        if not ev:
            raise RollSettlementError("Penyelesaian nota kredit ini tidak ditemukan di retur.")
        plan = ev["plan"]
    credits = await _settlement_credits(ret, plan)
    hpp: Dict[str, Any] = {"cogs": plan["cogs_amount"]}
    if qflow.is_qc2(ret):   # RQC-T4 — HPP balik terbagi persediaan / dalam perjalanan (ditetapkan di langkah stok)
        from services.return_qc2_stock import journal_kwargs
        hpp = await journal_kwargs(ret, plan)
    jr = await gl_service.post_durable(
        "credit_notes", cn["id"],
        lambda: gl_service.post_sales_return_settlement(
            ret, sid, net=plan["net_amount"], ppn=plan["ppn_amount"], credits=credits, label=cn["number"], **hpp),
        source_type="sales_return", source_id=f"{ret['id']}:{sid}", raise_on_fail=raise_on_fail)
    if jr["journal_entry_id"]:
        ref_id = f"{ret['id']}:{sid}"
        await db.cash_transactions.update_many(
            {"ref_type": "sales_return", "ref_id": ref_id, "journal_entry_id": {"$in": ["", None]}},
            {"$set": {"journal_entry_id": jr["journal_entry_id"]}})
    return jr


async def issue_settlement_note(ret: Dict[str, Any], settlement_id: str, plan: Dict[str, Any],
                                actor: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """PK-32 — Nota Kredit satu penyelesaian per roll lewat mesin nota (`credit_note_service.issue` lalu `settle`):
    alokasi `plan.bill_total` ke pesanan asal (PK-19), jurnal `post_settlement_gl` (PK-18). Aman diulang: nota yang
    sudah ada (retur, penyelesaian, tidak `void`) dituntaskan, tidak dibuat lagi. Tanpa nilai → None."""
    from services import credit_note_service as cns
    from services import return_service as rs
    return_id = ret["id"]
    cn = await _nota_penyelesaian(return_id, settlement_id)
    if not cn and plan["gross_amount"] > 0:
        seq = next((e.get("seq") for e in ret.get("settlements") or [] if e.get("id") == settlement_id), 0)
        order = await db.sales_orders.find_one({"id": ret["order_id"]}, {"_id": 0}) or {"id": ret["order_id"]}
        cn = await cns.issue(
            kind="credit_note", source="sales_return_roll", order=order,
            number=await rs.next_credit_note_number(ret.get("entity_id") or None),
            net=plan["net_amount"], ppn=plan["ppn_amount"], lines=plan["lines"], actor=actor,
            cogs=plan["cogs_amount"],
            refs={"return_id": return_id, "return_number": ret.get("number", ""),
                  "return_type": ret.get("return_type", "retur"), "settlement_id": settlement_id, "settlement_seq": seq},
            extra={"ppn_rate": plan["ppn_rate"], "cogs_source": plan.get("cogs_source", ""),   # PK-27
                   "settlement": "per_roll", "bill_scope": "source_order", "ar_applied": 0, "outcome": "per_roll",
                   "allocation_amount": plan["bill_total"], **_uang_nota(plan)})
        try:
            from services import doc_refs_service as _refs
            await _refs.safe_link(("credit_note", cn["id"]), ("sales_order", ret["order_id"]), "corrects",
                                  note="Nota kredit atas retur pesanan ini")
            await _refs.safe_link(("credit_note", cn["id"]), ("sales_return", return_id), "issued_by",
                                  note="Diterbitkan oleh retur pelanggan (penyelesaian per roll)")
        except Exception:   # noqa: BLE001 — jejak dokumen, bukan syarat sah
            pass
    if not cn:
        return None
    return await cns.settle(cn["id"], actor)


async def _apply(return_id: str, settlement_id: str, actor: Dict[str, Any], *, diteruskan: bool = False) -> Dict[str, Any]:
    from services import return_service as rs
    ret = await db.sales_returns.find_one({"id": return_id}, {"_id": 0})
    ev = next(e for e in ret.get("settlements") or [] if e["id"] == settlement_id)
    plan, seq, now = ev["plan"], ev["seq"], now_iso()
    label = f"{ret.get('number', '')}/P{seq}"
    ref_id = f"{return_id}:{settlement_id}"
    # 1) Roll yang kembali ke stok → karantina (per roll; tercatat agar tidak dua kali).
    done_rolls = set(ev.get("restocked") or [])
    if qflow.is_qc2(ret):   # RQC-T4 — nilai sejak nota kredit: persediaan / dalam perjalanan, disimpan sebelum jurnal
        from services.return_qc2_stock import apply_valuation
        plan = await apply_valuation(ret, settlement_id, plan, actor)
        done_rolls |= {r["roll_id"] for r in plan["rolls"]}
        from services import return_qc2_ongkir as _ong   # RQC-T6 — ongkir rencana ini: terbuka → dipotong (idempoten)
        await _ong.apply_deduction(return_id, settlement_id, plan)
    for r in plan["rolls"]:
        if r["qty_stock"] <= 0 or r["roll_id"] in done_rolls:
            continue
        it = (ret.get("items") or [])[r["item_index"]]
        insp = it.get("inspection") or {}
        item = {**it, "roll_ids": [r["roll_id"]], "roll_qtys": {r["roll_id"]: (it.get("roll_qtys") or {}).get(r["roll_id"], r["actual_qty"])},
                "quantity_returned": r["actual_qty"], "condition": r["condition"],
                "inspection": {**insp, "grade": ((insp.get("roll_results") or {}).get(r["roll_id"]) or {}).get("grade") or insp.get("grade"),
                               "roll_actuals": {r["roll_id"]: r["actual_qty"]}}}
        await rs._restock_returned_items(ret, [item], now, owner_entity_id=ret.get("entity_id", ""),
                                         penyelesaian=settlement_id)
        await db.sales_returns.update_one({"id": return_id, "settlements.id": settlement_id},
                                          {"$addToSet": {"settlements.$.restocked": r["roll_id"]},
                                           "$unset": {"quarantine_released": ""}})
    # FIX-6 (D5) — roll yang diputus TANPA kembali ke stok (cutloss/diskon/tolak) tetapi sudah masuk karantina retur saat
    # dipindai: karantina dibalik (milik pelanggan; dikirim balik / dipecah cutloss lewat jalurnya). Idempoten.
    from services import return_intake_service as _intake
    await _intake.reverse(ret, [r["roll_id"] for r in plan["rolls"] if r["qty_stock"] <= 0], actor.get("name", ""),
                          f"Penyelesaian {label}: roll tidak kembali ke stok")
    # R0 (integrasi 15 Nov) — nota kredit TIDAK dibuat langsung di sini (pintu kedua): satu mesin nota PK-32.
    # 2–4) Nota Kredit (satu per penyelesaian) lewat mesin nota: potong sisa tagihan SO asal + jurnal (PK-18: jurnal
    #      gagal → `gl_status: failed`, penyelesaian TETAP dilanjutkan; refund & saldo memakai id jurnal bila ada).
    #      Tagihan berubah di sela rencana dan potongannya (G6-C) → dibagi ulang lalu nota yang sama dituntaskan.
    from services.credit_note_service import SisaTagihanBerubah
    for sisa_coba in (2, 1, 0):
        try:
            cn = await issue_settlement_note(ret, settlement_id, plan, actor)
            break
        except SisaTagihanBerubah:
            if not sisa_coba:
                raise
            plan = await _nilai_ulang(return_id, settlement_id, actor)
            if qflow.is_qc2(ret):
                await _ong.apply_deduction(return_id, settlement_id, plan)
    if cn:
        je = {"id": cn.get("journal_entry_id")} if cn.get("journal_entry_id") else None
        # 5) Refund kas.
        if plan["cash_total"] > 0:
            from services import cash_ledger
            ak = await cash_ledger.akun_refund(ret.get("entity_id", ""), plan.get("refund_account_id", ""),
                                               plan.get("refund_account_code", ""))   # Kas & Bank 1 (R2)
            await cash_ledger.record_return_cash(
                direction="out", amount=plan["cash_total"], account_code=ak["account_code"], cash_type=ak["cash_type"],
                category="Refund Retur Jual", description=f"Refund tunai retur {label} → {ret.get('customer_name', '')}",
                entity_id=ret.get("entity_id", ""), ref_type="sales_return", ref_id=ref_id,
                journal_entry_id=(je or {}).get("id", ""), created_by=actor.get("name", ""),
                account_id=plan.get("refund_account_id", ""))
        # 6) Saldo pelanggan.
        if plan["saldo_total"] > 0:
            from services import store_credit_service as _sc
            await _sc.issue(customer_id=ret.get("customer_id"), entity_id=ret.get("entity_id", ""),
                            amount=plan["saldo_total"], ref_type="sales_return", ref_id=ref_id, ref_number=cn["number"],
                            actor=actor.get("name", ""), je_id=(je or {}).get("id", ""),
                            customer_name=ret.get("customer_name", ""))
    # 7) Tandai roll, status retur, tukar barang, diskon terpakai.
    ret = await db.sales_returns.find_one({"id": return_id}, {"_id": 0})
    outcomes = dict(ret.get("roll_outcomes") or {})
    # RQC-FIX I2 — retur qc2: roll Diskon yang dipegang KN kembali lewat pindai `returned` (Meja Gudang "kembalikan",
    # `return_qc2_flow.return_pending_rolls`); tanpa penanda SJ kirim balik (jalur lama menulis `roll_locations` di luar
    # penulis tunggalnya dan menerbitkan dokumen kirim kedua).
    sj_balik = not qflow.is_qc2(ret)
    for r in plan["rolls"]:
        outcomes[r["roll_id"]] = {"settlement_id": settlement_id, "seq": seq, "outcome": r["outcome"],
                                  "outcome_label": r["outcome_label"], "credit_amount": r["credit_amount"],
                                  "qty_stock": r["qty_stock"], "qty_cut": r["qty_cut"], "qty_back": r["qty_back"],
                                  "back_pending": sj_balik and r["qty_back"] > 0 and r["outcome"] in ("discount", "reject")}
    final, outcome = _final_status(ret, outcomes)
    cns = [c async for c in db.credit_notes.find({"return_id": return_id, "status": {"$ne": "void"}}, {"_id": 0, "id": 1, "number": 1, "gross_amount": 1})]
    upd: Dict[str, Any] = {
        "roll_outcomes": outcomes, "settlements.$[ev].status": "done", "settlements.$[ev].done_at": now,
        "settlements.$[ev].credit_note_id": (cn or {}).get("id", ""), "settlements.$[ev].credit_note_number": (cn or {}).get("number", ""),
        "credit_note_ids": [c["id"] for c in cns], "credit_note_number": ", ".join(c["number"] for c in cns),
        "credit_note_amount": round(sum(float(c.get("gross_amount") or 0) for c in cns), 2),
        "credit_note_id": (cn or {}).get("id") or ret.get("credit_note_id", ""), "updated_at": now}
    if any(r["outcome"] == "exchange" for r in plan["rolls"]):
        # Pengganti tetap berhak walau nilai tukar habis memotong tagihan SO asal yang belum lunas (saldo 0 → ditagih penuh).
        upd["exchange_pending"] = True
        upd["exchange_credit_open"] = round(float(ret.get("exchange_credit_open") or 0) + plan["exchange_credit"], 2)
    used = {r["product_id"] for r in plan["rolls"] if r["outcome"] == "discount"}
    comp = ret.get("compensation") or {}
    if used and comp.get("lines"):
        upd["compensation.lines"] = [{**x, "used_by": settlement_id} if x.get("kind") == "discount" and x.get("product_id") in used
                                     and not x.get("used_by") else x for x in comp["lines"]]
    _push: Dict[str, Any] = {}
    if final:
        if ret.get("status") == "approved" and not qflow.is_qc2(ret):   # RQC-T4 — SPK qc2 dipakai Rancamalang
            upd["settlements.$[ev].tanpa_qc"] = True
        from services import sales_return_transition as _srt
        _push = {"status_history": _srt.history_entry(final, actor.get("name", ""), "", "roll_settle")}
        upd.update({"status": final, "outcome": outcome, "settled_by": actor.get("name", ""), "settled_at": now,
                    "settlement": {"outcome": outcome, "mode": "per_roll", "settled_at": now, "settled_by": actor.get("name", ""),
                                   "events": seq, "gross_amount": upd["credit_note_amount"]}})
        if final == st.REJECTED:
            upd.update({"rejected_by": actor.get("name", ""), "rejected_at": now,
                        "reject_reason": "Semua roll ditolak saat penyelesaian"})
    if diteruskan:
        await _intake.saldo_ulang(return_id)
    # Kuncinya belum dilepas di sini: `_penutup` yang melepasnya sesudah pekerjaan ikutannya selesai.
    from services.atomic_claim import milik
    await pintu_status.tulis("sales_returns", {"id": return_id, **milik(ret)}, {"$set": upd, **({"$push": _push} if _push else {})},
                             **({"hanya_dari": ret.get("status")} if final else {}),
                             array_filters=[{"ev.id": settlement_id}])
    await _penutup(return_id, settlement_id, actor)
    return await db.sales_returns.find_one({"id": return_id}, {"_id": 0})


async def reverse_all(ret: Dict[str, Any], actor: str, reason: str) -> Dict[str, Any]:
    """Koreksi penyelesaian per roll: balik SEMUA penyelesaian (jurnal, kas, saldo, tagihan SO, Nota Kredit, roll stok).
    Retur yang sudah selesai → batal (seperti jalur lama); yang baru sebagian → kembali bisa diputus."""
    from services import atomic_claim as saga
    from services import kas_void_klaim as kvk
    from services import return_identity_service as _rid
    from services import store_credit_service as _sc
    from services.return_intake_service import pesan_bukan_karantina
    from services.roll_service import rebuild_balance
    rid = ret["id"]
    qc2 = qflow.is_qc2(ret)   # RQC-T5 — P14: diblokir sesudah nasib QC; status kembali `approved`; transit ikut dibalik
    if qc2:
        from services import return_qc2_transit as _rq2t
        await _rq2t.assert_reversible(ret)
    if any(e.get("status") == "posting" for e in ret.get("settlements") or []):
        raise RollSettlementError("Ada penyelesaian yang belum tuntas — tekan 'Lengkapi' dulu.")
    if ret.get("quarantine_released"):
        raise RollSettlementError("Roll retur sudah dilepas dari karantina — koreksi otomatis tidak aman.")
    rolls = await db.inventory_rolls.find({"return_id": rid, "origin_type": "return"}, {"_id": 0}).to_list(500)
    for r in rolls:
        lbl = r.get("roll_no") or r.get("id")
        if pesan_bukan_karantina(r):
            raise RollSettlementError(pesan_bukan_karantina(r))
        if r.get("committed_to") or r.get("reserved_ref") or r.get("earmarked_for"):
            raise RollSettlementError(f"Roll {lbl} sudah dipesan/dikomit ke transaksi lain.")
    events = [e for e in ret.get("settlements") or [] if e.get("status") == "done"]
    ref_ids = [f"{rid}:{e['id']}" for e in events]
    terpakai = _sc.pesan_terpakai(await _sc.issued_from_return(*ref_ids))   # P2-C — jumlah semua penyelesaian, bukan satu per satu
    if terpakai:
        raise RollSettlementError(terpakai)
    kunci = (await klaim_uang(rid, BALIK, niat={"reason": reason, "settlement_ids": [e["id"] for e in events]}, actor=actor,
                              penerus_dari=(BALIK, *LENGKAPI_DARI), precondition={"reversed": {"$ne": True}}))[saga.LOCK]
    now = now_iso()
    rev_jes: List[Dict[str, Any]] = []
    async with kas_retur_ditahan(rid, ref_ids, kunci["token"]) as kas:   # P1-F
        for ref_id in ref_ids:
            rev_jes += await gl_service.reverse_document("sales_return", ref_id, reason=reason or "Koreksi penyelesaian retur", actor_name=actor)
    for kas_id in kas:
        await kvk.void_dokumen(kas_id, alasan=reason, oleh=actor)
    for ref_id in ref_ids:
        await _sc.void_issue_entry(return_id=ref_id, reason=reason, actor=actor)
    async for cn in db.credit_notes.find({"return_id": rid, "settlement_id": {"$exists": True}, "status": {"$ne": "void"}}, {"_id": 0}):
        if float(cn.get("ar_applied") or 0) > 0:
            from services import ar_allocation_service as _aas   # PK-19 — dibalik, bukan ditarik diam-diam
            await _aas.reverse(source_id=cn["id"], date=now, actor=actor,
                               reason=f"nota kredit {cn.get('number', '')} dibatalkan · {reason}",
                               order_id=ret["order_id"])
        await pintu_status.tulis("credit_notes", {"id": cn["id"], "status": {"$ne": "void"}}, {"$set": {
                                                                          "status": "void", "reversed": True, "reversed_at": now,
                                                                          "reversal_reason": reason, "updated_at": now}})
    await gl_service.seimbangkan_uang_muka(ret["order_id"])   # G6-C — piutang yang terbuka lagi ditutup uang muka yang ada
    from services import faktur_koreksi
    await faktur_koreksi.segarkan_aman(ret["order_id"])   # P2-C — dokumen pajak nota yang batal ikut dibuang
    if qc2:   # RQC-T5 — nilai dalam perjalanan: open/landed/lost → reversed (+ jurnalnya dibalik); tak melempar karena
        try:  # balapan/jurnal gagal. Galat tak terduga → kunci dilepas: langkah uang di atas idempoten, ulang meneruskan.
            for e in events:
                await _rq2t.reverse_settlement_stock(ret, e["id"], actor, reason)
            from services import return_qc2_ongkir as _ong   # RQC-T6 — potongan ongkir penyelesaian ini → terbuka
            await _ong.undo_deductions(rid, [e["id"] for e in events])
        except Exception:
            await saga.release("sales_returns", rid, kunci["token"])
            raise
    combos = set()
    fully = ret.get("status") in st.SETTLED_STATES
    from services import return_intake_service as _intake
    for r in rolls:
        if (qc2 or not fully) and _intake.state_of(r) == "valued":   # RQC-T5 — qc2: barang tetap di gudang KN
            # FIX-6 (D5) — retur tetap terbuka & barangnya MASIH di gudang (dipindai diterima): roll kembali karantina
            # retur bernilai nol (jurnal Nota Kredit di atas sudah dibalik), bukan dihapus/kembali "di pelanggan".
            if await _intake.unvalue(r, actor, reason or "Koreksi penyelesaian retur"):
                combos.add((r.get("product_id"), r.get("warehouse_id"), r.get("owner_entity_id", "")))
            continue
        if _intake.state_of(r) == "received":
            continue   # belum pernah dinilai — tetap karantina retur (retur tetap terbuka / dibalik saat ditolak)
        await _intake.catat_mutasi({   # mutasi dulu, baru rollnya: roll yang sudah hilang tidak bisa dicatat belakangan
            "product_id": r.get("product_id"), "warehouse_id": r.get("warehouse_id"),
            "owner_entity_id": r.get("owner_entity_id"), "type": "return_reversal_out", "movement_type": "return_reversal_out",
            "direction": "out", "quantity": round(float(r.get("length_remaining", r.get("length", 0)) or 0), 2),
            "unit": r.get("unit") or "", "roll_id": r["id"], "qty_rolls": 1, "ref_type": "sales_return", "ref_id": rid,
            "notes": f"Koreksi penyelesaian retur {ret.get('number', rid)} — roll {r.get('roll_no') or r['id']} dibatalkan",
            "source_document": rid, "timestamp": now}, (rid, events[-1]["id"], r["id"], "return_reversal_out"))
        if r.get("returned_identity"):
            await _rid.restore_identity_roll(r, now)
        else:
            await db.inventory_rolls.delete_one({"id": r["id"]})
        if r.get("product_id") and r.get("warehouse_id"):
            combos.add((r["product_id"], r["warehouse_id"], r.get("owner_entity_id", "")))
    for (pid, wid, eid) in combos:
        await rebuild_balance(pid, wid, eid)
    if kunci.get("sejak"):   # meneruskan pembalikan yang servernya mati di tengah
        await _intake.saldo_ulang(rid)
    comp = ret.get("compensation") or {}
    upd: Dict[str, Any] = {"roll_outcomes": {}, "exchange_pending": False, "exchange_credit_open": 0.0,
                           "credit_note_ids": [], "credit_note_number": "", "credit_note_amount": 0.0, "credit_note_id": "",
                           "settlements_reversed": (ret.get("settlements_reversed") or [])
                           + [{**e, "reversed_at": now, "reversed_by": actor} for e in events],
                           "settlements": [], "reversal_je_ids": [j.get("id") for j in rev_jes], "updated_at": now}
    if comp.get("lines"):
        upd["compensation.lines"] = [{k: v for k, v in x.items() if k != "used_by"} for x in comp["lines"]]
    _fin: Dict[str, Any] = {"$set": upd}
    if fully and qc2:   # RQC-T5 — P14: uang dibatalkan, retur tetap disetujui (Finance mengulang), `TRANSITIONS_QC2`
        from services import sales_return_transition as _srt
        st.assert_transition(ret["status"], st.APPROVED, st.FLOW_QC2)
        upd.update({"status": st.APPROVED, "outcome": ""})
        _fin["$unset"] = {"settlement": "", "settled_by": "", "settled_at": ""}
        _fin["$push"] = {"status_history": _srt.history_entry(st.APPROVED, actor, reason, "roll_reverse")}
    elif fully:
        st.assert_transition(ret["status"], st.CANCELLED)
        upd.update({"status": st.CANCELLED, "reversed": True, "reversed_by": actor, "reversed_at": now, "reversal_reason": reason})
        from services import sales_return_transition as _srt
        _fin["$push"] = {"status_history": _srt.history_entry(st.CANCELLED, actor, reason, "roll_reverse")}
    with penjaga_isian.boleh("uang retur dibalik: putusan, nota, dan nilainya memang dikosongkan"):   # yang membalik belum tentu melihat nilainya
        await pintu_status.tulis("sales_returns", {"id": rid, f"{saga.LOCK}.token": kunci["token"]}, _fin,
                                 **({"hanya_dari": ret["status"]} if fully else {}))
    await penutup_balik(rid, kunci["token"])
    out = await db.sales_returns.find_one({"id": rid}, {"_id": 0})
    out["_reversal_summary"] = {"reversal_jes": len(rev_jes), "rolls_removed": len(rolls), "outcome": ret.get("outcome", ""),
                                "settlements": len(events)}
    return out


async def penutup_balik(return_id: str, token: str) -> None:
    """Sesudah uangnya dibalik: tahap barang dihitung ulang, lalu kuncinya dilepas (terakhir). Aman diulang."""
    from services import atomic_claim as saga
    try:   # RQC-T5 — keputusan "Diskon" terhapus → roll yang ditunggu berubah (penulis tunggal, INV-RQC-01)
        if qflow.is_qc2(await db.sales_returns.find_one({"id": return_id}, {"_id": 0, "flow": 1}) or {}):
            await qflow.refresh_goods_stage(return_id)
    finally:
        await saga.release("sales_returns", return_id, token)


async def back_shipment(ret: Dict[str, Any], roll_ids: List[str], actor: Dict[str, Any]) -> Dict[str, Any]:
    """Surat jalan pengembalian roll ke pelanggan untuk outcome Diskon / Tolak klaim yang barangnya sempat diterima
    gudang. Roll tidak pernah kembali ke persediaan (milik pelanggan) → tanpa jurnal."""
    from services import atomic_claim as _saga
    from services import niat as _niat
    outcomes = ret.get("roll_outcomes") or {}
    pend = [r for r in roll_ids if (outcomes.get(r) or {}).get("back_pending")]
    if not pend:
        raise RollSettlementError("Tidak ada roll Diskon/Tolak yang menunggu dikirim balik.")
    # PK-33 (INV-ATOMIC-01) — klaim retur berprasyarat roll-roll ini MASIH menunggu dikirim balik, sesudah validasi dan
    # sebelum nomor surat jalan diambil: dua "Kirim balik" bersamaan (dokumen dibaca keduanya sebelum ada tulisan) tidak
    # lagi menerbitkan dua surat jalan untuk roll yang sama — yang kalah 409. Tulisan akhir `finish_set` mencabut kunci.
    # G7-T2 — surat jalannya ber-id tetap di kunci itu: mati di tengah diteruskan dengan surat yang sama.
    kunci = await _saga.claim(
        "sales_returns", ret["id"], "return_back_shipment", precondition={f"roll_outcomes.{r}.back_pending": True for r in pend},
        actor=actor.get("name", ""), niat={"roll": pend, "sj": new_id("shp"), "waktu": now_iso(),
                                           "pelaku": {k: actor.get(k) for k in ("id", "name", "role")}})
    return await _niat.jalankan("sales_returns", kunci, _kirim_balik)


async def lanjutkan_kirim_balik(doc: Dict[str, Any], _aktor: Dict[str, Any]) -> Dict[str, Any]:
    from services import niat as _niat
    return await _niat.teruskan("sales_returns", doc, "return_back_shipment", _kirim_balik)


async def _kirim_balik(ret: Dict[str, Any], n: Dict[str, Any]) -> Dict[str, Any]:
    """Langkah kirim balik di bawah kunci returnya; tiap langkah aman diulang."""
    from services import atomic_claim as _saga
    from services.alamat_cetak import potret_kiriman
    from services.shipment_service import _next_shipment_no, catat_kirim_balik
    outcomes, entity, actor, pend = ret.get("roll_outcomes") or {}, ret.get("entity_id", ""), n["pelaku"], n["roll"]
    if not (ret[_saga.LOCK].get("langkah") or {}).get("nomor"):
        await _saga.catat("sales_returns", ret, nomor=await _next_shipment_no(entity))
    no = ret[_saga.LOCK]["langkah"]["nomor"]
    docs = {r["id"]: r async for r in db.inventory_rolls.find({"id": {"$in": pend}}, {"_id": 0, "id": 1, "roll_no": 1, "unit": 1})}
    rolls = [{"roll_id": r, "roll_no": (docs.get(r) or {}).get("roll_no", ""), "qty": outcomes[r]["qty_back"],
              "unit": (docs.get(r) or {}).get("unit", "")} for r in pend]
    doc = {"id": n["sj"], "shipment_no": no, "kind": "return_back", "entity_id": entity, "order_id": "",
           "ref_order_id": ret.get("order_id", ""), "ref_order_number": ret.get("order_number", ""), "return_id": ret["id"],
           "return_number": ret.get("number", ""), "customer_id": ret.get("customer_id", ""),
           "customer_name": ret.get("customer_name", ""), "rolls": rolls, "quantity": round(sum(x["qty"] for x in rolls), 2),
           "ship_to": await potret_kiriman(ret.get("order_id", ""), ret.get("customer_id", "")),
           "status": "dispatched", "created_by": actor.get("name", ""), "created_at": n["waktu"], "logistics_id": ""}
    await db.shipments.update_one({"id": doc["id"]}, {"$setOnInsert": doc}, upsert=True)
    await catat_dibuat("shipments", doc, actor)
    await catat_kirim_balik(doc, "roll")
    upd = {f"roll_outcomes.{r}.back_pending": False for r in pend}
    upd.update({f"roll_outcomes.{r}.back_shipment_no": no for r in pend})
    upd.update({f"roll_locations.{r}.stage": "returned_to_customer" for r in pend})
    upd["updated_at"] = now_iso()
    await db.sales_returns.update_one({"id": ret["id"]}, _saga.finish_set(upd))
    return doc
