"""PP-41 — tiap uang yang bisa dibatalkan, dicatat lewat pintunya. Dipakai uji database tiruan (`test_GB_PP41_*`) dan `scripts/uji_mati/batal_uang.py`.

Satu skenario = generator: `yield ("sisip", koleksi, dokumen)`, `yield ("atur", kunci, nilai)` (None = dilepas), `r = yield ("post", rute, isi, PT)`, `yield ("potret",)` tepat sebelum uangnya
dicatat, lalu `return (id dokumen, butir)`. Penjalannya boleh serempak atau tidak; skenarionya sama."""
import uuid
from typing import Any, Dict

KSC, KANDA, JT = "ent_ksc", "ent_kanda", 1_000_000
REK, REK_B = "rek_pp41_ksc", "rek_pp41_kanda"
ORANG = {"created_by": "Orang Lain", "created_by_id": "usr_pp41_lain"}


def uid(awalan: str) -> str:
    return f"{awalan}_pp41_{uuid.uuid4().hex[:8]}"


def kini() -> str:
    from datetime import datetime, timezone
    return datetime.now(timezone.utc).isoformat()


def hari() -> str:
    from datetime import datetime, timedelta, timezone
    return (datetime.now(timezone.utc) + timedelta(hours=7)).date().isoformat()


def rekening() -> list:
    return [{"id": i, "name": n, "entity_id": e, "account_type": "bank", "cash_type": "kas_besar", "bank_name": "BCA", "account_number": no, "is_active": True, "status": "active",
             "opening_balance": 0, "purposes": ["operasional", "gaji", "penerimaan_pelanggan", "bayar_pemasok"], "payment_method_codes": ["transfer"], "created_at": kini()}
            for i, n, e, no in ((REK, "BCA Uji PP-41 KSC", KSC, "410001"), (REK_B, "BCA Uji PP-41 Kanda", KANDA, "410002"))]


# ── hutang ──────────────────────────────────────────────────────────────────────────────────────────────────────────
def bayar_biaya_masuk(nilai=3 * JT):
    v = uid("lcv")
    yield "sisip", "landed_cost_vouchers", {"id": v, "voucher_number": v.upper(), "entity_id": KSC, "status": "applied", "provider_name": "Ekspedisi PP-41", "total_cost": nilai, "allocated_total": nilai,
                                            "grand_total": nilai, "amount_paid": 0, "payment_status": "unpaid", "payments": [], "gl_status": "posted", "approved_by": "Orang Lain", "created_at": kini()}
    yield ("potret",)
    r = yield "post", f"/api/landed-costs/{v}/pay", {"amount": nilai, "account_id": REK, "paid_at": hari()}, KSC
    return v, r["payments"][-1]["id"]


def biaya_masuk(nilai=1 * JT):
    po, p = uid("po"), uid("prd")
    yield "sisip", "purchase_orders", {"id": po, "po_number": f"PO/{po[-8:]}", "entity_id": KSC, "status": "received", "supplier_name": "Pemasok PP-41", "items": [], "created_at": kini()}
    for status, sisa in (("available", 100.0), ("available", 60.0), ("subcon", 100.0), ("delivered", 0.0)):
        rid = uid("rol")
        yield "sisip", "inventory_rolls", {"id": rid, "roll_no": f"R-{rid[-8:]}", "product_id": p, "warehouse_id": "wh_pp41", "owner_entity_id": KSC, "entity_id": KSC, "unit": "meter", "status": status,
                                           "length_initial": 100.0, "length_remaining": sisa, "unit_cost": 10_000.0, "base_unit_cost": 10_000.0, "landed_cost_total": 0.0, "landed_cost_refs": [],
                                           "grade": "A", "acquired": {"via": "po", "ref_type": "purchase_order", "ref_id": po}, "created_at": kini()}
    r = yield "post", "/api/landed-costs", {"po_ids": [po], "provider_name": f"Ekspedisi {po[-6:]}", "basis": "value", "entity_id": KSC, "submit_now": True, "created_by": "",
                                            "cost_lines": [{"category": "freight", "description": "Ongkos angkut", "amount": nilai}]}, KSC
    yield ("potret",)
    yield "post", f"/api/landed-costs/{r['id']}/approve", {}, KSC
    return r["id"], ""


