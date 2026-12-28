"""G7-T3 — alur uang keluar, kas, bank, dan tutup buku yang dulu tidak punya pelanjut bila prosesnya mati di tengah.

Satu daftar skenario untuk dua cara uji: `kill -9` + MongoDB asli (`uang_keluar.py` di folder ini) dan database tiruan
(`backend/tests_mem/test_GB_G7-T3_mati_*.py`). Karena itu penyiapannya berupa pembangkit yang menyerahkan
`(metode, alamat, isi)` dan menerima isi jawabannya, sedangkan pembacaan memakai database serempak (`mdb`).

Tiap skenario: `siap(mdb, w)` → dokumen siap diputus, `aksi(c)` → (alamat, isi[, kunci kirim ulang]), `lihat(mdb, c)` →
keadaan yang harus sama dengan tanpa mati. `w` = data bersama (rekening, pemasok, pelanggan) dari `dunia`."""
import json
import re
import uuid
from datetime import date, timedelta

KSC, LAIN = "ent_ksc", "usr_orang_lain"
ALASAN = "uji titik mati"


def uid(awal):
    return f"{awal}_{uuid.uuid4().hex[:10]}"


def hari(n=0):
    from services.book_date import tanggal_buku
    return (date.fromisoformat(tanggal_buku()) + timedelta(days=n)).isoformat()


def kini():
    from core_utils import now_iso
    return now_iso()


def orang_lain(mdb, koleksi, i):
    """Pembuat dokumen dijadikan orang lain, supaya keputusan dua orang bisa diputus satu akun uji."""
    d = mdb[koleksi].find_one({"id": i}, {"_id": 0})
    for u in mdb.users.find({"email": "admin@kainnusantara.id"}, {"id": 1}):
        d = json.loads(json.dumps(d, default=str).replace(u["id"], LAIN))
    mdb[koleksi].replace_one({"id": i}, d)


def dunia(mdb):
    w = {"PT": KSC}
    for nama, jenis, kas, awal in (("BANK", "bank", "kas_besar", 0), ("BANK2", "bank", "kas_besar", 0), ("KAS", "cash", "kas_besar", 10_000_000),
                                   ("KK", "cash", "kas_kecil", 10_000_000)):
        no = uuid.uuid4().hex[:10]
        w[nama] = (yield ("POST", "/bank-accounts", {"name": f"Uji {nama} {no}", "account_type": jenis, "cash_type": kas, "bank_name": "BCA",
                                                     "account_number": no, "entity_id": KSC, "opening_balance": awal}))["id"]
    w["sup"] = uid("sup")
    mdb.suppliers.insert_one({"id": w["sup"], "code": w["sup"][-8:].upper(), "name": "Pemasok " + w["sup"][-6:], "entity_id": KSC, "status": "active",
                              "is_active": True, "advance_balance": 0, "payment_term_code": "NET30", "created_at": kini()})
    w["cus"] = uid("cus")
    mdb.customers.insert_one({"id": w["cus"], "code": w["cus"][-8:].upper(), "name": "Toko " + w["cus"][-6:], "entity_id": KSC, "status": "active",
                              "created_at": kini()})
    w["prd"] = uid("prd")
    mdb.products.insert_one({"id": w["prd"], "sku": w["prd"][-8:].upper(), "name": "Kain uji", "base_unit": "yard", "status": "active",
                             "created_at": kini()})
    yield ("GET", "/payment-plans/meta", None)   # label alasan bawaan
    yield ("PUT", "/config/values", {"items": [{"key": "tagihan_biaya.aktif", "value": True, "scope_type": "entity", "scope_id": KSC, "reason": ALASAN}]})
    w["vendor"] = (yield ("POST", "/expense-vendors", {"name": "Sewa " + uid("v")}))["id"]
    w["wh"], w["sup2"] = uid("wh"), uid("sup")
    mdb.warehouses.insert_one({"id": w["wh"], "code": w["wh"][-6:].upper(), "name": "Gudang uji", "roles": ["storage"], "sharing_mode": "shared", "entity_ids": [],
                               "active": True, "is_active": True, "zones": [], "created_at": kini()})
    mdb.suppliers.insert_one({**mdb.suppliers.find_one({"id": w["sup"]}, {"_id": 0}), "id": w["sup2"], "code": w["sup2"][-8:].upper(), "name": "Pemasok dua"})
    mdb.hr_employees.insert_one({"id": uid("emp"), "code": uid("E")[-6:], "name": "Karyawan Uji", "entity_id": KSC, "status": "active"})
    return w


# ── yang dibaca ──
def _lalu(menit=5):
    from datetime import datetime, timedelta, timezone
    return (datetime.now(timezone.utc) - timedelta(minutes=menit)).isoformat()


def dipegang(mdb, koleksi, i):
    """Kunci per rekening yang masih berlaku; yang lebih tua dari 5 menit diambil alih pemakai berikutnya."""
    return mdb[koleksi].count_documents({"$or": [{"_id": i}, {"account_id": i}], "mulai": {"$gt": _lalu()}})


def uang(mdb, ids):
    """Kas dan jurnal hidup milik dokumen `ids`: jumlahnya tepat, tiap jurnal seimbang, tiap pembalik satu."""
    kas = list(mdb.cash_transactions.find({"ref_id": {"$in": ids}}))
    semua = ids + [k["id"] for k in kas]
    je = list(mdb.journal_entries.find({"status": {"$ne": "void"}, "$or": [{"source_id": {"$in": semua}}] + [
        {"source_id": {"$regex": "^" + re.escape(i) + ":"}} for i in ids]}))
    for j in je:
        if round(sum((x.get("debit") or 0) - (x.get("credit") or 0) for x in j["lines"]), 2):
            raise AssertionError(f"jurnal {j.get('number')} tidak seimbang")
    return {"kas": sorted((k["direction"], k["amount"], k["status"], str(k.get("gl_status") or ""), bool(k.get("voiding"))) for k in kas),
            "je": sorted((j["source_type"], j["total_debit"], bool(j.get("reversed_by_entry_id")), j.get("reversed_by_entry_id") == "pending") for j in je)}


def kunci(d):
    return "saga_lock" in (d or {})


# ── hutang ──
def _tagihan(mdb, w, nilai=1_000_000, ppn=0):
    i = uid("vb")
    mdb.vendor_bills.insert_one({"id": i, "bill_number": i.upper(), "entity_id": KSC, "status": "posted", "supplier_id": w["sup"], "supplier_name": "Pemasok",
                                 "grand_total": nilai, "ppn_amount": ppn, "dpp_amount": nilai - ppn, "amount_paid": 0, "payments": [], "po_id": "", "items": [],
                                 "bill_type": "", "supplier_invoice_no": i, "bill_date": hari(), "due_date": hari(30), "created_at": kini()})
    return i


def lebih_bayar(mdb, sup, ent=KSC, nominal=200_000):
    """Tagihan pemasok yang nilainya turun sesudah dibayar lunas: `nominal` = kelebihan bayarnya. Dasar kasus "Jadikan uang muka"."""
    i = uid("vb")
    mdb.vendor_bills.insert_one({"id": i, "bill_number": i.upper(), "entity_id": ent, "status": "paid", "supplier_id": sup, "supplier_name": "Pemasok",
                                 "grand_total": 100_000, "ppn_amount": 0, "dpp_amount": 100_000, "amount_paid": 100_000 + nominal, "payments": [], "po_id": "",
                                 "items": [], "bill_type": "", "supplier_invoice_no": i, "bill_date": hari(), "due_date": hari(30), "created_at": kini()})
    return i


