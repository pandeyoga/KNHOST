"""Notifikasi "giliran Anda" — setiap dokumen berpindah tahap, peran yang harus bertindak
berikutnya diberi tahu di lonceng (dalam aplikasi), dan pemberitahuan tahap sebelumnya ditutup.

Cakupan tahap 1 (keputusan pemilik 2026-09): Sales Order, Purchase Order, Retur Penjualan,
Retur Pembelian, Permintaan Sample.

Mekanisme (tahan terhadap jalur transisi yang tersebar):
  * `after_audit()` — dipanggil dari `dependencies.audit()` (fire-and-forget) → cek 1 dokumen seketika.
  * `scan()` — job terjadwal (tiap 5 menit) menyapu semua dokumen; menangkap transisi yang
    tidak lewat audit. Tanda tahap TERAKHIR yang sudah diberi tahu disimpan di `turn_marks` (doc, status).

G2-B — terbaca tidak sama dengan selesai:
  * giliran KERJA (aturan ber-`permission`) tetap di "Giliran saya" sampai dokumennya pindah tahap atau pekerjaannya beres
    (`sudah_beres`), walau notifikasinya sudah dibaca; giliran KABAR (hanya untuk pembuatnya: ditolak, selesai) hilang saat
    dibaca;
  * dokumen yang kembali ke tahap yang sama memberi tahu lagi (dulu hanya sekali seumur dokumen).
"""
import asyncio
import logging
from typing import Any, Dict, Iterable, List, Optional

from db import db
from core_utils import now_iso, rupiah, total_dokumen
logger = logging.getLogger(__name__)


log = logging.getLogger("turn")

#: Layar tempat pekerjaan gudangnya dikerjakan. Dulu semua kabarnya menunjuk "operations", yang membuka pindah gudang dan opname, bukan barangnya;
#: kabar lama yang sudah tersimpan dibetulkan saat dibaca (`notification_doc_ref.attach_doc_refs`).
LAYAR_GUDANG = {"sales_orders": "wms-outbound", "purchase_orders": "goods-receipts"}

