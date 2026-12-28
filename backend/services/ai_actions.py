"""Tanya KN — draf tindakan dari jawaban AI. Tidak ada yang tersimpan/terkirim sebelum pengguna menekan Setujui.

Jenis: `draft_po` (PO ke supplier), `collection_followup` (pengingat tagih ke sales),
`customer_followup` (daftar follow-up pelanggan tidak aktif ke sales).

AG-T1 (AG-01, AG-02) — status kartu hanya maju: `pending → running → confirmed | failed`, `pending → dismissed | expired`;
tidak pernah kembali ke `pending`. Kartu berlaku `ai.kartu_masa_berlaku_jam` (per PT kartu) dan hanya bisa disetujui
saat PT aktif = PT kartu. Pemeriksaan izin & isian dijalankan SEBELUM klaim; hasil (nomor PO / pengingat) disimpan
bertahap, sehingga kartu yang gagal di tengah mencatat yang sudah jadi dan tidak bisa diulang.

AG-T3 (b) — draf PO dijalankan lewat endpoint layar `POST /api/purchase-orders` (pintu aplikasi sendiri `SelfApi` mode
tulis, sesi & PT pengguna, kunci `<id kartu>:<urutan>`). Pengingat ke sales tetap `create_notification` — satu-satunya
pengecualian karena tidak ada endpoint layarnya. Kartu golongan A/B baru ada di `services/ai_cards.py`.
"""
from __future__ import annotations

import copy
from datetime import datetime, timedelta, timezone
from typing import Any, Awaitable, Callable, Dict, List, Optional

from fastapi import HTTPException

from db import db
from core_utils import new_id, now_iso
from dependencies import audit, denied, has_permission
from services import analytics_engine as engine
from services.analytics_time import now_wib
from services.config_resolver import value_of

TYPES = ("draft_po", "collection_followup", "customer_followup")
MAX_LINES = 30
#: Batas teknis (bukan aturan bisnis): kartu `running` yang tidak berubah selama ini dianggap prosesnya mati.
RUNNING_STALE_MINUTES = 10
KUNCI_MASA_BERLAKU = "ai.kartu_masa_berlaku_jam"
MSG_SEMUA_PT = "Pilih satu PT dulu. Tindakan tidak bisa disiapkan dalam mode Semua PT."
MSG_KEDALUWARSA = "Draf ini sudah kedaluwarsa. Minta asisten menyiapkannya lagi."
MSG_SUDAH_DIPROSES = "Draf ini sudah diproses"
MSG_TANPA_AKSES_PT = "Anda tidak lagi punya akses ke PT draf ini."
MSG_PROSES_MATI = "Proses berhenti sebelum selesai. Periksa daftar PO sebelum meminta draf baru."
#: AG-T3 — kartu golongan A/B (`services/ai_cards.py`) yang prosesnya mati: hasilnya tidak pasti.
MSG_PROSES_MATI_KARTU = "Proses berhenti sebelum selesai. Periksa dokumennya sebelum meminta kartu baru."


async def _tujuan(entity_id: str, product_ids: List[str]) -> Dict[str, Any]:
    """PP-07 — lokasi kirim yang diusulkan: tempat barang ini terakhir dikirim untuk PT ini, atau lokasi bawaan PT-nya. Hanya usulan; di
    kartunya bisa diganti. Dulu gudang pertama menurut urutan kode dipakai tanpa bertanya."""
    from services import site_receiving_service as srs
    akhir = await db.purchase_orders.find_one({"entity_id": entity_id, "items.product_id": {"$in": product_ids}, "status": {"$nin": ["cancelled", "rejected"]},
                                               "ship_to_site_id": {"$nin": ["", None]}}, {"_id": 0, "ship_to_site_id": 1}, sort=[("created_at", -1)])
    for sid in dict.fromkeys(x for x in ((akhir or {}).get("ship_to_site_id"), await srs.default_site_for_entity(entity_id)) if x):
        try:
            return await srs.resolve_destination(entity_id, sid)
        except HTTPException:
            continue
    return {"warehouse": {"id": "", "name": ""}, "site_id": "", "site_name": ""}


