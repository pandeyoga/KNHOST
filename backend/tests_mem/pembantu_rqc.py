"""RQC — pembantu fixture bersama retur QC dua tahap (dibuat Task 1, DITAMBAH tugas lain; jangan disalin ke berkas uji).

Fungsi biasa, bukan fixture. Spesifikasi `docs/superpowers/specs/2026-12-16-retur-qc-dua-tahap-design.md` (contoh angka §7).

* `dunia_rqc(db, entity_id="ent_ksc")` — satu dunia uji lengkap di satu PT (aman dipanggil berulang: nomor bertanda `tag`):
    - produk "Kain Uji RQC" (satuan dasar yard, harga 50.000, harga pokok 30.000);
    - akun sales uji (peran `sales`) pemilik toko "Toko Sari" (HP 6281234567890); toko "Toko Lain" tanpa pemilik;
    - gudang GDJ (peran `storage`) dan RCM (peran `inspection` + `return` = area QC retur);
    - SO A Toko Sari: R1 100 yd (asal PO "Pemasok Uji" 32.000/yd → `supplier_id`, `po_id` di roll), R2 80 yd (lot
      `source="makloon"`, mitra "Mitra Uji"); SO Lain Toko Lain: RX 50 yd; SO B Toko Sari: B1 dan B2 @ 10 yd.
  Tiap SO: PPN efektif 11 % (50.000/yd), satu Surat Jalan GDJ berpotret biaya 30.000/yd, pendapatan & HPP lewat
  `gl_service.post_order_revenue_and_cogs` (saldo awal roll Dr 1-1300 / Cr 3-2900 dulu, pola PK-27), roll `delivered`,
  LUNAS lewat kwitansi (`ar_receipt_service.create_receipt`). Nomor roll = `<nama>-<tag>` (mis. `R1-3FA2`).
* `nyalakan_qc2(entity_id)` — sakelar `returns.alur_dua_tahap` nyala; `roll_pemeriksaan` — satu baris `rolls` precheck.
* `buat_qc2(klien, h_sales, dunia, rolls)` — pemeriksaan awal lewat API + satu foto per roll + ajukan.
* Harus 200: `setujui` (approve), `pindai` (`journey/scan`, RQC-T3), `ambil` (`qc2/pickup`, RQC-T3).
* Respons mentah (uji izin memeriksa 403): `proses_uang` (penyelesaian per roll, RQC-T4), `tandai_hilang`, `balik` (T5).
* `akun_jurnal(je)`, `transit_terbuka(entity_id)`, `vdi()` — jurnal per akun, Σ transit `open` satu PT, modul invarian.
* `larik_bertapis()` — penyesuai mongomock: `array_filters` dan posisi `$` di luar `$set` (`_apply`, RQC-T4).
* RQC-T5: `retur_lama_diperiksa` (retur alur lama `inspected`), `disetujui_dibawa` (retur qc2 satu roll disetujui, dibawa
  ekspedisi), `roll_retur` (roll karantina retur), `baris_panel` (baris panel Posting Gagal).
* RQC-T6: `KIRIMAN` (awalan API kiriman), `buat_kiriman` (kiriman draf ke RCM + isi roll, harus 200).
"""
import itertools
import re
import uuid
from contextlib import contextmanager
from typing import Any, Dict, List, Optional, Sequence, Tuple

from core_utils import now_iso
from db import db as _db
from pembantu import AKTOR_UJI, jurnal
from pembantu_plg import pelanggan
from services.book_date import tanggal_buku

KSC = "ent_ksc"
HARGA, BIAYA, HARGA_PO = 50_000.0, 30_000.0, 32_000.0
PERSEDIAAN, MODAL_AWAL = "1-1300", "3-2900"
PRECHECK = "/api/sales-returns-precheck"
#: foto uji (tanda tangan isi PNG sah untuk `storage_service.validate_upload`)
PNG = b"\x89PNG\r\n\x1a\n" + b"foto uji rqc"
_N = itertools.count(1)


