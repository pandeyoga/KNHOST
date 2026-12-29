"""Kunci saga (T-01 Opsi B) — daftar & lepas `saga_lock` yang menggantung (admin)."""
import re
from typing import Any, Dict, List, Optional
from fastapi import APIRouter, Body, HTTPException, Request
from db import db
from dependencies import require_permission, audit
from services.atomic_claim import LOCK

router = APIRouter(prefix="/api")

# Koleksi induk yang endpoint-nya memakai `atomic_claim.claim()` — sumber: INV-ATOMIC-01.
LOCKED_COLLECTIONS = ["wms_tasks", "sales_orders", "warehouse_transfers", "cycle_count_sessions",
                      "purchase_returns", "sales_returns", "putaway_orders",
                      "vendor_bills", "payment_variance_decisions", "ar_receipts", "sample_requests", "crm_leads", "period_closings",
                      "product_categories", "special_orders", "esign_requests", "tax_invoices_in", "landed_cost_vouchers",
                      "makloon_orders", "rfid_verify_sessions", "product_templates", "rfqs", "products", "business_entities", "md_specs",
                      "mfg_work_orders", "internal_requests",
                      # OPS-04 (P21) — koleksi ber-claim() yang dulu terlewat: kuncinya tak terlihat & tak bisa dilepas.
                      "goods_receipts", "purchase_orders", "purchase_requisitions", "customers", "bank_statement_lines",
                      "mkt_campaign_costs", "finance_cases",
                      # PK-33 — klaim karyawan saat pengajuan cuti (`hr_leave_service.submit_leave`).
                      "hr_employees",
                      # Kas & Bank 2 (perbaikan akhir, I2) — koleksi yang diklaim lewat konstanta modul
                      # (`claim(COLL, …)`) luput dari penjaga OPS-04 lama (hanya `claim("literal"`): kunci yang
                      # menggantung tidak terlihat dan tidak bisa dilepas, padahal 409 `SAGA_IN_PROGRESS` menyuruh
                      # admin melepasnya di sini. Pengajuan kas keluar (Setujui/Tolak/Batal), Pindah Dana, setoran
                      # titipan tunai (PM-T4), PD/LPJ, antar-PT, retur antar-PT, kontrabon (bayar AP), pembersihan
                      # master, sample R&D.
                      "cash_out_requests", "fund_transfers", "cash_deposits", "cash_advances",
                      "cash_advance_settlements", "interco_transactions", "interco_returns", "contra_bons",
                      "master_cleanup_batches", "md_samples",
                      # Kas & Bank 3 (C3) — opname kas: Setujui/Tolak selisih mengklaim dokumennya.
                      "cash_counts",
                      # G6-B — permintaan perubahan pesanan: kuncinya hidup dari putusan sampai semua turunannya selesai.
                      "doc_amendments",
                      # Pindah Saldo Kas per Rekening (Kas & Bank 1) memakai jatah waktu `memproses`
                      # (`lease_until`), bukan `saga_lock`; didaftarkan supaya tetap terlihat bila kelak memakai
                      # `atomic_claim`.
                      "cash_account_cutovers",
                      # Kas & Bank 4 — pindah saldo uang muka pemasok, pola yang sama (`lease_until`).
                      "supplier_advance_cutovers",
                      # G5-C (KK-1) — pengeluaran kas kecil: Catat (dan Setujui) mengklaim dokumennya.
                      "petty_expenses",
                      # G5-C (KK-1) — klaim reimbursement: Bayar mengklaim dokumennya.
                      "reimbursement_claims",
                      # G7-T (KB-08, KB-06) — kunci yang dulu tidak terlihat di sini.
                      "supplier_prepayments", "return_supplier_claims", "return_manifests",
                      # G1-I — terima hasil perbaikan / celup ulang (`repair_order_service.receive`).
                      "repair_orders",
                      "inventory_lots",   # PP-06 — pindah lot
                      # G2-C — nota denda: terbit, bebaskan, dan ubah nominal memegang notanya selama jurnalnya ditulis.
                      "penalties",
                      # G7-T3 — rekening kas/bank: kuncinya hidup selama jurnal saldo awalnya ditulis atau dibalik.
                      "bank_accounts", "bank_account_changes",
                      # G2-C — pinjaman antar-PT: cairkan, angsur, dan batal memegang dokumen pemberinya.
                      "interco_loans",
                      # PP-41 — pembatalan uang dari dokumennya memegang dokumen itu.
                      "hr_payroll_runs", "fin_fixed_assets", "interco_settlements", "interco_charges"]


