"""PREP-G — daftar tugas per jenis + unduhan "yang diharapkan" per dokumen untuk C72 (pencocokan di perangkat & offline).

Semua daftar disaring ke gudang efektif `HandheldCtx.warehouse_ids` (perangkat ∩ lokasi kerja pengguna) dan PT
dalam penugasan pengguna. Isi "yang diharapkan" diambil dari mesin yang SUDAH ADA (tidak ada logika kembar):
  putaway_in      → item Putaway Order (status tiba per roll)          · `putaway_orders.items`
  transfer_in     → ringkasan penerimaan transfer per roll             · `transfer_receipt_service.summary`
  outbound_so/_sample → sesi Final Loading Check satu truk            · `loading_check_service.start` (idempoten)
  cycle_count     → sesi opname RFID per gudang                        · `cycle_count_service.start` (idempoten)
  print_verify    → sesi verifikasi print job                          · `rfid_print_service.start_verify` (idempoten)
  cutting         → tugas potong sampel + roll calon (EPC) untuk identifikasi
  registration    → sesi Daftar Awal: bin cakupan, PT, satuan, EPC baris yang sudah ada

`version` = sidik STRUKTUR dokumen (anggota yang diharapkan + dokumen terbuka/tertutup), bukan progres pindai — perangkat
membandingkannya untuk tahu daftar lokalnya basi. Baris dibagi per halaman (`offset`/`limit`, maks 5000).
"""
from __future__ import annotations

from typing import Any, Dict, List, Optional, Tuple

import domain_registry as dr
from core_utils import now_iso, safe_doc
from db import db
from services.handheld_core import KINDS, HandheldCtx, digest, err
from services.roll_state import BEBAS   # G3-C — roll yang ditahan siapa pun tidak diambil

DONE_TASK = ["completed", "shipped", "dispatched", "cancelled", "done"]
PA_STATE = {"pending": "pending", "arrived": "done", "exception": "exception", "returned_transit": "returned"}
STATUS_LABEL = {
    "open": "Terbit", "in_transit": "Dalam Perjalanan", "partially_received": "Tiba sebagian", "dispatched": "Dalam Perjalanan",
    "printed": "Tercetak", "verified_with_issues": "Terverifikasi bermasalah", "running": "Berjalan", "created": "Baru",
    "picking": "Pengambilan", "packing": "Pengemasan", "packed": "Sudah Dikemas", "staging": "Siap muat",
    "completed": "Selesai", "completed_with_exception": "Selesai dengan pengecualian", "exception": "Pengecualian",
    "returned": "Kembali ke transit", "verified": "Terverifikasi", "cancelled": "Dibatalkan",
    # PRN-ERP K-E — job cetak yang kini ikut daftar Verifikasi cetak C5
    "partial": "Tercetak sebagian", "needs_review": "Perlu diperiksa", "printing": "Printer berhenti",
}
# PRN-ERP K-E (B3, K9) — job yang bisa diverifikasi/diperiksa dari C5: hanya tag RFID (bukan label QR / cetak ulang
# teks), status di bawah, dan punya ≥1 label terkonfirmasi atau label tindak lanjut ber-RFID ("periksa").
PRINT_VERIFY_STATUSES = ["printed", "verified_with_issues", "partial", "needs_review", "printing"]
PAGE_MAX = 5000
SESSION_KINDS = ("outbound_so", "outbound_sample", "cycle_count", "print_verify")


def label(status: Optional[str]) -> str:
    return STATUS_LABEL.get(status or "", status or "-")


async def epc_map(roll_ids: List[str]) -> Dict[str, str]:
    """roll_id → EPC tag AKTIF yang tertaut (tag pending/retired tidak dihitung)."""
    if not roll_ids:
        return {}
    rolls = await db.inventory_rolls.find({"id": {"$in": roll_ids}, "rfid_tag_id": {"$nin": [None, ""]}},
                                          {"_id": 0, "id": 1, "rfid_tag_id": 1}).to_list(len(roll_ids) + 1)
    tags = {t["id"]: t["epc"] async for t in db.rfid_tags.find(
        {"id": {"$in": [r["rfid_tag_id"] for r in rolls]}, "status": "active"}, {"_id": 0, "id": 1, "epc": 1})}
    return {r["id"]: tags[r["rfid_tag_id"]] for r in rolls if r["rfid_tag_id"] in tags}


def split_doc(doc_id: str) -> Tuple[str, str, str, str]:
    """Dokumen cek muat = SATU TRUK: `<order_id>~<warehouse_id>[~<perjalanan_id>~<rencana_id>]` → (pesanan, gudang, truk, kiriman).
    Bentuk dua bagian (tersimpan di alat dari versi lama) = pesanan satu kiriman yang belum punya truk."""
    if "~" not in (doc_id or ""):
        raise err(400, "DOC_ID_INVALID", "ID dokumen cek muat harus berbentuk <order_id>~<warehouse_id>.")
    a, b, c, d = (*doc_id.split("~"), "", "")[:4]
    return a, b, c, d


def gabung_doc(order_id: str, warehouse_id: str, perjalanan_id: str = "", rencana_id: str = "") -> str:
    return "~".join((order_id, warehouse_id, perjalanan_id, rencana_id) if perjalanan_id or rencana_id else (order_id, warehouse_id))


def _task(kind: str, doc_id: str, number: str, title: str, warehouse_id: str, status: str, ctx: HandheldCtx,
          expected: int = 0, done: int = 0, **extra: Any) -> Dict[str, Any]:
    return {"kind": kind, "kind_label": KINDS[kind]["label"], "doc_id": doc_id, "number": number or doc_id, "title": title,
            "warehouse_id": warehouse_id, "warehouse_name": ctx.wh_name(warehouse_id), "status": status,
            "status_label": label(status), "expected_count": expected, "done_count": done,
            "offline_allowed": kind != "cutting", **extra}


# ─── Daftar tugas ─────────────────────────────────────────────────────────────
async def list_tasks(ctx: HandheldCtx, kind: str, q: str = "", limit: int = 100) -> List[Dict[str, Any]]:
    limit = max(1, min(int(limit or 100), 300))
    fn = {"putaway_in": _list_pa, "transfer_in": _list_transfer, "outbound_so": _list_outbound,
          "outbound_sample": _list_outbound, "cycle_count": _list_cycle, "print_verify": _list_print,
          "cutting": _list_cutting, "registration": _list_registration,
          "outbound_makloon": _list_makloon}[kind]   # GRG
    from services import handheld_presence as presence
    rows = await fn(ctx, kind, limit)
    term = (q or "").strip().lower()
    if term:
        rows = [r for r in rows if term in " ".join(str(r.get(k) or "") for k in ("number", "title", "subtitle", "warehouse_name")).lower()]
    rows = rows[:limit]
    who = await presence.working(kind, [r["doc_id"] for r in rows], ctx.user["id"])
    for r in rows:
        r["working"] = who.get(r["doc_id"], [])   # "sedang dikerjakan" — keputusan pemilik 7 Des (cegah kerja dobel)
        r.setdefault("counts_as_task", True)
    return rows