# (peran penerima, judul giliran, tautan view) per koleksi × status. Status yang tidak ada
# di peta = tidak ada "giliran" (terminal / menunggu pihak luar).
TURN_MAP: Dict[str, Dict[str, Dict[str, Any]]] = {
    "sales_orders": {
        "waiting_approval": {"roles": ("manager",), "permission": ("order", "approve"), "title": "Setujui pesanan", "link": "approvals"},
        "waiting_stock":    {"roles": ("md", "warehouse_admin"), "permission": ("purchase_requisition", "create"), "title": "Stok kurang — atur pemenuhan", "link": "orders"},
        "approved":         {"roles": ("sales_admin",), "permission": ("order", "confirm"), "owner": True, "title": "Konfirmasi pesanan ke pelanggan", "link": "orders"},
        "confirmed":        {"roles": ("warehouse", "warehouse_admin"), "permission": ("wms", "scan"), "title": "Siapkan barang (pengambilan)", "link": LAYAR_GUDANG["sales_orders"]},
        "picked":           {"roles": ("warehouse", "warehouse_admin"), "permission": ("wms", "scan"), "title": "Kirim pesanan", "link": LAYAR_GUDANG["sales_orders"]},
        "partially_shipped": {"roles": ("warehouse", "warehouse_admin"), "permission": ("wms", "scan"), "title": "Lanjutkan pengiriman sisa", "link": LAYAR_GUDANG["sales_orders"]},
        "shipped":          {"roles": ("finance",), "permission": ("tax_invoice", "create"), "title": "Terbitkan faktur & tagih", "link": "finance"},
        "cancelled":        {"owner": True, "title": "Pesanan dibatalkan", "link": "orders", "severity": "warning"},
    },
    "purchase_orders": {
        # waiting_approval sudah punya notifikasi aksi khusus (notify_po_awaiting_approval).
        "pending":   {"roles": ("warehouse", "warehouse_admin"), "permission": ("wms", "scan"), "title": "PO disetujui — siapkan penerimaan barang", "link": LAYAR_GUDANG["purchase_orders"]},
        "receiving": {"roles": ("warehouse", "warehouse_admin"), "permission": ("wms", "scan"), "title": "Lanjutkan penerimaan barang PO", "link": LAYAR_GUDANG["purchase_orders"]},
        "partial":   {"roles": ("md",), "permission": ("purchase_order", "update"), "owner": True, "title": "PO diterima sebagian — tindak lanjut ke pemasok", "link": "purchase-orders"},
        "completed": {"roles": ("finance",), "permission": ("vendor_bill", "create"), "title": "PO lengkap — cocokkan tagihan pemasok", "link": "finance"},
        "rejected":  {"owner": True, "title": "PO ditolak", "link": "purchase-orders", "severity": "warning"},
    },
    "sales_returns": {
        "pending_approval": {"roles": ("manager",), "permission": ("sales_return", "approve"), "title": "Setujui retur penjualan", "link": "approvals"},
        "approved":         {"roles": ("warehouse", "warehouse_admin"), "permission": ("inspection", "inspect"), "title": "Terima barang retur & mulai inspeksi", "link": "returns"},
        "inspecting":       {"roles": ("warehouse_admin",), "permission": ("inspection", "decide"), "title": "Selesaikan inspeksi retur", "link": "returns"},
        "inspected":        {"roles": ("finance", "sales_admin"), "permission": ("sales_return", "update"), "title": "Proses uang pelanggan retur", "link": "returns"},
        "refund_settled":   {"owner": True, "title": "Retur selesai — pengembalian dana", "link": "returns"},
        "credit_settled":   {"owner": True, "title": "Retur selesai — saldo pelanggan", "link": "returns"},
        "nego_settled":     {"owner": True, "title": "Retur selesai — nego", "link": "returns"},
        "settled":          {"owner": True, "title": "Retur selesai — per roll (campuran)", "link": "returns"},
        "rejected":         {"owner": True, "title": "Retur ditolak", "link": "returns", "severity": "warning"},
    },
    "purchase_returns": {
        "pending_approval": {"roles": ("manager",), "permission": ("purchase_return", "approve"), "title": "Setujui retur pembelian", "link": "approvals"},
        "approved":         {"roles": ("warehouse", "warehouse_admin"), "permission": ("purchase_return", "create"), "title": "Kirim barang retur ke pemasok", "link": "purchase-returns"},
        "rejected":         {"owner": True, "title": "Retur pembelian ditolak", "link": "purchase-returns", "severity": "warning"},
    },
}
# RQC-T10 — peta giliran retur alur pemeriksaan dua tahap (spec §5.2, §5.4, §9): dipilih `rule_for` bila `doc.flow == "qc2"`;
# peta lama di atas TIDAK berubah (retur lama `approved` tetap ke gudang). Status qc2 ⊂ status peta lama, jadi sapuan
# `scan()` (yang membaca status dari `TURN_MAP`) ikut menangkapnya. `approved` qc2 = menunggu Finance (bukan gudang).
TURN_MAP_QC2: Dict[str, Dict[str, Dict[str, Any]]] = {
    "sales_returns_qc2": {
        "pending_approval": {"roles": ("manager",), "permission": ("sales_return", "approve"), "title": "Putuskan boleh retur", "link": "approvals"},
        "approved":         {"roles": ("finance",), "permission": ("sales_return", "post"), "title": "Proses uang pelanggan retur", "link": "returns"},
        **{s: {"owner": True, "title": "Uang retur pelanggan selesai", "link": "returns"}
           for s in ("refund_settled", "credit_settled", "nego_settled", "settled")},
        "rejected":         {"owner": True, "title": "Retur ditolak — kembalikan barang ke pelanggan", "link": "returns", "severity": "warning"},
    },
}
#: koleksi → kunci peta qc2
QC2_MAP_KEY = {"sales_returns": "sales_returns_qc2"}


