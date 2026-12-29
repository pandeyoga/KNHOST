"""PS-21 — Generator ALERT OPERASIONAL (quick win di atas mesin R6.5/R6.6).

Rujukan: `docs/KN_18_TEXTILE_FOUNDATION_PROBLEM_STATEMENT.md` §A.3 **PS-21**
("alur barang tidak ready & notifikasi operasional belum lengkap").

Tiga job baru — SEMUA memakai mesin yang sudah ada (R3: tidak membuat sistem
notifikasi kedua): `notification_service.create_notification(dedupe_scope="day")`
→ dedupe harian → kanal WhatsApp (instant/digest) → eskalasi R6.6.

| Job | Peristiwa nyata | Penerima |
|---|---|---|
| `po_arrival`      | barang PO **datang** (GR/inbound selesai) | manager (MD) + gudang + sales pemilik order pendingan |
| `backorder_ready` | barang **pendingan** tersedia / siap kirim | sales pemegang akun + manager |
| `ar_due_soon`     | piutang jatuh tempo **H-3 · H-1 · H · H+1** | sales pemegang akun + manager |

DESAIN PENTING
* **Event-driven + safety net.** `notify_po_arrival()` & `notify_backorder_ready()`
  dipanggil LANGSUNG saat peristiwanya terjadi (GR selesai / backorder terpenuhi)
  supaya notifikasi muncul seketika. Job terjadwal memindai ulang jendela waktu
  terakhir sebagai jaring pengaman — dedupe harian membuat TIDAK ada duplikasi.
* **Tanpa data palsu.** Semua angka dibaca dari `wms_tasks`, `inventory_balances`,
  `sales_orders`, dan mesin AR (`ar_aging_service`).
"""
from __future__ import annotations

import logging
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional

from db import db
from services.notification_service import create_notification
from services import reminder_policy as policy
from core_utils import rupiah

# FASE N butir 1 — FINANCE akhirnya ikut diberi tahu soal piutang jatuh tempo.
# Sebelum ini penerimanya hanya sales pemegang akun + peran `manager`, padahal yang
# menyiapkan penagihan dan mencatat uang masuk justru **Finance** (peran ke-6 yang
# lahir di FASE E-8): satu-satunya pihak yang tidak pernah diberi tahu adalah pihak
# yang pekerjaannya paling bergantung pada informasi itu.
#
# Alamatnya diturunkan dari WEWENANG, bukan dari daftar nama peran: `ar_receipt.create`
# = "boleh mencatat uang masuk pelanggan" → hari ini admin · manager · finance. Kalau
# besok pemilik memberi wewenang itu ke peran lain dari layar Matriks Izin, penerima
# pengingat piutang ikut berubah tanpa ada baris kode yang diedit. Memakai satu
# panggilan ber-izin (bukan satu untuk manager + satu untuk finance) sekaligus
# menghindari manajer menerima pesan yang SAMA dua kali.
# KP-T7 — izin itu kini bawaan baris `ar_due_soon` di `notif.reminder_recipients` (bisa diubah per PT); konstanta
# `_AR_TEAM_PERMISSION` tidak dipakai lagi.

logger = logging.getLogger("alert_ops")

# KP-T7 (KP-20) — jendela pindai `po_arrival` (dulu 24 jam), hari pengingat piutang (dulu [-3, -1, 0, 1]), dan pagar
# jumlah per jalan (dulu 40) kini pengaturan: `notif.po_arrival_lookback_hours`, `notif.ar_due_soon_offsets`,
# `notif.max_alerts_per_run` (dibaca lewat `services/reminder_policy.py`).
EPS = 0.01

# ── Fase 4 · R5 (keputusan pemilik #2, 26 Okt) — SATU definisi "menunggu stok" untuk layar Pesanan & notifikasi.
#  · "Backorder" (kartu, tab, hitungan `backorder_count`) = SO berstatus Menunggu stok SAJA (`BACKORDER_STATUS`).
#  · `has_backorder` tetap penanda BARIS pendingan untuk logika pemenuhan (auto-reservasi saat barang masuk), tetapi
#    hanya berarti pada SO yang masih HIDUP: batal/kedaluwarsa/selesai tidak selalu membersihkan penanda itu (data
#    acuan G2-05: 19 SO ber-`has_backorder` = 14 menunggu stok + 3 dipesan + 2 BATAL). Notifikasi "barang pendingan
#    datang" dulu ikut terkirim untuk SO batal; layar menyebut sisa ini "sebagian menunggu stok", bukan Backorder.
# Dipakai juga `routers/sales_orders_extra.get_orders_stats` (ringkasan layar Pesanan) — jangan ditulis ulang di sana.
BACKORDER_STATUS = "waiting_stock"
SO_CLOSED_STATUSES = ("cancelled", "expired", "rejected", "void", "done", "delivered", "completed", "closed",
                      "shipped", "dispatched")