async def _list_makloon(ctx: HandheldCtx, kind: str, limit: int) -> List[Dict[str, Any]]:   # GRG — daftar kirim makloon
    from services import handheld_makloon
    return await handheld_makloon.list_tasks(ctx, kind, limit)


async def _list_pa(ctx: HandheldCtx, kind: str, limit: int) -> List[Dict[str, Any]]:
    from services.putaway_order_service import ARRIVAL_STATUSES
    rows = await db.putaway_orders.find(
        {"status": {"$in": list(ARRIVAL_STATUSES)}, "to_warehouse_id": {"$in": ctx.warehouse_ids},
         "owner_entity_id": {"$in": ctx.entity_ids}}, {"_id": 0}).sort("created_at", -1).to_list(limit)
    out = []
    for o in rows:
        items = o.get("items") or []
        out.append(_task(kind, o["id"], o.get("pa_number"), f"Dari {o.get('from_warehouse_name') or o.get('from_warehouse_id')}",
                         o.get("to_warehouse_id"), o.get("status"), ctx, len(items),
                         sum(1 for i in items if i.get("status") == "arrived"),
                         subtitle=f"{sum(1 for i in items if i.get('status') == 'pending')} roll menunggu"))
    return out


async def _list_transfer(ctx: HandheldCtx, kind: str, limit: int) -> List[Dict[str, Any]]:
    ents = ctx.entity_ids
    rows = await db.warehouse_transfers.find(
        {"status": {"$in": ["dispatched", "partially_received"]}, "dest_warehouse_id": {"$in": ctx.warehouse_ids},
         "transfer_kind": {"$ne": "inter_entity"},
         "$or": [{"entity_id": {"$in": ents}}, {"source_entity_id": {"$in": ents}}, {"dest_entity_id": {"$in": ents}}]},
        {"_id": 0}).sort("created_at", -1).to_list(limit)
    names = await wh_names([t.get("source_warehouse_id") for t in rows])
    out = []
    for t in rows:
        ids = [x.get("roll_id") for it in t.get("items") or [] for x in it.get("rolls") or [] if x.get("roll_id")]
        n = len(ids)
        # Progres nyata: roll yang penerimaannya tercatat untuk transfer INI (dulu selalu 0 → kartu "0 / N roll").
        done = await db.inventory_rolls.count_documents({"id": {"$in": ids}, "last_transfer.ref_id": t["id"]}) if ids else 0
        untuk = f"{t['sales_order_number']} · " if t.get("jenis") == "bawa_transit" else ""      # ALUR-KIRIM — barang pesanan yang dibawa ke Transit
        out.append(_task(kind, t["id"], transfer_no(t), f"Dari {names.get(t.get('source_warehouse_id'), 'gudang lain')}",
                         t.get("dest_warehouse_id"), t.get("status"), ctx, n, done, subtitle=f"{untuk}{n - done} dari {n} roll belum diterima"))
    return out


def transfer_no(t: Dict[str, Any]) -> str:
    """Nomor transfer yang dilihat orang = `code` (TRF-…, routers/transfers.py). `transfer_number`/`number` tidak pernah
    disimpan (pola INV-AGING-01) — dulu jatuh ke id mentah `trn_…`."""
    return t.get("code") or t.get("transfer_number") or t.get("number") or t.get("id")


async def wh_names(ids: List[Optional[str]]) -> Dict[str, str]:
    """Nama gudang dari koleksi `warehouses` (nama asal/tujuan TIDAK tersimpan di dokumen transfer — INV-AGING-01)."""
    want = sorted({i for i in ids if i})
    if not want:
        return {}
    return {w["id"]: w.get("name") or w.get("code") or w["id"]
            async for w in db.warehouses.find({"id": {"$in": want}}, {"_id": 0, "id": 1, "name": 1, "code": 1})}


async def _list_outbound(ctx: HandheldCtx, kind: str, limit: int) -> List[Dict[str, Any]]:
    """PP-03 (PG-359) — satu tugas = satu TRUK (pesanan × gudang × kiriman × perjalanan), sama dengan cek muat di komputer dan HP."""
    from services import daftar_muat as dm
    from services import rencana_kirim as rk
    from services.loading_check_service import roll_siap
    q: Dict[str, Any] = {"flow_type": "outbound", "warehouse_id": {"$in": ctx.warehouse_ids},
                         "entity_id": {"$in": ctx.entity_ids}, "status": {"$nin": DONE_TASK + ["scheduled"]}}
    if kind == "outbound_sample":
        q.update({"task_subtype": "sample_cut", "picked_qty": {"$gt": 0}})
    else:
        q["task_subtype"] = {"$ne": "sample_cut"}
        q["order_type"] = {"$ne": "sample"}
    tugas = await db.wms_tasks.find(q, {"_id": 0, "order_id": 1, "order_number": 1, "warehouse_id": 1, "status": 1, "customer_name": 1, "product_name": 1,
                                        "product_id": 1, "rencana_id": 1}).sort("created_at", -1).limit(limit * 6).to_list(None)
    from services import jalur_kirim      # ALUR-KIRIM — barang gudang yang lewat Transit dimuat di Transit, bukan di gudangnya
    muat_di = {w for w, j in (await jalur_kirim.semua(ctx.warehouse_ids)).items() if j["cara"] == jalur_kirim.LANGSUNG}
    tugas = [t for t in tugas if t["warehouse_id"] in muat_di]
    sos = {s["id"]: s async for s in db.sales_orders.find({"id": {"$in": list({t["order_id"] for t in tugas if t.get("order_id")})}}, {"_id": 0})}
    groups: Dict[tuple, List[Dict[str, Any]]] = {}
    for t in tugas:
        if t.get("order_id"):
            groups.setdefault((t["order_id"], t["warehouse_id"], rk.id_kiriman(sos.get(t["order_id"]) or {}, t) if sos.get(t["order_id"]) else ""), []).append(t)
    out = []
    for (oid, wid, rid), isi in groups.items():
        so = sos.get(oid) or {}
        r = rk.satu(so, rid) if so.get("items") else None
        siap = await roll_siap(oid, wid, rid, so=so)
        truk = [t for t in await dm.truk(so, r["id"], wid) if not t["terbit"]] if r else []      # yang surat jalannya sudah terbit tidak dimuati lagi
        ke = next((i for i, x in enumerate(rk.baca(so), 1) if x["id"] == rid), 0) if rid else 0
        for t in truk or [None]:
            muat = await dm.isi(so, r, wid, t["perjalanan_id"], siap=siap) if t else {"rolls": siap, "sumber": dm.SEMUA, "jatah": {}, "calon": siap}
            punya = [x for x in isi if not muat["jatah"] or x.get("product_id") in muat["jatah"]] or isi
            pilih = muat["sumber"] == dm.BELUM      # rollnya ditentukan bacaan alat
            expected = len([x for x in muat["calon"] if not muat["jatah"] or x["product_id"] in muat["jatah"]] if pilih else muat["rolls"])
            pj = t["perjalanan_id"] if t else ""
            sess = await find_session(ctx, kind, doc := gabung_doc(oid, wid, pj, rid))
            done = len({e["epc"] for e in (sess or {}).get("expected") or []} & set((sess or {}).get("scanned_epcs") or []))
            code, text, ready = loading_readiness({x.get("status") for x in punya} - {None}, expected > 0)
            sub = [f"Truk {t['armada'] or t['number']}" if t else "", f"kiriman {ke}" if ke else "", f"{len(punya)} baris",
                   f"{expected} roll sudah diambil, baca yang naik truk ini" if pilih else f"{expected} roll sudah diambil"]
            out.append(_task(kind, doc, isi[0].get("order_number"), isi[0].get("customer_name") or isi[0].get("product_name") or "", wid, code, ctx, expected, done,
                             subtitle=" · ".join(x for x in sub if x), order_id=oid, perjalanan_id=pj, ready=ready, status_label=text,
                             ship_date=(t or {}).get("tanggal") or (r or {}).get("tanggal") or so.get("delivery_date") or ""))
    # Yang siap muat & paling mendesak di atas (dulu: terbaru dulu, tanpa tanda siap).
    out.sort(key=lambda r: (not r["ready"], r["ship_date"] or "9999", r["number"] or ""))
    return out[:limit]


