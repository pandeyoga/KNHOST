"""Tanya KN F2.1 — eksekusi 6 tool (Lampiran C). Semua baca-saja, identitas pengguna asli.

Hasil setiap tool/bagian disimpan di `ai_results` (result_id) sehingga grafik/tabel/unduhan
mengambil angka dari server, bukan dari teks model.
"""
from __future__ import annotations

import asyncio
import difflib
import uuid
from dataclasses import replace
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional

from db import db
from core_utils import strip_cost_fields
from dependencies import audit
from services import analytics_catalog as cat
from services import analytics_engine as engine
from services.analytics_time import now_wib, period_from_args
from services import report_basis as _rb
from services.sales_ownership import apply_scope, assert_may_open

Q_DEFAULT = {"group_by": [], "time_grain": None, "compare": "none", "filters": [],
             "sort": {"by": None, "direction": "desc"}, "limit": None, "include_samples": False,
             "entity_scope": "active"}


def _col(key, label, unit="", typ="metric"):
    return {"key": key, "label": label, "type": typ, "unit": unit}


def _txt(key, label):
    return _col(key, label, "", "dimension")


async def _save(title: str, columns, rows, user, session_id, tool, args, *, period=None, warnings=None,
                definition="", totals=None, denied=None, tampil=cat.ROW_RETURN_LIMIT) -> Dict[str, Any]:
    """`rows` = SEMUA baris hasil (yang dihitung `row_count`); `tampil` = berapa yang ikut di jawaban. Yang terpotong disebut di
    `warnings`, supaya angka yang diucapkan bukan jumlah baris yang kebetulan tampil (PP-05)."""
    tampil = max(1, min(tampil, cat.ROW_RETURN_LIMIT))
    if len(rows) > tampil:
        warnings = [*(warnings or []), f"Yang ditampilkan {tampil} dari {len(rows)} baris; jumlah dan urutannya dihitung dari semuanya."
                    + (f" Unduhannya memuat {cat.ROW_STORE_LIMIT} baris pertama." if len(rows) > cat.ROW_STORE_LIMIT else "")]
    res = {"result_id": "r_" + uuid.uuid4().hex[:10], "title": title, "definition": definition,
           "period": period, "entity_scope": None, "columns": columns, "rows": rows[:tampil],
           "totals": totals or {}, "compare": None, "row_count": len(rows),
           "truncated": len(rows) > tampil, "warnings": warnings or [], "denied": denied or [],
           "source": cat.CATALOG_VERSION}
    await engine.save_result(res, rows, tool, args, user, session_id)
    return res


# ── list_records ─────────────────────────────────────────────────────────────
_FILTER_FIELDS: Dict[str, Dict[str, str]] = {
    "sales_orders": {"customer": "customer_id", "payment_status": "payment_status", "order_status": "status",
                     "entity": "entity_id", "warehouse": "warehouse_id"},
    "purchase_orders": {"supplier": "supplier_id", "entity": "entity_id", "order_status": "status"},
    "ar_receipts": {"customer": "customer_id", "entity": "entity_id"},
    "customers": {"customer": "id", "customer_city": "city", "customer_segment": "segment"},
    "shipments": {"customer": "customer_id", "entity": "entity_id", "warehouse": "warehouse_id"},
    "credit_notes": {"customer": "customer_id", "entity": "entity_id"},
    "goods_receipts": {"supplier": "supplier_id", "entity": "entity_id", "warehouse": "warehouse_id"},
    "inventory_rolls": {"product": "product_id", "grade": "grade", "dye_lot": "dye_lot",
                        "warehouse": "warehouse_id", "line_code": "line_code", "unit": "unit"},
}

#: Kolom roll yang dipakai daftar Tanya KN: gudang besar puluhan ribu roll dibaca utuh, jadi tidak seluruh isinya.
_KOLOM_ROLL = {"_id": 0, **dict.fromkeys(("roll_no", "product_id", "dye_lot", "grade", "length_remaining", "unit", "acquired.date", "created_at",
                                          "owner_entity_id", "warehouse_id"), 1)}


async def _ar_orders(sc: engine.Scope, overdue_only: bool, limit: int,
                     cfilter: Optional[Dict[str, Any]] = None, with_id: bool = False) -> List[Dict[str, Any]]:
    """PLG-AKHIR (I5, R-T14d) — pesanan hidup & belum lunas di PT PESANAN `sc.entity_ids` (pelanggan dipilih lewat
    pesanannya di PT itu; dulu pelanggan per PT pengelola dan pesanan semua PT); asisten sales (`sales_only`) = aturan
    tagih O1-6 yang sama dengan daftar tagih (`customer_service.pesanan_tagih`: pesanan yang ia tagih atau ikut lihat).
    `cfilter` = saringan pelanggan. Kursor tanpa batas (RP-01; dulu `.to_list(20000)`). `with_id` → + `customer_id`,
    `penanggung_jawab_id` (penagih pesanan)."""
    from services.customer_service import pesanan_tagih
    orders, custs, penilai, _peran = await pesanan_tagih([sc.sales_only] if sc.sales_only else None,
                                                         entity_ids=sc.entity_ids)
    if cfilter:
        ids, boleh = sorted(custs), set()
        for i in range(0, len(ids), _rb.KELOMPOK):
            boleh |= {c["id"] async for c in db.customers.find({"$and": [{"id": {"$in": ids[i:i + _rb.KELOMPOK]}},
                                                                         cfilter]}, {"_id": 0, "id": 1})}
        orders = [o for o in orders if o.get("customer_id") in boleh]
    out = []
    # PK-41 (RP-03) — jatuh tempo per surat jalan (`report_basis.baris_tagihan`): jatuh tempo = baris terkirim tertua yang
    # masih bersisa, telat = telat terlama; bagian belum dikirim belum jatuh tempo.
    lines_by_order = await _rb.baris_tagihan(orders, custs, per=_rb.tanggal_buku())
    for o in orders:
        rows = lines_by_order.get(o.get("id"))
        if not rows:
            continue
        sm = _rb.ringkas_baris(rows)
        late = sm["max_days"] if sm["due_date"] else 0
        if overdue_only and late <= 0:
            continue
        row = {"number": o.get("number"), "customer": o.get("customer_name"),
               "due_date": sm["due_date"] or "belum dikirim",
               "days_overdue": max(late, 0), "outstanding": sm["total"], "payment_status": o.get("payment_status")}
        if with_id:   # PLG-T7 — pembaca internal menggabung per id pelanggan, bukan nama (nama toko bisa berganti)
            row.update(customer_id=o.get("customer_id"), penanggung_jawab_id=penilai.penanggung_jawab(o))
        out.append(row)
    return out