def _uang_muka(nilai):
    s = uid("sup")
    yield "sisip", "suppliers", {"id": s, "code": s.upper(), "name": "Pemasok " + s[-6:], "entity_id": KSC, "status": "active", "is_active": True, "created_at": kini()}
    r = yield "post", "/api/supplier-prepayments", {"pihak_id": s, "amount": nilai, "alasan": "uji pembatalan uang muka"}, KSC
    yield "post", f"/api/supplier-prepayments/{r['id']}/submit", {}, KSC
    yield "post", f"/api/supplier-prepayments/{r['id']}/approve", {}, KSC
    return r["id"], s


def bayar_uang_muka(nilai=2 * JT):
    u, _s = yield from _uang_muka(nilai)
    yield ("potret",)
    yield "post", f"/api/supplier-prepayments/{u}/pay", {"account_id": REK, "txn_date": hari()}, KSC
    return u, ""


def kembali_uang_muka(nilai=2 * JT):
    u, _s = yield from _uang_muka(nilai)
    yield "post", f"/api/supplier-prepayments/{u}/pay", {"account_id": REK, "txn_date": hari()}, KSC
    yield ("potret",)
    r = yield "post", f"/api/supplier-prepayments/{u}/return", {"amount": nilai // 4, "account_id": REK, "txn_date": hari(), "catatan": "kembali sebagian", "alasan": "kembali sebagian"}, KSC
    return u, r["pemakaian"]["id"]


# ── karyawan ────────────────────────────────────────────────────────────────────────────────────────────────────────
def bayar_reimbursement(nilai=750_000):
    c = uid("rmb")
    yield "sisip", "reimbursement_claims", {"id": c, "number": c.upper(), "entity_id": KSC, "status": "disetujui", "cara_bayar": "finance", "gl_status": "posted", "karyawan": {"id": "emp_pp41", "nama": "Karyawan PP-41"},
                                            "employee_id": "emp_pp41", "total": nilai, "hutang": {"amount": nilai, "status": "open"}, "jejak": [], "created_at": kini(), **ORANG}
    yield ("potret",)
    yield "post", f"/api/kas-kecil/reimbursement/{c}/bayar", {"account_id": REK, "tanggal": hari()}, KSC
    return c, ""


def terima_setoran(nilai=1 * JT):
    h, d = uid("chd"), uid("cdp")
    dasar = {"entity_id": KSC, "holder_user_id": "usr_pp41_sales", "holder_name": "Sales PP-41", "created_at": kini()}
    yield "sisip", "cash_holdings", {**dasar, "id": h, "number": h.upper(), "receipt_id": "", "amount": nilai, "deposited_amount": 0.0, "deposit_ids": [], "status": "dipegang"}
    yield "sisip", "cash_deposits", {**dasar, "id": d, "number": d.upper(), "amount": nilai, "status": "diajukan", "allocations": [{"holding_id": h, "amount": nilai}]}
    yield ("potret",)
    yield "post", f"/api/cash-deposits/{d}/receive", {"account_id": REK}, KSC
    return d, ""


def _pd(nilai=1 * JT):
    c, o = uid("ca"), uid("usr")
    yield "sisip", "cash_advances", {"id": c, "number": f"PD-{c[-8:]}", "entity_id": KSC, "status": "approved", "kegiatan": "uji PP-41", "divisi": "Umum", "lines": [], "total_amount": float(nilai),
                                     "approvals": [], "payment_method": "cash", "created_by": "Staf PP-41", "created_by_id": o, "created_at": kini()}
    return c


def _cair(c):
    return "post", f"/api/cash-advances/{c}/disburse", {"cash_type": "kas_besar", "account_id": REK, "note": "uji"}, KSC


def cair_pd():
    c = yield from _pd()
    yield ("potret",)
    yield _cair(c)
    return c, ""


def pd_kembali_utuh():
    c = yield from _pd()
    yield _cair(c)
    yield ("potret",)
    yield "post", f"/api/cash-advances/{c}/kembali-utuh", {"cash_type": "kas_besar", "account_id": REK}, KSC
    return c, ""


def _lpj(nilai):
    c = yield from _pd()
    yield _cair(c)
    r = yield "post", "/api/cash-advance-settlements", {"cash_advance_id": c, "periode": hari()[:7], "expense_lines": [
        {"date": hari(), "description": "bensin", "category": "operasional", "amount": nilai}]}, KSC
    yield "post", f"/api/cash-advance-settlements/{r['id']}/submit", {}, KSC
    return r["id"]


def lpj(nilai=1 * JT):
    s = yield from _lpj(nilai)
    yield ("potret",)
    yield "post", f"/api/cash-advance-settlements/{s}/approve", {}, KSC
    return s, ""


def bayar_lebih_lpj():
    s = yield from _lpj(1_300_000)
    yield "post", f"/api/cash-advance-settlements/{s}/approve", {}, KSC
    yield ("potret",)
    yield "post", f"/api/cash-advance-settlements/{s}/pay-reimburse", {"cash_type": "kas_besar", "account_id": REK}, KSC
    return s, ""


def terima_sisa_lpj():
    s = yield from _lpj(600_000)
    yield "post", f"/api/cash-advance-settlements/{s}/approve", {}, KSC
    yield ("potret",)
    yield "post", f"/api/cash-advance-settlements/{s}/return-remainder", {"cash_type": "kas_besar", "account_id": REK}, KSC
    return s, ""


def bayar_gaji(nilai=5 * JT):
    r = uid("prun")
    yield "sisip", "hr_payroll_runs", {"id": r, "number": f"PAY-{r[-8:]}", "entity_id": KSC, "period": hari()[:7], "status": "posted", "run_type": "regular", "commission_mode": "accrue_then_settle", "gl_posted": True,
                                       "journal_date": hari(), "posted_at": kini(), "submitted_by": "Orang Lain", "submitted_by_id": "usr_pp41_lain", "created_at": kini(),
                                       "totals": {"employees": 1, "salary_earnings": nilai, "commission": 0.0, "gross": nilai, "bpjs_emp": 0.0, "bpjs_er": 0.0, "pph21": 0.0, "net": nilai}}
    yield "sisip", "hr_payslips", {"id": r + "_s", "number": "SLIP-" + r[-8:], "run_id": r, "entity_id": KSC, "period": hari()[:7], "status": "posted", "employee_id": "emp_pp41", "employee_name": "Karyawan PP-41",
                                   "salary_earnings": nilai, "commission": 0, "gross": nilai, "tax_gross": nilai, "bpjs_emp_total": 0, "bpjs_er_total": 0, "pph21": 0, "net": nilai,
                                   "bank": {"bank_name": "BCA", "acc_no": "4100", "acc_name": "Karyawan PP-41"}}
    yield ("potret",)
    yield "post", f"/api/hr/payroll/runs/{r}/pay", {"account_id": REK, "paid_date": hari()}, KSC
    return r, ""


def pelunasan_kurang_kas(nilai=200_000):
    c = uid("opk")
    yield "sisip", "cash_counts", {"id": c, "number": c.upper(), "entity_id": KSC, "account_id": REK, "account_name": "BCA Uji", "cash_type": "kas_besar", "status": "disetujui", "perlakuan": "piutang_karyawan",
                                   "karyawan_id": "emp_pp41", "karyawan_nama": "Karyawan PP-41", "selisih": -nilai, "selisih_nominal": nilai, "tanggal": hari(), "dihitung_pada": kini(), "jejak": [], "created_at": kini()}
    yield ("potret",)
    r = yield "post", f"/api/cash-counts/{c}/pelunasan", {"amount": nilai // 2, "account_id": REK}, KSC
    return c, r["pelunasan"][-1]["id"]


# ── pelanggan, aset ─────────────────────────────────────────────────────────────────────────────────────────────────
def bayar_denda(nilai=100_000):
    p = uid("pnl")
    yield "sisip", "penalties", {"id": p, "number": p.upper(), "entity_id": KSC, "doc_type": "sales_order", "doc_id": uid("so"), "doc_number": "SO-PP41", "plan_id": "", "line_seq": 0, "due_date": "2026-10-01",
                                 "period_key": p, "customer_id": "cus_pp41", "customer_name": "Toko PP-41", "base_amount": 5 * JT, "base": "installment", "amount": float(nilai), "original_amount": float(nilai),
                                 "days_late": 30, "billable_days": 30, "rate_pct_per_month": 2.0, "grace_days": 0, "cap_pct": 0, "status": "draft", "status_label": "Usulan", "paid_amount": 0.0, "je_id": "", "explain": [],
                                 "created_by": "uji", "created_at": kini(), "updated_at": kini(), "refs": []}
    yield "post", f"/api/penalties/{p}/issue", {}, KSC
    yield ("potret",)
    r = yield "post", f"/api/penalties/{p}/pay", {"amount": nilai * 0.6, "account_id": REK}, KSC
    return p, next(x["id"] for x in ((r.get("penalty") or r).get("payments") or []) if x)


def _aset(nilai=12 * JT):
    return "post", "/api/fixed-assets", {"name": "Mesin " + uid("m")[-6:], "category": "Peralatan & Mesin", "acquisition_cost": nilai, "acquisition_date": hari(), "useful_life_months": 48, "salvage_value": 0,
                                         "entity_id": KSC, "funding_source": "kas", "account_id": REK}, KSC


def perolehan_aset():
    yield ("potret",)
    r = yield _aset()
    return r["id"], ""


# ── antar-PT ────────────────────────────────────────────────────────────────────────────────────────────────────────
def _pasangan(nilai, jual=KSC, beli=KANDA):
    p = uid("ic")
    dasar = {"pair_id": p, "seller_entity_id": jual, "buyer_entity_id": beli, "seller_entity_name": jual, "buyer_entity_name": beli, "subtotal": nilai, "tax_amount": 0.0, "grand_total": nilai,
             "settled_amount": 0.0, "returned_amount": 0.0, "status": "draft", "items": [], "timeline": [], "created_at": kini(), "created_by": "Orang Lain"}
    for ujung, peran, ent, lawan in (("s", "seller", jual, "b"), ("b", "buyer", beli, "s")):
        yield "sisip", "interco_transactions", {**dasar, "id": f"{p}_{ujung}", "number": f"{ujung.upper()}/{p[-8:]}", "role": peran, "entity_id": ent, "counterpart_id": f"{p}_{lawan}", "counterpart_number": p}
    yield "post", f"/api/interco/transactions/{p}_s/confirm", {"note": ""}, jual
    return p


def _lunasi(p, cara="transfer"):
    return "post", "/api/interco/settlements", {"payer_entity_id": KANDA, "payee_entity_id": KSC, "transactions": [{"interco_id": f"{p}_s"}], "settle_date": hari(), "method": cara,
                                                "bank_account_id": REK_B if cara == "transfer" else ""}, KANDA


def pelunasan_antar_pt(nilai=20 * JT):
    p = yield from _pasangan(nilai)
    yield ("potret",)
    r = yield _lunasi(p)
    return r["id"], ""


def saling_hapus_antar_pt(nilai=7 * JT):
    """Dua transaksi berlawanan arah saling menghapus: tanpa kas, jurnalnya tetap dibalik di dua buku."""
    p = yield from _pasangan(nilai)
    q = yield from _pasangan(nilai * 2, KANDA, KSC)
    yield ("potret",)
    yield "atur", "interco_payment.allow_netting", True
    r = yield _lunasi(p, "netting")
    yield "atur", "interco_payment.allow_netting", None
    assert r["netted_against"], (r, q)
    return r["id"], ""


def refund_antar_pt(nilai=20 * JT):
    """Lunas, lalu diretur seperempatnya: penjual mengembalikan kelebihannya. Memakai pembatal yang sama dengan pelunasan."""
    p = yield from _pasangan(nilai)
    yield _lunasi(p)
    yield "ubah", "interco_transactions", {"pair_id": p}, {"$set": {"returned_amount": nilai // 4}}
    yield ("potret",)
    r = yield "post", "/api/interco/refunds", {"payer_entity_id": KSC, "payee_entity_id": KANDA, "transactions": [{"interco_id": f"{p}_s"}], "settle_date": hari(), "bank_account_id": REK}, KSC
    return r["id"], ""


def _pinjam(nilai):
    r = yield "post", "/api/interco/loans", {"lender_entity_id": KSC, "borrower_entity_id": KANDA, "principal": nilai, "purpose": "modal kerja uji"}, KSC
    return (r.get("lender") or r)["id"]


def cair_pinjaman(nilai=10 * JT):
    i = yield from _pinjam(nilai)
    yield ("potret",)
    yield "post", f"/api/interco/loans/{i}/disburse", {}, KSC
    return i, ""


def angsur_pinjaman(nilai=10 * JT):
    i = yield from _pinjam(nilai)
    yield "post", f"/api/interco/loans/{i}/disburse", {}, KSC
    yield ("potret",)
    r = yield "post", f"/api/interco/loans/{i}/repay", {"amount": nilai // 4, "note": "angsuran 1"}, KSC
    return i, str(r["lender"]["repayments"][-1]["seq"])


def bayar_tagihan_insentif(nilai=2 * JT):
    c = uid("icc")
    yield "sisip", "interco_charges", {"id": c, "number": c.upper(), "kind": "insentif", "entity_id": KSC, "from_entity_id": KSC, "from_entity_name": "KSC", "to_entity_id": KANDA, "to_entity_name": "Kanda", "amount": nilai,
                                       "outstanding": nilai, "status": "open", "source": {"run_id": c, "run_number": "PAY-X"}, "journals": [], "gl_status": "posted", "settle_status": "none", "settlements": [], "history": [],
                                       "created_by": "Orang Lain", "created_at": kini(), "updated_at": kini()}
    yield "post", f"/api/interco/charges/{c}/settle", {"amount": nilai // 4, "account_id_from": REK_B, "account_id_to": REK, "date": hari()}, KANDA
    yield ("potret",)
    r = yield "post", f"/api/interco/charges/{c}/settle", {"amount": nilai // 2, "account_id_from": REK_B, "account_id_to": REK, "date": hari()}, KANDA
    return c, str((r.get("charge") or r)["settlements"][-1]["seq"])


def bayar_pindah_aset():
    a = yield _aset()
    yield "post", f"/api/fixed-assets/{a['id']}/transfer", {"to_entity_id": KANDA, "reason": "dipakai Kanda"}, KSC
    yield ("potret",)
    yield "post", f"/api/fixed-assets/{a['id']}/transfer/settle", {"note": "uji"}, KANDA
    return a["id"], ""


#: nama jenis di `pembatalan_dokumen.JENIS` → skenarionya. `refund_antar_pt` = pembatal pelunasan juga.
SKENARIO = {f.__name__: f for f in (bayar_biaya_masuk, biaya_masuk, bayar_uang_muka, kembali_uang_muka, bayar_reimbursement, terima_setoran, cair_pd, pd_kembali_utuh, lpj, bayar_lebih_lpj,
                                    terima_sisa_lpj, bayar_gaji, pelunasan_kurang_kas, bayar_denda, perolehan_aset, pelunasan_antar_pt, saling_hapus_antar_pt, refund_antar_pt, cair_pinjaman, angsur_pinjaman,
                                    bayar_tagihan_insentif, bayar_pindah_aset)}
JENIS_DARI = {"refund_antar_pt": "pelunasan_antar_pt", "saling_hapus_antar_pt": "pelunasan_antar_pt"}
#: Dokumen yang selesai sesudah dibatalkan (dibuat baru), bukan terbuka lagi.
SELESAI = {"biaya_masuk", "terima_setoran", "lpj", "perolehan_aset", "pelunasan_antar_pt", "saling_hapus_antar_pt", "refund_antar_pt", "cair_pinjaman"}

#: Angka dokumen yang harus kembali seperti sebelum uangnya dicatat.
ANGKA = {"landed_cost_vouchers": ("status", "amount_paid", "payment_status"), "supplier_prepayments": ("status",), "reimbursement_claims": ("status", "hutang.status", "hutang.amount"),
         "cash_holdings": ("status", "deposited_amount", "deposit_ids"), "cash_advances": ("status", "settling_stl_id", "kembali_utuh.amount"), "cash_advance_settlements": ("status", "hutang_reimburse.status", "sisa_dikembalikan.status"),
         "hr_payroll_runs": ("status", "paid_date"), "hr_payslips": ("status",), "cash_counts": ("status", "piutang_dibayar"), "penalties": ("status", "paid_amount"),
         "interco_transactions": ("status", "settled_amount", "refund_paid", "settlement_ids", "refund_ids"), "interco_loans": ("status", "outstanding", "repaid_amount"),
         "interco_charges": ("status", "outstanding"), "fin_fixed_assets": ("status", "transfer.settled", "transfer.settle_status"), "inventory_rolls": ("unit_cost", "landed_cost_total", "landed_cost_refs"),
         "interco_accounts": ("balance",)}


def ambil(d: Dict[str, Any], jalur: str) -> Any:
    for k in jalur.split("."):
        d = (d or {}).get(k) if isinstance(d, dict) else None
    return d or None if not isinstance(d, (int, float)) else round(float(d), 4) or None