@router.get("/saga-locks")
async def list_saga_locks(request: Request) -> List[Dict[str, Any]]:
    await require_permission(request, "system_tools", "configure")
    out: List[Dict[str, Any]] = []
    for coll in LOCKED_COLLECTIONS:
        async for d in db[coll].find({LOCK: {"$exists": True}}, {"_id": 0, "id": 1, "number": 1, "status": 1, LOCK: 1}):
            out.append({"collection": coll, **d, "bisa_dilanjutkan": bisa_dilanjutkan(d[LOCK])})
    return out


def bisa_dilanjutkan(lock: Dict[str, Any]) -> bool:
    """Kunci terhenti yang menyimpan niatnya dan aksinya punya pelanjut (tombol Lanjutkan)."""
    from services import niat
    from services.atomic_claim import terhenti
    return "niat" in lock and terhenti(lock) and bool(niat.pelanjut_kunci(lock.get("action")))


LOCK_ACTIVE_SECONDS = 300
# GN-11 — efek hilir yang mungkin sudah terposting oleh saga yang mati: (koleksi, filter-field, field waktu)
EFFECT_SOURCES = [
    ("journal_entries", "source_id", "created_at"),
    ("inventory_movements", "source_document", "timestamp"),
    ("shipments", "task_id", "created_at"),
    ("cash_transactions", "source_id", "created_at"),
    # Kas & Bank 2 — kas yang terbit dari pengajuan kas keluar / Pindah Dana menunjuk dokumennya lewat `ref_id`.
    ("cash_transactions", "ref_id", "created_at"),
    ("inventory_rolls", "source_ref.id", "created_at"),
]


#: Tinjauan akhir G6 I-2 — efek langkah Order Makloon tidak memakai id SPK apa adanya: mutasi bahan `source_document` =
#: `<SPK>:<langkah>`, jurnal `<SPK>:<langkah>[:k<n>]`, tagihan jasa `makloon_order_id`, roll hasil `acquired.ref_id`.
MAKLOON_PREFIX_FIELDS = {"source_id", "source_document"}
MAKLOON_EXTRA_SOURCES = [("vendor_bills", "makloon_order_id", "created_at"),
                         ("inventory_rolls", "acquired.ref_id", "created_at")]


async def kiriman_setengah_jalan(doc_id: str) -> List[Dict[str, Any]]:
    """Langkah Order Makloon yang membawa kiriman per kiriman setengah jalan (`kiriman_progress`): pintu kiriman lain,
    penerimaan akhir, tutup langkah, dan batal menolaknya sampai GRN-nya ditutup ulang."""
    from services.makloon_kiriman_service import kiriman_tertunda
    o = await db.makloon_orders.find_one({"id": doc_id}, {"_id": 0, "steps.seq": 1, "steps.kiriman_progress": 1}) or {}
    out = []
    for s in o.get("steps") or []:
        t = await kiriman_tertunda(s)
        if t:
            out.append(t)
    return out


