"""PP-12 — satu faktur pemasok dicatat lewat setiap pintunya, dengan data seminimal mungkin.

`PINTU` = nama pintu → fungsi `catat(dunia, faktur)`; `faktur` = {nomor, tanggal, jatuh_tempo, dpp, ppn, pihak}. Hasilnya `(jawaban, id tagihan)`;
jawaban terakhir = langkah yang menjadikannya hutang (atau yang menolaknya). `hutang(db, bill_id)` membaca akibatnya di buku besar."""
import uuid
from typing import Any, Dict, Tuple

from core_utils import now_iso

KSC, KANDA = "ent_ksc", "ent_kanda"
HUTANG, HUTANG_BIAYA, PPN_IN, GRIR = "2-1100", "2-1300", "1-1500", "2-1150"


def uid(awalan: str) -> str:
    return f"{awalan}_pp12_{uuid.uuid4().hex[:8]}"


def hari(n: int = 0) -> str:
    from datetime import date, timedelta

    from services.book_date import tanggal_buku
    return (date.fromisoformat(tanggal_buku()) + timedelta(days=n)).isoformat()


async def dunia(klien, db, akun, sesi, kepala_admin, ent: str = KSC) -> Dict[str, Any]:
    """Pemasok barang, vendor biaya, mitra, termin 30 hari, dan dua akun manajer di satu PT."""
    from services import config_resolver as resolver
    from services import gl_service as gl
    await gl.seed_default_coa()
    await resolver.set_value("tagihan_biaya.aktif", True, scope_type="entity", scope_id=ent, reason="uji PP-12", actor="uji")
    d = {"klien": klien, "db": db, "ent": ent, "pid": uid("prd"), "wid": uid("wh"), "sup": uid("sup"), "ven": uid("ven"), "mak": uid("mak"),
         "termin": uid("T").upper()}
    await db.payment_terms.insert_one({"id": uid("pt"), "code": d["termin"], "name": "Uji 30 hari", "type": "credit", "net_days": 30, "is_active": True,
                                       "entity_id": None})
    await db.products.insert_one({"id": d["pid"], "name": "Kain Uji PP-12", "sku": d["pid"].upper(), "base_unit": "meter", "harga_pokok": 10_000,
                                  "is_active": True})
    await db.warehouses.insert_one({"id": d["wid"], "name": "Gudang PP-12", "entity_id": ent, "is_active": True})
    dasar = {"status": "active", "is_active": True, "payment_term_code": d["termin"], "npwp": "01.234.567.8-999.000", "created_at": now_iso()}
    await db.suppliers.insert_one({"id": d["sup"], "name": "Pemasok PP-12", "entity_id": ent, **dasar})
    await db.suppliers.insert_one({"id": d["ven"], "name": "Vendor PP-12", "entity_id": "all", "vendor_kind": "non_produk", **dasar})
    await db.makloons.insert_one({"id": d["mak"], "name": "Pencelup PP-12", "entity_id": ent, "status": "active", **dasar})
    await db.mkt_campaigns.insert_one({"id": uid("cmp"), "name": "Kampanye PP-12", "entity_id": ent, "status": "active", "budget": 0, "kode": d["pid"],
                                       "created_at": now_iso()})
    d["kampanye"] = (await db.mkt_campaigns.find_one({"kode": d["pid"]}))["id"]
    d["a"], d["b"] = [await sesi(await akun("admin", entitas=[ent]), entitas=ent) for _ in range(2)] if ent != KSC else \
        [await sesi(await akun("admin")) for _ in range(2)]
    return d


