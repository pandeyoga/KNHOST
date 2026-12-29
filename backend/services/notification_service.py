"""Notification service — pembuatan notifikasi + generator dari event REAL.

Tidak ada data mock: notifikasi dihitung dari kondisi nyata di
`inventory_balances` (stok menipis) dan `sales_orders` (reservasi mendekati
kedaluwarsa). Dedupe berbasis `ref` agar tidak menumpuk duplikat.
"""
import logging
import re
from typing import Any, Dict, Iterable, List, Optional, Tuple
from datetime import datetime, timezone, timedelta
from db import db
from core_utils import new_id, now_iso, safe_doc, rupiah, total_dokumen
from services.book_date import tanggal_buku
logger = logging.getLogger(__name__)

# KF-T7 (#45, #47) — batas stok menipis barang tanpa titik pesan ulang (dulu 100) dan jendela "reservasi mendekati
# kedaluwarsa" (dulu 24 jam) kini pengaturan `inventory.low_stock_default_qty` / `notif.reservation_expiry_warn_hours`.


async def _has_unread(notif_type: str, ref: str) -> bool:
    return bool(await db.notifications.find_one(
        {"type": notif_type, "ref": ref, "read": False}, {"_id": 1}
    ))


async def create_addressed(
    *, permission: Optional[tuple] = None, division: str = "",
    roles: tuple = (), also_users: tuple = (), exclude_users: tuple = (),
    kerja_gudang: bool = False, nominal: tuple = (), **kw: Any,
) -> List[Dict[str, Any]]:
    """FASE N — kirim notifikasi ke ORANG yang berwenang, satu per orang.

    Kenapa fan-out per orang dan bukan satu dokumen ber-"query izin": penyaring
    pembaca memakai **OR** (`recipient_role ∈ {peran, "all"}` OR `recipient_user`),
    jadi satu-satunya alamat yang benar-benar sempit adalah `recipient_user` SENDIRI.
    Menulis `recipient_role` bersama `recipient_user` justru MENYIARKAN ke seluruh
    peran itu — cacat yang terukur di `ar_due_soon` & `internal_request_decided`
    sebelum FASE N. Lihat `services/notification_audience.py` untuk alasan lengkap.

    `ref` diberi akhiran `#<user_id>` supaya **dedupe berjalan per orang**: kalau job
    yang sama jalan dua kali, tiap orang tetap punya satu pesan (bukan "orang pertama
    dapat, sisanya hilang karena ref-nya sudah terpakai").

    `exclude_users` (KB-2 T3) — orang yang TIDAK diberi tahu walau memegang izinnya (mis. pengaju yang peristiwanya
    sedang diberitakan kepada pemegang izin persetujuan).

    `kerja_gudang` (G3-A) — peristiwanya pekerjaan gudang `warehouse_id`: petugas yang bekerja per gudang dipilih dari
    gudangnya, bukan PT-nya (otomatis bila `permission` izin gudang). `nominal` = kelompok nominal angka di judul/isinya
    (mis. `("harga_jual",)`); disamarkan per penerima, sama dengan layarnya (`nominal.kabar_untuk`).

    Return: daftar notifikasi yang BENAR-BENAR dibuat (yang ter-dedupe tidak masuk).
    Daftar KOSONG berarti tidak ada penerima berwenang — pemanggil yang memutuskan
    apakah itu wajar. Sengaja TIDAK ada jalan mundur ke `recipient_role="all"`.
    """
    from services import notification_audience as aud
    from services.nominal import kabar_untuk

    people = await aud.resolve_recipients(
        permission=permission, division=division, roles=roles,
        entity_id=kw.get("entity_id"), also_users=also_users, warehouse_id=kw.get("warehouse_id") or "",
        kerja_gudang=kerja_gudang)
    base_ref = str(kw.pop("ref", "") or "")
    skip = {str(x) for x in exclude_users if x}
    out: List[Dict[str, Any]] = []
    for person in people:
        uid = str(person.get("id") or "")
        if not uid or uid in skip:
            continue
        note = await create_notification(
            **{**await kabar_untuk(person, kw, tuple(nominal)), "recipient_role": "", "recipient_user": uid,
               "ref": f"{base_ref}#{uid}" if base_ref else ""})
        if note:
            out.append(note)
    return out


async def create_notification(
    *, notif_type: str, title: str, body: str, severity: str = "info",
    link: str = "", entity_id: Optional[str] = None, recipient_role: str = "all",
    recipient_user: Optional[str] = None, ref: str = "", dedupe: bool = True,
    dedupe_scope: str = "unread",
    action_type: str = "", action_id: str = "", action_role: str = "", doc_type: str = "", doc_id: str = "",
    warehouse_id: str = "",
) -> Optional[Dict[str, Any]]:
    """Buat 1 notifikasi. Return None bila di-dedupe.

    `doc_type`/`doc_id` (G2-B) = dokumen yang dibicarakan. Kosong = diturunkan dari `ref`/`action_id`
    (`notification_doc_ref.rujukan`), jadi pemanggil lama tidak perlu diubah.

    `dedupe_scope`:
    - `"unread"` (default, perilaku lama) → dilewati bila masih ada notifikasi
      SAMA yang BELUM dibaca.
    - `"day"` (R6.5, dipakai job scheduler) → dilewati bila notifikasi sama sudah
      pernah dibuat HARI INI (dibaca atau belum) → job boleh dijalankan berkali-kali
      dalam sehari tanpa menduplikasi.
    - `"ever"` (A2 · 2026-08-25) → dilewati bila notifikasi sama PERNAH dibuat, dibaca
      atau belum. Dipakai job yang hanya **MELAHIRKAN** pemberitahuan sekali untuk
      dokumen yang belum pernah punya penerima; PENAGIHAN BERULANG-nya milik satu
      mesin lain (`services/approval_reminder.py`). Tanpa `"ever"`, `"unread"` akan
      menagih lagi begitu pesannya dibaca — dan dua mesin kembali menagih dokumen
      yang sama tiap hari (kotak yang isinya berulang berhenti dibaca orang).

    - `"terbuka"` (G2-B, giliran) → dilewati bila notifikasi yang sama masih belum SELESAI (`resolved_at` belum ada),
      dibaca atau belum.

    `action_type`/`action_id`/`action_role` → aksi inline (mis. approve PO langsung
    dari kartu notifikasi). `action_role` = role minimum yang boleh aksi.
    """
    day = tanggal_buku()   # G1-I (X1-13) — "sekali sehari" dihitung per hari WIB (dulu berganti pukul 07.00)
    dedupe_key = f"{notif_type}:{ref}:{day}" if ref else ""
    if dedupe and ref:
        if dedupe_scope == "day":
            if await db.notifications.find_one({"dedupe_key": dedupe_key}, {"_id": 1}):
                return None
        elif dedupe_scope == "ever":
            if await db.notifications.find_one({"type": notif_type, "ref": ref},
                                               {"_id": 1}):
                return None
        elif dedupe_scope == "terbuka":
            if await db.notifications.find_one({"type": notif_type, "ref": ref, "resolved_at": {"$exists": False}}, {"_id": 1}):
                return None
        elif await _has_unread(notif_type, ref):
            return None
    if not (doc_type and doc_id):
        from services.notification_doc_ref import rujukan
        doc_type, doc_id = await rujukan(notif_type, ref, action_id)
    doc = {
        "id": new_id("ntf"), "entity_id": entity_id,
        "recipient_role": recipient_role, "recipient_user": recipient_user,
        "type": notif_type, "title": title, "body": body, "link": link,
        "severity": severity, "ref": ref, "dedupe_key": dedupe_key,
        "read": False, "created_at": now_iso(),
        "action_type": action_type, "action_id": action_id, "action_role": action_role,
        "doc_type": doc_type, "doc_id": doc_id,
    }
    if warehouse_id:   # G3-A — kabar pekerjaan gudang: petugas gudang itu menerimanya walau PT-nya bukan penugasannya
        doc["warehouse_id"] = warehouse_id
    await db.notifications.insert_one(doc)
    clean = safe_doc(doc)
    try:  # DS-T5 — sinyal "data seketika" lonceng (spec §5.2-2, §11-6); best-effort, tidak menggagalkan notifikasi.
        from services.live_bus import bus
        bus.publish(["notifications"], entity_ids=[entity_id] if entity_id else (), exact=bool(entity_id),
                    user_ids=[recipient_user] if recipient_user else (), rule=1 if entity_id else 4)
    except Exception as exc:  # noqa: BLE001
        logger.warning("[create_notification] sinyal live gagal diabaikan: %s", exc)
    # R6.5 — kanal WhatsApp (best-effort; TIDAK pernah menggagalkan pembuatan notifikasi).
    try:
        from services import wa_alert_service
        await wa_alert_service.push_notification(clean)
    except Exception as exc:  # noqa: BLE001
        logger.warning("[create_notification] efek samping gagal diabaikan: %s", exc)  # KN-C10
    # Web Push (PWA HP) — best-effort, audiens sama dengan lonceng.
    try:
        from services import web_push_service
        await web_push_service.push_notification(clean)
    except Exception as exc:  # noqa: BLE001
        logger.warning("[create_notification] web push gagal diabaikan: %s", exc)
    return clean