def _bayar_isi(w, nominal):
    return {"amount": nominal, "bank_account_id": w["BANK"], "method": "transfer", "paid_at": hari(), "potongan_uang_muka": 0, "alasan_potongan": "uji bayar tunai"}


def _lihat_tagihan(mdb, c):
    ids = c.get("bills") or [c["bill"]]
    b = [mdb.vendor_bills.find_one({"id": i}) for i in ids]
    cb = mdb.contra_bons.find_one({"id": c["cb"]}) if c.get("cb") else None
    return {**uang(mdb, ids + ([c["cb"]] if cb else [])),
            "bill": [(x["status"], x["amount_paid"], kunci(x), sorted((p["amount"], str(p.get("status") or "")) for p in x.get("payments") or []),
                      x.get("gl_status") or "", bool(x.get("pay_intent"))) for x in b],
            "cb": cb and (cb["status"], cb.get("amount_paid"), kunci(cb), sorted((p["amount"], str(p.get("status") or "")) for p in cb.get("payments") or []))}


def siap_bayar(mdb, w):
    return {"bill": _tagihan(mdb, w), "w": w}
    yield


def siap_bayar_batal(mdb, w):
    b = _tagihan(mdb, w)
    yield ("POST", f"/vendor-bills/{b}/pay", _bayar_isi(w, 400_000))
    return {"bill": b, "pay": mdb.vendor_bills.find_one({"id": b})["payments"][0]["id"]}


# ── uang muka yang dipotongkan ke tagihan ──
def _bayar_di_muka(mdb, w, pihak, **isi):
    i = (yield ("POST", "/supplier-prepayments", {"pihak_id": pihak, "amount": 1_000_000, "alasan": ALASAN, **isi}))["id"]
    yield ("POST", f"/supplier-prepayments/{i}/submit", {})
    orang_lain(mdb, "supplier_prepayments", i)
    yield ("POST", f"/supplier-prepayments/{i}/approve", {})
    yield ("POST", f"/supplier-prepayments/{i}/pay", {"account_id": w["BANK"], "txn_date": hari()})
    return i


def siap_potongan_batal(mdb, w):
    s = uid("sup")
    mdb.suppliers.insert_one({**mdb.suppliers.find_one({"id": w["sup"]}, {"_id": 0}), "id": s, "code": s[-8:].upper(), "name": "Pemasok " + s[-6:]})
    yield from _bayar_di_muka(mdb, w, s)
    b = _tagihan(mdb, w, 600_000)
    mdb.vendor_bills.update_one({"id": b}, {"$set": {"supplier_id": s}})
    yield ("POST", f"/vendor-bills/{b}/pay", {**_bayar_isi(w, 0), "potongan_uang_muka": 600_000})
    return {"bill": b, "pay": mdb.vendor_bills.find_one({"id": b})["payments"][0]["id"], "w": w}


def siap_potong_faktur(mdb, w):
    m, b, o = uid("mk"), uid("vbm"), uid("mko")
    mdb.makloons.insert_one({"id": m, "code": m[-8:].upper(), "name": "Mitra " + m[-6:], "entity_id": KSC, "status": "active", "created_at": kini()})
    yield from _bayar_di_muka(mdb, w, m, pihak_jenis="makloon")
    mdb.vendor_bills.insert_one({"id": b, "bill_number": b.upper(), "bill_type": "makloon_service", "entity_id": KSC, "status": "awaiting_invoice",
                                 "ap_mode": "saat_faktur", "supplier_id": m, "supplier_name": "Mitra", "makloon_id": m, "net_amount": 600_000.0,
                                 "grand_total": 600_000.0, "ppn_amount": 0.0, "amount_paid": 0.0, "payments": [], "makloon_order_id": o, "step_seq": 1,
                                 "created_at": kini(), "updated_at": kini()})
    mdb.makloon_orders.insert_one({"id": o, "mko_number": o.upper(), "entity_id": KSC, "status": "partially_received", "timeline": [], "steps": [
        {"seq": 1, "status": "received", "makloon_id": m, "makloon_name": "Mitra", "output_unit": "yard", "service_bill_id": b, "lots": []}], "created_at": kini(),
        "updated_at": kini()})
    return {"bill": b, "mko": o, "w": w}


def lihat_potongan(mdb, c):
    p = list(mdb.uang_muka_pemakaian.find({"dokumen_id": c["bill"]}))
    return {**_lihat_tagihan(mdb, c), "pakai": sorted((x["status"], x["nominal"], x.get("gl_status") or "") for x in p),
            "je_pakai": uang(mdb, [x["id"] for x in p])["je"]}


def _biaya(mdb, w):
    i = (yield ("POST", "/expense-bills", {"vendor_id": w["vendor"], "supplier_invoice_no": uid("INV"), "bill_date": hari(), "tax_mode": "non_ppn",
                                           "lines": [{"description": "Sewa ruang", "expense_account_code": "6-4100", "amount": 700_000}]}))["id"]
    r = yield ("POST", f"/vendor-bills/{i}/submit", {})
    if r["status"] != "posted":
        yield ("POST", f"/expense-bills/{i}/approve", {})
    return i


def siap_biaya_batal(mdb, w):
    return {"bill": (yield from _biaya(mdb, w))}


def siap_kontrabon(mdb, w, lunas=False):
    ids = [(yield from _biaya(mdb, w)), (yield from _biaya(mdb, w))]
    cb = (yield ("POST", "/contra-bons", {"supplier_id": w["vendor"], "entity_id": KSC, "bills": [{"bill_id": i} for i in ids]}))["id"]
    mdb.contra_bons.update_one({"id": cb}, {"$set": {"status": "approved"}})
    c = {"bills": ids, "cb": cb, "w": w}
    if lunas:
        yield ("POST", f"/contra-bons/{cb}/pay", _bayar_isi(w, 1_400_000))
        c["pay"] = mdb.contra_bons.find_one({"id": cb})["payments"][0]["id"]
    return c


def siap_kontrabon_batal(mdb, w):
    return (yield from siap_kontrabon(mdb, w, True))


# ── faktur masukan ──
def siap_faktur(mdb, w):
    return {"bill": _tagihan(mdb, w, 1_110_000, 110_000), "nsfp": str(uuid.uuid4().int)[:16]}
    yield


def siap_faktur_batal(mdb, w):
    c = yield from siap_faktur(mdb, w)
    c["fpm"] = (yield ("POST", "/input-tax-invoices", {"vendor_bill_id": c["bill"], "nsfp": c["nsfp"]}))["id"]
    return c


def lihat_faktur(mdb, c):
    f = list(mdb.tax_invoices_in.find({"vendor_bill_id": c["bill"]}))
    b = mdb.vendor_bills.find_one({"id": c["bill"]})
    return {"fpm": [(x["status"], kunci(x)) for x in f], "bill": (b.get("input_faktur_status") or "", bool(b.get("input_faktur_number")), kunci(b)),
            "cocok": not b.get("input_faktur_id") or b["input_faktur_id"] in [x["id"] for x in f]}


