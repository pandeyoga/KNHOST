"""U-2 (2026-09) — Meja Saya: satu layar tiap pagi berisi apa yang menunggu tindakan pemegangnya.

Pola sama dengan Meja Admin Sales/Finance/MD/Gudang (`_queue`/`_row`), ditambah antrean
"Giliran saya" dari notifikasi giliran (turn) yang belum selesai. G2-B — terbaca tidak sama dengan selesai: pekerjaan
tetap tampil sampai dokumennya pindah tahap; yang hanya kabar (pesanan dibatalkan, retur selesai) hilang saat dibaca.

G3-A (06-D1, langkah 3e) — meja DIRAKIT dari antrean berizin. Antrean dikelompokkan per **sumber** (`SUMBER_ANTREAN`:
eskalasi, persetujuan, pesanan saya, gudang, desain, kiriman, kas, makloon); **tata letak** = urutan sumber yang digambar.
Kategori kerja peran (Peran & Hak Akses › Sifat peran) dan peran Admin terkunci hanya memilih TATA LETAK BAWAAN
(`TATA_LETAK`, = meja sebelum G3-A; isinya tetap disaring izin lihat `desk_queue_access.ME`). Peran tanpa kategori — mis.
peran kustom tanpa acuan nama — memakai tata letak `rakit`: setiap sumber yang memuat antrean ber-izin KERJA dipegang
(`desk_queue_access.KERJA_ME`), antrean disaring izin kerja itu. Tidak satu pun izin kerja = 404 (kalimat lama).
"""
from datetime import date
from typing import Any, Dict, List, Optional

from db import db
from services.kunci_kerja import pekerjaan_gudang
from services.desk_queue_access import ME as QUEUE_PERMISSIONS  # noqa: F401 — G2-C2: tabel bersama (kunci "me")
from services.work_desk_service import _queue, _row, _age_days, _so_extra

#: G3-A — jenis meja: enam tata letak bawaan + `rakit` (dirakit dari izin kerja, peran tanpa kategori).
RAKIT = "rakit"
ROLES = ("admin", "manager", "sales", "warehouse", "designer", "driver", RAKIT)
#: PR-T4 — jenis meja dari KATEGORI KERJA peran (`role_registry.category_of`), bukan peran dasarnya. G3-A: kategori hanya
#: memilih TATA LETAK bawaan (`TATA_LETAK`), bukan wewenang.
DESK_BY_CATEGORY = {"pengawas": "manager", "sales": "sales", "gudang": "warehouse", "desainer": "designer",
                    "sopir": "driver"}
#: G3-A — antrean tiap sumber (urut gambar). Semua id ada di `desk_queue_access.ME` (izin lihat) dan `KERJA_ME` (izin kerja).
SUMBER_ANTREAN: Dict[str, tuple] = {
    # G4-E (N5-1) — lajur Tugas di atas antrean: ada di setiap tata letak & meja rakitan (disaring `task.view`), tetapi bukan
    # izin KERJA (`KERJA_ME` tidak memuatnya) sehingga tidak membuat Meja Saya sendiri.
    "tugas": ("tugas_saya",),
    "eskalasi": ("eskalasi_keputusan",),
    "persetujuan": ("so_acc", "po_acc", "retur_acc", "retur_harga", "harga_khusus"),
    "pesanan_saya": ("so_menunggu", "so_konfirmasi", "so_ditolak", "sampel_saya", "retur_belum_kembali"),
    "gudang": ("tugas_wms", "po_terima", "sampel_potong", "retur_terima_qc"),
    "desain": ("desain_saya", "desain_bebas"),
    "kiriman": ("kiriman",),
    # G3-A (keputusan pemilik M43 a) — antrean kasir di Meja Saya pemegang izin kas (tidak ada di tata letak bawaan).
    "kas": ("opname_kas_jatuh_tempo",),
    # G3-A (N10-04) — antrean makloon Meja MD untuk pengelola makloon tanpa kategori (tidak ada di tata letak bawaan).
    "makloon": ("makloon_tanpa_po", "makloon_jalan", "makloon_tenggat"),
}
#: Urutan sumber pada tata letak `rakit` (sama dengan urutan tata letak bawaan yang memuatnya).
URUTAN_SUMBER = tuple(s for s in SUMBER_ANTREAN if s != "tugas")   # sumber berizin KERJA saja (rakit)
#: G3-A — tata letak bawaan (urutan sumber sesudah "Giliran saya") = meja sebelum G3-A, per jenis meja.
TATA_LETAK: Dict[str, tuple] = {
    "manager": ("tugas", "eskalasi", "persetujuan"),
    "sales": ("tugas", "pesanan_saya"),
    "warehouse": ("tugas", "eskalasi", "gudang"),
    "designer": ("tugas", "desain"),
    "driver": ("tugas", "kiriman"),
    # Peran Admin terkunci (jangkar X2): meja manajer + antrean gudang (perilaku sebelum PR-T4).
    "admin": ("tugas", "eskalasi", "persetujuan", "gudang"),
}
#: PR-T4 — izin lihat dokumen yang ditampilkan tiap antrean (salah satu cukup) = `QUEUE_PERMISSIONS` (diimpor di atas).
#: G2-C2 — tabelnya kini SATU untuk tiga meja (`services/desk_queue_access.py`); nama lama menunjuk ke baris Meja Saya.
# Keputusan pemilik K-03 (26 Okt) — kolom nilai SO/PO di Meja Saya = grand total → diberi label tegas (sama dengan
# Pusat Dokumen, Persetujuan Pembelian & PDF: "Total" = termasuk PPN, DPP = rincian).
TOTAL_LABEL = "Total (termasuk PPN)"
# R9 (MEJA-8), G8-B — satu nama di layar: "Kotak Kerja" untuk semua jenis meja. Jenis meja disebut di pengaturan peran
# ("Kotak Kerja · Manajer"), bukan di judul layar.
LABEL = {k: "Kotak Kerja" for k in ROLES}


def _scope_q(scope: Dict[str, Any], ids: List[str]) -> Dict[str, Any]:
    """`scope` = filter entitas hasil resolve_list_scope (sudah berupa query Mongo)."""
    return dict(scope or {})