async def _draft_po(args, user, sc, entity_id) -> Dict[str, Any]:
    """Isian awal form Buat PO per pemasok. Jumlah dan satuannya yang diminta orang; harga dihitung ke satuan itu dan kosong bila belum
    diketahui (PP-07: dulu 400 yard menjadi 400 meter atau 400 roll karena satuannya diganti satuan harga)."""
    from services import grade_service, harga_beli, pemasok_barang
    from services.po_susun import perkiraan_datang
    from services.pr_sourcing_service import permintaan_disetujui
    if not await sc.allowed((("purchase_order", "create"),)):
        raise engine.AnalyticsError("Anda belum punya akses untuk membuat Pesanan Pembelian (PO), jadi draf PO tidak bisa "
                                    "disiapkan.")
    items = [i for i in (args.get("items") or []) if float(i.get("quantity") or 0) > 0][:MAX_LINES]
    if not items:
        raise engine.AnalyticsError("Draf PO butuh minimal satu barang dengan qty > 0.")
    prods = {p["id"]: p async for p in db.products.find({"id": {"$in": [i["product_id"] for i in items]}}, {"_id": 0})}
    missing = [i["product_id"] for i in items if i["product_id"] not in prods]
    if missing:
        raise engine.AnalyticsError(f"Produk tidak dikenal: {', '.join(missing)} — pakai id dari find_entities/forecast.")
    fixed_sup = args.get("supplier_id") or ""
    auto = await pemasok_barang.untuk(prods.values(), entity_id) if not fixed_sup else {}
    tujuan = await _tujuan(entity_id, list(prods))
    groups: Dict[str, Dict[str, Any]] = {}
    for it in items:
        prod = prods[it["product_id"]]
        sid = fixed_sup or (auto.get(it["product_id"]) or {}).get("id") or ""
        if not sid:
            raise engine.AnalyticsError(f"Supplier untuk {prod['name']} belum diketahui — sebutkan supplier_id.")
        g = groups.setdefault(sid, {"supplier_id": sid, "warehouse_id": tujuan["warehouse"]["id"], "warehouse_name": tujuan["warehouse"].get("name", ""),
                                    "ship_to_site_id": tujuan["site_id"], "ship_to_site_name": tujuan["site_name"], "items": [], "_ikut": []})
        if any(x["product_id"] == it["product_id"] for x in g["items"]):
            continue
        qty, satuan = round(float(it["quantity"]), 2), it.get("unit") or prod.get("base_unit") or "meter"
        src = await harga_beli.cari(supplier_id=sid, product_id=prod["id"], qty=qty, unit=satuan, entity_id=entity_id, prod=prod)
        g["items"].append({"product_id": prod["id"], "product_name": prod["name"], "sku": prod.get("sku", ""), "quantity": qty, "unit": satuan,
                           **harga_beli.paket(src), "price_source": src["source"], "price_note": harga_beli.SUMBER[src["source"]] if src["price"] > 0
                           else harga_beli.pesan_belum_ada(src, prod),
                           "expected_grade": src["expected_grade"] or grade_service.resolve_expected_grade("", prod, allow_derive=True)["grade"]})
        g["_ikut"].append({"_ikut": {"lama_kirim": src["lead_time_days"]}})
    pemasok = {s["id"]: s async for s in db.suppliers.find({"id": {"$in": list(groups)}}, {"_id": 0})}
    at = await harga_beli.aturan(entity_id)
    for sid, g in groups.items():
        if sid not in pemasok:
            raise engine.AnalyticsError(f"Supplier {sid} tidak ditemukan.")
        # Satu PO satu dasar PPN, disimpan di kartunya bersama harganya; harga dari sumber yang dasarnya lain dihitung ke sana.
        g["price_includes_ppn"] = harga_beli.pilih_dasar([i["price_includes_ppn"] for i in g["items"] if i["price"] > 0], at["termasuk_ppn"])
        for i in g["items"]:
            i["price"] = harga_beli.ubah_ppn(i["price"], i.pop("price_includes_ppn"), g["price_includes_ppn"], at["faktor"])
        g["supplier_name"] = pemasok[sid].get("name", "")
        g["expected_delivery_date"] = perkiraan_datang("", g.pop("_ikut"), {"doc": pemasok[sid]})
        g["open_requests"] = await permintaan_disetujui([i["product_id"] for i in g["items"]], entity_id)
    rows = [{"supplier": g["supplier_name"], "product": i["product_name"], "quantity": i["quantity"], "unit": i["unit"], "price": i["price"] or None,
             "discount_percent": i["discount_percent"], "price_includes_ppn": g["price_includes_ppn"], "price_note": i["price_note"],
             "value": round(i["quantity"] * i["price"] * (1 - i["discount_percent"] / 100), 2) or None, "ship_to": g["ship_to_site_name"],
             "already_requested": [f"{t['number']} {t['sisa']:g} {t['unit']}" for t in g["open_requests"] if t["product_id"] == i["product_id"]]}
            for g in groups.values() for i in g["items"]]
    return {"pos": list(groups.values()), "rows": rows}


