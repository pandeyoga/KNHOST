"""Depth #2 — Purchase Requisition (PR) service + Reorder/Replenishment.

Hulu procurement: kebutuhan beli diajukan sebagai PR → approval → konversi ke PO.
Sumber PR: manual | reorder (saran replenishment) | special_order (jembatan OD).

Koleksi kanonik: `purchase_requisitions` (prefix pr_).
Status: draft → pending_approval → approved → converted | rejected | cancelled.

Invarian (verify_data_integrity L4-PR):
  - item.subtotal == est_price × quantity
  - total_est_amount == Σ item.subtotal
  - status 'converted' ⟹ po_id terisi
"""
import re
from typing import Any, Dict, List, Optional
from db import db
from services import pintu_status
from core_utils import now_iso, new_id, DEFAULT_ENTITY_ID, safe_doc, timeline_entry, next_doc_number
from services import pr_persetujuan
from services.doc_events import catat_tingkat
from services import line_scope as _lines      # FASE L — satu pintu normalisasi lini
from services import dual_qty_service as _dual  # FASE U — dua satuan (roll + ukuran)

# Status PO yang dianggap "pipeline terbuka" → menambah on_order (incoming) produk.
OPEN_PO_STATUSES = {"waiting_approval", "pending", "receiving", "partial"}
PR_TERMINAL = {"converted", "rejected", "cancelled"}
# R1-05 — Status PR yang dianggap "permintaan terbuka" (sudah diajukan, BELUM jadi PO).
#   Dihitung dalam proyeksi reorder agar item yang sudah punya PR tak muncul lagi
#   (mencegah PR ganda). Selaras dgn PR_TERMINAL (kebalikannya).
OPEN_PR_STATUSES = {"draft", "pending_approval", "approved"}


async def next_pr_number(entity_id: Optional[str] = None) -> str:
    """KN-A12 — sequence ATOMIK bersama (find_one_and_update $inc), bukan 'nomor tertinggi + 1'.
    KP-T5 — `entity_id` = PT dokumennya (N1): bawaan tetap deret bersama; berlaku bila grup memilih per PT."""
    return await next_doc_number("purchase_requisitions", "number", "PR-", width=5, entity_id=entity_id or None,
                                 scheme="shared", kind="pr")


async def _wh_name(warehouse_id: str) -> str:
    if not warehouse_id:
        return ""
    wh = await db.warehouses.find_one({"id": warehouse_id}, {"_id": 0, "name": 1})
    return (wh or {}).get("name", "")


async def _harga_daftar(raw_items: List[Any], products: Dict[str, Dict[str, Any]], pemasok_id: str) -> Dict[int, Dict[str, Any]]:
    """Harga daftar pemasok untuk baris yang perkiraannya kosong (nomor baris → hasil `resolve_price`): pemasok yang ditunjuk
    PR, lalu pemasok barangnya. Aturannya sama dengan Saran beli (`reorder_suggestions`), jadi nilai PR dan persetujuannya
    tidak bergantung pada boleh tidaknya pembuat melihat harga (G2-D; dulu baris itu dihitung dari harga pokok)."""
    from services.supplier_service import resolve_price
    from services.vendor_kind import Q_PRODUK
    kosong = [(i, products[pid], float(getattr(it, "quantity", 0) or 0)) for i, it in enumerate(raw_items, start=1)
              if float(getattr(it, "est_price", 0) or 0) <= 0 and (pid := (getattr(it, "product_id", "") or "").strip()) in products]
    if not kosong:
        return {}
    nama = sorted({p["supplier"] for _i, p, _q in kosong if p.get("supplier")})
    per_nama = {s["name"]: s async for s in db.suppliers.find({**Q_PRODUK, "name": {"$in": nama}}, {"_id": 0, "id": 1, "name": 1, "lead_time_days": 1})}
    out: Dict[int, Dict[str, Any]] = {}
    for i, prod, qty in kosong:
        for sid in dict.fromkeys(x for x in (pemasok_id, (per_nama.get(prod.get("supplier") or "") or {}).get("id")) if x):
            hasil = await resolve_price(sid, prod["id"], qty)
            if hasil["found"] and hasil["price"] > 0:
                out[i] = hasil
                break
    return out