def uid(awal: str) -> str:
    return f"{awal}_rqc_{uuid.uuid4().hex[:8]}"


async def _gudang(db, kode: str, nama: str, roles: List[str], entity_id: str, site: str) -> str:
    wid = uid("wh")
    await db.warehouses.insert_one({"id": wid, "code": kode, "name": nama, "site_id": site, "roles": roles,
                                    "sharing_mode": "shared", "entity_id": entity_id, "entity_ids": [entity_id],
                                    "active": True, "is_active": True, "zones": [], "created_at": now_iso()})
    return wid


async def _so_terkirim(db, w: Dict[str, Any], toko: Dict[str, Any],
                       rolls: Sequence[Tuple[str, float, Dict[str, Any]]], bayar: float = 1.0,
                       belum_kirim: float = 0.0) -> Dict[str, Any]:
    """SO lunas PPN 11 % + satu Surat Jalan GDJ berpotret biaya; roll `delivered`. → {id, number, …, rolls{nama}}.
    G6-C — `bayar` < 1: hanya bagian itu dari nilai pesanan yang sudah dibayar (0 = belum dibayar); `belum_kirim` = yard
    lain yang ikut dipesan tetapi belum dikirim (pesanan terkirim sebagian)."""
    from services import ar_receipt_service, config_service, gl_service
    eid, tag = w["entity_id"], w["tag"]
    qty = sum(p for _, p, _ in rolls)
    pr = await config_service.compute_order_pricing(
        [{"product_id": w["produk"], "product_name": "Kain Uji RQC", "sku": w["sku"], "quantity": qty + belum_kirim,
          "base_quantity": qty + belum_kirim, "unit": "yard", "price": HARGA}], entity_id=eid, tax_override="ppn")
    assert round(pr["ppn_amount"], 2) == round((qty + belum_kirim) * HARGA * 0.11, 2), pr   # PPN efektif 11 % (spec §7)
    so_id = uid("so")
    so = {"id": so_id, "number": f"SO/RQC/{tag}-{next(_N)}", "entity_id": eid, "customer_id": toko["id"],
          "customer_name": toko["name"], "status": "partially_shipped" if belum_kirim else "shipped", "order_type": "regular", "payment_term_code": "NET30",
          "payment_method": "kredit", "tax_override": "ppn", "payments": [], "paid_total": 0.0,
          "payment_status": "unpaid", "allocations": [{"warehouse_id": w["gdj"], "product_id": w["produk"], "qty": qty}],
          "sales_id": toko.get("assigned_sales_id") or "", "sales_name": toko.get("assigned_sales_name") or "",
          "sales_team": [dict(m) for m in (toko.get("sales_team") or [])], "created_at": now_iso(),
          **{k: pr[k] for k in ("items", "total_amount", "net_subtotal", "dpp", "ppn_rate", "ppn_mode", "ppn_amount",
                                "grand_total", "order_discount_percent", "tax_snapshot")}}
    await db.sales_orders.insert_one(dict(so))
    out_rolls: Dict[str, Dict[str, Any]] = {}
    snap: List[Dict[str, Any]] = []
    for nama, panjang, lain in rolls:
        rid = uid(f"roll_{nama.lower()}")
        rno = f"{nama}-{tag}"
        await db.inventory_rolls.insert_one({
            "id": rid, "roll_no": rno, "product_id": w["produk"], "warehouse_id": w["gdj"], "owner_entity_id": eid,
            "entity_id": eid, "unit": "yard", "status": "delivered", "length": panjang, "length_initial": panjang,
            "length_remaining": panjang, "unit_cost": BIAYA, "base_unit_cost": BIAYA, "grade": "A", "lot": "",
            "reserved_ref": {"type": "sales_order", "id": so_id}, "delivered_at": now_iso(), "created_at": now_iso(),
            **lain})
        snap.append({"roll_id": rid, "lot": lain.get("lot", ""), "length": panjang, "unit": "yard",
                     "unit_cost": BIAYA, "extended_cost": round(panjang * BIAYA, 2)})
        out_rolls[nama] = {"id": rid, "roll_no": rno, "length": panjang, "order_id": so_id}
    nilai = round(qty * BIAYA, 2)
    await jurnal(eid, tanggal_buku(), [(PERSEDIAAN, nilai, 0), (MODAL_AWAL, 0, nilai)],
                 f"saldo awal roll uji RQC {so['number']}", uid("sa"))
    shp = {"id": uid("shp"), "shipment_no": f"SJ/RQC/{tag}-{next(_N)}", "entity_id": eid, "order_id": so_id,
           "order_number": so["number"], "product_id": w["produk"], "warehouse_id": w["gdj"], "qty": qty,
           "unit": "yard", "rolls": snap, "status": "dispatched", "created_at": now_iso(), "gl_status": "pending"}
    await db.shipments.insert_one(dict(shp))
    await gl_service.post_order_revenue_and_cogs(so_id)
    uang = round(so["grand_total"] * bayar, 2)
    if uang > 0:
        await ar_receipt_service.create_receipt({
            "customer_id": toko["id"], "amount": uang, "method": "transfer", "entity_id": eid,
            "use_deposit_amount": 0, "account_id": w["rekening"], "reference_no": f"UJI-RQC-{so_id[-8:]}",
            "allocations": [{"order_id": so_id, "amount": uang}]}, AKTOR_UJI)
    fresh = await db.sales_orders.find_one({"id": so_id}, {"_id": 0})
    assert fresh["payment_status"] == ("paid" if bayar == 1 else "partial" if uang else "unpaid"), fresh.get("payment_status")
    return {"id": so_id, "number": so["number"], "grand_total": so["grand_total"], "customer_id": toko["id"],
            "shipment_id": shp["id"], "shipment_no": shp["shipment_no"], "rolls": out_rolls}