def pending_stock_query() -> Dict[str, Any]:
    """SO HIDUP yang masih punya baris pendingan (Backorder + "sebagian menunggu stok")."""
    return {"has_backorder": True, "status": {"$nin": list(SO_CLOSED_STATUSES)}}


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _parse(iso: Any) -> Optional[datetime]:
    if isinstance(iso, datetime):
        return iso if iso.tzinfo else iso.replace(tzinfo=timezone.utc)
    if not iso or not isinstance(iso, str):
        return None
    try:
        dt = datetime.fromisoformat(iso.replace("Z", "+00:00"))
        return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)
    except ValueError:
        return None


def _rp(v: Any) -> str:
    """Alias tipis ke `core_utils.rupiah` — satu sumber format uang untuk seluruh backend."""
    return rupiah(v)


def _qty(v: Any) -> str:
    """Angka teks notifikasi berformat id-ID ("1.250,5"; maks 2 desimal). UAT 24 Okt (audit UI tahap 2): dulu
    `f"{v:g}"` → "0.02", "50.39" (titik desimal, tanpa pemisah ribuan) di notifikasi HP."""
    try:
        x = round(float(v or 0), 2)
    except (TypeError, ValueError):
        return "0"
    s = f"{x:,.2f}".rstrip("0").rstrip(".")
    return s.replace(",", "_").replace(".", ",").replace("_", ".")


async def _sales_owner(customer_id: str) -> Dict[str, str]:
    """Sales pemegang akun (SSOT = `customers.assigned_sales_id`)."""
    if not customer_id:
        return {}
    cust = await db.customers.find_one(
        {"id": customer_id}, {"_id": 0, "assigned_sales_id": 1, "name": 1})
    sid = (cust or {}).get("assigned_sales_id") or ""
    if not sid:
        return {}
    user = await db.users.find_one({"id": sid}, {"_id": 0, "name": 1})
    return {"id": sid, "name": (user or {}).get("name", "")}


async def _sales_pesanan(order: Dict[str, Any]) -> List[str]:
    """G5-C — sales yang perlu tahu kabar barang pesanan ini: sales pesanannya, anggota timnya, dan pemegang tokonya.
    Dulu hanya pemegang toko, sehingga sales yang membuat pesanan tidak pernah dikabari bila tokonya dipegang orang lain."""
    if "sales_id" not in order or "sales_team" not in order:
        order = {**(await db.sales_orders.find_one({"id": order.get("id")}, {
            "_id": 0, "sales_id": 1, "sales_team.sales_id": 1, "customer_id": 1}) or {}), **order}
    ids = [order.get("sales_id"), *[t.get("sales_id") for t in order.get("sales_team") or []],
           (await _sales_owner(order.get("customer_id", ""))).get("id")]
    ids = [i for i in dict.fromkeys(ids) if i]
    aktif = {u["id"] async for u in db.users.find({"id": {"$in": ids}, "status": {"$in": ["active", None]}},
                                                  {"_id": 0, "id": 1})} if ids else set()
    return [i for i in ids if i in aktif]


async def _kabari_sales(order: Dict[str, Any], ref: str, **kw: Any) -> int:
    """Satu pemberitahuan pribadi per sales pesanan (FASE N, K2: tidak disiarkan ke seluruh peran sales). `dedupe_scope` bawaan
    "day": kabar yang sama sekali sehari."""
    n = 0
    kw = {"dedupe_scope": "day", **kw}
    for uid in await _sales_pesanan(order):
        if await create_notification(ref=f"{ref}#{uid}", recipient_role="", recipient_user=uid, link="orders",
                                     entity_id=order.get("entity_id"),
                                     doc_type="sales_order", doc_id=order.get("id") or "", **kw):
            n += 1
    return n