def loading_readiness(statuses: set, ada_siap: bool = False) -> Tuple[str, str, bool]:
    """Kesiapan cek muat dari status baris tugas ambil (outbound_task_state.LABEL) → (kode, label operator, siap?). `ada_siap` = sebagian
    rollnya sudah diambil, jadi muatan itu (atau kirimannya) sudah bisa dicek walau barang lain masih diambil."""
    if "escalated" in statuses:
        return "escalated", "Dieskalasi supervisor", False
    if statuses & {"created", "picking"} and ada_siap:
        return "picking", "Sebagian siap muat", True
    if statuses & {"created", "picking"}:
        return "picking", "Belum siap muat · masih diambil", False
    if statuses and statuses <= {"staging"}:
        return "staging", "Di area muat", True
    return "packing", "Siap muat", True


async def _list_cycle(ctx: HandheldCtx, kind: str, limit: int) -> List[Dict[str, Any]]:
    from services.roll_service import PHYSICAL_ROLL_STATUSES
    out = []
    for w in ctx.warehouses[:limit]:
        ents = await cycle_entities(ctx, w["id"])
        if not ents:
            continue
        tagged = await db.inventory_rolls.count_documents(
            {"warehouse_id": w["id"], "owner_entity_id": {"$in": ents}, "status": {"$in": PHYSICAL_ROLL_STATUSES},
             "length_remaining": {"$gt": 0}, "rfid_tag_id": {"$nin": [None, ""]}})
        sess = await db.rfid_verify_sessions.find_one({"kind": "cycle_count", "warehouse_id": w["id"], "status": "open",
                                                       "scope_entity_ids": ents},
                                                      {"_id": 0, "id": 1, "created_at": 1, "expected": 1, "scanned_epcs": 1})
        done = len({e["epc"] for e in (sess or {}).get("expected") or []} & set((sess or {}).get("scanned_epcs") or [])) if sess else 0
        # Satu baris per gedung tetap ada (opname dimulai dari alat), tetapi HANYA sesi berjalan yang dihitung tugas —
        # dulu Beranda menulis "Stock opname 5" untuk 5 gedung tanpa jadwal, berlabel "Terbit".
        out.append(_task(kind, w["id"], w.get("code") or w["id"], f"Opname RFID · {w.get('name')}", w["id"],
                         "running" if sess else "open", ctx, tagged, done,
                         subtitle=("Sesi berjalan" if sess else "Belum dimulai") + f" · {tagged} roll bertag",
                         session_id=(sess or {}).get("id"), status_label="Sedang berjalan" if sess else "Belum dimulai",
                         counts_as_task=bool(sess)))
    out.sort(key=lambda r: not r["counts_as_task"])
    return out


#: KODE Task 8 — batas teknis pindai job cetak untuk daftar "Cek label cetak" (bukan aturan bisnis): job yang semua
#: tag-nya sudah diganti disaring sesudah kueri, jadi pindaian berlanjut per halaman sampai batas daftar terisi.
PRINT_TASK_SCAN_MAX = 3000