async def dunia_rqc(db, entity_id: str = KSC) -> Dict[str, Any]:
    tag = uuid.uuid4().hex[:4].upper()
    pid = uid("prd")
    await db.products.insert_one({"id": pid, "sku": f"RQC-{tag}", "name": "Kain Uji RQC", "base_unit": "yard",
                                  "price": HARGA, "harga_pokok": BIAYA, "status": "active", "stage": "finished",
                                  "grade": "A", "category": "Kain", "is_active": True, "created_at": now_iso()})
    dasar = await db.users.find_one({"email": "sales@kainnusantara.id"}, {"_id": 0}) or {}
    sales = {**dasar, "id": uid("usr"), "name": f"Sales Uji RQC {tag}", "email": f"sales.rqc.{tag.lower()}@uji.id",
             "role": "sales", "status": "active", "home_entity_id": entity_id, "allowed_entity_ids": [entity_id],
             "created_at": now_iso()}
    sales.pop("hr_employee_id", None)
    await db.users.insert_one(dict(sales))
    sari = await pelanggan(db, nama="Toko Sari", ent=entity_id, sales_id=sales["id"], phone="6281234567890")
    lain = await pelanggan(db, nama="Toko Lain", ent=entity_id, phone="6281298765432")
    site = uid("site")
    await db.warehouse_sites.insert_one({"id": site, "name": f"Site Uji RQC {tag}"})
    gdj = await _gudang(db, f"GDJ-{tag}", f"Gudang Jakarta Uji RQC {tag}", ["storage"], entity_id, site)
    rcm = await _gudang(db, f"RCM-{tag}", f"Gedung Retur Rancamalang Uji RQC {tag}", ["inspection", "return"],
                        entity_id, site)
    rek = uid("rek")
    await db.bank_accounts.insert_one({"id": rek, "name": f"Bank Uji RQC {tag}", "entity_id": entity_id,
                                       "account_type": "bank", "cash_type": "kas_besar", "is_active": True,
                                       "opening_balance": 0})
    # Asal roll R1: PO pemasok (harga baris 32.000/yd).
    sup, po = uid("sup"), uid("po")
    await db.suppliers.insert_one({"id": sup, "name": "Pemasok Uji", "code": f"SRQC{tag}", "status": "active",
                                   "is_active": True, "entity_id": entity_id, "created_at": now_iso()})
    await db.purchase_orders.insert_one({
        "id": po, "po_number": f"PO-RQC-{tag}", "entity_id": entity_id, "supplier_id": sup,
        "supplier_name": "Pemasok Uji", "status": "completed", "warehouse_id": gdj, "po_type": "standard",
        "tax_mode": "non_ppn", "items": [{"line_id": "L1", "product_id": pid, "sku": f"RQC-{tag}",
                                          "product_name": "Kain Uji RQC", "quantity": 100.0, "received_qty": 100.0,
                                          "price": HARGA_PO, "unit": "yard"}],
        "total_amount": 100 * HARGA_PO, "grand_total": 100 * HARGA_PO, "created_at": now_iso()})
    # Asal roll R2: lot hasil makloon (mitra tahap terakhir "Mitra Uji").
    mitra, mko, lot = uid("mkl"), uid("mko"), uid("lot")
    await db.makloons.insert_one({"id": mitra, "name": "Mitra Uji", "code": f"MRQC{tag}", "entity_id": entity_id,
                                  "status": "active", "is_active": True, "created_at": now_iso()})
    await db.makloon_orders.insert_one({
        "id": mko, "mko_number": f"MKO-RQC-{tag}", "entity_id": entity_id, "status": "completed",
        "steps": [{"seq": 1, "makloon_id": mitra, "makloon_name": "Mitra Uji", "output_lot_ids": [lot]}],
        "created_at": now_iso()})
    await db.inventory_lots.insert_one({
        "id": lot, "lot_number": f"LOT-RQC-{tag}", "product_id": pid, "owner_entity_id": entity_id,
        "source": "makloon", "source_ref": {"type": "makloon_order", "id": mko, "number": f"MKO-RQC-{tag} step1"},
        "status": "aktif", "created_at": now_iso()})
    w = {"entity_id": entity_id, "tag": tag, "produk": pid, "sku": f"RQC-{tag}", "gdj": gdj, "rekening": rek}
    so_a = await _so_terkirim(db, w, sari, [
        ("R1", 100.0, {"supplier_id": sup, "po_id": po, "acquired": {"via": "purchase_receipt", "ref_id": po}}),
        ("R2", 80.0, {"lot_id": lot, "lot": f"LOT-RQC-{tag}", "acquired": {"via": "subcon_receipt", "ref_id": mko}})])
    so_lain = await _so_terkirim(db, w, lain, [("RX", 50.0, {})])
    so_b = await _so_terkirim(db, w, sari, [("B1", 10.0, {}), ("B2", 10.0, {})])
    rolls = {**so_a["rolls"], **so_lain["rolls"], **so_b["rolls"]}
    return {"entity_id": entity_id, "tag": tag, "produk": pid, "sales": sales, "sari": sari, "lain": lain,
            "gdj": gdj, "rcm": rcm, "rekening": rek, "pemasok": sup, "po": po, "mitra": mitra, "mko": mko,
            "lot_makloon": lot, "so": {"A": so_a, "lain": so_lain, "B": so_b}, "rolls": rolls}