async def _available_qty(product_id: str, entity_id: str) -> float:
    """Stok tersedia untuk produk × entitas — FIX-2: definisi tunggal `stock_figures` (dulu Σ saldo `to_list(200)`
    tanpa cadangan makloon)."""
    from services.stock_figures import available_by_owner
    return round(sum(float(v["qty"]) for (_p, owner), v in (await available_by_owner([product_id], untuk_pesanan=True)).items()
                     if not entity_id or owner == entity_id), 2)


# ═══ JOB 10 — barang PO datang (po_arrival) ══════════════════════════════════
async def notify_po_arrival(task: Dict[str, Any]) -> int:
    """Kirim notifikasi "barang PO datang" untuk SATU tugas inbound yang selesai.

    Dipanggil event-driven dari Goods Receipt **dan** oleh job `po_arrival`
    (dedupe harian menjaga tidak dobel).
    """
    if not task:
        return 0
    po_number = task.get("po_number") or ""
    prod_name = task.get("product_name") or task.get("sku") or ""
    qty = task.get("received_qty") or task.get("quantity") or 0
    unit = task.get("unit") or ""
    wh = task.get("warehouse_name") or task.get("warehouse_id") or ""
    body = (f"{prod_name} {_qty(qty)} {unit} diterima di {wh}"
            + (f" (PO {po_number})." if po_number else ".")
            + " Cek kualitas dan simpan ke rak; pesanan Pending terisi sesudahnya.")
    created = 0
    ref = f"po_arrival:{task.get('id', '')}"
    created += len(await policy.notify(   # KP-T7 — penerima per PT (bawaan Manajer)
        "po_arrival", task.get("entity_id"),
        notif_type="po_arrival", ref=ref,
        title=f"Barang PO datang: {po_number or prod_name}",
        body=body, severity="info", link="purchasing", dedupe_scope="day",
    ))
    created += len(await policy.notify(   # KP-T7 — bawaan Gudang
        "po_arrival_gudang", task.get("entity_id"),
        notif_type="po_arrival", ref=f"po_arrival_wh:{task.get('id', '')}",
        title=f"Penerimaan selesai: {po_number or prod_name}",
        body=body, severity="info", link="operations", dedupe_scope="day", warehouse_id=task.get("warehouse_id") or "",
    ))

    # Sales yang pesanannya Pending atas barang ini perlu tahu barangnya sudah tiba. Yang benar-benar terisi dikabari
    # terpisah oleh `notify_backorder_ready` (kind "fulfilled").
    pid = task.get("product_id") or ""
    if pid:
        orders = await db.sales_orders.find(
            {**pending_stock_query(), "backorders.product_id": pid},   # R5 — SO batal/selesai tidak diberi tahu
            {"_id": 0, "id": 1, "number": 1, "customer_id": 1, "customer_name": 1,
             "entity_id": 1, "sales_id": 1, "sales_team": 1}).to_list(50)
        for o in orders:
            created += await _kabari_sales(
                o, f"po_arrival_so:{task.get('id', '')}:{o.get('id')}",
                notif_type="po_arrival",
                title=f"Barang Pending {o.get('number', '')} sudah tiba di gudang",
                body=(f"{prod_name} {_qty(qty)} {unit} tiba di {wh}"
                      + (f" (PO {po_number})" if po_number else "")
                      + f". Pesanan {o.get('number', '')} ({o.get('customer_name', '')}) menunggu barang ini; "
                      "Anda dikabari lagi begitu pesanannya terisi."),
                severity="info")
    return created


async def job_po_arrival() -> Dict[str, Any]:
    """Pindai tugas inbound PO yang SELESAI dalam jendela `notif.po_arrival_lookback_hours` (per PT tugas).

    KP-T7 — kueri memakai jendela TERLEBAR di antara grup + PT aktif, lalu tiap tugas disaring dengan jendela PT-nya
    (bawaan semua 24 jam → kueri & hasil sama dengan sebelum unit ini)."""
    jendela = policy.per_pt("notif.po_arrival_lookback_hours")
    now = _now()
    terlebar = max([int(await jendela(e)) for e in ["", *await policy.active_entity_ids()]])
    cutoff = (now - timedelta(hours=terlebar)).isoformat()
    tasks = await db.wms_tasks.find(
        {"flow_type": "inbound", "source_type": "purchase_order",
         "status": {"$in": ["completed", "qc_pending"]},
         "$or": [{"completed_at": {"$gte": cutoff}}, {"updated_at": {"$gte": cutoff}}]},
        {"_id": 0}).to_list(500)
    sah = []
    for t in tasks:
        batas = (now - timedelta(hours=int(await jendela(t.get("entity_id"))))).isoformat()
        if any(isinstance(t.get(f), str) and t[f] >= batas for f in ("completed_at", "updated_at")):
            sah.append(t)
    tasks = sah
    created = 0
    maks = int(await policy.threshold("notif.max_alerts_per_run"))
    for t in tasks[:maks]:
        created += await notify_po_arrival(t)
    return {"created": created, "scanned": len(tasks),
            "detail": f"{len(tasks)} penerimaan PO selesai dalam jendela pindai"}