# ── biaya masuk ──
def siap_biaya_masuk(mdb, w, setuju=False):
    po = uid("po")
    mdb.purchase_orders.insert_one({"id": po, "po_number": po.upper(), "entity_id": KSC, "supplier_id": w["sup"], "status": "received", "items": [],
                                    "total_amount": 0, "created_at": kini()})
    rolls = [uid("roll") for _ in range(2)]
    for r in rolls:
        mdb.inventory_rolls.insert_one({"id": r, "roll_no": r.upper(), "product_id": w["prd"], "owner_entity_id": KSC, "warehouse_id": "", "status": "available",
                                        "length_initial": 50.0, "length_remaining": 50.0, "unit_cost": 10_000, "base_cost": 10_000, "acquired": {
                                            "type": "purchase", "ref_id": po}, "created_at": kini()})
    i = (yield ("POST", "/landed-costs", {"po_ids": [po], "provider_name": "Ekspedisi " + po[-6:], "supplier_invoice_no": po, "entity_id": KSC, "submit_now": True,
                                          "cost_lines": [{"category": "freight", "description": "ongkir", "amount": 200_000}]}))["id"]
    c = {"lcv": i, "rolls": rolls, "po": po, "w": w}
    if setuju:
        yield ("POST", f"/landed-costs/{i}/approve", {})
    return c


def siap_biaya_masuk_bayar(mdb, w):
    return (yield from siap_biaya_masuk(mdb, w, True))


def lihat_biaya_masuk(mdb, c):
    v = mdb.landed_cost_vouchers.find_one({"id": c["lcv"]})
    return {**uang(mdb, [c["lcv"]]), "lcv": (v["status"], kunci(v), v.get("amount_paid") or 0, [p["amount"] for p in v.get("payments") or []]),
            "roll": sorted((r["unit_cost"], r.get("landed_cost_total") or 0, len(r.get("landed_cost_refs") or []))
                           for r in mdb.inventory_rolls.find({"id": {"$in": c["rolls"]}}))}


# ── setoran tunai sales ──
def siap_setoran(mdb, w):
    h, d = uid("chd"), uid("cdp")
    mdb.cash_holdings.insert_one({"id": h, "number": h.upper(), "entity_id": KSC, "holder_user_id": LAIN, "holder_name": "Sales Uji", "amount": 300_000,
                                  "deposited_amount": 0, "status": "dipegang", "deposit_ids": [], "customer_id": w["cus"], "receipt_id": "", "receipt_number": "",
                                  "received_at": kini(), "created_at": kini(), "updated_at": kini()})
    mdb.cash_deposits.insert_one({"id": d, "number": d.upper(), "entity_id": KSC, "holder_user_id": LAIN, "holder_name": "Sales Uji", "amount": 300_000,
                                  "allocations": [{"holding_id": h, "holding_number": h, "receipt_number": "", "amount": 300_000}], "note": "", "status": "diajukan",
                                  "account_id": "", "cash_txn_id": "", "gl_status": "", "created_at": kini(), "updated_at": kini()})
    return {"id": d, "h": h, "w": w}
    yield


def lihat_setoran(mdb, c):
    d, h = mdb.cash_deposits.find_one({"id": c["id"]}), mdb.cash_holdings.find_one({"id": c["h"]})
    return {**uang(mdb, [c["id"]]), "setoran": (d["status"], kunci(d), d["gl_status"], (d.get("receive_intent") or {}).get("status") or ""),
            "titipan": (h["status"], h["deposited_amount"], len(h["deposit_ids"]))}


# ── Pindah Dana ──
def _pindah(w, tiba):
    return {"entity_id": KSC, "rekening_asal_id": w["KAS"], "rekening_tujuan_id": w["BANK"], "nominal": 50_000, "biaya": 2_500, "tanggal_kirim": hari(-1),
            "tanggal_terima": tiba, "catatan": ALASAN}


def siap_pindah(mdb, w):
    c = {"tanda": uid("pdn"), "w": w}
    return c
    yield


def siap_pindah_setujui(mdb, w):
    i = (yield ("POST", "/fund-transfers", _pindah(w, hari(-1))))["id"]
    # dokumen yang masih menunggu orang kedua: keadaan sebelum disetujui
    kas = [k["id"] for k in mdb.cash_transactions.find({"ref_id": i})]
    mdb.cash_transactions.delete_many({"id": {"$in": kas}})
    mdb.journal_entries.delete_many({"source_id": {"$in": kas + [i]}})
    mdb.fund_transfers.update_one({"id": i}, {"$set": {"status": "menunggu_persetujuan", "kas_ids": [], "gl_status": ""}})
    orang_lain(mdb, "fund_transfers", i)
    return {"id": i, "w": w}


def siap_pindah_terima(mdb, w):
    return {"id": (yield ("POST", "/fund-transfers", _pindah(w, hari(1))))["id"], "w": w}


def siap_pindah_batal(mdb, w):
    return {"id": (yield ("POST", "/fund-transfers", _pindah(w, hari(-1))))["id"], "w": w}


def lihat_pindah(mdb, c):
    d = mdb.fund_transfers.find_one({"id": c["id"]})
    return {**uang(mdb, [c["id"]]), "pdn": (d["status"], kunci(d), d.get("gl_status") or "", len(d.get("kas_ids") or []), bool(d.get("tanggal_diterima")))}


# ── opname kas ──
def _opname(mdb, w):
    """Rekening kas sendiri per opname: pagar urutan dan opname menunggu milik rekening lain tidak ikut menentukan."""
    no = uuid.uuid4().hex[:10]
    r = (yield ("POST", "/bank-accounts", {"name": "Laci " + no, "account_type": "cash", "cash_type": "kas_besar", "account_number": no, "entity_id": KSC,
                                           "opening_balance": 1_000_000}))["id"]
    i = (yield ("POST", "/cash-counts", {"account_id": r, "jumlah_fisik": 960_000, "catatan": ALASAN}))["id"]
    orang_lain(mdb, "cash_counts", i)
    return {"id": i, "rek": r, "w": w}


def _urut(mdb, rek):
    return int((mdb.cash_count_urutan.find_one({"$or": [{"_id": rek}, {"account_id": rek}]}) or {}).get("urutan") or 0)


def siap_opname(mdb, w):
    c = yield from _opname(mdb, w)
    return {**c, "dasar": _urut(mdb, c["rek"])}


def siap_opname_batal(mdb, w):
    c = yield from _opname(mdb, w)
    yield ("POST", f"/cash-counts/{c['id']}/approve", {"perlakuan": "selisih_kas"})
    return {**c, "dasar": _urut(mdb, c["rek"])}


def lihat_opname(mdb, c):
    """`maju`: pagar urutan rekening sudah lewat, jadi hitungan yang dibuat sebelumnya tidak bisa disetujui lagi. Berapa kali
    majunya tidak dinilai: maju sekali lagi saat dilanjutkan hanya meminta hitung ulang."""
    d = mdb.cash_counts.find_one({"id": c["id"]})
    return {**uang(mdb, [c["id"]]), "opk": (d["status"], kunci(d), bool(d.get("cash_id")), d.get("terbit_error") or "", d.get("batal_gl_status") or ""),
            "pegang": dipegang(mdb, "cash_count_locks", c["rek"]),
            "maju": _urut(mdb, c["rek"]) > c["dasar"]}