async def nyalakan_qc2(entity_id: str = KSC) -> None:
    from services import config_resolver
    await config_resolver.set_value("returns.alur_dua_tahap", True, scope_type="entity", scope_id=entity_id,
                                    reason="uji RQC")


async def matikan_qc2(entity_id: str) -> None:
    """G6-C — bawaan pengaturan kini nyala (keputusan pemilik: alur ringkas satu-satunya). Uji jalur LAMA menyetelnya mati
    secara eksplisit untuk PT ujinya; aturan alur lama yang diuji tidak berubah."""
    from services import config_resolver
    await config_resolver.set_value("returns.alur_dua_tahap", False, scope_type="entity", scope_id=entity_id,
                                    reason="uji RQC alur lama")


def roll_pemeriksaan(dunia: Dict[str, Any], kode: str, *, cut: bool = False, est: Optional[float] = None,
                     hangtag_ok: bool = True, label_ok: bool = True, scan_method: str = "qr", reason: str = "",
                     note: str = "") -> Dict[str, Any]:
    return {"roll_id": dunia["rolls"][kode]["id"], "scan_method": scan_method, "hangtag_ok": hangtag_ok,
            "label_ok": label_ok, "cut": cut, "est_length": est, "reason": reason, "note": note}


async def buat_qc2(klien, h_sales, dunia: Dict[str, Any], rolls: Sequence[Dict[str, Any]], *, toko: str = "sari",
                   place: str = "toko", warehouse_id: str = "", complaint_code: str = "warna_beda") -> List[Dict[str, Any]]:
    """Pemeriksaan awal lewat API; `rolls` = `{kode, cut=False, est=None, hangtag_ok=True, label_ok=True}`. Tiap roll
    diberi satu foto lalu tiap retur diajukan. → dokumen retur sesudah diajukan (`pending_approval`)."""
    body = {"customer_id": dunia[toko]["id"], "place": place, "warehouse_id": warehouse_id,
            "complaint_code": complaint_code, "notes": "uji RQC",
            "rolls": [roll_pemeriksaan(dunia, x["kode"], **{k: v for k, v in x.items() if k != "kode"}) for x in rolls]}
    r = await klien.post(PRECHECK, headers=h_sales, json=body)
    assert r.status_code == 200, r.text
    out: List[Dict[str, Any]] = []
    for ringkas in r.json()["returns"]:
        doc = await _db.sales_returns.find_one({"id": ringkas["id"]}, {"_id": 0})
        for rid in [x for it in doc["items"] for x in it.get("roll_ids") or []]:
            f = await klien.post(f"/api/sales-returns/{doc['id']}/attachments", headers=h_sales,
                                 files={"file": (f"{rid}.png", PNG, "image/png")}, data={"roll_id": rid})
            assert f.status_code == 200, f.text
        s = await klien.post(f"/api/sales-returns/{doc['id']}/submit", headers=h_sales)
        assert s.status_code == 200, s.text
        out.append(s.json())
    return out