# ═══ JOB 11 — barang pendingan siap (backorder_ready) ════════════════════════
async def notify_backorder_ready(order: Dict[str, Any], product_id: str = "",
                                 kind: str = "stock_available",
                                 qty: float = 0.0, pengisian: str = "", pengganti: Optional[Dict[str, Any]] = None) -> int:
    """Kabar pesanan Pending: `fulfilled` (barang datang dan sudah ditahan untuk pesanan ini → Keep), `stock_available`
    (barangnya ada di gudang tetapi belum dibagikan), `lot` (ada, tetapi lotnya perlu disetujui toko), `versi` (VP-3: yang ada versi
    lain dari warna yang sama, `pengganti` = {product_id, siap}). `pengisian` = id
    pengisiannya: satu kabar per pengisian, walau prosesnya mati dan diulang."""
    if not order:
        return 0
    prod = await db.products.find_one({"id": product_id}, {"_id": 0, "name": 1, "sku": 1, "base_unit": 1, "unit": 1, "grade": 1}) or {}
    pname = prod.get("name") or prod.get("sku") or product_id
    unit = prod.get("base_unit") or prod.get("unit") or ""
    qty_txt = f"{_qty(qty)} {unit}".strip()
    tanda = ""
    if kind == "fulfilled":
        sisa = round(sum(float(b.get("backorder_qty") or 0) for b in order.get("backorders") or []
                         if b.get("product_id") == product_id and b.get("status") != "fulfilled"), 2)
        title = (f"Pending terisi sebagian: {order.get('number', '')}" if sisa > EPS
                 else f"Pending terisi: {order.get('number', '')}")
        body = (f"{pname} {qty_txt} untuk {order.get('customer_name', '')} sudah datang dan ditahan untuk pesanan ini"
                + (f"; masih menunggu {_qty(sisa)} {unit}".rstrip() if sisa > EPS else "")
                + ". Kabari pelanggan, lalu lanjutkan pesanannya.")
        tanda = f":{pengisian or f'{sisa:g}'}"   # terisi lagi di hari yang sama = kabar baru
        sev = "warning"
    elif kind == "lot":   # G1-D — stoknya ada, tetapi dari lot lain; toko "wajib satu lot" harus setuju dulu
        title = f"Tanyakan ke toko soal beda lot: {order.get('number', '')}"
        body = (f"{pname} {qty_txt} untuk {order.get('customer_name', '')} sudah ada, tetapi lotnya berbeda dari kiriman "
                "sebelumnya. Buka pesanan, lalu catat persetujuan toko supaya kainnya dicadangkan.")
        sev = "warning"
    elif kind == "versi":
        from services.field_visibility import nama_warna
        from services.versi_warna import nomor, sebutan
        v = {p["id"]: nomor(p) async for p in db.products.find({"id": {"$in": [product_id, pengganti["product_id"]]}}, {"_id": 0, "id": 1, "versi_pemasok": 1})}
        lain = sebutan(v.get(pengganti["product_id"]))
        title = f"Versi lain sudah ada: {order.get('number', '')}"
        body = (f"{nama_warna(prod)} {qty_txt} untuk {order.get('customer_name', '')} masih menunggu {sebutan(v.get(product_id))}. {lain.capitalize()} ada "
                f"{_qty(pengganti['siap'])} {unit}. Tanyakan ke toko, lalu tekan Tawarkan {lain} di pesanannya.")
        tanda = f":{pengganti['product_id']}"
        sev = "warning"
    else:
        title = f"Barang untuk pesanan Pending sudah ada: {order.get('number', '')}"
        body = (f"{pname} {qty_txt} sudah ada di gudang, tetapi belum ditahan untuk pesanan "
                f"{order.get('number', '')} ({order.get('customer_name', '')}). Buka pesanannya untuk melanjutkan.")
        sev = "warning"
    created = await _kabari_sales(order, f"backorder_{kind}:{order.get('id')}:{product_id}{tanda}",
                                  notif_type="backorder_ready", title=title, body=body, severity=sev,
                                  dedupe_scope="ever" if pengisian else "day")
    created += len(await policy.notify(   # KP-T7 — penerima per PT (bawaan Manajer)
        "backorder_ready", order.get("entity_id"),
        notif_type="backorder_ready",
        ref=f"backorder_{kind}_mgr:{order.get('id')}:{product_id}{tanda}",
        title=title, body=body, severity="info", link="orders", dedupe_scope="ever" if pengisian else "day",
    ))
    return created