async def _list_print(ctx: HandheldCtx, kind: str, limit: int) -> List[Dict[str, Any]]:
    """PRN-ERP M17 — syarat daftar ada DI KUERI (dulu disaring sesudah `limit × 3`, job lama yang layak bisa hilang):
    tercetak / verif. bermasalah; tercetak sebagian / perlu ditinjau yang punya label terkonfirmasi atau tidak pasti;
    "printer berhenti" (printing tanpa lease hidup) yang punya label started/terkonfirmasi. Progres: bacaan PERANGKAT.
    KODE Task 8 (pemilik 22 Des) — label yang tag-nya sudah tidak hidup (diganti / dipensiunkan) tidak diharapkan; job
    yang SEMUA labelnya begitu tidak tampil (data job tetap). Status tag ada di koleksi tag, bukan di job → disaring per
    halaman (`PRINT_TASK_SCAN_MAX`), sehingga job "mati" yang lebih baru tidak memakan batas daftar."""
    from services import rfid_print_service as rps
    now = now_iso()
    q = {"kind": {"$nin": ["qr_label", "text_reprint"]}, "warehouse_id": {"$in": ctx.warehouse_ids},
         "owner_entity_id": {"$in": ctx.entity_ids},
         "$or": [{"status": {"$in": ["printed", "verified_with_issues"]}},
                 {"status": {"$in": ["partial", "needs_review"]}, "items.status": {"$in": ["confirmed", "unknown"]}},
                 {"status": "printing", "items.status": {"$in": ["started", "confirmed"]},
                  "$and": [{"$or": [{"lease": {"$exists": False}}, {"lease": None}, {"lease.expires_at": {"$lt": now}}]}]}]}
    out: List[Dict[str, Any]] = []
    page, skip = max(int(limit), 50), 0
    while len(out) < limit and skip < PRINT_TASK_SCAN_MAX:
        rows = await db.rfid_print_jobs.find(q, {"_id": 0, "items.zpl": 0, "items.results": 0}) \
            .sort([("created_at", -1), ("id", -1)]).skip(skip).limit(page).to_list(page)
        skip += len(rows)
        dead = await rps.dead_tag_ids(rows)
        for j in rows:
            legacy = not all(i.get("item_id") for i in j.get("items") or [])
            confirmed, check = rps.verify_targets(j, dead) if not legacy else (
                [i for i in j.get("items") or [] if not (i.get("tag_id") and i["tag_id"] in dead)], [])
            if not confirmed and not check:
                continue                               # pengaman (label started tanpa EPC) / semua tag sudah diganti
            sess = await db.rfid_verify_sessions.find_one({"print_job_id": j["id"], "status": "open"},
                                                          {"_id": 0, "expected": 1, "proof_epcs": 1})
            done = len({e["epc"] for e in (sess or {}).get("expected") or []} & set((sess or {}).get("proof_epcs") or []))
            sub = f"{len(confirmed)} label" + (f" · {len(check)} perlu diperiksa" if check else "")
            # Paket A (20 Des) — judul = asal dokumen terbaca manusia ("Penerimaan PO-…", "Opname REG-…")
            out.append(_task(kind, j["id"], j.get("job_number"), j.get("source_label") or j.get("source") or "Label RFID",
                             j.get("warehouse_id"),
                             j.get("status"), ctx, len(confirmed) + len(check), done, subtitle=sub, check_count=len(check)))
            if len(out) >= limit:
                break
        if len(rows) < page:
            break
    return out


async def _list_cutting(ctx: HandheldCtx, kind: str, limit: int) -> List[Dict[str, Any]]:
    rows = await db.wms_tasks.find(
        {"task_subtype": "sample_cut", "status": {"$in": ["created", "picking"]}, "warehouse_id": {"$in": ctx.warehouse_ids},
         "entity_id": {"$in": ctx.entity_ids}, "$or": [{"picked_qty": {"$in": [0, None]}}, {"picked_qty": {"$exists": False}}]},
        {"_id": 0}).sort("created_at", 1).to_list(limit)
    from services.sample_sale_service import tandai_potong
    await tandai_potong(rows)
    return [_task(kind, t["id"], t.get("order_number"), f"{t.get('product_name')} · {t['sample_potong']['teks']}",
                  t.get("warehouse_id"), t.get("status"), ctx, 1, 0, subtitle=t.get("customer_name") or "",
                  suggested_roll_no=t.get("suggested_roll_no")) for t in rows]


async def _list_registration(ctx: HandheldCtx, kind: str, limit: int) -> List[Dict[str, Any]]:
    rows = await db.cycle_count_sessions.find(
        {"mode": "registration", "status": "running", "warehouse_id": {"$in": ctx.warehouse_ids},
         "entity_id": {"$in": ctx.entity_ids + [None, ""]}},
        {"_id": 0, "id": 1, "number": 1, "name": 1, "warehouse_id": 1, "status": 1, "registration.epc_mode": 1}
    ).sort("created_at", -1).to_list(limit)
    out = []
    for s in rows:
        n = await db.initial_registration_lines.count_documents({"session_id": s["id"], "status": {"$in": ["draft", "applied"]}})
        mode = (s.get("registration") or {}).get("epc_mode")
        out.append(_task(kind, s["id"], s.get("number"), s.get("name") or "Daftar Awal", s["warehouse_id"], "running", ctx, 0, n,
                         subtitle=f"{n} roll terdaftar · EPC {'dibuat sistem' if mode == 'system' else 'bawaan tag'}",
                         epc_mode=mode))
    return out


# ─── Yang diharapkan per dokumen ──────────────────────────────────────────────
def _structure_version(kind: str, doc_id: str, closed: bool, rows: List[Dict[str, Any]], extra: Any = None) -> str:
    keys = sorted((r.get("roll_id") or "", r.get("epc") or "", r.get("state") if r.get("state") not in ("pending", "done") else "")
                  for r in rows)
    return digest([kind, doc_id, closed, keys, extra])[:20]


def _page(rows: List[Dict[str, Any]], offset: int, limit: int) -> List[Dict[str, Any]]:
    off = max(0, int(offset or 0))
    return rows[off:off + max(1, min(int(limit or PAGE_MAX), PAGE_MAX))]


async def expected(ctx: HandheldCtx, kind: str, doc_id: str, offset: int = 0, limit: int = PAGE_MAX,
                   start: bool = False) -> Dict[str, Any]:
    """`start=True` (sesi cek muat/opname/verifikasi) = mulai sesi bila belum ada — aksi eksplisit operator."""
    if kind == "outbound_makloon":   # GRG — cek muat daftar kirim makloon (sebelum cabang SESSION_KINDS)
        from services import handheld_makloon
        snap = await handheld_makloon.expected_snapshot(ctx, doc_id, start)
    elif kind in SESSION_KINDS:
        snap = await _exp_session(ctx, kind, doc_id, start)
    else:
        fn = {"putaway_in": _exp_pa, "transfer_in": _exp_transfer, "cutting": _exp_cutting,
              "registration": _exp_registration}[kind]
        snap = await fn(ctx, kind, doc_id)
    from services import handheld_presence as presence
    rows = snap.pop("rows")
    snap["working"] = (await presence.working(kind, [doc_id], ctx.user["id"])).get(doc_id, [])
    closed = bool(snap.get("closed"))
    snap.setdefault("untagged", [])
    counts = {"expected": len(rows), "done": sum(1 for r in rows if r.get("state") == "done"),
              "pending": sum(1 for r in rows if r.get("state") == "pending"), "untagged": len(snap["untagged"])}
    qty: Dict[str, float] = {}
    for r in rows:
        if r.get("unit") and isinstance(r.get("qty"), (int, float)):
            qty[r["unit"]] = round(qty.get(r["unit"], 0.0) + float(r["qty"]), 4)
    return {"kind": kind, "kind_label": KINDS[kind]["label"], "doc_id": doc_id, "server_time": now_iso(), "snapshot_at": now_iso(),
            "version": _structure_version(kind, doc_id, closed, rows, snap.get("version_extra")),
            "total_rows": len(rows), "offset": max(0, int(offset or 0)), "rows": _page(rows, offset, limit),
            "counts": counts, "qty_by_unit": qty, "complete_supported": KINDS[kind]["complete"],
            "offline_allowed": kind != "cutting" and not closed, **{k: v for k, v in snap.items() if k != "version_extra"}}