async def _kartu_tagih(sc, cids: List[str]) -> List[Dict[str, Any]]:
    """PLG-AKHIR (R-T14d, I5) — pengingat tagih per (toko, PENANGGUNG JAWAB TAGIH): pesanan lewat tempo di PT kartu
    (`ai_tools._ar_orders`: PT pesanan; asisten sales = pesanan yang ia tagih/lihat, O1-6); `sales_id`/`sales` = penagih
    pesanan (penerima notifikasi), bukan pemegang toko kini. Gabung per id pelanggan (PLG-T7: nama toko hidup)."""
    from services.ai_tools import _ar_orders
    rows = await _ar_orders(sc, True, 500, {"id": {"$in": cids}} if cids else None, with_id=True)
    ids = sorted({o.get("customer_id") or "" for o in rows} - {""})
    nama = {c["id"]: c.get("name") or ""
            async for c in db.customers.find({"id": {"$in": ids}}, {"_id": 0, "id": 1, "name": 1})}
    pj = sorted({o.get("penanggung_jawab_id") or "" for o in rows} - {""})
    sales = {u["id"]: u.get("name", "")
             async for u in db.users.find({"id": {"$in": pj}}, {"_id": 0, "id": 1, "name": 1})}
    out: Dict[tuple, Dict[str, Any]] = {}
    for o in rows:
        cid, sid = o.get("customer_id") or "", o.get("penanggung_jawab_id") or ""
        if not cid:
            continue
        r = out.setdefault((cid, sid), {"customer_id": cid, "customer": nama.get(cid) or o.get("customer") or "",
                                         "sales_id": sid, "sales": sales.get(sid, ""), "orders": [], "outstanding": 0.0,
                                         "max_days_overdue": 0})
        r["orders"].append(o["number"])
        r["outstanding"] = round(r["outstanding"] + float(o["outstanding"] or 0), 2)
        r["max_days_overdue"] = max(r["max_days_overdue"], int(o["days_overdue"] or 0))
    return sorted(out.values(), key=lambda r: -r["outstanding"])


async def _reminders(action_type, args, user, sc) -> Dict[str, Any]:
    if not await sc.allowed((("order", "view"),)):
        raise engine.AnalyticsError("Data pelanggan tidak tersedia untuk peran Anda.")
    cids = [c for c in (args.get("customer_ids") or []) if c][:50]
    out: List[Dict[str, Any]] = []
    if action_type == "collection_followup":
        out = await _kartu_tagih(sc, cids)
    else:
        # PLB-T11 — SATU hitungan "tanpa belanja" (`customer_dormancy` lewat `customer_movement.toko_tanpa_belanja`):
        # penyisiran otomatis = toko yang melewati batas hari PT-nya (bukan angka 60 tetap); toko yang diminta
        # eksplisit (`customer_ids`) tetap dimuat apa adanya.
        from services.customer_movement import toko_tanpa_belanja
        for t in (await toko_tanpa_belanja(sc.entity_ids, hari_ini=now_wib().date().isoformat(),
                                           sales_id=sc.sales_only or "", customer_ids=cids or None))[:50]:
            out.append({"customer_id": t["customer_id"], "customer": t["name"], "sales_id": t["sales_id"],
                        "sales": t["sales_name"], "last_order": t["last_order_at"] or "—"})
    if not out:
        raise engine.AnalyticsError("Tidak ada pelanggan yang cocok untuk tindakan ini.")
    return {"reminders": out[:50], "rows": out[:50]}