async def notify_pasokan_gugur(order: Dict[str, Any], product_id: str, qty: float, dari: List[str],
                               pengganti: List[Dict[str, Any]]) -> int:
    """G5-B — kedatangan yang sudah dijanjikan ke pesanan ini berkurang, batal, ditutup kurang, atau ditolak periksa mutu:
    tercatat di riwayat pesanannya, dan sales pesanan (salinan: penerima "Barang Pending siap") diberi tahu."""
    from core_utils import now_iso
    from services.digest_service import _fmt_tanggal
    from services.doc_events import catat_kejadian
    prod = await db.products.find_one({"id": product_id}, {"_id": 0, "name": 1, "sku": 1, "base_unit": 1}) or {}
    unit, asal = prod.get("base_unit") or "", " dan ".join(dict.fromkeys(dari)) or "kedatangan sebelumnya"
    ganti = ", ".join(f"{_qty(k['qty'])} {unit} dari {k['number'] or k['label']}"
                      + (f" (perkiraan {_fmt_tanggal(k['eta'])})" if k["eta"] else "") for k in pengganti)
    kurang = round(qty - sum(k["qty"] for k in pengganti), 2)
    isi = (f"{prod.get('name') or prod.get('sku') or product_id} {_qty(qty)} {unit} tidak jadi dipenuhi dari {asal}."
           + (f" Penggantinya {ganti}." if ganti else "")
           + (f" {_qty(kurang)} {unit} belum ada pasokannya: perlu dibeli." if kurang > EPS else ""))
    await catat_kejadian("sales_order", {**order, "updated_at": now_iso()}, "Pasokan berkurang", aktor="Sistem", catatan=isi)
    kw = {"notif_type": "pasokan_gugur", "title": f"Pasokan pesanan {order.get('number', '')} berkurang",
          "body": f"{isi} Kabari {order.get('customer_name') or 'pelanggan'} bila tanggalnya berubah."}
    ref = f"pasokan_gugur:{order.get('id')}:{product_id}:{asal}:{qty:g}"
    n = await _kabari_sales(order, ref, severity="warning", **kw)
    return n + len(await policy.notify("backorder_ready", order.get("entity_id"), ref=f"{ref}:mgr", severity="info",
                                       link="orders", dedupe_scope="day", doc_type="sales_order", doc_id=order.get("id") or "", **kw))


async def notify_dilewati(order: Dict[str, Any], product_id: str, alih: Dict[str, Any]) -> int:
    """G5-B — roll yang seharusnya untuk pesanan ini (menunggu lebih lama) dialihkan orang ke pesanan lain: salesnya diberi tahu
    sekali. Nama toko penerimanya tidak disebut. `alih` = niat `lepas_reservasi`."""
    prod = await db.products.find_one({"id": product_id}, {"_id": 0, "name": 1, "sku": 1}) or {}
    return await _kabari_sales(
        order, f"dilewati:{alih['id']}:{order.get('id')}", notif_type="pasokan_gugur", severity="warning", dedupe_scope="ever",
        title=f"Barang untuk pesanan {order.get('number', '')} dialihkan",
        body=(f"{prod.get('name') or prod.get('sku') or product_id} yang baru dilepas diberikan {alih['pelaku'].get('name') or 'Admin Sales'} "
              f"ke pesanan {alih['untuk']['number']} yang mendesak ({alih['alasan']}). Pesanan {order.get('number', '')} masih menunggu; "
              f"kabari {order.get('customer_name') or 'pelanggan'} bila tanggalnya berubah."))