async def kota_pelanggan(nilai: List[Any]) -> List[str]:
    """Semua tulisan kota di data pelanggan yang berarti kota yang sama ("Surabaya" → "Surabaya", "Kota Surabaya")."""
    from services.kota import kunci_kota
    cari = {kunci_kota(v) for v in nilai}
    return sorted({k for k in await db.customers.distinct("city") if k and kunci_kota(k) in cari} | {str(v) for v in nilai})


async def list_records(args, user, ctx, session_id=None) -> Dict[str, Any]:
    rt = args.get("record_type")
    sc = await engine.build_scope(user, ctx)
    filters = [f for f in (args.get("filters") or []) if f.get("values")]
    kota = {i: await kota_pelanggan(f["values"]) for i, f in enumerate(filters) if f.get("dimension") == "customer_city"}
    used: set = set()

    def _fq(coll: str) -> Dict[str, Any]:
        """KN-E37 — terapkan `filters` ke kueri; dimensi yang tidak didukung ditolak jujur."""
        fields = _FILTER_FIELDS.get(coll, {})
        out: Dict[str, Any] = {}
        for i, f in enumerate(filters):
            fld = fields.get(f["dimension"])
            if not fld:
                continue
            used.add(f["dimension"])
            out[fld] = {"$nin" if f.get("op") == "not_in" else "$in": list(kota.get(i) or f["values"])}
        return out

    # PP-05 (PG-1220) — semua daftar di bawah dibaca UTUH lalu diurutkan; `limit` hanya memotong yang ditampilkan (`_save`), dan
    # jawabannya menyebut jumlah semuanya. Dulu yang dihitung dan diurutkan hanya 20 baris terbaru.
    limit = max(1, min(int(args.get("limit") or 20), cat.ROW_RETURN_LIMIT))
    p = period_from_args(args["period"]) if args.get("period") else None
    if rt in ("stock_rolls", "slow_stock", "shipments", "goods_receipts"):   # T-41 — menyebut gudang = menurut gudang, bukan PT
        from services.lingkup_gudang import pt_gudang_disebut
        sc = replace(sc, entity_ids=await pt_gudang_disebut(ctx, user, filters) or sc.entity_ids)
    ents = {"$in": sc.entity_ids}
    pt_pemilik = {e["id"]: e.get("short_name") or e.get("legal_name") or "" async for e in db.business_entities.find(
        {"id": ents}, {"_id": 0, "id": 1, "short_name": 1, "legal_name": 1})} if len(sc.entity_ids) > 1 else {}
    kol_pt = [_txt("pt", "PT pemilik")] if pt_pemilik else []
    rows: List[Dict[str, Any]] = []
    cols: List[Dict[str, Any]] = []
    title = rt
    perm = {"ar_open_items": ("order", "view"), "overdue_invoices": ("order", "view"), "customer_payments": ("ar_receipt", "view"),
            "purchase_orders": ("purchase_order", "view"), "overdue_purchase_orders": ("purchase_order", "view"),
            "vendor_bills_due": ("vendor_bill", "view"), "incoming_goods": ("purchase_order", "view"),
            "goods_receipts": ("goods_receipt", "view"), "shipments": ("order", "view"), "stock_rolls": ("inventory", "view"),
            "low_stock": ("inventory", "view"), "slow_stock": ("inventory", "view"),
            "makloon_orders": ("makloon_order", "view"),
            "makloon_perkiraan": ("makloon_estimate", "view"), "stok_barang": ("product", "view")}.get(rt, ("order", "view"))
    # G4-C R1 (I8-2) — tagihan jatuh tempo: salah satu izin lihat jenis hutang; baris disaring per jenis yang terlihat.
    perms = (perm, ("expense_bill", "view")) if rt == "vendor_bills_due" else (perm,)
    if not await sc.allowed(perms):
        raise engine.AnalyticsError("Daftar ini tidak tersedia untuk peran Anda.")
    if rt in ("sales_orders", "open_orders"):
        from services.definisi_penjualan import nilai_pesanan, saring_pesanan   # G5-A — sama dengan metrik Pesanan
        q: Dict[str, Any] = saring_pesanan({"entity_id": ents})
        if rt == "open_orders":   # daftar kerja, bukan angka penjualan: sample dan pengganti retur juga harus dikirim
            q = {"entity_id": ents, "status": {"$in": ["confirmed", "approved", "reserved", "waiting_stock", "partially_shipped"]}}
        if p:
            q["created_at"] = p.mongo_range()
        q.update(_fq("sales_orders"))
        q = apply_scope(q, user)
        async for o in db.sales_orders.find(q, {"_id": 0, "number": 1, "customer_name": 1, "status": 1, "created_at": 1,
                                                "grand_total": 1, "total_amount": 1, "ppn_amount": 1, "payment_status": 1}).sort("created_at", -1):
            rows.append({"number": o.get("number"), "customer": o.get("customer_name"), "status": o.get("status"),
                         "date": str(o.get("created_at"))[:10], "net_sales": nilai_pesanan(o),
                         "payment_status": o.get("payment_status")})
        cols = [_txt("number", "Nomor"), _txt("customer", "Pelanggan"), _txt("status", "Status"), _txt("date", "Tanggal"),
                _col("net_sales", "Nilai bersih", "idr"), _txt("payment_status", "Status bayar")]
        title = "Pesanan terbuka" if rt == "open_orders" else "Pesanan penjualan"
    elif rt in ("ar_open_items", "overdue_invoices"):
        rows = await _ar_orders(sc, rt == "overdue_invoices", limit, _fq("customers"))
        cols = [_txt("number", "Nomor SO"), _txt("customer", "Pelanggan"), _txt("due_date", "Jatuh tempo"),
                _col("days_overdue", "Hari terlambat", "count"), _col("outstanding", "Sisa tagihan", "idr")]
        title = "Piutang lewat jatuh tempo" if rt == "overdue_invoices" else "Piutang terbuka"
    elif rt == "inactive_customers":
        # PLB-T11 — SATU hitungan "tanpa belanja" (`customer_dormancy`, lewat `customer_movement.toko_tanpa_belanja`):
        # `days` kosong = batas hari PT-nya (pengaturan `pelanggan.hari_tanpa_belanja`, patokan = belanja terakhir lintas
        # PT atau tanggal toko diserahkan, tunda "pertahankan"); `days` diisi = ambang yang diminta. Saringan `sales_person`
        # = pemegang toko (id atau nama). Hanya toko aktif, bukan walk-in bersama.
        from services.customer_movement import toko_tanpa_belanja
        days = int(args.get("days") or 0) or None
        pegang = {str(v) for f in filters if f.get("dimension") == "sales_person" and f.get("op") != "not_in"
                  for v in f["values"]}
        if pegang:
            used.add("sales_person")
        cq: Dict[str, Any] = {"entity_id": ents, **_fq("customers")}
        boleh = None
        if cq.keys() - {"entity_id"}:   # saringan toko lain (pelanggan, kota, segmen): id toko yang lolos
            boleh = {c["id"] async for c in db.customers.find(cq, {"_id": 0, "id": 1})}
        for t in await toko_tanpa_belanja(sc.entity_ids, hari_ini=now_wib().date().isoformat(), days=days,
                                          sales_id=sc.sales_only or ""):
            if boleh is not None and t["customer_id"] not in boleh:
                continue
            if pegang and not ({t["sales_id"], t["sales_name"]} & pegang):
                continue
            rows.append({"customer": t["name"], "city": t["city"], "sales": t["sales_name"] or "—",
                         "last_order": t["last_order_at"] or "—", "days": t["hari"]})
        cols = [_txt("customer", "Pelanggan"), _txt("city", "Kota"), _txt("sales", "Sales"),
                _txt("last_order", "Belanja terakhir"), _col("days", "Hari tanpa belanja", "count")]
        title = f"Pelanggan tanpa belanja ≥ {days} hari" if days else "Pelanggan tanpa belanja melewati batas hari PT"
    elif rt in ("purchase_orders", "overdue_purchase_orders", "incoming_goods"):
        q = {"entity_id": ents, "status": {"$nin": list(cat.PO_DEAD)}, **_fq("purchase_orders")}
        if rt != "purchase_orders":
            q["status"] = {"$in": ["pending", "approved", "receiving", "partially_received", "sent"]}
        today = now_wib().date().isoformat()
        async for po in db.purchase_orders.find(q, {"_id": 0, "po_number": 1, "supplier_name": 1, "status": 1,
                                                     "expected_delivery_date": 1, "grand_total": 1}):
            eta = str(po.get("expected_delivery_date") or "")[:10]
            late = (now_wib().date() - datetime.fromisoformat(eta).date()).days if eta else 0
            if rt == "overdue_purchase_orders" and (not eta or eta >= today):
                continue
            if rt == "incoming_goods" and p and not (eta and p.date_from.isoformat() <= eta <= p.date_to.isoformat()):
                continue
            rows.append({"number": po.get("po_number"), "supplier": po.get("supplier_name"), "status": po.get("status"),
                         "eta": eta or "—", "days_late": max(late, 0), "value": po.get("grand_total")})
        cols = [_txt("number", "Nomor PO"), _txt("supplier", "Supplier"), _txt("status", "Status"), _txt("eta", "Perkiraan datang"),
                _col("days_late", "Hari terlambat", "count"), _col("value", "Nilai", "idr")]
        title = {"purchase_orders": "Purchase order", "overdue_purchase_orders": "PO lewat perkiraan kedatangan",
                 "incoming_goods": "Kedatangan terjadwal"}[rt]
    elif rt == "vendor_bills_due":
        horizon = (now_wib().date() + timedelta(days=int(args.get("days_ahead") or 14))).isoformat()
        from services import vendor_kind as vk
        q_vb = vk.saring_tagihan({"entity_id": ents, "status": {"$nin": ["draft", "cancelled", "void", "paid"]}},
                                 await vk.jenis_terlihat(user))
        async for b in db.vendor_bills.find(q_vb, {"_id": 0}):
            due = str(b.get("due_date") or b.get("bill_date") or "")[:10]
            rem = float(b.get("grand_total") or 0) - float(b.get("amount_paid") or 0)
            if rem > 0.005 and due <= horizon:
                rows.append({"number": b.get("bill_number"), "supplier": b.get("supplier_name"), "due_date": due,
                             "ledger": vk.LABEL_LEDGER[vk.ledger_tagihan(b)], "outstanding": round(rem, 2)})
        cols = [_txt("number", "Nomor tagihan"), _txt("supplier", "Pemasok"), _txt("ledger", "Jenis hutang"),
                _txt("due_date", "Jatuh tempo"), _col("outstanding", "Sisa", "idr")]
        title = "Tagihan jatuh tempo"
    elif rt == "customer_payments":
        q = {"entity_id": ents, "status": "posted", **({"receipt_date": p.mongo_range()} if p else {}),
             **_fq("ar_receipts")}
        if sc.sales_only:
            q["customer_id"] = {"$in": await sc.owned_customers()}
        async for r in db.ar_receipts.find(q, {"_id": 0, "number": 1, "customer_name": 1, "receipt_date": 1, "amount": 1}).sort("receipt_date", -1):
            rows.append({"number": r.get("number"), "customer": r.get("customer_name"), "date": str(r.get("receipt_date"))[:10], "amount": r.get("amount")})
        cols = [_txt("number", "Nomor"), _txt("customer", "Pelanggan"), _txt("date", "Tanggal"), _col("amount", "Jumlah", "idr")]
        title = "Uang masuk pelanggan"
    elif rt in ("shipments",):
        q = {"entity_id": ents, "status": {"$nin": ["cancelled", "void"]},   # G4-A — surat jalan batal bukan pengiriman
             **({"created_at": p.mongo_range()} if p else {}), **_fq("shipments")}
        if sc.sales_only:   # KN-E31 — hanya pengiriman pesanan milik sales
            own = await db.sales_orders.distinct("id", apply_scope({"entity_id": ents}, user))
            q["$or"] = [{"order_id": {"$in": own}}, {"sales_order_id": {"$in": own}}]
        async for s in db.shipments.find(q, {"_id": 0, "rolls": 0, "items": 0}).sort("created_at", -1):
            rows.append({"number": s.get("shipment_no") or s.get("id"),
                         "order": s.get("order_number") or s.get("ref_order_number"),
                         "status": s.get("status"), "date": str(s.get("created_at"))[:10], "pt": pt_pemilik.get(s.get("entity_id"), "")})
        cols = [_txt("number", "Pengiriman"), _txt("order", "Pesanan"), *kol_pt, _txt("status", "Status"), _txt("date", "Tanggal")]
        title = "Pengiriman"
    elif rt in ("stock_rolls", "slow_stock"):
        q = {"owner_entity_id": ents, "status": {"$in": list(cat.PHYSICAL_ROLL_STATUSES)}, **sc.line_q,
             **_fq("inventory_rolls")}
        if rt == "slow_stock":
            q["created_at"] = {"$lt": (datetime.now(timezone.utc) - timedelta(days=90)).isoformat()}
        async for r in db.inventory_rolls.find(q, _KOLOM_ROLL).sort("created_at", 1):
            rows.append({"roll_no": r.get("roll_no"), "product_id": r.get("product_id"), "dye_lot": r.get("dye_lot"),
                         "grade": r.get("grade"), "qty": r.get("length_remaining"), "unit": r.get("unit"),
                         "received": str((r.get("acquired") or {}).get("date") or r.get("created_at"))[:10],
                         "pt": pt_pemilik.get(r.get("owner_entity_id"), "")})
        cols = [_txt("roll_no", "Roll"), _txt("product_id", "Produk"), *kol_pt, _txt("dye_lot", "Dye lot"), _txt("grade", "Grade"),
                _col("qty", "Sisa", "qty"), _txt("unit", "Satuan"), _txt("received", "Diterima")]
        title = "Stok tidak bergerak > 90 hari" if rt == "slow_stock" else "Roll stok"
    elif rt == "low_stock":
        from services import titik_pesan as _tp   # G1-I (X1-12) — titik yang berlaku (barang / bawaan PT), tanpa BS kiloan
        pt = sc.entity_ids[0] if len(sc.entity_ids) == 1 else ""
        bw = await _tp.bawaan(pt)
        prods = {}
        async for p_ in db.products.find({"bs_kiloan": {"$ne": True}, **sc.line_q},   # KN-E42
                                         {"_id": 0, "id": 1, "name": 1, "base_unit": 1, **_tp.KOLOM}):
            titik = _tp.berlaku(p_, bw)[0]
            if titik > 0:
                prods[p_["id"]] = {**p_, "reorder_point": titik}
        from services import stock_availability as _sa   # G2-D — Tersedia yang sama dengan layar stok
        idx = await _sa.available_index(list(prods), sc.entity_ids) if prods else {}
        for pid, avail in (await _sa.available_by_product(idx=idx)).items():
            pr = prods[pid]
            if avail < pr["reorder_point"]:
                rows.append({"product": pr.get("name"), "available": avail, "reorder_point": pr["reorder_point"], "unit": pr.get("base_unit")})
        cols = [_txt("product", "Produk"), _col("available", "Tersedia", "qty"), _col("reorder_point", "Titik pesan ulang", "qty"), _txt("unit", "Satuan")]
        title = "Stok di bawah titik pesan ulang"
    elif rt == "makloon_orders":
        from services import makloon_wip_service as _wip
        from services.book_date import tanggal_buku
        hari = tanggal_buku()
        # Tinjauan akhir G4 M-3 — SPK BATAL yang bahannya masih di mitra (langkah `issued`) ikut, sama dengan layar Stok di
        # Mitra (`STATUS_SPK_DI_MITRA`); dulu `$nin: [completed, cancelled]` melewatkan stok itu.
        mq = {"entity_id": ents, "$or": [{"status": {"$nin": ["completed", "cancelled"]}},
                                         {"status": "cancelled", "steps.status": "issued"}]}
        async for m in db.makloon_orders.find(mq, {"_id": 0, "timeline": 0}):
            # G4-D — posisi (kalimat yang sama dengan layar Stok di Mitra) + tenggat/janji terdekat; tanpa angka uang.
            rows.append({"number": m.get("mko_number"), "material": m.get("material_name"), "status": m.get("status"),
                         "qty": m.get("material_qty"), "unit": m.get("material_unit"),
                         "posisi": _wip.posisi_label(m, hari), "due": _wip.tenggat_terdekat(m)})
        cols = [_txt("number", "Nomor MKO"), _txt("material", "Bahan"), _txt("status", "Status"), _col("qty", "Qty bahan", "qty"), _txt("unit", "Satuan"),
                _txt("posisi", "Posisi"), _txt("due", "Tenggat")]
        title = "Order makloon berjalan & bahan di mitra"
    elif rt == "makloon_perkiraan":
        # G5-D (MK-5, N12 §5.4-4) — "berapa jadi A dari benang/greige A yang ada": fungsi yang SAMA dengan layar Perkiraan
        # Hasil Jadi (`makloon_perkiraan_service.perkiraan_jadi`), tanpa rumus kedua. Qty saja (tanpa Rupiah).
        from services import makloon_perkiraan_service as _mp
        pids = [v for f in filters if f["dimension"] == "product" for v in f["values"]]
        used.add("product")
        if not pids:
            raise engine.AnalyticsError("Sebutkan artikel jadinya: saring dengan produk (cari dulu lewat find_entities).")
        aktif = getattr(ctx, "active_entity_id", "") or ""
        ents = [aktif] if aktif and aktif != "all" else list(sc.entity_ids)
        for eid in ents[:3]:
            for pid in pids[:5]:
                pk = await _mp.perkiraan_jadi(pid, entity_id=eid)
                nama = pk["produk"].get("name") or pid
                if not pk["ready"]:
                    rows.append({"product": nama, "source": "-", "material": "-", "stage": "-", "qty": None, "unit": "",
                                 "factor": None, "estimate": None, "doc": pk["reason"]})
                    continue
                for kunci, label in _mp.SUMBER.items():
                    for b in pk["sumber"][kunci]:
                        rows.append({"product": nama, "source": label, "material": b["name"], "stage": b["tahap"],
                                     "qty": b["qty"], "unit": b["satuan"], "factor": b["faktor"],
                                     "estimate": b["estimasi_jadi"], "doc": b.get("number") or ""})
                rows.append({"product": nama, "source": "Jumlah", "material": "", "stage": "", "qty": None,
                             "unit": pk["produk"].get("satuan") or "", "factor": None,
                             "estimate": pk["total"]["semua"], "doc": ""})
        cols = [_txt("product", "Artikel jadi"), _txt("source", "Sumber"), _txt("material", "Bahan"), _txt("stage", "Tahap"),
                _col("qty", "Qty bahan", "qty"), _txt("unit", "Satuan"), _col("factor", "Faktor ke jadi", "qty"),
                _col("estimate", "Perkiraan jadi", "qty"), _txt("doc", "Dokumen")]
        title = "Perkiraan hasil jadi (stok · di mitra · PO bahan)"
    elif rt == "stok_barang":
        # G5-B (S11) — "berapa yang bisa dipesan, berapa yang akan datang": tiga angka yang SAMA dengan etalase
        # (`stok_sales.tiga_angka`), per kota, lalu tiap kedatangan yang masih bebas.
        from services import stok_sales
        from services.catalog_access import visible_query
        pids = [v for f in filters if f["dimension"] == "product" for v in f["values"]]
        used.add("product")
        if not pids:
            raise engine.AnalyticsError("Sebutkan barangnya: saring dengan produk (cari dulu lewat find_entities).")
        aktif = getattr(ctx, "active_entity_id", "") or ""
        cakup = {"entity_ids": [aktif] if aktif and aktif != "all" else list(sc.entity_ids)}
        async for b in db.products.find(visible_query(user, {"id": {"$in": pids[:10]}, **sc.line_q}),
                                        {"_id": 0, "id": 1, "name": 1, "base_unit": 1}):
            s = await stok_sales.satu_barang(b["id"], cakup)
            sama = {"product": b["name"], "unit": b.get("base_unit") or ""}
            rows.append({**sama, "part": "Jumlah", "available": s["tersedia"]["qty"], "reserved": s["dipesan"]["qty"],
                         "incoming": s["akan_datang"]["qty"], "eta": s["akan_datang"]["perkiraan"], "doc": ""})
            rows += [{**sama, "part": k["nama"], "available": k["tersedia"], "reserved": k["dipesan"],
                      "incoming": k["akan_datang"], "eta": k["perkiraan"], "doc": ""} for k in s["per_kota"]]
            rows += [{**sama, "part": f"Kedatangan ke {d['nama_kota']}", "available": None, "reserved": None,
                      "incoming": d["qty_bebas"], "eta": d["perkiraan"], "doc": d["nomor"]} for d in s["kedatangan"]]
        cols = [_txt("product", "Barang"), _txt("part", "Bagian"), _col("available", "Tersedia", "qty"), _col("reserved", "Dipesan", "qty"),
                _col("incoming", "Akan datang, masih bebas", "qty"), _txt("eta", "Perkiraan tiba"), _txt("unit", "Satuan"), _txt("doc", "Nomor")]
        title = "Info stok barang (tersedia, dipesan, akan datang)"
    elif rt == "pending_approvals":
        # KN-E31 — SO ikut pagar pemilik sales; PO hanya bila berhak purchase_order.view.
        from services.approval_backlog_service import Q_SO_MENUNGGU_ACC
        srcs = [("sales_orders", "number", "Pesanan penjualan",
                 apply_scope({"$and": [{"entity_id": ents, **_fq("sales_orders")}, Q_SO_MENUNGGU_ACC]}, user))]
        if await sc.allowed((("purchase_order", "view"),)):
            srcs.append(("purchase_orders", "po_number", "Purchase order",
                         {"entity_id": ents, "status": "waiting_approval", **_fq("purchase_orders")}))
        for coll, num, lbl, fq in srcs:
            async for d in db[coll].find(fq, {"_id": 0}):
                rows.append({"type": lbl, "number": d.get(num), "party": d.get("customer_name") or d.get("supplier_name"),
                             "value": d.get("grand_total"), "date": str(d.get("created_at"))[:10]})
        cols = [_txt("type", "Jenis"), _txt("number", "Nomor"), _txt("party", "Pihak"), _col("value", "Nilai", "idr"), _txt("date", "Tanggal")]
        title = "Menunggu persetujuan"
    elif rt in ("returns", "goods_receipts"):
        coll, num = ("credit_notes", "number") if rt == "returns" else ("goods_receipts", "number")
        q = {"entity_id": ents, **({"created_at": p.mongo_range()} if p else {}), **_fq(coll)}
        if sc.sales_only and rt == "returns":   # KN-E31 — nota kredit pelanggan milik sales
            q["customer_id"] = {"$in": await sc.owned_customers()}
        async for d in db[coll].find(q, {"_id": 0}).sort("created_at", -1):
            rows.append({"number": d.get(num), "party": d.get("customer_name") or d.get("supplier_name") or "",
                         "status": d.get("status"), "value": d.get("net_amount"), "date": str(d.get("created_at"))[:10],
                         "pt": pt_pemilik.get(d.get("entity_id"), "")})
        cols = [_txt("number", "Nomor"), _txt("party", "Pihak"), *kol_pt, _txt("status", "Status"), _col("value", "Nilai", "idr"), _txt("date", "Tanggal")]
        title = "Retur (nota kredit)" if rt == "returns" else "Kedatangan barang (GRN)"
    else:
        raise engine.AnalyticsError(f"Jenis daftar tidak dikenal: {rt}")
    unused = sorted({f["dimension"] for f in filters} - used)
    if unused:
        raise engine.AnalyticsError(
            f"Saringan {', '.join(unused)} belum didukung untuk daftar '{rt}'. "
            "Hapus saringan itu atau pakai query_metrics.")
    sort = args.get("sort") or {}
    if sort.get("by") and rows and sort["by"] in rows[0]:
        rows.sort(key=lambda r: (r.get(sort["by"]) is None, r.get(sort["by"]) or 0), reverse=sort.get("direction") != "asc")
    rows = strip_cost_fields(rows, sc.role)
    from services.nominal import samarkan_daftar_ai   # G3-C (M42 a) — sebelum hasil alat masuk ke model
    rows = await samarkan_daftar_ai(rt, rows, cols, user)
    return await _save(title, cols, rows, user, session_id, "list_records", args, period=p.to_dict() if p else None, tampil=limit)