def _waktu(iso: Any) -> Optional[datetime]:
    try:
        d = datetime.fromisoformat(str(iso).replace("Z", "+00:00"))
    except (TypeError, ValueError):
        return None
    return d if d.tzinfo else d.replace(tzinfo=timezone.utc)


async def _masa_berlaku(entity_id: str) -> timedelta:
    """Masa berlaku kartu untuk PT kartu (dipakai saat membaca kartu lama tanpa `expires_at`)."""
    return timedelta(hours=int(await value_of(KUNCI_MASA_BERLAKU, {"entity_id": entity_id})))


async def _nama_pt(entity_id: str) -> str:
    e = await db.business_entities.find_one({"id": entity_id}, {"_id": 0, "short_name": 1, "name": 1, "legal_name": 1}) or {}
    return e.get("short_name") or e.get("name") or e.get("legal_name") or "PT lain"


async def propose_action(args, user, ctx, session_id=None) -> Dict[str, Any]:
    at = args.get("action_type")
    if at not in TYPES:
        raise engine.AnalyticsError("Jenis tindakan tidak dikenal.")
    # AG-T1 — kartu selalu milik PT aktif; mode "Semua PT" hanya baca (02 §3.4 N3), jadi tidak menyiapkan tindakan.
    if getattr(ctx, "view_all", False) or ctx.active_entity_id in ("", "all"):
        raise engine.AnalyticsError(MSG_SEMUA_PT)
    sc = await engine.build_scope(user, ctx)
    entity_id = ctx.active_entity_id
    body = await (_draft_po(args, user, sc, entity_id) if at == "draft_po" else _reminders(at, args, user, sc))
    title = {"draft_po": "Draf purchase order", "collection_followup": "Pengingat penagihan ke sales",
             "customer_followup": "Follow-up pelanggan tidak aktif"}[at]
    jam = int(await value_of(KUNCI_MASA_BERLAKU, {"entity_id": entity_id}))   # AG-T1 — nilai PT kartu saat dibuat
    dibuat = datetime.now(timezone.utc)
    doc = {"id": new_id("aiact"), "type": at, "status": "pending", "title": title,
           "reason": str(args.get("reason") or "")[:500], "note": str(args.get("note") or "")[:500],
           "payload": {k: v for k, v in body.items() if k != "rows"}, "user_id": user["id"], "user_name": user.get("name", ""),
           "entity_id": entity_id, "session_id": session_id or "", "created_at": dibuat.isoformat(),
           "expires_at": (dibuat + timedelta(hours=jam)).isoformat()}
    # AG-T3 — satu kartu `pending` per percakapan (indeks `uq_pending_session`): kartu sebelumnya `superseded`.
    from services.ai_cards import insert_card
    await insert_card(doc)
    return {"proposal_id": doc["id"], "action_type": at, "title": title, "rows": body["rows"],
            "instruction": f"Sisipkan blok ```kn-action\n{{\"proposal_id\": \"{doc['id']}\"}}\n``` agar pengguna bisa menyetujui."}