async def inspect_effects(collection: str, doc: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Efek yang tercatat SESUDAH kunci diklaim dan merujuk dokumen ini (id atau nomor dokumen)."""
    lock = doc.get(LOCK) or {}
    since = lock.get("sejak") or lock.get("started_at") or ""
    keys = [k for k in {doc.get("id"), doc.get("number"), doc.get("task_number"), doc.get("order_number")} if k]
    mko = collection == "makloon_orders" and doc.get("id")
    sources = EFFECT_SOURCES + (MAKLOON_EXTRA_SOURCES if mko else [])
    out: List[Dict[str, Any]] = []
    for coll, field, tfield in sources:
        cocok: Dict[str, Any] = {field: {"$in": keys}}
        if mko and field in MAKLOON_PREFIX_FIELDS:   # I-2 — rujukan per langkah / per kiriman
            cocok = {"$or": [cocok, {field: {"$regex": f"^{re.escape(doc['id'])}:"}}]}
        q = {**cocok, tfield: {"$gte": since}}
        n = await db[coll].count_documents(q)
        if n:
            sample = await db[coll].find(q, {"_id": 0, "id": 1, "number": 1, "shipment_no": 1,
                                             "bill_number": 1}).limit(5).to_list(5)
            out.append({"collection": coll, "count": n,
                        "samples": [x.get("number") or x.get("bill_number") or x.get("shipment_no") or x.get("id")
                                    for x in sample]})
    out = await _efek_uang(collection, doc, since) + out
    out = await _efek_lain(collection, doc, since, {e["collection"] for e in out}) + out
    if lock.get("langkah"):   # G7-T — langkah yang dicatat prosesnya sendiri
        out.insert(0, {"collection": "langkah", "count": len(lock["langkah"]), "samples": list(lock["langkah"])[:5]})
    if mko:
        tertunda = await kiriman_setengah_jalan(doc["id"])
        if tertunda:
            out.append({"collection": "kiriman_setengah_jalan", "count": len(tertunda),
                        "samples": [f"langkah {t['seq']}: {t['grn_number']}" for t in tertunda]})
    return out


#: G7-T (KB-09) — koleksi yang ditulis alur stok/uang: (koleksi, bidang waktu).
EFEK_LAIN = [("journal_entries", "created_at"), ("cash_transactions", "created_at"), ("inventory_movements", "timestamp"),
             ("inventory_rolls", "updated_at"), ("shipments", "created_at"), ("wms_tasks", "updated_at"),
             ("goods_receipts", "updated_at"), ("purchase_orders", "updated_at"), ("sales_orders", "updated_at"),
             ("vendor_bills", "updated_at"), ("purchase_returns", "created_at"), ("sales_returns", "updated_at"),
             ("credit_notes", "created_at"), ("store_credit_ledger", "created_at"), ("ar_receipts", "updated_at"),
             ("payment_plans", "updated_at"), ("contra_bons", "updated_at"), ("supplier_prepayments", "updated_at"),
             ("interco_transactions", "updated_at"), ("interco_returns", "updated_at"), ("makloon_orders", "updated_at"),
             ("material_reservations", "updated_at"), ("return_supplier_claims", "updated_at"),
             ("return_manifests", "updated_at"), ("inspections", "created_at")]
#: Satu permintaan selesai jauh sebelum ini; tulisan sesudahnya milik orang lain (batas teknis).
JENDELA_EFEK_MENIT = 15


async def _efek_lain(collection: str, doc: Dict[str, Any], since: str, sudah: set) -> List[Dict[str, Any]]:
    """G7-T (KB-09) — jaring kedua: dokumen yang ditulis selama proses itu berjalan dan MENYEBUT dokumen ini di bidang apa
    pun (id, nomor, atau pasangannya). Dulu alur yang rujukannya di bidang lain terbaca "tidak ada efek", lalu kuncinya
    dilepas dan barang/uangnya tercatat dua kali."""
    import json
    from datetime import datetime, timedelta
    penuh = await db[collection].find_one({"id": doc["id"]}, {"_id": 0}) or doc
    kunci = {str(penuh[f]) for f in ("id", "number", "task_number", "order_number", "pair_id", "return_pair_id",
                                     "order_id", "po_id", "po_number", "grn_id") if penuh.get(f)}
    try:
        sampai = (datetime.fromisoformat(since.replace("Z", "+00:00")) + timedelta(minutes=JENDELA_EFEK_MENIT)).isoformat()
    except ValueError:
        return []
    out: List[Dict[str, Any]] = []
    for coll, waktu in EFEK_LAIN:
        if coll in sudah:
            continue
        kena = []
        async for d in db[coll].find({waktu: {"$gte": since, "$lte": sampai}}, {"_id": 0}):
            isi = json.dumps(d, default=str)
            if not (coll == collection and d.get("id") == doc["id"]) and any(f'"{k}' in isi for k in kunci):
                kena.append(d.get("number") or d.get("roll_no") or d.get("po_number") or d.get("id"))
        if kena:
            out.append({"collection": coll, "count": len(kena), "samples": kena[:5]})
    return out


async def _efek_uang(collection: str, doc: Dict[str, Any], since: str) -> List[Dict[str, Any]]:
    """G1-F putaran 2 (K1) — dokumen yang efeknya TIDAK merujuk id dokumen yang dikunci: pasangan antar-PT (jurnal
    ber-`{pair}:{sisi}`, status kedua dokumen berubah sekaligus) dan pemakaian saldo kredit (kuncinya di pelanggan)."""
    cari: List[tuple] = []
    if collection == "customers":
        reds = await db.store_credit_redemptions.find({"customer_id": doc["id"], "created_at": {"$gte": since}},
                                                      {"_id": 0, "id": 1}).to_list(50)
        cari = [("store_credit_redemptions", {"customer_id": doc["id"], "created_at": {"$gte": since}}),
                ("journal_entries", {"source_id": {"$in": [r["id"] for r in reds]}})]
    elif collection == "interco_returns":
        d = await db.interco_returns.find_one({"id": doc["id"]}, {"_id": 0, "return_pair_id": 1}) or {}
        cari = [("interco_returns", {"return_pair_id": d.get("return_pair_id"), "approved_at": {"$gte": since}}),
                ("journal_entries", {"source_id": {"$regex": f"^{re.escape(d.get('return_pair_id') or '-')}:"},
                                     "created_at": {"$gte": since}})]
    elif collection == "interco_transactions":
        d = await db.interco_transactions.find_one({"id": doc["id"]}, {"_id": 0, "pair_id": 1}) or {}
        cari = [("interco_transactions", {"pair_id": d.get("pair_id"), "$or": [
                    {"cancelled_at": {"$gte": since}}, {"confirmed_at": {"$gte": since}}]}),
                ("journal_entries", {"source_id": {"$regex": f"^{re.escape(d.get('pair_id') or '-')}:"},
                                     "created_at": {"$gte": since}})]
    out: List[Dict[str, Any]] = []
    for coll, q in cari:
        rows = await db[coll].find(q, {"_id": 0, "id": 1, "number": 1}).to_list(50)
        if rows:
            out.append({"collection": coll, "count": len(rows),
                        "samples": [r.get("number") or r.get("id") for r in rows[:5]]})
    return out


def _lock_age_seconds(lock: Dict[str, Any]) -> float:
    from datetime import datetime, timezone
    try:
        dt = datetime.fromisoformat(str(lock.get("started_at")).replace("Z", "+00:00"))
        return (datetime.now(timezone.utc) - (dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc))).total_seconds()
    except ValueError:
        return 1e9


async def _locked_doc(collection: str, doc_id: str) -> Dict[str, Any]:
    if collection not in LOCKED_COLLECTIONS:
        raise HTTPException(status_code=404, detail="Koleksi tidak dikenal.")
    doc = await db[collection].find_one({"id": doc_id, LOCK: {"$exists": True}},
                                        {"_id": 0, "id": 1, "number": 1, "task_number": 1, "order_number": 1,
                                         "status": 1, LOCK: 1})
    if not doc:
        raise HTTPException(status_code=404, detail="Tidak ada kunci saga pada dokumen ini.")
    return doc


@router.get("/saga-locks/{collection}/{doc_id}/inspect")
async def inspect_saga_lock(collection: str, doc_id: str, request: Request) -> Dict[str, Any]:
    """GN-11 — apa yang sudah terjadi sebelum saga mati (efek hilir) + apakah kunci masih aktif."""
    # tanpa-pagar: alat Administrator Sistem (`system_tools.configure`) untuk dokumen macet di PT mana pun
    await require_permission(request, "system_tools", "configure")
    doc = await _locked_doc(collection, doc_id)
    lock = doc[LOCK]
    return {"collection": collection, "id": doc_id, "status": doc.get("status"), "lock": lock,
            "bisa_dilanjutkan": bisa_dilanjutkan(lock),
            "active": _lock_age_seconds(lock) < LOCK_ACTIVE_SECONDS and not lock.get("failed_at"),
            "effects": await inspect_effects(collection, doc),
            # I-2 — layar memperingatkan: tuntaskan dengan menutup ulang GRN-nya, bukan menjalankan penerimaan lain.
            "kiriman_tertunda": await kiriman_setengah_jalan(doc_id) if collection == "makloon_orders" else []}


@router.post("/saga-locks/{collection}/{doc_id}/resume")
async def resume_saga_lock(collection: str, doc_id: str, request: Request) -> Dict[str, Any]:
    """G7-T — teruskan proses yang mati di tengah dari niat yang tersimpan di kuncinya; tanpa mengulang dari nol."""
    # tanpa-pagar: alat Administrator Sistem (`system_tools.configure`) untuk dokumen macet di PT mana pun
    from services import niat
    actor = await require_permission(request, "system_tools", "configure")
    doc = await _locked_doc(collection, doc_id)
    lock = doc[LOCK]
    if not bisa_dilanjutkan(lock):
        raise HTTPException(status_code=409, detail="Proses ini masih berjalan atau tidak punya jalan lanjut. Muat ulang, "
                                                    "lalu periksa efeknya.")
    await niat.lanjutkan_kunci(collection, doc_id, {**actor, "name": lock.get("by") or actor["name"]})
    await audit(actor["name"], "saga_lock_resumed", collection, doc_id, {"lock": lock})
    return {"resumed": True, "collection": collection, "id": doc_id}


@router.post("/saga-locks/{collection}/{doc_id}/release")
async def release_saga_lock(collection: str, doc_id: str, request: Request,
                            payload: Optional[Dict[str, Any]] = Body(None)) -> Dict[str, Any]:
    """GN-11 — lepas kunci hanya bila: tidak aktif (basi/ gagal), alasan tercatat, efek hilir yang sudah
    terposting diakui eksplisit, dan kunci yang dilepas = kunci yang diperiksa (fencing token/started_at)."""
    # tanpa-pagar: alat Administrator Sistem (`system_tools.configure`) untuk dokumen macet di PT mana pun
    actor = await require_permission(request, "system_tools", "configure")
    payload = payload or {}
    doc = await _locked_doc(collection, doc_id)
    lock = doc[LOCK]
    reason = str(payload.get("reason") or "").strip()
    if len(reason) < 10:
        raise HTTPException(status_code=400, detail="Alasan pelepasan kunci wajib (min. 10 karakter).")
    if _lock_age_seconds(lock) < LOCK_ACTIVE_SECONDS and not lock.get("failed_at"):
        raise HTTPException(status_code=409, detail=(
            f"Kunci masih aktif (diklaim {lock.get('started_at')}) — tunggu {LOCK_ACTIVE_SECONDS // 60} menit "
            "atau sampai proses tercatat gagal."))
    from services import niat
    if sebab := await niat.alasan_jangan_lepas(collection, doc_id):   # G7-T2
        raise HTTPException(status_code=409, detail=sebab)
    effects = await inspect_effects(collection, doc)
    if effects and not payload.get("acknowledge_effects"):
        raise HTTPException(status_code=409, detail={
            "code": "SAGA_EFFECTS_PRESENT",
            "message": "Sebagian efek sudah terposting — periksa sebelum menjalankan ulang (aksi ulang bisa menggandakan).",
            "effects": effects})
    expected = payload.get("lock_token") or lock.get("token")
    fence = {"id": doc_id, f"{LOCK}.started_at": lock.get("started_at")}
    if expected:
        fence[f"{LOCK}.token"] = expected
    res = await db[collection].update_one(fence, {"$unset": {LOCK: ""}})
    if res.modified_count != 1:
        raise HTTPException(status_code=409, detail="Kunci berubah sejak diperiksa (diklaim ulang) — muat ulang.")
    from services import saldo_tertinggal
    await saldo_tertinggal.cocokkan(lock.get("sejak") or lock.get("started_at"))   # G7-T — prosesnya tidak akan menghitungnya lagi
    await audit(actor["name"], "saga_lock_released", collection, doc_id,
                {"lock": lock, "effects": effects, "acknowledged": bool(effects)}, reason=reason)
    return {"released": True, "collection": collection, "id": doc_id, "lock": lock, "effects": effects}