# ── run_report ───────────────────────────────────────────────────────────────
def _q(metrics, period, **kw):
    return {**Q_DEFAULT, "metrics": metrics, "period": period or {"preset": "mtd", "from": None, "to": None}, **kw}


async def _section(fn, args, user, ctx, session_id, warn):
    try:
        return await fn(args, user, ctx, session_id=session_id)
    except engine.AnalyticsError as exc:
        warn.append(str(exc))
        return None


async def run_report(args, user, ctx, session_id=None) -> Dict[str, Any]:
    rep, per = args.get("report"), args.get("period")
    top = args.get("top_n") or 10
    as_of = (args.get("as_of") or "").strip() if isinstance(args.get("as_of"), str) else ""
    if as_of and not per:   # KN-E37 — as_of dipakai sebagai tanggal posisi laporan saldo/umur
        per = {"preset": "custom", "from": as_of, "to": as_of}
    qm, ac, lr = engine.query_metrics, engine.analyze_change, list_records
    today = {"preset": "today", "from": None, "to": None}
    plan: Dict[str, Any] = {
        "daily_brief": {"kpi": (qm, _q(["net_sales", "orders_count", "customers_active", "collections_amount"], per or today, compare="previous_period")),
                        "top_customers": (qm, _q(["net_sales", "orders_count"], per or today, group_by=["customer"], limit=5)),
                        "alerts": (lr, {"record_type": "pending_approvals", "period": None, "limit": 20})},
        "weekly_executive": {"kpi": (qm, _q(["net_sales", "orders_count", "customers_active", "collections_amount"], per, compare="previous_period")),
                             "highlights": (ac, {"metric": "net_sales", "dimension": "customer", "period": per, "compare_to": "previous_period", "top_n": 5})},
        "target_vs_actual": {"kpi": (qm, _q(["net_sales", "sales_target", "target_achievement_pct"], per)),
                             "detail": (qm, _q(["net_sales", "sales_target", "target_achievement_pct"], per, group_by=["sales_person"], limit=50))},
        "sales_kpi": {"kpi": (qm, _q(["net_sales", "orders_count", "avg_order_value", "customers_active"], per, compare="previous_period"))},
        "sales_leaderboard": {"ranking": (qm, _q(["net_sales", "orders_count", "customers_active"], per, group_by=["sales_person"], limit=top))},
        "entity_comparison": {"entities": (qm, _q(["net_sales", "orders_count", "ar_overdue"], per, entity_scope="per_entity"))},
        "ar_aging": {"buckets": (qm, _q(["ar_outstanding"], per, group_by=["aging_bucket"])),
                     "customers": (qm, _q(["ar_outstanding", "ar_overdue"], per, group_by=["customer"], limit=top))},
        "ap_aging": {"suppliers": (qm, _q(["ap_outstanding", "ap_due"], per, group_by=["supplier"], limit=top))},
        "profitability": {"products": (qm, _q(["net_sales", "gross_margin", "gross_margin_pct"], per, group_by=["product"], limit=top))},
        "stock_health": {"aging": (qm, _q(["stock_qty", "stock_rolls"], per, group_by=["stock_age_bucket"])),
                         "dead_items": (lr, {"record_type": "slow_stock", "period": None, "limit": top})},
        "stock_valuation": {"warehouses": (qm, _q(["stock_value", "stock_rolls"], per, group_by=["warehouse"]))},
        "receiving_today": {"receipts": (qm, _q(["received_qty"], per or today, group_by=["product"])),
                            "discrepancies": (lr, {"record_type": "goods_receipts", "period": per or today, "limit": 50})},
        "dispatch_today": {"shipments": (lr, {"record_type": "shipments", "period": per or today, "limit": 50}),
                           "pending": (lr, {"record_type": "open_orders", "period": None, "limit": 50})},
        "supplier_scorecard": {"ranking": (qm, _q(["purchase_value", "po_count"], per, group_by=["supplier"], limit=top))},
        "makloon_status": {"open_orders": (lr, {"record_type": "makloon_orders", "period": None, "limit": 50})},
    }
    warn: List[str] = []
    sections: Dict[str, Any] = {}
    if rep in ("cash_position", "cashflow_forecast", "income_statement"):
        # AG-T2 (b, AG-03) — tiga laporan keuangan dibaca dari endpoint layarnya lewat pintu aplikasi sendiri, dengan sesi
        # dan PT pengguna: izin = izin layar (dulu `accounting.view` ATAU `cash.view`, ditambah gerbang nama peran untuk
        # laba rugi), angka = angka layar. Jadwal laporan memakai sesi sementara atas nama pemilik jadwal.
        from services import ai_self_api
        try:
            async with ai_self_api.for_scope(user, ctx) as api:
                if rep == "income_statement":
                    p = period_from_args(per)
                    st = await api.call("GET", "/api/finance/income-statement",
                                        params={"start": p.date_from.isoformat(), "end": p.date_to.isoformat()})
                    rows = [{"section": s["label"], "account": ln.get("name") or ln.get("code"),
                             "amount": ln.get("amount", ln.get("balance"))}
                            for s in st["sections"] for ln in s.get("lines") or []]
                    rows += [{"section": "Ringkasan", "account": lbl, "amount": st[k]} for k, lbl in (
                        ("revenue_total", "Total pendapatan"), ("gross_profit", "Laba kotor"),
                        ("opex_total", "Total beban operasional"), ("net_income", "Laba bersih"))]
                    sections["statement"] = await _save(
                        "Laba rugi", [_txt("section", "Bagian"), _txt("account", "Akun"), _col("amount", "Jumlah", "idr")],
                        rows, user, session_id, "run_report", args, period=p.to_dict(), totals={"amount": st["net_income"]},
                        definition="Laba rugi dari jurnal posted (akrual)")
                elif rep == "cash_position":
                    cp = await api.call("GET", "/api/bank-accounts/position")
                    sections["kpi"] = await _save(
                        "Posisi kas & bank", [_txt("name", "Akun"), _col("balance", "Saldo", "idr")],
                        [{"name": a.get("name") or a.get("code"), "balance": a.get("balance")} for a in cp.get("gl_accounts") or []],
                        user, session_id, "run_report", args, totals={"balance": cp.get("gl_total")},
                        definition=cp.get("source_label") or "Saldo buku besar akun kas & bank")
                else:
                    fc = await api.call("GET", "/api/finance/cashflow-forecast")
                    rows = [{"label": b.get("label"), "inflow": b.get("inflow"), "outflow": b.get("outflow"),
                             "net": round(float(b.get("inflow") or 0) - float(b.get("outflow") or 0), 2)}
                            for b in fc.get("buckets") or fc.get("weeks") or []]
                    sections["weeks"] = await _save(
                        "Perkiraan arus kas", [_txt("label", "Periode"), _col("inflow", "Masuk", "idr"),
                                               _col("outflow", "Keluar", "idr"), _col("net", "Bersih", "idr")],
                        rows, user, session_id, "run_report", args)
        except ai_self_api.SelfApiError as exc:   # 403 izin layar, dsb. → pesan endpoint apa adanya
            raise engine.AnalyticsError(exc.message) from exc
    elif rep in plan:
        rfilters = args.get("filters") or []
        for name, (fn, a) in plan[rep].items():
            if rfilters:   # KN-E37 — saringan laporan diteruskan ke tiap bagian
                a = {**a, "filters": rfilters}
            res = await _section(fn, a, user, ctx, session_id, warn)
            if res:
                sections[name] = res
    else:
        warn.append("Laporan ini belum tersedia di versi asisten sekarang.")
    await audit(user.get("name", ""), "ai_tool_run_report", "ai_results", rep or "", {"sections": list(sections)})
    return {"report": rep, "sections": sections, "warnings": warn}