async def _enrich_items(raw_items: List[Any], entity_id: str = "", od_id: str = "", pemasok_id: str = "",
                        sumber_harga: str = "input") -> (List[Dict[str, Any]], float):
    """Bangun baris PR + subtotal. product_id opsional (non-katalog/special order).

    FASE B (D-07) — setiap baris berkatalog WAJIB membawa **jejak konversi**
    (`uom_trail`) + qty dalam satuan dasar produk (`base_unit`/`quantity_base`)
    agar perencanaan & laporan tidak pecah karena campur satuan.
    """
    from services.muat_data import produk_untuk
    products = await produk_untuk((getattr(it, "product_id", "") or "").strip() for it in raw_items)
    from services import uom_rules_service as uomr
    from services.pr_sourcing_service import normalize_mode
    engine = await uomr.load_engine(entity_id or "")   # KF-T3 — toleransi satuan PT dokumen
    daftar = await _harga_daftar(raw_items, products, pemasok_id)
    items: List[Dict[str, Any]] = []
    total = 0.0
    for idx, it in enumerate(raw_items, start=1):
        pid = (getattr(it, "product_id", "") or "").strip()
        est_price = round(float(getattr(it, "est_price", 0) or 0), 2)
        qty = float(getattr(it, "quantity", 0) or 0)
        if qty <= 0:
            raise ValueError("Quantity item harus > 0")
        sku = ""
        name = (getattr(it, "description", "") or "").strip()
        prod: Dict[str, Any] = {}
        if pid:
            prod = products.get(pid)
            if not prod:
                raise ValueError(f"Produk {pid} tidak ditemukan")
            sku = prod.get("sku", "")
            name = name or prod.get("name", "")
        # Trial 22 Okt (D1) — satuan kosong = satuan dasar produk (dulu "meter" paten: kebutuhan yard berlabel meter).
        unit = (getattr(it, "unit", "") or "").strip() or (prod or {}).get("base_unit") or "meter"
        est_source = sumber_harga if est_price > 0 else ""
        if prod and est_price <= 0:
            # Trial 22 Okt (D3) — harga master = per SATUAN DASAR; dikonversi ke satuan baris PR (dulu Rp/yard dipakai
            # mentah sebagai Rp/meter). Sumber estimasi dicatat supaya harga jual tidak terbaca sebagai harga beli.
            dasar = prod.get("base_unit", "meter")
            base_price = float(prod.get("harga_pokok", 0) or 0)
            est_source = "harga_pokok" if base_price > 0 else ""
            if idx in daftar:
                try:   # harga daftar per satuan daftarnya → per satuan dasar
                    ke_dasar = await uomr.convert_with_trail(prod, 1, daftar[idx]["unit"], dasar, engine=engine, context="purchase_requisition")
                    base_price, est_source = daftar[idx]["price"] / float(ke_dasar["factor"]), "harga_daftar"
                except (uomr.UomRuleError, ZeroDivisionError):
                    pass   # satuan daftar tanpa aturan konversi: harga pokok seperti sebelumnya
            if base_price <= 0 and float(prod.get("price", 0) or 0) > 0:
                base_price, est_source = float(prod.get("price")), "harga_jual"
            if base_price > 0:
                try:
                    per_unit = await uomr.convert_with_trail(prod, 1, unit, dasar,
                                                             engine=engine, context="purchase_requisition")
                    est_price = round(base_price * float(per_unit["factor"]), 2)
                except uomr.UomRuleError:
                    est_source = ""   # faktor per dokumen (mis. panel) → estimasi diisi manual; qty dicek di bawah
        if not name:
            raise ValueError("Deskripsi item wajib diisi untuk item non-katalog")
        # FASE E — routing pemenuhan per baris (purchase | makloon).
        mode = normalize_mode(getattr(it, "fulfillment_mode", "purchase") or "purchase")
        if mode == "makloon" and not pid:
            raise ValueError(f"Baris {idx}: mode 'makloon' butuh produk katalog "
                             "(output makloon harus SKU KN yang jelas).")
        subtotal = round(est_price * qty, 2)
        total += subtotal
        row = {
            "line_no": idx,
            "product_id": pid, "sku": sku, "product_name": name,
            "description": name, "quantity": qty,
            "unit": unit,
            "est_price": est_price, "est_price_source": est_source, "subtotal": subtotal,
            "note": getattr(it, "note", "") or "",
            "fulfillment_mode": mode,
            # FASE L — snapshot lini kerja MD. Baris non-katalog tidak punya lini
            # (kosong = terlihat semua akun) — jangan menebak, karena tebakan di baris
            # non-katalog akan mengunci pekerjaan yang belum ada produknya.
            "line_code": _lines.norm((prod or {}).get("line_code")),
            "realized_qty": 0.0, "realizations": [],
        }
        # FASE U — dua satuan (jumlah roll + ukuran). PR = RENCANA, jadi jumlah rollnya
        # DIKETIK; faktor per dokumen (mis. panjang 1 panel pesanan ini) hanya sah untuk
        # satuan bertanda `factor_per_document` di master.
        row.update(await _dual.stamp(it))
        if prod:
            base_unit = prod.get("base_unit", "meter")
            row["base_unit"] = base_unit
            try:
                trail = await uomr.convert_with_trail(
                    prod, qty, unit, base_unit, engine=engine,
                    context="purchase_requisition", line=row)
                row["uom_trail"] = trail
                row["quantity_base"] = trail["base_qty"]
            except uomr.UomRuleError as exc:
                # Tidak menebak faktor: PR ditolak dengan pesan yang bisa ditindak user.
                raise ValueError(str(exc)) from exc
        items.append(row)
    # FASE F (PS-12) — barang yang BELUM sah (masih konsep/labdip/proofing/dihentikan)
    # tidak boleh masuk rencana pengadaan. Data lama (tanpa lifecycle) tetap lolos.
    from services import rnd_gate, special_order_beli
    dibeli = [products[i["product_id"]] for i in items if i["fulfillment_mode"] == "purchase" and i.get("product_id") in products]
    bebas = await special_order_beli.bebas_rilis(dibeli, od_id)   # G1-H — SKU pesanan khusus yang jalurnya diputus beli
    await rnd_gate.assert_orderable(
        [products[i["product_id"]] for i in items
         if i.get("product_id") and i["product_id"] in products and i["product_id"] not in bebas],
        where="Purchase Requisition")
    return items, round(total, 2)