async def _segarkan(doc: Dict[str, Any]) -> Dict[str, Any]:
    """Kedaluwarsa & proses mati diterapkan saat kartu dibaca (data lama ikut, tanpa skrip migrasi)."""
    now = datetime.now(timezone.utc)
    if doc.get("status") in ("pending", "awaiting_second"):   # AG-T5 — kartu menunggu orang kedua juga kedaluwarsa
        exp = doc.get("expires_at") or ((_waktu(doc.get("created_at")) or now) + await _masa_berlaku(doc["entity_id"])).isoformat()
        doc["expires_at"] = exp   # kartu lama: dihitung dari created_at + pengaturan PT kartu, tidak disimpan
        if (_waktu(exp) or now) <= now:
            res = await db.ai_action_proposals.update_one(
                {"id": doc["id"], "status": doc["status"]},
                {"$set": {"status": "expired", "finished_at": now.isoformat(), "updated_at": now.isoformat()}})
            if res.modified_count:
                doc.update(status="expired", finished_at=now.isoformat())
            else:
                return await db.ai_action_proposals.find_one({"id": doc["id"]}, {"_id": 0}) or doc
    elif doc.get("status") == "running":
        terakhir = doc.get("updated_at") or doc.get("started_at") or doc.get("created_at")
        if (_waktu(terakhir) or now) < now - timedelta(minutes=RUNNING_STALE_MINUTES):
            flt: Dict[str, Any] = {"id": doc["id"], "status": "running"}
            if doc.get("updated_at"):
                flt["updated_at"] = doc["updated_at"]
            upd = {"status": "failed", "error": MSG_PROSES_MATI, "finished_at": now.isoformat(), "updated_at": now.isoformat()}
            if doc.get("class"):   # AG-T3 — kartu baru: galat bersandi `uncertain` (hasil tidak pasti)
                upd.update(error=MSG_PROSES_MATI_KARTU, error_code="uncertain",
                           result={"status_code": 0, "document": None, "gl_status": None, "message": MSG_PROSES_MATI_KARTU})
            res = await db.ai_action_proposals.update_one(flt, {"$set": upd})
            if res.modified_count:
                doc.update(upd)
            else:
                return await db.ai_action_proposals.find_one({"id": doc["id"]}, {"_id": 0}) or doc
    return doc


async def load(pid: str, user: Dict[str, Any]) -> Dict[str, Any]:
    doc = await db.ai_action_proposals.find_one({"id": pid}, {"_id": 0})
    from dependencies import has_permission
    if not doc or (doc["user_id"] != user["id"] and not await has_permission(user, "ai", "configure")):   # PR-T2
        raise HTTPException(status_code=404, detail="Draf tindakan tidak ditemukan")
    doc = await _segarkan(doc)
    doc["entity_name"] = await _nama_pt(doc.get("entity_id") or "")
    return doc


#: Isian kepala form Buat PO yang boleh diganti di kartu sebelum disetujui.
_KEPALA = ("ship_to_site_id", "expected_delivery_date", "notes", "payment_term_code", "tax_mode", "price_includes_ppn", "order_discount_percent",
           "budget_dimension", "budget_key", "route_reason", "over_reason", "supplier_reason", "pr_refs")
_BARIS = ("quantity", "unit", "price", "discount_percent", "expected_grade", "qty_rolls", "unit_factor", "unit_factor_to", "inspection_requested")