async def po(d: Dict[str, Any], *, qty=1000.0, harga=10_000.0, diterima=None, diskon=0.0, diskon_pesanan=0.0, termasuk_ppn=False, tax_mode="",
             supplier=None, ent=None, unit="meter", **lain) -> Dict[str, Any]:
    """PO disetujui, `diterima` (bawaan seluruhnya), dihitung pembuat harga yang sama dengan PO sungguhan; jurnal terimanya ikut terbit."""
    from services import gl_service as gl
    from services.config_service import compute_order_pricing
    from services.po_pricing import po_line_net_unit_price
    ent = ent or d["ent"]
    h = await compute_order_pricing([{"product_id": d["pid"], "quantity": qty, "price": harga, "discount_percent": diskon}], ent, diskon_pesanan,
                                    cfg_section="purchasing", tax_override=tax_mode, ppn_mode_override="included" if termasuk_ppn else "excluded")
    diterima = qty if diterima is None else diterima
    pid = uid("po")
    p = {"id": pid, "po_number": f"PO/PP12/{pid[-6:]}", "entity_id": ent, "status": "approved", "supplier_id": supplier or d["sup"],
         "supplier_name": "Pemasok PP-12", "warehouse_id": d["wid"], "tax_mode": tax_mode, "ppn_mode": h["ppn_mode"], "ppn_amount": h["ppn_amount"],
         "order_discount_percent": h["order_discount_percent"], "grand_total": h["grand_total"], "total_amount": h["total_amount"],
         "net_subtotal": h["net_subtotal"], "nilai_tanpa_ppn": True,   # PO sejak PP-07; PO lama dikirim lewat `**lain`
         "items": [{**h["items"][0], "line_id": "L1", "sku": d["pid"].upper(), "product_name": "Kain Uji PP-12", "unit": unit, "received_qty": diterima}],
         "created_at": now_iso(), **lain}
    await d["db"].purchase_orders.insert_one(dict(p))
    if diterima:
        tid = uid("tsk")
        await d["db"].wms_tasks.insert_one({"id": tid, "flow_type": "inbound", "status": "completed", "po_id": pid, "entity_id": ent, "created_at": now_iso()})
        await gl.post_goods_receipt(task_id=tid, entity_id=ent, amount=round(diterima * po_line_net_unit_price(p, line_id="L1"), 2), label=p["po_number"], po_id=pid)
    return p


async def kirim_po(d, f, p=None, **lain) -> Tuple[Any, str]:
    bulat = f["dpp"] % 10_000 == 0
    p = p or await po(d, qty=f["dpp"] / 10_000 if bulat else 1, harga=10_000 if bulat else f["dpp"], supplier=f.get("pihak"))
    q = p["items"][0]["quantity"]
    r = await d["klien"].post("/api/vendor-bills", headers=d["a"], json={
        "po_id": p["id"], "supplier_invoice_no": f["nomor"], "bill_date": f["tanggal"], "due_date": f.get("jatuh_tempo") or "", "submit_now": True,
        "tax_mode": "ppn" if f["ppn"] else "non_ppn", "ppn_amount": f["ppn"] or None,
        "items": [{"product_id": d["pid"], "billed_qty": q, "price": f.get("harga") or p["items"][0]["price"]}], **lain})
    return r, r.json().get("id", "") if r.status_code == 200 else ""


async def spk(d, nilai: float, *, mitra=None) -> Tuple[str, str]:
    """Order makloon yang hasilnya sudah diterima dan tagihan jasanya menunggu faktur; rollnya masih di gudang."""
    from services import posting_registry as preg
    db, mko, bill, roll = d["db"], uid("mko"), uid("vb"), uid("roll")
    mk = mitra or d["mak"]
    await db.vendor_bills.insert_one({"id": bill, "bill_number": bill.upper(), "bill_type": "makloon_service", "entity_id": d["ent"], "status": "awaiting_invoice",
                                      "ap_mode": "saat_faktur", "net_amount": nilai, "grand_total": nilai, "ppn_amount": 0.0, "amount_paid": 0.0,
                                      "makloon_order_id": mko, "makloon_id": mk, "supplier_id": mk, "supplier_name": "Pencelup", "step_seq": 1,
                                      "supplier_invoice_no": "", "bill_date": hari(-20), "created_at": now_iso()})
    await db.inventory_rolls.insert_one({"id": roll, "roll_no": roll[-6:], "product_id": d["pid"], "status": "available", "length_initial": 100.0,
                                         "length_remaining": 100.0, "unit_cost": 200_000.0, "base_unit_cost": 200_000.0, "unit": "meter",
                                         "owner_entity_id": d["ent"], "warehouse_id": d["wid"]})
    langkah = {"seq": 1, "status": "received", "makloon_id": mk, "makloon_name": "Pencelup", "service_bill_id": bill, "service_invoice_status": "menunggu_faktur",
               "material_value": 1_000_000.0, "output_value": nilai + 1_000_000.0, "byproduct_value": 0.0, "lots": [{"roll_id": roll, "length": 100.0}]}
    await db.makloon_orders.insert_one({"id": mko, "mko_number": mko.upper(), "entity_id": d["ent"], "status": "completed", "steps": [langkah], "timeline": [],
                                        "created_at": now_iso()})
    jr = await preg.durable_makloon_step(await db.makloon_orders.find_one({"id": mko}, {"_id": 0}), 1)
    assert jr["gl_status"] == "posted", jr
    return mko, bill


