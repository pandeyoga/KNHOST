"""G7-T3 bagian kedua — keputusan atas PO, SPK makloon, perbaikan, pesanan khusus, dan rekening yang akibatnya banyak.
Bentuk skenarionya sama dengan `keuangan.py` (`siap`, `aksi`, `lihat`) dan dijalankan oleh pemakai yang sama."""
from keuangan import ALASAN, KSC, LAIN, hari, kini, kunci, siap_po_khusus, uang, uid


# ── PO yang ditolak, ditutup-kurang, dan dibatalkan: PR asalnya, pesanan khususnya, dan gudang ikut ──
def _po_dari_pr(mdb, w):
    c = yield from siap_po_khusus(mdb, w)
    pr = yield ("POST", f"/special-orders/{c['od']}/create-pr", {"submit_now": True})
    c["pr"] = pr["pr"]["id"]
    mdb.purchase_requisitions.update_one({"id": c["pr"]}, {"$set": {"status": "approved"}})
    yield ("POST", "/purchase-requisitions/realize-many", {"pr_refs": [{"pr_id": c['pr']}], "supplier_id": w["sup"], "warehouse_id": w["wh"]})
    c["po"] = mdb.purchase_orders.find_one({"pr_ids": c["pr"]})["id"]
    return c


def _isi_po(mdb, c, terima=0, **isi):
    mdb.purchase_orders.update_one({"id": c["po"]}, {"$set": {"items.0.received_qty": terima, **isi}})


def siap_ubah_ditolak(mdb, w):
    """Sisa PO ditutup di angka yang sudah datang (60 dari 100), menunggu persetujuan."""
    c = yield from _po_dari_pr(mdb, w)
    _isi_po(mdb, c, 60, status="partial")
    mdb.po_variance_tasks.insert_one({"id": uid("pvt"), "po_id": c["po"], "status": "pending_amendment", "decision": "amend", "line_key": "L1", "product_id": c["v"]})
    yield ("POST", f"/purchase-orders/{c['po']}/amend", {"reason": ALASAN, "items": [{"product_id": c["v"], "quantity": 60, "unit": "yard", "price": 9_000}]})
    return c


def siap_belum_berlaku(terima):
    def siap(mdb, w):
        c = yield from _po_dari_pr(mdb, w)
        _isi_po(mdb, c, terima, status="waiting_approval", approval_status="pending", approval_required=True, approval_reason="amount_threshold")
        return c
    return siap


def siap_telanjur_ditolak(mdb, w):
    """PO yang ditolak aturan lama padahal barangnya sudah datang."""
    c = yield from siap_ubah_ditolak(mdb, w)
    mdb.purchase_orders.update_one({"id": c["po"]}, {"$unset": {"isi_berlaku": ""}, "$set": {
        "status": "rejected", "approval_status": "rejected", "rejected_by": "Pak Lama", "rejection_reason": ALASAN, "rejected_at": kini()}})
    mdb.purchase_requisitions.update_one({"id": c["pr"]}, {"$set": {"status": "approved", "items.0.realized_qty": 0, "items.0.realizations.0.voided": True}})
    mdb.special_orders.update_one({"id": c["od"]}, {"$set": {f"fulfillment.{c['it']}.docs.{i}.quantity": 0 for i, d in enumerate(
        mdb.special_orders.find_one({"id": c["od"]})["fulfillment"][c["it"]]["docs"]) if d["id"] == c["po"]}})
    return c


def siap_diterima_sebagian(mdb, w):
    c = yield from _po_dari_pr(mdb, w)
    _isi_po(mdb, c, 60, status="partial")
    return c


def lihat_po(mdb, c):
    p, pr, od = (mdb[k].find_one({"id": i}) for k, i in (("purchase_orders", c["po"]), ("purchase_requisitions", c["pr"]), ("special_orders", c["od"])))
    docs = ((od.get("fulfillment") or {}).get(c["it"]) or {}).get("docs") or []
    return {"po": (p["status"], p.get("approval_status"), kunci(p), [(i["quantity"], i.get("received_qty")) for i in p["items"]], p.get("grand_total"),
                   bool(p.get("close_settlement"))),
            "pr": (pr["status"], kunci(pr), [(i.get("realized_qty") or 0, [(r["qty"], bool(r.get("voided"))) for r in i.get("realizations") or []]) for i in pr["items"]]),
            "tugas": sorted((t["status"], t["expected_qty"]) for t in mdb.wms_tasks.find({"po_id": c["po"]})),
            "od": (od["status"], sorted((d["type"], d.get("quantity"), str(d.get("status") or "")) for d in docs)),
            "selisih": sorted((t["status"], str(t.get("decision") or "")) for t in mdb.po_variance_tasks.find({"po_id": c["po"]})),
            "riwayat": len(p.get("timeline") or [])}