def _row(roll_id: str, roll_no: str, epc: str, state: str, **kw: Any) -> Dict[str, Any]:
    return {"roll_id": roll_id, "roll_no": roll_no or "", "epc": epc or "", "state": state, **kw}


async def _exp_pa(ctx: HandheldCtx, kind: str, doc_id: str) -> Dict[str, Any]:
    from services.putaway_order_service import ARRIVAL_STATUSES
    o = await db.putaway_orders.find_one({"id": doc_id}, {"_id": 0})
    if not o or o.get("owner_entity_id") not in ctx.entity_ids:
        raise err(404, "DOC_NOT_FOUND", "Putaway Order tidak ditemukan.")
    ctx.assert_warehouse(o.get("to_warehouse_id"), "gudang tujuan PA ini")
    rows = [_row(i["roll_id"], i.get("roll_no"), (i.get("epc") or "").upper(), PA_STATE.get(i.get("status"), i.get("status")),
                 sku=i.get("sku"), product_name=i.get("product_name"), qty=i.get("qty"), unit=i.get("unit"), lot=i.get("lot"),
                 grade=i.get("grade")) for i in o.get("items") or []]
    return {"rows": rows, "number": o.get("pa_number"), "title": f"Putaway {o.get('pa_number')}", "status": o.get("status"),
            "status_label": label(o.get("status")), "warehouse_id": o.get("to_warehouse_id"),
            "closed": o.get("status") not in ARRIVAL_STATUSES, "labels_allowed": True}


async def _transfer_doc(ctx: HandheldCtx, doc_id: str) -> Dict[str, Any]:
    t = await db.warehouse_transfers.find_one({"id": doc_id}, {"_id": 0})
    ents = {t.get("entity_id"), t.get("source_entity_id"), t.get("dest_entity_id")} - {None} if t else set()
    if not t or not (ents & set(ctx.entity_ids)):
        raise err(404, "DOC_NOT_FOUND", "Transfer tidak ditemukan.")
    if t.get("transfer_kind") == "inter_entity":
        raise err(400, "DOC_KIND_UNSUPPORTED", "Transfer antar badan usaha tidak memindah fisik — tidak ada penerimaan.")
    ctx.assert_warehouse(t.get("dest_warehouse_id"), "gudang tujuan transfer ini")
    return t


async def _exp_transfer(ctx: HandheldCtx, kind: str, doc_id: str) -> Dict[str, Any]:
    from services import transfer_receipt_service as trs
    t = await _transfer_doc(ctx, doc_id)
    summ = await trs.summary(t)
    epcs = await epc_map([r["roll_id"] for r in summ["rolls"]])
    state = {"in_transit": "pending", "received": "done", "received_damaged": "done", "received_hold": "done"}
    rows = [_row(r["roll_id"], r.get("roll_no"), epcs.get(r["roll_id"], ""), state.get(r["state"], r["state"]),
                 sku=r.get("sku"), product_name=r.get("product_name"), qty=r.get("length"), unit=r.get("unit"), lot=r.get("lot"))
            for r in summ["rolls"]]
    untagged = [{"roll_id": r["roll_id"], "roll_no": r["roll_no"], "reason": "tanpa tag aktif — pindai label"}
                for r in rows if not r["epc"] and r["state"] == "pending"]
    names, bawaan = await wh_names([t.get("source_warehouse_id")]), t.get("jenis") == "bawa_transit"
    bins, recommended = await dest_bins(t, rows)
    return {"rows": rows, "untagged": untagged, "number": transfer_no(t),
            "title": f"Transfer dari {names.get(t.get('source_warehouse_id'), 'gudang lain')}", "status": t.get("status"),
            "status_label": label(t.get("status")), "warehouse_id": t.get("dest_warehouse_id"),
            "closed": t.get("status") not in ("dispatched", "partially_received"), "labels_allowed": True,
            "bins": [] if bawaan else bins, "recommended_bins": [] if bawaan else recommended, "bin_required": not bawaan}      # barang bawaan tidak ditaruh di rak


async def dest_bins(t: Dict[str, Any], rows: List[Dict[str, Any]]) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    """Rak tujuan terima transfer (keputusan pemilik 7 Des: WAJIB, otomatis/manual, harus tahu penuh/tidak).

    Isi = jumlah roll fisik di rak (semua PT), kapasitas = `capacity_rolls` (kosong = tanpa batas). Rekomendasi =
    evaluator penempatan yang SAMA dengan web (`placement_rules.recommend`) untuk roll pertama yang belum diterima.
    """
    from services import placement_rules as pr
    dest = await db.warehouses.find_one({"id": t.get("dest_warehouse_id")}, {"_id": 0}) or {}
    if not dest:
        return [], []
    nodes = pr.flatten_nodes(dest)
    contents = await pr.bin_contents(dest["id"], [n["bin"]["id"] for n in nodes])
    bins = []
    for n in nodes:
        eff = pr.effective(dest, n)
        cap, count = eff["capacity_rolls"], contents.get(n["bin"]["id"], {}).get("count", 0)
        bins.append({"id": n["bin"]["id"], "code": n["bin"].get("code", ""), "path": n["path"], "function": eff["function"],
                     "roll_count": count, "capacity_rolls": cap, "free_rolls": (cap - count) if cap else None,
                     "full": bool(cap) and count >= cap})
    bins.sort(key=lambda b: (b["full"], b["function"] != "staging", b["code"]))
    first = next((r for r in rows if r.get("state") == "pending"), None)
    recommended: List[Dict[str, Any]] = []
    if first:
        roll = await db.inventory_rolls.find_one({"id": first["roll_id"]}, {"_id": 0}) or {}
        prod = await db.products.find_one({"id": roll.get("product_id")}, {"_id": 0}) or {} if roll else {}
        if roll:
            # Nilai roll SEOLAH sudah tiba di gudang tujuan (sama dengan transfer_receipt_service saat terima) — roll masih
            # tercatat di gudang asal, evaluator akan menolak semua rak ("bin bukan di gudang roll ini").
            arrived = {**roll, "warehouse_id": dest["id"], "bin_id": None,
                       "owner_entity_id": t.get("dest_entity_id") or roll.get("owner_entity_id")}
            rec = await pr.recommend(dest, arrived, prod, limit=5, extra_status_ok=("in_transit_transfer",))
            recommended = [{k: s.get(k) for k in ("bin_id", "bin_code", "path", "reason", "roll_count", "capacity_rolls", "free_rolls")}
                           for s in rec.get("suggestions") or []]
    return bins[:300], recommended


OPEN_SESSION_FIELDS = {"_id": 0, "scan_log": 0}