async def _segarkan_ikatan() -> None:
    """G5-B — pengaman: pasokan yang berubah tanpa memanggil `kedatangan_berubah` (makloon, antar-PT, pindah gudang, atau
    proses yang mati) tetap sampai ke pesanan yang menunggunya."""
    from services import alokasi_pesanan as ap
    per: Dict[str, set] = {}
    async for o in db.sales_orders.find(pending_stock_query(), {"_id": 0, "entity_id": 1, "backorders.product_id": 1}):
        per.setdefault(o.get("entity_id") or "", set()).update(b.get("product_id") for b in o.get("backorders") or [])
    for ent, pids in per.items():
        urut = sorted(p for p in pids if p)
        for i in range(0, len(urut), 25):
            await ap.segarkan_ikatan(ent, urut[i:i + 25])


async def job_backorder_ready() -> Dict[str, Any]:
    """Pesanan Pending yang barangnya sudah ada di gudang. Yang bisa dibagikan sendiri dibagikan dulu (terkunci saat barangnya
    tiba, atau pembagiannya terlewat); sisanya dikabarkan ke salesnya."""
    from services import hak_roll, pembagian
    from services.backorder_service import isi_yang_tertunda
    from services.roll_ditolak_pesanan import susulkan
    from services import qc_pesanan
    await susulkan()   # G3-C — roll ditahan yang masih dipegang pesanan (pesanannya terkunci atau servernya mati saat ditolak)
    await qc_pesanan.susulkan()   # GQ-1 — hasil QC pesanan yang akibatnya belum tuntas, dan SPK yang tertinggal dari pesanannya
    tertunda = await isi_yang_tertunda()   # G1-D
    await _segarkan_ikatan()
    terlewat = {(pt, pid) for _, pid, pt in (await hak_roll.hitung(None)).pemilik()}
    if terlewat:
        await pembagian.bagikan(sorted(terlewat))
        tertunda += len(terlewat)
    orders = await db.sales_orders.find(
        pending_stock_query(),   # R5 — dulu SO kedaluwarsa/selesai ber-penanda basi ikut dipindai
        {"_id": 0, "id": 1, "number": 1, "customer_id": 1, "customer_name": 1,
         "entity_id": 1, "backorders": 1, "status": 1, "sales_id": 1, "sales_team": 1}).to_list(2000)
    created, scanned = 0, 0
    maks = int(await policy.threshold("notif.max_alerts_per_run"))
    for o in orders:
        for bo in (o.get("backorders") or []):
            need = float(bo.get("backorder_qty", 0) or 0)
            if need <= EPS or bo.get("status") == "fulfilled":
                continue
            pid = bo.get("product_id") or ""
            avail = await _available_qty(pid, o.get("entity_id") or "")
            scanned += 1
            if avail <= EPS:
                continue
            if created >= maks:
                break
            created += await notify_backorder_ready(
                o, pid, kind="stock_available", qty=min(avail, need))
    return {"created": created, "scanned": scanned,
            "detail": f"{scanned} barang Pending dipindai · {created} pemberitahuan barang sudah ada"
                      + (f" · {tertunda} barang dicoba diisi lagi" if tertunda else "")}