def _tolak(c):
    return f"/purchase-orders/{c['po']}/reject", {"reason": ALASAN}


# ── SPK makloon: dibatalkan, bahannya kembali, bahannya susut di mitra ──
def _roll(mdb, w, panjang, status="available", **isi):
    i = uid("roll")
    mdb.inventory_rolls.insert_one({
        "id": i, "roll_no": i.upper(), "product_id": w["prd"], "warehouse_id": w["wh"], "owner_entity_id": KSC, "status": status, "stage": "grey", "grade": "A",
        "lot": "L1", "unit": "yard", "length_initial": panjang, "length_remaining": panjang, "length_reserved": 0, "length_reservations": [], "reserved_ref": None,
        "unit_cost": 10_000, "base_unit_cost": 10_000, "status_history": [], "created_at": kini(), "updated_at": kini(), **isi})
    return i


def _mko(mdb, w, status, **isi):
    i = uid("mko")
    mdb.makloon_orders.insert_one({
        "id": i, "mko_number": i.upper(), "entity_id": KSC, "status": status, "material_product_id": w["prd"], "material_qty": 200, "material_unit": "yard",
        "final_output_product_id": w["prd"], "approval_status": "", "timeline": [], "created_at": kini(), "updated_at": kini(), **isi, "steps": [{
            "seq": 1, "status": "pending", "process_type": "celup", "issue_ref": f"{i}:1", "makloon_id": w["sup"], "makloon_name": "Mitra", "material_value": 2_000_000,
            "input_product_id": w["prd"], "input_unit": "yard", "input_qty": 200, "output_product_id": w["prd"], "tolerance_pct": 10, "gl_status": "",
            **isi.get("langkah", {})}]})
    return i


def siap_spk_batal(mdb, w):
    """SPK dari PR, bahannya dicadangkan 50 yard di satu roll."""
    pr, res = uid("pr"), uid("mres")
    m = _mko(mdb, w, "draft", pr_id=pr)
    mdb.purchase_requisitions.insert_one({
        "id": pr, "number": pr.upper(), "entity_id": KSC, "status": "converted", "created_at": kini(), "updated_at": kini(), "items": [{
            "line_no": 1, "product_id": w["prd"], "sku": "SKU", "quantity": 200, "unit": "yard", "fulfillment_mode": "makloon", "realized_qty": 200,
            "realizations": [{"type": "makloon_order", "ref_id": m, "ref_number": m.upper(), "qty": 200}]}]})
    r = _roll(mdb, w, 80, length_reserved=50, length_reservations=[{"id": uid("rsv"), "ref": {"type": "makloon", "id": res, "mko_id": m}, "qty": 50, "status": "reserved"}])
    mdb.material_reservations.insert_one({
        "id": res, "ref_type": "mko", "ref_id": m, "mko_id": m, "mko_number": m.upper(), "product_id": w["prd"], "owner_entity_id": KSC, "qty": 50, "locked_qty": 50,
        "source_warehouse_id": w["wh"], "status": "active", "history": [], "locks": [{"roll_id": r, "qty": 50}], "created_at": kini()})
    return {"mko": m, "pr": pr, "roll": [r]}
    yield


def _di_mitra(mdb, w, **langkah):
    """SPK batal, tiga roll (100, 60, 40 yard) masih di mitra."""
    m = _mko(mdb, w, "cancelled", material_at_partner=True, langkah={"status": "issued", "awaiting_return": True, **langkah})
    return {"mko": m, "roll": [_roll(mdb, w, p, "subcon", bucket_ref={"type": "subcon", "id": f"{m}:1", "mko_id": m}) for p in (100, 60, 40)], "w": w}