async def _turn_queue(actor: Dict[str, Any], scope: Optional[Dict[str, Any]] = None, *, skip_sample_orders: bool = False) -> Dict[str, Any]:
    from services import kunci_kerja, retur_tanpa_harga
    from services.lingkup_gudang import di_gudang_lain
    from services.turn_notification_service import pola_kerja, stage_text, sudah_beres, urai_ref
    # Kabar yang sudah dibaca selesai, pekerjaan yang sudah dibaca belum. Dibaca semuanya: pekerjaan yang lebih lama tidak
    # tersembunyi di belakang kabar yang lebih baru (PP-05); yang dikirim ke layar dibatasi `_queue`.
    notes = await db.notifications.find(
        {"recipient_user": actor["id"], "type": "turn", "resolved_at": {"$exists": False},
         "$or": [{"read": {"$ne": True}}, {"ref": {"$regex": pola_kerja()}}]}, {"_id": 0}
    ).sort("created_at", -1).to_list(None)
    tahap = {id(n): urai_ref(n.get("ref")) for n in notes}   # (koleksi, id, status) saat giliran dibuat
    # Masukan 16 Nov — baris giliran yang dokumennya SUDAH pindah tahap tidak ditampilkan (dulu tampil 40 hari berlencana
    # "Info"); lencana = tahap dokumen saat giliran dibuat, bukan tingkat notifikasi.
    want: Dict[str, set] = {}
    per_tahap: Dict[tuple, set] = {}
    for coll_name, doc_id, st in filter(None, (tahap[id(n)] for n in notes)):
        want.setdefault(coll_name, set()).add(doc_id)
        per_tahap.setdefault((coll_name, st), set()).add(doc_id)
    now_status: Dict[str, Dict[str, str]] = {}
    alur: Dict[str, str] = {}   # retur qc2 memakai tahap yang sama untuk pekerjaan lain (`kunci_kerja`)
    sample_ids: set = set()   # id pesanan sample (SOS) — bukan giliran meja manajer (§5.6)
    for coll_name, ids in want.items():
        try:
            proj = {"_id": 0, "id": 1, "status": 1, "flow": 1}
            if coll_name == "sales_orders":
                proj["order_type"] = 1
            if coll_name == "purchase_returns":
                proj.update(dict.fromkeys(retur_tanpa_harga.DIBACA, 1))
            now_status[coll_name] = {}
            async for d in db[coll_name].find({"id": {"$in": list(ids)}}, proj):
                now_status[coll_name][d["id"]] = str(d.get("status") or "")
                alur[d["id"]] = kunci_kerja.ISI_HARGA if coll_name == "purchase_returns" and retur_tanpa_harga.belum(d) else str(d.get("flow") or "")
                if coll_name == "sales_orders" and d.get("order_type") == "sample":
                    sample_ids.add(d["id"])
        except Exception:  # noqa: BLE001 — koleksi tak dikenal: biarkan baris tampil apa adanya
            now_status.pop(coll_name, None)
    # G3-A — kabar yang dikirim menurut PT, atau sebelum petugasnya pindah gudang: pekerjaan gudang lain bukan gilirannya
    luar = {(c, i) for c, ids in want.items() if now_status.get(c) for i in await di_gudang_lain(scope, c, ids)}
    # pekerjaan yang selesai tanpa dokumennya pindah status (mis. faktur sudah terbit, pesanan tetap "Dikirim")
    terbaca = {tahap[id(n)][1] for n in notes if n.get("read") and tahap[id(n)]}
    beres = {k: await sudah_beres(*k, list(ids), terbaca & ids) for k, ids in per_tahap.items()}
    rows, seen = [], set()
    for n in notes:
        key = n.get("action_id") or n.get("id")
        if key in seen:   # L10 LN-102-T02 — satu dokumen = satu baris walau notifikasinya berulang
            continue
        kunci = tahap[id(n)]
        st = kunci[2] if kunci else ""
        if kunci and kunci[:2] in luar:
            continue
        if kunci and kunci[0] in now_status and (now_status[kunci[0]].get(kunci[1], st) != st or kunci[1] in beres[(kunci[0], st)]):
            continue
        coll, doc_id = (str(n.get("action_id") or ":").split(":", 1) + [""])[:2]
        if skip_sample_orders and coll == "sales_orders" and doc_id in sample_ids:
            continue
        seen.add(key)
        rows.append(_row(ref_type=coll.rstrip("s") if coll.endswith("s") else coll, ref_id=doc_id,
                         number=str(n.get("title", "")).split(":")[-1].strip(), title=n.get("title", ""),
                         subtitle=n.get("body", ""), age_days=_age_days(n.get("created_at")), at=n.get("created_at"),
                         badge=stage_text(st) if st else n.get("severity", "info"), action="Buka", action_kind="open",
                         extra={"link": n.get("link", ""), "notification_id": n.get("id"), "status": st, "alur": alur.get(doc_id, "")},
                         entity_id=n.get("entity_id", "")))
    return _queue("giliran_saya", "Giliran saya", "Dokumen yang berpindah tahap dan kini menunggu tindakan Anda.",
                  rows, action_label="Buka", owner="me", value_kind="count", value_label="Item")


def _so_rows(docs: List[Dict[str, Any]], action: str) -> List[Dict[str, Any]]:
    return [_row(ref_type="sales_order", ref_id=o["id"], number=o.get("number", ""), title=o.get("customer_name", "—"),
                 subtitle=f"{o.get('status')} · {o.get('sales_name') or o.get('created_by') or '—'}",
                 value=o.get("grand_total") or o.get("total_amount") or 0, age_days=_age_days(o.get("updated_at") or o.get("created_at")), at=o.get("updated_at") or o.get("created_at"),
                 badge=o.get("status", ""), action=action, entity_id=o.get("entity_id", ""), extra=_so_extra(o)) for o in docs]


async def _find(coll: str, q: Dict[str, Any], arah: int = 1) -> List[Dict[str, Any]]:
    """Semua dokumen antrean, yang paling lama menunggu di atas (PP-05, PG-694). Yang dikirim ke layar dibatasi `_queue`, yang juga
    menghitung jumlah sebenarnya; dulu di sini dipotong 100 yang terakhir berubah, jadi yang tertua tidak pernah terlihat."""
    return await db[coll].find(q, {"_id": 0}).sort("updated_at", arah).to_list(None)