async def setujui(klien, h, ret_id: str, **kw: Any) -> Dict[str, Any]:
    r = await klien.post(f"/api/sales-returns/{ret_id}/approve", headers=h, json={"notes": "uji RQC", **kw})
    assert r.status_code == 200, r.text
    return r.json()


def _kode(kode: Any) -> List[str]:
    return [kode] if isinstance(kode, str) else list(kode)


async def pindai(klien, h, ret_id: str, stage: str, kode: Any, gudang: str, **kw: Any) -> Dict[str, Any]:
    """RQC-T3 — `journey/scan`; `kode` = nomor roll / daftar nomor; `kw` = `to_warehouse_id`, `carrier`, `note`."""
    r = await klien.post(f"/api/sales-returns/{ret_id}/journey/scan", headers=h,
                         json={"stage": stage, "codes": _kode(kode), "warehouse_id": gudang, **kw})
    assert r.status_code == 200, r.text
    return r.json()


async def ambil(klien, h, ret_id: str, kode: Any, holder_type: str = "sales", holder_name: str = "",
                note: str = "") -> Dict[str, Any]:
    """RQC-T3 — `POST /api/sales-returns/{id}/qc2/pickup` (harus 200): roll diambil dari pelanggan oleh pemegang."""
    r = await klien.post(f"/api/sales-returns/{ret_id}/qc2/pickup", headers=h,
                         json={"codes": _kode(kode), "holder_type": holder_type, "holder_name": holder_name,
                               "note": note})
    assert r.status_code == 200, r.text
    return r.json()