async def create_requisition(payload, created_by: str, created_by_id: str = "", tambahan: Optional[Dict[str, Any]] = None,
                             sumber_harga: str = "input") -> Dict[str, Any]:
    """Buat PR (draft/pending). Approval dievaluasi dari total_est (matriks). `sumber_harga` = asal `est_price` yang terisi
    ("input" = diketik pembuatnya, tetap terbaca olehnya; pemanggil yang menghitungnya menyebut asalnya). `tambahan` = kolom pemanggil yang harus ada sejak
    PR lahir (mis. barang pesanan khususnya), supaya proses yang mati sesudahnya tidak meninggalkan PR tanpa pemilik."""
    entity_id = payload.entity_id or DEFAULT_ENTITY_ID
    warehouse_id = payload.warehouse_id or ""
    site_id = getattr(payload, "ship_to_site_id", "") or ""
    site_name = ""
    if site_id or warehouse_id:
        # UAT 24 Okt (P9) — PR ke LOKASI: gudang penerimaan aktif lokasi itu (atau lokasi gudang lama yang dikirim).
        from fastapi import HTTPException
        from services import site_receiving_service as srs
        try:
            dest = await srs.resolve_destination(entity_id, site_id, warehouse_id)
        except HTTPException as exc:
            raise ValueError(exc.detail)
        warehouse_id, site_id, site_name = dest["warehouse"]["id"], dest["site_id"], dest["site_name"]

    items, total = await _enrich_items(payload.items, entity_id, od_id=(getattr(payload, "source_ref_id", "") or "")
                                       if getattr(payload, "source", "") == "special_order" else "",
                                       pemasok_id=getattr(payload, "preferred_supplier_id", "") or "", sumber_harga=sumber_harga)
    if not items:
        raise ValueError("Minimal satu item kebutuhan")
    # P05 DEC-07 — jalur restock per artikel (supplier/makloon/keduanya) divalidasi server.
    from services import restock_source_service as _rss
    _pids = [i["product_id"] for i in items if i.get("product_id")]
    _prods = {p["id"]: p async for p in db.products.find(
        {"id": {"$in": _pids}}, {"_id": 0, "id": 1, "sku": 1, "name": 1, "stage": 1, "template_id": 1})}
    try:
        restock_route = await _rss.check_lines(
            [(_prods.get(i["product_id"]), i["fulfillment_mode"]) for i in items if i.get("product_id")],
            reason=getattr(payload, "route_reason", "") or "", entity_id=entity_id, where="PR")
    except _rss.RestockRouteError as exc:
        raise ValueError(str(exc)) from exc

    # Supplier preferensi (opsional)
    pref_sup_id = getattr(payload, "preferred_supplier_id", "") or ""
    pref_sup_name = ""
    if pref_sup_id:
        sup = await db.suppliers.find_one({"id": pref_sup_id}, {"_id": 0})
        if not sup:
            raise ValueError("Supplier preferensi tidak ditemukan")
        # FASE E-7 (E7.2) — pagar dipasang SEJAK di hulu (PR), bukan hanya di PO.
        # Kalau PR sudah menunjuk badan usaha grup sebagai pemasok preferensi, orang
        # akan menyetujuinya lalu baru ditolak saat realisasi ke PO — pekerjaan yang
        # sudah lewat persetujuan jadi mubazir. Lebih jujur menolak di sini.
        from services import vendor_kind as _vk   # G4-C (VB-1) — + vendor non-produk
        await _vk.assert_pemasok_produk(sup, doc_label="Permintaan Pembelian (PR)")
        pref_sup_name = sup.get("name", "")

    appr = await pr_persetujuan.potret(total, entity_id)   # G1-H — semua jenjang, bukan hanya yang pertama
    needs = appr["approval_required"]
    submit_now = bool(getattr(payload, "submit_now", False))
    status = "pending_approval" if (needs and submit_now) else ("pending_approval" if submit_now else "draft")
    # Jika tak butuh approval & submit_now → langsung 'approved' (siap konversi)
    if submit_now and not needs:
        status = "approved"

    now = now_iso()
    doc = {
        "id": new_id("pr"), "number": await next_pr_number(entity_id),
        "entity_id": entity_id,
        "warehouse_id": warehouse_id, "warehouse_name": await _wh_name(warehouse_id),
        "ship_to_site_id": site_id, "ship_to_site_name": site_name,
        "items": items, "total_est_amount": total,
        # FASE L — turunan baris; dipakai chip penyaring lini di layar PR & papan PO.
        "line_codes": _lines.codes_from_items(items),
        "source": getattr(payload, "source", "manual") or "manual",
        "source_ref_id": getattr(payload, "source_ref_id", "") or "",
        "preferred_supplier_id": pref_sup_id, "preferred_supplier_name": pref_sup_name,
        "reason": getattr(payload, "reason", "") or "",
        "needed_by_date": getattr(payload, "needed_by_date", "") or "",
        "notes": getattr(payload, "notes", "") or "",
        "status": status,
        **appr,
        "approval_status": "approved" if status == "approved" else ("pending" if status == "pending_approval" else "not_submitted"),
        "po_id": "", "po_number": "",
        # FASE E — realisasi (turunan dari items[].realized_qty; disimpan utk query cepat)
        "realization_status": "open",
        "realization": {"realization_status": "open", "realized_lines": 0,
                        "total_lines": len(items), "realized_qty": 0.0,
                        "total_qty": round(sum(float(i["quantity"]) for i in items), 3),
                        "realized_pct": 0.0,
                        "purchase_lines": sum(1 for i in items if i.get("fulfillment_mode") == "purchase"),
                        "makloon_lines": sum(1 for i in items if i.get("fulfillment_mode") == "makloon")},
        "po_ids": [], "makloon_order_ids": [], "timeline": [],
        "restock_route": restock_route,
        "created_by": created_by, "created_by_id": created_by_id,
        "approved_by": None, "approved_at": None,
        "rejected_by": None, "rejected_at": None, "reject_reason": None,
        "created_at": now, "updated_at": now, **(tambahan or {}),
    }
    await db.purchase_requisitions.insert_one(dict(doc))
    if status == "approved":
        from services import material_reservation_service as _mres
        await _mres.reserve_for_pr(doc["id"], created_by)  # W2-REQ-07
    return safe_doc(doc)