def siap_bahan_mitra(mdb, w):
    return _di_mitra(mdb, w)
    yield


def siap_susut_putus(cara):
    """120 yard dicatat hilang orang lain, di atas toleransi 20 yard; menunggu keputusan."""
    def siap(mdb, w):
        c = _di_mitra(mdb, w)
        c["loss"], c["cara"], c["bill"] = uid("mloss"), cara, uid("vb")
        mdb.makloon_orders.update_one({"id": c["mko"]}, {"$set": {"steps.0.material_losses": [{
            "id": c["loss"], "roll_ids": [c["roll"][0], c["roll"][2]], "qty": 140, "within_qty": 20, "over_qty": 120, "tolerance_pct": 10, "reason": ALASAN,
            "recorded_by": "Orang Lain", "recorded_by_id": LAIN, "recorded_at": kini(), "status": "pending_approval"}]}})
        if cara == "potong_bon":
            mdb.vendor_bills.insert_one({
                "id": c["bill"], "bill_number": c["bill"].upper(), "entity_id": KSC, "status": "awaiting_invoice", "ap_mode": "saat_faktur", "makloon_id": w["sup"],
                "makloon_order_id": c["mko"], "supplier_id": w["sup"], "supplier_name": "Mitra", "net_amount": 3_000_000, "ppn_amount": 0, "grand_total": 3_000_000,
                "outstanding": 3_000_000, "amount_paid": 0, "payments": [], "items": [], "bill_date": hari(), "due_date": hari(30), "created_at": kini()})
        return c
        yield
    return siap


def lihat_spk(mdb, c):
    o = mdb.makloon_orders.find_one({"id": c["mko"]})
    s = o["steps"][0]
    rolls = list(mdb.inventory_rolls.find({"$or": [{"id": {"$in": c["roll"]}}, {"parent_roll_id": {"$in": c["roll"]}}]}))
    b = mdb.vendor_bills.find_one({"id": c.get("bill")}) or {}
    pr = mdb.purchase_requisitions.find_one({"id": c.get("pr")}) or {"items": []}
    return {"spk": (o["status"], s["status"], kunci(o), bool(o.get("material_at_partner")), s.get("gl_status") or "", s.get("material_value_open"), len(o["timeline"])),
            "kembali": [(x["qty"], x["value"], x["rolls"], len(x["split"])) for x in s.get("material_returns") or []],
            "susut": [(x["status"], x["qty"], x.get("expense_value"), x.get("claim_value"), len(x["roll_ids"]), bool(x.get("journal_id"))) for x in s.get("material_losses") or []],
            "roll": sorted((r["status"], r["length_remaining"], r.get("length_reserved") or 0, len(r.get("belah_tertunda") or []), bool(r.get("bucket_ref"))) for r in rolls),
            "mutasi": sorted((m["movement_type"], m["quantity"], m["roll_id"] in [r["id"] for r in rolls]) for m in mdb.inventory_movements.find({"source_document": f"{c['mko']}:1"})),
            "cadangan": [(m["status"], m["locked_qty"]) for m in mdb.material_reservations.find({"ref_id": c["mko"]})],
            "pr": (pr.get("status"), kunci(pr), [(i["realized_qty"], [bool(r.get("voided")) for r in i["realizations"]]) for i in pr["items"]]),
            "tagihan": (b.get("grand_total"), b.get("outstanding"), b.get("claim_deduction"), len(b.get("deductions") or [])),
            "je": uang(mdb, [c["mko"]])["je"]}


def _langkah(c, aksi):
    return f"/makloon-orders/{c['mko']}/steps/1/{aksi}"