async def _so_langkah_aktor(order: Dict[str, Any], actor: Optional[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    """Meja gelombang 3 · Tugas 4 — entri `pending_approvals` yang MENUNGGU dan BISA DIPUTUSKAN pelaku ini (None bila
    tidak ada). Aturannya tidak ditulis ulang di sini: sama dengan pintu keputusan Pusat Persetujuan
    `POST /sales-orders/{id}/approvals/{aid}/decide` (`routers/so_approvals.py` `decide_approval`) — jenis entri
    `so_entry_kind` + Aturan Persetujuan `approval_policy_service.can_decide` (termasuk izin `order.approve`)."""
    if not actor:
        return None
    from routers.so_approvals import so_entry_kind
    from services import approval_policy_service as aps
    for entry in order.get("pending_approvals") or []:
        if entry.get("status") != "pending" or not entry.get("id"):
            continue
        kind, amount = await so_entry_kind(order, entry)
        if not (await aps.can_decide(kind, order.get("entity_id"), amount, actor, action="approve"))["allowed"]:
            continue
        if entry.get("type") == "special_price" and await _harga_khusus_ditolak(order, entry, actor):
            continue   # G2-fix (izin Important 2) — pengaju harga khusus tidak memutus sendiri (pintu yang sama)
        return entry
    return None


async def _harga_khusus_ditolak(order: Dict[str, Any], entry: Dict[str, Any], actor: Dict[str, Any]) -> bool:
    """Kontrol dua orang `harga_khusus` untuk entri harga khusus SO — pengaju & dokumen sama dengan pintu keputusannya
    (`routers/so_approvals.decide_approval`)."""
    pra = await db.price_approvals.find_one({"id": entry.get("ref_id")}, {"_id": 0}) if entry.get("ref_id") else None
    pra = pra or {}
    doc = {**pra, "entity_id": order.get("entity_id", "")}
    pengaju = [entry.get("requested_by_id") or pra.get("requested_by_id") or "", pra.get("requested_by") or ""]
    return await _dua_orang_menolak((("harga_khusus", doc, 0.0, pengaju),), actor, order.get("entity_id") or "")


async def _dua_orang_menolak(cek, actor: Dict[str, Any], entity_id: str) -> bool:
    """G2-fix (tinjauan akhir izin Important 2) — True bila salah satu kontrol dua orang `(aksi, dokumen, nominal, pengaju)`
    menolak pelaku (`dual_control.periksa`, penilaian tanpa efek: hanya dokumen yang diajukan pelaku sendiri yang membaca
    pengaturan & pemegang izin)."""
    from services import dual_control as dc
    for aksi, doc, nominal, pengaju in cek:
        if not dc.pelaku_sama(doc, actor, pengaju):
            continue
        if (await dc.periksa(aksi, doc, actor, entity_id, nominal=nominal, pengaju=pengaju))["ditolak"]:
            return True
    return False


async def _kontrol_dua_orang(kind: str, doc: Dict[str, Any], actor: Dict[str, Any]) -> bool:
    """Kontrol dua orang yang SAMA dengan pintu keputusan tiap jenis baris (aksi, nominal, pengaju):
    PO `setujui_po` + `po_tingkat_berikut` (`routers/purchase_orders.approve_purchase_order`), retur jual
    `retur_penjualan` (`routers/sales_returns.approve_return`), retur beli `retur_pembelian`
    (`routers/purchase_returns.approve_purchase_return`), harga khusus `harga_khusus`
    (`routers/price_approvals.approve_price_approval`). → True bila ditolak."""
    eid = doc.get("entity_id") or ""
    if kind == "purchase_order":
        from routers.purchase_orders import _po_nominal
        d = {**doc, "number": doc.get("po_number")}
        disetujui = [lv.get("approved_by_id") for lv in doc.get("approval_chain") or [] if lv.get("status") == "approved"]
        cek = (("setujui_po", d, _po_nominal(doc), [doc.get("created_by_id")]),
               ("po_tingkat_berikut", d, 0.0, disetujui))
    elif kind == "sales_return":
        from services.return_service import nilai_retur
        cek = (("retur_penjualan", doc, await nilai_retur(doc), [doc.get("created_by_id"), doc.get("created_by")]),)
    elif kind == "purchase_return":
        from services.retur_tanpa_harga import pengaju as pengaju_retur_beli
        cek = (("retur_pembelian", doc, float(doc.get("grand_total") or doc.get("total_amount") or 0),
                pengaju_retur_beli(doc)),)
    elif kind == "price":
        from routers.price_approvals import _pengaju_harga
        cek = (("harga_khusus", doc, 0.0, _pengaju_harga(doc)),)
    else:
        return False
    return await _dua_orang_menolak(cek, actor, eid)


async def _so_acc_rows(docs: List[Dict[str, Any]], actor: Optional[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Baris `so_acc`; `approval_id` hanya ditulis bila ada langkah milik pelaku (layar: tanpa id = navigasi lama).

    Perbaikan akhir G3 — I1: `approval_type` = tipe entri langkah yang SAMA (`nilai`/`kredit`/`special_price`), agar
    dialog meja menyebut jenis langkahnya seperti Pusat Persetujuan ("SO · Kredit"). M5: kebijakan dibaca sekali per
    (jenis, PT) untuk seluruh baris (`approval_policy_service.singgah_kebijakan`), bukan per SO × langkah."""
    from services import approval_policy_service as aps
    rows = _so_rows(docs, "Putuskan")
    with aps.singgah_kebijakan():
        for row, order in zip(rows, docs):
            entry = await _so_langkah_aktor(order, actor)
            if entry:
                row["approval_id"] = entry["id"]
                row["approval_type"] = str(entry.get("type") or "")
            row["can_decide"] = bool(entry)   # G2-C2 (12-IZ-04) — sama dengan antrean persetujuan lain
    return rows


async def _boleh_putus(kind: str, doc: Dict[str, Any], actor: Optional[Dict[str, Any]], amount: float = 0.0) -> bool:
    """G2-C2 (12-IZ-04) — pelaku boleh memutus dokumen persetujuan ini? Pemeriksa yang SAMA dengan pintu keputusannya:
    retur jual/beli & harga khusus = izin `*.approve` (router) + `guard_door` Aturan Persetujuan
    (`approval_policy_service.can_decide`, izin ikut diperiksa); PO = jenjang berjalan (`routers.purchase_orders.
    _po_policy_level`, sama dengan `_assert_po_policy`).

    G2-fix (tinjauan akhir izin Important 2, C1 × C2) — juga kontrol dua orang pintu itu (`_kontrol_dua_orang`): dokumen
    yang diajukan pelaku sendiri saat aturan dua orang berlaku → `False` (dulu tombol Putuskan tampil, server 403)."""
    if not actor:
        return False
    from services import approval_policy_service as aps
    jenis, level, snap = kind, 1, None
    if kind == "purchase_order":
        from routers.purchase_orders import _po_policy_level
        jenis, level, snap = await _po_policy_level(doc)
        amount = float(doc.get("total_amount") or 0)
    res = await aps.can_decide(jenis, doc.get("entity_id"), amount, actor, level, action="approve", snapshot_roles=snap)
    return bool(res.get("allowed")) and not await _kontrol_dua_orang(kind, doc, actor)


async def _harga_khusus_di_so(so: List[Dict[str, Any]], actor: Dict[str, Any]) -> Dict[str, bool]:
    """G4-B T3 (D6) — id permintaan harga khusus yang menjadi LANGKAH menunggu SO di "SO menunggu ACC" → apakah pelaku
    bisa memutus langkah itu dari baris SO (aturan yang SAMA dengan `_so_langkah_aktor`: jenis entri + Aturan Persetujuan
    + kontrol dua orang `harga_khusus`)."""
    from routers.so_approvals import so_entry_kind
    from services import approval_policy_service as aps
    out: Dict[str, bool] = {}
    for order in so:
        for entry in order.get("pending_approvals") or []:
            if entry.get("type") != "special_price" or entry.get("status") != "pending" or not entry.get("ref_id"):
                continue
            kind, amount = await so_entry_kind(order, entry)
            boleh = (await aps.can_decide(kind, order.get("entity_id"), amount, actor, action="approve"))["allowed"]
            out[entry["ref_id"]] = bool(boleh) and not await _harga_khusus_ditolak(order, entry, actor)
    return out


async def manager_queues(scope, ids, actor: Optional[Dict[str, Any]] = None, *,
                         satukan_harga_khusus: bool = False) -> List[Dict[str, Any]]:
    """`actor` (pelaku) — bila ada, baris `so_acc` membawa `approval_id` langkah yang bisa ia putuskan.

    G4-B T3 (keputusan pemilik D6: "tampil di satu tempat") — `satukan_harga_khusus` (pemanggil: `role_desk`, bila "SO
    menunggu ACC" TAMPIL bagi pelaku): permintaan harga khusus yang menjadi langkah SO di antrean itu tidak digandakan di
    "Harga khusus" — kecuali pelaku hanya bisa memutusnya lewat pintu harga khusus (bukan langkah SO), supaya
    keputusannya tidak kehilangan tempat. Tanpa tanda (pemanggil lama) = dua antrean apa adanya."""
    sq = _scope_q(scope, ids)
    so = await _find("sales_orders", {**sq, "status": "waiting_approval", "order_type": {"$ne": "sample"}})
    po = await _find("purchase_orders", {**sq, "status": "waiting_approval"})
    sr = await _find("sales_returns", {**sq, "status": "pending_approval"})
    from services import retur_tanpa_harga
    pr = await _find("purchase_returns", {"$and": [{**sq, "status": "pending_approval"}, {"$nor": [retur_tanpa_harga.KUERI]}]})   # PP-07 — yang belum berharga: `retur_harga`
    pa = await _find("price_approvals", {**sq, "status": "pending"})
    from services.work_desk_service import return_claim_values
    sr_value = await return_claim_values(sr)   # F-17 — nilai klaim retur (dulu `total_amount` kosong → Rp0)
    from core_utils import rupiah
    so_no = {o["id"]: o.get("number", "") for o in await db.sales_orders.find(
        {"id": {"$in": [p["so_id"] for p in pa if p.get("so_id")]}}, {"_id": 0, "id": 1, "number": 1}).to_list(None)}
    # G2-C2 (12-IZ-04) — "boleh putus" per baris dari pemeriksa pintu keputusannya (kebijakan dibaca sekali per jenis & PT).
    from services import approval_policy_service as _aps
    putus: Dict[tuple, bool] = {}
    if actor:
        with _aps.singgah_kebijakan():
            for kind, docs in (("purchase_order", po), ("sales_return", sr), ("purchase_return", pr), ("price", pa)):
                for d in docs:
                    putus[(kind, d["id"])] = await _boleh_putus(kind, d, actor)
            if satukan_harga_khusus:   # G4-B T3 (D6) — satu tempat: baris SO menunggu ACC
                di_so = await _harga_khusus_di_so(so, actor)
                pa = [d for d in pa if d["id"] not in di_so
                      or (putus.get(("price", d["id"])) and not di_so[d["id"]])]
    queues = [
        _queue("so_acc", "Pesanan penjualan menunggu ACC", "Setujui atau tolak — sales & pelanggan menunggu.", await _so_acc_rows(so, actor), action_label="Putuskan", owner="manager",
               value_label=TOTAL_LABEL),
        _queue("po_acc", "Pesanan pembelian menunggu ACC", "PO di atas ambang persetujuan.",
               [_row(ref_type="purchase_order", ref_id=o["id"], number=o.get("po_number") or o.get("number", ""), title=o.get("supplier_name", "—"),
                     value=o.get("grand_total") or o.get("total_amount") or 0, age_days=_age_days(o.get("created_at")), at=o.get("created_at"), badge=o.get("status", ""), action="Putuskan", entity_id=o.get("entity_id", "")) for o in po],
               action_label="Putuskan", owner="manager", value_label=TOTAL_LABEL),
        _queue("retur_acc", "Retur menunggu ACC", "Retur penjualan & pembelian yang perlu keputusan.",
               [_row(ref_type="sales_return", ref_id=o["id"], number=o.get("number", ""), title=o.get("customer_name", "—"), value=sr_value.get(o["id"], 0.0),
                     age_days=_age_days(o.get("created_at")), at=o.get("created_at"), badge="retur penjualan", action="Putuskan", entity_id=o.get("entity_id", "")) for o in sr]
               + [_row(ref_type="purchase_return", ref_id=o["id"], number=o.get("number", ""), title=o.get("supplier_name", "—"), value=o.get("total_amount") or 0,
                       age_days=_age_days(o.get("created_at")), at=o.get("created_at"), badge="retur pembelian", action="Putuskan", entity_id=o.get("entity_id", "")) for o in pr],
               # 12-CC-02 — retur jual (klaim pelanggan) + retur beli (klaim ke pemasok) berlawanan arah: tanpa total.
               action_label="Putuskan", owner="manager", total=False),
        *await retur_tanpa_harga.antrean(sq, actor),
        _queue("harga_khusus", "Permintaan harga khusus", "Harga di bawah pricelist yang diajukan sales.",
               # Cek UI UAT v3 (S4) — dulu nomor = id mentah (pra_…) tanpa produk/SO/harga normal: manajer tak tahu apa yang diputus.
               [_row(ref_type="price_approval", ref_id=o["id"],
                     number=so_no.get(o.get("so_id") or "") or o.get("number") or "Harga langganan",
                     title=f"{o.get('customer_name', '—')} · {o.get('product_name') or o.get('sku') or ''}",
                     subtitle=(f"{rupiah(o.get('normal_price') or 0)} → {rupiah(o.get('requested_price') or 0)}/{o.get('unit') or 'unit'}"
                               + (f" (−{(o.get('guard') or {}).get('gap_pct'):g}%)" if (o.get('guard') or {}).get('gap_pct') else "")
                               + f" · {o.get('requested_by_name') or '—'}" + (f" · “{o['reason']}”" if o.get("reason") else "")),
                     value=o.get("requested_price") or 0, age_days=_age_days(o.get("created_at")), at=o.get("created_at"),
                     badge="per pesanan" if o.get("so_id") else "langganan", action="Putuskan", entity_id=o.get("entity_id", "")) for o in pa],
               # 12-CC-02 — nilai baris = HARGA SATUAN (per yard/kg/…) lintas produk: menjumlahkannya tak bermakna → tanpa total.
               action_label="Putuskan", owner="manager", value_label="Harga diminta (per satuan)", total=False),
    ]
    jenis_baris = {"purchase_order": "purchase_order", "sales_return": "sales_return",
                   "purchase_return": "purchase_return", "price_approval": "price"}
    for q in queues[1:]:
        for row in q["rows"] if q["id"] != "retur_harga" else ():
            row["can_decide"] = putus.get((jenis_baris.get(row["ref_type"], ""), row["ref_id"]), False)
    return queues


async def sales_queues(actor, scope, ids) -> List[Dict[str, Any]]:
    sq = _scope_q(scope, ids)
    # N2-a / 12-IZ-08 — SATU definisi "pesanan saya" = daftar pesanan (`sales_ownership.owner_clause`): pembuat, `sales_id`,
    # atau anggota `sales_team` (co-sales ikut), dicocokkan lewat ID akun — tidak lagi lewat email/nama tampilan.
    # Keputusan M2: yang dibaca adalah jejak pada PESANAN (keadaan saat dibuat), bukan PIC pelanggan sekarang.
    from services import sales_ownership
    mine = sales_ownership.owner_clause(actor)

    def _mine(q: Dict[str, Any]) -> Dict[str, Any]:
        return sales_ownership.merge({**sq, **q}, mine)   # `$and` — aman terhadap `$or` lain di `sq`

    waiting = await _find("sales_orders", _mine({"order_type": {"$ne": "sample"}, "status": {"$in": ["waiting_approval", "waiting_stock"]}}))
    approved = await _find("sales_orders", _mine({"order_type": {"$ne": "sample"}, "status": "approved"}))
    # G2-D (4a, audit 12-CC-05) — jendela "Ditolak / dibatalkan" = `sales.meja_ditolak_hari` (bawaan 7; satu angka grup).
    from services.nilai_pengaturan import nilai
    hari_tolak = int(await nilai("sales.meja_ditolak_hari", ""))
    rejected = await _find("sales_orders", _mine({"order_type": {"$ne": "sample"}, "status": {"$in": ["rejected", "cancelled"]}, "updated_at": {"$gte": _days_ago(hari_tolak)}}), -1)   # kabar: yang terbaru di atas
    samples = await _find("sales_orders", _mine({"order_type": "sample", "status": {"$nin": ["done", "cancelled", "expired", "rejected"]}}))
    from services import return_qc2_desk as _rqd
    retur_saya = await sales_ownership.return_clause(actor, mine=True, antara={"$and": [sq, _rqd.SARING_BELUM_KEMBALI]})
    return [
        _queue("so_menunggu", "Pesanan saya menunggu", "Menunggu ACC manajer atau stok — pantau, jangan janji tanggal kirim dulu.", _so_rows(waiting, "Lihat"), action_label="Lihat", owner="sales", value_label=TOTAL_LABEL),
        _queue("so_konfirmasi", "Disetujui — konfirmasi ke pelanggan", "Kabari pelanggan; admin sales akan memproses.", _so_rows(approved, "Lihat"), action_label="Lihat", owner="sales", value_label=TOTAL_LABEL),
        _queue("so_ditolak", f"Ditolak / dibatalkan ({hari_tolak} hari)", "Hubungi pelanggan & ajukan ulang bila perlu.", _so_rows(rejected, "Lihat"), action_label="Lihat", owner="sales", value_label=TOTAL_LABEL),
        _queue("sampel_saya", "Pesanan sample saya", "Pesanan berisi baris sample yang sedang dipotong / disiapkan gudang.",
               _so_rows(samples, "Lihat"), action_label="Lihat", owner="sales", value_kind="count", value_label="Item"),
        # G6-C — barang retur pelanggan sendiri yang belum tiba di gudang (uangnya bisa sudah keluar).
        _queue("retur_belum_kembali", "Barang retur belum kembali", _rqd.HINT_BELUM_KEMBALI,
               await _rqd.not_back_rows({"$and": [sq, retur_saya]}),
               action_label="Buka", owner="sales", value_kind="count", value_label="Retur"),
    ]


def _task_qty(t: Dict[str, Any]) -> str:
    """Temuan 2026-10-19D — tugas terima menyimpan qty di expected_qty; jangan tampilkan '0.0 yard'."""
    q = float(t.get("quantity") or t.get("expected_qty") or t.get("total_qty") or 0)
    return f"{q:g} {t.get('unit', '')}".strip() if q > 0 else ""


async def warehouse_queues(scope, ids) -> List[Dict[str, Any]]:
    from services.lingkup_gudang import saring_antrean   # G3-A — pekerjaan semua PT di gudangnya
    sq, sq_po = await saring_antrean(scope, "wms_tasks"), await saring_antrean(scope, "purchase_orders")
    # KN-D07 — status yang NYATA ditulis mesin tugas gudang (created/scheduled/picking/packing/
    # staging/escalated/qc_check/put_away/receiving/partially_shipped); 'pending' tidak pernah ada.
    # M30 — `escalated` keluar dari antrean kerja (petugas tidak bisa memutusnya) → kartu "Perlu keputusan".
    # G8-B — dibaca utuh, tertua dulu: Kotak Kerja menggabung dulu baru memotong, jadi yang paling lama menunggu tidak hilang.
    tasks = [t async for t in db.wms_tasks.find({**sq, "status": {"$in": ["created", "scheduled", "picking", "packing", "staging",
                                                                          "qc_check", "put_away", "receiving", "partially_shipped"]},
                                                 "task_subtype": {"$ne": "sample_cut"}}, {"_id": 0}).sort("created_at", 1)]
    po = await _find("purchase_orders", {**sq_po, "status": {"$in": ["pending", "receiving"]}})
    samples = await _find("wms_tasks", {**sq, "task_subtype": "sample_cut", "status": {"$in": ["created", "picking"]}, "picked_qty": {"$in": [0, 0.0, None]}})
    # F-10 — SO bertermin CBD/DP yang belum dibayar: baris diberi lencana "tertahan bayar" atau "ditahan kredit" (C5), tanpa angka uang.
    from services.syarat_kirim import catatan_meja   # C5 — juga pelanggan yang menunggak
    tahan = await catatan_meja(t.get("order_id") for t in tasks if t.get("flow_type") == "outbound")
    tugas = [_row(ref_type="wms_task", ref_id=t["id"], number=t.get("number") or t.get("order_number") or t.get("po_number") or t.get("ref_number") or t["id"],
                      title=t.get("customer_name") or t.get("product_name") or t.get("type", "tugas"),
                      # Cek UI UAT v3 (S10) — SO multi-gudang: baris menyebut gudangnya (Woven/Knitting/…).
                      subtitle=" · ".join(x for x in (t.get("flow_type") or t.get("type", ""), _task_qty(t),
                                                      t.get("warehouse_name") or "",
                                                      (tahan.get(t.get("order_id")) or {}).get("catatan", "")) if x),
                      age_days=_age_days(t.get("created_at")), at=t.get("created_at"),
                      badge=(tahan.get(t.get("order_id")) or {}).get("lencana") or t.get("status", ""),
                      action="Kerjakan",
                      extra={"flow_type": t.get("flow_type") or "", "po_id": t.get("po_id") or "", "status": t.get("status", ""),
                             "order_id": t.get("order_id") or "", "warehouse_id": t.get("warehouse_id") or "",
                             "pekerjaan": pekerjaan_gudang(t) if t.get("order_id") else "",
                             "payment_blocked": t.get("order_id") in tahan}, entity_id=t.get("entity_id", "")) for t in tasks]
    return [
        {**_queue("tugas_wms", "Tugas gudang (terima, picking & kirim)", "Kerjakan urut umur tugas.", tugas,
                  action_label="Kerjakan", owner="warehouse", value_kind="count", value_label="Tugas"), "rows": tugas, "shown": len(tugas)},
        _queue("po_terima", "PO menunggu penerimaan", "Barang pemasok yang akan/sedang diterima.",
               [_row(ref_type="purchase_order", ref_id=o["id"], number=o.get("po_number") or o.get("number", ""), title=o.get("supplier_name", "—"),
                     value=o.get("grand_total") or 0, age_days=_age_days(o.get("updated_at")), at=o.get("updated_at"), badge=o.get("status", ""), action="Terima", entity_id=o.get("entity_id", "")) for o in po],
               action_label="Terima", owner="warehouse", value_label=TOTAL_LABEL),
        _queue("sampel_potong", "Sample untuk dipotong", "Permintaan potong sample dari pesanan sales — pindai roll, potong, catat panjang.",
               [_row(ref_type="wms_task", ref_id=t["id"], number=t.get("order_number", ""), title=t.get("customer_name", "—"), subtitle=t.get("product_name", ""),
                     age_days=_age_days(t.get("created_at")), at=t.get("created_at"), badge=t.get("status", ""), action="Potong", entity_id=t.get("entity_id", "")) for t in samples],
               action_label="Potong", owner="warehouse", value_kind="count", value_label="Item"),
        await return_receipt_qc_queue(scope),
    ]


def _return_step(r: Dict[str, Any]) -> tuple:
    """(keterangan langkah, label tombol) untuk satu retur di antrean terima/QC — tanpa nilai uang."""
    from services.return_journey_service import receipt_progress
    if r.get("status") == "inspecting":
        return "Sedang diperiksa QC", "Buka"
    p = receipt_progress(r)
    if p["ready_for_qc"]:
        return "Barang sudah di gudang — menunggu QC", "Buka"
    if p["in_transit"]:
        return f"{p['in_transit']} roll dalam perjalanan ke gudang tujuan — scan tiba", "Scan tiba"
    if p["rolls"] and p["at_warehouse"] < p["rolls"]:
        return f"Menunggu scan terima · {p['at_warehouse']}/{p['rolls']} roll diterima", "Terima"
    return "Menunggu barang sampai (baris tanpa roll)", "Terima"


async def return_receipt_qc_queue(scope, owner: str = "warehouse") -> Dict[str, Any]:
    """Keputusan owner 2026-10-21 — antrean "Retur menunggu terima / QC" di meja Gudang: retur pelanggan
    yang sudah disetujui (`approved`) atau sedang QC (`inspecting`) — himpunan yang SAMA dengan daftar
    retur Gudang/QC (F-11-layar). Tanpa nilai uang; terlama di atas."""
    from services.return_operator_view import LIST_STATES
    # RQC-T10 — retur qc2: `approved` = menunggu Finance, QC di Rancamalang → antrean qc2 Meja Gudang (`return_qc2_desk`)
    from services.lingkup_gudang import saring_antrean
    docs = await _find("sales_returns", {**await saring_antrean(scope, "sales_returns"), "status": {"$in": list(LIST_STATES)}, "flow": {"$ne": "qc2"}})
    rows = []
    for r in docs:
        step, act = _return_step(r)
        rows.append(_row(ref_type="sales_return", ref_id=r["id"], number=r.get("number") or r.get("return_number") or r["id"],
                         title=r.get("customer_name") or "—", subtitle=step, value=0,
                         age_days=_age_days(r.get("approved_at") or r.get("updated_at") or r.get("created_at")), at=r.get("approved_at") or r.get("updated_at") or r.get("created_at"),
                         badge=r.get("status", ""), action=act, entity_id=r.get("entity_id", "")))
    rows.sort(key=lambda x: -x["age_days"])
    return _queue("retur_terima_qc", "Retur menunggu terima / QC",
                  "Retur pelanggan yang sudah disetujui: pindai barang yang diterima (atau tiba di gudang tujuan), lalu QC memeriksa.",
                  rows, action_label="Buka", owner=owner, value_kind="count", value_label="Retur")


async def designer_queues(actor, scope, ids) -> List[Dict[str, Any]]:
    sq = _scope_q(scope, ids)
    # KN-D06 — `approved` = SELESAI & di-ACC (bukan pekerjaan). Backlog nyata desainer:
    # assigned / in_progress / revision; yang belum ditugaskan = submitted tanpa assignee.
    mine = await _find("design_requests", {**sq, "assigned_to": actor["id"], "status": {"$in": ["assigned", "in_progress", "revision"]}})
    unassigned = await _find("design_requests", {**sq, "status": {"$in": ["submitted", "assigned"]}, "$or": [{"assigned_to": ""}, {"assigned_to": None}]})
    rows = lambda docs, act: [_row(ref_type="design_request", ref_id=d["id"], number=d.get("number", ""), title=d.get("customer_name") or d.get("brief", ""),  # noqa: E731
                                   subtitle=d.get("target_type", ""), age_days=_age_days(d.get("requested_at") or d.get("created_at")), at=d.get("requested_at") or d.get("created_at"), badge=d.get("status", ""), action=act, entity_id=d.get("entity_id", "")) for d in docs]
    return [
        _queue("desain_saya", "Desain yang saya kerjakan", "Selesaikan & serahkan ke MD.", rows(mine, "Kerjakan"), action_label="Kerjakan", owner="designer", value_kind="count", value_label="Item"),
        _queue("desain_bebas", "Belum ditugaskan", "Permintaan desain yang disetujui tapi belum ada desainernya.", rows(unassigned, "Ambil"), action_label="Ambil", owner="designer", value_kind="count", value_label="Item"),
    ]


async def driver_queues(actor, scope, ids) -> List[Dict[str, Any]]:
    sq = _scope_q(scope, ids)
    # KN-C08 — `shipments.status` hanya pernah bernilai 'dispatched'; penyerahan barang
    # ditulis ke `logistics_status='delivered'`. Tanpa filter itu setiap Surat Jalan yang
    # pernah terbit tampil sebagai "kiriman hari ini" selamanya.
    ships = await _find("shipments", {**sq, "status": {"$in": ["dispatched", "in_transit", "ready"]},
                                      "logistics_status": {"$nin": ["delivered", "cancelled", "failed"]}})
    # FIX-1 (audit B1b UI-56) — dulu Surat Jalan TANPA sopir ikut dihitung sebagai milik SETIAP sopir ("Kiriman hari ini
    # 66" padahal Pengiriman "0 tujuan aktif"). Milik sopir = SJ ber-sopir dia ATAU SJ di pengiriman yang ditugaskan
    # kepadanya (`logistics_deliveries.driver_user_id`). SJ tanpa sopir = pekerjaan Admin Gudang (penugasan).
    from db import db as _db
    assigned = set(await _db.logistics_deliveries.distinct("shipment_ids", {
        "driver_user_id": actor["id"], "status": {"$nin": ["delivered", "completed", "cancelled", "failed"]}}))
    # 12-IZ-08 — hanya lewat ID (SJ ber-`driver_id` dia, atau SJ di pengiriman yang ditugaskan kepadanya); nama tampilan
    # tidak unik: dua sopir bernama sama dulu saling melihat kiriman.
    mine = [s for s in ships if s.get("id") in assigned or (s.get("driver_id") and s.get("driver_id") == actor["id"])]
    # G1-fix (Z-M1) — satu baris per NOMOR Surat Jalan (muatan, `shipment_load_service.group_rows`; `ref_id` = kepala),
    # bukan per baris barang: sejak G1-E "Kirim satu muatan" (SJ multi-baris) menjadi aksi utama. Nomor = `shipment_no`
    # (dulu `number` yang tidak disimpan SJ → kosong). Nama pelanggan dari pesanan bila SJ tidak menyimpannya.
    from services import shipment_load_service as sls
    muatan = sls.group_rows(mine)
    oids = list({m.get("order_id") for m in muatan if m.get("order_id") and not m.get("customer_name")})
    pelanggan = {o["id"]: o.get("customer_name") or "" async for o in _db.sales_orders.find(
        {"id": {"$in": oids}}, {"_id": 0, "id": 1, "customer_name": 1})} if oids else {}
    return [
        _queue("kiriman", "Kiriman hari ini", "Antar & tandai terkirim (foto bukti bila ada).",
               [_row(ref_type="shipment", ref_id=m["id"], number=m.get("shipment_no") or m.get("number", ""),
                     title=m.get("customer_name") or pelanggan.get(m.get("order_id"), "") or m.get("destination") or "—",
                     subtitle=m.get("address") or m.get("city", ""), age_days=_age_days(m.get("dispatched_at") or m.get("created_at")), at=m.get("dispatched_at") or m.get("created_at"), badge=m.get("status", ""), action="Antar", entity_id=m.get("entity_id", "")) for m in muatan],
               action_label="Antar", owner="driver", value_kind="count", value_label="Kiriman"),
    ]


def _days_ago(n: int) -> str:
    from datetime import datetime, timedelta, timezone
    return (datetime.now(timezone.utc) - timedelta(days=n)).isoformat()


def desk_of(actor: Dict[str, Any]) -> str:
    """PR-T4 — tata letak bawaan pelaku: Admin (peran terkunci) = tata letak Admin; selain itu dari kategori kerja
    ("" = tanpa tata letak bawaan → meja dirakit dari izin kerja, `rencana_meja`). G3-A: hanya TATA LETAK — isi antrean
    selalu disaring izin (`desk_queue_access`), jadi nama/kategori peran di sini tidak membuka apa pun."""
    import role_registry as reg
    role = str((actor or {}).get("role") or "")
    if role == "admin":   # tata-letak: peran Admin terkunci memakai tata letak pengawas + gudang (isi tetap disaring izin)
        return "admin"
    return DESK_BY_CATEGORY.get(reg.category_of(role), "")   # tata-letak: kategori hanya memilih tata letak bawaan


def rencana_meja(actor: Dict[str, Any], perms: Optional[Dict[str, Any]]) -> tuple:
    """G3-A — `(jenis meja, sumber antrean)` pelaku. Tata letak bawaan bila ada (`desk_of`); selain itu `rakit` = sumber
    yang memuat antrean ber-izin KERJA dipegang (`desk_queue_access.pegang_kerja`). `("", ())` = tidak punya Meja Saya."""
    from services import desk_queue_access as dqa
    jenis = desk_of(actor)
    if jenis:
        return jenis, TATA_LETAK[jenis]
    sumber = tuple(s for s in URUTAN_SUMBER if any(dqa.pegang_kerja(q, perms) for q in SUMBER_ANTREAN[s]))
    return (RAKIT, ("tugas", *sumber)) if sumber else ("", ())


def _queue_allowed(q: Dict[str, Any], perms: Dict[str, List[str]]) -> bool:
    """G2-C2 — tabel bersama, gagal-TERTUTUP: antrean tanpa baris tabel tidak dikirim ("Giliran saya" = selalu)."""
    from services.desk_queue_access import boleh_antrean
    return boleh_antrean("me", str(q.get("id") or ""), perms)


async def escalation_queue(scope, ids) -> Dict[str, Any]:
    """M30 — tugas gudang yang dieskalasi petugas (qty tidak sesuai dll.), menunggu keputusan pemegang `wms.approve`."""
    from services.lingkup_gudang import saring_antrean
    sq = await saring_antrean(scope, "wms_tasks")
    tasks = await _find("wms_tasks", {**sq, "status": "escalated"})
    flow = {"inbound": "Barang masuk", "outbound": "Barang keluar"}
    return _queue(
        "eskalasi_keputusan", "Perlu keputusan — eskalasi gudang",
        "Petugas gudang tidak bisa menyelesaikan tugas apa adanya. Kembalikan ke status sebelumnya atau ubah qty.",
        [_row(ref_type="wms_escalation", ref_id=t["id"],
              number=t.get("number") or t.get("order_number") or t.get("po_number") or t.get("ref_number") or t["id"],
              title=t.get("customer_name") or t.get("supplier_name") or t.get("product_name") or "Tugas gudang",
              subtitle=" · ".join(x for x in (flow.get(t.get("flow_type") or "", ""),
                                              str((t.get("escalation") or {}).get("reason") or ""),
                                              t.get("warehouse_name") or "") if x),
              age_days=_age_days((t.get("escalation") or {}).get("escalated_at") or t.get("updated_at") or t.get("created_at")),
              at=(t.get("escalation") or {}).get("escalated_at") or t.get("updated_at") or t.get("created_at"),
              badge="escalated", action="Putuskan", action_kind="open",
              extra={"flow_type": t.get("flow_type", "")}, entity_id=t.get("entity_id", "")) for t in tasks],
        action_label="Putuskan", owner="warehouse", value_kind="count", value_label="Tugas")


def baris_tugas(docs: List[Dict[str, Any]], uid: str, *, tab: str = "") -> List[Dict[str, Any]]:
    """Baris daftar untuk tugas yang masih berjalan (antrean "Tugas saya"; `tab` = "Saya minta" di Kotak Kerja). Tanpa nominal."""
    from services import todo_service as td
    from services.payment_code_service import label_tanggal
    hari = td.hari_ini()
    rows = []
    for t in docs:
        periksa, ditolak = t.get("status") == td.STATUS_PERIKSA, t.get("jawaban") == td.DITOLAK
        lewat = bool(t.get("due_date") and not periksa and t["due_date"] < hari)
        telat = (date.fromisoformat(hari) - date.fromisoformat(t["due_date"])).days if lewat else 0
        orang, tim = t.get("assignee_name") or "", t.get("tim_nama") or "belum ada yang mengerjakan"
        mati = bool(t.get("penerima_nonaktif"))
        if mati:
            dari = f"dipegang {orang}, penerimanya sudah tidak aktif, teruskan"
        elif ditolak:
            dari = f"ditolak {t.get('ditolak_oleh') or orang}: {t.get('alasan_tolak') or '—'}"
        elif not t.get("assignee_id"):
            dari = tim
        elif t["assignee_id"] != uid:
            dari = f"dikerjakan {orang}"
        elif t.get("source") == td.OTOMATIS:
            dari = t.get("aturan_label") or "tugas otomatis"
        else:
            dari = "tugas saya sendiri" if t.get("created_by_id") == uid else f"dari {t.get('created_by_name') or '—'}"
        waktu = f"Tenggat {label_tanggal(t['due_date'])}" if t.get("due_date") else "Tanpa tenggat"
        badge = ("Penerima tidak aktif" if mati else "Perlu diperiksa" if periksa else "Ditolak" if ditolak else "Lewat tenggat" if lewat
                 else "Belum dijawab" if t.get("jawaban") == td.MENUNGGU else "Belum diambil" if not t.get("assignee_id")
                 else "Prioritas tinggi" if t.get("priority") == "tinggi" else "Terbuka")
        aksi = ("Teruskan" if mati else "Periksa" if periksa else "Serahkan ulang" if ditolak else "Buka" if tab
                else "Jawab" if t.get("jawaban") == td.MENUNGGU else "Kerjakan")
        ref = t.get("doc_ref") or {}
        rows.append(_row(ref_type="todo_task", ref_id=t["id"], number="" if ref.get("type") == "customer" else ref.get("number", ""),
                         title=t.get("title", ""), subtitle=f"{waktu} · {dari}", value=0.0,
                         age_days=telat if lewat else _age_days(t.get("created_at")), at=t["due_date"] if lewat else t.get("created_at"),
                         badge=badge, action=aksi, action_kind="open",
                         extra={"priority": t.get("priority", "normal"), "due_date": t.get("due_date", ""), "source": t.get("source", ""),
                                "aturan": t.get("aturan", ""), "gudang_id": t.get("gudang_id", ""), "doc_ref": t.get("doc_ref")},
                         entity_id=t.get("entity_id", ""), age_kind="overdue" if lewat else "wait"))
    return rows


async def tugas_queue(actor: Dict[str, Any], scope: Dict[str, Any]) -> Dict[str, Any]:
    """G4-E (N5-1) — antrean "Tugas saya": tugas TERBUKA yang ditugaskan kepada pelaku (tenggat terdekat dulu; tanpa tenggat di
    akhir) + tugas yang menunggu pelaku PERIKSA sebagai pemberi tugas. G8-B: + tugas tim yang belum diambil dan boleh ia
    kerjakan, + tugas yang ia berikan/teruskan lalu DITOLAK (harus diserahkan ulang). Tanpa nominal."""
    from services import todo_service as td
    from services.work_desk_service import _ent_q
    uid = str(actor.get("id") or "")
    saya = td.klausa_tampil(actor, "saya", tim_ids=None, view_team=False, tugas_tim=await td.tugas_tim_giliran(actor))
    q = {"$and": [await td.saring_pt(actor, _ent_q(scope or {})), {"$or": [
        {"$and": [saya, {"status": td.STATUS_TERBUKA}]},
        td.klausa_kembali(uid)]}]}
    docs = await db.todo_tasks.find(q, {"_id": 0}).sort([("due_sort", 1), ("priority_rank", 1), ("created_at", 1)]).to_list(200)
    out = _queue("tugas_saya", "Tugas saya", "Tugas manual, berulang, dan otomatis yang menunggu Anda — lewat tenggat tampil paling atas.",
                 baris_tugas(docs, uid), action_label="Kerjakan", owner="me", value_kind="count", value_label="Tugas")
    return {**out, "count": await db.todo_tasks.count_documents(q)} if len(docs) == 200 else out


async def _bangun_sumber(sumber: str, actor: Dict[str, Any], scope: Dict[str, Any], ids: List[str],
                        perms: Optional[Dict[str, Any]], tampil=lambda qid: True) -> List[Dict[str, Any]]:
    """Antrean satu sumber (pembangun lama). G4-B T3 (D6) — `tampil(qid)` = predikat saringan antrean `role_desk` yang
    SAMA (dipakai menyatukan harga khusus ke baris SO menunggu ACC hanya bila antrean SO itu memang tampil)."""
    if sumber == "tugas":
        return [await tugas_queue(actor, scope)]
    if sumber == "eskalasi":
        return [await escalation_queue(scope, ids)]
    if sumber == "persetujuan":
        return await manager_queues(scope, ids, actor, satukan_harga_khusus=tampil("so_acc"))
    if sumber == "pesanan_saya":
        return await sales_queues(actor, scope, ids)
    if sumber == "gudang":
        return await warehouse_queues(scope, ids)
    if sumber == "desain":
        return await designer_queues(actor, scope, ids)
    if sumber == "kiriman":
        return await driver_queues(actor, scope, ids)
    if sumber == "kas":
        from services.work_desk_service import opname_kas_queue
        return [await opname_kas_queue(ids)]
    if sumber == "makloon":
        from services.work_desk_service import _dqa_pegang, _ent_q, makloon_queues
        # saringan PT saja (sama dengan Meja MD) — saringan lokasi pesanan tidak berlaku untuk SPK makloon
        return await makloon_queues(_ent_q(scope or {}), nilai_terlihat=_dqa_pegang(perms, "costing", "view"))
    return []


async def role_desk(role: str, actor: Dict[str, Any], scope: Dict[str, Any], ids: List[str],
                    perms: Optional[Dict[str, List[str]]] = None, sumber: Optional[tuple] = None) -> Dict[str, Any]:
    """`role` = jenis meja (`rencana_meja`/`desk_of`), `sumber` = sumber antrean (bawaan: tata letak jenis itu). `perms`
    (izin pelaku) — PR-T4: tata letak bawaan menyaring izin LIHAT (`ME`); G3-A: tata letak `rakit` menyaring izin KERJA
    (`KERJA_ME`, yang memuat izin lihatnya). "Giliran saya" selalu di depan."""
    from services import desk_queue_access as dqa
    if sumber is None:
        sumber = TATA_LETAK.get(role, ())
    # pesanan sample (SOS) bukan giliran meja persetujuan (§5.6): giliran sample disaring bila sumber persetujuan dirakit
    queues: List[Dict[str, Any]] = [await _turn_queue(actor, scope, skip_sample_orders="persetujuan" in sumber)]

    def tampil(qid: str) -> bool:
        """Predikat saringan di bawah untuk satu id antrean (rakit → izin kerja; tata letak bawaan → izin lihat)."""
        if role == RAKIT:
            # G4-E — `tugas_saya` bukan izin KERJA (tidak membuat meja) — hanya disaring izin lihatnya (`task.view`).
            return (qid == "giliran_saya" or (qid == "tugas_saya" and _queue_allowed({"id": qid}, perms or {}))
                    or dqa.pegang_kerja(qid, perms))
        return perms is None or _queue_allowed({"id": qid}, perms)

    for s in sumber:
        queues += await _bangun_sumber(s, actor, scope, ids, perms, tampil=tampil)
    queues = [q for q in queues if tampil(str(q.get("id") or ""))]
    from services.work_desk_service import tandai_pratinjau
    queues = await tandai_pratinjau(queues, actor)   # G2-C2 (12-IZ-06) — "boleh pratinjau" per baris
    return {"role": role, "title": LABEL.get(role, "Kotak Kerja"), "queues": queues,
            "total_items": sum(len(q["rows"]) for q in queues), "generated_at": _days_ago(0)}