def akun_jurnal(je: Dict[str, Any]) -> Dict[str, tuple]:
    """RQC-T4 — baris jurnal dijumlah per akun → {kode: (debit, kredit)}."""
    out: Dict[str, list] = {}
    for ln in je["lines"]:
        d = out.setdefault(ln["account_code"], [0.0, 0.0])
        d[0], d[1] = round(d[0] + float(ln["debit"] or 0), 2), round(d[1] + float(ln["credit"] or 0), 2)
    return {k: tuple(v) for k, v in out.items()}


async def transit_terbuka(entity_id: str = KSC) -> float:
    """RQC-T4 — Σ nilai dalam perjalanan berstatus `open` satu PT (pembanding saldo akun 1-1320)."""
    return round(sum([float(t["amount"]) async for t in _db.return_transit_values.find(
        {"entity_id": entity_id, "status": "open"}, {"_id": 0, "amount": 1})]), 2)


def vdi():
    """`scripts/verify_data_integrity.py` sebagai modul (invarian INV-RQC-*)."""
    import importlib
    import sys
    from pathlib import Path
    sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
    return importlib.import_module("verify_data_integrity")


async def proses_uang(klien, h, ret_id: str, keputusan: Dict[str, str], payout: str = "", **kw: Any):
    """RQC-T4 — `POST /api/sales-returns/{id}/roll-settlement`; `keputusan` = {roll_id: outcome}. → respons mentah."""
    return await klien.post(f"/api/sales-returns/{ret_id}/roll-settlement", headers=h, json={
        "rolls": [{"roll_id": r, "outcome": o} for r, o in keputusan.items()], "payout": payout, **kw})


async def retur_lama_diperiksa(db, dunia: Dict[str, Any], kode: str = "RX", qty: float = 50) -> str:
    """RQC-T4/T5 — retur ALUR LAMA (tanpa `flow`) berstatus `inspected` atas roll `kode` (Toko Lain), sudah diterima di
    GDJ dan lulus QC grade A (siap diselesaikan per roll dengan izin `approve`). → id retur."""
    roll, so = dunia["rolls"][kode], dunia["so"]["lain"]
    sr = uid("sr")
    await db.sales_returns.insert_one({
        "id": sr, "number": f"RJ/RQC/{sr[-6:]}", "entity_id": dunia["entity_id"], "status": "inspected",
        "order_id": so["id"], "order_number": so["number"], "customer_id": dunia["lain"]["id"],
        "customer_name": "Toko Lain", "attachments": [{"id": "att_rqc4", "name": "foto.jpg"}], "created_at": now_iso(),
        "roll_locations": {roll["id"]: {"stage": "received", "warehouse_id": dunia["gdj"]}},
        "items": [{"product_id": dunia["produk"], "product_name": "Kain Uji RQC", "quantity_returned": qty,
                   "unit": "yard", "condition": "ok", "reason": "salah warna", "roll_ids": [roll["id"]],
                   "roll_qtys": {roll["id"]: qty}, "inspection": {"grade": "A", "roll_results": {
                       roll["id"]: {"grade": "A", "actual_qty": qty, "condition": "ok"}}}}]})
    return sr


async def disetujui_dibawa(klien, sesi, h, dunia: Dict[str, Any], kode: str, **kw: Any) -> str:
    """RQC-T5 — retur qc2 satu roll `kode` (`kw` = `cut`, `est`, …) disetujui `h`, dibawa ekspedisi "JNE". → id retur."""
    h_sales = await sesi(dunia["sales"])
    [ret] = await buat_qc2(klien, h_sales, dunia, [{"kode": kode, **kw}])
    await setujui(klien, h, ret["id"])
    await ambil(klien, h_sales, ret["id"], dunia["rolls"][kode]["roll_no"], holder_type="ekspedisi", holder_name="JNE")
    return ret["id"]