def _apply_edits(pos: List[Dict[str, Any]], edits: Optional[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Isi kartu sesudah disentuh orangnya. Barisnya menyebut barangnya = isi form Buat PO yang lengkap: barang yang dikeluarkan tidak
    dipesan, yang ditambahkan ikut dipesan. Tanpa itu = hanya jumlah yang diganti di kartunya. Pemasoknya tetap; jumlah nol tidak dipesan."""
    for ke, po in enumerate(pos):
        po["ke"] = ke   # urutannya di kartu, juga sesudah PO yang dikosongkan dikeluarkan
    for pi, po in enumerate((edits or {}).get("pos") or []):
        if pi >= len(pos):
            break
        if (tgl := po.get("expected_delivery_date")) is not None and tgl != pos[pi].get("expected_delivery_date"):
            pos[pi]["tanggal_dipilih"] = True   # selain itu tanggal di kartu hanya perkiraan dari lama kirimnya
        for k in _KEPALA:
            if po.get(k) is not None:
                pos[pi][k] = po[k]
        baris = {x["product_id"]: x for x in pos[pi]["items"]}
        if form := [it for it in po.get("items") or [] if it.get("product_id")]:
            pos[pi]["items"] = [baris.get(it["product_id"]) or {"product_id": it["product_id"], "product_name": "", "quantity": 0.0} for it in form]
        for tuju, it in zip(pos[pi]["items"], form or po.get("items") or []):
            if "quantity" in it and it["quantity"] in (None, ""):   # kosong bukan nol: nol berarti barangnya memang tidak dipesan
                raise HTTPException(status_code=400, detail=f"Isi jumlah {tuju.get('product_name') or 'barangnya'}, atau tulis 0 bila tidak jadi dipesan.")
            for k in _BARIS:
                if it.get(k) is not None:
                    tuju[k] = max(0.0, float(it[k])) if k == "quantity" else it[k]
            # Harga yang tidak tampil bagi pembukanya dikirim nol: dicari lagi saat PO-nya dibuat, beserta diskonnya, menurut jumlah, satuan, dan
            # dasar PPN di form itu. Harga kartunya milik satuan dan dasar PPN semula, jadi tidak ditempelkan begitu saja.
            if form and not float(it.get("price") or 0) > 0:
                tuju.update(price=0.0, cari_harga=True)
                if it.get("discount_percent") is None:
                    tuju.pop("discount_percent", None)
    for po in pos:
        po["items"] = [i for i in po["items"] if i["quantity"] > 0]
    return [po for po in pos if po["items"]]


Simpan = Callable[[str], Awaitable[None]]


async def _po_siap(doc, user, edits) -> List[Dict[str, Any]]:
    """Langkah 4 `confirm`: izin & isian diperiksa sebelum klaim — galat di sini tidak mengubah status kartu."""
    if not await has_permission(user, "purchase_order", "create"):
        raise denied([("purchase_order", "create")])   # 02 §3.1 Z6 — kalimat izin, bukan "peran Anda tidak boleh"
    pos = _apply_edits(copy.deepcopy(doc["payload"]["pos"]), edits)
    if not pos:
        raise HTTPException(status_code=400, detail="Semua qty nol — tidak ada PO yang dibuat")
    # PP-07 — yang belum lengkap ditolak di sini, selagi kartunya masih bisa dilengkapi (kartu yang gagal tidak bisa diulang).
    from services import harga_beli
    nama = {p["id"]: p.get("name") or p.get("sku") or "" async for p in db.products.find(
        {"id": {"$in": [i["product_id"] for po in pos for i in po["items"] if not i.get("product_name")]}}, {"_id": 0, "id": 1, "name": 1, "sku": 1})}
    for po in pos:
        for i in po["items"]:
            i["product_name"] = i.get("product_name") or nama.get(i["product_id"]) or i["product_id"]
        if not (po.get("ship_to_site_id") or po.get("warehouse_id")):
            raise HTTPException(status_code=400, detail=f"Pilih dulu lokasi kirim PO {po['supplier_name']}.")
        for i in po["items"]:
            if i.pop("cari_harga", False):
                src = await harga_beli.cari(supplier_id=po["supplier_id"], product_id=i["product_id"], qty=float(i["quantity"]), unit=i.get("unit") or "",
                                            entity_id=doc["entity_id"], termasuk_ppn=po.get("price_includes_ppn"))
                i.update({k: v for k, v in harga_beli.paket(src).items() if k == "price" or (k == "discount_percent" and i.get(k) is None)})
            if not float(i.get("price") or 0) > 0:
                raise HTTPException(status_code=400, detail=i.get("price_note") or f"Isi dulu harga {i['product_name']}.")
            if not i.get("expected_grade"):
                raise HTTPException(status_code=400, detail=f"Pilih dulu grade {i['product_name']}.")
    return pos


async def _exec_po(doc, user, pos, simpan: Simpan, token: str = "") -> None:
    """AG-T3 (b) — tiap PO lewat endpoint layar `POST /api/purchase-orders` (pintu aplikasi sendiri, izin & PT pengguna),
    kunci idempotensi `<id kartu>:<urutan>`; pemanggilan `_create_po_core` langsung dicabut. PT = header PT kartu (tidak
    dikirim di isi permintaan, N1). Hasil sebagian AG-T1 tetap: tiap nomor PO disimpan sebelum PO berikutnya."""
    from schemas_purchasing import POItemCreate
    from services.ai_self_api import SelfApi, SelfApiError
    ulang = f":{doc['percobaan']}" if doc.get("percobaan") else ""   # isinya berubah sesudah alasannya dilengkapi: kunci baru
    api = SelfApi(None, token=token, entity_header=doc["entity_id"], read_only=False, card_id=doc["id"])
    try:
        for urutan, g in enumerate(pos):
            body = {**{k: g[k] for k in _KEPALA if g.get(k) is not None and (k != "expected_delivery_date" or g.get("tanggal_dipilih"))}, "supplier_id": g["supplier_id"], "warehouse_id": "" if g.get("ship_to_site_id") else g.get("warehouse_id", ""),
                    "notes": (g.get("notes") or f"Disiapkan Tanya KN · {doc.get('reason') or doc['title']}")[:480],
                    "items": [POItemCreate(product_id=i["product_id"], **{k: i[k] for k in _BARIS if i.get(k) is not None}).model_dump() for i in g["items"]]}
            # Memenuhi permintaan → pintu permintaan ke PO; selain itu pintu form Buat PO. Isiannya sama.
            alamat = "/api/purchase-requisitions/realize-many" if g.get("pr_refs") else "/api/purchase-orders"
            try:
                po = await api.call("POST", alamat, json=body if g.get("pr_refs") else {**body, "created_by": user.get("name", "")}, idempotency_key=f"{doc['id']}:{urutan}{ulang}")
            except SelfApiError as exc:
                exc.isi = {**exc.isi, "po_ke": g["ke"]} if exc.isi else {}
                raise
            po = po.get("po") or po
            await simpan(po.get("po_number") or po.get("id"))   # langsung tersimpan sebelum PO berikutnya
    finally:
        await api.aclose()


async def _exec_reminders(doc, user, simpan: Simpan) -> None:
    # AG-T3 (b) — SATU-SATUNYA pengecualian pintu aplikasi: pengingat ke sales tidak punya endpoint layar, jadi tetap
    # memakai `create_notification` (bukan uang, bukan jurnal; penerima = penanggung jawab tagih pesanan untuk pengingat
    # tagih — PLG-AKHIR O1-6 — atau pemegang toko untuk tindak lanjut pelanggan).
    from services.notification_service import create_notification
    for r in doc["payload"]["reminders"]:
        to = r.get("sales_id") or user["id"]
        ref = f"{doc['id']}:{r['customer_id']}"
        if doc["type"] == "collection_followup" and r.get("sales_id"):
            ref += f"#{r['sales_id']}"   # satu toko bisa punya beberapa penagih → satu notifikasi per penagih
        if doc["type"] == "collection_followup":
            title = f"Tagih {r['customer']}"
            body = (f"{len(r['orders'])} pesanan lewat jatuh tempo (terlama {r['max_days_overdue']} hari): {', '.join(r['orders'][:5])}. "
                    f"Diminta oleh {user.get('name', '')} lewat Tanya KN.")
        else:
            title = f"Follow-up {r['customer']}"
            body = f"Pesanan terakhir: {r.get('last_order')}. Hubungi pelanggan ini. Diminta oleh {user.get('name', '')} lewat Tanya KN."
        if doc.get("note"):
            body += f" Catatan: {doc['note']}"
        n = await create_notification(notif_type="ai_followup", title=title, body=body, severity="warning", link="customers",
                                      entity_id=doc["entity_id"], recipient_role="", recipient_user=to, ref=ref)
        if n:
            await simpan(f"{r['customer']} → {r.get('sales') or user.get('name', '')}")


def _galat(exc: Exception) -> str:
    teks = exc.detail if isinstance(exc, HTTPException) else str(exc)
    return (teks if isinstance(teks, str) else str(teks)).strip() or type(exc).__name__


def _pesan_gagal(error: str, result: List[str]) -> str:
    if not result:
        return error
    return f"{error.rstrip('.')}. Yang sudah dibuat: {', '.join(result)}."


async def confirm(pid: str, user: Dict[str, Any], edits: Optional[Dict[str, Any]], ctx, request: Any = None
                  ) -> Dict[str, Any]:
    # 1. muat (kedaluwarsa & proses mati diterapkan di `load`)
    doc = await load(pid, user)
    if doc["user_id"] != user["id"]:
        raise HTTPException(status_code=403, detail="Hanya pembuat draf yang boleh menyetujuinya")
    # 2. kedaluwarsa / sudah diproses
    if doc["status"] == "expired":
        raise HTTPException(status_code=409, detail=MSG_KEDALUWARSA)
    if doc["status"] != "pending":
        raise HTTPException(status_code=409, detail=MSG_SUDAH_DIPROSES)
    # 3. PT kartu diadu dengan akses & PT aktif pengguna SAAT INI (02 §3.4 N1, N5)
    eid = doc.get("entity_id") or ""
    if eid not in (ctx.allowed_entity_ids or []):
        raise HTTPException(status_code=403, detail=MSG_TANPA_AKSES_PT)
    if getattr(ctx, "view_all", False) or ctx.active_entity_id != eid:
        raise HTTPException(status_code=409, detail=(
            f"Draf ini disiapkan untuk {doc.get('entity_name') or await _nama_pt(eid)}. Pindah ke PT itu lalu setujui lagi."))
    # 4. izin & isian — galat di sini tidak mengubah status
    pos = await _po_siap(doc, user, edits) if doc["type"] == "draft_po" else None
    # 5. klaim atomik pending → running
    mulai = now_iso()
    claimed = await db.ai_action_proposals.find_one_and_update(
        {"id": pid, "status": "pending"}, {"$set": {"status": "running", "started_at": mulai, "updated_at": mulai, "result": []}})
    if not claimed:
        raise HTTPException(status_code=409, detail=MSG_SUDAH_DIPROSES)
    # 6. jalankan; tiap butir yang berhasil langsung disimpan
    done: List[str] = []

    async def simpan(butir: str) -> None:
        done.append(butir)
        await db.ai_action_proposals.update_one({"id": pid}, {"$push": {"result": butir}, "$set": {"updated_at": now_iso()}})

    error = ""
    try:
        if doc["type"] == "draft_po":
            from dependencies import extract_token
            await _exec_po(doc, user, pos, simpan, extract_token(request) if request is not None else "")
        else:
            await _exec_reminders(doc, user, simpan)
    except Exception as exc:  # noqa: BLE001 — galat pelaksana dicatat di kartu (status `failed`), bukan dilempar
        if not done and getattr(exc, "status", 0) == 409 and getattr(exc, "isi", None):
            # PP-07 — pintunya meminta alasan (kode) dan belum ada yang tercatat: kartunya tetap menunggu supaya alasannya bisa diisi.
            await db.ai_action_proposals.update_one({"id": pid, "status": "running"}, {
                "$set": {"status": "pending", "updated_at": now_iso()}, "$unset": {"started_at": "", "result": ""}, "$inc": {"percobaan": 1}})
            raise HTTPException(status_code=409, detail=exc.isi) from exc
        error = _galat(exc)[:500]
    # 7. selesai: confirmed, atau failed dengan galat asli + yang sudah jadi
    selesai = now_iso()
    upd: Dict[str, Any] = {"status": "failed" if error else "confirmed", "finished_at": selesai, "updated_at": selesai}
    if error:
        upd["error"] = error
    else:
        upd["confirmed_at"] = selesai
    await db.ai_action_proposals.update_one({"id": pid, "status": "running"}, {"$set": upd})
    await audit(user.get("name", ""), "ai_action_failed" if error else "ai_action_confirmed", "ai_action_proposals", pid,
                {"type": doc["type"], "result": done, **({"error": error} if error else {})})
    out = {**doc, "result": done, "started_at": mulai, **upd}
    if error:
        out["message"] = _pesan_gagal(error, done)
    return out


async def dismiss(pid: str, user: Dict[str, Any]) -> Dict[str, Any]:
    doc = await load(pid, user)
    if doc["status"] == "expired":
        raise HTTPException(status_code=409, detail=MSG_KEDALUWARSA)
    selesai = now_iso()
    res = await db.ai_action_proposals.update_one(
        {"id": pid, "status": "pending"}, {"$set": {"status": "dismissed", "finished_at": selesai, "updated_at": selesai}})
    if not res.modified_count:
        raise HTTPException(status_code=409, detail=MSG_SUDAH_DIPROSES)
    return {**doc, "status": "dismissed", "finished_at": selesai}