# ── Hasil perbaikan / celup ulang diterima ──
def siap_perbaikan(jenis, mitra=False):
    def siap(mdb, w):
        """Tiga roll di perbaikan: satu utuh, satu susut dan ditahan gudang, satu rusak total; biaya 90.000."""
        c = {"roll": [_roll(mdb, w, p) for p in (50, 40, 10)], "tuju": uid("prd"), "w": w}
        p = mdb.products.find_one({"id": w["prd"]})
        mdb.products.insert_one({**{k: v for k, v in p.items() if k != "_id"}, "id": c["tuju"], "sku": c["tuju"].upper(), "code": c["tuju"].upper()})
        if mitra:
            c["mitra"] = uid("mak")
            mdb.makloons.insert_one({"id": c["mitra"], "code": c["mitra"][-8:].upper(), "name": "Mitra " + c["mitra"][-6:], "status": "active", "created_at": kini()})
        ro = yield ("POST", "/repair-orders", {"kind": jenis, "partner_type": "makloon" if mitra else "internal", "partner_id": c.get("mitra", ""),
                                               "roll_ids": c["roll"], "cost": {"basis": "lumpsum", "rate": 90_000},
                                               **({"target_product_id": c["tuju"]} if jenis == "celup_ulang" else {})})
        c["ro"] = ro["id"]
        yield ("POST", f"/repair-orders/{c['ro']}/send", {})
        return c
    return siap


def lihat_perbaikan(mdb, c):
    ro = mdb.repair_orders.find_one({"id": c["ro"]})
    rolls = list(mdb.inventory_rolls.find({"$or": [{"id": {"$in": c["roll"]}}, {"parent_roll_id": {"$in": c["roll"]}}]}))
    nama = {c["w"]["prd"]: "asal", c["tuju"]: "tuju"}
    return {"dok": (ro["status"], kunci(ro), ro.get("total_shrink"), bool(ro.get("journal_id")), len(ro["timeline"]), [bool(x.get("result_roll_id")) for x in ro["lines"]]),
            "roll": sorted((nama[r["product_id"]], r["status"], r["length_remaining"], r["unit_cost"], r["lot"] == "L1", bool(r.get("repair_open")), len(r.get("repair_history") or [])) for r in rolls),
            "mutasi": sorted((nama[m["product_id"]], m["movement_type"], m["quantity"], m["lot"] == "L1") for m in mdb.inventory_movements.find({"source_document": c["ro"]})),
            "je": uang(mdb, [c["ro"], *[b["id"] for b in _tagihan_perbaikan(mdb, c)]])["je"],
            "tagihan": [(b["status"], b["net_amount"], b.get("ppn_amount"), b["id"] == ro.get("service_bill_id"), "cocok_belum_tuntas" in b)
                        for b in _tagihan_perbaikan(mdb, c)], "faktur": (ro.get("service_invoice_status"), ro.get("gl_status"))}


def _tagihan_perbaikan(mdb, c):
    return list(mdb.vendor_bills.find({"repair_order_id": c["ro"]}))


def _terima_perbaikan(c):
    return f"/repair-orders/{c['ro']}/receive", {"lines": [{"roll_id": r, "qty_out": q, "grade": "A", "dye_lot": "DL-BARU"} for r, q in zip(c["roll"], (50, 37, 0))]}


# P1-A (RP1) — ongkos perbaikan di mitra: tagihannya, faktur mitranya, dan dokumen lama yang hutangnya belum bertagihan
def siap_faktur_perbaikan(mdb, w):
    c = yield from siap_perbaikan("perbaikan", True)(mdb, w)
    yield ("PUT", "/config/values", {"items": [{"key": "makloon.toleransi_selisih_faktur_pct", "value": 1, "scope_type": "entity", "scope_id": KSC, "reason": ALASAN}]})
    yield ("POST", *_terima_perbaikan(c))
    return c


def siap_perbaikan_lama(mdb, w):
    """Hasil diterima oleh aturan lama: jurnalnya langsung ke Hutang Usaha, tanpa tagihan."""
    c = yield from siap_perbaikan("perbaikan", True)(mdb, w)
    yield ("POST", *_terima_perbaikan(c))
    mdb.vendor_bills.delete_many({"repair_order_id": c["ro"]})
    mdb.repair_orders.update_one({"id": c["ro"]}, {"$unset": {"service_bill_id": "", "service_invoice_status": ""}})
    mdb.journal_entries.update_one({"source_type": "repair_order", "source_id": c["ro"], "lines.account_code": "2-1150"},
                                   {"$set": {"lines.$.account_code": "2-1100"}, "$unset": {"ref": ""}})
    return c


def _cocokkan_perbaikan(c):
    return f"/repair-orders/{c['ro']}/service-invoice", {"supplier_invoice_no": "INV-" + c["ro"], "net_amount": 90_600, "ppn_amount": 9_900}