async def cycle_entities(ctx: HandheldCtx, warehouse_id: str) -> List[str]:
    """PT pengguna yang BOLEH memakai gudang ini (E4.1: gudang khusus PT lain = menghitung barang orang)."""
    from services.warehouse_scope_service import is_usable
    wh = await db.warehouses.find_one({"id": warehouse_id}, {"_id": 0}) or {}
    return sorted(e for e in set(ctx.entity_ids) if is_usable(wh, e))


async def find_session(ctx: HandheldCtx, kind: str, doc_id: str) -> Optional[Dict[str, Any]]:
    """Sesi TERBUKA dokumen ini (tanpa membuat). `None` = belum ada / sudah selesai."""
    if kind in ("outbound_so", "outbound_sample"):
        from services.loading_check_service import _open_q
        order_id, wid, pj, rid = split_doc(doc_id)
        q: Dict[str, Any] = _open_q(order_id, wid, rid, pj)
    elif kind == "cycle_count":
        q = {"kind": "cycle_count", "warehouse_id": doc_id, "status": "open", "scope_entity_ids": await cycle_entities(ctx, doc_id)}
    elif kind == "print_verify":
        q = {"print_job_id": doc_id, "status": "open"}
    else:
        return None
    return await db.rfid_verify_sessions.find_one(q, OPEN_SESSION_FIELDS, sort=[("created_at", -1)])   # kiriman yang terakhir mulai dicek


async def start_session(ctx: HandheldCtx, kind: str, doc_id: str) -> Dict[str, Any]:
    """Buat/ambil sesi lewat layanan asal (idempoten: sesi terbuka yang ada dikembalikan)."""
    if kind in ("outbound_so", "outbound_sample"):
        from services import loading_check_service as lc
        order_id, wid, pj, rid = split_doc(doc_id)
        ctx.assert_warehouse(wid, "gudang pengiriman ini")
        return await lc.start(order_id, ctx.entity_ids, ctx.actor_name, wid, rid, pj)
    if kind == "cycle_count":
        from services import cycle_count_service as cc
        from services import warehouse_scope_service as whscope
        ctx.assert_warehouse(doc_id, "gudang ini")
        ents = await cycle_entities(ctx, doc_id)
        if not ents:   # pesan penolakan asal (gudang khusus PT lain)
            await whscope.assert_usable(doc_id, ctx.entity_ids[0] if ctx.entity_ids else None,
                                        action="melakukan stock opname RFID di sini")
        return await cc.start(doc_id, ents, ctx.actor_name)
    from services import rfid_print_service as rps
    job = await rps.get_print_job(doc_id, ctx.entity_ids)
    ctx.assert_warehouse(job.get("warehouse_id"), "print job ini")
    return await rps.start_verify(doc_id, ctx.entity_ids, ctx.actor_name)


async def doc_guard(ctx: HandheldCtx, kind: str, doc_id: str) -> Dict[str, Any]:
    """Penjaga dokumen sesi tanpa efek samping: judul, gudang, hasil terakhir."""
    if kind in ("outbound_so", "outbound_sample"):
        order_id, wid, pj, rid = split_doc(doc_id)
        ctx.assert_warehouse(wid, "gudang pengiriman ini")
        so = await db.sales_orders.find_one({"id": order_id}, {"_id": 0, "entity_id": 1, "number": 1, "loading_checks": 1, "loading_checks_truk": 1})
        if not so or (so.get("entity_id") and so["entity_id"] not in ctx.entity_ids):
            raise err(404, "DOC_NOT_FOUND", "SO tidak ditemukan.")
        last = (((so.get("loading_checks_truk") or {}).get(wid) or {}).get(pj, {}).get(rid or "satu") if pj else (so.get("loading_checks") or {}).get(wid)) or {}
        p = await db.perjalanan_kirim.find_one({"id": pj}, {"_id": 0, "number": 1, "vehicle_plate": 1, "courier_name": 1}) if pj else None
        truk = f" · {p.get('vehicle_plate') or p.get('courier_name') or p.get('number')}" if p else ""
        return {"number": so.get("number"), "title": f"Cek muat {so.get('number')}{truk}", "warehouse_id": wid,
                "last_result": {**{k: last.get(k) for k in ("result", "matched", "expected", "checked_at")},
                                "missing": len(last.get("missing") or []), "extra": len(last.get("extra") or [])} if last else None}
    if kind == "cycle_count":
        ctx.assert_warehouse(doc_id, "gudang ini")
        return {"number": ctx.wh_name(doc_id), "title": f"Opname RFID {ctx.wh_name(doc_id)}", "warehouse_id": doc_id}
    job = await db.rfid_print_jobs.find_one({"id": doc_id}, {"_id": 0, "items.zpl": 0})
    if not job or job.get("owner_entity_id") not in ctx.entity_ids:
        raise err(404, "DOC_NOT_FOUND", "Print job tidak ditemukan.")
    ctx.assert_warehouse(job.get("warehouse_id"), "print job ini")
    return {"number": job.get("job_number"), "title": f"Verifikasi {job.get('job_number')}",
            "warehouse_id": job.get("warehouse_id"), "job_status": job.get("status")}


def _session_rows(sess: Dict[str, Any]) -> List[Dict[str, Any]]:
    """PRN-ERP K-E — baris `check` (label tindak lanjut "periksa"): selesai hanya bila terbaca PERANGKAT (`proof_epcs`);
    nama produk diawali "Periksa · " supaya APK lama (yang tidak mengenal `check`) tetap menandainya di daftar."""
    scanned = set(sess.get("scanned_epcs") or [])
    proof = set(sess.get("proof_epcs") or [])
    out = []
    for e in sess.get("expected") or []:
        if e.get("check"):
            out.append(_row(e["roll_id"], e.get("roll_no"), e["epc"], "done" if e["epc"] in proof else "pending",
                            sku=e.get("sku"), product_name=f"Periksa · {e.get('product_name') or ''}".strip(" ·"),
                            check=True, check_reason=e.get("check_reason"), check_label=e.get("check_label")))
        else:   # PRN-ERP I2 — verifikasi cetak: selesai hanya oleh bacaan perangkat (opname/cek muat: semua pindaian)
            done = e["epc"] in (proof if sess.get("kind") == "print_verify" or sess.get("print_job_id") else scanned)
            out.append(_row(e["roll_id"], e.get("roll_no"), e["epc"], "done" if done else "pending",
                            sku=e.get("sku"), product_name=e.get("product_name")))
    return out