#: PP-07 — retur beli yang harganya belum diketahui: statusnya menunggu persetujuan, tetapi gilirannya mengisi harga dulu.
ISI_HARGA: Dict[str, Any] = {"roles": ("manager",), "permission": ("purchase_return", "update"), "title": "Isi harga beli retur", "link": "purchase-returns"}


#: PP-27 (PG-1260) — batal atau tutup sisanya sedang diputus: gudang tidak disuruh melanjutkan pekerjaan yang pasti ditolak. Tandanya
#: dibedakan, jadi begitu diputus dan pesanannya tetap jalan, giliran aslinya dikabarkan lagi.
TUNGGU_BATAL: Dict[str, Any] = {"roles": ("warehouse", "warehouse_admin"), "permission": ("wms", "scan"), "title": "Tahan dulu, tunggu keputusan batal atau tutup sisa", "link": LAYAR_GUDANG["sales_orders"]}
DI_GUDANG = ("confirmed", "picked", "partially_shipped")
#: aturan yang tandanya dibedakan dari statusnya: (aturan, akhiran tanda, tahap yang ditulis di kabarnya)
_BERTANDA = ((ISI_HARGA, "isi_harga", "harga belum diisi"), (TUNGGU_BATAL, "diajukan_batal", "menunggu keputusan"))


def _menunggu_harga(coll: str, doc: Dict[str, Any]) -> bool:
    from services.retur_tanpa_harga import belum
    return coll == "purchase_returns" and doc.get("status") == "pending_approval" and belum(doc)