# ── find_entities & get_document ─────────────────────────────────────────────
FIND_LIMIT_DEFAULT, FIND_LIMIT_MAX = 5, 20   # batas teknis jawaban alat (bukan aturan bisnis)


def _find_limit(raw: Any) -> int:
    try:
        n = int(raw or FIND_LIMIT_DEFAULT)
    except (TypeError, ValueError):
        n = FIND_LIMIT_DEFAULT
    return max(1, min(n, FIND_LIMIT_MAX))


async def find_entities(args, user, ctx, session_id=None) -> Dict[str, Any]:
    from entity_scope import resolve_list_scope_inherit
    from services.warehouse_scope_service import usable_query
    kind, text = args.get("kind"), str(args.get("query") or "").strip().lower()
    sc = await engine.build_scope(user, ctx)
    # AG-T1 (AG-04) — pemasok, gudang, dan sales hanya dari PT dalam cakupan pengguna (dulu tanpa saringan PT):
    # pemasok PT + pemasok grup (`entity_id="all"`); gudang yang boleh dipakai salah satu PT cakupan; akun sales yang
    # PT rumah atau penugasannya beririsan dengan cakupan.
    wh_q = [usable_query(e) for e in sc.entity_ids]
    # G2-C1 Fase 0 (audit 06 H6) — "sales" = akun yang perannya boleh membuat pesanan penjualan (`order.create`, termasuk
    # peran kustom); dulu daftar nama peran sales/sales_admin.
    from services.notification_audience import roles_with_permission
    sales_roles = await roles_with_permission("order", "create")
    spec = {"customer": ("customers", {"entity_id": {"$in": sc.entity_ids}, **({"assigned_sales_id": sc.sales_only} if sc.sales_only else {})}),
            "product": ("products", dict(sc.line_q)),
            "sales_person": ("users", {"role": {"$in": sales_roles},
                                       "$or": [{"home_entity_id": {"$in": sc.entity_ids}},
                                               {"allowed_entity_ids": {"$in": sc.entity_ids}}]}),
            "supplier": ("suppliers", resolve_list_scope_inherit("suppliers", {}, ctx)),
            "warehouse": ("warehouses", {"$or": wh_q} if wh_q and all(wh_q) else {})}.get(kind)
    if not spec or not text:
        raise engine.AnalyticsError("kind/query tidak sah untuk find_entities.")
    # PP-05 — semuanya dibandingkan (dulu berhenti di 5.000, jadi barang ke-5.001 "tidak ada"); di utas lain supaya orang lain tidak menunggu.
    docs = await db[spec[0]].find(spec[1], {"_id": 0, "id": 1, "name": 1, "sku": 1, "code": 1}).to_list(None)
    cands = await asyncio.to_thread(_mirip, docs, text)
    return {"kind": kind, "query": text, "candidates": cands[:_find_limit(args.get("limit"))]}