QTY_EDITABLE_STATUSES = ("draft", "pending_approval", "approved")


async def update_line_qty(pr_id: str, line_no: int, quantity: float, reason: str,
                          actor: Dict[str, Any]) -> Dict[str, Any]:
    """AS-02 — ubah qty satu baris PR. Qty boleh NAIK di atas kebutuhan pesanan (SO),
    tidak boleh turun di bawah kebutuhan pesanan (`order_qty`) atau yang sudah terealisasi."""
    from services.pr_sourcing_service import ensure_line_shape, compute_realization
    from services.special_order_permintaan import lebih_dari_kenaikan
    pr = await db.purchase_requisitions.find_one({"id": pr_id}, {"_id": 0})
    if not pr:
        raise ValueError("PR tidak ditemukan")
    if pr.get("status") not in QTY_EDITABLE_STATUSES:
        raise ValueError(f"PR berstatus '{pr.get('status')}' tidak bisa diubah qty-nya "
                         "(hanya draf / menunggu ACC / disetujui sebelum realisasi penuh).")
    if not (reason or "").strip():
        raise ValueError("Alasan perubahan qty wajib diisi.")
    ensure_line_shape(pr)
    items = pr.get("items") or []
    line = next((it for it in items if int(it.get("line_no") or 0) == int(line_no)), None)
    if not line:
        raise ValueError("Baris PR tidak ditemukan")
    qty = round(float(quantity), 3)
    old = round(float(line.get("quantity") or 0), 3)
    if abs(qty - old) < 0.0005:
        raise ValueError("Qty tidak berubah.")
    realized = float(line.get("realized_qty") or 0)
    if qty < realized - 0.0005:
        raise ValueError(f"Qty baru {qty:g} di bawah yang sudah terealisasi ke PO/makloon ({realized:g}).")
    from_so = pr.get("source") in ("so_repeat", "so") or bool(line.get("source_ref_id"))
    order_qty = line.get("order_qty")
    if order_qty is None and from_so:
        order_qty = old
        line["order_qty"] = old
    if order_qty is not None and qty < float(order_qty) - 0.0005:
        raise ValueError(f"Qty tidak boleh di bawah kebutuhan pesanan ({float(order_qty):g}) — "
                         "kekurangan pesanan pelanggan akan tak terpenuhi.")
    line["quantity"] = qty
    line["subtotal"] = round(qty * float(line.get("est_price") or 0), 2)
    if order_qty is not None:
        line["extra_qty"] = round(qty - float(order_qty), 3)
    if line.get("quantity_base") is not None and old > 0:
        line["quantity_base"] = round(float(line["quantity_base"]) * qty / old, 3)
    line.setdefault("qty_history", []).append({
        "from": old, "to": qty, "by": actor.get("name", ""), "by_id": actor.get("id", ""),
        "at": now_iso(), "reason": reason.strip(),
        "lebih": await lebih_dari_kenaikan(pr, {**line, "quantity": old}, qty - old)})   # G1-H — bagian di atas kebutuhan pesanan khususnya
    total = round(sum(float(i.get("subtotal") or 0) for i in items), 2)
    upd: Dict[str, Any] = {"items": items, "total_est_amount": total, "updated_at": now_iso()}
    real = compute_realization({**pr, "items": items})
    upd["realization"] = real
    upd["realization_status"] = real.get("realization_status", pr.get("realization_status"))
    note = f"Qty baris {line_no} {old:g} → {qty:g} {line.get('unit') or ''}: {reason.strip()}"
    # Kenaikan nilai bisa menembus batas persetujuan atau menambah jenjang. G1-H — juga selagi PR-nya masih draf atau menunggu:
    # persetujuan selalu menilai isi yang terakhir, dan jenjang yang sudah ditandatangani menilai isi yang lama.
    if total > float(pr.get("total_est_amount") or 0):
        appr = await pr_persetujuan.potret(pr_persetujuan.nilai({**pr, "total_est_amount": total}), pr.get("entity_id") or "")
        if pr.get("status") != "approved" or appr["approval_required"]:
            ulang = pr.get("status") == "approved" or any(x.get("status") == "approved" for x in pr.get("approval_chain") or [])
            upd.update({**appr, "approved_by": None, "approved_at": None})
            if pr.get("status") == "approved":
                upd.update({"status": "pending_approval", "approval_status": "pending"})
            if ulang:
                note += ". Nilai naik, persetujuannya diulang dari awal"
    # G6-A — isi baris ditulis utuh: yang sedang/baru dibeli orang lain tidak boleh tertimpa catatan lama.
    hasil = await pintu_status.tulis(
        "purchase_requisitions", {"id": pr_id, "updated_at": pr.get("updated_at"), "saga_lock": {"$exists": False}},
        {"$set": upd, "$push": {"timeline": timeline_entry("line_qty_changed", note, actor.get("name", ""), reason.strip())}})
    if not hasil.matched_count:
        raise ValueError(f"{pr.get('number') or 'Permintaan ini'} baru saja dibeli atau diubah orang lain. Muat ulang lalu coba lagi.")
    # W2-REQ-07 — replan: reservasi PR (yang belum pindah ke MKO) dihitung ulang dari qty baru.
    from services import material_reservation_service as _mres
    await _mres.release(pr_id, f"replan qty baris {line_no}", actor.get("name", ""))
    await _mres.reserve_for_pr(pr_id, actor.get("name", ""))
    return safe_doc(await db.purchase_requisitions.find_one({"id": pr_id}, {"_id": 0}))