def rule_for(coll: str, doc: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """Aturan giliran dokumen pada statusnya: retur qc2 → `TURN_MAP_QC2`; selain itu `TURN_MAP` (perilaku lama)."""
    status = str((doc or {}).get("status") or "")
    if coll in QC2_MAP_KEY and str((doc or {}).get("flow") or "") == "qc2":
        return TURN_MAP_QC2[QC2_MAP_KEY[coll]].get(status)
    if _menunggu_harga(coll, doc or {}):
        return ISI_HARGA
    if coll == "sales_orders" and status in DI_GUDANG and ((doc or {}).get("cancel_request") or {}).get("status") == "pending":
        return TUNGGU_BATAL
    return TURN_MAP.get(coll, {}).get(status)


# PERAN & HAK AKSES — `roles` = niat desain semula (dokumentasi + peran bawaan yang masih memegang
# izinnya); `permission` = GERBANG yang sebenarnya. Penerima = peran (bawaan maupun kustom) yang
# memegang izin itu menurut matriks yang berlaku, minus admin (admin bukan pelaksana giliran).


async def turn_roles(rule: Dict[str, Any]) -> tuple:
    perm = rule.get("permission")
    if not perm:
        return tuple(rule.get("roles") or ())
    from services.notification_audience import roles_with_permission
    holders = set(await roles_with_permission(perm[0], perm[1]))
    # Peran pengawas memegang hampir semua izin — mereka bukan pelaksana giliran, kecuali rule memang menyebutnya
    # (mis. persetujuan). PR-T4: "pengawas" = kategori kerja (dulu nama persis admin/manager, sehingga peran kustom
    # berdasar Manajer menerima semua giliran pelaksana); rule "menyebut" peran = id-nya atau alamat notifikasi yang
    # ikut ia terima (`notify_addresses`, bawaan peran kustom = peran dasarnya).
    import role_registry as reg
    named = set(rule.get("roles") or ())
    for h in list(holders):
        if reg.category_of(h) == "pengawas" and h not in named \
                and not named.intersection(reg.notify_addresses(h)):
            holders.discard(h)
    return tuple(sorted(holders))
ALIASES = {"sales_order": "sales_orders", "purchase_order": "purchase_orders", "sales_return": "sales_returns",
           "purchase_return": "purchase_returns"}
# KP-T7 (KP-20) — batas "dokumen diam" sapuan terjadwal (dulu konstanta STALE_DAYS 7) kini `notif.turn_stale_days` per PT.
OWNER_FIELDS = ("created_by", "requested_by", "sales_id", "sales_user_id", "requested_by_id")


def stage_text(status: str) -> str:
    """UAT 24 Okt (audit UI tahap 2, G5-10) — label tahap untuk teks notifikasi. Dulu kode mentah tercetak
    ("tahap: shipped", "tahap: refund_settled"); kini lewat peta status bersama (pdf_engine.status_label)."""
    from services.pdf_engine import status_label
    if status == "partial":   # hanya dipakai PO di TURN_MAP; di peta bersama "partial" = dibayar sebagian
        return "diterima sebagian"
    t = status_label(status) or str(status or "")
    return t[:1].lower() + t[1:]


def _number(doc: Dict[str, Any]) -> str:
    return str(doc.get("number") or doc.get("po_number") or doc.get("code") or doc.get("id") or "")


def _party(doc: Dict[str, Any]) -> str:
    return str(doc.get("customer_name") or doc.get("supplier_name") or "")


async def _owner_user_id(doc: Dict[str, Any]) -> str:
    """created_by di data lama bisa berisi id / email / nama — cari yang cocok."""
    for f in OWNER_FIELDS:
        v = str(doc.get(f) or "").strip()
        if not v:
            continue
        u = await db.users.find_one({"$or": [{"id": v}, {"email": v}, {"name": v}]}, {"_id": 0, "id": 1})
        if u:
            return u["id"]
    return ""


async def _mark(coll: str, doc_id: str, status: str) -> bool:
    """True bila dokumen BARU masuk tahap ini, termasuk kembali ke tahap yang pernah dilewati. Dua pemeriksaan bersamaan:
    satu yang menang (syarat pada tanda lamanya)."""
    dok = {"collection": coll, "doc_id": doc_id}
    akhir = await db.turn_marks.find_one(dok, {"_id": 0, "status": 1}, sort=[("created_at", -1)])
    if akhir and akhir["status"] == status:
        return False
    lama = await db.turn_marks.find_one({**dok, "status": status}, {"_id": 1, "created_at": 1})
    if lama:
        res = await db.turn_marks.update_one({"_id": lama["_id"], "created_at": lama.get("created_at")},
                                             {"$set": {"created_at": now_iso()}})
        return bool(res.modified_count)
    res = await db.turn_marks.update_one({**dok, "status": status}, {"$setOnInsert": {"created_at": now_iso()}}, upsert=True)
    return res.upserted_id is not None


def giliran_kerja(coll: str, status: str) -> bool:
    """True = pekerjaan (menunggu tindakan pemegang izin); False = kabar untuk pembuat dokumen."""
    rule = TURN_MAP.get(coll, {}).get(status) or {}
    return bool(rule.get("permission"))


def pola_kerja() -> str:
    """Pola `ref` notifikasi yang gilirannya pekerjaan (`giliran_kerja`), untuk saringan basis data."""
    tahap = "|".join(f"{coll}:[^:]+:(?:{'|'.join(st)})" for coll, st in
                     ((c, sorted(s for s in m if giliran_kerja(c, s))) for c, m in TURN_MAP.items()) if st)
    return f"^turn:(?:{tahap})(?:#|$)"


async def _pesanan_berfaktur(ids: List[str], terbaca: set) -> set:
    """Faktur sudah terbit; pesanan yang tidak meminta faktur cukup diketahui (penagihannya punya antrean sendiri)."""
    beres = set(await db.tax_invoices.distinct("order_id", {"order_id": {"$in": ids},
                                                            "status": {"$nin": ["draf", "batal", "diganti"]}, "trigger": {"$ne": "ongkir"}}))
    return beres | set(await db.sales_orders.distinct("id", {"id": {"$in": sorted(terbaca)},
                                                             "needs_tax_invoice": {"$ne": True}}))


async def _po_bertagihan(ids: List[str], _terbaca: set) -> set:
    from services.isi_tagihan import po_yang_ditagih
    return await po_yang_ditagih(ids, {"$nin": ["void", "cancelled", "rejected"]})


async def _retur_beli_terkirim(ids: List[str], _terbaca: set) -> set:
    return set(await db.purchase_returns.distinct("id", {"id": {"$in": ids}, "supplier_status": {
        "$nin": [None, "", "requested_supplier"]}}))


#: Tahap yang pekerjaannya selesai TANPA dokumennya pindah status (status akhirnya memang di situ).
BERES_TANPA_PINDAH = {("sales_orders", "shipped"): _pesanan_berfaktur, ("purchase_orders", "completed"): _po_bertagihan,
                      ("purchase_returns", "approved"): _retur_beli_terkirim}


async def sudah_beres(coll: str, status: str, ids: List[str], terbaca: Iterable[str] = ()) -> set:
    """Id dokumen yang gilirannya pada tahap ini sudah dikerjakan walau statusnya tetap. `terbaca` = id yang
    notifikasinya sudah dibaca SATU orang: hasilnya berlaku bagi orang itu saja. Kosong = beres bagi semua penerima."""
    periksa = BERES_TANPA_PINDAH.get((coll, status))
    return await periksa(ids, set(terbaca)) if periksa and ids else set()


def urai_ref(ref: Any) -> Optional[tuple]:
    """`turn:<koleksi>:<id>:<status>#<akun>` → (koleksi, id, status)."""
    p = str(ref or "").split("#", 1)[0].split(":")
    return (p[1], p[2], p[3]) if len(p) == 4 and p[0] == "turn" else None


#: Batas waktu notifikasi yang terakhir diperiksa `tutup_yang_beres`; sapuan berikutnya melanjutkan dari sini.
_SAMPAI = {"created_at": ""}


async def tutup_yang_beres(batas: int = 500) -> int:
    """Tutup giliran yang dokumennya sudah pindah tahap, sudah dikerjakan, atau sudah tidak ada: untuk semua penerimanya.
    Tahap yang cukup diketahui ditutup per orang, hanya pada notifikasi yang memang sudah dibaca penerimanya. Tiap sapuan
    memeriksa paling banyak `batas` notifikasi, dari yang terlama, lalu melanjutkan pada sapuan berikutnya."""
    from services.notification_service import resolve_action
    rows = await db.notifications.find(
        {"type": "turn", "resolved_at": {"$exists": False}, "created_at": {"$gt": _SAMPAI["created_at"]}},
        {"_id": 0, "id": 1, "ref": 1, "read": 1, "created_at": 1}).sort("created_at", 1).limit(batas).to_list(batas)
    _SAMPAI["created_at"] = str(rows[-1].get("created_at") or "") if len(rows) == batas else ""
    per: Dict[tuple, set] = {}
    dibaca: Dict[tuple, List[str]] = {}   # (koleksi, status, dokumen) → notifikasi yang sudah dibaca penerimanya
    for n in rows:
        u = urai_ref(n.get("ref"))
        if u and u[0] in TURN_MAP:
            per.setdefault((u[0], u[2]), set()).add(u[1])
            if n.get("read") and n.get("id"):
                dibaca.setdefault((u[0], u[2], u[1]), []).append(n["id"])
    n_tutup = 0
    for (coll, status), ids in per.items():
        masih = set(await db[coll].distinct("id", {"id": {"$in": list(ids)}, "status": status}))
        beres = (ids - masih) | await sudah_beres(coll, status, list(masih))
        for doc_id in beres:
            n_tutup += await resolve_action("turn", f"{coll}:{doc_id}", outcome="sudah dikerjakan", actor="sistem")
        cukup_tahu = {i for i in masih - beres if (coll, status, i) in dibaca}
        milik = [nid for i in await sudah_beres(coll, status, list(cukup_tahu), cukup_tahu) for nid in dibaca.get((coll, status, i), [])]
        if milik:
            r = await db.notifications.update_many({"id": {"$in": milik}, "resolved_at": {"$exists": False}}, {"$set": {
                "resolved_at": now_iso(), "resolution": "sudah dibaca", "resolved_by": "sistem"}})
            n_tutup += r.modified_count
    return n_tutup


def _is_stale(doc: Dict[str, Any], days: int) -> bool:
    ts = str(doc.get("updated_at") or doc.get("created_at") or "")
    if not ts:
        return False
    try:
        from datetime import datetime, timedelta, timezone
        t = datetime.fromisoformat(ts.replace("Z", "+00:00"))
        if t.tzinfo is None:
            t = t.replace(tzinfo=timezone.utc)
        return datetime.now(timezone.utc) - t > timedelta(days=days)
    except ValueError:
        return False


async def notify_turn(coll: str, doc: Dict[str, Any], *, stale_days: int = 0) -> int:
    from services.notification_service import create_addressed, resolve_action
    status = str(doc.get("status") or "")
    rule = rule_for(coll, doc)   # RQC-T10 — retur qc2: peta qc2
    if not doc.get("id"):
        return 0
    if not rule:
        # Masukan 16 Nov (Meja Saya: giliran 40 hari) — status TANPA giliran (selesai, kedaluwarsa, menunggu pihak luar)
        # juga menutup giliran tahap sebelumnya; dulu giliran lama tetap terbuka selamanya.
        if coll in TURN_MAP and await _mark(coll, doc["id"], status):
            await resolve_action("turn", f"{coll}:{doc['id']}", outcome=f"tahap → {status}", actor="sistem")
        return 0
    # PP-07 — tandanya dibedakan, jadi begitu harganya terisi penyetujunya dikabari walau statusnya tetap.
    tanda = next((t for t in _BERTANDA if t[0] is rule), None)
    if not await _mark(coll, doc["id"], f"{status}:{tanda[1]}" if tanda else status):
        return 0
    ref = f"turn:{coll}:{doc['id']}:{status}"
    # Tutup pemberitahuan giliran tahap sebelumnya untuk dokumen ini — SEBELUM lompatan dokumen lama (dulu sesudahnya,
    # sehingga dokumen lama yang berpindah tahap meninggalkan giliran lama terbuka).
    await resolve_action("turn", f"{coll}:{doc['id']}", outcome=f"tahap → {status}", actor="sistem",
                         kecuali_ref="" if coll == "purchase_returns" or status in DI_GUDANG else ref)   # PP-07, PP-27 — aturan bertanda memakai ref yang sama
    if stale_days and _is_stale(doc, stale_days):
        return 0   # dokumen lama saat sapuan pertama: ditandai diam-diam, tidak membanjiri lonceng
    owner = await _owner_user_id(doc) if rule.get("owner") else ""
    total = total_dokumen(doc)
    tahap = tanda[2] if tanda else f"tahap: {stage_text(status)}"
    body = " · ".join(x for x in [_party(doc), rupiah(float(total)) if total else "", tahap] if x)
    # G3-A — giliran yang dikerjakan di gudang dikirim ke petugas gudangnya (PT mana pun), per gudang tempat barangnya;
    # `ref` per orang mencegah kabar ganda. Nominalnya disamarkan per penerima, sama dengan layar.
    from services.lingkup_gudang import gudang_dokumen
    from services.notification_audience import pekerjaan_gudang
    gudang = pekerjaan_gudang(rule.get("permission"))
    penerima, made = await turn_roles(rule), 0
    for wid in (await gudang_dokumen(coll, doc) if gudang else []) or [""]:
        made += len(await create_addressed(
            roles=penerima, also_users=(owner,) if owner else (), kerja_gudang=gudang, warehouse_id=wid,
            nominal=("harga_beli",) if coll.startswith("purchase_") else ("harga_jual",),
            notif_type="turn", ref=ref,
            title=f"Giliran Anda — {rule['title']}: {_number(doc)}",
            body=body, severity=rule.get("severity", "info"), link=rule.get("link", ""),
            entity_id=doc.get("entity_id"), dedupe_scope="terbuka",
            action_type="turn", action_id=f"{coll}:{doc['id']}"))
    return made


async def check_doc(coll: str, doc_id: str) -> int:
    coll = ALIASES.get(coll, coll)
    if coll not in TURN_MAP:
        return 0
    doc = await db[coll].find_one({"id": doc_id}, {"_id": 0})
    return await notify_turn(coll, doc) if doc else 0


def after_audit(entity_type: str, entity_id: str) -> None:
    """Dipanggil dari audit(): fire-and-forget, tidak pernah menggagalkan aksi bisnis."""
    coll = ALIASES.get(entity_type, entity_type)
    if coll not in TURN_MAP or not entity_id:
        return
    try:
        loop = asyncio.get_running_loop()
        loop.create_task(_safe_check(coll, entity_id))
    except RuntimeError as exc:
        logger.warning("[after_audit] efek samping gagal diabaikan: %s", exc)  # KN-C10


async def _safe_check(coll: str, doc_id: str) -> None:
    try:
        await asyncio.sleep(0.3)   # beri waktu tulisan status yang menyusul audit
        await check_doc(coll, doc_id)
    except Exception as exc:  # noqa: BLE001
        log.warning("[turn] cek %s/%s gagal: %s", coll, doc_id, exc)


async def scan(limit_per_coll: int = 500) -> Dict[str, Any]:
    from services import reminder_policy as policy   # KP-T7 — per PT dokumen
    diam = policy.per_pt("notif.turn_stale_days")
    created, scanned = 0, 0
    for coll, rules in TURN_MAP.items():
        cur = db[coll].find({"status": {"$in": list(rules)}}, {"_id": 0}).sort("updated_at", -1).limit(limit_per_coll)
        async for doc in cur:
            scanned += 1
            created += await notify_turn(coll, doc, stale_days=int(await diam(doc.get("entity_id"))))
    return {"scanned": scanned, "created": created}


async def job_turn_scan() -> Dict[str, Any]:
    from services import doc_events
    res = await scan()
    ditutup = await tutup_yang_beres()
    susulan = await doc_events.susulkan()   # kejadian dokumen yang tadi gagal dicatat
    return {**res, "ditutup": ditutup, "kejadian_susulan": susulan,
            "detail": f"{res['created']} pemberitahuan giliran baru dari {res['scanned']} dokumen, {ditutup} ditutup"}


def turn_map_public() -> List[Dict[str, Any]]:
    lama = [{"collection": c, "status": s, "roles": list(r.get("roles") or ()),
             "permission": list(r.get("permission") or ()), "owner": bool(r.get("owner")), "title": r["title"]}
            for c, m in TURN_MAP.items() for s, r in m.items()]
    lama.append({"collection": "purchase_returns", "status": "pending_approval", "roles": list(ISI_HARGA["roles"]),
                 "permission": list(ISI_HARGA["permission"]), "owner": False, "title": ISI_HARGA["title"]})   # PP-07
    # RQC-FIX 6b — peta giliran retur qc2 ikut tampil (koleksi asal + penanda `flow`); baris lama tidak berubah
    asal = {v: k for k, v in QC2_MAP_KEY.items()}
    qc2 = [{"collection": asal.get(c, c), "flow": "qc2", "status": s, "roles": list(r.get("roles") or ()),
            "permission": list(r.get("permission") or ()), "owner": bool(r.get("owner")), "title": r["title"]}
           for c, m in TURN_MAP_QC2.items() for s, r in m.items()]
    return lama + qc2