async def resolve_action(action_type: str, action_id: str, *, outcome: str = "",
                         actor: str = "", kecuali_ref: str = "") -> int:
    """Tutup notifikasi AKSI yang permintaannya sudah diputus.

    MASALAH YANG DISELESAIKAN: notifikasi "menunggu persetujuan" tetap menyala di
    lonceng walaupun dokumennya sudah disetujui/ditolak. Penerima mengklik tombol
    aksi yang PASTI gagal — bentuk lain dari tombol palsu, dan membuat pengguna
    tidak lagi percaya pada lonceng.

    Notifikasi TIDAK dihapus (jejak audit tetap utuh): ditandai `read` + diberi
    `resolved_at`/`resolution` sehingga aksi inline hilang tetapi riwayat tetap
    bisa dibaca. Aman dipanggil berkali-kali (idempotent) dan tidak pernah
    menggagalkan alur pemanggilnya.

    `kecuali_ref` (G2-B) — notifikasi ber-`ref` ini (tanpa akhiran `#<akun>`) tidak ikut ditutup.
    """
    if not action_type or not action_id:
        return 0
    lewati = {"ref": {"$not": re.compile(f"^{re.escape(kecuali_ref)}(#|$)")}} if kecuali_ref else {}
    return await tutup_kabar({"action_type": action_type, "action_id": action_id, **lewati}, outcome=outcome, actor=actor)


async def tutup_kabar(saring: Dict[str, Any], *, outcome: str = "", actor: str = "") -> int:
    """Tandai selesai semua kabar `saring` yang belum selesai: tetap terbaca di riwayat, tidak lagi menunggu. Aman diulang. → banyaknya."""
    try:
        res = await db.notifications.update_many(
            {**saring, "resolved_at": {"$exists": False}},
            {"$set": {"read": True, "read_at": now_iso(), "resolved_at": now_iso(),
                      "resolution": (outcome or "selesai")[:120], "resolved_by": actor}},
        )
        return int(res.modified_count or 0)
    except Exception:  # noqa: BLE001
        return 0