def _mirip(docs: List[Dict[str, Any]], text: str) -> List[Dict[str, Any]]:
    cands = []
    for d in docs:
        label = str(d.get("name") or "")
        score = max(difflib.SequenceMatcher(None, text, label.lower()).ratio(),
                    1.0 if label.lower().startswith(text) else 0.0, 0.9 if text in label.lower() else 0.0,
                    1.0 if text == str(d.get("sku") or d.get("code") or "").lower() else 0.0)
        if score >= 0.5:
            cands.append({"id": d["id"], "name": label, "code": d.get("sku") or d.get("code") or "", "score": round(score, 3)})
    return sorted(cands, key=lambda c: -c["score"])


_DOC_EXTRA = {
    "vendor_bill": ("bill_date", "bill_type", "supplier_invoice_no", "net_amount", "input_faktur_status", "posted_at", "po_id", "po_ids"),
    "sales_return": ("order_number", "return_type", "complaint_label", "complaint_note", "notes", "approved_at", "goods_arrived_at",
                     "inspect_done_at", "inspection_number", "stock_adjusted", "reject_reason"),
    "purchase_return": ("po_number", "reason", "total_amount", "harga_belum_diisi", "debit_note_number", "warehouse_name", "approved_at",
                        "stock_adjusted", "reject_reason", "notes"),
    "makloon_order": ("mode", "po_number", "pr_number", "material_name", "material_qty", "material_unit", "final_output_name",
                      "final_output_unit", "completion_hold", "claim_summary", "warnings", "notes"),
}
_MKO_STEP = ("seq", "stage_label", "makloon_name", "status", "input_name", "input_qty", "input_unit", "qty_rolls", "qty_rolls_out",
             "output_name", "output_unit", "expected_output_qty", "actual_output_qty", "shrinkage_pct", "tolerance_pct",
             "variance", "issued_at", "received_at", "claim")


