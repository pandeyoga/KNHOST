"""FB-02 — Modul Logistik (koleksi `logistics_deliveries`, SCOPED, nomor LG-).

Satu pengiriman mengangkut ≥1 Surat Jalan (`shipments`) satu pesanan/entitas.
Moda: ekspedisi (resi + biaya) · armada sendiri (kendaraan master + sopir) · diambil pelanggan
(kode pickup + identitas pengambil — TANPA alamat kirim, sopir, kendaraan).
Tahapan kirim: prepared → loaded (WAJIB foto muat) → in_transit (posisi) → delivered
(WAJIB foto POD + nama penerima) → completed; loaded/in_transit → failed (alasan).
Tahapan ambil sendiri: prepared (menunggu diambil) → delivered (serah terima tervalidasi) → completed.
"""
import logging
import secrets
from datetime import date, datetime
from typing import Any, Dict, List, Optional, Tuple
from zoneinfo import ZoneInfo

from db import db
from services.doc_events import catat_di_pesanan
from services import pintu_status
from core_utils import new_id, now_iso, safe_doc, next_doc_number
from services import storage_service as storage
from services import fleet_service as fleet
from services import kendaraan_service, simpan_usang
from role_registry import category_of, roles_in_category  # PR-T4 kategori kerja (G2-C1: `role_in` tidak dipakai lagi)
logger = logging.getLogger(__name__)


COLL = "logistics_deliveries"
MODES = {"expedition": "Ekspedisi", "own_fleet": "Armada sendiri", "self_pickup": "Diambil pelanggan"}
STATUSES = ["prepared", "loaded", "in_transit", "delivered", "completed", "failed"]
STATUS_LABEL = {"prepared": "Disiapkan", "loaded": "Dimuat", "in_transit": "Dalam perjalanan",
                "delivered": "Terkirim", "completed": "Selesai", "failed": "Gagal kirim", "cancelled": "Dibatalkan"}
PICKUP_STATUS_LABEL = {"prepared": "Menunggu diambil", "delivered": "Diserahkan", "completed": "Selesai"}
PHOTO_KINDS = {"load": "Foto muat", "pod": "Bukti terima (POD)", "other": "Lainnya"}
TRANSITIONS = {
    "prepared": {"loaded"},
    "loaded": {"in_transit", "failed", "prepared"},   # P1-3: salah tekan "Dimuat" → bongkar (manage, alasan)
    "in_transit": {"delivered", "failed"},
    "delivered": {"completed"},
    "failed": {"prepared"},
    "completed": set(),
}
PICKUP_TRANSITIONS = {"prepared": set(), "delivered": {"completed"}, "completed": set()}

ACTIVE_STATUSES = ("prepared", "loaded", "in_transit")
HISTORY_STATUSES = ("delivered", "completed", "failed")
SHIPMENT_DISPATCHABLE = {"dispatched"}   # L-8: hanya SJ yang sudah keluar gudang boleh diangkut
WIB = ZoneInfo("Asia/Jakarta")
PICKUP_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"   # tanpa 0/O/1/I agar tidak rancu saat dibaca
# G2-C1 Fase 0 (audit 06 W2) — kode pickup hanya terlihat oleh pemegang izin `logistics.view_pickup_code` (bawaan:
# semua pemegang `logistics.view` kecuali Gudang & Sopir). Dulu daftar nama peran `PICKUP_CODE_HIDDEN_ROLES`
# (pemverifikasi mencocokkan kode yang DISEBUT pengambil, bukan membacanya dari layar).


def today_wib() -> str:
    """L-1 — 'hari ini' operasional = tanggal Asia/Jakarta, bukan UTC."""
    return datetime.now(WIB).strftime("%Y-%m-%d")


def meta() -> Dict[str, Any]:
    return {"modes": MODES, "statuses": STATUSES, "status_label": STATUS_LABEL,
            "pickup_status_label": PICKUP_STATUS_LABEL, "photo_kinds": PHOTO_KINDS,
            "transitions": {k: sorted(v) for k, v in TRANSITIONS.items()},
            "vehicle_types": fleet.VEHICLE_TYPES}


def _event(action: str, by: str, note: str = "", **extra) -> Dict[str, Any]:
    return {"id": new_id("evt"), "action": action, "by": by, "at": now_iso(), "note": note, **extra}


async def _get(delivery_id: str) -> Dict[str, Any]:
    doc = await db[COLL].find_one({"id": delivery_id}, {"_id": 0})
    if not doc:
        raise ValueError("Pengiriman tidak ditemukan.")
    return doc


def _is_pickup_order(so: Optional[Dict[str, Any]], ship: Optional[Dict[str, Any]] = None) -> bool:
    """G4-A — caranya milik KIRIMAN: surat jalan menyimpannya; surat jalan lama mengikuti kepala pesanan."""
    return ((ship or {}).get("fulfillment_method") or (so or {}).get("fulfillment_method") or "kirim").strip().lower() == "ambil"