async def roll_retur(ret_id: str) -> List[Dict[str, Any]]:
    """RQC-T5 — roll karantina retur (diterima / bernilai) milik retur ini."""
    return await _db.inventory_rolls.find({"return_intake.return_id": ret_id}, {"_id": 0}).to_list(10)


async def baris_panel(klien, h, kind: str, doc_id: str) -> Optional[Dict[str, Any]]:
    """RQC-T5 — baris panel Posting Gagal jenis `kind` untuk dokumen `doc_id` (None bila tidak ada)."""
    r = await klien.get("/api/finance/posting-failures", headers=h, params={"kind": kind, "page_size": 200})
    assert r.status_code == 200, r.text
    return next((x for x in r.json()["items"] if x["id"] == doc_id), None)


async def tandai_hilang(klien, h, ret_id: str, roll_id: str, reason: str = "hilang di ekspedisi JNE"):
    """RQC-T5 — `POST /api/sales-returns/{id}/qc2/rolls/{roll_id}/lost`. → respons mentah."""
    return await klien.post(f"/api/sales-returns/{ret_id}/qc2/rolls/{roll_id}/lost", headers=h, json={"reason": reason})


async def balik(klien, h, ret_id: str, notes: str = "koreksi Finance uji RQC"):
    """RQC-T5 — pembalikan penyelesaian `POST /api/sales-returns/{id}/reverse`. → respons mentah."""
    return await klien.post(f"/api/sales-returns/{ret_id}/reverse", headers=h, json={"notes": notes})


KIRIMAN = "/api/sales-returns-manifests"


async def buat_kiriman(klien, h, dunia: Dict[str, Any], kode: Sequence[str], *, asal: str = "gudang",
                       **kw: Any) -> Dict[str, Any]:
    """RQC-T6 — kiriman draf GDJ / Toko Sari (`asal="toko"`) → RCM, ekspedisi JNE (`kw` menimpa) + roll dunia `kode`."""
    origin = ({"kind": "gudang", "warehouse_id": dunia["gdj"]} if asal == "gudang"
              else {"kind": "toko", "customer_id": dunia["sari"]["id"]})
    r = await klien.post(KIRIMAN, headers=h, json={"origin": origin, "destination_warehouse_id": dunia["rcm"],
                                                   "mode": "third_party", "carrier": "JNE", **kw})
    assert r.status_code == 200, r.text
    if kode:
        r = await klien.post(f"{KIRIMAN}/{r.json()['id']}/rolls", headers=h,
                             json={"codes": [dunia["rolls"][k]["roll_no"] for k in kode]})
        assert r.status_code == 200, r.text
    return r.json()