# ── kas keluar manual ──
def siap_kas_keluar(mdb, w):
    i = uid("pkk")
    mdb.cash_out_requests.insert_one({
        "id": i, "number": i.upper(), "entity_id": KSC, "status": "menunggu_persetujuan", "cash_type": "kas_besar", "direction": "out", "amount": 120_000,
        "category": "operasional", "description": ALASAN, "account_id": w["KAS"], "account_name": "Kas", "txn_date": hari(), "idempotency_key": i, "sidik": "",
        "pengaju": {"id": LAIN, "name": "Orang Lain"}, "created_by": "Orang Lain", "created_by_id": LAIN, "budget_check": None, "cash_id": "", "cash_number": "",
        "terbit_error": "", "alasan_tolak": "", "created_at": kini(), "updated_at": kini(), "jejak": []})
    return {"id": i}
    yield


def lihat_kas_keluar(mdb, c):
    d = mdb.cash_out_requests.find_one({"id": c["id"]})
    return {**uang(mdb, [c["id"]]), "pkk": (d["status"], kunci(d), bool(d["cash_id"]), bool(d["cash_number"]), d["terbit_error"])}


# ── kas kecil dan reimbursement ──
def siap_pengeluaran(mdb, w):
    return {"id": (yield ("POST", "/kas-kecil/pengeluaran", {"tanggal": hari(), "account_id": w["KK"], "category": "petty_cash_lain", "uraian": ALASAN,
                                                             "amount": 1_000}))["id"], "w": w}


def lihat_pengeluaran(mdb, c):
    d = mdb.petty_expenses.find_one({"id": c["id"]})
    return {**uang(mdb, [c["id"]]), "pkc": (d["status"], kunci(d), bool(d.get("cash_id"))), "pegang": dipegang(mdb, "petty_float_locks", c["w"]["KK"])}


def _klaim(mdb, w, sampai):
    i = (yield ("POST", "/kas-kecil/reimbursement", {"karyawan": {"jenis": "pengguna", "id": ""}, "cara_bayar": "finance", "catatan": uid("k"), "lines": [
        {"tanggal": hari(), "category": "petty_cash_lain", "uraian": ALASAN, "amount": 25_000}]}))["id"]
    orang_lain(mdb, "reimbursement_claims", i)
    mdb.reimbursement_claims.update_one({"id": i}, {"$set": {"status": "diajukan", "diajukan_oleh_id": LAIN, "diajukan_pada": kini()}})
    if sampai == "disetujui":
        yield ("POST", f"/kas-kecil/reimbursement/{i}/approve", {})
    return {"id": i, "w": w}


def siap_klaim_setujui(mdb, w):
    return (yield from _klaim(mdb, w, "diajukan"))


def siap_klaim(mdb, w):
    return (yield from _klaim(mdb, w, "disetujui"))


def lihat_klaim(mdb, c):
    d = mdb.reimbursement_claims.find_one({"id": c["id"]})
    return {**uang(mdb, [c["id"]]), "klaim": (d["status"], kunci(d), d.get("gl_status") or "", bool(d.get("cash_id")))}


# ── biaya kampanye ──
def siap_kampanye(mdb, w):
    k = uid("cmp")
    mdb.mkt_campaigns.insert_one({"id": k, "number": k.upper(), "name": "Kampanye uji", "entity_id": KSC, "status": "active", "created_at": kini()})
    return {"id": (yield ("POST", f"/marketing/campaigns/{k}/costs", {"date": hari(), "description": ALASAN, "amount": 45_000, "cash_type": "kas_besar",
                                                                    "account_id": w["BANK"]}))["id"], "k": k}


def lihat_kampanye(mdb, c):
    d = mdb.mkt_campaign_costs.find_one({"id": c["id"]})
    return {**uang(mdb, [c["id"]]), "biaya": (d["status"], kunci(d), bool(d.get("void_journal_entry_id")))}


# ── denda ──
def _denda(mdb, w, terbit):
    i = uid("pnl")
    mdb.penalties.insert_one({
        "id": i, "number": i.upper(), "entity_id": KSC, "doc_type": "sales_order", "doc_id": uid("so"), "doc_number": "SO-UJI", "plan_id": "", "line_seq": 0,
        "due_date": hari(-40), "period_key": hari(-40) + "|" + i, "customer_id": w["cus"], "customer_name": "Toko", "base_amount": 5_000_000, "base": "installment",
        "amount": 100_000.0, "original_amount": 100_000.0, "days_late": 30, "billable_days": 30, "rate_pct_per_month": 2.0, "grace_days": 0, "cap_pct": 0,
        "status": "draft", "status_label": "Usulan", "paid_amount": 0.0, "je_id": "", "explain": [], "created_by": "uji", "created_at": kini(),
        "updated_at": kini(), "refs": []})
    if terbit:
        yield ("POST", f"/penalties/{i}/issue", {})
    return {"id": i, "w": w}


def siap_denda(mdb, w):
    return (yield from _denda(mdb, w, False))


def siap_denda_terbit(mdb, w):
    return (yield from _denda(mdb, w, True))


def lihat_denda(mdb, c):
    d = mdb.penalties.find_one({"id": c["id"]})
    return {**uang(mdb, [c["id"]]), "denda": (d["status"], kunci(d), d["amount"], bool(d["je_id"]), bool(d.get("reversal_je_id")), bool(d.get("adjust_je_id")))}


# ── titipan dari mutasi bank ──
def _mutasi(mdb, w, nilai=1_000_000):
    i = uid("stl")
    mdb.bank_statement_lines.insert_one({
        "id": i, "bank_account_id": w["BANK"], "entity_id": KSC, "stmt_date": hari(), "amount": float(nilai), "direction": "in", "description": i,
        "counterparty": "", "desc_key": "", "ref": "", "external_id": i, "balance": 0.0, "status": "unmatched", "match_kind": "", "matched_txn_id": "",
        "matched_txn_ids": [], "allocations": [], "score": 0, "score_explain": [], "suggestions": [], "match_type": "", "matched_at": "", "matched_by": "",
        "holding": {}, "holding_allocated": [], "holding_remaining": 0.0, "import_batch": "uji", "format_id": "", "created_at": kini(), "updated_at": kini()})
    return i


def siap_titip(mdb, w):
    return {"id": _mutasi(mdb, w), "so": [], "w": w}
    yield


def siap_titip_batal(mdb, w):
    c = yield from siap_titip(mdb, w)
    yield ("POST", f"/bank-reconciliation/lines/{c['id']}/holding", {"note": ALASAN})
    return c


def siap_titip_bagi(mdb, w):
    c = yield from siap_titip_batal(mdb, w)
    for total in (600_000, 400_000):
        o = uid("so")
        mdb.sales_orders.insert_one({"id": o, "number": o.upper(), "entity_id": KSC, "customer_id": w["cus"], "customer_name": "Toko", "grand_total": total,
                                     "status": "confirmed", "payments": [], "paid_total": 0.0, "created_at": kini()})
        c["so"].append(o)
    return c


def lihat_titip(mdb, c):
    d = mdb.bank_statement_lines.find_one({"id": c["id"]})
    return {**uang(mdb, [c["id"]]), "baris": (d["status"], kunci(d), d["holding_remaining"], sorted((x["amount"], x["status"], x["gl_status"]) for x in
                                                                                                    d["holding_allocated"]), bool(d["matched_txn_id"])),
            "so": [(o["paid_total"], sorted(p["amount"] for p in o["payments"])) for o in (mdb.sales_orders.find_one({"id": i}) for i in c["so"])]}


# ── tutup buku ──
def _bulan(mdb):
    """Bulan lama yang belum dipakai uji mana pun, berisi satu jurnal pendapatan dan beban."""
    n = mdb.period_closings.count_documents({"entity_id": KSC, "uji": {"$exists": False}}) + mdb.uji_bulan.count_documents({})
    mdb.uji_bulan.insert_one({"n": n})
    th, bl = 1990 - n // 12, 12 - n % 12
    return f"{th}-{bl:02d}"