async def submit_requisition(pr_id: str) -> Dict[str, Any]:
    pr = await db.purchase_requisitions.find_one({"id": pr_id}, {"_id": 0})
    if not pr:
        raise ValueError("PR tidak ditemukan")
    if pr["status"] != "draft":
        raise ValueError("Hanya draft yang bisa disubmit")
    # Jika tak butuh approval → langsung approved. G1-H — dinilai dari isi yang diajukan, bukan isi saat drafnya dibuat.
    appr = await pr_persetujuan.potret(pr_persetujuan.nilai(pr), pr.get("entity_id") or "")
    new_status = "pending_approval" if appr["approval_required"] else "approved"
    appr_status = "pending" if new_status == "pending_approval" else "approved"
    sets = {**appr, "status": new_status, "approval_status": appr_status, "updated_at": now_iso()}
    if new_status == "approved":
        sets["approved_by"] = "system (auto)"
        sets["approved_at"] = now_iso()
    otomatis = {"aktor": "Sistem", "catatan": "Disetujui otomatis: tidak perlu persetujuan"} if new_status == "approved" else {}
    # Dinilai dari isi yang tadi dibaca: PR yang isinya berubah sesudah itu tidak ikut diajukan (409).
    await pintu_status.tulis("purchase_requisitions", {"id": pr_id}, {"$set": sets},
                             hanya_dari={"status": "draft", "updated_at": pr.get("updated_at")}, **otomatis)
    if new_status == "approved":
        from services import material_reservation_service as _mres
        await _mres.reserve_for_pr(pr_id)  # W2-REQ-07
    return safe_doc(await db.purchase_requisitions.find_one({"id": pr_id}, {"_id": 0}))


async def _assert_policy(pr: Dict[str, Any], actor: Dict[str, Any], action: str) -> None:
    """KP-T4 / KF-T6 — siapa boleh memutus jenjang yang sedang berjalan (`pr_persetujuan.penilaian`). Pintunya
    (`pr_persetujuan.setujui` / `tolak`) sudah menolak 403 dengan pesan yang sama; di sini penjaga untuk pemanggil lain."""
    pesan = (await pr_persetujuan.penilaian(pr, actor, action))["pesan"]
    if pesan:
        raise ValueError(pesan)


async def _pindah_status(pr: Dict[str, Any], patch: Dict[str, Any], *, putusan: bool = False, dorong: Optional[Dict[str, Any]] = None) -> None:
    """Tulis putusan HANYA bila statusnya masih sama dengan yang dibaca; dua orang memutus bersamaan → yang kedua ditolak.
    `putusan` (setuju/tolak): jenjang berjalan, nilai, dan baris yang dinilai juga harus masih sama."""
    sama = {k: pr[k] for k in ("approval_level_current", "total_est_amount", "updated_at") if putusan and k in pr}
    r = await pintu_status.tulis("purchase_requisitions", {"id": pr["id"], "status": pr["status"], **sama},
                                 {"$set": patch, **({"$push": dorong} if dorong else {})})
    if not r.matched_count:
        raise ValueError(f"PR {pr['number']} baru saja diubah orang lain. Muat ulang lalu coba lagi.")


async def approve_requisition(pr_id: str, actor: Dict[str, Any], notes: str = "") -> Dict[str, Any]:
    pr = await db.purchase_requisitions.find_one({"id": pr_id}, {"_id": 0})
    if not pr:
        raise ValueError("PR tidak ditemukan")
    if pr["status"] not in pr_persetujuan.MENUNGGU:
        raise ValueError(f"PR {pr['number']} sudah {pr['status']}")
    await _assert_policy(pr, actor, "approve")
    now, oleh = now_iso(), actor.get("name", "Admin")
    chain, kini, sisa = await pr_persetujuan.giliran(pr, actor)
    for x in [kini] if sisa else chain:   # jenjang terakhir (atau Admin): semua yang tersisa
        if x.get("status") != "approved":
            x.update({"status": "approved", "approved_by": oleh, "approved_by_id": actor.get("id", ""), "approved_at": now})
    if sisa:   # G1-H — dulu PR langsung disetujui sesudah jenjang pertama
        berikut = sisa[0]
        nama = [x.get("label") or f"Jenjang {x['level']}" for x in (kini, berikut)]
        await _pindah_status(pr, {
            "status": "pending_approval", "approval_status": "pending", "approval_required": True, "approval_chain": chain,
            "required_approval_role": berikut.get("required_role"), "approval_level_current": berikut["level"], "decision_notes": notes,
            "updated_at": now}, putusan=True, dorong={"timeline": timeline_entry("approved_level", f"{nama[0]} disetujui", oleh, f"Berikutnya {nama[1]}")})
        doc = await db.purchase_requisitions.find_one({"id": pr_id}, {"_id": 0})
        await catat_tingkat("purchase_requisitions", doc, kini, berikut, actor)
        return safe_doc(doc)
    await _pindah_status(pr, {
        "status": "approved", "approval_status": "approved", "approval_chain": chain, "approval_level_current": 0,
        "approved_by": oleh, "approved_at": now,
        "decision_notes": notes, "updated_at": now,
    }, putusan=True)
    from services import material_reservation_service as _mres
    await _mres.reserve_for_pr(pr_id, actor.get("name", ""))  # W2-REQ-07
    return safe_doc(await db.purchase_requisitions.find_one({"id": pr_id}, {"_id": 0}))