async def cocokkan(d, f, mko=None, bill="") -> Tuple[Any, str]:
    if not mko:
        mko, bill = await spk(d, f.get("diterima") or f["dpp"], mitra=f.get("pihak"))
    r = await d["klien"].post(f"/api/makloon-orders/{mko}/steps/1/service-invoice", headers=d["a"], json={
        "supplier_invoice_no": f["nomor"], "invoice_date": f["tanggal"], "net_amount": f["dpp"], "ppn_amount": f["ppn"], "alasan": f.get("alasan", "")})
    return r, bill if r.status_code == 200 else ""


async def biaya(d, f) -> Tuple[Any, str]:
    k = d["klien"]
    r = await k.post("/api/expense-bills", headers=d["a"], json={
        "vendor_id": f.get("pihak") or d["ven"], "supplier_invoice_no": f["nomor"], "bill_date": f["tanggal"], "due_date": f.get("jatuh_tempo") or "",
        "tax_mode": "ppn" if f["ppn"] else "non_ppn", "ppn_amount": f["ppn"],
        "lines": [{"description": "Uji PP-12", "expense_account_code": "6-4100", "amount": f["dpp"]}]})
    if r.status_code != 200:
        return r, ""
    bid = r.json()["id"]
    r = await k.post(f"/api/vendor-bills/{bid}/submit", headers=d["a"], json={})
    if r.status_code == 200 and r.json()["status"] == "pending_approval":
        r = await k.post(f"/api/vendor-bills/{bid}/approve", headers=d["b"], json={})
    return r, bid


async def kampanye(d, f) -> Tuple[Any, str]:
    k = d["klien"]
    r = await k.post(f"/api/marketing/campaigns/{d['kampanye']}/vendor-bills", headers=d["a"], json={
        "supplier_id": f.get("pihak") or d["ven"], "supplier_invoice_no": f["nomor"], "bill_date": f["tanggal"], "due_date": f.get("jatuh_tempo") or "",
        "description": "Iklan uji PP-12", "amount": f["dpp"], "ppn_amount": f["ppn"]})
    if r.status_code != 200:
        return r, ""
    bid = r.json()["id"]
    return await k.post(f"/api/vendor-bills/{bid}/approve", headers=d["b"], json={}), bid


async def biaya_masuk(d, f) -> Tuple[Any, str]:
    k, p = d["klien"], await po(d, qty=10)
    await d["db"].inventory_rolls.insert_one({"id": uid("roll"), "roll_no": uid("LC"), "product_id": d["pid"], "status": "available", "length_initial": 100.0,
                                              "length_remaining": 100.0, "unit_cost": 10_000.0, "base_unit_cost": 10_000.0, "unit": "meter",
                                              "owner_entity_id": d["ent"], "warehouse_id": d["wid"], "acquired": {"ref_id": p["id"]}})
    r = await k.post("/api/landed-costs", headers=d["a"], json={
        "po_ids": [p["id"]], "supplier_id": f.get("pihak") or d["ven"], "supplier_invoice_no": f["nomor"], "voucher_date": f["tanggal"],
        "due_date": f.get("jatuh_tempo") or "", "ppn_amount": f["ppn"], "submit_now": True, "cost_lines": [{"category": "freight", "amount": f["dpp"]}]})
    if r.status_code != 200:
        return r, ""
    vid = r.json()["id"]
    return await k.post(f"/api/landed-costs/{vid}/approve", headers=d["b"], json={}), vid


PINTU = {"tagihan dari PO": kirim_po, "faktur jasa makloon": cocokkan, "tagihan biaya": biaya, "tagihan kampanye": kampanye, "biaya masuk": biaya_masuk}


async def dokumen(db, bid: str) -> Dict[str, Any]:
    return await db.vendor_bills.find_one({"id": bid}, {"_id": 0}) or await db.landed_cost_vouchers.find_one({"id": bid}, {"_id": 0})


async def hutang(db, bid: str) -> Dict[str, float]:
    """Akibat tagihan di buku besar: hutang (kredit), PPN masukan (debit), dan lawannya (nilai sebelum PPN)."""
    out = {"hutang": 0.0, "ppn": 0.0, "lawan": 0.0}
    async for je in db.journal_entries.find({"source_id": bid, "status": {"$ne": "void"},
                                             "source_type": {"$in": ["vendor_bill", "subcon_service_invoice", "subcon_invoice_variance", "landed_cost"]}}):
        for ln in je["lines"]:
            n = round(float(ln.get("debit") or 0) - float(ln.get("credit") or 0), 2)
            k = "ppn" if ln["account_code"] == PPN_IN else "hutang" if ln["account_code"].startswith("2-1") and ln["account_code"] != GRIR else "lawan"
            out[k] = round(out[k] + (-n if k == "hutang" else n), 2)
    return out