def siap_buka(mdb, w, basi=False):
    b, je = _bulan(mdb), uid("je")
    mdb.journal_entries.insert_one({
        "id": je, "number": je.upper(), "date": b + "-10", "entity_id": KSC, "source_type": "manual", "source_id": je, "description": ALASAN, "status": "posted",
        "lines": [{"account_code": "1-1100", "debit": 70_000, "credit": 0}, {"account_code": "4-1000", "debit": 0, "credit": 70_000}],
        "total_debit": 70_000, "total_credit": 70_000, "created_at": kini()})
    i = (yield ("POST", "/finance/closing/close", {"period_type": "month", "period_key": b, "entity_id": KSC, "suspense_override_reason": ALASAN}))["id"]
    if basi:
        mdb.period_closings.update_one({"id": i}, {"$set": {"stale": True, "stale_reason": ALASAN}})
    return {"id": i, "b": b}


def siap_tutup_ulang(mdb, w):
    return (yield from siap_buka(mdb, w, True))


def lihat_buku(mdb, c):
    d = mdb.period_closings.find_one({"id": c["id"]})
    je = list(mdb.journal_entries.find({"source_type": "closing", "source_id": c["id"]}))
    # tutup ulang boleh ditekan lagi: jurnal lamanya batal lagi, yang berlaku tetap satu
    return {"tutup": (d["status"], kunci(d), bool(d.get("stale")), bool(d.get("reopened_at"))), "je": [j["total_debit"] for j in je if j["status"] != "void"],
            "aktif": any(j["status"] != "void" and j["id"] == d.get("closing_je_id") for j in je)}


# ── kasus keuangan: lebih bayar pemasok jadi uang muka ──
def siap_kasus(mdb, w):
    lebih_bayar(mdb, w["sup"], nominal=80_000)
    i = (yield ("POST", "/finance-cases", {"case_type": "lebih_bayar_supplier", "amount": 80_000, "supplier_id": w["sup"], "entity_id": KSC,
                                           "source": {"kind": "manual", "label": uid("kasus")}}))["id"]
    return {"id": i, "w": w, "awal": _uang_muka(mdb, w)}


def _uang_muka(mdb, w):
    return mdb.suppliers.find_one({"id": w["sup"]}).get("advance_balance") or 0


def lihat_kasus(mdb, c):
    d = mdb.finance_cases.find_one({"id": c["id"]})
    return {**uang(mdb, [c["id"]]), "kasus": (d["status"], kunci(d), d.get("gl_status") or "", (d.get("resolution_intent") or {}).get("status") or ""),
            "uang_muka": round(_uang_muka(mdb, c["w"]) - c["awal"], 2)}


def _kasus(jenis, nilai, **isi):
    return (yield ("POST", "/finance-cases", {"case_type": jenis, "amount": nilai, "entity_id": KSC, "source": {"kind": "manual", "label": uid("kasus")}, **isi}))["id"]


def _toko(mdb, **isi):
    i = uid("cus")
    mdb.customers.insert_one({"id": i, "code": i[-8:].upper(), "name": "Toko " + i[-6:], "entity_id": KSC, "status": "active", "created_at": kini(), **isi})
    return i


def siap_kasus_refund_pemasok(mdb, w):
    s = uid("sup")
    mdb.suppliers.insert_one({**mdb.suppliers.find_one({"id": w["sup"]}, {"_id": 0}), "id": s, "code": s[-8:].upper(), "name": "Pemasok " + s[-6:], "advance_balance": 0})
    w = {**w, "sup": s}
    lebih_bayar(mdb, s)
    i = yield from _kasus("lebih_bayar_supplier", 200_000, supplier_id=s)
    yield ("POST", f"/finance-cases/{i}/resolve", {"action": "uang_muka_supplier", "reason_code": "supplier_advance", "supplier_id": s, "amount": 200_000})
    i = yield from _kasus("lebih_bayar_supplier", 80_000, supplier_id=s)
    return {"id": i, "w": w, "awal": _uang_muka(mdb, w)}


# ── P1-F — pembayaran yang kelebihannya sudah menjadi uang muka pemasok, lalu dibatalkan ──
def _siap_mundur(jalur, tagihan_lain=False):
    """`jalur` = tagihan (kelebihannya lewat kasus), putusan (dipilih saat membayar), potongan (dilunasi dari uang muka), kontrabon."""
    def siap(mdb, w):
        s = uid("sup")
        mdb.suppliers.insert_one({**mdb.suppliers.find_one({"id": w["sup"]}, {"_id": 0}), "id": s, "code": s[-8:].upper(), "name": "Pemasok " + s[-6:], "advance_balance": 0})
        w, c = {**w, "sup": s}, {}
        if jalur == "potongan":
            yield from _bayar_di_muka(mdb, w, s, amount=600_000)
        b = _tagihan(mdb, w, 500_000 if jalur == "putusan" else 600_000)
        if jalur == "kontrabon":
            c["cb"] = (yield ("POST", "/contra-bons", {"supplier_id": s, "entity_id": KSC, "bills": [{"bill_id": b}]}))["id"]
            mdb.contra_bons.update_one({"id": c["cb"]}, {"$set": {"status": "approved"}})
            yield ("POST", f"/contra-bons/{c['cb']}/pay", _bayar_isi(w, 600_000))
        else:
            yield ("POST", f"/vendor-bills/{b}/pay", {**_bayar_isi(w, 600_000), **(
                {"amount": 0, "potongan_uang_muka": 600_000} if jalur == "potongan" else
                {"variance": {"kind": "ap_advance", "reason_code": "supplier_advance", "note": ALASAN}} if jalur == "putusan" else {})})
        c["pay"] = (mdb.contra_bons.find_one({"id": c["cb"]}) if "cb" in c else mdb.vendor_bills.find_one({"id": b}))["payments"][0]["id"]
        if jalur != "putusan":
            mdb.vendor_bills.update_one({"id": b}, {"$set": {"grand_total": 500_000, "dpp_amount": 500_000}})
            c["id"] = yield from _kasus("lebih_bayar_supplier", 100_000, supplier_id=s)
            yield ("POST", f"/finance-cases/{c['id']}/resolve", {"action": "uang_muka_supplier", "reason_code": "supplier_advance", "supplier_id": s, "amount": 100_000})
        if tagihan_lain:
            c["lain"] = _tagihan(mdb, w, 60_000)
        return {**c, "bill": b, "w": w}
    return siap


def lihat_mundur(mdb, c):
    k = mdb.finance_cases.find_one({"id": c["id"]}) if c.get("id") else {}
    b = mdb.vendor_bills.find_one({"id": c["bill"]})
    return {**_lihat_tagihan(mdb, c), "je_kasus": uang(mdb, [c["id"]])["je"] if k else [], "ditarik": (k.get("uang_muka_ditarik") or {}).get("selesai"),
            "riwayat": [t["event"] for t in k.get("timeline") or []].count("uang_muka_ditarik"), "kartu": _uang_muka(mdb, c["w"]),
            "tanda": len(b.get("kelebihan_dipakai") or []), "ditahan": "kelebihan_ditahan" in b,
            "putusan": [d["status"] for d in mdb.payment_variance_decisions.find({"bill_id": c["bill"]})],
            "potongan": [p["status"] for p in mdb.uang_muka_pemakaian.find({"dokumen_id": c["bill"]})]}