async def _exp_session(ctx: HandheldCtx, kind: str, doc_id: str, start: bool = False) -> Dict[str, Any]:
    head = await doc_guard(ctx, kind, doc_id)
    sess = await find_session(ctx, kind, doc_id)
    if not sess and start:
        sess = await start_session(ctx, kind, doc_id)
    if not sess:
        return {"rows": [], **head, "status": "not_started", "status_label": "Sesi belum dimulai", "session_id": None,
                "needs_start": True, "closed": False, "labels_allowed": False, "version_extra": None}
    resolved = set(sess.get("untagged_resolved") or [])
    untagged = [{**u, "resolved": u.get("roll_id") in resolved} for u in sess.get("untagged") or []]
    rows = _session_rows(sess)
    # Lokasi & panjang per roll — operator yang mencari roll kurang perlu tahu raknya (dulu hanya SKU & nama).
    info = {r["id"]: r async for r in db.inventory_rolls.find(
        {"id": {"$in": [r["roll_id"] for r in rows if r.get("roll_id")]}},
        {"_id": 0, "id": 1, "bin_code": 1, "length_remaining": 1, "unit": 1, "lot": 1})}
    for r in rows:
        x = info.get(r.get("roll_id")) or {}
        r.update({"bin_code": x.get("bin_code") or "", "qty": x.get("length_remaining"), "unit": x.get("unit"), "lot": x.get("lot")})
    return {"rows": rows, **head, "status": sess.get("status"),
            "status_label": "Sesi terbuka" if sess.get("status") == "open" else label(sess.get("status")),
            "session_id": sess["id"], "needs_start": False, "closed": sess.get("status") != "open", "untagged": untagged,
            "untagged_total": sess.get("untagged_count", len(untagged)),
            "labels_allowed": kind in ("outbound_so", "outbound_sample"),
            "not_committed_count": sess.get("not_committed_count", 0), "version_extra": sess["id"]}


async def cutting_task(ctx: HandheldCtx, task_id: str) -> Dict[str, Any]:
    t = await db.wms_tasks.find_one({"id": task_id, "task_subtype": "sample_cut"}, {"_id": 0})
    if not t or t.get("entity_id") not in ctx.entity_ids:
        raise err(404, "DOC_NOT_FOUND", "Tugas potong sampel tidak ditemukan.")
    ctx.assert_warehouse(t.get("warehouse_id"), "tugas potong ini")
    return t


async def _exp_cutting(ctx: HandheldCtx, kind: str, doc_id: str) -> Dict[str, Any]:
    t = await cutting_task(ctx, doc_id)
    need = float(t.get("quantity") or 0)
    cands = await db.inventory_rolls.find(
        {"product_id": t["product_id"], "warehouse_id": t["warehouse_id"], "status": "available", **BEBAS, "active_movement": None,
         "length_remaining": {"$gte": need - 0.001}}, {"_id": 0, "id": 1, "roll_no": 1, "length_remaining": 1, "unit": 1, "lot": 1,
                                                       "bin_code": 1}).sort("created_at", 1).to_list(200)
    epcs = await epc_map([c["id"] for c in cands])
    rows = [_row(c["id"], c.get("roll_no"), epcs.get(c["id"], ""), "pending", qty=c.get("length_remaining"), unit=c.get("unit"),
                 lot=c.get("lot"), bin_code=c.get("bin_code"), suggested=c["id"] == t.get("suggested_roll_id"),
                 sku=t.get("sku"), product_name=t.get("product_name")) for c in cands]
    rows.sort(key=lambda r: not r["suggested"])
    cut = t.get("status") not in ("created", "picking") or float(t.get("picked_qty") or 0) > 0
    from services.sample_sale_service import tandai_potong
    await tandai_potong([t])
    return {"rows": rows, "number": t.get("order_number"), "title": f"Potong {t.get('product_name')}: {t['sample_potong']['teks']}", "status": t.get("status"),
            "status_label": label(t.get("status")), "warehouse_id": t.get("warehouse_id"), "closed": cut, "labels_allowed": True,
            "task": {k: t.get(k) for k in ("id", "order_id", "order_number", "customer_name", "product_id", "product_name", "sku",
                                           "quantity", "unit", "suggested_roll_id", "suggested_roll_no", "status", "sample_potong")},
            "version_extra": t.get("suggested_roll_id")}


async def registration_session(ctx: HandheldCtx, sid: str) -> Dict[str, Any]:
    s = safe_doc(await db.cycle_count_sessions.find_one({"id": sid, "mode": "registration"}, {"_id": 0}))
    if not s or (s.get("entity_id") and s["entity_id"] not in ctx.entity_ids):
        raise err(404, "DOC_NOT_FOUND", "Sesi Daftar Awal tidak ditemukan.")
    ctx.assert_warehouse(s.get("warehouse_id"), "sesi Daftar Awal ini")
    return s


async def _exp_registration(ctx: HandheldCtx, kind: str, doc_id: str) -> Dict[str, Any]:
    from services.location_service import flatten_bins
    from services import warehouse_scope_service as whscope
    s = await registration_session(ctx, doc_id)
    reg = s.get("registration") or {}
    wh = await db.warehouses.find_one({"id": s["warehouse_id"]}, {"_id": 0}) or {}
    keep = set(reg.get("bin_ids") or [])
    bins = [{"id": b["bin_id"], "code": b.get("code", ""), "rack_id": b.get("rack_id") or "-", "rack": b.get("rack", ""),
             "zone": b.get("zone", ""), "path": b.get("path", "")} for b in flatten_bins(wh) if b["bin_id"] in keep]
    lines = await db.initial_registration_lines.find({"session_id": doc_id, "status": {"$in": ["draft", "applied"]}},
                                                     {"_id": 0, "id": 1, "epc": 1, "bin_code": 1, "sku": 1, "tag_state": 1,
                                                      "matched_roll_id": 1}).to_list(20000)
    rows = [_row(ln.get("matched_roll_id") or "", "", ln["epc"], "done", line_id=ln["id"], bin_code=ln.get("bin_code"),
                 sku=ln.get("sku"), tag_state=ln.get("tag_state")) for ln in lines]
    dilayani = [e for e in ctx.entity_ids if whscope.is_usable(wh, e)]   # G3-A — barang hanya masuk ke gudang yang melayani PT pemiliknya
    nama = await whscope.entity_name_map()
    owners = [{"id": e, "name": nama.get(e) or e} for e in dilayani]
    units = [u.get("aliases", [u.get("code", "").lower()])[0] async for u in db.uoms.find(
        {"status": {"$ne": "inactive"}, "base_type": {"$in": ["length", "weight"]}}, {"_id": 0, "aliases": 1, "code": 1})]
    return {"rows": rows, "number": s.get("number"), "title": s.get("name") or "Daftar Awal", "status": s.get("status"),
            "status_label": label(s.get("status")), "warehouse_id": s["warehouse_id"], "closed": s.get("status") != "running",
            "labels_allowed": False,
            "registration": {"epc_mode": reg.get("epc_mode"), "freeze_mode": reg.get("freeze_mode"), "bins": bins,
                             "owners": owners, "default_owner": s.get("entity_id") or (dilayani[0] if dilayani else ""),
                             "units": units or ["meter", "yard", "kg"], "grades": dr.active_grade_values(),
                             "racks_done": sorted((reg.get("rack_marks") or {}).keys())}}