async def get_document(args, user, ctx, session_id=None) -> Dict[str, Any]:
    dt, number = args.get("doc_type"), str(args.get("number") or "").strip()
    spec = {"sales_order": ("sales_orders", "number", ("order", "view")), "purchase_order": ("purchase_orders", "po_number", ("purchase_order", "view")),
            "vendor_bill": ("vendor_bills", "bill_number", ("vendor_bill", "view")), "goods_receipt": ("goods_receipts", "number", ("goods_receipt", "view")),
            "makloon_order": ("makloon_orders", "mko_number", ("makloon_order", "view")),
            "sales_return": ("sales_returns", "number", ("sales_return", "view")),
            "purchase_return": ("purchase_returns", "number", ("purchase_return", "view"))}.get(dt)
    if not spec:
        raise engine.AnalyticsError("Jenis dokumen tidak dikenal.")
    sc = await engine.build_scope(user, ctx)
    izin = (spec[2], ("expense_bill", "view")) if dt == "vendor_bill" else (spec[2],)   # G4-C R1 (I8-2)
    if not await sc.allowed(izin):
        raise engine.AnalyticsError("Dokumen ini tidak tersedia untuk peran Anda.")
    doc = await db[spec[0]].find_one({spec[1]: number, "entity_id": {"$in": sc.entity_ids}},
                                     {"_id": 0, "status_history": 0, "refs": 0, "payments": 0, "allocations": 0})
    if doc and dt == "vendor_bill":   # jenis hutang tak terlihat = tidak ditemukan (sama dengan rincian tagihan)
        from services import vendor_kind as vk
        if vk.ledger_tagihan(doc) not in await vk.jenis_terlihat(user):
            doc = None
    if not doc:
        raise engine.AnalyticsError(f"Dokumen {number} tidak ditemukan di entitas Anda.")
    if dt == "purchase_return":   # PP-07 — yang menunggu harga dijawab "harga belum diisi", bukan bernilai nol
        from services.retur_tanpa_harga import tandai
        doc = tandai(doc)
    if dt == "sales_order":
        assert_may_open(doc, user)
    keep = ("id", "number", "po_number", "bill_number", "mko_number", "status", "stage", "sub_status", "entity_id",
            "customer_name", "supplier_name", "sales_name", "created_at", "confirmed_at", "dispatched_at",
            "grand_total", "ppn_amount", "payment_status", "payment_term_name", "paid_total", "amount_paid",
            "billed_total", "unbilled_total", "expected_delivery_date", "items", "lines")
    slim = {k: doc[k] for k in keep + _DOC_EXTRA.get(dt, ()) if k in doc}
    if dt == "vendor_bill":
        from services.vendor_bill_service import bill_financials
        slim.update(bill_financials(doc))
    elif dt == "makloon_order":
        slim["steps"] = [{k: st.get(k) for k in _MKO_STEP if st.get(k) not in (None, "")} for st in doc.get("steps") or []]
    elif dt == "sales_return":
        slim["milestones"] = [{k: m.get(k) for k in ("label", "at", "by", "note")} for m in doc.get("milestones") or []
                              if not m.get("replaced")]
    paid = slim.get("paid_total", slim.get("amount_paid"))
    if paid is not None and slim.get("grand_total") is not None:
        total = float(slim["grand_total"])
        if dt == "sales_order" and doc.get("extra_billing_lines"):   # PK-32 — nilai tagihan (+ tagihan tambahan)
            from services.customer_service import _order_grand_total
            total = _order_grand_total(doc)
            slim["billing_total"] = round(total, 2)
        slim["outstanding"] = round(max(0.0, total - float(paid)), 2)   # sisa tagihan/hutang
    # Dibungkus `document` agar angka dokumen ikut menjadi sumber sah pemeriksa angka.
    from services.nominal import samarkan_dokumen_ai   # G3-C (M42 a) — nominal tersembunyi tidak sampai ke model
    return {"document": await samarkan_dokumen_ai(dt, strip_cost_fields(slim, sc.role), user)}