async def reject_requisition(pr_id: str, actor: Dict[str, Any], reason: str = "") -> Dict[str, Any]:
    pr = await db.purchase_requisitions.find_one({"id": pr_id}, {"_id": 0})
    if not pr:
        raise ValueError("PR tidak ditemukan")
    if pr["status"] not in pr_persetujuan.MENUNGGU:
        raise ValueError(f"PR {pr['number']} sudah {pr['status']}")
    await _assert_policy(pr, actor, "reject")   # KP-T4 — Aturan Persetujuan
    now = now_iso()
    await _pindah_status(pr, {
        "status": "rejected", "approval_status": "rejected",
        "rejected_by": actor.get("name", "Admin"), "rejected_at": now,
        "reject_reason": reason, "updated_at": now,
    }, putusan=True)
    from services import material_reservation_service as _mres
    await _mres.release(pr_id, "PR ditolak", actor.get("name", ""))  # W2-REQ-07
    return safe_doc(await db.purchase_requisitions.find_one({"id": pr_id}, {"_id": 0}))


async def cancel_requisition(pr_id: str, reason: str = "", actor_name: str = "") -> Dict[str, Any]:
    """Batalkan PR. UAT 24 Okt (audit UI tahap 2) — G4-11: layar kini meminta ALASAN pembatalan
    (dulu langsung POST); alasan & pelaku dicatat bila router meneruskannya (parameter opsional,
    pemanggil lama tetap berlaku)."""
    pr = await db.purchase_requisitions.find_one({"id": pr_id}, {"_id": 0})
    if not pr:
        raise ValueError("PR tidak ditemukan")
    if pr["status"] in PR_TERMINAL:
        raise ValueError(f"PR {pr['number']} sudah {pr['status']}")
    now = now_iso()
    patch: Dict[str, Any] = {"status": "cancelled", "updated_at": now}
    if reason or actor_name:
        patch.update({"cancel_reason": (reason or "").strip()[:500], "cancelled_by": actor_name,
                      "cancelled_at": now})
    await _pindah_status(pr, patch)
    from services import material_reservation_service as _mres
    await _mres.release(pr_id, f"PR dibatalkan: {reason.strip()}" if reason and reason.strip() else "PR dibatalkan",
                        actor_name or "Sistem")  # W2-REQ-07
    return safe_doc(await db.purchase_requisitions.find_one({"id": pr_id}, {"_id": 0}))


async def convert_to_po(pr_id: str, supplier_id: str, actor: Dict[str, Any],
                        warehouse_id: str = "", expected_delivery_date: str = "",
                        notes: str = "", *, supplier_reason: str = "", over_reason: str = "", dari_pesanan: bool = False,
                        line_nos: Optional[List[int]] = None) -> Dict[str, Any]:
    """Konversi PR approved → Purchase Order.

    FASE E: sejak routing per-baris diperkenalkan, fungsi ini **mendelegasikan** ke
    `pr_sourcing_service.realize_to_po` (semua baris ber-mode `purchase` yang masih terbuka).
    Perilaku lama tetap: bila SEMUA baris ber-mode `purchase` (kasus data lama & default),
    hasilnya identik — PR menjadi `converted` dengan `po_id`/`po_number` terisi.
    Baris ber-mode `makloon` TIDAK ikut (dipenuhi via `realize_to_makloon`).
    """
    from services.pr_sourcing_service import SourcingError, realize_to_po
    try:
        return await realize_to_po(
            pr_id, supplier_id=supplier_id, actor=actor, warehouse_id=warehouse_id, line_nos=line_nos,
            expected_delivery_date=expected_delivery_date, notes=notes, supplier_reason=supplier_reason, over_reason=over_reason,
            dari_pesanan=dari_pesanan)
    except SourcingError as exc:
        raise ValueError(str(exc)) from exc



# ─── Reorder Point / Replenishment (Depth #2b) ───────────────────────────────

def _belum_jadi_po(it: Dict[str, Any]) -> float:
    """Sisa baris PR yang belum dibeli. Yang sudah jadi PO sudah terhitung di `on_order` (atau di stok sesudah diterima); yang
    menjadi order makloon tetap dihitung di sini karena `on_order` hanya membaca PO."""
    makloon = sum(float(r.get("qty") or 0) for r in it.get("realizations") or [] if r.get("type") == "makloon_order" and not r.get("voided"))
    return max(float(it.get("quantity") or 0) - float(it.get("realized_qty") or 0) + makloon, 0.0)


#: Kolom barang yang dipakai saran beli: isi baris, konversi satuan (`uom_service`), dan tahap barang (`rnd_gate`).
#: Titik pesan menambah `titik_pesan.KOLOM`.
_KOLOM_SARAN = {k: 1 for k in (
    "id", "sku", "name", "base_unit", "supplier", "price", "harga_pokok", "status", "lifecycle", "uom_conversions",
    "gramasi", "lebar", "lebar_inch", "kg_per_meter", "dibuat_dari", "needs_review", "needs_review_reasons")}