def lihat_mundur_lawan_pakai(mdb, c):
    """Siapa pun yang menang: uang mukanya masih ada hanya bila pembayarannya masih ada, dan yang dipakai hanya yang ada."""
    z = lihat_mundur(mdb, c)
    kas = [k["id"] for k in mdb.cash_transactions.find({"ref_type": "ap_advance", "ref_id": c["bill"], "status": "posted"})]
    ada = not z["ditarik"] and bool(c.get("id") or kas)
    pakai = mdb.uang_muka_pemakaian.count_documents({"dokumen_id": c["lain"], "status": {"$in": ["dipesan", "diterapkan"]}, "sumber.id": {"$in": [c.get("id"), *kas]}})
    return {"uang_muka_seumur_bayarnya": ada == (z["bill"][0][1] > 0), "pakai_yang_ada": ada or not pakai, "tertahan": z["ditahan"] or z["bill"][0][2] or any(k[4] for k in z["kas"])}


def _batal_mundur(c):
    if c.get("cb"):
        return f"/contra-bons/{c['cb']}/payments/{c['pay']}/void", {"note": ALASAN}
    return f"/vendor-bills/{c['bill']}/payments/{c['pay']}/void", {"notes": ALASAN}


def siap_kasus_uang_muka(mdb, w):
    cus = _toko(mdb, deposit_balance=500_000.0, titipan_per_pt={KSC: 500_000.0}, titipan_rev=1)
    return {"id": (yield from _kasus("refund_pelanggan", 80_000, customer_id=cus)), "w": w, "cus": cus}


def siap_kasus_saldo_toko(mdb, w):
    cus = _toko(mdb)
    mdb.store_credit_ledger.insert_one({"id": uid("scl"), "customer_id": cus, "entity_id": KSC, "type": "issue", "amount": 500_000.0, "balance_after": 500_000.0,
                                        "ref_type": "uji", "ref_id": cus, "status": "posted", "created_at": kini()})
    return {"id": (yield from _kasus("refund_pelanggan", 80_000, customer_id=cus)), "w": w, "cus": cus}


def siap_kasus_titipan(mdb, w):
    c = yield from siap_titip_bagi(mdb, w)
    i = (yield ("POST", "/finance-cases", {"case_type": "dana_tak_dikenal", "amount": 1_000_000, "entity_id": KSC, "customer_id": w["cus"],
                                           "source": {"kind": "bank_holding", "id": c["id"], "label": "uji"}}))["id"]
    return {**c, "id": i, "stl": c["id"]}


def siap_kasus_titipan_kembali(mdb, w):
    c = yield from siap_titip_batal(mdb, w)
    i = (yield ("POST", "/finance-cases", {"case_type": "dana_tak_dikenal", "amount": 1_000_000, "entity_id": KSC,
                                           "source": {"kind": "bank_holding", "id": c["id"], "label": "uji"}}))["id"]
    return {**c, "id": i, "stl": c["id"]}


def siap_kasus_kwitansi(mdb, w):
    c, cus = {"id": _mutasi(mdb, w)}, _toko(mdb)
    o = uid("so")
    mdb.sales_orders.insert_one({"id": o, "number": o.upper(), "entity_id": KSC, "customer_id": cus, "customer_name": "Toko", "grand_total": 600_000,
                                 "status": "confirmed", "payments": [], "paid_total": 0.0, "created_at": kini()})
    r = (yield ("POST", "/ar-receipts", {"customer_id": cus, "entity_id": KSC, "amount": 600_000, "method": "transfer", "account_id": w["BANK"],
                                         "reference_no": uid("R"), "allocations": [{"order_id": o, "amount": 600_000}]}))["id"]
    i = (yield ("POST", "/finance-cases", {"case_type": "giro_ditolak", "amount": 600_000, "entity_id": KSC, "customer_id": cus,
                                           "attachments": [{"name": "bukti.pdf", "url": "/uploads/bukti.pdf"}],
                                           "source": {"kind": "ar_receipt", "id": r, "label": "uji"}}))["id"]
    return {"id": i, "w": w, "cus": cus, "rc": r, "stl": c["id"], "so": [o]}


def siap_kwitansi_uang_titipan(mdb, w):
    """P1-F — pesanannya batal, uang kwitansinya sudah menjadi titipan pelanggan; kwitansinya lalu dibatalkan (giro ditolak bank)."""
    c = yield from siap_kasus_kwitansi(mdb, w)
    yield ("POST", f"/sales-orders/{c['so'][0]}/cancel", {"reason": ALASAN})
    return c


def lihat_kasus_toko(mdb, c):
    d, k = mdb.finance_cases.find_one({"id": c["id"]}), mdb.customers.find_one({"id": c["cus"]}) if c.get("cus") else {}
    hasil = {**uang(mdb, [c["id"], c.get("stl", ""), c.get("rc", "")]), "kasus": (d["status"], kunci(d), d.get("gl_status") or "",
                                                                                (d.get("resolution_intent") or {}).get("status") or ""),
             "titipan": (k.get("deposit_balance"), (k.get("titipan_per_pt") or {}).get(KSC)),
             "saldo_toko": sorted(x["amount"] for x in mdb.store_credit_ledger.find({"customer_id": c.get("cus", "")}))}
    if c.get("stl"):
        x = lihat_titip(mdb, {**c, "id": c["stl"]})
        hasil.update(baris=x["baris"], so=x["so"])
    if c.get("rc"):
        r = mdb.ar_receipts.find_one({"id": c["rc"]})
        hasil["kwitansi"] = (r["status"], kunci(r), r.get("void_gl_status") or "")
    return hasil


# ── pembelian: pemenang RFQ dan PO yang diketik untuk pesanan khusus ──
def _warna(mdb):
    v, tpl = uid("v"), uid("tpl")
    mdb.product_templates.insert_one({"id": tpl, "name": "Artikel " + tpl[-4:], "stage": "finished", "fabric_type": "woven", "base_unit": "yard", "status": "active",
                                      "restock_source": {"mode": "supplier"}, "created_at": kini()})
    mdb.products.insert_one({"id": v, "sku": v[-8:].upper(), "name": "Kain " + v[-4:], "stage": "finished", "fabric_type": "woven", "gramasi": 150, "lebar": 1.5,
                             "template_id": tpl, "base_unit": "yard", "status": "active", "lifecycle": "produksi", "created_at": kini()})
    return v


def siap_rfq(mdb, w):
    pr = yield ("POST", "/purchase-requisitions", {"warehouse_id": w["wh"], "entity_id": KSC, "reason": ALASAN, "route_reason": ALASAN, "submit_now": True, "items": [
        {"product_id": _warna(mdb), "quantity": q, "unit": "yard", "est_price": 9_000, "fulfillment_mode": "purchase"} for q in (100, 40)]})
    mdb.purchase_requisitions.update_one({"id": pr["id"]}, {"$set": {"status": "approved"}})
    pr, i = mdb.purchase_requisitions.find_one({"id": pr["id"]}), uid("rfq")
    baris = [{"line_id": f"L{n}", "product_id": it["product_id"], "sku": it["sku"], "product_name": "Kain", "quantity": it["quantity"], "unit": "yard"}
             for n, it in enumerate(pr["items"], 1)]
    mdb.rfqs.insert_one({"id": i, "rfq_number": i.upper(), "entity_id": KSC, "status": "open", "warehouse_id": w["wh"], "source": "pr", "pr_id": pr["id"],
                         "pr_number": pr["number"], "needed_by_date": hari(30), "timeline": [], "items": baris, "created_at": kini(), "suppliers": [
        {"supplier_id": s, "supplier_name": "Pemasok", "quote_status": "quoted", "lines": [{"line_id": b["line_id"], "price": 9_100} for b in baris]}
        for s in (w["sup"], w["sup2"])]})
    return {"rfq": i, "pr": pr["id"], "w": w}