@contextmanager
def larik_bertapis():
    """RQC-T4 — mongomock belum mendukung (a) `array_filters` (`settlements.$[ev].…` di `_apply`) dan (b) posisi `$`
    selain di `$set` (`$addToSet: {"settlements.$.restocked": …}`). (a) penanda `$[x]` bersaringan satu medan → INDEKS
    unsur cocok (pola `test_G6B_T5_kiriman_sebagian`); (b) `larik.$.x` → indeks unsur PERTAMA yang cocok dengan syarat
    `larik.<medan>` di saringan. Unsur cocok tidak sah / dokumen tidak ada → `NotImplementedError` (bukan tebakan)."""
    import mongomock.collection as mc
    asli = mc.Collection.update_one

    def _larik(doc, jalur):
        cur = doc
        for bag in jalur.split("."):
            cur = cur[int(bag)] if isinstance(cur, list) else (cur or {}).get(bag)
        return cur or []

    def _posisi(doc, filter, jalur_larik):
        syarat = [(k[len(jalur_larik) + 1:], v) for k, v in filter.items()
                  if k.startswith(jalur_larik + ".") and not isinstance(v, dict)]
        if len(syarat) != 1:
            raise NotImplementedError(f"penyesuai uji: syarat posisi untuk {jalur_larik} di {filter}")
        medan, nilai = syarat[0]
        cocok = [i for i, e in enumerate(_larik(doc, jalur_larik)) if e.get(medan) == nilai]
        if not cocok:
            raise NotImplementedError(f"penyesuai uji: tidak ada unsur {jalur_larik} yang cocok")
        return cocok[0]

    def update_one(self, filter, update, upsert=False, bypass_document_validation=False, collation=None,
                   array_filters=None, hint=None, session=None, let=None):
        if isinstance(update, list):   # pembaruan ber-pipeline (pelepasan roll pesanan): tanpa larik bersaringan
            return asli(self, filter, update, upsert=upsert)
        def bawaan(op, j):   # `$push` ke unsur yang dipilih `$elemMatch` sudah didukung mongomock apa adanya
            syarat = filter.get(j.split(".$.", 1)[0])
            return op == "$push" and isinstance(syarat, dict) and "$elemMatch" in syarat
        posisi = any(".$." in j and not bawaan(op, j) for op, isi in update.items() if op != "$set" for j in isi)
        doc = self.find_one(filter) if (array_filters or posisi) else None
        if array_filters or (posisi and doc is not None):
            if doc is None:
                raise NotImplementedError(f"penyesuai uji: dokumen tidak ditemukan untuk {filter}")
            syarat = {}
            for af in array_filters or []:
                if len(af) != 1:
                    raise NotImplementedError(f"penyesuai uji hanya saringan satu medan: {af}")
                (kunci, nilai), = af.items()
                penanda, medan = kunci.split(".", 1)
                syarat[penanda] = (medan, nilai)

            def ganti(op, jalur):
                while (m := re.search(r"\.\$\[(\w+)\]", jalur)):
                    medan, nilai = syarat[m.group(1)]
                    cocok = [i for i, e in enumerate(_larik(doc, jalur[:m.start()])) if e.get(medan) == nilai]
                    if len(cocok) != 1:
                        raise NotImplementedError(f"penyesuai uji: {len(cocok)} unsur cocok untuk {jalur}")
                    jalur = f"{jalur[:m.start()]}.{cocok[0]}{jalur[m.end():]}"
                if op != "$set" and ".$." in jalur:
                    larik = jalur.split(".$.", 1)[0]
                    jalur = jalur.replace(".$.", f".{_posisi(doc, filter, larik)}.", 1)
                return jalur
            update = {op: {ganti(op, j): v for j, v in isi.items()} for op, isi in update.items()}
            # mongomock juga belum mendukung `$addToSet` pada jalur berindeks → `$set` daftar gabungan (semantik sama)
            tambah = {j: v for j, v in (update.get("$addToSet") or {}).items() if re.search(r"\.\d+(\.|$)", j)}
            if tambah:
                update = {**update, "$addToSet": {j: v for j, v in update["$addToSet"].items() if j not in tambah}}
                if not update["$addToSet"]:
                    update.pop("$addToSet")
                setel = dict(update.get("$set") or {})
                for jalur, v in tambah.items():
                    cur = list(_larik(doc, jalur))
                    for x in (v["$each"] if isinstance(v, dict) and "$each" in v else [v]):
                        if x not in cur:
                            cur.append(x)
                    setel[jalur] = cur
                update["$set"] = setel
        return asli(self, filter, update, upsert=upsert, bypass_document_validation=bypass_document_validation,
                    collation=collation, hint=hint, session=session, let=let)

    mc.Collection.update_one = update_one
    try:
        yield
    finally:
        mc.Collection.update_one = asli