# ── ops_metrics · forecast · propose_action (2026-09-28) ─────────────────────
async def ops_metrics(args, user, ctx, session_id=None) -> Dict[str, Any]:
    from services import ai_ops_metrics as ops
    spec = ops.KINDS.get(args.get("kind"))
    if not spec:
        raise engine.AnalyticsError("Jenis metrik operasional tidak dikenal.")
    fn, perm, title, cols, definition = spec
    sc = await engine.build_scope(user, ctx)
    if sc.sales_only or not await sc.allowed((perm,)):
        raise engine.AnalyticsError("Metrik operasional ini tidak tersedia untuk peran Anda.")
    p = period_from_args(args.get("period") or {"preset": "last_90d", "from": None, "to": None})
    rows = await fn(sc.entity_ids, p)
    return await _save(title, [_col(k, lbl, u, t) for k, lbl, t, u in cols], rows, user, session_id, "ops_metrics", args,
                       period=p.to_dict(), definition=definition, tampil=int(args.get("limit") or 50))


async def forecast(args, user, ctx, session_id=None) -> Dict[str, Any]:
    from services import ai_forecast as fc
    kind, sc = args.get("kind"), await engine.build_scope(user, ctx)
    limit = max(1, min(int(args.get("limit") or 30), cat.ROW_RETURN_LIMIT))
    warn = ["Perkiraan statistik sederhana dari riwayat — bukan kepastian."]
    if kind == "cashflow":
        return await run_report({"report": "cashflow_forecast"}, user, ctx, session_id)
    if kind == "stock_demand":
        if not await sc.allowed((("inventory", "view"),)):
            raise engine.AnalyticsError("Data stok tidak tersedia untuk peran Anda.")
        h = int(args.get("horizon_weeks") or 6)
        rows = await fc.demand_rows(sc.entity_ids, sc.line_q, h, args.get("product_ids") or None)
        cols = [_txt("product", "Produk"), _txt("unit", "Satuan"), _col("avg_weekly", "Rata-rata/minggu", "qty"),
                _col("trend_pct", "Tren 4 mgg", "pct"), _col("available", "Tersedia", "qty"), _col("incoming", "Dalam PO", "qty"),
                _col("forecast", f"Perkiraan {h} mgg", "qty"), _col("suggested_qty", "Saran pesan", "qty"),
                _col("days_cover", "Cukup (hari)", "count"), _txt("supplier", "Supplier"), _txt("product_id", "ID produk"),
                _txt("supplier_id", "ID supplier")]
        return await _save(f"Perkiraan kebutuhan stok {h} minggu", cols, rows, user, session_id, "forecast", args, warnings=warn, tampil=limit,
                           definition="Rata-rata mingguan 12 minggu (bobot 60% ke 4 minggu terakhir) × horizon; saran = perkiraan + stok pengaman 1 minggu − tersedia − dalam PO")
    if kind == "churn_risk":
        if not await sc.allowed((("order", "view"),)):
            raise engine.AnalyticsError("Data pelanggan tidak tersedia untuk peran Anda.")
        rows = await fc.churn_rows(sc.entity_ids, await sc.owned_customers() if sc.sales_only else None)
        cols = [_txt("customer", "Pelanggan"), _col("orders_12m", "Pesanan 12 bln", "count"), _col("value_12m", "Nilai 12 bln", "idr"),
                _col("median_gap_days", "Jarak order biasa (hari)", "count"), _col("days_since_last", "Hari sejak order terakhir", "count"),
                _txt("last_order", "Order terakhir"), _col("risk_score", "Skor risiko berhenti", "count"), _txt("risk", "Risiko"),
                _txt("customer_id", "ID pelanggan")]
        return await _save("Risiko pelanggan berhenti order", cols, rows, user, session_id, "forecast", args, warnings=warn, tampil=limit,
                           definition="Skor 5–95 dari rasio hari sejak order terakhir ÷ jarak order biasa (median); ≥2× = tinggi")
    raise engine.AnalyticsError("Jenis perkiraan tidak dikenal.")