def lihat_rfq(mdb, c):
    pr, r = mdb.purchase_requisitions.find_one({"id": c["pr"]}), mdb.rfqs.find_one({"id": c["rfq"]})
    pos = list(mdb.purchase_orders.find({"source_rfq_id": c["rfq"]}).sort("total_amount", -1))
    ids = [p["id"] for p in pos]
    return {"pr": (pr["status"], kunci(pr), [(i.get("realized_qty") or 0, len(i.get("realizations") or [])) for i in pr["items"]]),
            "cocok": sorted(pr.get("po_ids") or []) == sorted(ids) and (r.get("award") or {}).get("po_ids") in (None, ids), "rfq": (r["status"], kunci(r)),
            "po": [(p["supplier_id"] == c["w"]["sup"], p["total_amount"]) for p in pos], "tugas": mdb.wms_tasks.count_documents({"po_id": {"$in": ids}})}


def siap_po_khusus(mdb, w):
    """Pesanan khusus 100 yard jalur beli yang belum punya PR maupun PO."""
    v, od, it, smp = _warna(mdb), uid("sord"), uid("soi"), uid("smp")
    mdb.md_samples.insert_one({
        "id": smp, "number": smp.upper(), "special_order_id": od, "special_order_item_id": it, "status": "decided", "entity_id": KSC, "sample_types": ["labdip"],
        "unit": "yard", "created_at": kini(), "decision": {"supplier_id": w["sup"], "supplier_name": "Pemasok", "partner_kind": "supplier", "process_type": "",
                                                           "price": 9_000, "contract_id": "", "product_id": v, "product_sku": "SKU"}})
    mdb.special_orders.insert_one({
        "id": od, "number": od.upper(), "entity_id": KSC, "customer_id": w["cus"], "customer_name": "Toko", "title": "Pesanan uji", "status": "confirmed",
        "request_types": ["labdip"], "sample_ids": [smp], "customer_decision": "acc", "procurement_warehouse_id": w["wh"], "expected_delivery": hari(40),
        "linked_product_id": v, "linked_sales_order_id": "", "custom_item": {"description": "Kain uji", "quantity": 100, "unit": "yard", "target_price": 25_000},
        "items": [{"id": it, "line_no": 1, "description": "Kain uji", "quantity": 100, "unit": "yard", "target_price": 25_000, "status": "active",
                   "source_type": "new_design"}], "status_history": [], "price_locked": True, "pricing": {
            "locked": True, "cost_price": 9_000, "final_unit_price": 25_000, "quantity": 100, "unit": "yard", "total": 2_500_000, "product_id": v,
            "supplier_id": w["sup"]}, "created_at": kini(), "updated_at": kini()})
    mdb.products.update_one({"id": v}, {"$set": {"special_order_id": od}})
    return {"od": od, "it": it, "v": v, "w": w}
    yield


def lihat_po_khusus(mdb, c):
    od, pos = mdb.special_orders.find_one({"id": c["od"]}), list(mdb.purchase_orders.find({"items.product_id": c["v"]}))
    st = (od.get("fulfillment") or {}).get(c["it"]) or {}
    return {"po": [(p["status"], [i["quantity"] for i in p["items"]], p.get("special_order_id") == c["od"], kunci(p)) for p in pos],
            "tugas": mdb.wms_tasks.count_documents({"po_id": {"$in": [p["id"] for p in pos]}}), "pegang": sum(v["at"] > _lalu() for v in (od.get("fulfillment_locks") or {}).values()),
            "od": (od["status"], [(x["type"], x.get("quantity"), x["id"] in [p["id"] for p in pos]) for x in st.get("docs") or []])}


def lihat_po_lawan_pr(mdb, c):
    """Siapa pun yang menang, yang dibeli ditambah yang diminta tetap 100 yard."""
    po = [p for p in mdb.purchase_orders.find({"items.product_id": c["v"]})]
    pr = [p for p in mdb.purchase_requisitions.find({"source_ref_id": c["od"]})]
    return {"dokumen": len(po) + len(pr), "yard": sum(i["quantity"] for x in po + pr for i in x["items"])}