async def reorder_suggestions(entity_id: Optional[str] = None, ctx: Any = None, *,
                              idx: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """Saran replenishment: produk dgn titik pesan berlaku > 0 (`services/titik_pesan.py`) yang proyeksi stok
    (available + on_order + on_request) <= reorder_point. Menghindari double-order
    via on_order (PO terbuka) DAN double-request via on_request (PR terbuka belum
    jadi PO — R1-05). Baris menyertakan `on_request` & `existing_prs` untuk badge.
    Fase 5: +avg_daily_sold & suggested_rop (velocity×(lead+safety)) per baris, dan
    `rop_candidates` = produk bergerak yang BELUM punya ROP (usulan set ROP)."""
    # G5-D — semua barang aktif, kolom yang dipakai saja (dulu 2.000 barang pertama dengan dokumen utuh).
    from services import rnd_gate, titik_pesan as _tp
    products = await db.products.find({"status": "active"}, {"_id": 0, **_KOLOM_SARAN, **_tp.KOLOM}).to_list(None)

    # K-04 (keputusan pemilik 26 Okt 2026) — "Tersedia" = definisi TUNGGAL berbasis roll yang sama dengan papan stok
    # (`services/stock_availability.py`): roll siap jual (bukan diblokir/karantina/ditahan) dikurangi yang dipesan,
    # gudang terdaftar saja (G4-24: saldo yatim gudang uji yang dihapus tidak ikut), dikurangi cadangan makloon.
    from services.stock_availability import available_by_product
    avail: Dict[str, float] = await available_by_product(entity_id, idx=idx)

    # on_order per produk (Σ qty-received pada PO terbuka), owner-scoped bila entity_id
    po_q: Dict[str, Any] = {"status": {"$in": list(OPEN_PO_STATUSES)}}
    if entity_id and entity_id != "all":
        po_q["entity_id"] = entity_id
    on_order: Dict[str, float] = {}
    # FIX-2 (B3a DUP-2/SCH-3) — sisa PO dalam SATUAN DASAR lewat satu rumus (`stock_figures.po_open_base_qty`); dulu
    # qty dokumen mentah (PO per roll/yard dijumlah dengan Tersedia meter/kg). Status PO saran reorder sengaja tetap
    # memuat `waiting_approval` (mencegah PO ganda), berbeda dari "barang datang" ATP.
    from services.stock_figures import po_open_base_qty
    async for po in db.purchase_orders.find(po_q, {"_id": 0, "items": 1}):
        for it in po.get("items", []):
            gap = po_open_base_qty(it)
            if gap > 0 and it.get("product_id"):
                on_order[it["product_id"]] = on_order.get(it["product_id"], 0.0) + gap

    # G5-B — yang sudah tiba dan menunggu periksa mutu belum "Tersedia" dan bukan lagi sisa PO: tetap barang yang sudah dibeli.
    from services.pasokan_bebas import di_karantina
    for r in await di_karantina():
        if not entity_id or entity_id == "all" or r["owner_entity_id"] == entity_id:
            on_order[r["product_id"]] = on_order.get(r["product_id"], 0.0) + r["qty"]

    # R1-05 — on_request per produk (Σ qty PR TERBUKA yang belum dikonversi ke PO),
    #   owner-scoped bila entity_id. Tanpa ini, item yang SUDAH punya PR tetap muncul
    #   di saran reorder → risiko PR ganda (bug R1-05). Sekaligus kumpulkan nomor PR
    #   terbuka per produk (`existing_prs`) untuk badge transparan di UI.
    pr_q: Dict[str, Any] = {"status": {"$in": list(OPEN_PR_STATUSES)}}
    if entity_id and entity_id != "all":
        pr_q["entity_id"] = entity_id
    # G1-H (X1-03) — dijumlah dalam satuan dasar (dulu 100 meter dijumlah sebagai 100 yard dengan Tersedia).
    from services import uom_rules_service as uomr
    prod_by_id, mesin = {p["id"]: p for p in products}, await uomr.load_engine(entity_id if entity_id != "all" else "")
    on_request: Dict[str, float] = {}
    existing_prs: Dict[str, List[str]] = {}
    async for pr in db.purchase_requisitions.find(pr_q, {"_id": 0, "number": 1, "items": 1}):
        for it in pr.get("items", []):
            pid = it.get("product_id")
            sisa = _belum_jadi_po(it)
            if not pid or sisa <= 0:
                continue
            try:
                jml = await uomr.jumlah_dasar(it, prod_by_id.get(pid) or {}, sisa, engine=mesin)
            except uomr.UomRuleError:   # PR lama bersatuan tanpa aturan: angka dokumennya, seperti sebelumnya
                jml = sisa
            on_request[pid] = on_request.get(pid, 0.0) + jml
            lst = existing_prs.setdefault(pid, [])
            if pr.get("number") and pr["number"] not in lst:
                lst.append(pr["number"])

    # supplier preferensi via master (match nama supplier produk → suppliers)
    from services.vendor_kind import Q_PRODUK   # G4-C (VB-1) — vendor non-produk bukan calon pemasok PR
    suppliers = await db.suppliers.find(dict(Q_PRODUK), {"_id": 0, "id": 1, "name": 1, "lead_time_days": 1}).to_list(None)
    sup_by_name = {s["name"]: s for s in suppliers}

    from services.supplier_service import resolve_price
    from services.stock_analytics_service import product_sales_velocity
    from services.config_service import get_effective_settings
    from datetime import timedelta
    from services.book_date import hari_ini
    today = hari_ini()

    # Fase 5 — ROP dinamis berbasis kecepatan jual (window & safety configurable).
    rcfg = ((await get_effective_settings(entity_id if entity_id and entity_id != "all" else None))
            .get("inventory", {}) or {}).get("reorder", {}) or {}
    window = int(rcfg.get("velocity_window_days", 90))
    safety_days = int(rcfg.get("safety_days", 7))
    velocity = await product_sales_velocity(ctx, entity_id, window) if ctx is not None else {}

    # T-09 (audit 2026-09) — samakan aturan dengan hilirnya (`rnd_gate.assert_orderable`
    # saat BUAT PR): mode `block` → produk belum-produksi disembunyikan dari saran;
    # `warn` → tetap tampil dengan penanda; `off` → apa adanya. Saringan keras yang
    # mengabaikan mode akan memutus alur yang sah pada mode `warn`.
    lc_mode = await rnd_gate.enforcement_mode(entity_id if entity_id and entity_id != "all" else "")

    async def _supplier_lead(p: Dict[str, Any], qty: float):
        pref = sup_by_name.get(p.get("supplier", ""), {})
        pref_id = pref.get("id", "")
        resolved = await resolve_price(pref_id, p["id"], qty, muat={
            "produk": p, "entri": harga_beli.get((pref_id, p["id"])) or [], "pemasok": pref}) if pref_id else {}
        lead = int(resolved.get("lead_time_days", 0) or 0) or int(pref.get("lead_time_days", 0) or 0)
        return pref, pref_id, resolved, lead

    # G1-I (X1-12) — titik pesan yang berlaku: milik barang, atau bawaan PT; BS kiloan tidak pernah disarankan.
    bawaan = await _tp.bawaan(entity_id or "")
    harga_beli: Dict[tuple, List[Dict[str, Any]]] = {}   # G5-D — daftar harga pemasok sekali baca, bukan per barang
    async for e in db.supplier_price_lists.find({"status": "active"}, {"_id": 0}):
        harga_beli.setdefault((e.get("supplier_id"), e.get("product_id")), []).append(e)
    rows = []
    rop_candidates = []
    for p in products:
        if p.get("bs_kiloan"):
            continue
        pid = p["id"]
        lc_orderable = rnd_gate.is_orderable(p)
        if lc_mode == "block" and not lc_orderable:
            continue
        vel = velocity.get(pid, {})
        avg_daily = float(vel.get("avg_daily", 0) or 0)
        av = round(avail.get(pid, 0.0), 2)
        oo = round(on_order.get(pid, 0.0), 2)
        orq = round(on_request.get(pid, 0.0), 2)  # R1-05 — PR terbuka (belum jadi PO)
        projected = round(av + oo + orq, 2)
        rop, roq = _tp.berlaku(p, bawaan)

        if rop > 0:
            if projected > rop:
                continue
            suggested = roq if roq > 0 else round(rop - projected, 2)
            if suggested <= 0:
                suggested = round(max(rop - projected, 0.0), 2)
            pref, pref_id, resolved, lead = await _supplier_lead(p, suggested)
            est_price = float(resolved.get("price", 0) or 0) if resolved.get("price", 0) else \
                float(p.get("harga_pokok", 0) or p.get("price", 0) or 0)
            eta = (today + timedelta(days=lead)).isoformat() if lead > 0 else ""
            suggested_rop = round(avg_daily * (lead + safety_days), 2) if avg_daily > 0 else 0.0
            rows.append({
                "product_id": pid, "sku": p.get("sku", ""), "product_name": p.get("name", ""),
                "unit": resolved.get("unit") or p.get("base_unit", "meter"),
                "available": av, "on_order": oo, "on_request": orq, "projected": projected,
                "existing_prs": existing_prs.get(pid, []),  # R1-05 — badge "Sudah ada PR #…"
                "reorder_point": rop, "reorder_qty": roq, "suggested_qty": suggested,
                "est_price": round(est_price, 2),
                "price_source": resolved.get("source", "product_fallback"),
                "lead_time_days": lead, "expected_arrival_date": eta,
                "preferred_supplier_id": pref_id,
                "preferred_supplier_name": pref.get("name", p.get("supplier", "")),
                "avg_daily_sold": round(avg_daily, 3),
                "suggested_rop": suggested_rop,
                "rop_source": "manual" if _tp.sendiri(p) else "bawaan",
                "lifecycle": rnd_gate.lifecycle_of(p),
                "lifecycle_warning": (lc_mode == "warn" and not lc_orderable),
            })
        elif avg_daily > 0:
            # Produk bergerak tapi BELUM punya ROP → sarankan ROP berbasis velocity.
            nominal_qty = max(round(avg_daily * safety_days, 2), 1.0)
            pref, pref_id, resolved, lead = await _supplier_lead(p, nominal_qty)
            suggested_rop = round(avg_daily * (lead + safety_days), 2)
            if suggested_rop <= 0:
                continue
            rop_candidates.append({
                "product_id": pid, "sku": p.get("sku", ""), "product_name": p.get("name", ""),
                "unit": p.get("base_unit", "meter"),
                "available": av, "on_order": oo, "on_request": orq, "projected": projected,
                "existing_prs": existing_prs.get(pid, []),  # R1-05 — transparansi PR terbuka
                "avg_daily_sold": round(avg_daily, 3), "lead_time_days": lead,
                "suggested_rop": suggested_rop,
                "suggested_qty": round(max(suggested_rop - projected, 0.0), 2),
                "preferred_supplier_id": pref_id,
                "preferred_supplier_name": pref.get("name", p.get("supplier", "")),
                "below_suggested": projected <= suggested_rop,
            })

    rows.sort(key=lambda r: (r["projected"] - r["reorder_point"]))
    rop_candidates.sort(key=lambda r: -r["avg_daily_sold"])
    return {"items": rows, "count": len(rows),
            "rop_candidates": rop_candidates, "rop_candidate_count": len(rop_candidates),
            "config": {"velocity_window_days": window, "safety_days": safety_days},
            "entity_id": entity_id or "all", "generated_at": now_iso()}