# ═══ JOB 12 — piutang jatuh tempo H-3 / H-1 / H / H+1 (ar_due_soon) ══════════
async def job_ar_due_soon() -> Dict[str, Any]:
    """Ingatkan piutang tepat pada offset H-3, H-1, H, dan H+1 (tanpa duplikasi).

    Sumber angka: `ar_aging_service.orders_due_soon` (SSOT AR yang sama dengan
    laporan aging & credit gate) — bukan hitungan sendiri (R3).
    """
    from services.ar_aging_service import CATAT_DULU, orders_due_soon
    # KP-T7 — hari pengingat per PT pesanan: kueri memakai gabungan hari grup + PT aktif, lalu tiap baris disaring dengan
    # hari PT-nya (bawaan semua [-3, -1, 0, 1] → kueri & hasil sama dengan sebelum unit ini).
    hari = policy.per_pt("notif.ar_due_soon_offsets")
    semua = await policy.union_over_entities("notif.ar_due_soon_offsets", hari)
    rows = [r for r in await orders_due_soon(semua)
            if int(r.get("offset_ingat", r.get("offset", 0))) in {int(o) for o in (await hari(r.get("entity_id")) or [])}]
    created = 0
    maks = int(await policy.threshold("notif.max_alerts_per_run"))
    for r in rows[:maks]:
        offset = int(r.get("offset", 0))
        outstanding = float(r.get("outstanding", 0) or 0)
        due = str(r.get("due_date", ""))
        if offset < 0:
            when, sev = f"jatuh tempo {abs(offset)} hari lagi", "info"
        elif offset == 0:
            when, sev = "jatuh tempo HARI INI", "warning"
        else:
            when, sev = f"LEWAT jatuh tempo {offset} hari", "critical"
        body = (f"{r.get('customer_name', '')} · order {r.get('number', '')}{' (tunai)' if r.get('tunai') else ''} · "
                f"{_rp(outstanding)} · {when} (tanggal {due}). "
                "Hubungi pelanggan / siapkan penagihan." + (f" {CATAT_DULU}" if r.get("tunai") else ""))
        note = await create_notification(
            notif_type="ar_due_soon",
            ref=f"ar_due:{r.get('order_id')}:H{offset:+d}",
            title=f"Piutang {when}: {r.get('number', '')}",
            body=body, severity=sev, link="ar-aging", entity_id=r.get("entity_id"),
            # FASE N — dulu: `recipient_role="sales"` BERSAMA `recipient_user=<pemegang
            # akun>`. Karena penyaring pembaca memakai OR, kombinasi itu membuat
            # SELURUH sales melihat piutang pelanggan rekannya (bukan menyempitkan,
            # seperti yang disangka). Sekarang: hanya pemegang akun, dan hanya bila
            # akunnya memang tercatat. PLG-AKHIR (R-T14d, O1-6) — "pemegang" = PENANGGUNG JAWAB TAGIH pesanan
            # (`orders_due_soon` → `penanggung_jawab_id`), bukan pemegang toko kini.
            recipient_role="", recipient_user=r.get("penanggung_jawab_id") or None,
            dedupe_scope="day",
        )
        if note:
            created += 1
        note_m = await policy.notify(   # KP-T7 — bawaan: semua pemegang izin ar_receipt.create di PT itu
            "ar_due_soon", r.get("entity_id"),
            notif_type="ar_due_soon",
            ref=f"ar_due_team:{r.get('order_id')}:H{offset:+d}",
            title=f"Piutang {when}: {r.get('number', '')}",
            body=body, severity=sev, link="ar-aging",
            dedupe_scope="day",
        )
        created += len(note_m)
    offsets = ", ".join(f"H{int(o):+d}".replace("H+0", "H") for o in semua)
    return {"created": created, "scanned": len(rows),
            "detail": f"{len(rows)} order pada offset {offsets}"}


# ═══ Notifikasi permintaan repeat/restock (SO → PR) ══════════════════════════
async def notify_restock_request(order: Dict[str, Any], pr: Dict[str, Any],
                                 requester: str = "") -> int:
    """PS-21(a) — beri tahu MD (role manager) bahwa sales meminta repeat/restock.

    Catatan: divisi MD sebagai entitas tersendiri baru ada di Fase H (PS-17);
    sampai saat itu penerima = role `manager` (merchandiser/atasan) + admin
    (admin melihat semua notifikasi role-nya sendiri di bell).
    """
    items = pr.get("items") or []
    ringkas = ", ".join(
        f"{it.get('product_name', '')} {_qty(it.get('quantity'))} {it.get('unit', '')}"
        for it in items[:3])
    if len(items) > 3:
        ringkas += f", +{len(items) - 3} item lain"
    note = await create_notification(
        notif_type="restock_request", ref=f"restock:{pr.get('id')}",
        title=f"Permintaan repeat/restock: {pr.get('number', '')}",
        body=(f"{requester or 'Sales'} meminta pengadaan dari order "
              f"{order.get('number', '')} ({order.get('customer_name', '')}): {ringkas}. "
              f"Estimasi {_rp(pr.get('total_est_amount'))}. Tinjau & setujui PR."),
        severity="warning", link="purchase-requisitions",
        entity_id=pr.get("entity_id"), recipient_role="manager", dedupe_scope="day",
    )
    return 1 if note else 0