# ── Pesanan khusus: kode barang, harga terkunci, dan pesanan penjualannya ──
def siap_khusus(**ubah):
    def siap(mdb, w):
        c = yield from siap_po_khusus(mdb, w)
        alamat = {"id": uid("adr"), "label": "Toko", "address": "Jalan Uji 1", "city": "Kota Bandung", "is_default": True}
        mdb.customers.update_one({"id": w["cus"]}, {"$set": {"shipping_addresses": [alamat]}})
        mdb.products.update_one({"id": c["v"]}, {"$set": {"price": 25_000, "source_special_order_id": "", "is_custom": False}})
        mdb.special_orders.update_one({"id": c["od"]}, {"$set": {"shipping_address": alamat, "created_by": "uji", **ubah}})
        return c
    return siap


def lihat_khusus(mdb, c):
    od = mdb.special_orders.find_one({"id": c["od"]})
    so = list(mdb.sales_orders.find({"source_special_order_id": c["od"]}))
    baru = list(mdb.products.find({"source_special_order_id": c["od"]}))
    p = mdb.products.find_one({"id": c["v"]})
    return {"od": (od["status"], kunci(od), od["price_locked"], (od.get("pricing") or {}).get("sku_synced"), od.get("shipping_error") or "",
                   od.get("linked_sales_order_id") in [s["id"] for s in so], od.get("linked_product_id") in [c["v"], *(x["id"] for x in baru)]),
            "so": [(s["status"], [(i["quantity"], i["price"]) for i in s["items"]]) for s in so], "barang": [(x["name"], x["status"]) for x in baru],
            "harga": (p["price"], p.get("exclusive_customer_id") == c["w"]["cus"]),
            "jejak": mdb.audit_logs.count_documents({"action": "special_order_converted_to_so", "entity_id": c["od"]})}


def lihat_harga_khusus(mdb, c):
    """Pesanan penjualannya lahir sesudah harga terkunci; yang terputus di antaranya dilahirkan orang lewat "Ubah ke Pesanan Penjualan"."""
    x = lihat_khusus(mdb, c)
    return {"od": x["od"][:4], "harga": x["harga"], "so": len(x["so"]) < 2}


# ── Perubahan rekening yang diputus orang kedua ──
def siap_rekening(aksi):
    def siap(mdb, w):
        lama = mdb.bank_accounts.find_one({"id": w["BANK"]})
        no, pm = uid("rek"), {k: lama.get(k) for k in ("purposes", "payment_method_codes")}
        c = {"ch": uid("bac"), "no": no, "rek": ""}
        if aksi == "ubah":
            baru = (yield ("POST", "/bank-accounts", {"name": f"Uji {no}", "account_type": "bank", "cash_type": "kas_besar", "bank_name": "BCA",
                                                          "account_number": no, "entity_id": KSC, "opening_balance": 1_000_000}))
            c["rek"] = baru["id"]
            isi = {"holder_name": (baru["holder_name"], "PT Uji Baru"), "opening_balance": (1_000_000, 1_500_000)}
        else:
            isi = {k: (None, v) for k, v in {
                "name": f"Uji {no}", "account_type": "bank", "cash_type": "kas_besar", "bank_name": "BCA", "account_number": no, "entity_id": KSC, "currency": "IDR",
                "opening_balance": 1_000_000, "note": "", "gl_account_code": "", "dana_tetap": 0, "location_id": "", "holder_name": "PT Uji",
                "default_receiving_methods": [], "show_on_documents": False, **pm}.items()}
        mdb.bank_account_changes.insert_one({
            "id": c["ch"], "entity_id": KSC, "entity_name": "KSC", "account_id": c["rek"], "account_name": f"Uji {no}", "action": aksi, "reason": ALASAN,
            "changes": [{"field": k, "from": a, "to": b} for k, (a, b) in isi.items()], "payload": {k: b for k, (_a, b) in isi.items()}, "status": "menunggu",
            "requested_by": "Orang Lain", "requested_by_id": LAIN, "decided_by": "", "decided_by_id": "", "decision_note": "", "created_at": kini(), "decided_at": ""})
        return c
    return siap