S = {
    "bayar_hutang": (siap_bayar, lambda c: (f"/vendor-bills/{c['bill']}/pay", _bayar_isi(c["w"], 1_000_000), "bh" + c["bill"]), _lihat_tagihan),
    "batal_bayar_hutang": (siap_bayar_batal, lambda c: (f"/vendor-bills/{c['bill']}/payments/{c['pay']}/void", {"reason": ALASAN, "notes": ALASAN}), _lihat_tagihan),
    "potongan_batal": (siap_potongan_batal, lambda c: (f"/vendor-bills/{c['bill']}/payments/{c['pay']}/void", {"reason": ALASAN, "notes": ALASAN}), lihat_potongan),
    "potong_faktur": (siap_potong_faktur, lambda c: (f"/makloon-orders/{c['mko']}/steps/1/service-invoice", {
        "supplier_invoice_no": "INV" + c["bill"][-6:], "net_amount": 600_000, "ppn_amount": 0}), lihat_potongan),
    "batal_tagihan_biaya": (siap_biaya_batal, lambda c: (f"/vendor-bills/{c['bill']}/cancel", {"notes": ALASAN}), _lihat_tagihan),
    "bayar_kontrabon": (siap_kontrabon, lambda c: (f"/contra-bons/{c['cb']}/pay", _bayar_isi(c["w"], 1_400_000), "bk" + c["cb"]), _lihat_tagihan),
    "batal_bayar_kontrabon": (siap_kontrabon_batal, lambda c: (f"/contra-bons/{c['cb']}/payments/{c['pay']}/void", {"note": ALASAN}), _lihat_tagihan),
    "faktur_catat": (siap_faktur, lambda c: ("/input-tax-invoices", {"vendor_bill_id": c["bill"], "nsfp": c["nsfp"]}, "fm" + c["bill"]), lihat_faktur),
    "faktur_batal": (siap_faktur_batal, lambda c: (f"/input-tax-invoices/{c['fpm']}/cancel", {"reason": ALASAN}), lihat_faktur),
    "biaya_masuk_setujui": (siap_biaya_masuk, lambda c: (f"/landed-costs/{c['lcv']}/approve", {}), lihat_biaya_masuk),
    "biaya_masuk_bayar": (siap_biaya_masuk_bayar, lambda c: (f"/landed-costs/{c['lcv']}/pay", {"amount": 200_000, "account_id": c["w"]["BANK"]},
                                                          "lc" + c["lcv"]), lihat_biaya_masuk),
    "setoran_terima": (siap_setoran, lambda c: (f"/cash-deposits/{c['id']}/receive", {"account_id": c["w"]["KAS"]}), lihat_setoran),
    "pindah_dana_setujui": (siap_pindah_setujui, lambda c: (f"/fund-transfers/{c['id']}/approve", {}), lihat_pindah),
    "pindah_dana_terima": (siap_pindah_terima, lambda c: (f"/fund-transfers/{c['id']}/receive", {"tanggal": hari()}), lihat_pindah),
    "pindah_dana_batal": (siap_pindah_batal, lambda c: (f"/fund-transfers/{c['id']}/cancel", {"alasan": ALASAN}), lihat_pindah),
    "opname_setujui": (siap_opname, lambda c: (f"/cash-counts/{c['id']}/approve", {"perlakuan": "selisih_kas"}), lihat_opname),
    "opname_batal": (siap_opname_batal, lambda c: (f"/cash-counts/{c['id']}/batal", {"alasan": ALASAN}), lihat_opname),
    "kas_keluar_setujui": (siap_kas_keluar, lambda c: (f"/cash-out-requests/{c['id']}/approve", {}), lihat_kas_keluar),
    "pengeluaran_catat": (siap_pengeluaran, lambda c: (f"/kas-kecil/pengeluaran/{c['id']}/catat", {}), lihat_pengeluaran),
    "klaim_setujui": (siap_klaim_setujui, lambda c: (f"/kas-kecil/reimbursement/{c['id']}/approve", {}), lihat_klaim),
    "klaim_bayar": (siap_klaim, lambda c: (f"/kas-kecil/reimbursement/{c['id']}/bayar", {"account_id": c["w"]["BANK"], "tanggal": hari()}), lihat_klaim),
    "klaim_anulir": (siap_klaim, lambda c: (f"/kas-kecil/reimbursement/{c['id']}/anulir", {"alasan": ALASAN}), lihat_klaim),
    "biaya_kampanye_batal": (siap_kampanye, lambda c: (f"/marketing/campaigns/{c['k']}/costs/{c['id']}/void", {"reason": ALASAN}), lihat_kampanye),
    "denda_terbit": (siap_denda, lambda c: (f"/penalties/{c['id']}/issue", {}), lihat_denda),
    "denda_bebas": (siap_denda_terbit, lambda c: (f"/penalties/{c['id']}/waive", {"reason_code": "penalty_waiver", "note": ALASAN}), lihat_denda),
    "denda_ubah": (siap_denda_terbit, lambda c: (f"/penalties/{c['id']}/adjust", {"reason_code": "penalty_negotiation", "note": ALASAN, "amount": 60_000}), lihat_denda),
    "titipan_catat": (siap_titip, lambda c: (f"/bank-reconciliation/lines/{c['id']}/holding", {"note": ALASAN}), lihat_titip),
    "titipan_bagi": (siap_titip_bagi, lambda c: (f"/bank-reconciliation/lines/{c['id']}/holding/allocate", {
        "customer_id": c["w"]["cus"], "reason_code": "titipan_teridentifikasi", "note": ALASAN,
        "allocations": [{"order_id": o, "amount": a} for o, a in zip(c["so"], (600_000, 300_000))]}, "tb" + c["id"]), lihat_titip),
    "titipan_batal": (siap_titip_batal, lambda c: (f"/bank-reconciliation/lines/{c['id']}/holding/cancel", {}), lihat_titip),
    "buku_buka": (siap_buka, lambda c: (f"/finance/closing/{c['id']}/reopen", {}), lihat_buku),
    "buku_tutup_ulang": (siap_tutup_ulang, lambda c: (f"/finance/closing/{c['id']}/reclose", {}), lihat_buku),
    "kasus_selesai": (siap_kasus, lambda c: (f"/finance-cases/{c['id']}/resolve", {"action": "uang_muka_supplier", "reason_code": "supplier_advance",
                                                                               "supplier_id": c["w"]["sup"], "amount": 80_000}, "ks" + c["id"]), lihat_kasus),
    "kasus_refund_pemasok": (siap_kasus_refund_pemasok, lambda c: (f"/finance-cases/{c['id']}/resolve", {
        "action": "terima_refund_supplier", "reason_code": "supplier_advance", "supplier_id": c["w"]["sup"], "amount": 80_000,
        "account_id": c["w"]["BANK"]}, "kr" + c["id"]), lihat_kasus),
    "kasus_uang_muka": (siap_kasus_uang_muka, lambda c: (f"/finance-cases/{c['id']}/resolve", {
        "action": "refund_pelanggan", "reason_code": "customer_refund_request", "customer_id": c["cus"], "amount": 80_000,
        "account_id": c["w"]["KAS"]}, "ku" + c["id"]), lihat_kasus_toko),
    "kasus_saldo_toko": (siap_kasus_saldo_toko, lambda c: (f"/finance-cases/{c['id']}/resolve", {
        "action": "refund_store_credit", "reason_code": "customer_refund_request", "customer_id": c["cus"], "amount": 80_000,
        "account_id": c["w"]["KAS"]}, "kt" + c["id"]), lihat_kasus_toko),
    "kasus_titipan": (siap_kasus_titipan, lambda c: (f"/finance-cases/{c['id']}/resolve", {
        "action": "alokasi_titipan", "reason_code": "case_identified_owner", "customer_id": c["w"]["cus"],
        "allocations": [{"order_id": o, "amount": a} for o, a in zip(c["so"], (600_000, 300_000))]}, "kb" + c["id"]), lihat_kasus_toko),
    "kwitansi_batal_uang_titipan": (siap_kwitansi_uang_titipan, lambda c: (f"/ar-receipts/{c['rc']}/void", {"reason": ALASAN}), lihat_kasus_toko),
    "kasus_titipan_kembali": (siap_kasus_titipan_kembali, lambda c: (f"/finance-cases/{c['id']}/resolve", {
        "action": "refund_titipan", "reason_code": "case_identified_owner", "amount": 700_000}, "kp" + c["id"]), lihat_kasus_toko),
    "kasus_kwitansi": (siap_kasus_kwitansi, lambda c: (f"/finance-cases/{c['id']}/resolve", {
        "action": "batalkan_kwitansi", "reason_code": "case_cheque_bounced", "receipt_id": c["rc"], "amount": 600_000}, "kk" + c["id"]), lihat_kasus_toko),
    "rfq_menang": (siap_rfq, lambda c: (f"/rfqs/{c['rfq']}/award", {"mode": "line", "full_supplier_id": "", "line_awards": [
        {"line_id": "L1", "supplier_id": c["w"]["sup"], "price": 9_100}, {"line_id": "L2", "supplier_id": c["w"]["sup2"], "price": 9_200}]}), lihat_rfq),
    "po_khusus": (siap_po_khusus, lambda c: ("/purchase-orders", {
        "supplier_id": c["w"]["sup"], "warehouse_id": c["w"]["wh"], "entity_id": KSC, "route_reason": "beli jadi", "items": [
            {"product_id": c["v"], "quantity": 100, "unit": "yard", "price": 40_000, "expected_grade": "A"}]}, "po" + c["od"]), lihat_po_khusus),
}
S["po_lawan_pr"] = (S["po_khusus"][0], S["po_khusus"][1], lihat_po_lawan_pr, lambda c: (f"/special-orders/{c['od']}/create-pr", {"submit_now": True}))
for _j in ("tagihan", "putusan", "potongan", "kontrabon"):
    S[f"mundur_{_j}"] = (_siap_mundur(_j), _batal_mundur, lihat_mundur)
    S[f"mundur_{_j}_lawan_pakai"] = (_siap_mundur(_j, True), _batal_mundur, lihat_mundur_lawan_pakai, lambda c: (
        f"/vendor-bills/{c['lain']}/pay", {**_bayar_isi(c["w"], 0), "potongan_uang_muka": 60_000}))