async def unassigned_shipments(scope: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Semua Surat Jalan yang belum diangkut (`halaman_belum_diangkut` tanpa dipotong)."""
    return (await halaman_belum_diangkut(scope))[0]


async def halaman_belum_diangkut(scope: Dict[str, Any], *, cari: str = "", page: int = 1, page_size: int = 0,
                                 sertakan: str = "") -> Tuple[List[Dict[str, Any]], int]:
    """(satu halaman, jumlah semuanya) nomor Surat Jalan yang belum diangkut pengiriman mana pun, terbaru dulu; `page_size` 0 = semuanya.
    Pesanan AMBIL SENDIRI: alamat kirim TIDAK dibocorkan; moda disarankan `self_pickup`.

    PP-05 (PG-401) — semua nomornya dibaca ringan dulu (cari dan hitung atas semuanya), isinya hanya untuk yang tampil. Dulu dibaca 500
    baris barang terbaru, jadi surat jalan yang paling lama menunggu tidak bisa dipilih. `sertakan` = id yang selalu ikut (dibuka dari barisnya)."""
    from services.muat_data import peta_dokumen
    from services.shipment_load_service import group_rows, load_key
    q = {**scope, "logistics_id": {"$in": [None, ""]}, "status": {"$nin": ["cancelled", "void"]}}
    ringan = await db.shipments.find(q, {"_id": 0, "id": 1, "entity_id": 1, "shipment_no": 1, "batch_id": 1, "order_id": 1, "order_number": 1,
                                         "customer_name": 1, "product_name": 1, "sku": 1}).sort([("created_at", -1), ("id", -1)]).to_list(None)
    muatan: Dict[Tuple[str, str], List[Dict[str, Any]]] = {}
    for r in ringan:
        muatan.setdefault(load_key(r), []).append(r)
    grup, teks = list(muatan.values()), (cari or "").strip().lower()
    if teks:
        from services.cari_dokumen import saring_cari
        pesanan = await peta_dokumen("sales_orders", [r.get("order_id") for r in ringan], ("customer_name",))
        kena = {r["id"] async for r in db.shipments.find(await saring_cari(
            "shipments", q, teks, ("shipment_no", "order_number", "customer_name", "product_name", "sku")), {"_id": 0, "id": 1})}
        grup = [g for g in grup if any(r["id"] in kena or teks in str((pesanan.get(r.get("order_id")) or {}).get("customer_name") or "").lower() for r in g)]
    total = len(grup)
    if page_size:
        awal = [g for g in grup if sertakan and page == 1 and any(r["id"] == sertakan for r in g)]
        grup = awal + [g for g in grup[(page - 1) * page_size:page * page_size] if g not in awal]
    ids = [r["id"] for g in grup for r in g]
    isi = await peta_dokumen("shipments", ids)
    rows = await lengkapi_tujuan([{k: v for k, v in isi[i].items() if k != "rolls"} for i in ids if i in isi])
    # G1-E (SJ-2) — satu baris per NOMOR Surat Jalan (`shipment_ids` = semua baris barangnya), bukan per baris barang.
    return group_rows(rows), total


async def lengkapi_tujuan(rows: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Untuk siapa, ke mana, dan kapan tiap Surat Jalan dikirim. Pesanan AMBIL SENDIRI: tanpa alamat kirim. Dipakai daftar "belum
    diangkut" dan rincian Surat Jalan (`shipment_load_service.loads_for_order`)."""
    out = []
    from services.muat_data import peta_dokumen   # G5-D — pesanan dibaca sekaligus (dulu satu kueri per surat jalan)
    pesanan = await peta_dokumen("sales_orders", [r.get("order_id") for r in rows], (
        "customer_name", "shipping_address", "customer_id", "fulfillment_method", "pickup_date", "delivery_date"))
    for r in rows:
        so = pesanan.get(r.get("order_id"))
        pickup = _is_pickup_order(so, r)
        r["customer_name"] = (so or {}).get("customer_name") or r.get("customer_name", "")   # kirim balik retur: tanpa pesanan
        r["fulfillment_method"] = "ambil" if pickup else "kirim"
        r["suggested_mode"] = "self_pickup" if pickup else "expedition"
        r["pickup_date"] = (r.get("rencana_tanggal") or (so or {}).get("pickup_date", "")) if pickup else ""
        r["delivery_date"] = "" if pickup else (r.get("rencana_tanggal") or (so or {}).get("delivery_date", ""))
        r["shipping_address"] = "" if pickup else _addr_text(_tujuan(r, so))
        r.pop("ship_to", None)
        out.append(safe_doc(r))
    return out


async def jumlah_belum_diangkut(scope: Dict[str, Any]) -> int:
    """G5-D — jumlah nomor Surat Jalan yang belum diangkut (kunci muatan = `shipment_load_service.load_key`), tanpa membaca isinya."""
    def isi(kolom: str, lain: Any) -> Dict[str, Any]:
        return {"$cond": [{"$in": [{"$ifNull": [f"${kolom}", ""]}, [""]]}, lain, f"${kolom}"]}
    r = await db.shipments.aggregate([
        {"$match": {**scope, "logistics_id": {"$in": [None, ""]}, "status": {"$nin": ["cancelled", "void"]}}},
        {"$group": {"_id": {"pt": {"$ifNull": ["$entity_id", ""]}, "no": isi("shipment_no", isi("batch_id", "$id"))}}},
        {"$count": "n"}]).to_list(1)
    return r[0]["n"] if r else 0


def _tujuan(ship: Dict[str, Any], so: Optional[Dict[str, Any]]) -> Any:
    """Alamat tujuan satu Surat Jalan = potret saat barang berangkat (`ship_to`, yang juga tercetak di kertasnya). Alamat
    pesanan hanya untuk SJ lama tanpa potret: pesanan yang terkirim sebagian masih boleh diganti alamatnya (G1-G)."""
    return ship.get("ship_to") or (so or {}).get("shipping_address")


def _addr_text(v: Any) -> str:
    """`shipping_address` SO bisa dict {recipient_name, address, city, ...} → satu baris teks."""
    if isinstance(v, dict):
        return ", ".join(str(v[k]) for k in ("recipient_name", "address", "city", "province", "postal_code")
                         if v.get(k))
    return str(v or "")


def _receiver_contact(so: Dict[str, Any], customer: Optional[Dict[str, Any]], pickup: bool) -> Dict[str, str]:
    """Nama & telepon penerima: alamat kirim SO → kontak utama pelanggan → telepon pelanggan.
    Pesanan ambil sendiri melompati alamat kirim (tidak relevan & tidak boleh bocor)."""
    addr = so.get("shipping_address") if (not pickup and isinstance(so.get("shipping_address"), dict)) else {}
    name, phone = addr.get("recipient_name", ""), addr.get("phone", "")
    if not phone and customer:
        from services.customer_identity import kontak_penerima   # PLG-T3 — PIC dulu, lalu kontak
        kp = kontak_penerima(customer)
        name, phone = name or kp["name"], kp["phone"]
    return {"receiver_name_hint": str(name or ""), "receiver_phone": str(phone or "")}


async def penerima_surat_jalan(ship: Dict[str, Any]) -> Dict[str, str]:
    """{name, phone} penerima satu Surat Jalan, dengan aturan yang sama saat pengirimannya dibuat (`_receiver_contact`)."""
    so = await db.sales_orders.find_one({"id": ship.get("order_id")}, {"_id": 0, "customer_id": 1, "customer_name": 1, "shipping_address": 1, "fulfillment_method": 1}) or {}
    pelanggan = await db.customers.find_one({"id": so.get("customer_id") or ship.get("customer_id")}, {"_id": 0, "pic_name": 1, "phone": 1, "contacts": 1})
    k = _receiver_contact({"shipping_address": _tujuan(ship, so)}, pelanggan, _is_pickup_order(so, ship))
    return {"name": k["receiver_name_hint"] or so.get("customer_name", ""), "phone": k["receiver_phone"]}


def _validate_mode_fields(doc: Dict[str, Any]) -> None:
    if doc.get("mode") not in MODES:
        raise ValueError(f"Mode harus salah satu: {', '.join(MODES)}.")
    eta = doc.get("eta") or ""
    if eta:
        import re
        if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", eta):
            raise ValueError("ETA harus berformat tanggal YYYY-MM-DD.")


def gen_pickup_code() -> str:
    return "".join(secrets.choice(PICKUP_ALPHABET) for _ in range(6))


async def sopir_kosong(driver_user_id: str, exclude_delivery: str = "", perjalanan_id: str = "", *, tanggal: Optional[str] = None) -> None:
    """P1-B — aturan yang sama dengan kendaraannya (`kendaraan_service.pastikan_kosong`): `tanggal` = rencana, `None` = berangkat sekarang."""
    jalan = (await kendaraan_service.di_jalan("driver_user_id", [driver_user_id], kecuali=exclude_delivery, perjalanan_id=perjalanan_id)).get(driver_user_id)
    if jalan:
        u = await db.users.find_one({"id": driver_user_id}, {"_id": 0, "name": 1}) or {}
        kendaraan_service.pastikan_kosong(f"Sopir {u.get('name', '')}".strip(), jalan, tanggal)


async def _assert_driver_valid(driver_user_id: str, entity_id: str) -> Dict[str, Any]:
    """FIX-1 (B3b INP-18) — sopir yang ditugaskan wajib akun berkategori kerja "sopir" (PR-T4; bawaan peran
    `driver`), aktif, dan ditugaskan di PT pengiriman (dulu id pengguna mana pun diterima — pengguna PT lain bisa
    menjadi "sopir" dan membuka POD-nya)."""
    if not driver_user_id:
        return {}
    u = await sopir_sah(driver_user_id)
    ents = set(u.get("allowed_entity_ids") or []) | {u.get("home_entity_id")}
    if entity_id and entity_id not in ents:
        raise ValueError("Sopir tidak ditugaskan di badan usaha pengiriman ini.")
    return u


async def sopir_sah(driver_user_id: str) -> Dict[str, Any]:
    """Akun sopir yang aktif (PT mana pun: satu truk boleh membawa barang beberapa PT)."""
    u = await db.users.find_one({"id": driver_user_id}, {"_id": 0, "id": 1, "name": 1, "role": 1, "status": 1, "active": 1,
                                                       "home_entity_id": 1, "allowed_entity_ids": 1})
    if not u or category_of(u.get("role")) != "sopir":
        raise ValueError("Sopir harus akun ber-peran Sopir.")
    if u.get("status") in ("inactive", "disabled", "archived") or u.get("active") is False:
        raise ValueError("Akun sopir tidak aktif.")
    return u


async def create_delivery(payload: Dict[str, Any], actor: Dict[str, Any], entity_id: str, *,
                          armada_bersama: bool = False) -> Dict[str, Any]:
    """`armada_bersama` (G3-A) — petugas gudang memakai kendaraan PT mana pun: satu mobil mengangkut barang semua PT di
    gudangnya. Sopirnya pun boleh dari PT mana pun: ia membuka pengiriman yang ditugaskan kepadanya, PT apa pun (G4-A)."""
    ids = [s for s in (payload.get("shipment_ids") or []) if s]
    if not ids:
        raise ValueError("Pilih minimal 1 Surat Jalan.")
    ships = await db.shipments.find({"id": {"$in": ids}}, {"_id": 0, "rolls": 0}).to_list(100)
    if len(ships) != len(set(ids)):
        raise ValueError("Ada Surat Jalan yang tidak ditemukan.")
    # G1-E (SJ-2, keputusan O13-1) — satu nomor SJ hanya naik SATU kendaraan: baris lain bernomor sama yang belum
    # diangkut ikut serta (dulu pemilihan per baris barang bisa membelah satu kertas SJ ke dua truk).
    from services.shipment_load_service import with_unassigned_siblings
    ships = await with_unassigned_siblings(ships)
    ids = [s["id"] for s in ships]
    for s in ships:
        if s.get("entity_id") and s["entity_id"] != entity_id:
            raise ValueError(f"Surat Jalan {s.get('shipment_no')} milik badan usaha lain.")
        if s.get("logistics_id"):
            raise ValueError(f"Surat Jalan {s.get('shipment_no')} sudah diangkut pengiriman lain.")
        if (s.get("status") or "") not in SHIPMENT_DISPATCHABLE:
            raise ValueError(f"Surat Jalan {s.get('shipment_no')} berstatus '{s.get('status') or '-'}' — "
                             f"hanya SJ yang sudah dispatch gudang yang bisa diangkut.")
    # L07 LN-071 — satu armada boleh mengangkut SJ dari beberapa SO (tiap SO tetap punya SJ sendiri).
    order_ids = list(dict.fromkeys(s.get("order_id") for s in ships))
    so_map = {o["id"]: o for o in await db.sales_orders.find(
        {"id": {"$in": order_ids}}, {"_id": 0, "id": 1, "order_number": 1, "number": 1, "customer_name": 1,
                                       "customer_id": 1, "shipping_address": 1, "fulfillment_method": 1,
                                       "pickup_date": 1}).to_list(100)}
    ambil = {_is_pickup_order(so_map.get(s.get("order_id")), s) for s in ships}
    if len(ambil) > 1:
        raise ValueError("Surat jalan yang diambil sendiri tidak bisa digabung dengan yang dikirim. Pilih salah satu.")
    if len(order_ids) > 1 and True in ambil:
        raise ValueError("Pesanan AMBIL SENDIRI tidak bisa digabung dengan pesanan lain dalam satu pengiriman.")
    order_id = order_ids[0]
    so = so_map.get(order_id) or {}
    orders_meta = [{"order_id": o, "order_number": (so_map.get(o) or {}).get("number") or (so_map.get(o) or {}).get("order_number", ""),
                    "customer_id": (so_map.get(o) or {}).get("customer_id", ""),
                    "customer_name": (so_map.get(o) or {}).get("customer_name", ""),
                    "destination": "" if True in ambil else " | ".join(dict.fromkeys(t for t in (
                        _addr_text(_tujuan(s, so_map.get(o))) for s in ships if s.get("order_id") == o) if t)),
                    "shipment_ids": [s["id"] for s in ships if s.get("order_id") == o],
                    "shipment_nos": list(dict.fromkeys(s.get("shipment_no", "") for s in ships
                                                       if s.get("order_id") == o))} for o in order_ids]
    multi = len(order_ids) > 1
    pickup_order = True in ambil or bool(payload.get("perjalanan_id") and payload.get("mode") == "self_pickup")      # ALUR-KIRIM — termasuk kurir yang dikirim pelanggan
    mode = (payload.get("mode") or "expedition").strip()
    if mode not in MODES:
        raise ValueError(f"Mode harus salah satu: {', '.join(MODES)}.")
    # G4-A — logistik boleh mengubah kirim ↔ ambil sampai truk berangkat, lewat SATU pintu yang meminta alasan dan memberi
    # tahu sales (`rencana_ubah.tetapkan`, papan Rencana kirim). Di sini cara kirimnya harus sudah cocok.
    if pickup_order and mode != "self_pickup":
        raise ValueError("Kiriman ini tercatat diambil sendiri. Untuk mengirimnya, ubah dulu caranya di papan Rencana kirim, "
                         "lalu buat pengirimannya lagi.")
    if not pickup_order and mode == "self_pickup":
        raise ValueError("Kiriman ini tercatat dikirim. Bila pelanggan mengambil sendiri, ubah dulu caranya di papan Rencana "
                         "kirim (isi alasannya, sales ikut diberi tahu).")
    customer = await db.customers.find_one({"id": so.get("customer_id")}, {"_id": 0, "pic_name": 1, "phone": 1, "contacts": 1})
    contact = _receiver_contact({**so, "shipping_address": _tujuan(ships[0], so)}, customer, pickup_order)
    is_pickup = mode == "self_pickup"
    tgl_ambil = ships[0].get("rencana_tanggal") or so.get("pickup_date") or ""
    vehicle_id = (payload.get("vehicle_id") or "").strip() if mode == "own_fleet" else ""
    vehicle_plate = (payload.get("vehicle_plate") or "").strip().upper() if mode == "own_fleet" else ""
    tgl = str(payload.get("eta") or "").strip()
    if vehicle_id and not payload.get("perjalanan_id"):
        v = await kendaraan_service.boleh_dipakai(vehicle_id, "", "" if armada_bersama else entity_id, tanggal=tgl)
        vehicle_plate = v["plate"]
    driver_user_id = (payload.get("driver_user_id") or "").strip() if mode == "own_fleet" else ""
    driver_name = (payload.get("driver_name") or "").strip() if mode == "own_fleet" else ""
    perjalanan_id = str(payload.get("perjalanan_id") or "")   # hanya diisi server (`terbit_sj`)
    if driver_user_id and not perjalanan_id:   # armada & sopir perjalanan sudah diperiksa saat perjalanannya disusun dan saat berangkat
        driver_name = (await _assert_driver_valid(driver_user_id, "" if armada_bersama else entity_id)).get("name") or driver_name
        await sopir_kosong(driver_user_id, tanggal=tgl)
    doc = {
        "id": str(payload.get("id") or "") or new_id("lgs"), "perjalanan_id": perjalanan_id,
        "rencana_id": str(payload.get("rencana_id") or "") or next((s["rencana_id"] for s in ships if s.get("rencana_id")), ""),
        "ekspedisi_id": str(payload.get("ekspedisi_id") or "") if mode == "expedition" else "",
        "number": await next_doc_number(COLL, "number", "LG-", entity_id=entity_id),
        "entity_id": entity_id, "order_id": order_id, "order_ids": order_ids, "orders": orders_meta,
        "is_multi_order": multi,
        "order_number": ", ".join(o["order_number"] for o in orders_meta) if multi else (
            so.get("order_number") or so.get("number") or ships[0].get("order_number", "")),
        "customer_id": so.get("customer_id", ""),
        "customer_name": "; ".join(dict.fromkeys(o["customer_name"] for o in orders_meta if o["customer_name"])) if multi
        else so.get("customer_name", ""),
        # G1-E (SJ-2) — nomor SJ unik (dulu satu per baris barang: "SJ-00101, SJ-00101" di layar sopir).
        "shipment_ids": ids, "shipment_nos": list(dict.fromkeys(s.get("shipment_no", "") for s in ships)),
        "mode": mode, "fulfillment_method": "ambil" if pickup_order else "kirim",
        "courier_name": (payload.get("courier_name") or "").strip() if mode == "expedition" else "",
        "service_level": (payload.get("service_level") or "").strip() if mode == "expedition" else "",
        "tracking_no": (payload.get("tracking_no") or "").strip() if mode == "expedition" else "",
        "shipping_cost": round(float(payload.get("shipping_cost") or 0), 2) if mode == "expedition" else 0,
        "vehicle_id": vehicle_id, "vehicle_plate": vehicle_plate,
        "driver_name": driver_name,
        "driver_user_id": driver_user_id,
        "eta": (payload.get("eta") or "").strip() or (tgl_ambil if is_pickup else ""),
        # Ambil sendiri: TIDAK ada alamat tujuan (barang tidak dikirim ke mana pun).
        "destination": "" if is_pickup else (payload.get("destination") or " | ".join(
            dict.fromkeys(o["destination"] for o in orders_meta if o["destination"]))).strip(),
        "receiver_phone": (payload.get("receiver_phone") or contact["receiver_phone"]).strip(),
        "receiver_name_hint": contact["receiver_name_hint"],
        "pickup_code": (str(payload.get("pickup_code") or "") or gen_pickup_code()) if is_pickup else "",      # kodenya sudah dipegang pelanggan sejak pengirimannya dibuat
        "pickup_date": tgl_ambil if is_pickup else "",
        "pickup_attempts": 0,
        "notes": (payload.get("notes") or "").strip(),
        "status": "prepared", "photos": [], "positions": [], "pod": None, "fail_reason": "",
        "timeline": [_event("created", actor.get("name", ""),
                            "Menunggu diambil pelanggan (kode pickup dibuat)" if is_pickup else "Pengiriman disiapkan")],
        "created_by": actor.get("name", ""), "created_at": now_iso(), "updated_at": now_iso(),
    }
    _validate_mode_fields(doc)
    # Klaim SJ atomik: retry / klik ganda / dua petugas bersamaan tidak menerbitkan pengiriman ganda.
    res = await db.shipments.update_many({"id": {"$in": ids}, "logistics_id": {"$in": [None, ""]}}, {"$set": {
        "logistics_id": doc["id"], "logistics_number": doc["number"], "logistics_status": "prepared",
        "logistics_mode": mode}})
    if res.modified_count != len(ids):
        await db.shipments.update_many({"logistics_id": doc["id"]}, {"$set": {
            "logistics_id": None, "logistics_number": None, "logistics_status": None, "logistics_mode": None}})
        raise ValueError("Sebagian Surat Jalan baru saja diangkut pengiriman lain — muat ulang daftar.")
    try:
        await db[COLL].insert_one(dict(doc))
    except Exception:
        await db.shipments.update_many({"logistics_id": doc["id"]}, {"$set": {
            "logistics_id": None, "logistics_number": None, "logistics_status": None, "logistics_mode": None}})
        raise
    from services.special_order_perkiraan import segarkan_so
    await segarkan_so(order_ids_of(doc))   # G6-A — perkiraan tiba = tahap kirim pesanan khususnya
    return _enrich(safe_doc(doc))


def order_ids_of(doc: Dict[str, Any]) -> List[str]:
    return list(doc.get("order_ids") or ([doc["order_id"]] if doc.get("order_id") else []))


def _status_label(doc: Dict[str, Any]) -> str:
    st = doc.get("status")
    if doc.get("mode") == "self_pickup":
        return PICKUP_STATUS_LABEL.get(st, STATUS_LABEL.get(st, st))
    if doc.get("mode") == "expedition" and st == "in_transit":
        return "Dibawa kurir"
    return STATUS_LABEL.get(st, st)


def _enrich(doc: Dict[str, Any]) -> Dict[str, Any]:
    if not doc:
        return doc
    doc["status_label"] = _status_label(doc)
    doc["mode_label"] = MODES.get(doc.get("mode"), doc.get("mode"))
    if doc.get("shipment_nos"):   # G1-E (SJ-2) — pengiriman lama menyimpan nomor berulang (per baris barang)
        doc["shipment_nos"] = list(dict.fromkeys(doc["shipment_nos"]))
    pos = doc.get("positions") or []
    doc["last_position"] = pos[-1] if pos else None
    photos = doc.get("photos") or []
    doc["photo_counts"] = {k: sum(1 for p in photos if p.get("kind") == k) for k in PHOTO_KINDS}
    doc["is_late"] = bool(doc.get("eta")) and doc["eta"] < today_wib() and doc.get("status") in ACTIVE_STATUSES
    return doc


async def boleh_lihat_kode_ambil(actor: Dict[str, Any]) -> bool:
    """G2-C1 Fase 0 (W2) — izin `logistics.view_pickup_code`."""
    from dependencies import has_permission
    return await has_permission(actor or {}, "logistics", "view_pickup_code")


def redact_for(doc: Dict[str, Any], boleh_lihat: bool) -> Dict[str, Any]:
    """Kode pickup disembunyikan bagi yang tidak memegang `logistics.view_pickup_code` (`boleh_lihat_kode_ambil`) —
    pemverifikasi mencocokkan kode yang DISEBUT pengambil, bukan membacanya dari layar."""
    if doc and doc.get("pickup_code") and not boleh_lihat:
        doc = {**doc, "pickup_code": "", "pickup_code_hidden": True}
    return doc


SEARCH_FIELDS = ("number", "order_number", "customer_name", "tracking_no", "courier_name", "vehicle_plate",
                 "driver_name", "shipment_nos")
LIST_DEFAULT, LIST_MAX = 1000, 1000


def _search_clause(q: str) -> Dict[str, Any]:
    """FIX-7 (B3b LST-01/08) — cari di SERVER (regex tanpa beda huruf, karakter khusus di-escape) atas kolom yang sama
    dengan saringan Python lama — dulu disaring SESUDAH dipotong 1.000 baris, jadi pengiriman lama 'tidak ditemukan'.
    `shipment_nos` (larik) cocok bila salah satu elemennya mengandung kata kunci (= perilaku lama)."""
    import re as _re
    rx = {"$regex": _re.escape(q.strip()), "$options": "i"}
    return {"$or": [{k: rx} for k in SEARCH_FIELDS]}


async def _cari(q: str) -> Dict[str, Any]:
    """`_search_clause` + nomor pengiriman (JLN) yang membawanya. Unduhannya memakai aturan yang sama (`search_trip_paths`)."""
    import re as _re
    truk = await db.perjalanan_kirim.distinct("id", {"number": {"$regex": _re.escape(q.strip()), "$options": "i"}})
    return {"$or": [*_search_clause(q)["$or"], *([{"perjalanan_id": {"$in": truk}}] if truk else [])]}


def _list_query(scope: Dict[str, Any], status: str, q: str, order_id: str, driver_user_id: str, mode: str,
                active_only: bool) -> Dict[str, Any]:
    query: Dict[str, Any] = dict(scope or {})
    if status:
        sts = [s for s in status.split(",") if s]
        query["status"] = sts[0] if len(sts) == 1 else {"$in": sts}
    elif active_only:
        query["status"] = {"$in": list(ACTIVE_STATUSES)}
    if mode:
        query["mode"] = mode
    if order_id:
        query = {"$and": [query, {"$or": [{"order_id": order_id}, {"order_ids": order_id}]}]}
    if driver_user_id:
        query["driver_user_id"] = driver_user_id
    if (q or "").strip():
        query = {"$and": [query, _search_clause(q)]}
    return query


async def count_deliveries(scope: Dict[str, Any], status: str = "", q: str = "", order_id: str = "",
                           driver_user_id: str = "", mode: str = "", active_only: bool = False) -> int:
    return await db[COLL].count_documents(_list_query(scope, status, q, order_id, driver_user_id, mode, active_only))


async def list_deliveries(scope: Dict[str, Any], status: str = "", q: str = "",
                          order_id: str = "", driver_user_id: str = "", mode: str = "",
                          active_only: bool = False, *, skip: int = 0, limit: Optional[int] = LIST_DEFAULT) -> List[Dict[str, Any]]:
    """`limit=None` = semuanya (untuk yang menghitung angka)."""
    query = _list_query(scope, status, q, order_id, driver_user_id, mode, active_only)
    kursor = db[COLL].find(query, {"_id": 0}).sort([("created_at", -1), ("id", -1)]).skip(max(0, int(skip or 0)))
    rows = await (kursor.to_list(None) if limit is None else kursor.limit(max(1, min(int(limit or LIST_DEFAULT), LIST_MAX))).to_list(LIST_MAX))
    if driver_user_id:
        # Tugas sopir: urutan rute manual dulu (route_order), lalu ETA terdekat, lalu terbaru.
        rows.sort(key=lambda r: (r.get("route_order") or 9999, r.get("eta") or "9999-12-31", r.get("created_at") or ""))
    qc = {o["id"]: o["qc_request"].get("status", "") async for o in db.sales_orders.find(
        {"id": {"$in": list({o for r in rows for o in order_ids_of(r)})},
         "qc_request.mode": {"$in": ["full", "sampling"]}}, {"_id": 0, "id": 1, "qc_request.status": 1})}
    rank = {"failed": 0, "required": 1, "": 3}
    for r in rows:   # L05 — status QC pesanan (badge Menunggu QC / Lulus / Ditolak); multi-SO → status terburuk
        sts = [qc[o] for o in order_ids_of(r) if o in qc]
        r["qc_status"] = min(sts, key=lambda s: rank.get(s, 2)) if sts else ""
    return [_enrich(safe_doc(r)) for r in rows]


async def get_delivery(delivery_id: str) -> Optional[Dict[str, Any]]:
    doc = await db[COLL].find_one({"id": delivery_id}, {"_id": 0})
    return _enrich(safe_doc(doc)) if doc else None


async def summary(scope: Dict[str, Any]) -> Dict[str, Any]:
    counts = {s: 0 for s in STATUSES}
    by_mode = {m: 0 for m in MODES}
    async for r in db[COLL].find({"$and": [scope or {}, {"status": {"$ne": "cancelled"}}]}, {"_id": 0, "status": 1, "eta": 1, "mode": 1}):
        counts[r.get("status", "prepared")] = counts.get(r.get("status", "prepared"), 0) + 1
        by_mode[r.get("mode", "expedition")] = by_mode.get(r.get("mode", "expedition"), 0) + 1
    today = today_wib()
    late = await db[COLL].count_documents({**scope, "status": {"$in": list(ACTIVE_STATUSES)},
                                           "eta": {"$ne": "", "$lt": today}})
    return {"counts": counts, "by_mode": by_mode, "late": late, "total": sum(counts.values()), "today": today}


def _compact(d: Dict[str, Any]) -> Dict[str, Any]:
    keys = ("id", "number", "order_id", "order_number", "customer_name", "mode", "mode_label", "status",
            "status_label", "eta", "is_late", "shipment_nos", "courier_name", "tracking_no", "vehicle_plate",
            "driver_name", "driver_user_id", "pickup_date", "last_position", "photo_counts", "created_at",
            "delivered_at", "completed_at", "fail_reason", "shipping_cost", "loaded_at", "departed_at", "pod", "qc_status",
            "order_ids", "is_multi_order", "digantikan")
    return {k: d.get(k) for k in keys}


async def dashboard(scope: Dict[str, Any], shipment_scope: Dict[str, Any], entity_id: Any, *,
                    armada: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """Satu panggilan untuk Dasbor Pengiriman: angka, visual status/moda, antrean aksi cepat,
    armada, dan yang baru selesai. `armada` = cakupan kendaraannya sendiri (T-41: saringan gudang kiriman bukan saringan kendaraan)."""
    sm = await summary(scope)
    today = sm["today"]
    active = [_compact(d) for d in await list_deliveries(scope, active_only=True, limit=None)]
    active.sort(key=lambda r: (not r["is_late"], r.get("eta") or "9999-12-31", r.get("created_at") or ""))
    unassigned, belum = await halaman_belum_diangkut(shipment_scope, page_size=12)
    recent_rows = await db[COLL].find({**scope, "status": {"$in": list(HISTORY_STATUSES)}},
                                      {"_id": 0, "photos": 0, "timeline": 0, "positions": 0}) \
        .sort("updated_at", -1).to_list(8)
    fl = await fleet.availability(scope if armada is None else armada, entity_id, kiriman=scope)
    by_mode_active = {m: sum(1 for r in active if r["mode"] == m) for m in MODES}
    from datetime import timezone as _tz
    day_start_utc = datetime.fromisoformat(f"{today}T00:00:00").replace(tzinfo=WIB).astimezone(_tz.utc).isoformat()
    return {
        "today": today, "counts": sm["counts"], "by_mode": sm["by_mode"], "by_mode_active": by_mode_active,
        "total": sm["total"], "late": sm["late"],
        "kpi": {
            "active": len(active),
            "unassigned_sj": belum,
            "waiting_pickup": sum(1 for r in active if r["mode"] == "self_pickup"),
            "in_transit": sm["counts"].get("in_transit", 0),
            "eta_today": sum(1 for r in active if r.get("eta") == today),
            "late": sm["late"],
            "delivered_today": await db[COLL].count_documents({**scope, "delivered_at": {"$gte": day_start_utc}}),
            "failed_open": await db[COLL].count_documents({"$and": [scope or {}, {"status": "failed", "digantikan": None}]}),
        },
        "active": active,
        "unassigned": unassigned,
        "recent": [_compact(_enrich(safe_doc(r))) for r in recent_rows],
        "fleet": {"vehicle_summary": fl["vehicle_summary"], "driver_summary": fl["driver_summary"],
                  "vehicles": fl["vehicles"], "drivers": fl["drivers"]},
    }


async def history(scope: Dict[str, Any], date_from: str = "", date_to: str = "", mode: str = "",
                  status: str = "", q: str = "", page: int = 1, size: int = 25) -> Dict[str, Any]:
    """Riwayat pengiriman (terkirim / selesai / gagal) — saring tanggal, moda, kata kunci.

    FIX-7 (B3b LST-01) — dulu `to_list(3000)` dokumen (urut `updated_at`) lalu disaring & dipotong di memori: riwayat
    di luar 3.000 baris terbaru tak pernah terjangkau dan setiap halaman memuat ribuan dokumen. Kini saringan tanggal
    (tanggal selesai/terkirim/diubah — rumus `_when` yang sama), kata kunci, urut & halaman dikerjakan Mongo; statistik
    dihitung dari kursor berproyeksi kecil atas SEMUA hasil saringan (bukan 3.000 teratas)."""
    query: Dict[str, Any] = {**scope, "status": {"$in": [status] if status in HISTORY_STATUSES else list(HISTORY_STATUSES)}}
    if mode:
        query["mode"] = mode
    if (q or "").strip():
        query = {"$and": [query, await _cari(q)]}

    def _first_set(*fields: str) -> Any:
        # setara `a or b or c or ""` Python: nilai kosong/None/tidak ada dilewati (string kosong < string berisi)
        expr: Any = ""
        for f in reversed(fields):
            expr = {"$cond": [{"$gt": [f"${f}", ""]}, f"${f}", expr]}
        return expr
    when_full = _first_set("completed_at", "delivered_at", "updated_at")
    pipeline: List[Dict[str, Any]] = [{"$match": query},
                                      {"$addFields": {"_kn_when": {"$toString": when_full}}},
                                      {"$addFields": {"_kn_day": {"$substr": ["$_kn_when", 0, 10]}}}]
    day: Dict[str, Any] = {}
    if date_from:
        day["$gte"] = date_from
    if date_to:
        day["$lte"] = date_to
    if day:
        pipeline.append({"$match": {"_kn_day": day}})
    start = max(page - 1, 0) * size
    page_rows = await db[COLL].aggregate(pipeline + [
        {"$sort": {"_kn_when": -1, "updated_at": -1, "id": -1}}, {"$skip": start}, {"$limit": size},
        {"$project": {"_id": 0, "photos": 0, "timeline": 0, "positions": 0, "_kn_when": 0, "_kn_day": 0}}],
        allowDiskUse=True).to_list(size)
    rows = await db[COLL].aggregate(pipeline + [
        {"$project": {"_id": 0, "id": 1, "status": 1, "mode": 1, "shipping_cost": 1, "created_at": 1, "delivered_at": 1,
                      "completed_at": 1}}], allowDiskUse=True).to_list(None)
    from services.ongkir_service import per_pengiriman
    ongkir = await per_pengiriman([r["id"] for r in (*rows, *page_rows)])
    for r in (*rows, *page_rows):      # C4 — biaya dibaca dari catatan ongkirnya; pengiriman lama yang belum punya catatan memakai isian lamanya
        r["shipping_cost"] = ongkir.get(r["id"], r.get("shipping_cost") or 0)
    total = len(rows)
    delivered = [r for r in rows if r.get("status") in ("delivered", "completed")]
    lead: List[float] = []
    for r in delivered:
        try:
            a = datetime.fromisoformat(str(r["created_at"]).replace("Z", "+00:00"))
            b = datetime.fromisoformat(str(r.get("delivered_at") or r.get("completed_at")).replace("Z", "+00:00"))
            lead.append(max((b - a).total_seconds() / 86400, 0))
        except Exception as exc:  # noqa: BLE001
            logger.warning("[_when] efek samping gagal diabaikan: %s", exc)  # KN-C10
    stats = {"total": total, "delivered": len(delivered), "failed": sum(1 for r in rows if r.get("status") == "failed"),
             "avg_lead_days": round(sum(lead) / len(lead), 1) if lead else None,
             "shipping_cost_total": round(sum(float(r.get("shipping_cost") or 0) for r in rows), 2),
             "by_mode": {m: sum(1 for r in rows if r.get("mode") == m) for m in MODES}}
    truk = {p["id"]: p["number"] async for p in db.perjalanan_kirim.find({"id": {"$in": [r["perjalanan_id"] for r in page_rows if r.get("perjalanan_id")]}}, {"_id": 0, "id": 1, "number": 1})}
    return {"rows": [{**_compact(_enrich(safe_doc(r))), "perjalanan_id": r.get("perjalanan_id") or "", "perjalanan_number": truk.get(r.get("perjalanan_id"), "")} for r in page_rows],
            "total": total, "page": page, "size": size, "stats": stats}


UPDATABLE = ("mode", "courier_name", "service_level", "vehicle_plate",
             "driver_name", "driver_user_id", "eta", "destination", "notes", "receiver_phone",
             "vehicle_id")
#: C4 — isian yang punya pintunya sendiri; dari sini ditolak dengan menyebut pintunya
PINDAH_PINTU = {"tracking_no": "Nomor resi diisi per surat jalan di daftar Kiriman lewat ekspedisi atau di rincian pengirimannya.",
                "shipping_cost": "Biaya kirim dicatat lewat Catat ongkir, supaya pembagian dan pembayarannya ikut tercatat."}


@kendaraan_service.sambil_pegang_armada
async def update_delivery(delivery_id: str, patch: Dict[str, Any], actor_name: str, *, armada_bersama: bool = False,
                          dilihat: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """`armada_bersama` = sama dengan `create_delivery`: petugas gudang memakai kendaraan dan sopir PT mana pun. `dilihat` = nilai isian
    saat layarnya dibuka (P1-C, D4)."""
    doc = await _get(delivery_id)
    for k, jalan in PINDAH_PINTU.items():
        if patch.get(k) is not None and str(patch[k]).strip() != str(doc.get(k) or ""):
            raise ValueError(jalan)
    patch = await simpan_usang.periksa(doc, {k: v for k, v in patch.items() if k in UPDATABLE and v is not None}, dilihat)
    if doc.get("status") in ("delivered", "completed"):
        raise ValueError("Pengiriman yang sudah terkirim tidak bisa diubah datanya.")
    if doc.get("digantikan"):
        raise ValueError(f"Barangnya sudah dikirim ulang dengan {doc['digantikan']['number']}, jadi catatan ini tidak bisa diubah.")
    if (doc.get("mode") == "self_pickup") != ((patch.get("mode") or doc.get("mode")) == "self_pickup"):
        raise ValueError("Ganti dikirim atau diambil sendiri lewat papan Rencana kirim: isi alasannya, sales ikut diberi tahu.")
    if doc.get("perjalanan_id") and any(patch.get(k) is not None and str(patch[k]).strip() != str(doc.get(k) or "") for k in (
            "mode", "vehicle_id", "vehicle_plate", "driver_user_id", "driver_name", "courier_name", "service_level")):
        raise ValueError("Armada kiriman ini mengikuti perjalanannya. Ganti lewat perjalanan itu supaya semua kirimannya ikut.")
    upd: Dict[str, Any] = {}
    for k, v in patch.items():
        if k not in UPDATABLE or v is None:
            continue
        if k == "vehicle_plate":
            upd[k] = str(v).strip().upper()
        else:
            upd[k] = str(v).strip()
    if doc.get("mode") == "self_pickup":
        for k in ("destination", "vehicle_id", "vehicle_plate", "driver_name", "driver_user_id", "courier_name"):
            upd.pop(k, None)
    if not upd:
        raise ValueError("Tidak ada perubahan.")
    # P1-B (G-5) — kendaraan dan sopir yang diganti dinilai sama: untuk tanggal kirimannya, atau sekarang juga bila sudah di jalan.
    jalan = doc.get("status") == "in_transit"
    tgl = None if jalan else upd.get("eta", doc.get("eta") or "")
    if upd.get("vehicle_id") and upd["vehicle_id"] != doc.get("vehicle_id"):
        v = await kendaraan_service.boleh_dipakai(upd["vehicle_id"], doc.get("perjalanan_id") or "", "" if armada_bersama or doc.get("perjalanan_id") else doc.get("entity_id", ""),
                                                  tanggal=tgl, kecuali=delivery_id)
        upd["vehicle_plate"] = v["plate"]
    if upd.get("driver_user_id") and upd["driver_user_id"] != doc.get("driver_user_id"):
        upd["driver_name"] = (await _assert_driver_valid(upd["driver_user_id"], "" if armada_bersama else doc.get("entity_id", ""))).get("name", "")
        await sopir_kosong(upd["driver_user_id"], delivery_id, tanggal=tgl)
    for k_id, k_nama in (("vehicle_id", "vehicle_plate"), ("driver_user_id", "driver_name")):
        if k_nama in upd and not upd.get(k_id) and doc.get(k_id) and upd[k_nama] != (doc.get(k_nama) or ""):
            upd[k_id] = ""              # diketik sendiri: bukan lagi kendaraan atau akun yang tadi
        elif k_id in upd and not upd[k_id] and doc.get(k_id):
            upd.setdefault(k_nama, "")  # dilepas tanpa pengganti
    akhir = {**doc, **upd}
    if jalan and akhir.get("mode") == "own_fleet" and not (akhir.get("vehicle_plate") and akhir.get("driver_name")):
        raise ValueError("Kiriman ini sedang di jalan, jadi kendaraan dan sopirnya tidak bisa dikosongkan. Pilih penggantinya.")
    _validate_mode_fields(akhir)
    upd["updated_at"] = now_iso()
    res = await db[COLL].update_one({"id": delivery_id, "status": doc.get("status"), **simpan_usang.syarat(doc, upd)}, {
        "$set": upd, "$push": {"timeline": _event("updated", actor_name, ", ".join(k for k in upd if k != "updated_at"))}})
    if not res.matched_count:
        await simpan_usang.tolak_kalah(COLL, doc, upd)   # isian yang sama, atau keadaannya berubah: selalu ditolak
    if jalan and not doc.get("perjalanan_id") and {"vehicle_id", "vehicle_plate"} & set(upd):
        await fleet.samakan_jalan(delivery_id)
    if "eta" in upd:
        from services.special_order_perkiraan import segarkan_so
        await segarkan_so(order_ids_of(doc))
    return await get_delivery(delivery_id)


async def add_photo(delivery_id: str, kind: str, filename: str, content_type: str,
                    data: bytes, note: str, actor_name: str) -> Dict[str, Any]:
    doc = await _get(delivery_id)
    if kind not in PHOTO_KINDS:
        raise ValueError(f"Jenis foto harus salah satu: {', '.join(PHOTO_KINDS)}.")
    if doc.get("status") == "completed":
        raise ValueError("Pengiriman sudah selesai — foto tidak bisa ditambah.")
    if doc.get("mode") == "self_pickup" and kind == "load":
        raise ValueError("Pengiriman ambil sendiri tidak memakai foto muat — gunakan foto bukti serah terima (POD).")
    ct = storage.validate_upload(filename, content_type, len(data), data[:16])
    if not ct.startswith("image/"):
        raise ValueError("Foto harus berupa gambar (JPG/PNG/WEBP).")
    path = storage.build_path("logistics", storage.ext_of(filename))
    await storage.put_object(path, data, ct)
    photo = {"id": new_id("pho"), "kind": kind, "filename": filename, "path": path,
             "content_type": ct, "size": len(data), "note": (note or "").strip(),
             "by": actor_name, "at": now_iso()}
    await db[COLL].update_one({"id": delivery_id}, {
        "$push": {"photos": photo, "timeline": _event("photo", actor_name, PHOTO_KINDS[kind], kind=kind)},
        "$set": {"updated_at": now_iso()}})
    return safe_doc(photo)


async def get_photo_bytes(delivery_id: str, photo_id: str):
    doc = await _get(delivery_id)
    p = next((x for x in (doc.get("photos") or []) if x.get("id") == photo_id), None)
    if not p:
        raise ValueError("Foto tidak ditemukan.")
    data, ct = await storage.get_object(p["path"])
    return data, p.get("content_type") or ct


async def delete_photo(delivery_id: str, photo_id: str, actor_name: str) -> Dict[str, Any]:
    doc = await _get(delivery_id)
    if doc.get("status") in ("delivered", "completed"):
        raise ValueError("Foto pengiriman yang sudah terkirim tidak bisa dihapus (bukti).")
    if not any(x.get("id") == photo_id for x in (doc.get("photos") or [])):
        raise ValueError("Foto tidak ditemukan.")
    await db[COLL].update_one({"id": delivery_id}, {"$pull": {"photos": {"id": photo_id}},
                                                    "$set": {"updated_at": now_iso()}})
    return {"id": photo_id, "deleted": True}


async def add_position(delivery_id: str, payload: Dict[str, Any], actor_name: str) -> Dict[str, Any]:
    doc = await _get(delivery_id)
    if doc.get("mode") == "self_pickup":
        raise ValueError("Pengiriman ambil sendiri tidak punya posisi perjalanan.")
    if doc.get("status") not in ("loaded", "in_transit"):
        raise ValueError("Posisi hanya bisa dicatat saat barang sudah dimuat / dalam perjalanan.")
    lat, lng = payload.get("lat"), payload.get("lng")
    if (lat is None) != (lng is None):
        raise ValueError("Koordinat harus lengkap: lat dan lng bersama-sama.")
    if lat is not None and not (-90 <= float(lat) <= 90 and -180 <= float(lng) <= 180):
        raise ValueError("Koordinat di luar rentang (lat -90..90, lng -180..180).")
    pos = {"id": new_id("pos"), "location": payload["location"].strip(), "note": (payload.get("note") or "").strip(),
           "lat": lat, "lng": lng, "by": actor_name, "at": now_iso()}
    await db[COLL].update_one({"id": delivery_id}, {
        "$push": {"positions": pos, "timeline": _event("position", actor_name, pos["location"])},
        "$set": {"updated_at": now_iso()}})
    return await get_delivery(delivery_id)


async def delete_position(delivery_id: str, pos_id: str, actor_name: str) -> Dict[str, Any]:
    """L-2 — koreksi posisi salah (manage). Tercatat di riwayat."""
    doc = await _get(delivery_id)
    p = next((x for x in (doc.get("positions") or []) if x.get("id") == pos_id), None)
    if not p:
        raise ValueError("Posisi tidak ditemukan.")
    await db[COLL].update_one({"id": delivery_id}, {
        "$pull": {"positions": {"id": pos_id}},
        "$push": {"timeline": _event("position_deleted", actor_name, p.get("location", ""))},
        "$set": {"updated_at": now_iso()}})
    return {"id": pos_id, "deleted": True}


def waktu_terima(doc: Dict[str, Any], isian: Any) -> str:
    """C43 — kapan barangnya diterima menurut surat jalan yang ditandatangani, bukan kapan buktinya diunggah: batas retur dihitung dari sini. Kosong
    atau hari ini → sekarang; hari lain → pukul 12.00 WIB hari itu. Paling jauh ke hari berangkatnya, tidak bisa ke depan (`TanggalTerima.jsx`)."""
    from services.book_date import tanggal_buku, tanggal_panjang
    hari_ini = tanggal_buku()
    try:
        hari = tanggal_buku(isian)
        date.fromisoformat(hari)
    except ValueError:
        raise ValueError("Tanggal diterimanya tidak dikenali. Pilih dari kalender.")
    if hari > hari_ini:
        raise ValueError("Tanggal diterimanya belum tiba.")
    berangkat = tanggal_buku(doc["departed_at"]) if doc.get("departed_at") else ""
    if berangkat and hari < berangkat:
        raise ValueError(f"Tanggal diterimanya sebelum barangnya berangkat ({tanggal_panjang(berangkat)}).")
    return now_iso() if hari == hari_ini else f"{hari}T12:00:00+07:00"


async def transition(delivery_id: str, payload: Dict[str, Any], actor_name: str, *, dinilai: bool = False) -> Dict[str, Any]:
    doc = await _get(delivery_id)
    cur, to = doc.get("status"), (payload.get("to") or "").strip()
    is_pickup = doc.get("mode") == "self_pickup"
    allowed = PICKUP_TRANSITIONS if is_pickup else TRANSITIONS
    if doc.get("digantikan"):   # G4-A — barangnya sudah dibawa truk lain; catatan truk ini tetap gagal kirim
        raise ValueError(f"Barangnya sudah dikirim ulang dengan {doc['digantikan']['number']}. Lanjutkan dari pengiriman itu.")
    if to not in allowed.get(cur, set()):
        if is_pickup and cur == "prepared":
            raise ValueError("Pengiriman ambil sendiri hanya bisa diselesaikan lewat SERAH TERIMA (kode pickup + identitas pengambil).")
        raise ValueError(f"Dari '{_status_label(doc)}' tidak bisa ke '{STATUS_LABEL.get(to, to)}'.")
    photos = doc.get("photos") or []
    upd: Dict[str, Any] = {"status": to, "updated_at": now_iso()}
    note = (payload.get("note") or "").strip()
    if to == "loaded":
        if not dinilai and not any(p.get("kind") == "load" for p in photos):      # `dinilai` = satu truk, sudah diperiksa `perjalanan_service` sebelum suratnya berlaku
            raise ValueError("Wajib unggah FOTO MUAT (barang naik kendaraan) sebelum menandai Dimuat.")
        upd["loaded_at"] = now_iso()
    elif to == "in_transit":
        if doc.get("mode") == "own_fleet" and not (doc.get("vehicle_plate") and doc.get("driver_name")):
            raise ValueError("Pilih kendaraan dan sopirnya dulu sebelum berangkat.")
        from services import roll_ditolak_pesanan   # PP-06 (PG-911) — roll yang ditahan tidak ikut jalan
        if not dinilai:
            await roll_ditolak_pesanan.periksa_berangkat(doc.get("shipment_ids") or [])
        upd["departed_at"] = now_iso()
    elif to == "delivered":
        # L-4 — satu pesan lengkap: sebut SEMUA yang kurang. C4 — yang dibawa ekspedisi ditandai admin logistik (`kirim_ekspedisi`), bukan orang
        # kita yang bertemu penerimanya: foto dan namanya boleh ada, tidak wajib.
        missing = []
        kurir = doc.get("mode") == "expedition"
        if not kurir and not any(p.get("kind") == "pod" for p in photos):
            missing.append("FOTO BUKTI TERIMA (POD)")
        receiver = (payload.get("receiver_name") or "").strip()
        if not kurir and not receiver:
            missing.append("NAMA PENERIMA")
        if missing:
            raise ValueError(f"Sebelum menandai Terkirim wajib: {' + '.join(missing)}.")
        upd["pod"] = {"receiver_name": receiver, "received_at": waktu_terima(doc, payload.get("received_at")),
                      "note": note, "by": actor_name, "at": now_iso()}
        upd["delivered_at"] = now_iso()
    elif to == "failed":
        from input_rules import reason_problem   # FIX-3b — K-14 dihitung HURUF (validator bersama)
        reason = (payload.get("reason") or "").strip()
        if reason_problem(reason, label="Alasan gagal kirim"):
            raise ValueError(reason_problem(reason, label="Alasan gagal kirim"))
        upd["fail_reason"] = reason
        note = reason
    elif to == "completed":
        upd["completed_at"] = now_iso()
    elif to == "prepared" and cur == "loaded":
        from input_rules import reason_problem
        reason = (payload.get("reason") or note or "").strip()
        if reason_problem(reason, label="Alasan bongkar muatan (kembali ke Disiapkan)"):
            raise ValueError(reason_problem(reason, label="Alasan bongkar muatan (kembali ke Disiapkan)"))
        upd["loaded_at"] = None
        note = f"Dibongkar / kembali ke Disiapkan: {reason}"
    elif to == "prepared":
        upd["fail_reason"] = ""
        note = note or "Dijadwalkan ulang setelah gagal kirim"
    # FIX-3b (STM-OUT-6) — CAS status asal: dua transisi bersamaan (diterima ↔ gagal) tidak saling menimpa.
    # P1-B — berangkat: armadanya dinilai dan dipakai sambil dipegang, dan harus masih armada yang dinilai itu.
    berangkat = to == "in_transit" and doc.get("mode") == "own_fleet"
    armada_ = {k: doc.get(k) for k in ("vehicle_id", "driver_user_id")} if berangkat else {}
    async with kendaraan_service.pegang_armada(**armada_):
        if berangkat and not dinilai:
            pj = doc.get("perjalanan_id") or ""
            if doc.get("vehicle_id"):
                await kendaraan_service.boleh_dipakai(doc["vehicle_id"], pj, "" if pj else doc.get("entity_id", ""), kecuali=delivery_id)
            await sopir_kosong(doc.get("driver_user_id", ""), delivery_id, pj)
        res = await pintu_status.tulis(COLL, {"id": delivery_id, "status": cur, "digantikan": None, **armada_}, {
            "$set": upd, "$push": {"timeline": _event("status", actor_name, note, from_status=cur, to_status=to)}})
    if not res.modified_count:
        raise ValueError("Status pengiriman baru saja berubah oleh pengguna lain — muat ulang layar.")
    await db.shipments.update_many({"id": {"$in": doc.get("shipment_ids") or []}},
                                   {"$set": {"logistics_status": to}})
    if to in ("in_transit", "delivered", "completed"):
        await _close_gate_sessions(doc, "shipment_departed" if to == "in_transit" else f"shipment_{to}")
    # Armada: kendaraan otomatis 'dalam perjalanan' saat berangkat, dilepas saat tiba/gagal/selesai.
    # G4-A — satu perjalanan = satu pemakaian kendaraan: dilepas sesudah tidak ada lagi kirimannya di jalan.
    from services import perjalanan_service
    pj = doc.get("perjalanan_id") or ""
    if to == "in_transit":
        await fleet.mark_on_trip(doc.get("vehicle_id", ""), pj or delivery_id)
    elif to in ("delivered", "failed", "completed", "prepared") and not (pj and await perjalanan_service.masih_di_jalan(pj)):
        await fleet.release(pj or delivery_id)
    if pj and to in ("in_transit", "delivered", "failed", "completed"):
        await perjalanan_service.segarkan(pj)
    if to in ("delivered", "failed"):
        await _notify_sales(doc, to, note, actor_name)
    if to in ("in_transit", "failed"):
        await _catat_di_pesanan(doc, to, upd["updated_at"], note, actor_name)
    if to in ("delivered", "completed"):
        # F-06 (keputusan owner Q-01a) — semua SJ SO ber-POD → SO otomatis Terkirim (aktor = petugas POD).
        from services import so_delivery_service as _sod
        await _sod.on_pod(order_ids_of(doc), actor_name)
        if to == "delivered":
            await _catat_di_pesanan(doc, to, upd["updated_at"], f"diterima {receiver}" if receiver else f"sampai menurut {doc.get('courier_name') or 'ekspedisinya'}", actor_name)
        for oid in order_ids_of(doc):
            try:
                from services import special_order_phase2 as _p2
                await _p2.on_delivered(oid)
            except Exception as exc:  # noqa: BLE001
                logger.warning("[transition] efek samping gagal diabaikan: %s", exc)  # KN-C10
    return await get_delivery(delivery_id)


async def pickup_handover(delivery_id: str, payload: Dict[str, Any], actor_name: str) -> Dict[str, Any]:
    """Serah terima ke pelanggan yang ambil sendiri: kode pickup HARUS cocok + identitas pengambil."""
    doc = await _get(delivery_id)
    if doc.get("mode") != "self_pickup":
        raise ValueError("Serah terima hanya untuk pengiriman 'Diambil pelanggan'.")
    if doc.get("status") != "prepared":
        raise ValueError(f"Barang sudah berstatus '{_status_label(doc)}'.")
    code = (payload.get("pickup_code") or "").strip().upper().replace(" ", "").replace("-", "")
    picker = (payload.get("picker_name") or "").strip()
    id_no = (payload.get("picker_id_no") or "").strip()
    if code != (doc.get("pickup_code") or ""):
        await db[COLL].update_one({"id": delivery_id}, {
            "$inc": {"pickup_attempts": 1}, "$set": {"updated_at": now_iso()},
            "$push": {"timeline": _event("pickup_code_rejected", actor_name, f"Kode salah oleh pengambil '{picker or '-'}'")}})
        raise ValueError("Kodenya tidak cocok, jadi barang belum boleh diserahkan. Minta pelanggan menunjukkan kode dari sales.")
    if len(picker) < 2:
        raise ValueError("Nama pengambil wajib diisi.")
    pod = {"receiver_name": picker, "id_no": id_no, "received_at": now_iso(), "note": (payload.get("note") or "").strip(),
           "by": actor_name, "at": now_iso(), "verified_by_code": True}
    res = await pintu_status.tulis(COLL, {"id": delivery_id, "status": "prepared"}, {   # FIX-3b (STM-OUT-6) — CAS
        "$set": {"status": "delivered", "delivered_at": now_iso(), "pod": pod, "updated_at": now_iso()},
        "$push": {"timeline": _event("status", actor_name,
                                     f"Diserahkan ke {picker}" + (f" (ID {id_no})" if id_no else "") + " — kode pickup tervalidasi",
                                     from_status="prepared", to_status="delivered")}})
    if not res.modified_count:
        raise ValueError("Barang baru saja diserahkan / berubah status oleh pengguna lain — muat ulang layar.")
    await db.shipments.update_many({"id": {"$in": doc.get("shipment_ids") or []}}, {"$set": {"logistics_status": "delivered"}})
    await _close_gate_sessions(doc, "shipment_picked_up")
    await _notify_sales(doc, "delivered", f"diambil oleh {picker}", actor_name)
    from services import so_delivery_service as _sod   # F-06 — serah terima = POD
    await _sod.on_pod(order_ids_of(doc), actor_name)
    await _catat_di_pesanan(doc, "delivered", pod["at"], f"diambil {picker}", actor_name)
    if doc.get("order_id"):  # CX-12 — pickup memakai kebijakan fulfillment yang sama
        try:
            from services import special_order_phase2 as _p2
            await _p2.on_delivered(doc["order_id"])
        except Exception as exc:  # noqa: BLE001
            logger.warning("[pickup_handover] efek samping gagal diabaikan: %s", exc)
    return await get_delivery(delivery_id)


_DI_PESANAN = {"in_transit": "berangkat", "failed": "gagal_kirim", "delivered": "diterima_sebagian"}


async def _catat_di_pesanan(doc: Dict[str, Any], ke: str, pada: str, isi: str, actor_name: str) -> None:
    """Berangkat, gagal, dan diterima sebagian di riwayat pesanannya. Diterima semua sudah tampil sebagai status pesanannya."""
    from services.perjalanan_service import sebut
    for oid in order_ids_of(doc):
        if ke == "delivered" and (await db.sales_orders.find_one({"id": oid}, {"_id": 0, "status": 1}) or {}).get("status") == "done":
            continue
        sj = await db.shipments.distinct("shipment_no", {"id": {"$in": doc.get("shipment_ids") or []}, "order_id": oid})
        rinci = " · ".join(x for x in (sebut(doc) if ke == "in_transit" else "", isi) if x)
        await catat_di_pesanan(oid, _DI_PESANAN[ke], f"{doc['id']}:{ke}:{pada}", f"{', '.join(sj) or doc.get('number', '')}: {rinci}.",
                               aktor=actor_name)


async def _close_gate_sessions(doc: Dict[str, Any], trigger: str) -> None:
    """PREP-D2 (K-RFID-10) — SJ berangkat / diserahkan → sesi gate OUT tiap SJ dinilai (roll yang tidak terbaca gate &
    tidak tercakup cek muat handheld → antrean periksa admin gudang). Best-effort; gedung tanpa gate dilewati."""
    from services import gate_txn_service as _gt
    for sid in doc.get("shipment_ids") or []:
        await _gt.safe_close("shipment", sid, ("out",), trigger)


async def _notify_sales(doc: Dict[str, Any], to: str, note: str, actor_name: str) -> None:
    """L-9 — sales / admin sales tahu saat kiriman TERKIRIM atau GAGAL tanpa membuka Logistik."""
    try:
        from services import notification_service as notif
        label = ("DISERAHKAN" if doc.get("mode") == "self_pickup" else "TERKIRIM") if to == "delivered" else "GAGAL KIRIM"
        body = (f"{doc.get('number')} · {doc.get('order_number')} · {doc.get('customer_name')}"
                + (f" — {note}" if note else "") + f" (oleh {actor_name})")
        await notif.create_addressed(
            roles=("sales", "sales_admin"), entity_id=doc.get("entity_id"),
            notif_type=f"logistics_{to}", title=f"Pengiriman {label}: {doc.get('order_number')}",
            body=body, severity="info" if to == "delivered" else "warning",
            link="orders", ref=f"{doc.get('id')}:{to}")
    except Exception as exc:  # noqa: BLE001
        print(f"[logistics] notifikasi {to} gagal: {exc}")


async def ikut_rencana(delivery_id: str, shipment_ids: List[str], r: Dict[str, Any], tujuan: Dict[str, Any],
                       actor: Dict[str, Any]) -> None:
    """G4-A — kiriman yang diputuskan ulang logistik (alamat, tanggal, kirim ↔ ambil): pengirimannya mengikuti. Hanya yang
    belum berangkat. Pengiriman gabungan tetap jalan untuk kiriman lain; yang berubah cara dikeluarkan darinya."""
    doc = await _get(delivery_id)
    if doc["status"] not in ("prepared", "loaded", "failed"):
        return
    ambil, dulu = r["cara"] == "ambil", doc.get("mode") == "self_pickup"
    if doc["status"] == "loaded" and ambil != dulu:
        raise ValueError(f"{doc['number']} sudah dimuat. Turunkan dulu barangnya (kembalikan ke Disiapkan), baru ganti caranya.")
    if ambil != dulu and set(doc.get("shipment_ids") or []) - set(shipment_ids):
        await keluarkan_sj(delivery_id, shipment_ids, actor, "cara kirimnya diganti")
        return   # surat jalannya kembali ke daftar "belum diangkut" dengan cara yang baru
    alamat = _addr_text(tujuan)
    upd: Dict[str, Any] = {"updated_at": now_iso(), "fulfillment_method": r["cara"]}
    if ambil:
        upd.update({"mode": "self_pickup", "destination": "", "pickup_date": r["tanggal"], "eta": r["tanggal"],
                    **({"truk_gagal": doc["perjalanan_id"]} if doc.get("departed_at") and doc.get("perjalanan_id") else {}),
                    # truknya sudah jalan: siapa yang mengangkut tetap tercatat untuk ongkirnya (`ongkir_service.sumber`)
                    **({"angkut_gagal": {k: doc.get(k) or "" for k in ("mode", "vehicle_plate", "courier_name", "ekspedisi_id", "tracking_no")}}
                       if doc.get("departed_at") and not dulu else {}),
                    **({} if dulu else {"pickup_code": gen_pickup_code(), "pickup_attempts": 0}),
                    **{k: "" for k in ("vehicle_id", "vehicle_plate", "driver_name", "driver_user_id", "courier_name", "ekspedisi_id",
                                       "service_level", "tracking_no", "perjalanan_id")}})
    else:
        upd.update({"receiver_name_hint": tujuan.get("recipient_name") or doc.get("receiver_name_hint", ""),
                    "receiver_phone": tujuan.get("phone") or doc.get("receiver_phone", "")})
        if not doc.get("is_multi_order"):
            upd["destination"] = alamat
        if r["tanggal"]:
            upd["eta"] = r["tanggal"]
        if dulu:
            k = r.get("kurir") or {}
            upd.update({"mode": "own_fleet" if k.get("jenis") == "armada" else "expedition", "pickup_code": "", "pickup_date": "",
                        "courier_name": k.get("ekspedisi_nama") or ("Kurir pelanggan" if k.get("jenis") == "kurir_pelanggan" else ""),
                        "ekspedisi_id": k.get("ekspedisi_id") or "", "service_level": k.get("layanan") or ""})
    if ambil != dulu and doc["status"] == "failed":
        upd.update({"status": "prepared", "fail_reason": ""})
    orders = [{**o, "destination": "" if ambil else alamat} if set(o.get("shipment_ids") or []) & set(shipment_ids) else o
              for o in doc.get("orders") or []]
    res = await pintu_status.tulis(COLL, {"id": delivery_id, "status": doc["status"]}, {
        "$set": {**upd, "orders": orders}, "$push": {"timeline": _event("updated", actor.get("name", ""), "Mengikuti rencana kirim yang baru")}})
    if not res.modified_count:
        raise ValueError("Status pengiriman baru saja berubah. Muat ulang layar.")
    if "mode" in upd:
        await db.shipments.update_many({"logistics_id": delivery_id}, {"$set": {"logistics_mode": upd["mode"],
                                                                                "logistics_status": upd.get("status", doc["status"])}})


async def keluarkan_sj(delivery_id: str, shipment_ids: List[str], actor: Dict[str, Any], sebab: str) -> None:
    """Cabut surat jalan dari pengiriman yang belum berangkat; pengiriman yang jadi kosong dibatalkan. Aman diulang."""
    doc = await db[COLL].find_one({"id": delivery_id}, {"_id": 0})
    if not doc or doc["status"] not in ("prepared", "loaded", "failed", "cancelled"):
        raise ValueError("Pengirimannya sudah berangkat, jadi surat jalannya tidak bisa dikeluarkan.")
    sisa = [s for s in doc.get("shipment_ids") or [] if s not in set(shipment_ids)]
    nomor = {s["id"]: s.get("shipment_no", "") async for s in db.shipments.find({"id": {"$in": doc.get("shipment_ids") or []}},
                                                                                {"_id": 0, "id": 1, "shipment_no": 1})}
    orders = []
    for o in doc.get("orders") or []:
        ids = [s for s in o.get("shipment_ids") or [] if s in sisa]
        if ids:
            orders.append({**o, "shipment_ids": ids, "shipment_nos": list(dict.fromkeys(nomor.get(s, "") for s in ids))})
    upd: Dict[str, Any] = {"shipment_ids": sisa, "shipment_nos": list(dict.fromkeys(nomor.get(s, "") for s in sisa)),
                           "orders": orders, "updated_at": now_iso()}
    if orders:
        upd.update({"order_ids": [o["order_id"] for o in orders], "order_id": orders[0]["order_id"],
                    "is_multi_order": len(orders) > 1, "order_number": ", ".join(o.get("order_number", "") for o in orders),
                    "customer_name": "; ".join(dict.fromkeys(o.get("customer_name", "") for o in orders))})
    if not sisa:
        upd["status"] = "cancelled"
    if doc.get("departed_at"):      # truknya sudah jalan: ongkirnya tetap bisa dicatat (`ongkir_service._dibawa`)
        upd["sj_gagal"] = list(dict.fromkeys([*(doc.get("sj_gagal") or []), *(s for s in doc.get("shipment_ids") or [] if s not in sisa)]))
    if doc["status"] != "cancelled":
        await pintu_status.tulis(COLL, {"id": delivery_id, "status": doc["status"]}, {
            "$set": upd, "$push": {"timeline": _event("shipment_removed", actor.get("name", ""), sebab)}})
    await db.shipments.update_many({"id": {"$in": shipment_ids}, "logistics_id": delivery_id}, {"$set": {
        "logistics_id": None, "logistics_number": None, "logistics_status": None, "logistics_mode": None}})


async def set_my_route(ids: List[str], actor_id: str) -> int:
    """Sopir menyusun urutan tujuan miliknya sendiri: route_order = 1..n sesuai daftar."""
    n = 0
    for i, did in enumerate([x for x in ids if x], start=1):
        # L-3 — hanya pengiriman AKTIF; data mati (terkirim/selesai) tidak disentuh.
        res = await db[COLL].update_one({"id": did, "driver_user_id": actor_id,
                                         "status": {"$in": list(ACTIVE_STATUSES)}},
                                        {"$set": {"route_order": i, "updated_at": now_iso()}})
        n += res.matched_count
    return n


async def list_drivers(entity_id: Any) -> List[Dict[str, Any]]:
    q = {"role": {"$in": roles_in_category("sopir")}, "status": {"$ne": "inactive"}}   # PR-T4 — kategori kerja
    if entity_id and entity_id != "all":   # G3-A — kosong = semua PT (meja kirim gudang)
        q["$or"] = [{"allowed_entity_ids": {"$in": entity_id} if isinstance(entity_id, list) else entity_id},
                    {"allowed_entity_ids": {"$in": [None, []]}}]
    rows = await db.users.find(q, {"_id": 0, "id": 1, "name": 1, "phone": 1}).sort("name", 1).to_list(200)
    return [safe_doc(r) for r in rows]


async def for_order(order_id: str) -> List[Dict[str, Any]]:
    """Ringkasan pelacakan untuk Perjalanan Pesanan (read-only)."""
    rows = await db[COLL].find({"$or": [{"order_id": order_id}, {"order_ids": order_id}]}, {"_id": 0, "photos": 0, "timeline": 0}) \
        .sort("created_at", 1).to_list(50)
    return [_enrich(safe_doc(r)) for r in rows]