async def notify_po_awaiting_approval(po: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """Depth #3 — notifikasi ke role approver saat PO masuk waiting_approval.

    Ditujukan ke `required_approval_role` (mis. manager). Dedupe via ref po_appr:<id>.
    Menyertakan alasan deviasi harga bila ada + aksi approve inline.
    """
    role = po.get("required_approval_role") or "manager"
    dev = po.get("price_deviation") or {}
    # G2-D — angka yang sama dengan layar Persetujuan Pembelian: yang dibayar, termasuk PPN bila ada.
    nilai = rupiah(total_dokumen(po)) + (" termasuk PPN" if float(po.get("ppn_amount") or 0) > 0 else "")
    extra = ""
    if dev.get("flagged"):
        extra = f" Harga di atas price-list (+{dev.get('max_deviation_pct')}%)."
    return await create_notification(
        notif_type="po_approval", ref=f"po_appr:{po.get('id', '')}",
        title=f"PO menunggu persetujuan: {po.get('po_number', '')}",
        body=(f"{po.get('supplier_name', '')} · {nilai}.{extra} "
              f"Perlu persetujuan {role}."),
        severity="warning" if dev.get("flagged") else "info",
        link="purchase-approval", entity_id=po.get("entity_id"), recipient_role=role,
        action_type="po_approve", action_id=po.get("id", ""), action_role=role,
    )


#: Barang menipis yang diberi pemberitahuan sendiri-sendiri; selebihnya satu pemberitahuan ringkasan (G5-D). Di data besar
#: puluhan ribu barang berada di bawah ambang: satu pesan per barang menenggelamkan seluruh kotak masuk.
MENIPIS_SATUAN = 30


async def _barang_menipis(bawaan_qty: float) -> List[Tuple[Dict[str, Any], float, float]]:
    """SEMUA barang aktif yang tersedianya di bawah ambang → [(barang, tersedia, ambang)], yang paling perlu lebih dulu:
    ambangnya diisi sendiri, lalu yang pernah punya stok, lalu yang paling jauh di bawah ambang.
    G5-D — stok dijumlah sekaligus di database; dulu hanya 300 barang pertama yang diperiksa, satu kueri per barang.
    PP-17 — "tersedia" = angka yang sama dengan layar stok, bukan saldo mentah."""
    from services.stock_availability import available_by_product
    from services.titik_pesan import DIBELI_ULANG
    stok = await available_by_product()
    out = []
    async for p in db.products.find({"status": "active", **DIBELI_ULANG}, {
            "_id": 0, "id": 1, "name": 1, "base_unit": 1, "reorder_point": 1, "entity_id": 1}):
        ambang = float(p.get("reorder_point") or 0) or bawaan_qty
        tersedia = stok.get(p["id"], 0.0)
        if tersedia < ambang:
            out.append((p, tersedia, ambang))
    out.sort(key=lambda x: (not x[0].get("reorder_point"), x[0]["id"] not in stok, x[1] / x[2]))
    return out


async def generate_system_notifications() -> int:
    """Pindai kondisi nyata sistem & buat notifikasi. Return jumlah yang dibuat.

    FASE N — alamat tiap peristiwa diturunkan dari WEWENANG, bukan disiarkan ke
    `recipient_role="all"`. Terukur sebelum fase ini: 9 dari 11 notifikasi ber-alamat
    "all" berasal dari fungsi ini (semuanya `low_stock`), sehingga Finance & Sales
    membuka kotaknya dan menemukan sembilan pesan stok kain. Lihat
    `services/notification_audience.py` untuk alasan lengkap.
    """
    from services.config_resolver import value_of

    created = 0

    # 1) Stok menipis — ambang batas per produk (`reorder_point`, konfigurasi NYATA
    #    di master produk); fallback ke ambang default bila produk belum diatur.
    #    ALAMAT (FASE N): pemegang `purchase_order.create` — karena pertanyaannya
    #    "siapa yang bisa BERTINDAK atas pesan ini?" — plus divisi tambahan bila
    #    pemilik mengisinya (`notif.low_stock_division`, bawaan kosong).
    from services.nilai_pengaturan import nilai
    division = str(await value_of("notif.low_stock_division", {"entity_id": ""}) or "").strip()
    bawaan_qty = float(await nilai("inventory.low_stock_default_qty"))   # KF-T7 — barang tanpa titik pesan ulang
    # G1-I (X1-12) — Barang BS tidak pernah dibeli ulang, jadi tidak diperingatkan
    kurang = await _barang_menipis(bawaan_qty)
    for product, tersedia, threshold in kurang[:MENIPIS_SATUAN]:
        notes = await create_addressed(
            permission=("purchase_order", "create"), division=division,
            notif_type="low_stock", ref=f"low_stock:{product['id']}",
            title=f"Stok menipis: {product['name']}",
            body=(f"Available {tersedia:.0f} "
                  f"{product.get('base_unit', 'meter')} (< ambang {threshold:.0f}). "
                  f"Pertimbangkan buat PO ulang."),
            severity="warning", link="reorder", entity_id=product.get("entity_id"),
            dedupe_scope="day",
        )
        created += len(notes)
    if len(kurang) > MENIPIS_SATUAN:
        sisa = f"{len(kurang) - MENIPIS_SATUAN:,}".replace(",", ".")
        created += len(await create_addressed(
            permission=("purchase_order", "create"), division=division, notif_type="low_stock", ref="low_stock:ringkasan",
            title=f"Stok menipis: {sisa} barang lain", body="Daftar lengkapnya ada di Saran Pesan Ulang.",
            severity="warning", link="reorder", entity_id=None, dedupe_scope="day"))

    # 2) Reservasi mendekati kedaluwarsa (<= `notif.reservation_expiry_warn_hours`, bawaan 24 jam) dari sales_orders
    #    ALAMAT: yang boleh MENGONFIRMASI pesanan (`order.confirm`) + sales pemegang
    #    akunnya. Dulu "all" — padahal gudang & finance tak bisa berbuat apa pun.
    jam_ingat = int(await nilai("notif.reservation_expiry_warn_hours"))
    sekarang = datetime.now(timezone.utc)
    soon = (sekarang + timedelta(hours=jam_ingat)).isoformat()
    from services import masa_tahan
    from services.inventory_service import EXPIRABLE_SO_STATUSES
    orders = await db.sales_orders.find(
        # LB-T5 — hanya status yang memang dikedaluwarsakan penyapu cadangan (`inventory_service.EXPIRABLE_SO_STATUSES`).
        # Dulu (KN-D13) `approved`/`waiting_stock` ikut diperingatkan "pesanan gugur" padahal tidak pernah gugur karena
        # cadangan (FIX-3b / K-B2b-12); pesanan `approved` yang wajib bayar dulu kini diingatkan batas BAYAR-nya (2b).
        {"status": {"$in": list(EXPIRABLE_SO_STATUSES)},
         "reservation_expires_at": {"$lte": soon}}, {"_id": 0}
    ).to_list(200)
    # LB-T5 — pesanan yang laporan bayarnya masih menunggu Finance tidak gugur (penyapu menahannya): tanpa pengingat.
    from services import payment_report_service as _prs
    _dilapor = await _prs.laporan_tertunda([o["id"] for o in orders])
    orders = [o for o in orders if o["id"] not in _dilapor]
    from services.analytics_time import WIB

    def _wib(iso: Any) -> str:
        try:
            return datetime.fromisoformat(str(iso).replace("Z", "+00:00")).astimezone(WIB).strftime("%d/%m %H:%M WIB")
        except (TypeError, ValueError):
            return ""
    for order in orders:
        # Trial 22 Okt (E10) — pengingat H-1 juga ke sales pemilik (dulu `assigned_sales_id` yang tak pernah diisi) dan,
        # bila masih ada keputusan Manajer yang ditunggu, ke pemegang `order.approve`: merekalah yang menahan pesanan.
        waiting_mgr = masa_tahan.menunggu(order)
        # PP-28 (C32) — yang menunggu manajer tidak gugur: barangnya lepas dan pesanannya menjadi Pending. Yang batasnya belum ikut
        # tertulis (pesanan lama) dilewati, penyapu menggesernya.
        if waiting_mgr and (await masa_tahan.batas_menunggu(order)).isoformat() > soon:
            continue
        nasib = ("menunggu keputusan Manajer" if waiting_mgr else "belum diperiksa & dilepas Admin Sales")
        kw = dict(notif_type="reservation_expiring", ref=f"resv:{order['id']}",
                  title=f"Keep segera habis: {order.get('number', '')}",
                  body=(f"{order.get('number', '')} ({order.get('customer_name', '')}) {nasib}. Barangnya ditahan sampai "
                        f"{_wib(order.get('reservation_expires_at')) or f'≤ {jam_ingat} jam'}. " + (
                            "Lewat dari itu barangnya dilepas, tetapi pesanannya tetap ada sebagai Pending dan bisa dipesan ulang." if waiting_mgr else
                            "Lewat dari itu pesanan gugur dan barangnya dilepas. Bisa diperpanjang di Keep & Pending.")),
                  severity="warning", link="orders", entity_id=order.get("entity_id"), dedupe_scope="day")   # sekali per hari, dibaca atau belum
        sales_user = order.get("sales_id") or order.get("assigned_sales_id") or ""
        notes = await create_addressed(permission=("order", "confirm"), also_users=(sales_user,), **kw)
        if waiting_mgr:
            notes += await create_addressed(permission=("order", "approve"), **kw)
        created += len(notes)

    # 2b) LB-T5 — batas BAYAR segera habis (pesanan wajib bayar dulu yang tertahan, `pay_hold.due_at` dalam jendela yang
    #     sama, belum lewat). ALAMAT: penanggung jawab tagih + co-sales (G2-B, `penanggung_tagih`) + pemegang
    #     `order.confirm`. Pesanan yang laporan
    #     bayarnya masih menunggu Finance dilewati — ia tidak gugur (§7-2). Satu pengingat per pesanan per orang
    #     (`ever`): job pindai berjalan tiap beberapa jam, dan batas bayar satu tahan tidak pernah berubah.
    created += await _notify_pay_due_soon(sekarang.isoformat(), soon)

    # 3) Order menunggu persetujuan (actionable, dari sales_orders)
    #    ALAMAT: pemegang `order.approve` — orang yang tombolnya memang ada.
    pending = await db.sales_orders.find({"status": "waiting_approval"}, {"_id": 0}).to_list(200)
    for order in pending:
        notes = await create_addressed(
            permission=("order", "approve"),
            notif_type="order_approval", ref=f"appr:{order['id']}",
            title=f"Order menunggu persetujuan: {order.get('number', '')}",
            body=(f"{order.get('customer_name', '')} · {rupiah(float(order.get('total_amount', 0)))}. "
                  f"Memerlukan persetujuan manajer."),
            severity="info", link="orders", entity_id=order.get("entity_id"),
        )
        created += len(notes)

    # 4) Order split antar gudang (informasi fulfillment)
    #    ALAMAT: yang mengerjakan barangnya — pemegang `wms.dispatch`.
    splits = await db.sales_orders.find(
        {"is_split_warehouse": True, "status": {"$nin": ["cancelled", "expired", "done"]}}, {"_id": 0}
    ).to_list(200)
    for order in splits:
        notes = await create_addressed(
            permission=("wms", "dispatch"),
            notif_type="order_split", ref=f"split:{order['id']}",
            title=f"Order split antar gudang: {order.get('number', '')}",
            body=(f"Order {order.get('number', '')} dipenuhi dari beberapa gudang. "
                  f"Koordinasikan pengiriman gabungan."),
            severity="info", link="operations", entity_id=order.get("entity_id"),
        )
        created += len(notes)

    # 5) PO menunggu persetujuan (Depth #3 — approver notification, deduped)
    pending_po = await db.purchase_orders.find(
        {"status": "waiting_approval"}, {"_id": 0}).to_list(200)
    for po in pending_po:
        note = await notify_po_awaiting_approval(po)
        if note:
            created += 1

    # 6) FASE N — TAHAP PO MACET. Papan PO per Lini (FASE P) sudah menampilkan progres
    #    tahap, tetapi tidak ada yang MEMBERI TAHU ketika satu tahap berhenti bergerak;
    #    selama ini kemacetan hanya terlihat oleh orang yang kebetulan membuka papannya.
    #    Ambang hari datang dari config (`notif.po_stage_stuck_days`), bukan angka di kode.
    created += await _notify_stuck_po_stages()

    # 7) FASE N — PO CUSTOM MENUNGGU KEPUTUSAN (`special_orders`).
    #    Endpoint pembuatannya sudah memberi tahu (routers/special_orders.py), tetapi
    #    itu hanya berlaku untuk dokumen yang lahir SESUDAH FASE N. Dokumen yang sudah
    #    menunggu sebelum itu — termasuk seluruh data demo (terukur: 3 dokumen, 0
    #    notifikasi) — tidak akan pernah punya penerima, dan justru dokumen inilah yang
    #    paling mahal bila terlambat (kain dipesan khusus, tak bisa dijual ke orang lain).
    #    Job ini menutupnya dari sisi KEADAAN (bukan kejadian): apa pun asal dokumennya,
    #    selama statusnya masih menunggu keputusan, pemegang wewenangnya diberi tahu.
    created += await _notify_pending_special_orders()

    return created


async def kabari_lepas_menunggu(order: Dict[str, Any], perbuatan: str) -> int:
    """PP-28 (C32) — batas menunggu manajer lewat dan rollnya sudah lepas: sales pesanan, pemegang `order.confirm`, dan penyetujunya tahu
    pesanannya masih ada. Sekali per pelepasan (`perbuatan`), juga bila diteruskan sesudah server mati."""
    nomor = order.get("number") or ""
    kw = dict(notif_type="reservation_expiring", ref=f"lepas_tunggu:{perbuatan}", severity="warning", dedupe_scope="ever",
              title=f"Barang {nomor} dilepas, menunggu keputusan manajer",
              body=(f"{nomor} ({order.get('customer_name', '')}) belum diputus manajer sampai batas tahannya, jadi barangnya bisa dijual ke pesanan "
                    "lain. Pesanannya tetap ada sebagai Pending: keputusannya masih bisa diberikan, dan barangnya ditahan lagi dengan Pesan ulang "
                    "barangnya di rincian pesanan."),
              link="orders", entity_id=order.get("entity_id"), doc_type="sales_order", doc_id=order.get("id") or "")
    notes = await create_addressed(permission=("order", "confirm"), also_users=(order.get("sales_id") or "",), **kw)
    return len(notes + await create_addressed(permission=("order", "approve"), **kw))


#: LB-T5 — jenis notifikasi batas bayar (rancangan Lapor Bayar §5.3).
PAY_DUE_SOON_TYPE = "pay_due_soon"
PAY_OVERDUE_PENDING_TYPE = "lapor_bayar_lewat_batas"


def _jam_wib(iso: Any) -> str:
    """'2026-11-27T03:00:00+00:00' → '27/11 10:00 WIB'; kosong bila tidak terbaca."""
    from services.analytics_time import WIB
    try:
        return datetime.fromisoformat(str(iso).replace("Z", "+00:00")).astimezone(WIB).strftime("%d/%m %H:%M WIB")
    except (TypeError, ValueError):
        return ""


async def _notify_pay_due_soon(now_iso_: str, soon_iso: str) -> int:
    """LB-T5 — pengingat H-1 `pay_due_soon`: pesanan `approved` ber-`pay_hold` yang batas bayarnya jatuh dalam
    (sekarang, sekarang + `notif.reservation_expiry_warn_hours`], tanpa laporan bayar menunggu. Ke sales pemilik +
    pemegang `order.confirm` (per orang), sekali per pesanan (`dedupe_scope="ever"`). → jumlah notifikasi dibuat."""
    from services import dispatch_payment_gate as gate
    from services import pay_hold_service as phs
    from services import payment_report_service as prs
    orders = await db.sales_orders.find(
        {"status": "approved", "pay_hold.due_at": {"$gt": now_iso_, "$lte": soon_iso}}, {"_id": 0}).to_list(200)
    from services.penanggung_tagih import penerima_kabar_aman   # G2-B (DP-02/03) — penanggung jawab tagih + co-sales
    dilapor = await prs.laporan_tertunda([o["id"] for o in orders])
    created = 0
    for order in orders:
        # G2-fix (tinjauan akhir uang M-4) — satu pesanan yang galat tidak menghentikan pengingat pesanan berikutnya.
        try:
            # hanya pesanan yang BENAR-BENAR gugur saat batas lewat (nasib penyapu yang sama): bukan yang laporannya
            # menunggu, yang sudah terbayar / tidak lagi wajib bayar, atau yang uangnya tercatat menunggu cocok mutasi
            if order["id"] in dilapor or await phs.nasib_lewat_batas(order) != phs.NASIB_KEDALUWARSA:
                continue
            st = await gate.evaluate(order)
            nomor = order.get("number", "")
            batas = _jam_wib((order.get("pay_hold") or {}).get("due_at"))
            notes = await create_addressed(
                permission=("order", "confirm"),
                also_users=tuple(await penerima_kabar_aman(order)) or (order.get("sales_id") or
                                                                       order.get("assigned_sales_id") or "",),
                notif_type=PAY_DUE_SOON_TYPE, ref=f"paydue:{order['id']}", dedupe_scope="ever",
                title=f"Batas bayar segera habis: {nomor}",
                body=(f"{nomor} ({order.get('customer_name', '')}) belum dibayar {_rupiah_aman(st.get('shortfall'))}. "
                      f"Batas bayar {batas} — lewat batas tanpa laporan bayar, pesanan gugur dan stok dilepas. Lapor "
                      "bayar di rincian pesanan."),
                severity="warning", link=f"/?view=orders&id={order['id']}", entity_id=order.get("entity_id"))
            created += len(notes)
        except Exception as exc:  # noqa: BLE001
            logger.warning("[pay_due_soon] pengingat %s gagal: %s", order.get("number") or order.get("id"), exc)
    return created


async def notify_pay_overdue_pending(order: Dict[str, Any], *, sebab: str, batas_iso: str = "",
                                     report_numbers: Optional[List[str]] = None) -> List[Dict[str, Any]]:
    """LB-T5 (§5.3, §7-2) — SATU penyusun `lapor_bayar_lewat_batas`: pesanan sudah lewat batas (bayar atau masa booking
    stok) tetapi TIDAK dikedaluwarsakan penyapu karena pembayarannya menunggu dicek Finance — `sebab="laporan"` (laporan
    bayar `menunggu`/`memproses`), `"cek_bank"` (dasar `terverifikasi`, uang tercatat cukup, belum cocok mutasi
    bank), atau `"tunggu_setor"` (G1-A — uang tercatat cukup, sebagian tunai titipan sales yang belum disetor). Ke
    pemegang `payment_report.decide` di PT pesanan (per orang), satu per pesanan per hari (`dedupe_scope="day"`;
    penyapu berjalan tiap 30 menit). `tunggu_setor` (perbaikan putaran 1 G1-A) — ke orang yang bisa bertindak: penerima
    setoran (`cash_holding.approve`, `routers/cash_holdings.py` terima setoran) dan sales pemegang tunainya. `tunggu_cair` (PP-28) = giro
    yang belum cair."""
    nomor = order.get("number") or order.get("id") or ""
    pelanggan = order.get("customer_name") or "-"
    jam = _jam_wib(batas_iso)
    jenis_batas = "Batas bayar" if order.get("status") == "approved" else "Masa booking stok"
    lewat = f"{jenis_batas} {jam} sudah lewat" if jam else f"{jenis_batas} sudah lewat"
    if sebab == "cek_bank":
        title = f"Lewat batas bayar, menunggu cocok mutasi bank — {nomor}"
        body = (f"{pelanggan} — {lewat}. Pembayaran sudah tercatat tetapi belum cocok dengan mutasi bank; pesanan tidak "
                "dikedaluwarsakan. Cocokkan di Rekonsiliasi Bank.")
    elif sebab == "tunggu_setor":   # G1-A (10-CC-01) — tunai titipan sales belum disetor
        title = f"Lewat batas bayar, tunai belum disetor — {nomor}"
        body = (f"{pelanggan} — {lewat}. Pelanggan sudah membayar tunai, tetapi uangnya masih di tangan sales (belum "
                "disetor); pesanan tidak dikedaluwarsakan. Terima setorannya di Kas & Bank › Titipan Sales.")
    elif sebab == "tunggu_cair":   # PP-28 (C19) — gironya sudah diterima, belum cair
        title = f"Lewat batas bayar, menunggu giro cair: {nomor}"
        body = (f"{pelanggan}. {lewat}. Gironya sudah diterima tetapi belum cair, jadi pesanannya tidak digugurkan dan belum dilepas ke "
                "gudang. Cocokkan mutasinya di Rekonsiliasi Bank bila sudah cair, atau beri izin kirim tanpa lunas dengan alasan.")
    else:
        daftar = ", ".join(n for n in (report_numbers or []) if n) or "laporan bayar"
        title = f"Lapor bayar menunggu melewati batas — {nomor}"
        body = (f"{pelanggan} — {lewat}, tetapi {daftar} masih menunggu dicek Finance. Pesanan tidak dikedaluwarsakan "
                "sampai laporannya diputus.")
    izin, pemegang = ("payment_report", "decide"), ()
    if sebab == "tunggu_setor":
        from services import cash_holding_service as _cth
        izin, pemegang = ("cash_holding", "approve"), tuple(await _cth.pemegang_titipan_pesanan(order))
    return await create_addressed(
        permission=izin, also_users=pemegang, notif_type=PAY_OVERDUE_PENDING_TYPE,
        ref=f"lapor_lewat:{order.get('id', '')}", dedupe_scope="day", title=title, body=body[:400],
        severity="warning", link=f"/?view=orders&id={order.get('id', '')}", entity_id=order.get("entity_id") or None)


#: F1 — kwitansi otomatis dari mutasi bank (rancangan `2026-11-27-kwitansi-otomatis-mutasi` §5.8).
BAYAR_MASUK_MUTASI_TYPE = "bayar_masuk_mutasi"
RINGKASAN_MUTASI_TYPE = "ringkasan_mutasi_otomatis"
#: Keadaan pesanan sesudah kwitansi otomatis → akhir kalimat notifikasi sales.
KEADAAN_SESUDAH_MUTASI = {
    "dilepas": "pesanan dilepas ke gudang",
    "admin": "pesanan menunggu Admin Sales",
    "tertahan": "pesanan masih tertahan bayar",
}


async def notify_bayar_masuk_mutasi(order: Dict[str, Any], *, amount: float, receipt_number: str, keadaan: str,
                                    line_id: str) -> List[Dict[str, Any]]:
    """F1 (§5.8) — SATU penyusun `bayar_masuk_mutasi`: pembayaran pesanan yang SEDANG tertahan bayar masuk lewat mutasi
    bank dan menjadi kwitansi otomatis. Ke sales pemilik pesanan (per orang), sekali per baris mutasi
    (`dedupe_scope="ever"`). `keadaan` ∈ `KEADAAN_SESUDAH_MUTASI` (dilepas ke gudang / menunggu Admin Sales / masih
    tertahan). Pesanan yang tidak tertahan tidak diberi tahu (pemanggil yang memutuskan)."""
    # G2-B (10-DP-02/03; M2, O1-6) — penanggung jawab tagih + co-sales (dulu `sales_id` pesanan saja)
    from services.penanggung_tagih import penerima_kabar_aman   # G2-fix — galat baca → penerima lama
    sales = tuple(await penerima_kabar_aman(order)) or tuple(
        dict.fromkeys(x for x in (order.get("sales_id"), order.get("assigned_sales_id")) if x))
    if not sales:
        return []
    nomor = order.get("number") or order.get("id") or ""
    akhir = KEADAAN_SESUDAH_MUTASI.get(keadaan, KEADAAN_SESUDAH_MUTASI["admin"])
    return await create_addressed(
        also_users=sales, notif_type=BAYAR_MASUK_MUTASI_TYPE, ref=f"f1_bayar:{line_id}", dedupe_scope="ever",
        title=f"Pembayaran masuk — {nomor}",
        body=(f"Pembayaran {nomor} {_rupiah_aman(amount)} masuk lewat mutasi bank (kwitansi {receipt_number}); "
              f"{akhir}"),
        severity="info", link=f"/?view=orders&id={order.get('id', '')}", entity_id=order.get("entity_id") or None)


async def notify_ringkasan_mutasi_otomatis(*, entity_id: str, rekening: str, import_batch: str, jumlah: int,
                                           nilai: float, kartu: int) -> List[Dict[str, Any]]:
    """F1 (§5.8) — SATU penyusun `ringkasan_mutasi_otomatis`: satu notifikasi per impor mutasi ke pemegang
    `payment_report.decide` di PT baris (per orang, sekali per batch impor). Tidak dikirim bila keduanya 0."""
    if not jumlah and not kartu:
        return []
    kalimat = (f"Impor mutasi {rekening}: {jumlah} kwitansi otomatis ({_rupiah_aman(nilai)}), {kartu} mutasi berkode "
               "perlu dicek")
    body = kalimat + (". Lihat antrean \"Mutasi berkode perlu dicek\" di Meja Keuangan." if kartu else ".")
    return await create_addressed(
        permission=("payment_report", "decide"), notif_type=RINGKASAN_MUTASI_TYPE, ref=f"f1_impor:{import_batch}",
        dedupe_scope="ever", title=f"Impor mutasi {rekening}", body=body[:400],
        severity="warning" if kartu else "info", link="/?view=finance-desk", entity_id=entity_id or None)


#: KB-2 Tugas 3 (C6) — pengajuan kas keluar manual (`cash_out_requests`). Dokumen: `cash_out_request`, id = awalan `ref`
#: (diajukan: `ref = <id>#<penerima>`; diputus: `ref = <id>:<status>#<penerima>`).
KAS_KELUAR_DIAJUKAN_TYPE = "kas_keluar_diajukan"
KAS_KELUAR_DIPUTUS_TYPE = "kas_keluar_diputus"
KAS_KELUAR_LINK = "/?view=cash-management"
_KAS_KELUAR_HASIL = {"disetujui": "disetujui", "ditolak": "ditolak", "dibatalkan": "dibatalkan"}


async def notify_kas_keluar_diajukan(req: Dict[str, Any]) -> List[Dict[str, Any]]:
    """KB-2 T3 (§5.2) — SATU penyusun `kas_keluar_diajukan`: pengajuan kas keluar manual BARU → pemegang `cash.approve` di
    PT pengajuan (per orang; pengaju dikecualikan; tanpa siaran peran), sekali per pengajuan per orang."""
    pengaju = req.get("pengaju") or {}
    nomor = req.get("number") or req.get("id") or ""
    return await create_addressed(
        permission=("cash", "approve"), exclude_users=(pengaju.get("id") or "",),
        notif_type=KAS_KELUAR_DIAJUKAN_TYPE, ref=str(req.get("id") or ""), dedupe_scope="ever",
        title=f"Kas keluar menunggu persetujuan — {nomor}",
        body=(f"{pengaju.get('name') or 'Seseorang'} mengajukan kas keluar {_rupiah_aman(req.get('amount'))}"
              + (f" ({req['category']})" if req.get("category") else "")
              + f" — {nomor}. Perlu disetujui orang lain.")[:400],
        severity="info", link=KAS_KELUAR_LINK, entity_id=req.get("entity_id") or None)


async def notify_kas_keluar_diputus(req: Dict[str, Any], *, hasil: str, oleh: Dict[str, Any], alasan: str = "",
                                    kas_number: str = "") -> List[Dict[str, Any]]:
    """KB-2 T3 (§5.2) — SATU penyusun `kas_keluar_diputus`: pengajuan disetujui / ditolak / dibatalkan → pengaju (satu
    orang). Putusan oleh pengaju sendiri (batal) tidak memberi tahu dirinya. Ditolak/dibatalkan membawa alasannya."""
    pengaju = req.get("pengaju") or {}
    uid = pengaju.get("id") or ""
    kata = _KAS_KELUAR_HASIL.get(hasil)
    if not uid or not kata or uid == (oleh or {}).get("id"):
        return []
    nomor = req.get("number") or req.get("id") or ""
    body = f"Pengajuan kas keluar {nomor} ({_rupiah_aman(req.get('amount'))}) {kata} oleh {(oleh or {}).get('name') or '—'}."
    if hasil == "disetujui" and kas_number:
        body += f" Kas {kas_number} tercatat."
    if hasil != "disetujui" and (alasan or "").strip():
        body += f" Alasan: {alasan.strip()}"
    return await create_addressed(
        also_users=(uid,), notif_type=KAS_KELUAR_DIPUTUS_TYPE, ref=f"{req.get('id', '')}:{hasil}", dedupe_scope="ever",
        title=f"Kas keluar {kata} — {nomor}", body=body[:400],
        severity="warning" if hasil == "ditolak" else "info", link=KAS_KELUAR_LINK,
        entity_id=req.get("entity_id") or None)


#: Kas & Bank 3 (C3) — opname kas (`cash_counts`). Dokumen: `cash_count`, id = awalan `ref` (menunggu: `ref = <id>#<penerima>`;
#: diputus: `ref = <id>:<disetujui|ditolak|dibatalkan>#<penerima>`).
OPNAME_MENUNGGU_TYPE = "opname_kas_menunggu"
OPNAME_DIPUTUS_TYPE = "opname_kas_diputus"
OPNAME_LINK = "/?view=cash-counts"
#: Tinjauan akhir KB3 Important 2 — putusan yang dibatalkan (Batal opname) juga diberitahukan ke penghitung.
_OPNAME_HASIL = {"disetujui": "disetujui", "ditolak": "ditolak", "dibatalkan": "dibatalkan"}


async def notify_setoran_dibatalkan(dep: Dict[str, Any], *, oleh: str, alasan: str) -> Optional[Dict[str, Any]]:
    """PP-41 — penerimaan setoran dibatalkan → pemegangnya: uangnya kembali tercatat ia pegang. Sekali per setoran."""
    if not dep.get("holder_user_id"):
        return None
    nomor = dep.get("number") or dep.get("id") or ""
    return await create_notification(
        notif_type="setoran_dibatalkan", ref=str(dep.get("id") or ""), dedupe_scope="ever", recipient_role="", recipient_user=dep["holder_user_id"],
        title=f"Penerimaan setoran {nomor} dibatalkan",
        body=f"{_rupiah_aman(dep.get('amount'))} kembali tercatat Anda pegang dan perlu disetor lagi. Dibatalkan {oleh}: {alasan}"[:400],
        severity="warning", link="cash-holdings", entity_id=dep.get("entity_id") or None)


async def notify_opname_selisih_menunggu(doc: Dict[str, Any]) -> List[Dict[str, Any]]:
    """KB-3 T3 (§5.3) — SATU penyusun `opname_kas_menunggu`: opname kas BERSELISIH → pemegang `cash.approve` di PT opname
    (per orang; penghitung dikecualikan; tanpa siaran peran), sekali per opname per orang."""
    penghitung = doc.get("penghitung") or {}
    nomor = doc.get("number") or doc.get("id") or ""
    arah = "lebih" if float(doc.get("selisih") or 0) > 0 else "kurang"
    return await create_addressed(
        permission=("cash", "approve"), exclude_users=(penghitung.get("id") or "",),
        notif_type=OPNAME_MENUNGGU_TYPE, ref=str(doc.get("id") or ""), dedupe_scope="ever",
        title=f"Selisih opname kas menunggu keputusan — {nomor}",
        body=(f"{penghitung.get('name') or 'Seseorang'} menghitung {doc.get('account_name') or 'rekening tunai'}: uang "
              f"fisik {arah} {_rupiah_aman(doc.get('selisih_nominal'))} dari saldo buku — {nomor}. Perlu diputuskan "
              "orang lain (selisih kas atau piutang karyawan).")[:400],
        severity="warning", link=OPNAME_LINK, entity_id=doc.get("entity_id") or None)


async def notify_opname_diputus(doc: Dict[str, Any], *, hasil: str, oleh: Dict[str, Any], alasan: str = "",
                                kas_number: str = "") -> List[Dict[str, Any]]:
    """KB-3 T3 (§5.3) — SATU penyusun `opname_kas_diputus`: selisih opname disetujui / ditolak / dibatalkan (Batal
    opname, tinjauan akhir) → penghitung (satu orang). Putusan oleh penghitung sendiri tidak memberi tahu dirinya.
    Ditolak dan dibatalkan membawa alasannya (hitung ulang)."""
    penghitung = doc.get("penghitung") or {}
    uid = penghitung.get("id") or ""
    kata = _OPNAME_HASIL.get(hasil)
    if not uid or not kata or uid == (oleh or {}).get("id"):
        return []
    nomor = doc.get("number") or doc.get("id") or ""
    oleh_nama = (oleh or {}).get("name") or "—"
    teks = (alasan or "").strip()
    if hasil == "dibatalkan":
        body = (f"Putusan selisih opname kas {nomor} ({_rupiah_aman(doc.get('selisih_nominal'))}) dibatalkan oleh "
                f"{oleh_nama}." + (f" Alasan: {teks}." if teks else "")
                + (f" Kas penyesuaian {kas_number} ikut dibatalkan." if kas_number else "")
                + f" Hitung ulang {doc.get('account_name') or 'rekeningnya'}.")
    else:
        body = f"Selisih opname kas {nomor} ({_rupiah_aman(doc.get('selisih_nominal'))}) {kata} oleh {oleh_nama}."
    if hasil == "disetujui" and kas_number:
        body += f" Kas penyesuaian {kas_number} tercatat."
    if hasil == "ditolak":
        body += (f" Alasan: {teks}." if teks else "") + " Hitung ulang rekeningnya."
    return await create_addressed(
        also_users=(uid,), notif_type=OPNAME_DIPUTUS_TYPE, ref=f"{doc.get('id', '')}:{hasil}", dedupe_scope="ever",
        title=f"Opname kas {kata} — {nomor}", body=body[:400],
        severity="info" if hasil == "disetujui" else "warning", link=OPNAME_LINK,
        entity_id=doc.get("entity_id") or None)


async def notify_pindah_sebagian(n: Dict[str, Any], hidup: List[str]) -> List[Dict[str, Any]]:
    """PINDAH-1 — SATU penyusun `pindah_sebagian`: permintaan pindah gudang beberapa PT yang sebagian pindahannya sudah berjalan dan sisanya tidak
    jadi → pembuatnya, sekali."""
    uid = (n.get("actor") or {}).get("id") or ""
    if not uid:
        return []
    sebab = str((n.get("langkah") or {}).get("urung") or "").rstrip(". ")
    return await create_addressed(
        also_users=(uid,), notif_type="pindah_sebagian", ref=str(n["id"]), dedupe_scope="ever",
        title=f"Pindah gudang jadi sebagian: {', '.join(hidup)}", body=f"Sisanya tidak jadi dibuat: {sebab}. Ajukan lagi sisanya di Pindah Gudang."[:400],
        severity="warning", link="/?view=operations", doc_type="warehouse_transfer", doc_id=n["doc_id"], entity_id=n.get("entity_id") or None)


#: PP-05 — opname gudang yang stoknya disesuaikan di belakang layar. Dokumen: `cycle_count`, `ref = <id sesi>:<hasil>`.
OPNAME_GUDANG_TYPE = "opname_gudang_hasil"


async def notify_opname_gudang(sesi: Dict[str, Any], penerima: Iterable[str], *, hitung_lagi: List[str] = (), pesan: str = "",
                               gagal: bool = False) -> List[Dict[str, Any]]:
    """PP-05 — SATU penyusun `opname_gudang_hasil`: hasil penerapan opname yang tadinya dijawab "masih disesuaikan" → orang yang menekan
    tombolnya. Selesai, ada roll yang harus dihitung lagi, atau gagal beserta sebabnya. Tiap penerapan satu kabar."""
    nama = sesi.get("name") or "opname"
    if str(sesi.get("status") or "").startswith("approved"):
        hasil, judul, tone = "selesai", f"Opname selesai disesuaikan: {nama}", "info"
        isi = f"Stoknya sudah disesuaikan. {pesan}".strip()
    elif hitung_lagi and not gagal:
        hasil, judul, tone = "hitung_lagi", f"{len(hitung_lagi)} roll harus dihitung lagi: {nama}", "warning"
        sebut = ", ".join(hitung_lagi[:10]) + (f", dan {len(hitung_lagi) - 10} lagi" if len(hitung_lagi) > 10 else "")
        isi = f"Berubah sesudah dihitung: {sebut}. Roll lainnya sudah disesuaikan. Opnamenya terbuka lagi: pindai roll itu, lalu kirim dan setujui."
    else:
        hasil, judul, tone = "gagal", f"Opname belum selesai disesuaikan: {nama}", "warning"
        sebab = (sesi.get("terhenti") or {}).get("sebab") or "ada gangguan di sistem."
        isi = f"Penyesuaian stoknya belum tuntas. Sebabnya: {sebab} Buka opnamenya dan tekan tombol yang sama lagi untuk menuntaskannya."
    return await create_addressed(
        also_users=tuple(sorted(p for p in penerima if p)), notif_type=OPNAME_GUDANG_TYPE, ref=f"{sesi.get('id', '')}:{hasil}", dedupe=False,
        title=judul[:160], body=isi[:600], severity=tone, link="operations", doc_type="cycle_count", doc_id=str(sesi.get("id") or ""),
        warehouse_id=str(sesi.get("warehouse_id") or ""), entity_id=None if sesi.get("gudang_bersama") else sesi.get("entity_id") or None)


async def notify_opname_dibatalkan(sesi: Dict[str, Any], penerima: Iterable[str], oleh: str, alasan: str) -> List[Dict[str, Any]]:
    """PP-18 (C42, hanya kabar) — opname dibatalkan orang lain → pembuat dan penghitungnya."""
    nama = sesi.get("name") or "opname"
    return await create_addressed(
        also_users=tuple(sorted(p for p in penerima if p)), notif_type=OPNAME_GUDANG_TYPE, ref=f"{sesi.get('id', '')}:dibatalkan",
        title=f"Opname dibatalkan: {nama}"[:160], body=f"{oleh} membatalkannya: {alasan.strip().rstrip('.')}. Stok tidak berubah. Pindaian yang masih tersimpan di HP tidak dipakai."[:600],
        severity="warning", link="operations", doc_type="cycle_count", doc_id=str(sesi.get("id") or ""),
        warehouse_id=str(sesi.get("warehouse_id") or ""), entity_id=None if sesi.get("gudang_bersama") else sesi.get("entity_id") or None)


#: Kas & Bank 4 (C7) — tenggat LPJ uang muka karyawan (`cash_advances`). Dokumen: `cash_advance`, `ref = <id PD>:<h-1|lewat>`
#: (+ `#<penerima>`): satu pemberitahuan per PD per jenis.
LPJ_TENGGAT_TYPE = "lpj_uang_muka_tenggat"
LPJ_TENGGAT_LINK = "/?view=petty-cash"
LPJ_TENGGAT_JENIS = ("h-1", "lewat")


async def notify_lpj_tenggat(pd: Dict[str, Any], jenis: str, *,
                             tenggat: Optional[Dict[str, Any]] = None) -> List[Dict[str, Any]]:
    """KB-4 T2 (§5.2) — SATU penyusun `lpj_uang_muka_tenggat`: LPJ PD cair jatuh tempo besok (`h-1`) atau sudah lewat
    (`lewat`) → PEMBUAT PD, dan (gelombang akhir M14) akun login pemegang bila pemegangnya karyawan yang tertaut akun
    (kunci kanonik: potret `user_id` atau master HR sekarang) — satu pesan per orang, tanpa ganda bila pembuat = pemegang.
    Kalimat menyebut nama pemegang ("uang muka Anda" untuk pemegangnya sendiri). Sekali per PD per jenis per orang
    (`dedupe_scope="ever"`). `tenggat` = hasil `cash_advance_service.tenggat` (dihitung bila kosong)."""
    if jenis not in LPJ_TENGGAT_JENIS:
        raise ValueError(f"Jenis pengingat tenggat LPJ tidak dikenal: {jenis!r}")
    from services import cash_advance_service as cas
    from services.book_date import tanggal_panjang
    uid = (pd or {}).get("created_by_id") or ""
    kunci = await cas.kunci_kanonik(pd or {})
    orang = kunci[2:] if kunci.startswith("u:") else ""
    penerima = list(dict.fromkeys(x for x in (uid, orang) if x))
    if not penerima:
        return []
    t = tenggat or await cas.tenggat(pd) or {}
    if not t.get("jatuh_tempo"):
        return []
    nomor = pd.get("number") or pd.get("id") or ""
    p = cas.pemegang(pd)
    out: List[Dict[str, Any]] = []
    for kepada in penerima:
        # Putaran 1 (M4) — pemegang = penerima → "uang muka Anda", bukan namanya sendiri.
        siapa = "Anda" if orang and orang == kepada else f"yang dipegang {p['nama'] or 'pemegangnya'}"
        awal = f"LPJ {nomor} ({_rupiah_aman(pd.get('total_amount'))}) untuk uang muka {siapa}"
        if jenis == "h-1":
            title = f"LPJ uang muka jatuh tempo besok — {nomor}"
            body = f"{awal} jatuh tempo besok, {tanggal_panjang(t['jatuh_tempo'])}. Ajukan LPJ-nya di Kas Kecil."
        else:
            title = f"LPJ uang muka lewat tenggat — {nomor}"
            body = (f"{awal} lewat tenggat {int(t.get('hari_lewat') or 0)} hari (jatuh tempo "
                    f"{tanggal_panjang(t['jatuh_tempo'])}). Ajukan LPJ-nya segera di Kas Kecil.")
        out += await create_addressed(
            also_users=(kepada,), notif_type=LPJ_TENGGAT_TYPE, ref=f"{pd.get('id', '')}:{jenis}", dedupe_scope="ever",
            title=title, body=body[:400], severity="info" if jenis == "h-1" else "warning", link=LPJ_TENGGAT_LINK,
            entity_id=pd.get("entity_id") or None)
    return out


#: Jenis notifikasi "PO custom menunggu keputusan". Hanya SATU fungsi di seluruh
#: backend yang boleh menyusunnya (dijaga INV-NOTIF-02 aturan K3).
SPECIAL_ORDER_WAITING_TYPE = "special_order_approval"


def _rupiah_aman(value: Any) -> str:
    """`rupiah()` yang tidak bisa menjatuhkan job/endpoint pemanggilnya.

    B4 (2026-08-25): `total_amount` bisa berupa TEKS di dokumen lama/hasil impor
    (mis. `"43.500.000"`). `float()` mentah melempar `ValueError` → job notifikasi
    berhenti di tengah jalan dan sisa dokumennya tak pernah diberitahukan.
    """
    try:
        return rupiah(float(value))
    except (TypeError, ValueError):
        return rupiah(0.0)


async def notify_special_order_waiting(
    so: Dict[str, Any], *, actor_name: str = "",
    dedupe_scope: str = "ever",
) -> List[Dict[str, Any]]:
    """SATU-SATUNYA penyusun pesan "PO custom menunggu keputusan".

    A1 DIBAYAR (2026-08-25): judul/isi/tautan/keparahan dulu diketik di DUA tempat —
    `routers/special_orders.py` (saat dokumen LAHIR) dan `_notify_pending_special_orders`
    (job, saat KEADAAN masih menunggu) — dan keduanya sudah tidak identik (versi
    endpoint menyebut "Diajukan oleh …", versi job tidak). Kelas cacat "dua layar
    bicara beda" yang persis sama dengan `approval_requests` dulu. Sekarang pesannya
    lahir di sini saja; pemanggil hanya memberi dokumen + siapa yang mengajukan.

    Alamatnya BUKAN "manager" yang diketik: peran yang memang diminta rantai
    persetujuan dokumen (`required_approval_role`, bisa Direksi untuk nilai besar) +
    pemegang `order.approve`, supaya tak pernah ada dokumen menunggu tanpa penerima.

    A2 — `dedupe_scope` bawaannya `"ever"`: fungsi ini hanya **MELAHIRKAN** pesan
    SEKALI untuk satu dokumen (dibaca atau belum, ia tidak menagih lagi). PENAGIHAN
    BERULANG harian adalah milik `services/approval_reminder.py` — SATU pemilik
    pengingat. Sebelum ini job memakai `dedupe_scope="day"`, sehingga satu PO custum
    yang menggantung menghasilkan DUA pesan tiap hari dari dua mesin berbeda
    (`special_order_approval` + `approval_backlog`) yang menyebut dokumen yang sama.
    """
    need_role = str(so.get("required_approval_role") or "")
    diajukan = f" Diajukan oleh {actor_name}." if actor_name else ""
    return await create_addressed(
        permission=("order", "approve"),
        roles=((need_role,) if need_role else ()),
        notif_type=SPECIAL_ORDER_WAITING_TYPE,
        ref=f"so_custom_appr:{so.get('id', '')}",
        title=f"PO custom menunggu persetujuan: {so.get('number', '')}",
        body=(f"{so.get('customer_name', '')} · "
              f"{_rupiah_aman(so.get('total_amount'))}.{diajukan} Perlu persetujuan "
              f"{need_role or 'manajer'}."),
        severity="warning", link="special-orders",
        entity_id=so.get("entity_id"), dedupe_scope=dedupe_scope,
    )


async def _notify_pending_special_orders() -> int:
    """Lahirkan pemberitahuan untuk PO custom menunggu yang BELUM punya penerima.

    Dokumen yang sudah menunggu sebelum FASE N — termasuk seluruh data demo — tidak
    akan pernah punya penerima kalau hanya endpoint pembuatannya yang memberi tahu.
    Job ini menutupnya dari sisi KEADAAN. Pesannya disusun `notify_special_order_waiting`
    (satu penyusun) dengan `dedupe_scope="ever"`: sekali lahir, tidak menagih lagi —
    penagihan berulang tetap milik `approval_reminder` (A2 di HANDOFF audit).
    """
    created = 0
    rows = await db.special_orders.find(
        {"status": "pending_approval"},
        {"_id": 0, "id": 1, "number": 1, "entity_id": 1, "customer_name": 1,
         "total_amount": 1, "required_approval_role": 1},
    ).to_list(200)
    for so in rows:
        created += len(await notify_special_order_waiting(so))
    return created


async def _notify_stuck_po_stages() -> int:
    """Beri tahu pemegang wewenang PO bila satu tahap proses berhenti bergerak.

    Ambang: `notif.po_stage_stuck_days` (bawaan 7 hari).

    BENTUK DATA — DIUKUR, bukan ditebak (2026-08-24). Versi pertama fungsi ini membaca
    `started_at` / `done_at` / `label`, dan **ketiganya tidak ada**. Baris
    `stage_progress` yang nyata berisi `stage_code` · `status` · `at` · `note` · `by`
    (3 PO memakainya di data demo). Kalau salah baca, fungsinya tidak error — ia hanya
    **diam selamanya**, kelas cacat termahal di repo ini (bandingkan SPK hasil makloon
    yang lahir nol baris karena `mko_number` dicari sebagai `number`). Nama tahap yang
    dibaca manusia diambil dari MASTER `process_stages`, bukan kode teknisnya.
    """
    from services.config_resolver import value_of

    created = 0
    from config_registry import default_of
    # KF-T3 (KF-10) — ambang dibaca PER PT tiap PO (lapisan PT berlaku), disimpan sementara selama satu putaran job.
    _ambang: Dict[str, tuple] = {}

    async def _ambang_pt(entity_id: str) -> tuple:
        if entity_id not in _ambang:
            try:
                hari = int(float(await value_of("notif.po_stage_stuck_days", {"entity_id": entity_id})
                                 or default_of("notif.po_stage_stuck_days")))
            except (TypeError, ValueError):
                hari = int(default_of("notif.po_stage_stuck_days"))
            hari = max(1, hari)
            _ambang[entity_id] = (hari, (datetime.now(timezone.utc) - timedelta(days=hari)).isoformat())
        return _ambang[entity_id]

    stages = await db.process_stages.find({}, {"_id": 0, "code": 1, "name": 1}).to_list(200)
    label_of = {str(s.get("code")): str(s.get("name") or s.get("code")) for s in stages}

    rows = await db.purchase_orders.find(
        {"stage_progress": {"$exists": True, "$ne": []}},
        {"_id": 0, "id": 1, "po_number": 1, "entity_id": 1, "supplier_name": 1,
         "stage_progress": 1},
    ).to_list(500)
    for po in rows:
        limit_days, batas = await _ambang_pt(str(po.get("entity_id") or ""))
        for st in (po.get("stage_progress") or []):
            if str(st.get("status") or "") != "in_progress":
                continue
            sejak = str(st.get("at") or "")
            if not sejak or sejak > batas:
                continue
            code = str(st.get("stage_code") or "")
            stage_label = label_of.get(code, code or "tahap")
            notes = await create_addressed(
                permission=("purchase_order", "create"),
                notif_type="po_stage_stuck",
                ref=f"po_stuck:{po['id']}:{code}",
                title=f"Tahap PO macet: {po.get('po_number', '')} · {stage_label}",
                body=(f"Tahap '{stage_label}' pada {po.get('po_number', '')} "
                      f"({po.get('supplier_name', '')}) berjalan sejak {sejak[:10]} dan "
                      f"belum selesai — lebih dari {limit_days} hari. "
                      f"Buka PO-nya, bagian Tahap pengerjaan."),
                severity="warning", link="purchase-orders", entity_id=po.get("entity_id"),
                dedupe_scope="day",
            )
            created += len(notes)
    return created


async def notify_cycle_count_hit_reservation(*, product_id: str, warehouse_id: str, entity_id: str,
                                             order_ids: List[str], shortage_qty: float,
                                             session_number: str = "") -> List[Dict[str, Any]]:
    """Opname susut memotong roll yang sudah DIRESERVASI pesanan — sales pemilik pesanan
    (dan peran sales secara umum) harus tahu agar alokasi dicek/dipesankan ulang."""
    out: List[Dict[str, Any]] = []
    prod = await db.products.find_one({"id": product_id}, {"_id": 0, "name": 1, "sku": 1}) or {}
    label = prod.get("name") or prod.get("sku") or product_id
    for oid in order_ids:
        so = await db.sales_orders.find_one({"id": oid}, {"_id": 0, "number": 1, "sales_id": 1,
                                                          "assigned_sales_id": 1, "created_by_id": 1,
                                                          "created_by": 1, "sales_name": 1,
                                                          "entity_id": 1, "customer_name": 1})
        if not so:
            continue
        recipient_user = so.get("sales_id") or so.get("assigned_sales_id") or so.get("created_by_id")
        if not recipient_user:
            # SO lama hanya menyimpan NAMA sales/pembuat — petakan ke akun bila unik.
            nm = so.get("sales_name") or so.get("created_by")
            if nm:
                u = await db.users.find_one({"name": nm, "active": {"$ne": False}}, {"_id": 0, "id": 1})
                recipient_user = (u or {}).get("id")
        n = await create_notification(
            notif_type="cycle_count_reservation_hit",
            ref=f"cc_res:{oid}:{product_id}:{warehouse_id}",
            title=f"Stok reservasi pesanan {so.get('number', oid)} terpangkas opname",
            body=(f"Susut opname {session_number or ''} pada {label} mengambil roll yang sudah "
                  f"direservasi untuk {so.get('customer_name', '') or 'pelanggan'} "
                  f"(susut {shortage_qty:g}). Cek alokasi & hubungi pelanggan bila perlu."),
            severity="warning", link="orders", entity_id=so.get("entity_id") or entity_id,
            # INV-NOTIF-02 — beralamat ke PEMILIK pesanan; peran `sales_admin` hanya bila
            # pemiliknya tak dikenal (bukan siaran ke seluruh sales).
            **({"recipient_user": recipient_user} if recipient_user else {"recipient_role": "sales_admin"}),
            action_type="order_open", action_id=oid, action_role="sales",
        )
        if n:
            out.append(n)
    return out