async def propose_action(args, user, ctx, session_id=None) -> Dict[str, Any]:
    from services import ai_actions
    return await ai_actions.propose_action(args, user, ctx, session_id)


TOOLS = {"query_metrics": engine.query_metrics, "analyze_change": engine.analyze_change, "list_records": list_records,
         "run_report": run_report, "find_entities": find_entities, "get_document": get_document,
         "ops_metrics": ops_metrics, "forecast": forecast, "propose_action": propose_action}


async def execute(tool: str, args: Dict[str, Any], user, ctx, session_id: Optional[str] = None) -> Dict[str, Any]:
    fn = TOOLS.get(tool)
    if not fn:
        return {"error": f"Tool tidak dikenal: {tool}"}
    try:
        from services import nama_pemasok
        from services.cari_dokumen import seperti_terlihat
        from services.nominal import saring_alat
        if tool == "find_entities" and (args or {}).get("kind") == "supplier" and await nama_pemasok.pola_untuk(user):
            raise engine.AnalyticsError("Data pemasok tidak tersedia untuk peran Anda.")
        # SATU pintu jawaban alat (dikirim sebagai aliran teks, di luar penyamar jawaban JSON): kode dan nama barang (G5-D), lalu
        # nama pemasok dan uang (G2-D), sama dengan yang tertutup di layar.
        hasil = (await seperti_terlihat([await fn(args or {}, user, ctx, session_id=session_id)], user))[0]
        return (await saring_alat(user))(hasil)
    except engine.AnalyticsError as exc:
        return {"error": str(exc)}
    except Exception as exc:  # noqa: BLE001 — galat tool dikembalikan ke model, bukan 500
        from fastapi import HTTPException
        if isinstance(exc, HTTPException):
            return {"error": str(exc.detail)}
        raise