def lihat_rekening(mdb, c):
    ch = mdb.bank_account_changes.find_one({"id": c["ch"]})
    rek = list(mdb.bank_accounts.find({"account_number": c["no"]}))
    return {"ajuan": (ch["status"], kunci(ch), bool(ch["decided_by"]), ch["account_id"] in [r["id"] for r in rek]),
            "rekening": [(r["holder_name"], r["opening_balance"], kunci(r)) for r in rek], "je": uang(mdb, [r["id"] for r in rek])["je"]}


def _setujui(c):
    return f"/bank-account-changes/{c['ch']}/decision", {"decision": "approve", "note": ""}


S = {
    "od_buat_sku": (siap_khusus(linked_product_id="", request_types=[]), lambda c: (f"/special-orders/{c['od']}/create-sku", {}), lihat_khusus),
    "od_jadi_so": (siap_khusus(), lambda c: (f"/special-orders/{c['od']}/convert-to-so", {}), lihat_khusus),
    "od_kunci_harga": (siap_khusus(price_locked=False, pricing={}), lambda c: (f"/special-orders/{c['od']}/lock-price", {
        "unit_price": 27_000, "margin_pct": 20}), lihat_harga_khusus),
    "rekening_ubah": (siap_rekening("ubah"), _setujui, lihat_rekening),
    "rekening_buat": (siap_rekening("buat"), _setujui, lihat_rekening),
    "perbaikan_terima": (siap_perbaikan("perbaikan"), _terima_perbaikan, lihat_perbaikan),
    "celup_ulang_terima": (siap_perbaikan("celup_ulang"), _terima_perbaikan, lihat_perbaikan),
    "perbaikan_mitra_terima": (siap_perbaikan("perbaikan", True), _terima_perbaikan, lihat_perbaikan),
    "perbaikan_faktur": (siap_faktur_perbaikan, _cocokkan_perbaikan, lihat_perbaikan),
    "perbaikan_tagihan_lama": (siap_perbaikan_lama, lambda c: (f"/repair-orders/{c['ro']}/service-bill", {}), lihat_perbaikan),
    "spk_batal": (siap_spk_batal, lambda c: (f"/makloon-orders/{c['mko']}/cancel", {"reason": ALASAN}), lihat_spk),
    "bahan_kembali": (siap_bahan_mitra, lambda c: (_langkah(c, "return-material"), {
        "reason": ALASAN, "roll_ids": c["roll"][1:2], "partial": [{"roll_id": c["roll"][0], "qty": 30}]}, "bk" + c["mko"]), lihat_spk),
    "bahan_kembali_semua": (siap_bahan_mitra, lambda c: (_langkah(c, "return-material"), {"reason": ALASAN}), lihat_spk),
    "susut_ringan": (siap_bahan_mitra, lambda c: (_langkah(c, "material-loss"), {
        "reason": ALASAN, "partial": [{"roll_id": c["roll"][0], "qty": 12}, {"roll_id": c["roll"][1], "qty": 5}]}, "sr" + c["mko"]), lihat_spk),
    "susut_diajukan": (siap_bahan_mitra, lambda c: (_langkah(c, "material-loss"), {
        "reason": ALASAN, "roll_ids": c["roll"][2:], "partial": [{"roll_id": c["roll"][0], "qty": 50}]}, "sd" + c["mko"]), lihat_spk),
    **{f"susut_{k}": (siap_susut_putus(k), lambda c: (_langkah(c, f"material-loss/{c['loss']}/decide"), {
        "approve": True, "settle": c["cara"], "bill_id": c["bill"] if c["cara"] == "potong_bon" else ""}), lihat_spk) for k in ("potong_bon", "tagih_ganti")},
    "po_ubah_ditolak": (siap_ubah_ditolak, _tolak, lihat_po),
    "po_ditolak_ditutup": (siap_belum_berlaku(60), _tolak, lihat_po),
    "po_ditolak": (siap_belum_berlaku(0), _tolak, lihat_po),
    "po_lanjut_ditolak": (siap_telanjur_ditolak, lambda c: (f"/purchase-orders/{c['po']}/lanjutkan-ditolak", {}), lihat_po),
    "po_tutup_kurang": (siap_diterima_sebagian, lambda c: (f"/purchase-orders/{c['po']}/close", {"reason": ALASAN}), lihat_po),
    "po_batal": (_po_dari_pr, lambda c: (f"/purchase-orders/{c['po']}/cancel", {}), lihat_po),
}