async def catalog(ctx: HandheldCtx, q: str = "", limit: int = 3000) -> Dict[str, Any]:
    """Daftar produk aktif bersatuan dasar untuk form Daftar Awal (cache offline perangkat). Produk tergantikan disertakan
    dengan penunjuk penggantinya — server tetap mengikuti rantai `superseded_by` saat baris disimpan."""
    from services import kode_produk_service as kps
    query: Dict[str, Any] = {"base_unit": {"$nin": [None, ""]}, "status": {"$nin": ["inactive", "archived", "deleted"]}}
    cari = q.strip()
    if cari:
        import re
        # KODE (spec §5.7, R-11) — saringan lebar; keputusan akhir `cocok_cari_produk` (SKU tersamar sesuai pelaku,
        # kode lama cocok persis)
        query["$or"] = [{"sku": {"$regex": kps.pola_cari_luas(cari), "$options": "i"}},
                        {"name": {"$regex": re.escape(cari), "$options": "i"}}, kps.kueri_kode_lama(cari)]
    rows = await db.products.find(query, {"_id": 0, "id": 1, "sku": 1, "name": 1, "base_unit": 1, "category": 1,
                                          "superseded_by": 1, "kode_lama": 1, "grade": 1,   # KODE M-1 — nama tanpa grade
                                          "variant_attrs.grade": 1}).sort("sku", 1).to_list(max(1, min(int(limit or 3000), 5000)))
    if cari:
        from services.field_visibility import hidden_for_user
        tersembunyi = await hidden_for_user(ctx.user or {})
        rows = [p for p in rows if kps.cocok_cari_produk(p, cari, tersembunyi)]
    return {"server_time": now_iso(), "count": len(rows), "version": digest([(p["id"], p.get("sku"), p.get("base_unit")) for p in rows])[:16],
            "products": [{k: p.get(k) for k in ("id", "sku", "name", "base_unit", "category")} | (
                {"superseded_by": str(p["superseded_by"])} if p.get("superseded_by") else {}) | (
                {"kode_lama": list(p["kode_lama"])} if p.get("kode_lama") else {}) | (
                {"ditemukan_lewat": kps.LEWAT_KODE_LAMA} if cari and kps.cocok_kode_lama(p, cari) else {})
                for p in rows]}


# ─── PT pemilik dokumen (sinyal data seketika) ───────────────────────────────
# DS-T5 — PT pemilik per jenis: (koleksi, saringan tambahan, field PT), dibaca seperti pemeriksaan cakupan per jenis.
_OWNER_FIELDS: Dict[str, Tuple[str, Dict[str, Any], Tuple[str, ...]]] = {
    "putaway_in": ("putaway_orders", {}, ("owner_entity_id",)),                                     # _exp_pa
    "transfer_in": ("warehouse_transfers", {}, ("entity_id", "source_entity_id", "dest_entity_id")),  # _transfer_doc
    "outbound_so": ("sales_orders", {}, ("entity_id",)),                                            # doc_guard
    "outbound_sample": ("sales_orders", {}, ("entity_id",)),                                        # doc_guard
    "print_verify": ("rfid_print_jobs", {}, ("owner_entity_id",)),                                  # doc_guard
    "cutting": ("wms_tasks", {"task_subtype": "sample_cut"}, ("entity_id",)),                       # cutting_task
    "registration": ("cycle_count_sessions", {"mode": "registration"}, ("entity_id",)),            # registration_session
}


async def doc_entities(ctx: HandheldCtx, kind: str, doc_id: str) -> List[str]:
    """DS-T5 — PT pemilik dokumen tugas untuk tanda sinyal "data seketika" (spec §5.4a aturan 1): handheld tidak punya
    entitas aktif yang berarti, jadi PT diambil dari dokumennya (transfer antar-PT → kedua PT; opname → `cycle_entities`).
    Tidak memeriksa cakupan dan tidak melempar: jenis tak dikenal, id cek muat tanpa `~`, atau dokumen tidak ada → `[]`."""
    doc_id = doc_id or ""
    if kind == "outbound_makloon":   # GRG — PT daftar kirim makloon
        from services import handheld_makloon
        return await handheld_makloon.doc_entities(doc_id)
    if kind == "cycle_count":
        return await cycle_entities(ctx, doc_id) if await db.warehouses.find_one({"id": doc_id}, {"_id": 1}) else []
    spec = _OWNER_FIELDS.get(kind)
    if spec and kind in ("outbound_so", "outbound_sample"):
        doc_id = doc_id.split("~", 1)[0] if "~" in doc_id else ""
    if not spec or not doc_id:
        return []
    coll, extra, fields = spec
    d = await db[coll].find_one({"id": doc_id, **extra}, {"_id": 0, **{f: 1 for f in fields}}) or {}
    return list(dict.fromkeys(v for v in (d.get(f) for f in fields) if isinstance(v, str) and v))


#: G3-A — kolom gudang tempat dokumen tiap jenis dikerjakan (kolom yang sama dengan pemeriksaan `assert_warehouse` per jenis).
_WAREHOUSE_FIELD = {"putaway_in": "to_warehouse_id", "transfer_in": "dest_warehouse_id"}


async def dalam_jangkauan(ctx: HandheldCtx, kind: str, doc_id: str, pemilik: List[str]) -> bool:
    """Dokumen milik PT `pemilik` ini ada dalam jangkauan operator? PT penugasannya: ya. PT lain (petugas gudang yang bekerja
    untuk semua PT): hanya bila barangnya di gudang perangkat dan lokasi kerjanya."""
    if set(pemilik) & set(ctx.pt_tugas):
        return True
    if not set(pemilik) & set(ctx.entity_ids):
        return False
    if kind in ("outbound_so", "outbound_sample"):
        return split_doc(doc_id)[1] in ctx.warehouse_ids
    if kind == "cycle_count":
        return doc_id in ctx.warehouse_ids
    coll, kolom = ("makloon_issue_plans" if kind == "outbound_makloon" else _OWNER_FIELDS[kind][0]), _WAREHOUSE_FIELD.get(kind, "warehouse_id")
    d = await db[coll].find_one({"id": doc_id}, {"_id": 0, kolom: 1}) or {}
    return d.get(kolom) in ctx.warehouse_ids
