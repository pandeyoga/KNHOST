"""Roll service (Fase 0.5) — Roll-as-SSOT inventory engine.

Implementasi fondasi KN_15:
- `inventory_rolls` = SSOT fisik (1 dokumen = 1 roll). Prefix `roll_`.
- `inventory_balances` = PROYEKSI yang di-rebuild dari rolls (key 3-bagian:
  product_id + warehouse_id + owner_entity_id), bucket DETAIL (KN_15 §3.4).
- Reservasi terjadi di LEVEL ROLL (atomic find_one_and_update available→reserved),
  owner-scoped (roll hanya boleh dijual entitas pemiliknya).

Catatan: alokasi penuh (configurable policy + mixed-lot confirmation UI +
inter-company transfer) adalah Fase 1. Di sini fondasi: owner-scoped + FEFO +
single-warehouse preference + split roll saat reservasi parsial.
"""
from typing import Any, Awaitable, Callable, Dict, Iterable, List, Optional, Set, Tuple
import asyncio
import random
import re
import logging
from fastapi import HTTPException
from pymongo import ReturnDocument
from pymongo.errors import DuplicateKeyError
from db import db
from core_utils import now_iso, new_id, to_cents, DEFAULT_ENTITY_ID
from services import baris_saldo
from services import harga_roll   # GUDANG-1 — panjang berubah hanya bila harga yang dibaca masih sama
from services import baca_sekali   # G5-D — gudang & lokasi sekali baca selama satu checkout
from services import movement_label_service as _mlabel   # E5.3/E-9 — nama singkat badan usaha
from services import roll_state as _rs   # FIX-10 (SSOT-1) — satu penulis status roll
logger = logging.getLogger(__name__)

# ── INV-ROLL-01 — SATU sumber nomor roll ─────────────────────────────────────
# MASALAH YANG DISELESAIKAN (terukur pada data demo 2026-08-18, 59 roll):
#   Nomor roll dibuat di SEMBILAN tempat dengan EMPAT cara berbeda, dan tiga di
#   antaranya bisa menghasilkan nomor yang sama untuk kain yang BERBEDA:
#     1. `generate_rolls_from_balances` memakai penghitung LOKAL (`seq={"n":0}`)
#        → setiap pemanggilan memulai lagi dari `RL-00001`.
#     2. Penerimaan gudang memakai `count_documents({})+1` → begitu ada roll yang
#        dihapus/di-consume, atau ada roll ber-prefix lain (`RTN-`), nomornya
#        menabrak nomor yang sudah dipakai.
#     3. Potongan roll (cut/split) menyalin dokumen induk apa adanya
#        (`dict(roll)`) sehingga potongan MEWARISI nomor induknya.
#   Hasil terukur: 3 nomor dipakai oleh 10 roll — termasuk `RL-00002` yang
#   dipegang DUA badan usaha berbeda (KSC 140 yard & Kanda 7 yard) dan `RL-00042`
#   yang dipakai 4 roll. Operator yang memindai/mencari "RL-00002" tidak bisa tahu
#   kain mana yang ia pegang, dan nomor pada label fisik berhenti menjadi identitas.
#   Tak ada satu pun error/uji yang gagal karena nomor tak pernah dijaga unik.
ROLL_NO_PREFIX = "RL-"
_ROLL_SEQ_KEY = {"entity_id": "_global", "doc_type": "ROLL"}


async def tulis_hasil_ukur(roll: Dict[str, Any], panjang: float, isi: Dict[str, Any], riwayat_mutu: Optional[Dict[str, Any]] = None) -> Optional[Dict[str, Any]]:
    """Barang datang: hasil ukur mengganti panjang dari label selama rollnya belum menjadi stok dan ukurannya belum diubah orang lain. None = sudah berubah.
    Nilainya: roll `receiving` belum dihitung sebagai persediaan (`gl_service.OWNED_ROLL_STATUSES`). Harga per satuannya bisa sudah terisi (pengisi harga saat server menyala);
    harga itu tidak bergantung pada panjangnya, dan diganti harga PO saat penerimaannya diposting."""
    async def tulis(r: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        return await db.inventory_rolls.find_one_and_update(
            {"id": r["id"], "status": "receiving", "actual_task_qty": roll.get("actual_task_qty"), **harga_roll.syarat(r)},
            {"$set": {**isi, "length_initial": round(panjang, 2), "length_remaining": round(panjang, 2), "updated_at": now_iso()},
             **({"$push": {"grade_history": riwayat_mutu}} if riwayat_mutu else {})}, projection={"_id": 0}, return_document=ReturnDocument.AFTER)
    return (await harga_roll.dengan_harga_terbaru(roll, tulis))[0]


async def next_roll_no(prefix: str = ROLL_NO_PREFIX, width: int = 5) -> str:
    """Nomor roll berikutnya dari sequence ATOMIK bersama (`number_sequences`).

    Deletion-safe (tidak menghitung dokumen) dan aman terhadap penerimaan paralel
    (`$inc` atomik), berbeda dari `count_documents()+1` yang dipakai sebelumnya.
    """
    key = dict(_ROLL_SEQ_KEY, prefix=prefix)
    q = {k: key[k] for k in ("entity_id", "doc_type")}
    q["prefix"] = prefix
    if not await db.number_sequences.find_one(q):
        # Inisialisasi sekali dari nomor tertinggi yang SUDAH ada supaya nomor baru
        # tidak menabrak data lama (termasuk data yang di-seed).
        top = 0
        pat = re.compile(rf"^{re.escape(prefix)}(\d+)$")
        async for d in db.inventory_rolls.find(
                {"roll_no": {"$regex": f"^{re.escape(prefix)}[0-9]+$"}},
                {"_id": 0, "roll_no": 1}):
            m = pat.match(str(d.get("roll_no") or ""))
            if m:
                top = max(top, int(m.group(1)))
        await db.number_sequences.update_one(
            q, {"$setOnInsert": {**q, "last_no": top, "created_at": now_iso()}}, upsert=True)
    seq = await db.number_sequences.find_one_and_update(
        q, {"$inc": {"last_no": 1}, "$set": {"updated_at": now_iso()}},
        return_document=ReturnDocument.AFTER)
    return f"{prefix}{seq['last_no']:0{width}d}"


async def child_roll_no(parent_no: str) -> str:
    """Nomor untuk POTONGAN roll: `RL-00002-1`, `RL-00002-2`, …

    Potongan adalah kain FISIK baru (induknya tetap ada dengan panjang berkurang),
    jadi ia butuh label sendiri. Nomornya sengaja MEWARISI nomor induk sebagai awalan
    supaya asal potongan tetap terbaca di rak tanpa membuka aplikasi.
    """
    base = (parent_no or "").strip()
    if not base:
        return await next_roll_no()
    # L08 LN-082 — sequence ATOMIK per induk (bukan hitung dokumen): dua potongan bersamaan
    # dari induk yang sama selalu mendapat nomor berbeda dan berurutan.
    q = {"entity_id": "_global", "doc_type": f"ROLL_CHILD:{base}", "prefix": base}
    if not await db.number_sequences.find_one(q, {"_id": 1}):
        top = 0
        pat = re.compile(rf"^{re.escape(base)}-(\d+)$")
        async for d in db.inventory_rolls.find({"roll_no": {"$regex": f"^{re.escape(base)}-[0-9]+$"}},
                                               {"_id": 0, "roll_no": 1}):
            m = pat.match(str(d.get("roll_no") or ""))
            if m:
                top = max(top, int(m.group(1)))
        try:
            await db.number_sequences.update_one(
                q, {"$setOnInsert": {**q, "last_no": top, "created_at": now_iso()}}, upsert=True)
        except DuplicateKeyError:
            pass   # inisialisasi paralel: dokumen sequence sudah dibuat pemanggil lain
    seq = await db.number_sequences.find_one_and_update(
        q, {"$inc": {"last_no": 1}, "$set": {"updated_at": now_iso()}}, return_document=ReturnDocument.AFTER)
    return f"{base}-{seq['last_no']}"


async def insert_child_roll(child: Dict[str, Any], parent: Dict[str, Any],
                            weight_basis: Optional[Dict[str, float]] = None) -> Dict[str, Any]:
    """Simpan POTONGAN roll dengan nomor & satuannya SENDIRI (INV-ROLL-01).

    SATU pintu untuk semua jalur cut/split (reservasi parsial, kirim sebagian,
    transfer sebagian, pindah bucket, keputusan QC). Sebelum ini setiap jalur
    memanggil `insert_one(dict(child))` sendiri — sembilan salinan yang semuanya
    lupa memberi nomor baru.
    """
    doc = dict(child)
    doc.pop("_id", None)
    # WM-02/WM-05 — reservasi panjang & klaim perpindahan milik INDUK, tidak ikut ke potongan.
    # ADAPTASI P1b (tinjauan 2) — jejak gabung potongan BKL (`merged_children`, pegangan `merge_into`) juga milik induk.
    for k in ("length_reservations", "length_reserved", "active_movement", "weight_split_children", "merged_children",
              "merge_into", "belah_tertunda"):
        doc.pop(k, None)
    # FIX-10 — potongan adalah roll baru: jejak status induk tidak diwarisi; status lahir wajib dikenal.
    _rs.assert_known(doc.get("status") or "")
    from services.roll_hold_service import lahirkan
    doc = lahirkan(doc)   # potongan roll yang masih ditahan ikut ditahan
    doc["status_history"] = [_rs.history_entry(doc["status"], "", reason=(
        f"potongan dari roll {parent.get('roll_no') or parent.get('id') or ''}").strip(), action="split")]
    if doc.get("status") not in ("available", "blocked") and (doc.get("reserved_ref") or {}).get("type") != "wh_transfer":
        doc["earmarked_for"] = None  # pegging hanya bermakna pada roll tersedia, yang menunggu tahanannya lepas, atau yang pindah gudang (PP-06)
    doc["roll_no"] = await child_roll_no(parent.get("roll_no") or "")
    # P-1 (INV-RFID-01) — potongan adalah BENDA FISIK BARU: tidak mewarisi tag RFID induk.
    # Ia muncul di /rfid/untagged-rolls sampai gudang menempel tag sendiri.
    doc["rfid_tag_id"] = None
    if not doc.get("unit"):
        doc["unit"] = parent.get("unit") or "meter"
    # KN-B17 — jejak induk: biaya masuk (landed cost) yang datang SETELAH roll dipecah
    # harus ikut mendarat di potongannya (lihat landed_cost_service.apply_allocations).
    # AX-07 — parent LANGSUNG selalu roll yang dipotong (salinan dict(parent) membawa kakek)
    doc["parent_roll_id"] = parent.get("id")
    doc["root_roll_id"] = parent.get("root_roll_id") or parent.get("id")
    _split_weight(doc, parent, weight_basis)
    # WM-01 — potongan bersamaan dapat memilih nomor yang sama; ulangi dengan nomor baru supaya
    # induk yang sudah dikurangi tidak kehilangan potongannya (DuplicateKey = stok hilang).
    from pymongo.errors import DuplicateKeyError
    for _ in range(20):
        try:
            await db.inventory_rolls.insert_one(dict(doc))
            return await _lahir(parent, doc)
        except DuplicateKeyError as exc:
            if "roll_no" not in str(exc):
                raise
            doc["roll_no"] = await child_roll_no(parent.get("roll_no") or "")
    doc["roll_no"] = await next_roll_no()
    await db.inventory_rolls.insert_one(dict(doc))
    return await _lahir(parent, doc)


async def _lahir(parent: Dict[str, Any], doc: Dict[str, Any]) -> Dict[str, Any]:
    """Sesudah potongan tersimpan: berat induk, penanda belahan, dan (G3-C) tahanan yang masuk ke induk sesudah induk dibaca."""
    await apply_parent_split_weight(parent, doc)
    await _belah_tuntas(parent, doc["id"])
    kini = await db.inventory_rolls.find_one({"id": parent.get("id")}, {"_id": 0, "tahanan_rev": 1}) or {}
    if kini.get("tahanan_rev") != parent.get("tahanan_rev"):
        from services.roll_hold_service import ikutkan
        await ikutkan(parent["id"], doc["id"])
        doc = await db.inventory_rolls.find_one({"id": doc["id"]}, {"_id": 0}) or doc
    return doc


# ── G7-T — belah roll tahan mati ─────────────────────────────────────────────────────────────────────────────────────
# Membelah roll = dua tulisan: induk dipendekkan, lalu potongannya lahir. Mati di antaranya = kain hilang dari catatan.
# Tulisan pertama kini ikut menitipkan calon potongannya di induk (`belah_tertunda`); yang tertinggal dilahirkan
# `lanjutkan_belah`. Pola yang sama dengan `pending_cut_ops` (potong fisik).
def tanda_belah(child: Dict[str, Any], parent: Dict[str, Any], ref_id: str = "") -> Dict[str, Any]:
    return {"id": child["id"], "ref": ref_id, "at": now_iso(), "rev": parent.get("tahanan_rev"),
            "anak": {k: v for k, v in child.items() if k not in ("_id", "status_history", "belah_tertunda")},
            "basis": {"w": float(parent.get("weight_kg") or 0), "len": float(parent.get("length_remaining") or 0)}}


async def _belah_tuntas(parent: Dict[str, Any], child_id: str) -> None:
    await db.inventory_rolls.update_one({"id": parent.get("id"), "belah_tertunda.id": child_id},
                                        {"$pull": {"belah_tertunda": {"id": child_id}}})


async def lanjutkan_belah(ref_id: str = "") -> int:
    """Lahirkan potongan yang tertinggal: milik `ref_id` (pemanggil memegang kuncinya), atau semua yang sudah lama."""
    from services.niat import batas_basi
    q = {"belah_tertunda.ref": ref_id} if ref_id else {"belah_tertunda.at": {"$lt": batas_basi()}}
    n = 0
    for induk in await db.inventory_rolls.find(q, {"_id": 0}).to_list(1000):
        for b in induk.get("belah_tertunda") or []:
            if (b.get("ref") != ref_id) if ref_id else (b.get("at", "") >= batas_basi()):
                continue
            anak = await db.inventory_rolls.find_one({"id": b["id"]}, {"_id": 0})
            if anak:
                await apply_parent_split_weight(induk, anak)
                await _belah_tuntas(induk, b["id"])
            else:
                await insert_child_roll(b["anak"], {**induk, "tahanan_rev": b.get("rev")}, b["basis"])
            await rebuild_balance(induk["product_id"], induk["warehouse_id"], induk["owner_entity_id"])
            n += 1
    return n


async def lahirkan_potongan(child: Dict[str, Any], parent: Dict[str, Any], weight_basis: Dict[str, float]) -> Dict[str, Any]:
    """G7-T2 — `insert_child_roll` untuk potongan ber-id tetap: yang sudah lahir sebelum server mati tinggal dituntaskan."""
    ada = await db.inventory_rolls.find_one({"id": child["id"]}, {"_id": 0})
    return await _lahir(parent, ada) if ada else await insert_child_roll(child, parent, weight_basis)


def _split_weight(doc: Dict[str, Any], parent: Dict[str, Any],
                  basis: Optional[Dict[str, float]] = None) -> Optional[float]:
    """W2-019 / G3 V3-WEIGHT-01 — potongan mendapat estimasi proporsional dari kepadatan berat
    (berat ÷ panjang) satu snapshot konsisten induk SEBELUM dipotong; tidak disalin utuh."""
    pw = float((basis or {}).get("w", parent.get("weight_kg")) or 0)
    plen = float((basis or {}).get("len", parent.get("length_remaining")) or 0)
    clen = float(doc.get("length_remaining") or 0)
    if pw <= 0 or plen <= 0 or clen <= 0 or clen >= plen:
        doc.pop("weight_provenance", None)
        return None
    cw = round(pw * clen / plen, 3)
    doc["weight_kg"] = cw
    doc["weight_provenance"] = {"type": "estimated_proportional", "estimated": True,
                                "from_roll_id": parent.get("id"), "parent_weight_kg": pw, "parent_length": plen}
    if isinstance(doc.get("secondary_measures"), dict) and "kg" in doc["secondary_measures"]:
        doc["secondary_measures"] = {**doc["secondary_measures"], "kg": cw}
    return cw


async def apply_parent_split_weight(parent: Dict[str, Any], child: Dict[str, Any]) -> None:
    """G3 V3-WEIGHT-01 — kurangi berat induk ATOMIK dari nilai live (bukan $set snapshot lama),
    idempoten per potongan lewat `weight_split_children`."""
    prov = child.get("weight_provenance") or {}
    if prov.get("type") != "estimated_proportional" or prov.get("from_roll_id") != parent.get("id"):
        return
    cw = float(child.get("weight_kg") or 0)
    if cw <= 0:
        return
    new_w = {"$round": [{"$max": [0, {"$subtract": [{"$ifNull": ["$weight_kg", 0]}, cw]}]}, 3]}
    s: Dict[str, Any] = {"weight_kg": new_w, "weight_estimated": True,
                         "weight_split_children": {"$concatArrays": [
                             {"$ifNull": ["$weight_split_children", []]}, [child["id"]]]}}
    if isinstance(parent.get("secondary_measures"), dict) and "kg" in parent["secondary_measures"]:
        s["secondary_measures.kg"] = new_w
    upd = await db.inventory_rolls.find_one_and_update(
        {"id": parent.get("id"), "weight_split_children": {"$ne": child["id"]}}, [{"$set": s}],
        projection={"_id": 0, "weight_kg": 1, "secondary_measures": 1}, return_document=ReturnDocument.AFTER)
    if upd:
        parent["weight_kg"] = upd.get("weight_kg")
        if "secondary_measures" in upd:
            parent["secondary_measures"] = upd["secondary_measures"]


# ── Taksonomi status (KN_15 §3.4) ────────────────────────────────────────────
# Bucket FISIK di gudang (menyusun on_hand)
from services.tolerances import QTY_EPS  # KN-A13 — toleransi bersama

# KN-A11 — SATU definisi "PO masih terbuka / stok dalam perjalanan" untuk papan Stok/ATP,
# Fulfillment Wizard, dan stock_bucket. `waiting_approval` sengaja TIDAK dihitung (belum
# pasti dibeli); `receiving` dihitung karena sisa yang belum diterima memang masih di jalan.
OPEN_PO_STATUSES = ["pending", "created", "approved", "sent", "receiving", "partial"]   # G3 D4-SUPPLY-01

PHYSICAL_STATUS_TO_BUCKET = {
    "available": "available_qty",
    "reserved": "reserved_qty",
    "committed": "committed_qty",
    "picked": "picked_qty",
    "packed": "packed_qty",
    "hold": "hold_qty",            # F2 — soft hold / pending SO (fisik di gudang, tak tersedia)
    "wip": "wip_qty",             # F2 — work-in-progress (sedang diproses/produksi)
    "quarantine": "quarantine_qty",
    "blocked": "blocked_qty",
    "damaged": "damaged_qty",
}
# KN-C05 — SATU sumber "stok fisik di gudang" untuk saldo gudang, rekonsiliasi GL, dan WAC.
PHYSICAL_ROLL_STATUSES = list(PHYSICAL_STATUS_TO_BUCKET.keys())
# Bucket OWNED tapi FISIK di luar gudang (masuk owned, BUKAN on_hand/at-warehouse)
OFFSITE_OWNED_STATUS_TO_BUCKET = {
    "subcon": "subcon_qty",       # M2 — WIP-at-vendor (makloon): owned, fisik di vendor, bukan ATP/on_hand
}
# Bucket TRANSIT/PIPELINE (di luar gudang fisik)
TRANSIT_STATUS_TO_BUCKET = {
    "in_transit_inbound": "in_transit_inbound_qty",
    "in_transit_transfer": "in_transit_transfer_qty",
    "in_transit_intercompany": "in_transit_intercompany_qty",
    "in_transit_sales": "in_transit_sales_qty",
}
ALL_BUCKETS = (list(PHYSICAL_STATUS_TO_BUCKET.values())
               + list(TRANSIT_STATUS_TO_BUCKET.values())
               + list(OFFSITE_OWNED_STATUS_TO_BUCKET.values()))
# Status roll yang menahan reservasi sebuah order (untuk release)
ORDER_HELD_STATUSES = ["reserved", "committed", "picked", "packed", "in_transit_sales"]
# FIX-3b (STM-OUT-1, invarian "roll di SJ aktif bukan stok tersedia") — status yang BOLEH dilepas kembali ke stok:
# roll yang sudah berangkat (`in_transit_sales`) hanya keluar lewat POD (`delivered`) atau retur, tidak pernah lewat
# pelepasan reservasi (batal/kedaluwarsa/eskalasi/override).
RELEASABLE_HELD_STATUSES = ["reserved", "committed", "picked", "packed"]

# KF-T7 (#49) — panjang maksimum roll sintetis saat stok lama tanpa rincian roll dipecah (dulu konstanta 150) kini
# pengaturan `inventory.split_roll_max_length`, dibaca `generate_rolls_from_balances`.


def _domain_snapshot(prod: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    """Snapshot domain (stage/fabric_type) produk → roll (Fase A PS-02, R7 SSOT).

    Delegasi ke `domain_registry.roll_domain_snapshot` agar tidak ada logika
    domain yang digandakan di service (INV-DOMAIN-05).
    """
    import domain_registry as dr
    return dr.roll_domain_snapshot(prod)


async def to_base_qty(prod: Dict[str, Any], qty: float, unit: Optional[str]) -> float:
    """KN-B16/B27 — kuantitas dalam `unit` → satuan dasar produk (identitas bila sama/kosong).
    Faktor dari master UoM (uom_service); konversi yang tidak tersedia → 400 (tidak diam-diam 1×)."""
    from services import uom_service as _u
    base = _u._norm(prod.get("base_unit") or "meter")
    u = _u._norm(unit or base)
    if not u or u == base:
        return float(qty)
    fixed = await _u.load_fixed_factors()
    return _u.convert(prod, float(qty), u, base, fixed, precision=4)


# ── Rebuild proyeksi balance dari rolls ──────────────────────────────────────

async def rebuild_balance(product_id: str, warehouse_id: str, owner_entity_id: str) -> Dict[str, Any]:
    """Hitung ulang satu segmen balance (product × warehouse × owner) dari rolls."""
    seg = {"product_id": product_id, "warehouse_id": warehouse_id, "owner_entity_id": owner_entity_id}
    # GN-13 — tiket rebuild diambil SEBELUM membaca roll; hasil hanya ditulis bila tidak ada
    # rebuild yang lebih baru sudah menulis (tidak ada snapshot lama menimpa yang baru).
    tk = await baris_saldo.tiket(seg)   # P2-B — satu baris per segmen
    my_ticket = int(tk.get("rebuild_ticket") or 0)
    # GN-12 — tanpa cap. FIX-5 — hanya field yang dihitung (dulu dokumen roll utuh ±0,6 KB × semua roll segmen,
    # termasuk roll terkirim/terpakai yang tetap dibaca untuk agregat lot).
    rolls = await db.inventory_rolls.find(seg, {"_id": 0, "id": 1, "status": 1, "length_remaining": 1, "unit": 1,
                                                "active_movement": 1, "length_reserved": 1,
                                                "length_reservations": 1, "lot_id": 1}).to_list(None)
    buckets = {b: 0.0 for b in ALL_BUCKETS}
    roll_counts = {b: 0 for b in ALL_BUCKETS}  # F2 (UoM SSOT) — jumlah roll per bucket
    makloon_locked = 0.0   # FIX-9 — bagian `reserved_qty` yang = kunci cadangan makloon (ref.type "makloon")
    # KN-B16 — saldo dijumlahkan dalam SATUAN DASAR produk: roll ber-unit lain (data lama /
    # impor) dikonversi, bukan dijumlahkan mentah bersama meter.
    _prod = await db.products.find_one({"id": product_id}, {"_id": 0, "base_unit": 1, "sku": 1, "uom_conversion": 1,
                                                            "kg_per_meter": 1, "gsm": 1, "width_cm": 1}) or {}
    _base = (_prod.get("base_unit") or "meter").lower()
    unconvertible = 0
    for r in rolls:
        status = r.get("status")
        length = float(r.get("length_remaining", 0) or 0)
        _ru = (r.get("unit") or _base).lower()
        if _ru != _base and length:
            try:
                length = await to_base_qty(_prod, length, _ru)
            except Exception as exc:  # noqa: BLE001
                # GN-13 — jangan campur panjang native ke bucket base unit; tandai saldo tidak valid
                logger.warning("[rebuild_balance] roll %s unit %s≠%s tak terkonversi: %s", r.get("id"), _ru, _base, exc)
                unconvertible += 1
                continue
        bucket = (PHYSICAL_STATUS_TO_BUCKET.get(status)
                  or TRANSIT_STATUS_TO_BUCKET.get(status)
                  or OFFSITE_OWNED_STATUS_TO_BUCKET.get(status))
        if bucket == "available_qty" and (r.get("active_movement") or {}).get("id"):
            bucket = "hold_qty"  # G3 D4-PA-01 — diklaim perpindahan (PA): fisik ada, tidak tersedia dijual
        raw_len = float(r.get("length_remaining", 0) or 0)
        if bucket == "available_qty" and float(r.get("length_reserved") or 0) > 0 and raw_len > 0:
            # WM-02 — panjang yang dipesan (belum dipotong) masuk bucket status reservasinya.
            ratio = length / raw_len
            for x in r.get("length_reservations") or []:
                b = PHYSICAL_STATUS_TO_BUCKET.get(x.get("status") or "reserved", "reserved_qty")
                q = float(x.get("qty") or 0) * ratio
                buckets[b] += q
                length -= q
                if (x.get("ref") or {}).get("type") == "makloon":
                    makloon_locked += q
        if bucket:
            buckets[bucket] += length
            if length > QTY_EPS:
                roll_counts[bucket] += 1
    physical = sum(buckets[b] for b in PHYSICAL_STATUS_TO_BUCKET.values())
    on_order = await _on_order_qty(product_id, warehouse_id, owner_entity_id)
    in_transit_total = sum(buckets[b] for b in TRANSIT_STATUS_TO_BUCKET.values())
    offsite_owned = sum(buckets[b] for b in OFFSITE_OWNED_STATUS_TO_BUCKET.values())  # M2 — WIP di vendor
    owned = physical + in_transit_total + offsite_owned
    incoming = on_order + buckets["in_transit_inbound_qty"]
    # KN-D11 — ATP memakai rumus tunggal atp_policy: available + incoming(horizon) − backorder aktif.
    from services import atp_policy as _atp
    # Backorder tanpa gudang tidak dikurangkan di tiap gudang (dihitung sekali di tingkat produk × PT).
    pending_demand = await _atp.pending_backorder_qty(product_id, owner_entity_id, warehouse_id, include_unassigned=False)
    atp = _atp.compute_atp(buckets["available_qty"], incoming, pending_demand)
    # F2 (UoM SSOT) — jumlah roll fisik di gudang & roll yang tersedia dijual
    on_hand_roll_count = sum(roll_counts[b] for b in PHYSICAL_STATUS_TO_BUCKET.values())
    doc = {
        "product_id": product_id, "warehouse_id": warehouse_id, "owner_entity_id": owner_entity_id,
        **buckets,
        "on_hand_qty": round(physical, 2),
        "in_transit_qty": round(in_transit_total, 2),  # legacy alias (total transit)
        "on_order_qty": round(on_order, 2),
        "owned_qty": round(owned, 2),
        "incoming_qty": round(incoming, 2),
        "atp_qty": round(atp, 2),
        "pending_demand_qty": pending_demand,
        "roll_count": roll_counts["available_qty"],   # F2 — jumlah roll TERSEDIA (siap dijual)
        "on_hand_roll_count": on_hand_roll_count,       # F2 — jumlah roll fisik di gudang
        "roll_counts": roll_counts,                     # F2 — detail count per-bucket
        # FIX-9 — panjang terkunci cadangan makloon (sudah termasuk di `reserved_qty`); `stock_figures` menampilkannya
        # di kelompok "Cadangan makloon", bukan "Dipesan".
        "makloon_locked_qty": round(makloon_locked, 2),
        "unconvertible_roll_count": unconvertible,
        "projection_valid": unconvertible == 0,
        "rebuild_applied": my_ticket,
        "updated_at": now_iso(),
    }
    # round bucket
    for b in ALL_BUCKETS:
        doc[b] = round(doc[b], 2)
    await db.inventory_balances.update_one(
        {**seg, "$or": [{"rebuild_applied": {"$lt": my_ticket}}, {"rebuild_applied": {"$exists": False}}]},
        {"$set": doc})
    if doc["available_qty"] > float(tk.get("available_qty") or 0) + QTY_EPS:   # G5-B — ada roll yang baru bebas atau lahir
        from services import pembagian
        await pembagian.catat([(owner_entity_id, product_id)])
    # FASE C — agregat lot ikut disegarkan dari roll segmen ini (split/merge/kirim roll
    # terjadi di banyak jalur; satu hook di sini menjaga INV-LOT-04 tetap hijau).
    lot_ids = {r.get("lot_id") for r in rolls if r.get("lot_id")}
    if lot_ids:
        try:
            from services import lot_service as _lots
            await _lots.recompute_many(list(lot_ids))
        except Exception as exc:  # noqa: BLE001 — proyeksi lot tidak boleh menggagalkan stok
            logger.warning("[rebuild_balance] efek samping gagal diabaikan: %s", exc)  # KN-C10
    return doc


async def _on_order_qty(product_id: str, warehouse_id: str, owner_entity_id: str) -> float:
    """Qty pipeline dari purchase_orders yang belum jadi roll (status belum receiving selesai)."""
    pos = await db.purchase_orders.find(
        {"warehouse_id": warehouse_id, "status": {"$in": OPEN_PO_STATUSES}, "items.product_id": product_id},
        {"_id": 0, "items": 1, "entity_id": 1, "expected_delivery_date": 1},
    ).to_list(None)   # FIX-2 — tanpa batas 500 senyap
    from services import atp_policy as _atp
    from services.stock_figures import po_open_base_qty
    await _atp.horizon_days()   # FIX-2 keputusan #4 — horizon = setelan
    total = 0.0
    for po in pos:
        if po.get("entity_id") and po.get("entity_id") != owner_entity_id:
            continue
        if not _atp.within_horizon(po.get("expected_delivery_date")):   # KN-D11 — horizon ATP tunggal
            continue
        for it in po.get("items", []):
            if it.get("product_id") == product_id:
                # KN-B14 — sisa pipeline = dipesan − sudah diterima, dalam SATUAN DASAR.
                # FIX-2 (B3a SCH-3/STK-3) — dulu membaca `base_quantity` yang tidak pernah ada di item PO (field PO
                # = `quantity_base`) → selalu jatuh ke qty dokumen. Kini satu rumus `po_open_base_qty`.
                total += po_open_base_qty(it)
    return total


async def rebuild_all_balances() -> int:
    """Drop semua balances lalu rebuild dari rolls (segmen unik)."""
    segments = await db.inventory_rolls.aggregate([
        {"$group": {"_id": {"p": "$product_id", "w": "$warehouse_id", "o": "$owner_entity_id"}}}
    ]).to_list(None)   # G5-D — segmen ke-100.001 dulu terhapus tanpa dibangun lagi
    await db.inventory_balances.delete_many({})
    for s in segments:
        k = s["_id"]
        await rebuild_balance(k["p"], k["w"], k["o"])
    return len(segments)


async def backfill_roll_counts() -> int:
    """F2 (UoM SSOT) — set `roll_count`/`on_hand_roll_count` pada balance yang ada,
    DIHITUNG dari rolls TANPA menyentuh qty bucket (additive + idempotent).
    Aman dipanggil di seed maupun sebagai migrasi terpisah."""
    balances = await db.inventory_balances.find(
        {}, {"_id": 0, "product_id": 1, "warehouse_id": 1, "owner_entity_id": 1}
    ).to_list(None)
    updated = 0
    for b in balances:
        q = {"product_id": b["product_id"], "warehouse_id": b["warehouse_id"],
             "owner_entity_id": b["owner_entity_id"]}
        rolls = await db.inventory_rolls.find(
            q, {"_id": 0, "status": 1, "length_remaining": 1}
        ).to_list(None)
        roll_counts = {bk: 0 for bk in ALL_BUCKETS}
        for r in rolls:
            length = float(r.get("length_remaining", 0) or 0)
            bucket = (PHYSICAL_STATUS_TO_BUCKET.get(r.get("status"))
                      or TRANSIT_STATUS_TO_BUCKET.get(r.get("status"))
                      or OFFSITE_OWNED_STATUS_TO_BUCKET.get(r.get("status")))
            if bucket and length > 0:
                roll_counts[bucket] += 1
        on_hand_roll_count = sum(roll_counts[bk] for bk in PHYSICAL_STATUS_TO_BUCKET.values())
        await db.inventory_balances.update_one(q, {"$set": {
            "roll_count": roll_counts["available_qty"],
            "on_hand_roll_count": on_hand_roll_count,
            "roll_counts": roll_counts,
        }})
        updated += 1
    return updated


# ── Synthetic migration: balances lama → rolls (idempotent) ──────────────────

async def _lot_for_segment(product_id: str, warehouse_id: str) -> str:
    mv = await db.inventory_movements.find_one(
        {"product_id": product_id, "warehouse_id": warehouse_id, "lot": {"$nin": [None, ""]}},
        {"_id": 0, "lot": 1}, sort=[("timestamp", 1)],
    )
    return (mv or {}).get("lot") or "LOT-MIGRATED"


async def generate_rolls_from_balances(created_by: str = "seed") -> Dict[str, int]:
    """Generate inventory_rolls sintetis dari balances lama (KN_15 §11).

    Idempotent: skip bila inventory_rolls sudah berisi. Backfill owner_entity_id
    pada balances & movements, lalu rolls dibuat per bucket, balances di-rebuild.
    """
    if await db.inventory_rolls.count_documents({}) > 0:
        return {"rolls": 0, "skipped": 1}
    from services.nilai_pengaturan import nilai
    panjang_maks = float(await nilai("inventory.split_roll_max_length"))   # potong sintetis available jadi roll realistis

    # 1) Backfill owner_entity_id pada movements lama (default entitas utama)
    await db.inventory_movements.update_many(
        {"owner_entity_id": {"$exists": False}}, {"$set": {"owner_entity_id": DEFAULT_ENTITY_ID}}
    )

    # 2) Map alokasi SO aktif per (product, warehouse) → list (order_id, qty)
    active_orders = await db.sales_orders.find(
        {"status": {"$in": ["reserved", "waiting_approval", "approved", "confirmed"]}},
        {"_id": 0, "id": 1, "entity_id": 1, "allocations": 1},
    ).to_list(2000)
    alloc_map: Dict[tuple, List[Dict[str, Any]]] = {}
    for o in active_orders:
        for a in o.get("allocations", []):
            key = (a.get("product_id"), a.get("warehouse_id"))
            alloc_map.setdefault(key, []).append({
                "order_id": o["id"],
                "owner": o.get("entity_id") or DEFAULT_ENTITY_ID,
                "qty": float(a.get("quantity", a.get("qty", 0)) or 0),
            })

    balances = await db.inventory_balances.find({}, {"_id": 0}).to_list(None)   # benih demo: seluruh saldo
    from services.muat_data import produk_untuk
    products = await produk_untuk(b.get("product_id") for b in balances)
    roll_docs: List[Dict[str, Any]] = []
    seq = {"n": 0}

    def _make_roll(product_id, warehouse_id, owner, lot, length, status, reserved_ref=None, grade="A"):
        seq["n"] += 1
        prod = products.get(product_id, {})
        return {
            "id": new_id("roll"),
            "product_id": product_id,
            "owner_entity_id": owner,
            "ownership_type": "internal",
            "consignor_ref": None,
            "warehouse_id": warehouse_id,
            "bin_id": None,
            "lot": lot,
            "dye_lot": lot,
            "batch": lot.replace("LOT", "BATCH") if lot else "",
            "roll_no": "",   # diisi setelah semua dokumen dibangun (lihat di bawah)
            "length_initial": round(float(length), 2),
            "length_remaining": round(float(length), 2),
            "unit": prod.get("base_unit", "meter"),
            "grade": _norm_grade(prod.get("grade", grade)),
            # Fase A · PS-01/PS-02 — snapshot domain produk saat roll dibuat
            **_domain_snapshot(prod),
            "status": status,
            "tracking_mode": "barcode",
            "earmarked_for": None,
            "secondary_measures": None,
            "location_type": "warehouse_bin",
            "reserved_ref": reserved_ref,
            "base_unit_cost": round(float(prod.get("harga_pokok") or 0), 4),
            "unit_cost": (round(float(prod.get("harga_pokok") or 0), 4) or None),
            "landed_cost_total": 0.0,
            "acquired": {"via": "initial", "ref_id": "seed", "date": now_iso()},
            "rfid_tag_id": None,
            "is_remnant": False,
            "created_at": now_iso(), "updated_at": now_iso(),
            "created_by": created_by, "created_by_name": "System Seed",
        }

    for b in balances:
        product_id = b.get("product_id")
        warehouse_id = b.get("warehouse_id")
        owner = b.get("owner_entity_id") or DEFAULT_ENTITY_ID
        lot = await _lot_for_segment(product_id, warehouse_id)
        reserved_qty = float(b.get("reserved_qty", 0) or 0)
        available_qty = float(b.get("available_qty", 0) or 0)
        blocked_qty = float(b.get("blocked_qty", 0) or 0)
        picked_qty = float(b.get("picked_qty", 0) or 0)

        # Reserved rolls — distribusi ke SO aktif (link reserved_ref) lalu sisa generik
        remaining_reserved = reserved_qty
        for alloc in alloc_map.get((product_id, warehouse_id), []):
            if remaining_reserved <= 0.01:
                break
            take = min(alloc["qty"], remaining_reserved)
            if take <= 0.01:
                continue
            roll_docs.append(_make_roll(
                product_id, warehouse_id, owner, lot, take, "reserved",
                reserved_ref={"type": "sales_order", "id": alloc["order_id"]},
            ))
            remaining_reserved -= take
        if remaining_reserved > 0.01:
            roll_docs.append(_make_roll(
                product_id, warehouse_id, owner, lot, remaining_reserved, "reserved",
                reserved_ref={"type": "seed", "id": "seed"},
            ))

        # Blocked / picked rolls (jika ada di seed)
        if blocked_qty > 0.01:
            roll_docs.append(_make_roll(product_id, warehouse_id, owner, lot, blocked_qty, "blocked"))
        if picked_qty > 0.01:
            roll_docs.append(_make_roll(product_id, warehouse_id, owner, lot, picked_qty, "picked"))

        # Available rolls — potong jadi roll realistis
        remaining_avail = available_qty
        while remaining_avail > 0.01:
            take = min(remaining_avail, panjang_maks)
            roll_docs.append(_make_roll(product_id, warehouse_id, owner, lot, take, "available"))
            remaining_avail -= take

    if roll_docs:
        # INV-ROLL-01 — nomor dari sequence ATOMIK bersama. Dulu memakai penghitung
        # LOKAL (`seq={"n":0}`) yang selalu mulai dari `RL-00001`, sehingga setiap
        # pemanggilan kedua menghasilkan nomor yang MENABRAK roll yang sudah ada
        # (terukur: `RL-00042` dipakai 4 roll berbeda pada data demo).
        for d in roll_docs:
            d["roll_no"] = await next_roll_no()
        await db.inventory_rolls.insert_many(roll_docs)
        # FASE C (D-10) — roll hasil generator WAJIB punya lot kelas satu juga.
        # Dipakai satu jalur yang sama dengan migrasi (tanpa logika ganda).
        try:
            from services import lot_migration as _lotm
            await _lotm.backfill_missing(actor="seed")
        except Exception as exc:  # noqa: BLE001 — jangan gagalkan seeding
            logger.warning("[_make_roll] efek samping gagal diabaikan: %s", exc)  # KN-C10

    n_segments = await rebuild_all_balances()
    return {"rolls": len(roll_docs), "segments": n_segments, "skipped": 0}


# ── Reservasi level-roll (owner-scoped, FEFO, single-warehouse preference) ────

NO_LENGTH_RESERVED = {"$not": {"$gt": 0}}


def _mlk_locked(roll: Dict[str, Any]) -> bool:
    from services import makloon_roll_lock as _mlk
    return _mlk.roll_locked_qty(roll) > 0


def _mlk_hold_text(roll: Dict[str, Any], visible_entity_ids: Optional[List[str]] = None) -> str:
    """FIX-9 — siapa yang memegang panjang roll (kunci makloon menyebut MKO/PR; lintas PT tanpa nomor)."""
    from services import makloon_roll_lock as _mlk
    return _mlk.hold_text(roll, visible_entity_ids) or "reservasi potong"


def free_length(r: Dict[str, Any]) -> float:
    """WM-02 — panjang bebas = sisa fisik − panjang yang dipesan (reservasi belum dipotong)."""
    return round(float(r.get("length_remaining") or 0) - float(r.get("length_reserved") or 0), 4)


async def _reserve_length(roll: Dict[str, Any], take: float, order_id: str,
                          ref: Optional[Dict[str, Any]] = None) -> Optional[Dict[str, Any]]:
    """WM-02 — reservasi PANJANG di roll induk (bukan roll anak). Fisik tetap satu roll bertag
    induk; roll anak baru lahir saat `confirm_cut`. CAS atomik terhadap panjang bebas.
    G5-B — `roll["sisakan"]` (dari `hak_roll`) = panjang yang sudah dijanjikan ke pesanan lain: harus tetap tertinggal."""
    take = round(float(take), 2)
    rsv = {"id": new_id("rsv"), "ref": dict(ref or {"type": "sales_order", "id": order_id}), "qty": take,
           "status": "reserved", "created_at": now_iso()}
    doc = await db.inventory_rolls.find_one_and_update(
        {"id": roll["id"], "status": "available", "active_movement": None,  # G3 D4-PA-01
         **_rs.boleh_diambil((roll.get("earmarked_for") or {}).get("id")),   # PP-06 — sisihannya seperti saat dibaca
         "$expr": {"$gte": [{"$subtract": ["$length_remaining", {"$ifNull": ["$length_reserved", 0]}]},
                            take + float(roll.get("sisakan") or 0) - QTY_EPS]}},
        [{"$set": {"length_reservations": {"$concatArrays": [{"$ifNull": ["$length_reservations", []]}, [rsv]]},
                   "length_reserved": {"$round": [{"$add": [{"$ifNull": ["$length_reserved", 0]}, take]}, 2]},
                   "updated_at": now_iso()}}],
        projection={"_id": 0}, return_document=ReturnDocument.AFTER)
    if not doc:
        return None
    return {**doc, "reservation_id": rsv["id"], "reserved_length": take}


def _recompute_reserved_stage():
    return {"$set": {"length_reserved": {"$round": [{"$sum": "$length_reservations.qty"}, 2]},
                     "updated_at": now_iso()}}   # G7-T — `saldo_tertinggal` mencari barang yang tersentuh lewat waktu ini


async def apply_remnant_rule(roll_id: str, product_id: str, entity_id: str = "", actor: str = "") -> Optional[Dict[str, Any]]:
    """FIX-3b (CUT-4, K-B2b-05) — SATU aturan sisa potong untuk potong SO & potong sample: sisa roll induk di bawah
    `cutting.remnant_threshold` (bawaan 2 satuan dasar; bisa per produk) → `is_remnant=True`; grade mengikuti
    `cutting.remnant_grade` (bawaan `keep` = grade tetap sampai inspeksi). Sisa ≥ ambang → bukan remnant.
    PP-17 (PG-315) — gradenya lewat `grade_service.set_roll_grade`: riwayat, kode barang, dan nilai BS-nya ikut."""
    from services.config_resolver import value_of
    ctx = {"entity_id": entity_id or "", "product_id": product_id}
    try:
        th = float(await value_of("cutting.remnant_threshold", ctx) or 0)
    except Exception:  # noqa: BLE001
        th = 2.0
    try:
        grade_rule = str(await value_of("cutting.remnant_grade", ctx) or "keep")
    except Exception:  # noqa: BLE001
        grade_rule = "keep"
    roll = await db.inventory_rolls.find_one({"id": roll_id}, {"_id": 0, "length_remaining": 1, "grade": 1,
                                                                "is_remnant": 1})
    if not roll:
        return None
    rem = round(float(roll.get("length_remaining") or 0), 4)
    is_rem = bool(th > 0 and 0 < rem < th)
    st: Dict[str, Any] = {"is_remnant": is_rem}
    grade = roll.get("grade")
    if is_rem and grade_rule in ("BS", "C") and (grade or "") != grade_rule:
        from services import grade_service
        try:
            await grade_service.set_roll_grade(roll_id, grade_rule, source="cutting_remnant", actor={"name": actor or "Sistem"},
                                               reason=f"Sisa potong {rem:g} di bawah batas {th:g}")
            st["remnant"] = {"prev_grade": grade or "", "rule": grade_rule, "threshold": th, "at": now_iso()}
            grade = grade_rule
        except (HTTPException, ValueError, LookupError) as exc:   # potongannya sudah sah; gradenya tetap sampai diperiksa orang
            logger.warning("[sisa potong] grade roll %s tidak diubah: %s", roll_id, getattr(exc, "detail", exc))
    if st.get("is_remnant") != bool(roll.get("is_remnant")) or "remnant" in st:
        await db.inventory_rolls.update_one({"id": roll_id}, {"$set": st})
    return {"is_remnant": is_rem, "threshold": th, "grade": grade}


async def cut_waste_limit_pct(product_id: str, entity_id: str = "") -> float:
    from services.config_resolver import value_of
    try:
        return float(await value_of("cutting.waste_limit_pct", {"entity_id": entity_id or "", "product_id": product_id})
                     or 0)
    except Exception:  # noqa: BLE001
        return 3.0


async def confirm_cut(roll_id: str, reservation_id: str, actual_length: Optional[float] = None,
                      waste: float = 0.0, actor: str = "", mode: str = "manual",
                      note: str = "", waste_reason: str = "") -> Dict[str, Any]:
    """WM-02 — konfirmasi potong fisik: induk dikurangi (aktual + waste), roll anak lahir dengan
    reservasi yang sama, tanpa tag (wajib tag/verifikasi identitas baru sebelum muat).

    FIX-3b — (CUT-2, K-B2b-06/K-B3b-07) susut > batas `cutting.waste_limit_pct` (% panjang potong) wajib alasan K-14;
    susut dijurnal write-off (Dr beban penghapusan persediaan / Cr persediaan, nilai = susut × biaya roll), sama
    dengan potong MDQ. (CUT-4) aturan sisa potong `apply_remnant_rule`."""
    parent = await db.inventory_rolls.find_one(
        {"id": roll_id, "length_reservations.id": reservation_id}, {"_id": 0})
    if not parent:
        # G3 V3-CUT-01 — percobaan sebelumnya sudah mengurangi induk tapi mati sebelum anak lahir → lanjutkan.
        resumed = await db.inventory_rolls.find_one({"id": roll_id, "pending_cut_ops.op": reservation_id}, {"_id": 0})
        if resumed:
            op = next(x for x in resumed["pending_cut_ops"] if x["op"] == reservation_id)
            return await _finish_cut(resumed, op)
        raise HTTPException(status_code=404, detail="Reservasi potong tidak ditemukan / sudah dipotong")
    rsv = next(x for x in parent["length_reservations"] if x["id"] == reservation_id)
    if (rsv.get("ref") or {}).get("type") == "makloon":   # FIX-9 — kunci cadangan makloon dilepas lewat MKO/PR
        raise HTTPException(status_code=409, detail=(
            f"Panjang ini dicadangkan makloon {(rsv.get('ref') or {}).get('number') or ''} — bukan reservasi potong. "
            "Kunci dilepas saat bahan di-issue ke mitra atau cadangannya dibatalkan."))
    from services import registration_freeze as _rfz   # PREP-B K-OPN-03 — area beku pendaftaran awal
    await _rfz.assert_movable(action="pemotongan roll", roll=parent)
    actual = round(float(rsv["qty"] if actual_length is None else actual_length), 2)
    waste = round(float(waste or 0), 2)
    if actual <= 0 or waste < 0:
        raise HTTPException(status_code=400, detail="Panjang aktual harus > 0 dan waste ≥ 0")
    if actual > float(rsv["qty"]) + QTY_EPS:
        raise HTTPException(status_code=400, detail=(
            f"Panjang potong {actual} melebihi reservasi {rsv['qty']} — tambah reservasi dulu"))
    import math
    if not math.isfinite(actual) or not math.isfinite(waste):
        raise HTTPException(status_code=400, detail="Panjang/susut potong tidak sah.")
    waste_reason = (waste_reason or "").strip()
    if waste > 0:
        limit = await cut_waste_limit_pct(parent["product_id"], parent.get("owner_entity_id") or "")
        pct = round(waste / actual * 100, 2) if actual > 0 else 100.0
        if pct > limit + 1e-9:
            from input_rules import require_reason
            waste_reason = require_reason(waste_reason or note, label=(
                f"Alasan susut {waste:g} ({pct:g}% > batas {limit:g}%)"))
    if waste > 0:   # PK-37 (K-03) — susut dijurnal hapus-buku: PERIKSA periode buku hari ini sebelum induk dikurangi
        from services.book_date import periksa_periode_dokumen_409
        await periksa_periode_dokumen_409(parent.get("owner_entity_id") or "", None, jenis="penghapusan stok")
        from services.adaptasi_service import penyesuaian_tanpa_jurnal   # G1-I — PT mode adaptasi: susut tanpa jurnal
        tanpa_jurnal = await penyesuaian_tanpa_jurnal(parent.get("owner_entity_id") or "")
    if _rs.ditahan(parent) or parent.get("status") == "blocked":   # G3-C — bagian pesanannya diganti roll lain, bukan dipotong
        raise HTTPException(status_code=409, detail=f"Roll {parent.get('roll_no') or roll_id} sedang ditahan. Jangan dipotong; pesanannya diganti roll lain.")
    used = round(actual + waste, 2)
    cut = {"reservation_id": reservation_id, "reserved_qty": rsv["qty"], "actual_length": actual,
           "waste": waste, "mode": mode, "by": actor, "at": now_iso(), "note": note,
           "identity_verified": False, **({"waste_reason": waste_reason} if waste_reason else {})}
    # GUDANG-1 — harga roll saat dipotong ikut tercatat: potongan yang lahir belakangan (server mati di tengah) dan jurnal susutnya
    # memakai harga itu, bukan harga yang diisi Keuangan sesudahnya.
    op = {"op": reservation_id, "child_id": f"roll_cut_{reservation_id}", "rsv": rsv, "cut": cut, "harga": harga_roll.foto(parent),
          "actual": actual, "waste": waste, **({"adaptasi": True} if waste > 0 and tanpa_jurnal else {}),
          "weight_basis": {"w": float(parent.get("weight_kg") or 0), "len": float(parent.get("length_remaining") or 0)}}
    # CAS: reservasi masih ada & panjang fisik cukup; pull + kurangi + catat operasi potong DURABLE
    # (pending_cut_ops) dalam SATU update → gagal sesudahnya selalu bisa dilanjutkan, tidak pernah hilang.
    async def tulis(roll: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        op["harga"] = harga_roll.foto(roll)
        return await db.inventory_rolls.find_one_and_update(
            {"id": roll_id, "length_reservations.id": reservation_id, "length_remaining": {"$gte": used - QTY_EPS},
             "status": {"$ne": "blocked"}, **_rs.TIDAK_DITAHAN, **harga_roll.syarat(roll)},
            [{"$set": {"length_reservations": {"$filter": {"input": "$length_reservations", "as": "r",
                                                           "cond": {"$ne": ["$$r.id", reservation_id]}}},
                       "length_remaining": {"$round": [{"$subtract": ["$length_remaining", used]}, 2]},
                       "length_initial": {"$round": [{"$subtract": ["$length_initial", actual]}, 2]},
                       "pending_cut_ops": {"$concatArrays": [{"$ifNull": ["$pending_cut_ops", []]}, [{"$literal": op}]]},
                       "updated_at": now_iso()}},
             _recompute_reserved_stage()],
            projection={"_id": 0}, return_document=ReturnDocument.AFTER)
    upd, parent = await harga_roll.dengan_harga_terbaru(parent, tulis)
    if not upd:
        raise HTTPException(status_code=409, detail="Roll induk berubah / panjang fisik tidak cukup untuk dipotong")
    return await _finish_cut({**parent, **{k: upd[k] for k in ("length_remaining", "length_initial")}}, op, upd)


async def _finish_cut(parent: Dict[str, Any], op: Dict[str, Any],
                      upd: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """Tahap idempoten sesudah induk dikurangi: anak (id deterministik) + movement + cabut penanda."""
    rsv, cut, actual, waste, roll_id = op["rsv"], op["cut"], op["actual"], op["waste"], parent["id"]
    parent = {**parent, **(op.get("harga") or {})}
    child = await db.inventory_rolls.find_one({"id": op["child_id"]}, {"_id": 0})
    if not child:
        child = dict(parent)
        for k in ("_id", "length_reservations", "length_reserved", "active_movement", "pending_cut_ops"):
            child.pop(k, None)
        child.update({
            "id": op["child_id"], "length_initial": actual, "length_remaining": actual,
            "status": rsv.get("status") or "reserved", "reserved_ref": rsv["ref"], "earmarked_for": None,
            "is_remnant": False, "cut": cut, "journey": {"stage": "cut_pending_tag", "updated_at": now_iso()},
            "created_at": now_iso(), "updated_at": now_iso()})
        child = await insert_child_roll(child, parent, op.get("weight_basis"))
    else:
        await apply_parent_split_weight(parent, child)  # retry: selesaikan pengurangan berat yang tertunda
    base = {"product_id": parent["product_id"], "warehouse_id": parent["warehouse_id"],
            "owner_entity_id": parent.get("owner_entity_id"), "unit": parent.get("unit", "meter"),
            "lot": parent.get("lot", ""), "source_document": rsv["ref"]["id"], "timestamp": now_iso()}
    moves = [{**base, "id": f"mov_cut_{op['op']}", "movement_type": "roll_cut", "quantity": 0,
              "roll_id": child["id"], "parent_roll_id": roll_id, "qty_rolls": 1, "cut": cut}]
    waste_gl: Optional[Dict[str, Any]] = None
    if waste > 0:
        # PK-18 — nominal & sumber jurnal susut disimpan di baris mutasinya (ulang posting memakai angka yang sama).
        # PK-26 (IV-10) — biaya roll TERMASUK landed cost (`unit_cost`; `base_unit_cost` hanya bila biaya roll kosong),
        # sama dengan nilai yang dihitung rekonsiliasi 1-1300 (`roll_value_cents`).
        uc = harga_roll.satuan(parent)
        moves.append({**base, "id": f"mov_cutw_{op['op']}", "movement_type": "cut_waste", "quantity": -waste,
                      "roll_id": roll_id, "qty_rolls": None, "gl_status": "pending",
                      **({"adaptasi": True} if op.get("adaptasi") else {}),
                      "gl_amount": round(waste * uc, 2), "gl_source_id": f"cutw:{op['op']}",
                      "gl_reason": f"susut potong {waste:g} {parent.get('unit', '')}".strip(),
                      "gl_label": f"{parent.get('roll_no') or roll_id} potong {op['op']}"})
    for mv in moves:
        await db.inventory_movements.update_one({"id": mv["id"]}, {"$setOnInsert": mv}, upsert=True)
    if waste > 0:
        # FIX-3b (CUT-2) — susut = persediaan yang hilang → jurnal write-off (idempoten per operasi potong).
        # PK-18 (IV-04) — lewat pintu tahan-gagal: stok sudah benar, jurnal gagal tercatat di baris mutasi `cut_waste`
        # (`gl_status`) dan tampil di Posting Gagal (dulu hanya ditulis ke log).
        from services import gl_service as _gl
        mv = await db.inventory_movements.find_one({"id": f"mov_cutw_{op['op']}"}, {"_id": 0}) or moves[-1]
        waste_gl = await _gl.post_durable(
            "inventory_movements", mv["id"],
            lambda: _gl.post_inventory_writeoff(
                roll_id=roll_id, entity_id=parent.get("owner_entity_id") or "",
                amount=float(mv.get("gl_amount") or 0), reason=mv.get("gl_reason") or "",
                label=mv.get("gl_label") or "", source_id=f"cutw:{op['op']}"),
            source_type="inventory_writeoff", source_id=f"cutw:{op['op']}", tanpa_jurnal=bool(mv.get("adaptasi")))
    if (rsv.get("ref") or {}).get("type") == "sales_order":
        # F-05 — sebelum penanda operasi dicabut: gagal di sini → potong dilanjutkan & alokasi tetap ditautkan.
        await relink_cut_allocation(rsv["ref"]["id"], op["op"], parent, child)
    await db.inventory_rolls.update_one({"id": roll_id}, {"$pull": {"pending_cut_ops": {"op": op["op"]}}})
    child = await db.inventory_rolls.find_one({"id": child["id"]}, {"_id": 0}) or child
    if _rs.ditahan(child):   # G3-C — roll asalnya ditolak tepat saat dipotong: potongannya diganti roll lain
        from services import roll_ditolak_pesanan as _rdt
        await _rdt.tangani(child["id"], {"name": cut.get("by") or "Sistem"})
        child = await db.inventory_rolls.find_one({"id": child["id"]}, {"_id": 0}) or child
    await apply_remnant_rule(roll_id, parent["product_id"], parent.get("owner_entity_id") or "", cut.get("by") or "")   # FIX-3b (CUT-4)
    # Selisih reservasi − aktual kembali bebas di induk (reservasi sudah ditarik utuh).
    await rebuild_balance(parent["product_id"], parent["warehouse_id"], parent["owner_entity_id"])
    upd = upd or await db.inventory_rolls.find_one({"id": roll_id}, {"_id": 0})
    return {"parent": upd, "child": child, "cut": cut, "waste_gl": waste_gl}


def _cut_entry_pos(allocs: List[Dict[str, Any]], reservation_id: str, parent_id: str) -> Optional[Tuple[int, int]]:
    """Posisi entri alokasi milik reservasi potong: cocok `reservation_id`; entri lama tanpa
    `reservation_id` (hasil Ganti Roll sebelum F-05) dicocokkan lewat roll induk yang masih pending."""
    legacy = None
    for ai, a in enumerate(allocs):
        for ri, r in enumerate(a.get("rolls") or []):
            if not r.get("pending_cut"):
                continue
            if r.get("reservation_id") == reservation_id:
                return ai, ri
            if legacy is None and not r.get("reservation_id") and r.get("roll_id") == parent_id:
                legacy = (ai, ri)
    return legacy


async def relink_cut_allocation(order_id: str, reservation_id: str, parent: Dict[str, Any],
                                child: Dict[str, Any]) -> bool:
    """F-05 — entri `allocations[].rolls` yang menunjuk reservasi potong pindah ke roll anak (nomor &
    panjang aktual, tanpa `pending_cut`) supaya daftar picking/Ganti Roll menunjuk roll fisik yang
    memang bisa di-pick. Idempoten (entri yang sudah ditautkan tidak cocok lagi) dan CAS per entri:
    alokasi yang ditulis ulang proses lain di antara baca & tulis → baca ulang."""
    for _ in range(5):
        so = await db.sales_orders.find_one({"id": order_id}, {"_id": 0, "allocations": 1})
        allocs = (so or {}).get("allocations") or []
        pos = _cut_entry_pos(allocs, reservation_id, parent["id"])
        if pos is None:
            return False
        ai, ri = pos
        entry = allocs[ai]["rolls"][ri]
        linked = {k: v for k, v in entry.items() if k != "pending_cut"}
        linked.update({"roll_id": child["id"], "roll_no": child.get("roll_no"),
                       "length": round(float(child.get("length_initial") or 0), 2),
                       "reservation_id": reservation_id, "cut_from_roll_id": parent["id"],
                       "cut_from_roll_no": parent.get("roll_no")})
        path = f"allocations.{ai}.rolls.{ri}"
        res = await db.sales_orders.update_one({"id": order_id, path: entry},
                                               {"$set": {path: linked, "updated_at": now_iso()}})
        if res.modified_count:
            return True
    logger.warning("[F-05] alokasi SO %s tidak bisa ditautkan ke roll anak %s (berubah terus)", order_id, child["id"])
    return False


async def unverified_cut_children(order_id: str, product_id: str = "", warehouse_id: str = "") -> List[Dict[str, Any]]:
    q: Dict[str, Any] = {"reserved_ref.id": order_id, "cut.identity_verified": False,
                         "status": {"$in": ORDER_HELD_STATUSES}, "length_remaining": {"$gt": 0}}
    if product_id:
        q["product_id"] = product_id
    if warehouse_id:
        q["warehouse_id"] = warehouse_id
    return await db.inventory_rolls.find(q, {"_id": 0, "id": 1, "roll_no": 1}).to_list(2000)


async def assert_cut_identity_ready(order_id: str, product_id: str = "", warehouse_id: str = "") -> None:
    """WM-02 — gate muat/kirim: tidak ada reservasi potong tertunda & semua roll anak sudah
    ber-tag + terverifikasi. Dipakai loading check dan dispatch (ship_order_rolls)."""
    pend = [p for p in await pending_cuts(order_id)
            if (not product_id or p["product_id"] == product_id)
            and (not warehouse_id or p["warehouse_id"] == warehouse_id)]
    if pend:
        raise HTTPException(status_code=409, detail=(
            f"{len(pend)} reservasi potong belum dikonfirmasi (roll induk "
            f"{', '.join(sorted({p['roll_no'] or '' for p in pend}))}). Potong fisik & konfirmasi dulu."))
    kids = await unverified_cut_children(order_id, product_id, warehouse_id)
    if kids:
        raise HTTPException(status_code=409, detail=(
            f"Roll anak {', '.join(sorted(k['roll_no'] or k['id'] for k in kids))} belum ber-tag/terverifikasi — "
            "cetak tag RFID baru & selesaikan verifikasi sebelum muat/kirim."))


async def mark_cut_identity_verified(roll_ids: List[str], via: str, ref_id: str = "") -> int:
    """WM-02 — identitas roll anak sah setelah tag barunya terbaca di sesi verifikasi."""
    if not roll_ids:
        return 0
    res = await db.inventory_rolls.update_many(
        {"id": {"$in": roll_ids}, "cut.identity_verified": False, "rfid_tag_id": {"$nin": [None, ""]}},
        {"$set": {"cut.identity_verified": True, "cut.verified_via": via, "cut.verified_ref": ref_id,
                  "cut.verified_at": now_iso(), "updated_at": now_iso()}})
    return res.modified_count


async def verify_cut_identity_by_label(roll_id: str, scanned_code: str, actor: str = "") -> Dict[str, Any]:
    """WM-02 — gudang tanpa RFID: identitas roll anak sah bila label/barcode yang dipindai = nomor roll."""
    roll = await db.inventory_rolls.find_one({"id": roll_id}, {"_id": 0, "roll_no": 1, "cut": 1})
    if not roll or not roll.get("cut"):
        raise HTTPException(status_code=404, detail="Roll anak hasil potong tidak ditemukan")
    if roll["cut"].get("identity_verified") is not False:
        raise HTTPException(status_code=409, detail="Identitas roll ini sudah terverifikasi")
    code = (scanned_code or "").strip().upper()
    if not code or code != (roll.get("roll_no") or "").strip().upper():
        raise HTTPException(status_code=400, detail=(
            f"Kode label '{scanned_code}' tidak cocok dengan roll {roll.get('roll_no')} — pindai label roll yang benar."))
    now = now_iso()
    res = await db.inventory_rolls.update_one(
        {"id": roll_id, "cut.identity_verified": False},
        {"$set": {"cut.identity_verified": True, "cut.verified_via": "label_scan", "cut.verified_ref": code,
                  "cut.verified_by": actor, "cut.verified_at": now,
                  "journey.stage": "label_verified", "journey.updated_at": now, "updated_at": now}})
    if res.modified_count != 1:
        raise HTTPException(status_code=409, detail="Identitas roll ini sudah terverifikasi")
    return {"roll_id": roll_id, "roll_no": roll.get("roll_no"), "verified_via": "label_scan", "verified_at": now}


async def label_context(child: Dict[str, Any], parent: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """Data tambahan label roll anak: nama produk, no. roll induk, no. dokumen reservasi."""
    prod = await db.products.find_one({"id": child.get("product_id")}, {"_id": 0, "name": 1, "sku": 1}) or {}
    if parent is None and child.get("parent_roll_id"):
        parent = await db.inventory_rolls.find_one({"id": child["parent_roll_id"]}, {"_id": 0, "roll_no": 1})
    ref = child.get("reserved_ref") or {}
    so = await db.sales_orders.find_one({"id": ref.get("id")}, {"_id": 0, "order_number": 1}) if ref.get("id") else None
    return {"product_name": prod.get("name", ""), "sku": prod.get("sku", ""),
            "parent_roll_no": (parent or {}).get("roll_no", ""), "ref_number": (so or {}).get("order_number", "")}


async def unverified_cut_list(scope_ids: List[str], warehouse_ids: Optional[List[str]] = None) -> List[Dict[str, Any]]:
    rows = await db.inventory_rolls.find(
        {"cut.identity_verified": False, "owner_entity_id": {"$in": scope_ids}, "length_remaining": {"$gt": 0},
         **({"warehouse_id": {"$in": list(warehouse_ids)}} if warehouse_ids is not None else {})},
        {"_id": 0, "id": 1, "roll_no": 1, "product_id": 1, "warehouse_id": 1, "length_remaining": 1, "unit": 1,
         "reserved_ref": 1, "rfid_tag_id": 1, "cut.at": 1, "parent_roll_id": 1, "lot": 1, "grade": 1,
         "dye_lot": 1}).to_list(500)
    for r in rows:
        r.update(await label_context(r))
    return rows


async def pending_cuts(order_id: Optional[str] = None, scope_ids: Optional[List[str]] = None,
                       warehouse_ids: Optional[List[str]] = None) -> List[Dict[str, Any]]:
    """Reservasi panjang yang belum dipotong. `warehouse_ids` = gudang tempat kerja pembaca (G3-A; None = semua)."""
    q: Dict[str, Any] = {"length_reserved": {"$gt": 0}}
    if order_id:
        q["length_reservations.ref.id"] = order_id
    if scope_ids is not None:
        q["owner_entity_id"] = {"$in": scope_ids}
    if warehouse_ids is not None:
        q["warehouse_id"] = {"$in": list(warehouse_ids)}
    out = []
    async for r in db.inventory_rolls.find(q, {"_id": 0, "id": 1, "roll_no": 1, "product_id": 1, "warehouse_id": 1,
                                               "owner_entity_id": 1, "length_remaining": 1, "length_reserved": 1,
                                               "length_reservations": 1, "unit": 1, "lot": 1}):
        for x in r.get("length_reservations") or []:
            if order_id and x["ref"]["id"] != order_id:
                continue
            if (x.get("ref") or {}).get("type") == "makloon":
                continue   # FIX-9 — kunci cadangan makloon bukan antrean potong
            out.append({"roll_id": r["id"], "roll_no": r.get("roll_no"), "reservation_id": x["id"],
                        "order_id": x["ref"]["id"], "qty": x["qty"], "status": x.get("status"),
                        "product_id": r["product_id"], "warehouse_id": r["warehouse_id"],
                        "owner_entity_id": r.get("owner_entity_id"),
                        "parent_length": r.get("length_remaining"), "unit": r.get("unit", "meter"),
                        "lot": r.get("lot", "")})
    # Cek UI UAT v3 (S6) — kartu Antrean Potong menyebut nomor pesanan (dulu hanya no. roll, gudang menebak SO-nya).
    nums = {o["id"]: o.get("number", "") for o in await db.sales_orders.find(
        {"id": {"$in": list({x["order_id"] for x in out})}}, {"_id": 0, "id": 1, "number": 1}).to_list(len(out) or 1)}
    # G3-B — nama barang di antrean potong HP (nomor roll saja tidak cukup untuk mencari kainnya).
    names = {p["id"]: p.get("name", "") for p in await db.products.find(
        {"id": {"$in": list({x["product_id"] for x in out})}}, {"_id": 0, "id": 1, "name": 1}).to_list(len(out) or 1)}
    for x in out:
        x["order_number"] = nums.get(x["order_id"], "")
        x["product_name"] = names.get(x["product_id"], "")
    return out


async def buang_roll(roll: Dict[str, Any], *, actor: str, action: str, reason: str, ref: Dict[str, Any], extra: Dict[str, Any],
                     extra_filter: Optional[Dict[str, Any]] = None, rebuild: bool = True) -> int:
    """PP-06 (PG-450) — roll yang dibuang menjadi Rusak dan panjangnya nol, dari pintu mana pun; panjang asalnya tinggal di `disposed_qty`."""
    return await _rs.transition(roll["id"], "damaged", from_=roll.get("status") or "", actor=actor, action=action, reason=reason, ref=ref, rebuild=rebuild,
                                extra_filter=extra_filter, extra_set={"disposed_at": now_iso(), **extra, "length_remaining": 0, "disposed_qty": roll.get("length_remaining")})


async def _reserve_single_roll(roll_id: str, order_id: str, sisihan: str = "") -> Optional[Dict[str, Any]]:
    """`sisihan` = pemilik penyisihannya saat rollnya dinilai layak (`_untuk_pesanan`): yang berganti sesudah itu tidak ikut terambil."""
    return await _rs.transition(
        roll_id, "reserved", from_="available", reason="dialokasikan ke pesanan", action="reserve",
        ref={"type": "sales_order", "id": order_id},
        extra_filter={"length_reserved": NO_LENGTH_RESERVED, "active_movement": None},
        extra_set={"reserved_ref": {"type": "sales_order", "id": order_id}, "earmarked_for": None},
        rebuild=False, return_doc=True, sisihan=[order_id, sisihan])   # pemanggil membangun ulang segmen sesudah alokasi


async def _split_roll(roll: Dict[str, Any], take: float, order_id: str) -> Optional[Dict[str, Any]]:
    """Pecah roll available: kurangi sisa parent, buat child roll reserved sebesar `take`.

    S-9 (Gelombang 2) — ATOMIK: guard length_remaining pada update parent agar dua
    checkout bersamaan tidak double-ambil roll yang sama. Gagal guard → None (caller
    lanjut ke roll berikutnya)."""
    take = round(float(take), 2)
    baru = {"id": new_id("roll"), "length_initial": take, "length_remaining": take, "status": "reserved",
            "reserved_ref": {"type": "sales_order", "id": order_id}, "earmarked_for": None, "is_remnant": False,
            "created_at": now_iso(), "updated_at": now_iso()}

    # WM-01 — kurangi + bulatkan dalam SATU update atomik (pipeline). Dulu normalisasi
    # memakai nilai hasil baca terpisah sehingga bisa menimpa potongan konkuren lain.
    async def tulis(r: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        return await db.inventory_rolls.find_one_and_update(
            {"id": r["id"], "status": "available", **_rs.boleh_diambil((r.get("earmarked_for") or {}).get("id")), "active_movement": None,
             "length_remaining": {"$gte": take - 0.001}, **harga_roll.syarat(r)},
            [{"$set": {"length_remaining": {"$round": [{"$subtract": ["$length_remaining", take]}, 2]},
                       "length_initial": {"$round": [{"$subtract": ["$length_initial", take]}, 2]},
                       "belah_tertunda": {"$concatArrays": [{"$ifNull": ["$belah_tertunda", []]},   # G7-T
                                                            [{"$literal": tanda_belah({**r, **baru}, r, order_id)}]]},
                       "updated_at": now_iso()}}],
            projection={"_id": 0}, return_document=ReturnDocument.AFTER)
    parent, roll = await harga_roll.dengan_harga_terbaru(roll, tulis)
    return await insert_child_roll({**roll, **baru}, roll) if parent else None


# ── Policy-aware allocation planner (Sub-fase 1.7, KN_15 §6) ─────────────────

DEFAULT_ALLOCATION_POLICY: Dict[str, Any] = {
    "mode": "auto",
    "priority_order": ["owner", "lot", "location", "roll_efficiency"],
    "lot_mode": "prefer_single",
    "lot_selection": "fifo",   # P9.6 — kain tanpa kedaluwarsa; "fefo" lama = alias FIFO
    "location_pref": "single_warehouse",
    "allow_intercompany": True,
    "allow_partial": True,
}


async def roll_mentah(product_ids: List[str], owner_entity_id: str = "",
                      saring: Optional[Dict[str, Any]] = None) -> List[Dict[str, Any]]:
    """Roll bebas satu atau beberapa barang di gudang yang melayani pesanan, belum disaring untuk siapa pun.
    P1-B (S-10) — roll yang sudah ditulis di draf perbaikan tidak dibagi sendiri; orang tetap boleh menunjuknya di pemilih roll."""
    # FIX-3b (B2b FLW-OUT-3, keputusan K-B2b-07) — Gedung Retur (peran `return`: tempat inspeksi/penampungan retur &
    # grade B/BS/C) DIKECUALIKAN dari alokasi otomatis SO; roll di sana tetap bisa dipilih manual (Pilih/Ganti Roll).
    # G1-D (SO-01) — gudang nonaktif / data uji juga dikecualikan: layar pemenuhan menghitungnya 0 (`stock_figures`), jadi
    # alokasi tidak boleh diam-diam mengambil kain dari sana.
    from services.stock_figures import warehouse_map
    ret_wh = [w["id"] for w in await baca_sekali.semua("warehouses", {"roles": "return"}, {"_id": 0, "id": 1})]
    ret_wh = sorted({*ret_wh, *(wid for wid, w in (await warehouse_map()).items() if not w["counted"])})
    rolls = await db.inventory_rolls.find(
        {"product_id": product_ids[0] if len(product_ids) == 1 else {"$in": product_ids},
         **({"owner_entity_id": owner_entity_id} if owner_entity_id else {}), "status": "available", **_rs.TIDAK_DITAHAN,
         "active_movement": None,  # G3 D4-PA-01 — roll yang diklaim PA tidak boleh diambil SO
         **({"warehouse_id": {"$nin": ret_wh}} if ret_wh else {}),
         "length_remaining": {"$gt": 0}, **(saring or {})}, {"_id": 0},
    ).to_list(10000)
    return await _tanpa_draf_perbaikan(rolls)


async def _tanpa_draf_perbaikan(rolls: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    from services.repair_order_service import di_draf
    draf = await di_draf(r["id"] for r in rolls)
    return [r for r in rolls if r["id"] not in draf] if draf else rolls


async def _kalimat_draf(product_id: str, owner_entity_id: str) -> str:
    """P2-B — pesanan yang ditolak padahal kainnya terlihat ada menyebut draf perbaikan yang memegangnya."""
    from services.repair_order_service import kalimat_draf
    from services.stock_figures import tidak_dibagikan
    draf = [r for r in await tidak_dibagikan([product_id]) if r["owner_entity_id"] == owner_entity_id]
    if not draf:
        return ""
    p = await db.products.find_one({"id": product_id}, {"_id": 0, "base_unit": 1}) or {}
    return kalimat_draf(round(sum(r["qty"] for r in draf), 2), [r["draf"] for r in draf], p.get("base_unit") or "meter")


async def mutu_tertahan(product_id: str, owner_entity_id: str, order_id: str, customer_id: str, mutu_minimum: str, luar: Any = ()) -> Tuple[float, float]:
    """LN-012 — panjang yang ada dan bebas untuk pesanan ini tetapi ditahan batas mutu tokonya: (di bawah batasnya, grade-nya belum diisi). `luar` =
    gudang yang tidak boleh melayaninya."""
    from services.stok_pilih_roll import BELUM_DIISI, alasan_batas, kode_mutu
    if not mutu_minimum:
        return 0.0, 0.0
    kode, out = (await kode_mutu([product_id])).get(product_id), {True: 0.0, False: 0.0}
    for r in await roll_layak(product_id, owner_entity_id, order_id, customer_id):
        sebab = "" if r.get("warehouse_id") in luar else alasan_batas(mutu_minimum, r.get("grade"), kode)
        if sebab:
            out[sebab == BELUM_DIISI] += float(r["length_remaining"])
    return round(out[False], 2), round(out[True], 2)


async def _untuk_pesanan(rolls: List[Dict[str, Any]], owner_entity_id: str, order_id: str,
                         customer_id: str = "") -> List[Dict[str, Any]]:
    """Roll yang boleh untuk `order_id`/`customer_id` (asal retur, penyisihan); `length_remaining` = panjang bebasnya.
    Menghormati EARMARK (pegging): roll yang di-earmark untuk demand LAIN dikecualikan; roll yang di-earmark untuk
    order/customer ini tetap masuk (diprioritaskan planner)."""
    from services import return_identity_service as _rid
    block_origin = any(_rid.blocked_for(r, customer_id) for r in rolls) and await _rid.block_policy_on(owner_entity_id)
    out = []
    for r in rolls:
        if block_origin and _rid.blocked_for(r, customer_id):
            continue  # L08 LN-082 — roll retur (dan turunannya) tidak kembali ke pelanggan asal
        if float(r.get("length_reserved") or 0) > 0:  # WM-02 — hanya panjang bebas yang dialokasikan
            r = {**r, "physical_length": r["length_remaining"], "length_remaining": free_length(r)}
            if r["length_remaining"] <= QTY_EPS:
                continue
        ear = r.get("earmarked_for")
        if ear and isinstance(ear, dict):
            etype, eid = ear.get("type"), ear.get("id")
            if etype == "order" and eid and eid != order_id:
                continue  # di-pegging untuk order lain
            if etype == "customer" and eid and eid != customer_id:
                continue  # di-pegging untuk customer lain
        out.append(r)
    return out


async def saring_layak(rolls: List[Dict[str, Any]], product_id: str, owner_entity_id: str, order_id: str,
                       customer_id: str = "", required_grade: str = "", baris_bs: Optional[bool] = None,
                       mutu_minimum: str = "") -> List[Dict[str, Any]]:
    """G5-B — SATU aturan kelayakan roll untuk pesanan (asal retur, penyisihan, mutu), dipakai pencadangannya DAN janjinya
    (`hak_roll`): janji yang rollnya tidak layak tidak menahan apa pun."""
    from services import bs_penjualan as _bsp   # BSK — roll grade BS hanya untuk Pesanan BS (R8), dan sebaliknya
    rolls = await _bsp.saring_alokasi(await _untuk_pesanan(rolls, owner_entity_id, order_id, customer_id),
                                      required_grade, order_id, product_id, baris_bs)
    if required_grade:   # LN-090 — pengganti retur: hanya roll grade yang sama dengan yang dijual
        return [r for r in rolls if (r.get("grade") or "") == required_grade]
    if not mutu_minimum:
        return rolls
    from services.stok_pilih_roll import alasan_batas, kode_mutu   # LN-012 — mutu terendah toko
    kode = (await kode_mutu([product_id])).get(product_id)
    return [r for r in rolls if not alasan_batas(mutu_minimum, r.get("grade"), kode)]


async def _available_rolls_for_order(product_id: str, owner_entity_id: str, order_id: str,
                                     customer_id: str = "") -> List[Dict[str, Any]]:
    """Roll available owner-scoped untuk `order_id`/`customer_id`, sesudah bagian yang sudah dijanjikan ke pesanan lain
    disisihkan (G5-B, `hak_roll`)."""
    from services import hak_roll
    mentah = await roll_mentah([product_id], owner_entity_id)
    hak = await hak_roll.hitung([product_id], owner_entity_id, mentah)
    return hak.terapkan(await _untuk_pesanan(mentah, owner_entity_id, order_id, customer_id), order_id)


async def roll_layak(product_id: str, owner_entity_id: str, order_id: str, customer_id: str = "",
                     required_grade: str = "", hanya_janji: bool = False, mutu_minimum: str = "") -> List[Dict[str, Any]]:
    """G1-D — SATU aturan kelayakan roll untuk pesanan: dipakai pencadangan, pratinjau, dan layar pemenuhan, supaya angka
    yang ditawarkan sama dengan yang didapat. `length_remaining` = panjang BEBAS (`physical_length` = panjang di roll).
    G5-B — bagian yang sudah dijanjikan ke pesanan lain tidak ikut (`hak_roll`); `hanya_janji` = hanya roll dari kedatangan
    yang memang dijanjikan ke pesanan ini, sebesar janjinya."""
    from services import hak_roll
    mentah = await roll_mentah([product_id], owner_entity_id)
    hak = await hak_roll.hitung([product_id], owner_entity_id, mentah)
    return hak.terapkan(await saring_layak(mentah, product_id, owner_entity_id, order_id, customer_id, required_grade,
                                           mutu_minimum=mutu_minimum), order_id, hanya_janji)


async def _lengkapi_lokasi(policy: Optional[Dict[str, Any]], order_id: str, owner_entity_id: str) -> Dict[str, Any]:
    """Kebijakan alokasi + konteks lokasi: `_site_id` (lokasi pesanan, P8), `_kota` (kota pilihan sales, G1-D; pesanan
    lama = kota lokasinya), `_ambil` (toko mengambil sendiri), `_cadangan` (urutan kota cadangan PT dari pengaturan)."""
    from services import kota as _kota
    pol = {**DEFAULT_ALLOCATION_POLICY, **(policy or {})}
    if order_id and not (pol.get("_site_id") or pol.get("_kota")):
        o = await db.sales_orders.find_one({"id": order_id}, {"_id": 0, "fulfillment_site_id": 1, "fulfillment_method": 1,
                                                              "fulfillment_city": 1}) or {}
        pol["_site_id"], pol["_kota"] = o.get("fulfillment_site_id") or "", o.get("fulfillment_city") or ""
        pol["_ambil"] = o.get("fulfillment_method") == "ambil"
    if pol.get("_site_id") and not pol.get("_kota"):
        pol["_kota"] = await _kota.kota_dari_lokasi(pol["_site_id"])
    if pol.get("_cadangan") is None:
        pol["_cadangan"] = await _kota.baris_cadangan(owner_entity_id)
    return pol


async def _gudang_alokasi() -> Dict[str, Dict[str, Any]]:
    """Gudang master + `_kota` (kota lokasinya) untuk peringkat alokasi."""
    from services.kota import kota_gudang
    sites = {s["id"]: s for s in await baca_sekali.semua("warehouse_sites", {}, {"_id": 0, "id": 1, "name": 1, "city": 1,
                                                                                 "city_code": 1})}
    whs = {w["id"]: w for w in await baca_sekali.semua("warehouses", {})}
    for w in whs.values():
        w["_kota"] = kota_gudang(w, sites)
    return whs


def _wh_rank_factory(warehouses: Dict[str, Any], city: str, site_id: str = "", kota: str = "",
                     cadangan: Optional[List[Dict[str, Any]]] = None):
    """Peringkat gudang untuk alokasi. Urutan: lokasi yang sudah ditentukan (`site_id`; P9.6) → SEMUA lokasi di kota
    pilihan sales (`kota`; G1-D, keputusan pemilik Sales 8) → kota pelanggan → kota cadangannya (pengaturan
    `allocation.city_fallback_order`). Nama kota dibandingkan lewat `services.kota` ("Kota Bandung" = "Bandung")."""
    from services import kota as _kota
    urut = _kota.urutan_cadangan(city, cadangan if cadangan is not None else _kota.baris_cadangan_bawaan())
    pilihan = _kota.kunci_kota(kota)
    priority = list(dict.fromkeys(([pilihan] if pilihan else []) + urut))

    def rank(wid: str) -> int:
        w = warehouses.get(wid, {})
        if site_id and w.get("site_id") == site_id:
            return 0
        c = _kota.kota_gudang(w)
        return (priority.index(c) + 1) if c in priority else 99
    return rank


def _fifo_key(r: Dict[str, Any]) -> str:
    """P9.6 — FIFO kain = tanggal MASUK (`received_date`), bukan `created_at` (roll potongan/retur lahir ulang)."""
    return r.get("received_date") or r.get("created_at", "")


def _lot_age(rolls_in_lot: List[Dict[str, Any]]) -> str:
    return min((_fifo_key(r) for r in rolls_in_lot), default="")


def _tingkat_kota(warehouses: Dict[str, Any], policy: Dict[str, Any], wh_rank):
    """G1-D — kelompok kota satu roll terhadap KOTA PILIHAN: (urutan, kunci kota); urutan ≤ 1 = kota pilihan. Tanpa kota
    pilihan semua roll satu kelompok (umur lot yang menentukan). Ambil sendiri: tempat ambilnya mendahului lokasi lain di
    kota itu; dikirim: semua lokasi di kota itu setara."""
    from services.kota import kota_gudang

    def tingkat(r: Dict[str, Any]) -> "Tuple[int, str]":
        if not policy.get("_kota"):
            return (1, "")
        n = wh_rank(r["warehouse_id"])
        if n <= 1:
            return (n if policy.get("_ambil") else 1, "")
        return (n, kota_gudang(warehouses.get(r["warehouse_id"], {})))
    return tingkat


def _langkah_kota(rolls: List[Dict[str, Any]], tingkat) -> List[List[Dict[str, Any]]]:
    """Kumpulan roll yang dicoba berurutan saat mencari SATU lot yang cukup: kota pilihan (tempat ambil dulu) → tiap kota
    lain menurut urutannya → gabungan kota pilihan + kota lain, ditambah satu per satu."""
    ada = sorted({tingkat(r) for r in rolls})
    pilihan, lain = [t for t in ada if t[0] <= 1], [t for t in ada if t[0] > 1]
    out = [pilihan[:i + 1] for i in range(len(pilihan))] + [[t] for t in lain]
    out += [pilihan + lain[:i + 1] for i in range(len(lain)) if len(pilihan) + i > 0]
    return [[r for r in rolls if tingkat(r) in t] for t in out]


def _order_rolls_in_lot(rolls: List[Dict[str, Any]], wh_rank, location_pref: str, tingkat) -> List[Dict[str, Any]]:
    """Urutkan roll dalam satu lot: roll yang di-pegging (untuk demand ini) dulu →
    location_pref → FEFO/roll-eff."""
    def key(r):
        earmarked_here = 0 if r.get("earmarked_for") else 1
        if location_pref == "fewest_splits":   # G1-D — gulungan paling sedikit, tetapi tetap kota pilihan dulu
            return (earmarked_here, tingkat(r), -float(r["length_remaining"]), wh_rank(r["warehouse_id"]), _fifo_key(r))
        # single_warehouse & nearest_customer → lokasi pesanan / gudang prioritas dulu, FIFO, roll besar dulu
        return (earmarked_here, wh_rank(r["warehouse_id"]), _fifo_key(r), -float(r["length_remaining"]))
    return sorted(rolls, key=key)


def _lot_has_earmark(rolls_in_lot: List[Dict[str, Any]]) -> bool:
    return any(r.get("earmarked_for") for r in rolls_in_lot)


def _order_lots(lots: List[str], by_lot: Dict[str, List[Dict[str, Any]]],
                per_lot_available: Dict[str, float], lot_selection: str) -> List[str]:
    # Lot yang berisi roll di-pegging (untuk demand ini) selalu didahulukan.
    def peg_key(l):
        return 0 if _lot_has_earmark(by_lot[l]) else 1
    if lot_selection == "smallest_fit":
        return sorted(lots, key=lambda l: (peg_key(l), per_lot_available[l]))
    if lot_selection == "largest_fit":
        return sorted(lots, key=lambda l: (peg_key(l), -per_lot_available[l]))
    return sorted(lots, key=lambda l: (peg_key(l), _lot_age(by_lot[l])))  # fefo/fifo → lot tertua dulu


def _select_single_lot(lots_enough: List[str], by_lot, per_lot_available, lot_selection: str) -> str:
    # Bila ada lot pegged yang cukup, pilih dari situ dulu (pegging customer pakai stok-nya).
    pegged = [l for l in lots_enough if _lot_has_earmark(by_lot[l])]
    pool = pegged or lots_enough
    if lot_selection == "smallest_fit":
        return min(pool, key=lambda l: per_lot_available[l])
    if lot_selection == "largest_fit":
        return max(pool, key=lambda l: per_lot_available[l])
    return min(pool, key=lambda l: _lot_age(by_lot[l]))  # fefo/fifo


def kelompok_lot(r: Dict[str, Any], policy: Optional[Dict[str, Any]] = None) -> str:
    """G1-D — nama kelompok lot satu roll menurut aturan toko: nomor lot; "wajib satu celupan" (`dye_lot_strict`) = nomor
    celup (cadangan nomor lot). Satu definisi untuk perencana, acuan kiriman, dan pemeriksa roll pilihan."""
    if (policy or {}).get("dye_lot_strict"):
        return r.get("dye_lot") or r.get("lot") or "—"
    return r.get("lot") or "—"


def wajib_satu_lot(policy: Optional[Dict[str, Any]]) -> bool:
    p = policy or {}
    return bool(p.get("dye_lot_strict")) or p.get("lot_mode") == "strict_single"


def _panjang(rolls: List[Dict[str, Any]]) -> float:
    return round(sum(float(r["length_remaining"]) for r in rolls), 2)


def _per_lot(rolls: List[Dict[str, Any]], policy: Dict[str, Any]) -> Dict[str, List[Dict[str, Any]]]:
    out: Dict[str, List[Dict[str, Any]]] = {}
    for r in rolls:
        out.setdefault(kelompok_lot(r, policy), []).append(r)
    return out


def _satu_lot(rolls: List[Dict[str, Any]], Q: float, langkah, policy: Dict[str, Any], lot_selection: str,
              hanya: Optional[List[str]] = None) -> "List[Tuple[str, List[Dict[str, Any]]]]":
    """G1-D — [(lot, roll)] satu lot yang cukup untuk `Q`, atau []. KOTA dulu, umur lot kedua: di tiap langkah kota
    (`_langkah_kota`) dicari lot yang cukup dari roll langkah itu saja. `hanya` = batasi ke lot tertentu."""
    if hanya is not None:
        rolls = [r for r in rolls if kelompok_lot(r, policy) in hanya]
    for bagian in langkah(rolls):
        by_lot = _per_lot(bagian, policy)
        per_lot = {x: _panjang(rs) for x, rs in by_lot.items()}
        cukup = [x for x in by_lot if per_lot[x] + 0.01 >= Q]
        if cukup:
            satu = _select_single_lot(cukup, by_lot, per_lot, lot_selection)
            return [(satu, by_lot[satu])]
    return []


def _campur_lot(rolls: List[Dict[str, Any]], Q: float, tingkat, policy: Dict[str, Any], lot_selection: str,
                dulu: List[str]) -> "List[Tuple[str, List[Dict[str, Any]]]]":
    """G1-D — [(lot, roll)] dari beberapa lot: kota pilihan dihabiskan dulu, baru kota berikutnya. Di tiap kota: lot yang
    sudah dipakai (`dulu`), satu lot yang cukup untuk sisanya, baru campur menurut urutan lot. Dengan kota pilihan, roll
    yang disisihkan untuk pesanan ini mendahului semuanya."""
    out: List[Tuple[str, List[Dict[str, Any]]]] = []
    sisih = [r for r in rolls if r.get("earmarked_for")] if policy.get("_kota") else []
    lain = [r for r in rolls if not r.get("earmarked_for")] if sisih else rolls
    kelompok = ([sisih] if sisih else []) + [[r for r in lain if tingkat(r) == t] for t in sorted({tingkat(r) for r in lain})]
    dulu, sisa = list(dulu), Q
    for bagian in kelompok:
        if sisa <= 0.01:
            break
        satu = (_satu_lot(bagian, sisa, lambda rs: [rs], policy, lot_selection, dulu)
                or _satu_lot(bagian, sisa, lambda rs: [rs], policy, lot_selection))
        by_lot = _per_lot(bagian, policy)
        urut = _order_lots(list(by_lot), by_lot, {x: _panjang(rs) for x, rs in by_lot.items()}, lot_selection)
        urut = [x for x in dulu if x in by_lot] + [x for x in urut if x not in dulu]
        out += satu or [(x, by_lot[x]) for x in urut]
        dulu += [x for x in by_lot if x not in dulu]
        sisa = 0.0 if satu else round(sisa - _panjang(bagian), 2)
    return out


def _pilih_lot(rolls: List[Dict[str, Any]], by_lot: Dict[str, List[Dict[str, Any]]], per_lot: Dict[str, float],
               terbesar: str, Q: float, strict: bool, policy: Dict[str, Any], lot_selection: str,
               tingkat) -> "Tuple[List[Tuple[str, List[Dict[str, Any]]]], str]":
    """G1-D — lot (beserta rollnya) yang boleh dipakai, berurutan, + alasannya dalam bahasa sehari-hari.

    `_lot_acuan` = lot yang sudah dipegang/dikirim pesanan ini untuk barang yang sama; `_lot_disetujui` = lot lain yang
    disetujui toko; `_lot_campur` = toko setuju campur untuk pencadangan ini. Aturan pemilik: satu lot dihitung per
    kiriman; sisa dari lot berbeda menunggu persetujuan toko. KOTA pilihan lebih dulu, umur lot kedua:
      * wajib satu lot  → lot yang cukup di kota pilihan → di kota lain menurut urutan → gabungan kota → lot terbesar;
      * selain itu      → kota pilihan dihabiskan dulu (satu lot bila cukup, campur bila perlu), baru kota lain."""
    acuan = list(policy.get("_lot_acuan") or [])
    punya = [x for x in acuan if x in by_lot]
    sisihan = [x for x in by_lot if _lot_has_earmark(by_lot[x])]   # disisihkan untuk pesanan/toko ini

    def satu(hanya: Optional[List[str]] = None, langkah=lambda rs: _langkah_kota(rs, tingkat)):
        return _satu_lot(rolls, Q, langkah, policy, lot_selection, hanya)

    if strict:
        disetujui = set(policy.get("_lot_disetujui") or [])
        setuju = [x for x in _order_lots(list(by_lot), by_lot, per_lot, lot_selection) if x in disetujui]
        if acuan:
            pilih = satu(punya) or satu(setuju)
            if pilih:
                return pilih, f"Lot {pilih[0][0]}: sama dengan yang sudah dipegang pesanan ini atau disetujui toko."
            return ([(x, by_lot[x]) for x in dict.fromkeys(punya + setuju)],
                    "Hanya lot yang sudah dipegang pesanan ini atau disetujui toko.")
        pilih = satu(sisihan) or satu()
        if pilih:
            return pilih, f"Cukup dari satu lot: {pilih[0][0]}."
        tambah = [x for x in setuju if x != terbesar]
        return ([(x, by_lot[x]) for x in [terbesar, *tambah]],
                f"Toko ini wajib satu lot: lot terbesar {terbesar} ({per_lot[terbesar]:g})"
                + (", ditambah lot yang disetujui toko." if tambah else "."))

    def di_kota(rs: List[Dict[str, Any]]) -> List[List[Dict[str, Any]]]:
        return _langkah_kota([r for r in rs if tingkat(r)[0] <= 1], tingkat)

    lot_sama = policy.get("lot_mode") != "allow_mixed" or policy.get("_lot_campur")
    pilih = satu(punya, di_kota) if lot_sama else []
    if pilih:
        return pilih, f"Lot {pilih[0][0]}: sama dengan yang sudah dipegang pesanan ini."
    pilih = satu(sisihan) or satu(None, di_kota)
    if pilih:
        return pilih, f"Cukup dari satu lot: {pilih[0][0]}."
    pilih = _campur_lot(rolls, Q, tingkat, policy, lot_selection, punya if lot_sama else [])
    if len({x for x, _rs in pilih}) == 1 and _panjang([r for _x, rs in pilih for r in rs]) + 0.01 >= Q:
        return pilih, f"Cukup dari satu lot: {pilih[0][0]}."
    return pilih, "Tidak ada satu lot yang cukup, jadi diambil dari beberapa lot."


def _kalimat_kota(policy: Dict[str, Any], strict: bool, cukup: bool, dari: Dict[str, float], lain: Dict[str, float],
                  kurang: float) -> str:
    """G1-D — kalimat asal kota untuk layar; "" bila semuanya dari kota pilihan. `cukup` = kota pilihan sebenarnya cukup
    (yang dipakai: roll yang disisihkan, atau lot yang sama dengan kiriman sebelumnya)."""
    from services.kota import nama_kota
    pilihan = nama_kota(policy.get("_kota"))
    if not pilihan:
        return ""
    if lain and kurang > 0.01:
        ada = ", ".join(f"{k} {q:g}" for k, q in lain.items())
        return (f"Ambil sendiri hanya dari {pilihan}: ada {dari.get(pilihan, 0):g}, kurang {kurang:g}. Di kota lain ada {ada}. "
                "Pindahkan tempat ambil bila toko mau, atau sisanya menunggu.")
    if not [k for k in dari if k != pilihan]:
        return ""
    sebab = "" if cukup else (f"Di {pilihan} tidak ada satu lot yang cukup. " if strict else f"Stok di {pilihan} tidak cukup. ")
    return f"{sebab}Diambil dari {', '.join(f'{k} {q:g}' for k, q in dari.items())}."


def _build_allocation_plan(rolls: List[Dict[str, Any]], quantity: float, city: str,
                           warehouses: Dict[str, Any], policy: Dict[str, Any],
                           order_id: str = "") -> Dict[str, Any]:
    """READ-ONLY: hasilkan urutan roll (`ordered_rolls`) + meta lot untuk 1 baris.
    Menerapkan R1/R2/R3/R4 + location_pref. Tidak memutasi DB.

    G1-D — juga: `usable_available` (panjang yang boleh dipakai menurut aturan lot), `lot_blocked_qty` (bagian kebutuhan
    yang ADA di lot lain tetapi menunggu persetujuan toko), `largest_lot`/`largest_lot_qty`, `other_lots`;
    `from_cities` (asal kota), `stock_elsewhere` (ambil sendiri: stok kota lain yang TIDAK dipakai), `city_note`."""
    from services.kota import kota_gudang
    lot_mode = policy.get("lot_mode", "prefer_single")
    from config_registry import default_of   # KF-T2 (KF-06) — cadangan = bawaan registry "fifo" (dulu "fefo", alias lama)
    lot_selection = policy.get("lot_selection", default_of("allocation.lot_selection"))
    location_pref = policy.get("location_pref", "single_warehouse")
    wh_rank = _wh_rank_factory(warehouses, city, policy.get("_site_id", ""), policy.get("_kota", ""),
                               policy.get("_cadangan"))
    tingkat = _tingkat_kota(warehouses, policy, wh_rank)
    # P0-4 — `dye_lot_strict`: kelompok per nomor celup dan wajib satu kelompok.
    if policy.get("dye_lot_strict"):
        lot_mode = "strict_single"
    strict = lot_mode == "strict_single" and not policy.get("_lot_campur")

    def nama(r: Dict[str, Any]) -> str:
        return kota_gudang(warehouses.get(r["warehouse_id"], {})).title() or "kota lain"

    # G1-D — ambil sendiri: kain di kota lain bukan stok pesanan ini, hanya disebut supaya toko bisa pindah tempat ambil.
    luar = [r for r in rolls if tingkat(r)[0] > 1] if policy.get("_ambil") else []
    rolls = [r for r in rolls if tingkat(r)[0] <= 1] if luar else rolls
    di_luar: Dict[str, float] = {}
    for r in sorted(luar, key=tingkat):
        di_luar[nama(r)] = round(di_luar.get(nama(r), 0.0) + float(r["length_remaining"]), 2)

    by_lot = _per_lot(rolls, policy)
    per_lot_available = {lot: _panjang(rs) for lot, rs in by_lot.items()}
    di_kota = {lot: _panjang([r for r in rs if tingkat(r)[0] <= 1]) for lot, rs in by_lot.items()}
    total_available = round(sum(per_lot_available.values()), 2)
    Q = round(float(quantity), 2)
    terbesar = max(by_lot, key=lambda x: (per_lot_available[x], di_kota[x])) if by_lot else ""

    base = {"total_available": total_available, "lot_selection": lot_selection,
            "lot_mode_policy": lot_mode, "ordered_rolls": [], "usable_available": 0.0, "lot_blocked_qty": 0.0,
            "largest_lot": terbesar, "largest_lot_qty": per_lot_available.get(terbesar, 0.0), "other_lots": [],
            "from_cities": [], "stock_elsewhere": [{"city": k, "qty": q} for k, q in di_luar.items()], "city_note": ""}
    if Q <= 0.01 or total_available <= 0.01:
        return {**base, "reserved_qty": 0.0, "backorder_qty": round(max(Q, 0), 2),
                "lot_mode": "single", "lots_used": [], "requires_confirmation": False,
                "city_note": _kalimat_kota(policy, strict, False, {}, di_luar, Q),
                "explanation": "Tidak ada stok tersedia." if total_available <= 0.01 else "Jumlah nol."}

    pilih, reason = _pilih_lot(rolls, by_lot, per_lot_available, terbesar, Q, strict, {**policy, "lot_mode": lot_mode},
                               lot_selection, tingkat)
    usable = _panjang([r for _x, rs in pilih for r in rs])
    if strict and policy.get("_lot_tunggu") and usable + 0.01 < Q:
        pilih, usable, reason = [], 0.0, "Menunggu sampai ada satu lot yang cukup."
    elif policy.get("_tunggu_penuh") and usable + 0.01 < Q:   # VP-3
        pilih, usable, reason = [], 0.0, "Menunggu sampai satu versi warna cukup untuk semuanya."
    ordered_rolls: List[Dict[str, Any]] = []
    for _lot, rs in pilih:
        ordered_rolls.extend(_order_rolls_in_lot(rs, wh_rank, location_pref, tingkat))
    blocked = round(max(min(Q, total_available) - usable, 0.0), 2) if strict else 0.0

    # Simulasi konsumsi untuk tahu lot AKTUAL, kota asal & qty terpenuhi (tanpa mutasi)
    effective = min(Q, usable)
    consumed = 0.0
    lots_used: List[str] = []
    dari: Dict[str, float] = {}
    for r in ordered_rolls:
        if consumed + 0.01 >= effective:
            break
        rlen = float(r["length_remaining"])
        take = min(rlen, round(effective - consumed, 2))
        if take <= 0.01:
            continue
        consumed = round(consumed + take, 2)
        dari[nama(r)] = round(dari.get(nama(r), 0.0) + take, 2)
        lt = r.get("lot") or "—"
        if lt not in lots_used:
            lots_used.append(lt)

    actual_lot_mode = "single" if len(lots_used) <= 1 else "mixed"
    requires_confirmation = (lot_mode == "prefer_single" and actual_lot_mode == "mixed")
    backorder = round(max(Q - consumed, 0.0), 2)
    if blocked > 0.01:
        reason += f" {blocked:g} lagi ada di lot lain dan menunggu persetujuan toko."
    elif backorder > 0.01:
        reason += f" Sisa {backorder:g} Pending, menunggu barang datang."
    if actual_lot_mode == "mixed":
        reason += f" Lot dipakai: {', '.join(lots_used)}."
    kota_cukup = (max if strict else sum)(di_kota.values()) + 0.01 >= Q
    catatan = _kalimat_kota(policy, strict, kota_cukup, dari, di_luar, backorder)
    dipakai = {x for x, _rs in pilih}
    return {**base, "ordered_rolls": ordered_rolls, "reserved_qty": round(consumed, 2), "usable_available": usable,
            "backorder_qty": backorder, "lot_mode": actual_lot_mode, "lots_used": lots_used,
            "lot_blocked_qty": blocked if blocked > 0.01 else 0.0,
            "other_lots": [{"lot": x, "qty": per_lot_available[x]}
                           for x in sorted(by_lot, key=lambda y: (-per_lot_available[y], y)) if x not in dipakai],
            "from_cities": [{"city": k, "qty": q} for k, q in dari.items()], "city_note": catatan,
            "requires_confirmation": requires_confirmation, "explanation": f"{reason} {catatan}".strip()}


def single_lot_detail(product_id: str, plan: Dict[str, Any], quantity: float, nama: str = "", unit: str = "",
                      sebut_lot: bool = True) -> Dict[str, Any]:
    """G1-D — 409 saat aturan lot toko tidak bisa dipenuhi: menyebut lot terbesar yang ada."""
    sat = f" {unit}" if unit else ""
    return {"code": "SINGLE_LOT_NOT_ENOUGH", "product_id": product_id, "requested_qty": round(float(quantity), 2),
            "message": (f"{nama or 'Barang ini'}: toko ini wajib satu lot per kiriman, dan tidak ada satu lot yang cukup untuk "
                        f"{quantity:g}{sat}. Lot terbesar yang ada {plan['largest_lot'] + ' ' if sebut_lot else ''}({plan['largest_lot_qty']:g}{sat})."),
            "largest_lot": {"lot": plan["largest_lot"], "qty": plan["largest_lot_qty"]}}


def _explain_allocation(qty: float, lots: List[str], wh: Dict[str, Any], owner: str,
                        order_lot_mode: str, policy: Dict[str, Any], plan: Dict[str, Any]) -> str:
    """CLARITY (KN_15 §6.0): kalimat penjelasan per sub-alokasi (per warehouse)."""
    lot_txt = lots[0] if len(lots) == 1 else (" + ".join(lots) if lots else "—")
    from config_registry import default_of   # KF-T2 — penjelasan memakai cadangan yang sama dengan mesin (dulu "fefo")
    sel = policy.get("lot_selection", default_of("allocation.lot_selection")).upper()
    wh_name = wh.get("name", wh.get("id", "Gudang"))
    if len(lots) > 1:
        base = f"{qty} dari Lot {lot_txt} ({sel}) · {wh_name} — lintas-lot di gudang ini."
    else:
        base = f"{qty} dari Lot {lot_txt} ({sel}) · {wh_name} — lot tunggal."
    if order_lot_mode == "mixed" and len(lots) <= 1:
        base += " Bagian dari pemenuhan lintas-lot (baris mixed)."
    return f"{base} {plan.get('city_note') or ''}".strip()   # G1-D — diambil dari kota mana


async def preview_line_allocation(product_id: str, quantity: float, city: str,
                                  owner_entity_id: str, policy: Dict[str, Any],
                                  order_id: str = "", customer_id: str = "",
                                  required_grade: str = "", mutu_minimum: str = "") -> Dict[str, Any]:   # BSK — "BS" = Pesanan BS
    """READ-ONLY: rencana alokasi 1 baris (tanpa reservasi) — untuk preview & konfirmasi mixed-lot."""
    warehouses = await _gudang_alokasi()
    rolls = await roll_layak(product_id, owner_entity_id, order_id, customer_id, required_grade, mutu_minimum=mutu_minimum)
    pol = await _lengkapi_lokasi(policy, order_id, owner_entity_id)
    plan = _build_allocation_plan(rolls, quantity, city, warehouses, pol, order_id)
    return {
        "product_id": product_id,
        "requested_qty": round(float(quantity), 2),
        "reserved_qty": plan["reserved_qty"],
        "backorder_qty": plan["backorder_qty"],
        "lot_mode": plan["lot_mode"],
        "lots_used": plan["lots_used"],
        "requires_confirmation": plan["requires_confirmation"],
        "explanation": plan["explanation"],
        "total_available": plan["total_available"],
        # G1-D — bagian kebutuhan yang terhalang aturan lot toko + lot terbesar yang ada (dialog pilihan)
        "lot_blocked_qty": plan["lot_blocked_qty"],
        "largest_lot": plan["largest_lot"], "largest_lot_qty": plan["largest_lot_qty"], "other_lots": plan["other_lots"],
        # G1-D — asal kota; ambil sendiri: stok kota lain yang tidak dipakai; kalimatnya untuk layar
        "from_cities": plan["from_cities"], "stock_elsewhere": plan["stock_elsewhere"], "city_note": plan["city_note"],
        "lot_selection": pol["lot_selection"],
        "lot_mode_policy": pol["lot_mode"],
        "dye_lot_strict": bool(pol.get("dye_lot_strict", False)),
    }


async def makloon_guard(product_id: str, owner_entity_id: str, total_available: float, quantity: float,
                        pol: Optional[Dict[str, Any]] = None, override: bool = False,
                        prompt: bool = False) -> Dict[str, Any]:
    """Stok yang dicadangkan untuk makloon (material_reservations aktif) tidak boleh dijanjikan ke sales.
    Mode `allocation.makloon_reserve_mode`: block (default) | approve (boleh dengan persetujuan manajer).
    FIX-9 — `total_available` = panjang BEBAS roll (kunci makloon sudah keluar); yang masih dilindungi di sini hanya
    cadangan yang BELUM terkunci di roll (stok kurang saat mengunci)."""
    from services import material_reservation_service as _mres
    # G5-B — yang sudah dijanjikan ke pesanan ini tidak pernah menjadi bahan cadangan makloon (`free_for_commitment`)
    protected = 0.0 if (pol or {}).get("_hanya_janji") else await _mres.unlocked_by_others(product_id, owner_entity_id)
    out = {"sellable": round(total_available, 2), "protected": protected, "overlap": 0.0, "blocked": False}
    if protected <= QTY_EPS:
        return out
    sellable = round(max(total_available - protected, 0.0), 2)
    if quantity <= sellable + QTY_EPS:
        return {**out, "sellable": sellable}
    if (pol or {}).get("makloon_reserve_mode") == "approve":
        if override:
            return {**out, "overlap": round(min(quantity, total_available) - sellable, 2)}
        if prompt:
            raise HTTPException(status_code=409, detail={
                "code": "MAKLOON_RESERVED_APPROVAL",
                "message": (f"Stok bebas hanya {sellable:g} — {protected:g} dicadangkan untuk makloon. "
                            f"Lanjutkan memakai stok makloon dengan persetujuan manajer?"),
                "product_id": product_id, "free_qty": sellable, "makloon_reserved_qty": protected,
                "requested_qty": round(quantity, 2)})
    return {**out, "sellable": sellable, "blocked": True}


def makloon_block_detail(product_id: str, guard: Dict[str, Any], quantity: float) -> Dict[str, Any]:
    return {"code": "MAKLOON_RESERVED",
            "message": (f"Stok bebas hanya {guard['sellable']:g} dari {quantity:g} yang diminta — "
                        f"{guard['protected']:g} sudah dicadangkan untuk makloon. Kurangi jumlah atau "
                        f"aktifkan backorder."),
            "product_id": product_id, "free_qty": guard["sellable"],
            "makloon_reserved_qty": guard["protected"], "requested_qty": round(quantity, 2)}


async def allocate_and_reserve_rolls(
    product_id: str, quantity: float, city: str, owner_entity_id: str, order_id: str,
    allow_partial: bool = False, policy: Optional[Dict[str, Any]] = None, customer_id: str = "",
    makloon_override: bool = False, makloon_prompt: bool = False, required_grade: str = "",
    info: Optional[Dict[str, Any]] = None, _ulang: int = 3, mutu_minimum: str = "",
) -> List[Dict[str, Any]]:
    """Reservasi roll owner-scoped untuk 1 baris order — POLICY-AWARE (Sub-fase 1.7).

    Menerapkan KN_15 §6 (R1 single-lot preference, R2 mixed-lot exception, R3 lot
    selection fefo/fifo/smallest/largest, R4 lot_mode prefer_single/strict_single/
    allow_mixed) + location_pref. Mengembalikan daftar alokasi per warehouse
    (kompatibel struktur SO lama) + `lot_mode` & `allocation_explanation` (CLARITY).

    Sub-fase 1.6 — Backorder:
      - `allow_partial=False` (default): bila stok < quantity → 409.
      - `allow_partial=True`: reservasi hanya sebesar stok TERSEDIA; sisa = backorder.

    G1-D — pesanan penjualan TIDAK memanggil fungsi ini langsung: lewat `services/alokasi_pesanan.py`, yang wajib
    membawa konteks pesanan (toko, aturan lot, lot kiriman sebelumnya, persetujuan, kota); dijaga
    `verify_alokasi_pesanan.py`. `info` (bila diberikan) diisi angka rencana: `lot_blocked_qty`, `other_lots`,
    `largest_lot`, `largest_lot_qty`, `usable_available`, `total_available`, `stock_elsewhere`, `city_note`.

    Roll rencana yang keburu diambil pesanan lain membuat hasil kurang dari rencana: yang baru dipegang panggilan ini
    dilepas, lalu direncanakan ulang dari stok saat itu (paling banyak `_ulang` kali). Tanpa ini pesanan "wajib satu lot"
    memegang separuh lot yang diperebutkan dan menunggu, padahal lot lain cukup untuk semuanya.

    G5-B — roll yang sudah dijanjikan ke pesanan lain tidak ikut direncanakan (`hak_roll`), dan sesudah dipegang diperiksa
    sekali lagi: yang ternyata memakan bagian pesanan lain dilepas lalu direncanakan ulang. `policy["_hanya_janji"]` = hanya
    memakai roll yang dijanjikan ke pesanan ini.
    """
    from services import hak_roll
    pol = await _lengkapi_lokasi(policy, order_id, owner_entity_id)
    warehouses = await _gudang_alokasi()

    rolls = await roll_layak(product_id, owner_entity_id, order_id, customer_id, required_grade, bool(pol.get("_hanya_janji")), mutu_minimum)
    plan = _build_allocation_plan(rolls, quantity, city, warehouses, pol)
    if (makloon_override and pol.get("makloon_reserve_mode") == "approve"
            and plan["total_available"] + QTY_EPS < quantity):
        # FIX-9 — panjang terkunci makloon tidak ada di `rolls`; persetujuan manajer (mode approve) MEMINJAM kunci
        # sebanyak kekurangan (dilepas di roll, cadangan tetap → jadi "belum terkunci") lalu rencana dihitung ulang.
        from services import makloon_roll_lock as _mlk
        if await _mlk.borrow_for_order(product_id, owner_entity_id, quantity - plan["total_available"], order_id,
                                       actor="Persetujuan manajer (mode approve)"):
            _ulang = 0   # kunci makloon hanya dipinjam sekali per persetujuan
            rolls = await roll_layak(product_id, owner_entity_id, order_id, customer_id, required_grade, mutu_minimum=mutu_minimum)
            plan = _build_allocation_plan(rolls, quantity, city, warehouses, pol)
    guard = await makloon_guard(product_id, owner_entity_id, plan["total_available"], quantity, pol,
                                override=makloon_override, prompt=makloon_prompt)
    total_available = guard["sellable"]
    usable = plan["usable_available"]
    if info is not None:
        info.update({k: plan[k] for k in ("lot_blocked_qty", "other_lots", "largest_lot", "largest_lot_qty",
                                          "usable_available", "total_available", "stock_elsewhere", "city_note")})

    if total_available + QTY_EPS < quantity and not allow_partial:
        if guard["blocked"]:
            raise HTTPException(status_code=409, detail=makloon_block_detail(product_id, guard, quantity))
        rendah, kosong = (0.0, 0.0) if required_grade else await mutu_tertahan(product_id, owner_entity_id, order_id, customer_id, mutu_minimum)
        raise HTTPException(
            status_code=409,
            detail=" ".join(x for x in (
                f"Stok milik entitas tidak mencukupi (tersedia {round(total_available,2)} dari {quantity}).",
                await _kalimat_draf(product_id, owner_entity_id),
                f"Ada {rendah:g} lagi di gudang, tetapi mutunya di bawah batas toko ini." if rendah > QTY_EPS else "",
                f"Ada {kosong:g} lagi di gudang yang grade-nya belum diisi. Minta gudang atau QC mengisinya." if kosong > QTY_EPS else "",
                "Pilih tetap pesan supaya sisanya menjadi Pending dan menunggu barang datang.", plan["city_note"]) if x),
        )

    if plan["lot_blocked_qty"] > QTY_EPS and not allow_partial:
        # G1-D — stoknya cukup, tetapi tidak dalam satu lot (dulu: "Stok berubah saat reservasi. Silakan refresh katalog.")
        p = await db.products.find_one({"id": product_id}, {"_id": 0, "name": 1, "base_unit": 1}) or {}
        from services.field_visibility import pelaku_boleh_lihat
        raise HTTPException(status_code=409, detail=single_lot_detail(
            product_id, plan, quantity, p.get("name", ""), p.get("base_unit", ""), await pelaku_boleh_lihat("lot")))
    effective_qty = round(min(quantity, total_available, usable), 2)
    if effective_qty <= QTY_EPS:
        return []  # full backorder (caller catat)

    remaining = effective_qty
    per_wh: Dict[str, Dict[str, Any]] = {}
    mine: List[Dict[str, Any]] = []   # jejak yang dibuat panggilan ini (bentuk `_rollback_reserved`)
    diambil: Dict[str, float] = {}
    kalah = periksa = False

    # Reservasi mengikuti URUTAN dari planner (R1/R2/R3 + location_pref).
    # KN-B28 / KN-A13 — toleransi kuantitas SAMA dengan pemotong roll (QTY_EPS), bukan 0,01:
    # dulu perencana bisa mereservasi roll utuh yang 0,009 lebih panjang dari yang diakui.
    for roll in plan["ordered_rolls"]:
        if remaining <= QTY_EPS:
            break
        rlen = float(roll["length_remaining"])
        wid = roll["warehouse_id"]
        bucket = per_wh.setdefault(wid, {"qty": 0.0, "rolls": [], "lots": set(), "dye_lots": set()})
        if rlen <= remaining + QTY_EPS and not roll.get("physical_length"):
            reserved = await _reserve_single_roll(roll["id"], order_id, (roll.get("earmarked_for") or {}).get("id") or "")
            if not reserved:
                kalah = True
                continue  # keburu diambil order lain → lewati
            mine.append({"kind": "whole", "roll_id": reserved["id"]})
            take = float(reserved["length_remaining"])
            diambil[roll["id"]], periksa = take, periksa or bool(roll.get("asal_dijanjikan"))
            bucket["rolls"].append({"roll_id": reserved["id"], "roll_no": reserved.get("roll_no"),
                                    "lot": reserved.get("lot"), "dye_lot": reserved.get("dye_lot") or reserved.get("lot"),
                                    "length": take})
            bucket["lots"].add(reserved.get("lot"))
            bucket["dye_lots"].add(reserved.get("dye_lot") or reserved.get("lot"))
            bucket["qty"] += take
            remaining -= take
        else:
            # WM-02 — reservasi PANJANG di induk; roll anak lahir saat potong fisik dikonfirmasi.
            take = round(min(rlen, remaining), 2)
            held = await _reserve_length(roll, take, order_id)
            if not held:
                kalah = True
                continue  # keburu diambil order lain (CAS panjang bebas) → roll berikutnya
            mine.append({"kind": "length", "roll_id": held["id"], "reservation_id": held["reservation_id"]})
            diambil[roll["id"]], periksa = take, periksa or bool(roll.get("asal_dijanjikan"))
            bucket["rolls"].append({"roll_id": held["id"], "roll_no": held.get("roll_no"),
                                    "reservation_id": held["reservation_id"], "pending_cut": True,
                                    "lot": held.get("lot"), "dye_lot": held.get("dye_lot") or held.get("lot"),
                                    "length": take})
            bucket["lots"].add(held.get("lot"))
            bucket["dye_lots"].add(held.get("dye_lot") or held.get("lot"))
            bucket["qty"] += take
            remaining = round(remaining - take, 2)

    # Roll yang disisihkan untuk pesanan ini tidak dilepas (penandanya hilang saat dipesan): hasil yang ada dipertahankan.
    disisihkan = any(r.get("earmarked_for") for r in plan["ordered_rolls"])
    langgar = (periksa and not disisihkan
               and not await hak_roll.masih_boleh(product_id, owner_entity_id, diambil, order_id))
    if langgar and _ulang <= 0:
        await _rollback_reserved(mine, {"type": "sales_order", "id": order_id})
        if allow_partial:
            return []
        raise HTTPException(status_code=409, detail="Stok berubah saat reservasi. Silakan refresh katalog.")
    if langgar or (remaining > QTY_EPS and kalah and _ulang > 0 and not disisihkan):
        await _rollback_reserved(mine, {"type": "sales_order", "id": order_id})
        await asyncio.sleep(random.uniform(0.01, 0.08))   # dua pesanan yang saling berebut tidak mengulang bersamaan
        return await allocate_and_reserve_rolls(
            product_id, quantity, city, owner_entity_id, order_id, allow_partial, policy, customer_id,
            makloon_override, makloon_prompt, required_grade, info, _ulang - 1, mutu_minimum)

    if remaining > 0.01 and not allow_partial:
        await release_order_rolls(order_id)
        raise HTTPException(status_code=409, detail="Stok berubah saat reservasi. Silakan refresh katalog.")

    # Lot mode aktual = gabungan lot lintas-warehouse (mixed bila >1 lot dipakai)
    all_lots = sorted({lot for info in per_wh.values() for lot in info["lots"] if lot})
    order_lot_mode = "single" if len(all_lots) <= 1 else "mixed"

    allocations: List[Dict[str, Any]] = []
    for wid, info in per_wh.items():
        wh = warehouses.get(wid, {})
        lots = sorted(x for x in info["lots"] if x)
        dye_lots = sorted(x for x in info["dye_lots"] if x)
        explanation = _explain_allocation(round(info["qty"], 2), lots, wh, owner_entity_id,
                                          order_lot_mode, pol, plan)
        allocations.append({
            "id": new_id("alloc"),
            "product_id": product_id,
            "warehouse_id": wid,
            "warehouse_name": wh.get("name", wid),
            "warehouse_city": wh.get("city", ""),
            "owner_entity_id": owner_entity_id,
            "quantity": round(info["qty"], 2),
            "lot": lots[0] if len(lots) == 1 else None,
            "lots": lots,
            "dye_lot": dye_lots[0] if len(dye_lots) == 1 else None,
            "dye_lots": dye_lots,
            "lot_mode": "single" if len(lots) <= 1 else "mixed",
            "allocation_explanation": explanation,
            "policy_lot_selection": pol["lot_selection"],
            "dye_lot_strict": bool(pol.get("dye_lot_strict", False)),
            "rolls": info["rolls"],
            "status": "allocated",
        })
        await db.inventory_movements.insert_one({
            "id": new_id("mov"), "product_id": product_id, "warehouse_id": wid,
            "owner_entity_id": owner_entity_id, "movement_type": "reservation",
            "quantity": round(info["qty"], 2), "unit": wh.get("unit", "meter"),
            "lot": lots[0] if lots else "", "roll_id": ",".join(r["roll_id"] for r in info["rolls"]),
            "source_document": order_id, "timestamp": now_iso(),
        })
        await rebuild_balance(product_id, wid, owner_entity_id)
    if allocations and guard["overlap"] > QTY_EPS:
        allocations[0]["makloon_overlap_qty"] = guard["overlap"]
    return allocations


TAHAN_LOT = "lot_approval"   # G1-D — penanda roll yang ditahan untuk pesanan selama toko belum menyetujui lotnya
TAHAN_ALIH = "alih_pesanan"   # G5-B — roll yang dilepas satu pesanan untuk pesanan lain, belum sempat dipegang penerimanya
TAHAN_OTOMATIS = [TAHAN_LOT, TAHAN_ALIH]   # dipasang sistem dan dilepas sistem; penyisihan orang (`/pegging`) tidak termasuk


async def lepas_tahanan_lot(order_id: str, roll_ids: Optional[List[str]] = None) -> int:
    """G1-D — lepas roll yang ditahan sistem untuk pesanan ini (`TAHAN_OTOMATIS`); `roll_ids` None = semuanya (pesanan
    batal/kedaluwarsa). Kekurangan yang berubah memakai `alokasi_pesanan.simpan_pesanan`. Penyisihan manual oleh orang
    (`/pegging`) tidak disentuh."""
    q: Dict[str, Any] = {"earmarked_for.id": order_id, "earmarked_for.source": {"$in": TAHAN_OTOMATIS}}
    if roll_ids is not None:
        q["id"] = {"$in": list(roll_ids)}
    from services import roll_hold_service as _rh
    ditahan = await _rh.disisihkan_dan_ditahan(q)
    from services import pembagian   # G5-B — tanpa tahanan rollnya bebas untuk pesanan lain
    await pembagian.catat_roll(q)
    n = (await db.inventory_rolls.update_many(q, {"$set": {"earmarked_for": None, "updated_at": now_iso()}})).modified_count
    for rid in ditahan:   # G3-C — roll yang masih ditahan tidak kembali sebagai stok bebas
        await _rh.selaraskan(rid)
    return n


async def release_order_rolls(order_id: str, return_to_rack_ids: Optional[List[str]] = None,
                              why: str = "", product_id: str = "", kunci: str = "", hanya: Optional[Iterable[str]] = None) -> float:
    """Lepas semua roll yang ter-reserve untuk order tertentu → kembali available.
    Mengembalikan total qty yang dilepas. Rebuild balance segmen terdampak.

    FIX-3b — (STM-OUT-1) roll `in_transit_sales` (sudah di Surat Jalan) TIDAK ikut dilepas. (FLW-OUT-4)
    `return_to_rack_ids` = roll yang SUDAH diambil dari rak (pindai-ambil): bin dikosongkan + penanda
    `return_to_rack{}` sehingga roll masuk antrean Penempatan Rak ("kembalikan ke rak", bin dipindai saat ditaruh) —
    bukan lagi menunjuk bin asal yang kosong.
    `product_id` (G7-T2) = satu barang saja (batal satu barang pesanan khusus). `hanya` (PP-27) = roll atau reservasi potong ini saja
    (barang yang sama ada di dua baris pesanan, satu barisnya dibatalkan).
    `kunci` (G7-T2) = tanda perbuatannya (saat niatnya ditulis): mutasinya ber-id dari tanda itu, jadi diteruskan sesudah server mati
    tidak menulis baris kedua, apa pun yang berubah di rollnya di sela itu; dibaca lagi oleh `dilepas_dari`."""
    barang = {"product_id": product_id} if product_id else {}
    pilih = None if hanya is None else {str(x) for x in hanya}
    if not product_id:
        await lepas_tahanan_lot(order_id)
    held = [r for r in await db.inventory_rolls.find(
        {"reserved_ref.id": order_id, "status": {"$in": RELEASABLE_HELD_STATUSES}, **barang}, {"_id": 0},
    ).to_list(10000) if pilih is None or r["id"] in pilih]
    back = set(return_to_rack_ids or [])
    segments = set()
    total = 0.0
    # WM-02 — reservasi panjang (belum dipotong) cukup ditarik dari induk; tidak ada roll anak.
    async for p in db.inventory_rolls.find({"length_reservations.ref.id": order_id, **barang}, {"_id": 0}):
        mine = [x for x in p["length_reservations"] if x["ref"]["id"] == order_id and (pilih is None or x["id"] in pilih)]
        if not mine:
            continue
        q = round(sum(float(x["qty"]) for x in mine), 2)
        # G7-T2 — mutasinya ditulis dulu ber-id cadangannya, seperti roll utuh di bawah: mati di antaranya tidak menghilangkannya.
        mov = f"lps_{order_id}_{p['id']}_{'_'.join(sorted(str(x['id']) for x in mine))}"
        await db.inventory_movements.update_one({"id": mov}, {"$setOnInsert": {
            "id": mov, **({"pelepasan": kunci} if kunci else {}), "product_id": p["product_id"], "warehouse_id": p["warehouse_id"],
            "owner_entity_id": p["owner_entity_id"], "movement_type": "release_reservation",
            "quantity": q, "unit": p.get("unit", "meter"), "lot": p.get("lot", ""), "roll_id": p["id"],
            "qty_rolls": None, "source_document": order_id, "timestamp": now_iso(),
            "note": "reservasi panjang (belum dipotong) dilepas" + (f": {why}" if why else "")}}, upsert=True)
        res = await db.inventory_rolls.update_one(
            {"id": p["id"]},
            [{"$set": {"length_reservations": {"$filter": {"input": "$length_reservations", "as": "r",
                                                           "cond": {"$and": [{"$ne": ["$$r.id", x["id"]]} for x in mine]}}},
                       "updated_at": now_iso()}}, _recompute_reserved_stage()])
        if res.modified_count:
            total += q
            segments.add((p["product_id"], p["warehouse_id"], p["owner_entity_id"]))
    if not held and not segments:
        await _serahkan_yang_di_jalan(order_id, barang, why)
        return 0.0
    for r in held:
        st: Dict[str, Any] = {"status": "available", "reserved_ref": None, "updated_at": now_iso()}
        if r["id"] in back:
            st.update({"bin_id": None, "bin_code": "", "return_to_rack": {"from_bin_id": r.get("bin_id") or "",
                                                                          "order_id": order_id, "why": why,
                                                                          "at": now_iso()}})
        # FIX-3b (STM-OUT-6) — CAS: roll masih milik order ini & status sama seperti dibaca. FIX-10 — lewat roll_state.
        st.pop("status", None)
        st.pop("updated_at", None)
        # G5-B — mutasinya ditulis dulu, ber-id tetap selama roll ini belum berpindah status: servernya mati sebelum rollnya
        # lepas → pelanjut menulis id yang sama; mati sesudahnya → mutasinya sudah ada (dulu hilang selamanya).
        mov = _id_lepas(order_id, r, kunci)
        await db.inventory_movements.update_one({"id": mov}, {"$setOnInsert": {
            "id": mov, **({"pelepasan": kunci} if kunci else {}), "product_id": r["product_id"], "warehouse_id": r["warehouse_id"],
            "owner_entity_id": r["owner_entity_id"], "movement_type": "release_reservation",
            "quantity": round(float(r.get("length_remaining", 0) or 0), 2), "unit": r.get("unit", "meter"),
            "lot": r.get("lot", ""), "roll_id": r["id"],
 # FASE U — satu baris mutasi menunjuk SATU roll fisik.
 "qty_rolls": (1 if r["id"] else None), "source_document": order_id, "timestamp": now_iso(),
            **({"note": "roll sudah diambil — kembalikan ke rak (bin dipindai saat ditaruh)"} if r["id"] in back else
               {"note": why} if product_id and why else {}),
        }}, upsert=True)
        if not await _rs.transition(r["id"], "available", from_=r["status"], reason=why or "reservasi pesanan dilepas",
                                    action="release", ref={"type": "sales_order", "id": order_id},
                                    extra_filter={"reserved_ref.id": order_id}, extra_set=st, rebuild=False):
            await _tidak_jadi_lepas(mov, r["id"], order_id)
            continue
        total += float(r.get("length_remaining", 0) or 0)
        segments.add((r["product_id"], r["warehouse_id"], r["owner_entity_id"]))
    await _serahkan_yang_di_jalan(order_id, barang, why)      # paling akhir: yang keburu dikirim selagi melepas ikut terlihat
    for p, w, o in segments:
        await rebuild_balance(p, w, o)
    return round(total, 2)


async def _serahkan_yang_di_jalan(order_id: str, barang: Dict[str, Any], why: str) -> None:
    """PINDAH-1 — roll pesanan yang sedang di jalan antar gudang tidak bisa kembali sekarang; yang memegangnya sejak ini pindahannya, bukan
    pesanannya. Tiba di mana pun, rollnya tersedia. Dulu ia tiba "dipesan" oleh pesanan yang sudah kembali ke draf, tanpa alokasi."""
    async for r in db.inventory_rolls.find({"reserved_ref.id": order_id, "status": "in_transit_transfer", "transfer_ref.id": {"$gt": ""}, **barang},
                                           {"_id": 0, "id": 1, "reserved_ref": 1, "transfer_ref": 1}):
        await db.inventory_rolls.update_one({"id": r["id"], "status": "in_transit_transfer", "reserved_ref": r["reserved_ref"], "transfer_ref": r["transfer_ref"]}, {
            "$set": {"reserved_ref": {"type": "wh_transfer", "id": r["transfer_ref"]["id"]}, "transfer_ref": None, "transfer_prior_status": None, "updated_at": now_iso()}})
    from services import bawa_transit      # ALUR-KIRIM — yang sedang dibawa ke Transit pulang ke gudang asalnya, yang sudah di sana disimpan lagi
    await bawa_transit.sesudah_lepas(order_id, why)


async def dilepas_dari(order_id: str, kunci: str) -> float:
    """G7-T2 — untuk pelanjut: panjang yang sudah dilepas perbuatan `kunci` itu (dari mutasinya), dan saldonya dihitung ulang.
    Rollnya mungkin sudah lepas semua tetapi prosesnya mati sebelum saldonya dihitung."""
    q = {"source_document": order_id, "movement_type": "release_reservation", "pelepasan": kunci}
    mutasi = await db.inventory_movements.find(q, {"_id": 0, "product_id": 1, "warehouse_id": 1, "owner_entity_id": 1, "quantity": 1}).to_list(None)
    for segmen in {(m["product_id"], m["warehouse_id"], m["owner_entity_id"]) for m in mutasi}:
        await rebuild_balance(*segmen)
    return round(sum(float(m.get("quantity") or 0) for m in mutasi), 2)


async def tautkan_potong(order_id: str, roll_id: str, reservation_id: str, sisa: float) -> None:
    """Entri alokasi roll ini menjadi entri potong tertunda (F-05: ditautkan ke roll anak saat potong)."""
    try:
        await db.sales_orders.update_one(
            {"id": order_id, "allocations.rolls.roll_id": roll_id},
            {"$set": {"allocations.$[a].rolls.$[x].pending_cut": True,
                      "allocations.$[a].rolls.$[x].reservation_id": reservation_id,
                      "allocations.$[a].rolls.$[x].length": sisa}},
            array_filters=[{"a.rolls.roll_id": roll_id}, {"x.roll_id": roll_id}])
    except Exception as exc:  # noqa: BLE001 — metadata alokasi; reservasi roll sudah benar
        logger.warning("[FIX-3b] tautan alokasi potong %s gagal: %s", roll_id, exc)


def _id_lepas(order_id: str, r: Dict[str, Any], kunci: str = "") -> str:
    """Id mutasi lepas satu roll: tetap selama roll itu belum berpindah status (waktu riwayat status terakhirnya), jadi pelanjut
    menulis id yang sama. P2-B — dulu membaca kolom `at` yang tidak pernah ada di riwayat, sehingga jatuh ke `updated_at`: roll yang
    dipindah rak atau dibaca alat di sela itu mendapat mutasi kedua."""
    akhir = ((r.get("status_history") or [{}])[-1] or {}).get("timestamp")
    return f"lps_{order_id}_{r['id']}_{kunci or akhir or r.get('updated_at') or ''}"


async def catat_lepas_sebagian(roll: Dict[str, Any], qty: float, order_id: str, putusan_id: str = "") -> str:
    """P2-B — mutasi lepas sebagian, ditulis SEBELUM rollnya berpindah status (seperti `release_order_rolls`): server yang mati di
    antaranya tidak menghilangkannya, dan pelanjut tidak menulis baris kedua. → id-nya."""
    mov = _id_lepas(order_id, roll, putusan_id)
    await db.inventory_movements.update_one({"id": mov}, {"$set": {"quantity": qty}, "$setOnInsert": {
        "id": mov, "product_id": roll["product_id"], "warehouse_id": roll["warehouse_id"],
        "owner_entity_id": roll["owner_entity_id"], "movement_type": "release_reservation",
        "unit": roll.get("unit", "meter"), "lot": roll.get("lot", ""), "roll_id": roll["id"],
        # FASE U — satu baris mutasi menunjuk SATU roll fisik.
        "qty_rolls": (1 if roll["id"] else None), "source_document": order_id, "timestamp": now_iso(),
        "note": "partial release (penyesuaian qty eskalasi)", **({"putusan_id": putusan_id} if putusan_id else {}),
    }}, upsert=True)
    return mov


async def _tidak_jadi_lepas(mov: str, roll_id: str, order_id: str) -> None:
    """Roll didahului orang lain tetapi masih dipegang pesanan ini: mutasi lepasnya ditarik."""
    if await db.inventory_rolls.find_one({"id": roll_id, "reserved_ref.id": order_id}, {"_id": 1}):
        await db.inventory_movements.delete_one({"id": mov})


async def release_order_rolls_partial(order_id: str, product_id: str, warehouse_id: str,
                                      qty: float, exclude_roll_ids: Optional[List[str]] = None, putusan_id: str = "") -> float:
    """S-6 (Gelombang 2) — lepas SEBAGIAN reservasi roll order utk satu produk+gudang.

    Dipakai saat manager menurunkan qty via eskalasi: roll kecil dilepas utuh dulu.
    Mengembalikan total qty yang benar-benar dilepas.

    FIX-3b (STM-OUT-1) — hanya roll yang BELUM berangkat (`RELEASABLE_HELD_STATUSES`) dan bukan
    `exclude_roll_ids` (roll yang sudah dipindai/terkirim di tugas itu, atau id reservasi potongnya). Sisa selisih yang lebih pendek dari satu roll
    TIDAK lagi memecah roll fisik diam-diam (fragmen tanpa tag): roll dilepas utuh lalu bagian yang masih dibutuhkan
    pesanan dicadangkan sebagai RESERVASI POTONG di roll itu (WM-02) — roll anak lahir saat potong fisik dikonfirmasi."""
    qty = round(float(qty), 2)
    if qty <= 0:
        return 0.0
    skip = set(exclude_roll_ids or [])
    held = [r for r in await db.inventory_rolls.find(
        {"reserved_ref.id": order_id, "product_id": product_id, "warehouse_id": warehouse_id,
         "status": {"$in": RELEASABLE_HELD_STATUSES}}, {"_id": 0},
    ).sort("length_remaining", 1).to_list(None) if r["id"] not in skip]
    remaining = qty
    released = 0.0
    segments = set()
    # WM-02 — kurangi reservasi panjang yang belum dipotong lebih dulu (tanpa fragmen roll).
    async for p in db.inventory_rolls.find(
            {"length_reservations.ref.id": order_id, "product_id": product_id, "warehouse_id": warehouse_id},
            {"_id": 0}):
        for x in sorted([x for x in p["length_reservations"] if x["ref"]["id"] == order_id and x["id"] not in skip], key=lambda x: x["qty"]):
            if remaining <= 0.01:
                break
            take = round(min(float(x["qty"]), remaining), 2)
            new_qty = round(float(x["qty"]) - take, 2)
            if new_qty <= QTY_EPS:
                pipe = [{"$set": {"length_reservations": {"$filter": {"input": "$length_reservations", "as": "r",
                                                                      "cond": {"$ne": ["$$r.id", x["id"]]}}}}}]
            else:
                pipe = [{"$set": {"length_reservations": {"$map": {"input": "$length_reservations", "as": "r", "in": {
                    "$cond": [{"$eq": ["$$r.id", x["id"]]}, {"$mergeObjects": ["$$r", {"qty": new_qty}]}, "$$r"]}}}}}]
            res = await db.inventory_rolls.update_one({"id": p["id"], "length_reservations.id": x["id"]},
                                                      pipe + [_recompute_reserved_stage()])
            if res.modified_count:
                remaining = round(remaining - take, 2)
                released = round(released + take, 2)
                segments.add((p["product_id"], p["warehouse_id"], p["owner_entity_id"]))
    for r in held:
        if remaining <= 0.01:
            break
        rlen = round(float(r.get("length_remaining", 0) or 0), 2)
        if rlen <= 0:
            continue
        take = rlen if rlen <= remaining + 0.01 else round(remaining, 2)
        mov = await catat_lepas_sebagian(r, take, order_id, putusan_id)
        if take == rlen:
            # lepas roll utuh (CAS: status & pemilik reservasi seperti dibaca)
            if not await _rs.transition(r["id"], "available", from_=r["status"],
                                        reason="lepas sebagian (penyesuaian qty eskalasi)", action="release_partial",
                                        ref={"type": "sales_order", "id": order_id},
                                        extra_filter={"reserved_ref.id": order_id}, extra_set={"reserved_ref": None},
                                        rebuild=False):
                await _tidak_jadi_lepas(mov, r["id"], order_id)
                continue
        else:
            # FIX-3b — roll tetap UTUH secara fisik: dilepas, lalu bagian yang masih dibutuhkan pesanan menjadi
            # reservasi potong (status reservasi = status roll sebelumnya; bucket saldo tetap).
            keep = round(rlen - take, 2)
            rsv = {"id": new_id("rsv"), "ref": {"type": "sales_order", "id": order_id}, "qty": keep,
                   "status": r["status"], "created_at": now_iso(), "note": "sisa reservasi sesudah penyesuaian qty"}
            if not await _rs.transition(
                    r["id"], "available", from_=r["status"], reason="lepas sebagian — sisa jadi reservasi potong",
                    action="release_partial", ref={"type": "sales_order", "id": order_id},
                    extra_filter={"reserved_ref.id": order_id}, extra_set={"reserved_ref": None},
                    pipeline=[{"$set": {"length_reservations": {"$concatArrays": [
                        {"$ifNull": ["$length_reservations", []]}, [{"$literal": rsv}]]}}},
                        _recompute_reserved_stage()], rebuild=False):
                await _tidak_jadi_lepas(mov, r["id"], order_id)
                continue
            await tautkan_potong(order_id, r["id"], rsv["id"], keep)
        remaining = round(remaining - take, 2)
        released = round(released + take, 2)
        segments.add((r["product_id"], r["warehouse_id"], r["owner_entity_id"]))
    for p, w, o in segments:
        await rebuild_balance(p, w, o)
    return released


async def set_order_rolls_status(order_id: str, new_status: str) -> int:
    """Ubah status roll milik order (mis. reserved→committed saat approve)."""
    # FIX-3b — hanya roll yang belum berangkat: roll `in_transit_sales` tidak pernah "di-commit ulang" (dulu approve/
    # backorder pada SO terkirim sebagian mengembalikan roll di truk ke `committed`).
    held = await db.inventory_rolls.find(
        {"reserved_ref.id": order_id, "status": {"$in": RELEASABLE_HELD_STATUSES}}, {"_id": 0},
    ).to_list(10000)
    segments = set()
    for r in held:
        if not _rs.allowed(r["status"], new_status):
            # FIX-10 — `picked/packed → committed` tidak ada di tabel (status ember yang tidak pernah ditulis): roll
            # seperti itu tidak "di-commit ulang" mundur; dilaporkan di log, bukan diubah diam-diam.
            logger.warning("[set_order_rolls_status] %s: %s → %s dilewati (tabel roll_state)", r["id"], r["status"],
                           new_status)
            continue
        await _rs.transition(r["id"], new_status, from_=r["status"], reason=f"status pesanan → {new_status}",
                             action="order_status", ref={"type": "sales_order", "id": order_id},
                             extra_filter={"reserved_ref.id": order_id}, rebuild=False)
        segments.add((r["product_id"], r["warehouse_id"], r["owner_entity_id"]))
    n = len(held)
    if new_status in ORDER_HELD_STATUSES:  # WM-02 — status reservasi panjang ikut (bucket saldo)
        async for p in db.inventory_rolls.find({"length_reservations.ref.id": order_id}, {"_id": 0}):
            await db.inventory_rolls.update_one(
                {"id": p["id"]}, {"$set": {"length_reservations.$[r].status": new_status, "updated_at": now_iso()}},
                array_filters=[{"r.ref.id": order_id}])
            segments.add((p["product_id"], p["warehouse_id"], p["owner_entity_id"]))
            n += 1
    for p, w, o in segments:
        await rebuild_balance(p, w, o)
    return n


# ── Pengiriman (Sub-fase 1.8): committed → in_transit_sales (SSOT-safe) ───────

SHIPPABLE_STATUSES = ["committed", "packed", "picked", "reserved"]


async def _rencana_kirim(order_id: str, product_id: str, warehouse_id: str, qty: float, roll_ids: Optional[List[str]] = None,
                         shipment_id: str = "") -> List[Dict[str, Any]]:
    """Roll mana yang berangkat untuk `qty` ini, sudah lolos semua syaratnya. Hanya membaca: dipakai `angkat_roll` (memeriksa seluruh
    isi truk sebelum roll pertama bergerak) dan `ship_order_rolls`. Yang sudah berangkat dengan surat jalan ini ikut disebut; semuanya
    sudah berangkat → syaratnya sudah dinilai sebelum berangkat, jadi surat jalannya mengikuti roll itu apa adanya."""
    sudah = await db.inventory_rolls.find(
        {"reserved_ref.id": order_id, "ship_ref": shipment_id, "status": "in_transit_sales"},
        {"_id": 0}).to_list(None) if shipment_id else []
    keluar = {r["id"]: r for r in sudah}
    if roll_ids and all(i in keluar for i in roll_ids):
        return [keluar[i] for i in roll_ids]
    # WM-02 lanjutan — roll anak wajib ADA fisik (potong dikonfirmasi) dan identitasnya terverifikasi
    # (tag RFID baru + sesi verifikasi) sebelum keluar. Tidak ada lagi potong otomatis saat dispatch.
    # FIX-3b (B2b FLW-OUT-5) — bila roll yang dikirim DIPINDAI saat ambil (`roll_ids`), gerbang identitas hanya untuk
    # roll yang ikut SJ ini: reservasi potong lain yang belum dipotong tidak lagi menahan kirim roll utuh (kirim
    # sebagian); tanpa pindai (jalur darurat) gerbang lama per produk×gudang tetap berlaku.
    if not roll_ids:
        await assert_cut_identity_ready(order_id, product_id, warehouse_id)
    else:
        kids = [k for k in await unverified_cut_children(order_id, product_id, warehouse_id) if k["id"] in set(roll_ids) - set(keluar)]
        if kids:
            raise HTTPException(status_code=409, detail=pesan_potongan(kids))
    held = await db.inventory_rolls.find(
        {"reserved_ref.id": order_id, "product_id": product_id, "warehouse_id": warehouse_id,
         "status": {"$in": SHIPPABLE_STATUSES}, "length_remaining": {"$gt": 0}}, {"_id": 0},
    ).to_list(10000)
    held.sort(key=lambda r: (r.get("created_at", ""), float(r.get("length_remaining", 0))))
    from services import roll_ditolak_pesanan as _rdt   # G3-C — roll yang ditolak tidak berangkat tanpa izin beralasan
    ditolak = {r["id"]: t for r in held if _rs.ditahan(r) and (t := _rdt.tanda(r, order_id)) and not t["izin"]}
    if roll_ids and set(roll_ids) & set(ditolak):
        raise _rdt.galat_kirim(sorted((r.get("roll_no") or r["id"], ditolak[r["id"]]["label"]) for r in held if r["id"] in ditolak and r["id"] in roll_ids))
    held = [r for r in held if r["id"] not in ditolak]
    held = sudah + held   # yang sudah berangkat dengan surat jalan ini dihitung lebih dulu
    if roll_ids:
        # AX-01 — hanya roll yang dipindai saat pick (identitas manifest), urut sesuai scan.
        order = {rid: i for i, rid in enumerate(roll_ids)}
        held = sorted((r for r in held if r["id"] in order), key=lambda r: order[r["id"]])
        if sum(float(r["length_remaining"]) for r in held) + 0.01 < qty:
            raise HTTPException(status_code=409, detail=(
                "Roll yang dipindai saat pick tidak cukup / tidak lagi milik order ini — pindai ulang roll yang dikirim."))
    total_avail = sum(float(r["length_remaining"]) for r in held)
    if total_avail + 0.01 < qty:
        raise HTTPException(
            status_code=409,
            detail=f"Roll commit untuk order tak cukup dikirim (tersedia {round(total_avail,2)} dari {qty}).")
    # FIX-3b (STM-OUT-5) — kirim = ROLL UTUH. Dulu kirim < panjang roll memecah roll diam-diam: roll anak berangkat
    # TANPA tag & tanpa jejak potong (lolos gerbang identitas WM-02). Rencana dihitung dulu (tanpa tulisan) supaya
    # penolakan tidak meninggalkan setengah roll berangkat.
    plan: List[Dict[str, Any]] = []
    left = qty
    for roll in held:
        if left <= 0.01:
            break
        rlen = float(roll["length_remaining"])
        if rlen > left + 0.01:
            raise HTTPException(status_code=409, detail=(
                f"Qty kirim {qty:g} tidak cocok dengan roll utuh (roll {roll.get('roll_no') or roll['id']} panjang "
                f"{rlen:g}, sisa kebutuhan {round(left, 2):g}). Kirim roll utuh — memotong roll wajib lewat reservasi "
                "potong (roll anak bertag sendiri)."))
        plan.append(roll)
        left = round(left - rlen, 4)
    return plan


def pesan_potongan(kids: List[Dict[str, Any]]) -> str:
    """Hasil potong yang label barunya belum dicek. Dipakai cek siap, cek muat, dan surat jalan, supaya sebabnya sama di ketiganya."""
    return (f"Hasil potong {', '.join(sorted(k['roll_no'] or k['id'] for k in kids))} belum berlabel atau belum dicek labelnya. "
            "Cetak label barunya dan selesaikan pemeriksaannya sebelum dimuat.")


SEKALI_ANGKAT = 200      # roll per tulisan


async def _berangkatkan(order_id: str, plan: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Roll di `plan` (masing-masing membawa `_sj`, id surat jalannya) → `in_transit_sales`, semua atau tidak satu pun. → roll itu dengan harga
    saat berangkat. Panjang dan harganya ikut menjadi syarat tulisan (PP-03, GUDANG-1): opname yang disetujui sesudah rollnya dibaca
    menghentikan kirim ini, bukan menyimpang diam-diam. Hanya harga pokoknya yang baru diisi Keuangan → diulang dengan harga terbaru."""
    for _ in range(harga_roll.COBA):
        kalah = await _coba_berangkat(order_id, plan)
        if not kalah:
            return plan
        baru = {r["id"]: x for r in kalah if (x := await harga_roll.terbaru(r))}
        kini = {r["id"]: r async for r in db.inventory_rolls.find({"id": {"$in": list(baru)}}, {"_id": 0, "id": 1, "length_remaining": 1, "status": 1, "tahanan_rev": 1})}
        if any(r["id"] not in baru or {k: kini.get(r["id"], {}).get(k) for k in ("length_remaining", "status", "tahanan_rev")} != {k: r.get(k) for k in ("length_remaining", "status", "tahanan_rev")}
               for r in kalah):
            break
        plan = [baru.get(r["id"], r) for r in plan]
    raise HTTPException(status_code=409, detail=(
        f"Roll {', '.join(r.get('roll_no') or r['id'] for r in kalah[:4])} baru saja berubah panjang atau statusnya, jadi belum ada yang dikirim. "
        "Periksa lagi daftar rollnya, lalu kirim."))


async def _coba_berangkat(order_id: str, plan: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Satu percobaan `_berangkatkan` → roll yang sudah berubah sejak dibaca ([] = semuanya berangkat). Ada yang berubah → yang sempat berangkat
    di percobaan ini dikembalikan. Yang sudah berangkat dilewati. Roll dikelompokkan menurut keadaan yang dibaca, jadi pesanan 1.000 roll tidak
    ditulis satu per satu."""
    ref = {"type": "sales_order", "id": order_id}
    grup: Dict[tuple, List[Dict[str, Any]]] = {}
    for r in plan:
        if r["status"] != "in_transit_sales":
            grup.setdefault((r["status"], r.get("tahanan_rev"), r["_sj"]), []).append(r)
    pindah: List[tuple] = []
    kini = now_iso()
    for (status, rev, sj), rolls in ((k, isi[i:i + SEKALI_ANGKAT]) for k, isi in grup.items() for i in range(0, len(isi), SEKALI_ANGKAT)):
        # tolakan yang masuk sesudah dibaca (`tahanan_rev` berubah) ikut menghentikannya
        ids = [r["id"] for r in rolls]
        n = await _rs.transition(ids, "in_transit_sales", from_=status, reason="dikirim (Surat Jalan)", action="ship", ref=ref,
                                 extra_filter={"reserved_ref.id": order_id, "tahanan_rev": rev, **harga_roll.masih_seperti(rolls)},
                                 extra_set={"shipped_at": kini, **({"ship_ref": sj} if sj else {})}, rebuild=False)
        pindah.append((status, sj, ids))
        if n == len(ids):
            continue
        tetap = {r["id"]: r async for r in db.inventory_rolls.find({"id": {"$in": ids}}, {"_id": 0, "id": 1, "roll_no": 1, "status": 1, "shipped_at": 1})}
        kalah = [r for r in rolls if (t := tetap.get(r["id"]) or {}).get("status") != "in_transit_sales" or t.get("shipped_at") != kini]
        for s, j, isi in pindah:
            await _rs.transition(isi, s, from_="in_transit_sales", action="ship_rollback", ref=ref,
                                 reason="kirim dibatalkan — roll lain berubah bersamaan",
                                 extra_filter={"reserved_ref.id": order_id, "shipped_at": kini, **({"ship_ref": j} if j else {})},
                                 unset=["shipped_at", "ship_ref"], rebuild=False)
        return kalah or rolls
    return []


async def angkat_roll(per_pesanan: Dict[str, List[Dict[str, Any]]], sebelum: Optional[Callable[[], Awaitable[None]]] = None) -> None:
    """PP-03 (PG-981), ALUR-KIRIM — seluruh isi satu truk keluar gudang bersama-sama, sebelum surat jalan pertamanya ditulis. `per_pesanan` =
    `{pesanan: [{product_id, warehouse_id, qty, roll_ids, shipment_id}]}`. Semua barang semua pesanan diperiksa dulu; satu yang belum boleh jalan →
    tidak ada satu roll pun yang bergerak. Aman diulang: roll yang sudah berangkat dengan surat jalannya dilewati, dan `ship_order_rolls`
    menuntaskan mutasi serta saldonya. `sebelum` = dijalankan sesudah semuanya lolos, tepat sebelum roll pertama bergerak."""
    rencana: List[Tuple[str, List[Dict[str, Any]]]] = []
    for order_id, baris in per_pesanan.items():
        plan: List[Dict[str, Any]] = []
        for b in baris:
            plan += [{**r, "_sj": b["shipment_id"]} for r in await _rencana_kirim(
                order_id, b["product_id"], b["warehouse_id"], round(float(b["qty"]), 2), b["roll_ids"], b["shipment_id"])]
        rencana.append((order_id, plan))
    if sebelum:
        await sebelum()
    for order_id, plan in rencana:
        await _berangkatkan(order_id, plan)


def status_sebelum_kirim(roll: Dict[str, Any]) -> str:
    """Status roll tepat sebelum berangkat, dari jejak statusnya sendiri."""
    for e in reversed(roll.get("status_history") or []):
        if e.get("status") == "in_transit_sales":
            return e["from"] if e.get("from") in SHIPPABLE_STATUSES else "committed"
    return "committed"


async def turunkan_roll(order_id: str, shipment_ids: List[str], sebab: str) -> List[Dict[str, Any]]:
    """PP-03 — kebalikan `angkat_roll`, untuk surat jalan yang tidak jadi ditulis: rollnya kembali ke gudang, tetap untuk pesanannya,
    dengan status sebelum berangkat; mutasi keluar yang sempat tertulis dibalik. Aman diulang. → roll yang dikembalikan."""
    ref = {"type": "sales_order", "id": order_id}
    turun: List[Dict[str, Any]] = []
    async for r in db.inventory_rolls.find({"reserved_ref.id": order_id, "status": "in_transit_sales", "ship_ref": {"$in": [i for i in shipment_ids if i]}}, {"_id": 0}):
        mov = await db.inventory_movements.find_one({"id": f"mov_{r['ship_ref']}_{r['id']}"}, {"_id": 0})
        if mov:
            await db.inventory_movements.update_one({"id": f"{mov['id']}_batal"}, {"$setOnInsert": {
                **mov, "id": f"{mov['id']}_batal", "movement_type": "outbound_ship_cancelled", "quantity": -mov["quantity"], "reverses_movement_id": mov["id"],
                "reason": sebab, "timestamp": now_iso()}}, upsert=True)
            await db.inventory_movements.update_one({"id": mov["id"]}, {"$set": {"dibatalkan": True}})
        if await _rs.transition(r["id"], status_sebelum_kirim(r), from_="in_transit_sales", action="ship_rollback", ref=ref, reason=sebab,
                                extra_filter={"reserved_ref.id": order_id, "ship_ref": r["ship_ref"]}, unset=["shipped_at", "ship_ref"], rebuild=False):
            turun.append(r)
    for p, w, o in {(r["product_id"], r["warehouse_id"], r["owner_entity_id"]) for r in turun}:
        await rebuild_balance(p, w, o)
    return turun


async def ship_order_rolls(order_id: str, product_id: str, warehouse_id: str, qty: float,
                           roll_ids: Optional[List[str]] = None, shipment_id: str = "") -> Dict[str, Any]:
    """Kirim (dispatch) `qty` dari roll milik order utk segmen product×warehouse:
    committed/picked/packed/reserved → in_transit_sales (FEFO, split bila parsial).
    SSOT-safe (KN_15 §10): TIDAK pernah $inc balance — on_hand turun otomatis karena
    in_transit_sales adalah bucket TRANSIT (bukan fisik). rebuild_balance dipanggil.
    Return: {shipped: float, rolls: [{roll_id, lot, length, unit}]}.

    G7-T (UANG-06) — `shipment_id`: roll yang berangkat membawa id surat jalannya dan mutasinya ber-id tetap, jadi kirim
    yang mati di tengah bisa diulang: roll yang sudah berangkat dihitung, bukan dikirim dua kali."""
    qty = round(float(qty), 2)
    if qty <= 0:
        return {"shipped": 0.0, "rolls": []}
    plan = await _berangkatkan(order_id, [{**r, "_sj": shipment_id} for r in await _rencana_kirim(order_id, product_id, warehouse_id, qty, roll_ids, shipment_id)])
    remaining = qty
    shipped_rolls: List[Dict[str, Any]] = []
    segments = set()
    for roll in plan:
        rlen = float(roll["length_remaining"])
        take = rlen
        ship_id, ship_len = roll["id"], rlen
        # FN-11 — biaya roll DIBEKUKAN saat dispatch (HPP shipment = Σ panjang × biaya roll keluar).
        uc = harga_roll.satuan(roll)
        shipped_rolls.append({"roll_id": ship_id, "lot": roll.get("lot", ""),
                              "length": round(ship_len, 2), "unit": roll.get("unit", "meter"),
                              "unit_cost": round(uc, 4), "extended_cost": round(uc * ship_len, 2)})
        mov_id = f"mov_{shipment_id}_{ship_id}" if shipment_id else new_id("mov")
        await db.inventory_movements.update_one({"id": mov_id}, {"$setOnInsert": {
            "id": mov_id, "product_id": product_id, "warehouse_id": warehouse_id,
            "owner_entity_id": roll.get("owner_entity_id"), "movement_type": "outbound_ship",
            "quantity": -round(ship_len, 2), "unit": roll.get("unit", "meter"),
            "lot": roll.get("lot", ""), "roll_id": ship_id,
 # FASE U — satu baris mutasi menunjuk SATU roll fisik.
 "qty_rolls": (1 if ship_id else None), "source_document": order_id,
            "timestamp": now_iso()}}, upsert=True)
        segments.add((product_id, warehouse_id, roll["owner_entity_id"]))
        remaining -= take
    for p, w, o in segments:
        await rebuild_balance(p, w, o)
    # PP-03 — jumlah surat jalan satu truk = panjang rollnya, bukan jumlah yang diminta sebelum rollnya berangkat
    return {"shipped": round(sum(r["length"] for r in shipped_rolls), 2) if shipment_id and roll_ids else round(qty - max(remaining, 0), 2), "rolls": shipped_rolls}


async def deliver_shipment_rolls(order_id: str, shipment_ids: List[str]) -> int:
    """FIX-3b (FLW-OUT-2, K-B2b-02) — POD PER SURAT JALAN: roll yang tercantum di SJ ber-POD (`shipments.rolls[]`)
    `in_transit_sales → delivered` walau pesanan belum selesai (kirim sebagian + backorder). Idempoten (CAS status)."""
    if not shipment_ids:
        return 0
    ids: List[str] = []
    async for s in db.shipments.find({"id": {"$in": list(shipment_ids)}, "order_id": order_id},
                                     {"_id": 0, "rolls.roll_id": 1}):
        ids += [r.get("roll_id") for r in s.get("rolls") or [] if r.get("roll_id")]
    if not ids:
        return 0
    rolls = await db.inventory_rolls.find(
        {"id": {"$in": ids}, "reserved_ref.id": order_id, "status": "in_transit_sales"}, {"_id": 0}).to_list(len(ids))
    segments = set()
    n = 0
    for r in rolls:
        if await _rs.transition(r["id"], "delivered", from_="in_transit_sales", reason="POD Surat Jalan",
                                action="deliver", ref={"type": "sales_order", "id": order_id},
                                extra_set={"delivered_at": now_iso(), "delivered_via": "pod_per_sj"}, rebuild=False):
            n += 1
            segments.add((r["product_id"], r["warehouse_id"], r["owner_entity_id"]))
    for p, w, o in segments:
        await rebuild_balance(p, w, o)
    return n


async def deliver_order_rolls(order_id: str) -> int:
    """Tandai terkirim/diterima (done): roll in_transit_sales order → 'delivered' (terminal,
    keluar dari owned_qty). rebuild_balance segmen terdampak."""
    rolls = await db.inventory_rolls.find(
        {"reserved_ref.id": order_id, "status": "in_transit_sales"}, {"_id": 0},
    ).to_list(10000)
    segments = set()
    n = 0
    for r in rolls:
        # FIX-10 — CAS status (dulu `{id}` saja sesudah dibaca): roll yang berubah bersamaan tidak ditimpa.
        n += await _rs.transition(r["id"], "delivered", from_="in_transit_sales", reason="pesanan diterima pelanggan",
                                  action="deliver", ref={"type": "sales_order", "id": order_id},
                                  extra_set={"delivered_at": now_iso()}, rebuild=False)
        segments.add((r["product_id"], r["warehouse_id"], r["owner_entity_id"]))
    for p, w, o in segments:
        await rebuild_balance(p, w, o)
    return n


# ── Inter-company ownership transfer (Sub-fase 1.5, KN_15 §7 + D3) ────────────

def _split_roll_for_ref(roll: Dict[str, Any], take: float, ref: Dict[str, Any],
                        qty_places: int = 2) -> Dict[str, Any]:
    """Bangun child-roll reserved sebesar `take` dengan reserved_ref generik (mis. transfer).
    (Caller wajib meng-update parent length & insert child — lihat reserve_rolls_for_transfer.)
    ADAPTASI P1b — `qty_places` (bawaan 2 = perilaku lama) mengikuti `reserve_specific_rolls(qty_places=…)`."""
    child = dict(roll)
    child.pop("_id", None)
    child.update({
        "id": new_id("roll"),
        "length_initial": round(take, qty_places),
        "length_remaining": round(take, qty_places),
        "status": "reserved",
        "reserved_ref": ref,
        "is_remnant": False,
        "created_at": now_iso(), "updated_at": now_iso(),
    })
    return child


async def _ambil_untuk_transfer(roll: Dict[str, Any], butuh: float, ref: Dict[str, Any],
                                why: str) -> Optional[Dict[str, Any]]:
    """Pegang satu roll untuk transfer: utuh, atau dibelah sebesar `butuh` / panjang yang boleh dipakai (G5-B: sisanya sudah
    dijanjikan ke pesanan). None = rollnya keburu berubah."""
    ada, sisih = float(roll["length_remaining"]), (roll.get("earmarked_for") or {}).get("id")   # sisihan yang boleh ikut sudah disaring pemanggilnya
    asli = {k: v for k, v in roll.items() if k not in ("physical_length", "sisakan", "asal_dijanjikan")}
    asli["length_remaining"] = float(roll.get("physical_length", ada))
    if ada <= butuh + 0.01 and not roll.get("physical_length"):
        return await _rs.transition(
            roll["id"], "reserved", from_="available", reason=why, action="reserve",
            ref=ref, extra_filter={"length_reserved": NO_LENGTH_RESERVED, "active_movement": None},
            extra_set={"reserved_ref": ref}, rebuild=False, return_doc=True, sisihan=[sisih])
    take = round(min(ada, butuh), 2)
    child = _split_roll_for_ref(asli, take, ref)

    async def tulis(r: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        child.update(harga_roll.foto(r))
        return await db.inventory_rolls.find_one_and_update(
            {"id": r["id"], "status": "available", **_rs.boleh_diambil(sisih), "length_reserved": NO_LENGTH_RESERVED, "active_movement": None,
             "length_remaining": r["length_remaining"], **harga_roll.syarat(r)},
            {"$set": {"length_remaining": round(r["length_remaining"] - take, 2),
                      "length_initial": round(float(r["length_initial"]) - take, 2), "updated_at": now_iso()},
             "$push": {"belah_tertunda": tanda_belah(child, r, str(ref.get("id") or ""))}},   # G7-T
            projection={"_id": 0, "id": 1})
    induk, asli = await harga_roll.dengan_harga_terbaru(asli, tulis)
    return await insert_child_roll(child, asli) if induk else None


def roll_utuh_terdekat(rolls: List[Dict[str, Any]], jumlah: float) -> List[Dict[str, Any]]:
    """PP-03 (PG-1167) — roll utuh, urut yang diberikan, yang jumlahnya paling dekat dengan `jumlah`. Roll tidak pernah dibelah di catatan
    supaya angkanya pas: gulungan yang sama tidak boleh punya dua pemilik. [] = satu roll pun lebih panjang dari jumlahnya."""
    pilih: List[Dict[str, Any]] = []
    sisa = float(jumlah)
    lewat: List[Dict[str, Any]] = []
    for r in rolls:
        n = float(r["length_remaining"])
        if n <= sisa + 0.01:
            pilih.append(r)
            sisa = round(sisa - n, 4)
        else:
            lewat.append(r)
        if sisa <= 0.01:
            return pilih
    tambah = min(lewat, key=lambda r: float(r["length_remaining"]), default=None)
    if tambah and pilih and float(tambah["length_remaining"]) - sisa <= sisa:      # lebih sedikit lebih dekat daripada kurang
        pilih.append(tambah)
    return pilih


async def reserve_rolls_for_transfer(
    product_id: str, source_entity_id: str, quantity: float, transfer_id: str,
    roll_ids: Optional[List[str]] = None, prefer_origin_type: str = "",
    usable_for_entity: str = "", whole_rolls: bool = False, utuh: bool = False, untuk_pesanan: str = "",
) -> List[Dict[str, Any]]:
    """Reservasi roll milik entitas SUMBER (B) untuk inter-company transfer (FEFO, split).
    Set status=reserved, reserved_ref={type:'transfer', id:transfer_id} agar B tak dobel-jual.
    Mengembalikan daftar roll yang direservasi. Raise 409 bila stok B tak cukup.

    FASE E-9 (E9.4) — dua parameter baru menutup cacat "roll bagus terkirim balik":
      * `roll_ids` — kirim **roll yang ITU saja** (dipakai Retur Antar-PT: barang yang
        diretur pelanggan, bukan sembarang roll produk yang sama).
      * `prefer_origin_type` — utamakan roll ber-asal tertentu (mis. `"return"`, lot
        `RTN-*`) sebelum jatuh ke FEFO biasa.
    Tanpa keduanya, pemilihan FEFO per produk **mengirim roll bagus ke PT lain dan
    meninggalkan roll cacat di gudang sendiri** — nilainya beda, gradenya beda, dan
    pelanggan berikutnya yang menanggung akibatnya.

    `utuh` (PP-03) — sistem yang memilih, tetapi hanya roll utuh (`roll_utuh_terdekat`); jumlah dokumennya mengikuti panjang rollnya,
    sama dengan bila rollnya dipilih orang.
    `untuk_pesanan` (LN-012) — id pesanan toko yang meminta: roll yang dipilih SISTEM disaring sama dengan pencadangan otomatisnya (mutu terendah toko,
    BS, penyisihan). Tanpa ini roll di bawah batas ikut pindah lalu tidak pernah masuk ke pesanannya.
    """
    ref = {"type": "transfer", "id": transfer_id}
    q: Dict[str, Any] = {
        "product_id": product_id, "owner_entity_id": source_entity_id,
        "status": "available", **_rs.BEBAS, "length_reserved": NO_LENGTH_RESERVED, "active_movement": None, "length_remaining": {"$gt": 0}}
    wanted = [rid for rid in (roll_ids or []) if rid]
    if wanted:
        q["id"] = {"$in": wanted}
    if usable_for_entity:
        # UAT 24 Okt (P10.6) — jual-beli antar-PT = GANTI PEMILIK DI TEMPAT: hanya roll yang berada di gudang yang
        # boleh dipakai PT pembeli. Roll di gudang khusus penjual dulu lolos lalu buntu 409 saat ACC gudang.
        from services import warehouse_scope_service as _whs
        ok_wh = [w["id"] async for w in db.warehouses.find(_whs.usable_query(usable_for_entity), {"_id": 0, "id": 1})]
        q["warehouse_id"] = {"$in": ok_wh}
    from services import hak_roll   # G5-B — bagian yang sudah dijanjikan ke pesanan PT pengirim tidak ikut dikirim
    mentah, rendah, kosong = await db.inventory_rolls.find(q, {"_id": 0}).to_list(10000), 0.0, 0.0
    if untuk_pesanan and not wanted:
        from services import alokasi_pesanan
        mentah, rendah, kosong = await alokasi_pesanan.layak_pt_lain(untuk_pesanan, product_id, source_entity_id, mentah)
    rolls = (await hak_roll.hitung([product_id], source_entity_id)).terapkan(mentah)
    if wanted:
        # Urutan mengikuti daftar yang diminta (keputusan manusia, bukan FEFO).
        rank = {rid: i for i, rid in enumerate(wanted)}
        rolls.sort(key=lambda r: rank.get(r["id"], 10**6))
        missing = [rid for rid in wanted if rid not in {r["id"] for r in rolls}]
        await hak_roll.tolak(dict.fromkeys(wanted if whole_rolls else missing, 0.0))   # sebabnya disebut: dijanjikan ke pesanan
        if missing:
            raise HTTPException(
                status_code=409,
                detail=(f"{len(missing)} roll yang dipilih tidak bisa dipakai: pastikan roll "
                        f"masih 'tersedia', milik badan usaha pengirim"
                        + (", dan berada di gudang yang boleh dipakai pembeli (gudang bersama) — roll di gudang "
                           "khusus penjual dipindah dulu lewat Transfer Gudang" if usable_for_entity else "")
                        + f" (id: {', '.join(missing[:3])})."))
        if whole_rolls:
            # P10-K2 — roll pilihan dikirim UTUH (tidak dipotong): kuantitas = total panjang roll pilihan.
            # PK-30 (IC-02, K-07) — juga bila LEBIH PENDEK dari pesanan (dulu 409 "tidak cukup"): dokumen antar-PT
            # menyesuaikan panjang aktual saat tugas gudang disetujui, atau ditolak pada mode `tolak`.
            quantity = sum(float(r["length_remaining"]) for r in rolls)
    elif prefer_origin_type:
        rolls.sort(key=lambda r: (0 if r.get("origin_type") == prefer_origin_type else 1,
                                  r.get("created_at", ""),
                                  -float(r.get("length_remaining", 0) or 0)))
    else:
        # FEFO: lot tertua (created_at) dulu, roll besar dulu
        rolls.sort(key=lambda r: (r.get("created_at", ""), -float(r.get("length_remaining", 0))))
    if utuh and not wanted:
        rolls = [r for r in rolls if not r.get("physical_length")]      # sebagian sudah dijanjikan ke pesanan: tidak bisa pindah utuh

    total = sum(float(r["length_remaining"]) for r in rolls)
    if utuh and not wanted and total + 0.01 >= quantity:
        rolls = roll_utuh_terdekat(rolls, quantity)
        if not rolls:
            raise HTTPException(status_code=409, detail=(
                f"Tidak ada roll utuh sepanjang {quantity:g} atau kurang. Roll tidak dibelah di catatan: pilih rollnya di transaksi ini (dikirim utuh), "
                "atau potong dulu rollnya di gudang."))
        quantity = total = sum(float(r["length_remaining"]) for r in rolls)
    if total + 0.01 < quantity:
        raise HTTPException(
            status_code=409,
            detail=(f"Roll yang dipilih tidak cukup untuk transfer (tersedia {round(total,2)} "
                    f"dari {quantity})." if wanted else
                    f"Stok entitas sumber {'di gudang yang boleh dipakai pembeli ' if usable_for_entity else ''}"
                    f"tidak cukup untuk transfer (tersedia {round(total,2)} dari {quantity})."
                    + (f" {rendah:g} lagi ada, tetapi di bawah batas mutu toko pesanan ini." if rendah > 0.01 else "")
                    + (f" {kosong:g} lagi grade-nya belum diisi." if kosong > 0.01 else "")
                    + (" Stok di gudang khusus penjual dipindah dulu ke gudang bersama lewat Transfer Gudang."
                       if usable_for_entity else "")),
        )

    remaining = quantity
    reserved: List[Dict[str, Any]] = []
    for roll in rolls:
        if remaining <= 0.01:
            break
        updated = await _ambil_untuk_transfer(roll, remaining, ref, "dipesan transfer antar-PT")
        if not updated:
            continue  # keburu diambil transaksi lain
        reserved.append(updated)
        remaining = round(remaining - float(updated["length_remaining"]), 4)

    if remaining > 0.01:
        # race condition → rollback reservasi parsial
        await release_transfer_rolls(transfer_id)
        raise HTTPException(status_code=409, detail="Stok sumber berubah saat reservasi transfer. Coba lagi.")
    if any(r.get("asal_dijanjikan") for r in rolls):
        try:
            await _pastikan_bebas(reserved)
        except HTTPException:
            await release_transfer_rolls(transfer_id)
            raise

    segments = {(r["product_id"], r["warehouse_id"], r["owner_entity_id"]) for r in reserved}
    for p, w, o in segments:
        await rebuild_balance(p, w, o)
    return reserved


async def execute_ownership_transfer(transfer: Dict[str, Any]) -> Dict[str, Any]:
    """Pindahkan kepemilikan roll yang direservasi transfer dari source→dest (S3: SAAT APPROVE).
    owner_entity_id B→E, acquired.via='transfer', status kembali 'available' (kini milik E).
    Catat movement ownership_transfer_out (B) + ownership_transfer_in (E). Rebuild balance kedua segmen.

    FASE G-6 — **lot ikut berpindah rumah**: sebuah lot milik satu PT tidak boleh
    berisi roll milik PT lain (INV-LOT-05 "lot tidak lintas pemilik"). Karena itu
    roll yang berpindah dimasukkan ke lot milik PT tujuan (dibuat sekali per
    transfer × produk) dengan **genealogi** menunjuk lot asal — jadi silsilah
    "kain ini asalnya dari lot mana di PT mana" tetap utuh.
    """
    transfer_id = transfer["id"]
    src = transfer["source_entity_id"]
    dst = transfer["dest_entity_id"]
    held = await db.inventory_rolls.find(
        {"reserved_ref.id": transfer_id, "reserved_ref.type": "transfer", "status": "reserved"},
        {"_id": 0},
    ).to_list(10000)
    # G3 D4-INTERCO-02 — SNAPSHOT biaya roll yang benar-benar berpindah SEBELUM kepemilikan pindah:
    # JE at-cost memakai biaya aktual roll (bukan WAC live sumber yang sudah tidak memuat roll ini).
    _cost: Dict[str, List[float]] = {}
    for r in held:
        q = float(r.get("length_remaining", 0) or 0)
        c = _cost.setdefault(r["product_id"], [0.0, 0.0])
        c[0] += q
        c[1] += q * float(r.get("unit_cost") or r.get("base_unit_cost") or 0)
    # G7-T (KB-05) — roll yang sudah berpindah sebelum prosesnya mati: jejak & saldonya dituntaskan, bukan dipindah lagi.
    sudah = await db.inventory_rolls.find({"acquired.via": "transfer", "acquired.ref_id": transfer_id,
                                           "owner_entity_id": dst, "id": {"$nin": [r["id"] for r in held]}}, {"_id": 0}).to_list(10000)
    for it in transfer.get("items") or []:
        c = _cost.get(it.get("product_id"))
        if c and c[0] > 0 and c[1] > 0 and "unit_cost_snapshot" not in it:
            it["unit_cost_snapshot"] = round(c[1] / c[0], 4)
    if _cost:
        await db.warehouse_transfers.update_one({"id": transfer_id}, {"$set": {"items": transfer.get("items") or []}})
    segments = set()
    moved = 0.0
    touched_lots: set = {r["lot_id"] for r in sudah if r.get("lot_id")}
    if touched_lots:
        async for lot in db.inventory_lots.find({"id": {"$in": sorted(touched_lots)}}, {"_id": 0, "parent_lot_ids": 1}):
            touched_lots.update(lot.get("parent_lot_ids") or [])
    pindah = {r["id"] for r in sudah}
    for r in sudah + held:
        qty = float(r.get("length_remaining", 0) or 0)
        new_lot_id, new_lot_number = await _rehome_lot_to_owner(r, dst, transfer)
        lot_asal = {"lot": r.get("lot") or "", "lot_id": r.get("lot_id") or ""}
        set_fields: Dict[str, Any] = {
            "owner_entity_id": dst, "status": "available", "reserved_ref": None,
            "acquired": {"via": "transfer", "ref_id": transfer_id, "date": now_iso(), "lot_asal": lot_asal},
            "updated_at": now_iso(),
        }
        # FASE E-9 (E9.5) — `acquired` ditimpa setiap kali kepemilikan berpindah, dan
        # dulu itu MENGHAPUS jejak "barang ini dulu masuk lewat GRN/PO mana". Akibatnya
        # badan usaha penerima tidak bisa lagi meretur barangnya ke supplier aslinya.
        # Sekarang jejak lama disimpan sebagai riwayat (append-only) — field asal
        # (`supplier_id`/`po_id`/…) sendiri tidak pernah disentuh di sini.
        prev_acq = r.get("acquired") or {}
        if prev_acq:
            hist = list(r.get("acquired_history") or [])
            # Nama SINGKAT pemilik sebelumnya — bukan id teknisnya. Menyimpan
            # `ent_*` di sini membocorkan identitas badan usaha lawan ke setiap
            # layar yang menampilkan roll (E5.3); id presisinya sudah tercatat di
            # `inventory_movements` yang ter-scope.
            _prev_owner_name = await _mlabel.short_name_of(r.get("owner_entity_id", ""))
            hist.append({**{k: v for k, v in prev_acq.items() if k not in ("owner_entity_id", "lot_asal")},
                         "owner_entity_name": _prev_owner_name,
                         "replaced_at": now_iso(),
                         "replaced_by_transfer": transfer.get("code", transfer_id)})
            set_fields["acquired_history"] = hist[-20:]
        if new_lot_id:
            if r.get("lot_id"):
                touched_lots.add(r["lot_id"])
            touched_lots.add(new_lot_id)
            set_fields["lot_id"] = new_lot_id
            if new_lot_number:
                set_fields["lot"] = new_lot_number
        set_fields.pop("status", None)
        set_fields.pop("updated_at", None)
        # FIX-10 — CAS status & reservasi transfer (dulu `{id}` saja sesudah dibaca).
        if r["id"] not in pindah and not await _rs.transition(
                                    r["id"], "available", from_="reserved", reason="kepemilikan pindah (transfer antar-PT)",
                                    action="ownership_transfer", ref={"type": "transfer", "id": transfer_id,
                                                                      "no": transfer.get("code", "")},
                                    extra_filter={"reserved_ref.id": transfer_id}, extra_set=set_fields,
                                    rebuild=False):
            continue
        # KN-B19 — kepemilikan tag RFID mengikuti roll (SCOPE_FIELD rfid_tags = owner_entity_id).
        await db.rfid_tags.update_many({"roll_id": r["id"], "status": "active"},
                                       {"$set": {"owner_entity_id": dst, "updated_at": now_iso()}})
        moved += qty
        base_mov = {
            "product_id": r["product_id"], "warehouse_id": r["warehouse_id"],
            "unit": r.get("unit", "meter"), "roll_id": r["id"],
            "from_owner_entity_id": src, "to_owner_entity_id": dst,
            "source_document": transfer.get("code", transfer_id), "timestamp": now_iso(),
        }
        # G7-T — id tetap (dilanjutkan sesudah mati = tidak dobel). G1-I (X1-11) — keluar dari lot asal, masuk ke lot PT
        # penerima (dulu kode lot penjual: laporan per lot selisih di dua PT). Roll yang sudah berpindah: lot asalnya dari jejak.
        lot_keluar = (prev_acq.get("lot_asal") if r["id"] in pindah else None) or lot_asal
        lot_masuk = {k: set_fields.get(k, v) for k, v in lot_asal.items()}
        for arah, pemilik, jumlah, lot in (("out", src, -round(qty, 2), lot_keluar), ("in", dst, round(qty, 2), lot_masuk)):
            mid = f"mov_{transfer_id}_{r['id']}_{arah}"
            await db.inventory_movements.update_one({"id": mid}, {"$setOnInsert": {
                **base_mov, **lot, "id": mid, "owner_entity_id": pemilik,
                "movement_type": f"ownership_transfer_{arah}", "quantity": jumlah}}, upsert=True)
        segments.add((r["product_id"], r["warehouse_id"], src))
        segments.add((r["product_id"], r["warehouse_id"], dst))
    for p, w, o in segments:
        await rebuild_balance(p, w, o)
    if touched_lots:
        try:
            from services import lot_service
            await lot_service.recompute_many(sorted(touched_lots))
        except Exception as exc:  # noqa: BLE001 — proyeksi lot, bukan syarat perpindahan
            print(f"[transfer] recompute lot gagal: {exc}")
    return {"moved_qty": round(moved, 2), "rolls": len(held) + len(sudah)}


async def _rehome_lot_to_owner(roll: Dict[str, Any], dst_entity: str,
                               transfer: Dict[str, Any]) -> Tuple[str, str]:
    """Siapkan lot milik PT tujuan untuk sebuah roll yang berpindah kepemilikan.

    Idempoten per (transfer × produk × dye lot) lewat `resolve_or_create`, dan lot
    baru menaut lot asal sebagai INDUK sehingga penelusuran silsilah tidak putus.
    Bila roll memang tanpa lot, tidak ada yang perlu dilakukan.
    """
    if not roll.get("lot_id"):
        return "", ""
    try:
        from services import lot_service
        old = await db.inventory_lots.find_one({"id": roll["lot_id"]}, {"_id": 0})
        if not old:
            return "", ""
        if old.get("owner_entity_id") == dst_entity:
            return old["id"], old.get("lot_number", "")
        new_lot = await lot_service.resolve_or_create(
            product_id=roll["product_id"], owner_entity_id=dst_entity,
            warehouse_id=roll.get("warehouse_id", ""),
            source="transfer",
            source_ref={"type": "transfer", "id": transfer["id"],
                        "number": transfer.get("code", "")},
            supplier_lot=old.get("supplier_lot", ""),
            dye_lot=old.get("dye_lot", ""),
            supplier_id=old.get("supplier_id", ""),
            supplier_name=old.get("supplier_name", ""),
            status=old.get("lot_status", "released"),
            actor="Transfer Antar-PT",
            parent_lot_ids=[old["id"]])
        return new_lot["id"], new_lot.get("lot_number", "")
    except Exception as exc:  # noqa: BLE001
        print(f"[transfer] gagal menyiapkan lot PT tujuan: {exc}")
        return "", ""


async def _sudah_pindah(transfer_id: str, action: str) -> List[Dict[str, Any]]:
    """G7-T2 — roll yang sudah dipindahkan transfer ini lewat `action` sebelum servernya mati (dari jejak status rollnya)."""
    return await db.inventory_rolls.find({"status_history": {"$elemMatch": {"action": action, "ref_id": transfer_id}}}, {"_id": 0}).to_list(10000)


async def release_transfer_rolls(transfer_id: str, lanjut: bool = False) -> float:
    """Lepas roll yang direservasi untuk transfer (reject/cancel) → kembali available milik sumber. `lanjut` = diteruskan
    sesudah server mati: saldo roll yang sudah lepas ikut dihitung ulang."""
    held = await db.inventory_rolls.find(
        {"reserved_ref.id": transfer_id, "reserved_ref.type": "transfer", "status": "reserved"},
        {"_id": 0},
    ).to_list(10000)
    segments = {(r["product_id"], r["warehouse_id"], r["owner_entity_id"])
                for r in (await _sudah_pindah(transfer_id, "release") if lanjut else [])}
    total = 0.0
    for r in held:
        if not await _rs.transition(r["id"], "available", from_="reserved", reason="transfer antar-PT ditolak/batal",
                                    action="release", ref={"type": "transfer", "id": transfer_id},
                                    extra_filter={"reserved_ref.id": transfer_id}, extra_set={"reserved_ref": None},
                                    rebuild=False):
            continue
        total += float(r.get("length_remaining", 0) or 0)
        segments.add((r["product_id"], r["warehouse_id"], r["owner_entity_id"]))
    for p, w, o in segments:
        await rebuild_balance(p, w, o)
    return round(total, 2)


# ─── INTRA-ENTITY WAREHOUSE TRANSFER (roll-based, KN_15 §9 / KN_16 §7) ────────
# Owner TETAP (physical move antar-gudang milik entitas yang sama).
# Lifecycle roll: available → reserved (create) → in_transit_transfer (dispatch)
#                 → available@dest (complete). Batal → available@source.
INTRA_TRANSFER_HELD = ["reserved", "in_transit_transfer"]


async def resolve_stock_owner(product_id: str, warehouse_id: str, prefer_owner: str = "",
                              allowed_owners: Optional[List[str]] = None) -> str:
    """Tentukan owner stok di sebuah gudang (owner dgn available terbanyak).
    W2-006 — bila `allowed_owners` diberikan, ini kontrak OTORISASI: owner hasil wajib di dalamnya,
    dan `prefer_owner` dipertahankan walau tanpa stok (tidak pernah fallback ke owner lain)."""
    if allowed_owners is not None:
        if prefer_owner:
            if prefer_owner not in allowed_owners:
                raise HTTPException(status_code=403, detail="Anda tidak berwenang atas stok badan usaha ini.")
            return prefer_owner
    rolls = await db.inventory_rolls.find(
        {"product_id": product_id, "warehouse_id": warehouse_id, "status": "available", **_rs.BEBAS,
         "length_reserved": NO_LENGTH_RESERVED, "active_movement": None, "length_remaining": {"$gt": 0}},
        {"_id": 0, "owner_entity_id": 1, "length_remaining": 1},
    ).to_list(10000)
    agg: Dict[str, float] = {}
    for r in rolls:
        o = r.get("owner_entity_id") or DEFAULT_ENTITY_ID
        if allowed_owners is not None and o not in allowed_owners:
            continue
        agg[o] = agg.get(o, 0.0) + float(r.get("length_remaining", 0) or 0)
    if allowed_owners is not None and not agg:
        raise HTTPException(status_code=400, detail="Pilih badan usaha pemilik stok (tidak ada stok tersedia milik badan usaha Anda di gudang ini).")
    if prefer_owner and agg.get(prefer_owner, 0) > 0:
        return prefer_owner
    if agg:
        return max(agg, key=agg.get)
    return prefer_owner or DEFAULT_ENTITY_ID


async def reserve_rolls_for_wh_transfer(
    product_id: str, source_warehouse_id: str, owner_entity_id: str,
    quantity: float, transfer_id: str, roll_ids: Optional[List[str]] = None, punya: Optional[List[Dict[str, Any]]] = None,
) -> List[Dict[str, Any]]:
    """Reservasi roll milik `owner` di gudang SUMBER untuk transfer antar-gudang (FEFO, split).
    available→reserved, reserved_ref={type:'wh_transfer', id}. Raise 409 bila stok kurang. `punya` (PINDAH-1) = yang sudah ditahannya sebelum
    server mati: dipakai dulu, hanya kurangnya yang ditahan lagi.
    PP-06 — roll yang disisihkan boleh ikut pindah (pemilik dan sisihannya tetap sama, hanya gudangnya yang berganti); tanpa memilih roll, yang
    tidak disisihkan diambil dulu."""
    from services import hak_roll   # G5-B — bagian yang sudah dijanjikan ke pesanan tidak ikut dipindah
    ref = {"type": "wh_transfer", "id": transfer_id}
    punya = [r for r in punya or [] if not roll_ids or r["id"] in roll_ids]
    if roll_ids:
        sudah = {r["id"] for r in punya}
        roll_ids = [x for x in roll_ids if x not in sudah]
        if not roll_ids:
            await rebuild_balance(product_id, source_warehouse_id, owner_entity_id)
            return punya
        # Operator memilih roll eksplisit (picker): pindahkan roll utuh, tanpa FEFO/split.
        # AX-04 — pilihan eksplisit divalidasi dimensi yang SAMA dengan jalur FEFO (termasuk owner)
        chosen = await db.inventory_rolls.find(
            {"id": {"$in": list(roll_ids)}, "product_id": product_id, "status": "available", **_rs.TIDAK_DITAHAN,
             "length_reserved": NO_LENGTH_RESERVED, "active_movement": None,
             "owner_entity_id": owner_entity_id, "length_remaining": {"$gt": 0}},
            {"_id": 0}).to_list(len(roll_ids))
        if len(chosen) != len(set(roll_ids)):
            from services import pemegang_roll   # PP-06 — sebutkan pemegangnya bila roll PT ini
            lepas = await db.inventory_rolls.find({"id": {"$in": [r for r in roll_ids if r not in {x["id"] for x in chosen}]},
                                                   "owner_entity_id": owner_entity_id}, {"_id": 0}).to_list(None)
            raise HTTPException(status_code=409, detail=await pemegang_roll.alasan(lepas, abaikan=("sisihan",)) or "Sebagian roll yang dipilih tidak tersedia atau bukan milik badan usaha transfer. Muat ulang daftar roll.")
        periksa = await hak_roll.tolak(dict.fromkeys(roll_ids, 0.0))
        wrong = [r["roll_no"] for r in chosen if r.get("warehouse_id") != source_warehouse_id]
        if wrong:
            raise HTTPException(status_code=400, detail=f"Roll {', '.join(map(str, wrong))} tidak berada di gudang asal.")
        out: List[Dict[str, Any]] = list(punya)
        for r in chosen:
            ok = await _rs.transition(
                r["id"], "reserved", from_="available", reason="dipesan transfer antar-gudang", action="reserve",
                ref=ref, extra_filter={"length_reserved": NO_LENGTH_RESERVED, "active_movement": None,
                                       "owner_entity_id": owner_entity_id, "warehouse_id": source_warehouse_id},
                extra_set={"reserved_ref": ref}, rebuild=False, sisihan=[(r.get("earmarked_for") or {}).get("id")])
            if not ok:
                # lepas HANYA reservasi milik operasi ini (id yang barusan dipesan + ref sama)
                if out:
                    await _rs.transition([x["id"] for x in out], "available", from_="reserved",
                                         reason="pesan transfer antar-gudang dibatalkan (roll lain berubah)",
                                         action="reserve_rollback", ref=ref, extra_filter={"reserved_ref": ref},
                                         extra_set={"reserved_ref": None}, rebuild=False)
                raise HTTPException(status_code=409, detail=f"Roll {r.get('roll_no')} baru saja diambil proses lain.")
            out.append(r)
        if periksa:
            try:
                await _pastikan_bebas(out)
            except HTTPException:
                await release_wh_transfer_rolls(transfer_id)
                raise
        await rebuild_balance(product_id, source_warehouse_id, owner_entity_id)
        return out
    rolls = (await hak_roll.hitung([product_id], owner_entity_id)).terapkan(await db.inventory_rolls.find(
        {"product_id": product_id, "warehouse_id": source_warehouse_id,
         "owner_entity_id": owner_entity_id, "status": "available", **_rs.TIDAK_DITAHAN, "length_reserved": NO_LENGTH_RESERVED,
         "active_movement": None, "length_remaining": {"$gt": 0}}, {"_id": 0},
    ).to_list(10000))
    rolls.sort(key=lambda r: (bool((r.get("earmarked_for") or {}).get("id")), r.get("created_at", ""), -float(r.get("length_remaining", 0))))
    total = sum(float(r["length_remaining"]) for r in [*rolls, *punya])
    if total + 0.01 < quantity:
        raise HTTPException(
            status_code=409,
            detail=f"Stok gudang sumber tidak cukup untuk transfer (tersedia {round(total,2)} dari {quantity}).",
        )
    reserved: List[Dict[str, Any]] = list(punya)
    remaining = round(quantity - sum(float(r["length_remaining"]) for r in punya), 4)
    for roll in rolls:
        if remaining <= 0.01:
            break
        updated = await _ambil_untuk_transfer(roll, remaining, ref, "dipesan transfer antar-gudang")
        if not updated:
            continue
        reserved.append(updated)
        remaining = round(remaining - float(updated["length_remaining"]), 4)
    if remaining > 0.01:
        await release_wh_transfer_rolls(transfer_id)
        raise HTTPException(status_code=409, detail="Stok sumber berubah saat reservasi transfer. Coba lagi.")
    if any(r.get("asal_dijanjikan") for r in rolls):
        try:
            await _pastikan_bebas(reserved)
        except HTTPException:
            await release_wh_transfer_rolls(transfer_id)
            raise
    for p, w, o in {(r["product_id"], r["warehouse_id"], r["owner_entity_id"]) for r in reserved}:
        await rebuild_balance(p, w, o)
    return reserved


# P03 (IMP-26) — roll yang SUDAH berkomitmen ke SO dipindah TANPA reservasi kedua: `reserved_ref` tetap SO,
# transfer dicatat di `transfer_ref = {type, id, so_id}`. Roll milik transfer = ref wh_transfer ATAU
# transfer_ref yang so_id-nya masih sama dengan reserved_ref (komitmen belum dilepas/diganti).
SO_CLOSED_STATUSES = {"cancelled", "rejected", "closed", "completed", "delivered"}


def owned_by_transfer(r: Dict[str, Any], transfer_id: str) -> bool:
    ref = r.get("reserved_ref") or {}
    if ref.get("type") == "wh_transfer" and ref.get("id") == transfer_id:
        return True
    tr = r.get("transfer_ref") or {}
    return tr.get("id") == transfer_id and bool(tr.get("so_id")) and ref.get("id") == tr.get("so_id")


async def transfer_held_rolls(transfer_id: str, statuses: List[str]) -> List[Dict[str, Any]]:
    rows = await db.inventory_rolls.find(
        {"$or": [{"reserved_ref.type": "wh_transfer", "reserved_ref.id": transfer_id}, {"transfer_ref.id": transfer_id}],
         "status": {"$in": list(statuses)}}, {"_id": 0}).to_list(10000)
    return [r for r in rows if owned_by_transfer(r, transfer_id)]


def held_cas(r: Dict[str, Any]) -> Dict[str, Any]:
    """CAS: roll masih di status/gudang/komitmen yang sama seperti saat dibaca."""
    return {"id": r["id"], "status": r["status"], "warehouse_id": r["warehouse_id"],
            "reserved_ref": r.get("reserved_ref")}


async def so_still_open(so_id: str) -> bool:
    so = await db.sales_orders.find_one({"id": so_id}, {"_id": 0, "status": 1})
    return bool(so) and so.get("status") not in SO_CLOSED_STATUSES


async def dispatch_wh_transfer_rolls(transfer_id: str, source_document: str = "", lanjut: bool = False, status: Iterable[str] = ("reserved", "committed")) -> Dict[str, Any]:
    """Kirim: roll reserved milik transfer → in_transit_transfer (komitmen SO tetap). Movement transfer_out. `lanjut` (G7-T2) =
    diteruskan sesudah server mati: roll yang sudah berangkat dilengkapi mutasi dan saldonya."""
    # Cek UI UAT v3 (S10) — roll SO terkonfirmasi ("committed") ikut; status asal disimpan untuk dipulihkan saat tiba.
    held = await transfer_held_rolls(transfer_id, list(status))
    jalan = {r["id"]: r for r in (await _sudah_pindah(transfer_id, "transfer_dispatch") if lanjut else [])}
    segments = set()
    moved = 0.0
    for r in [*jalan.values(), *(x for x in held if x["id"] not in jalan)]:
        qty = float(r.get("length_remaining", 0) or 0)
        cas = {k: v for k, v in held_cas(r).items() if k not in ("id", "status")}
        if r["id"] not in jalan and not await _rs.transition(
                                    r["id"], "in_transit_transfer", from_=r["status"], reason="transfer dikirim",
                                    action="transfer_dispatch", ref={"type": "wh_transfer", "id": transfer_id},
                                    extra_filter=cas, extra_set={"transfer_prior_status": r["status"]},
                                    rebuild=False):
            continue
        mov = f"mov_{transfer_id}_{r['id']}_kirim"
        await db.inventory_movements.update_one({"id": mov}, {"$setOnInsert": {
            "id": mov, "product_id": r["product_id"], "warehouse_id": r["warehouse_id"],
            "owner_entity_id": r["owner_entity_id"], "movement_type": "transfer_out",
            "quantity": -round(qty, 2), "unit": r.get("unit", "meter"), "lot": r.get("lot", ""),
            "batch": r.get("batch", ""), "roll_id": r["id"],
 # FASE U — satu baris mutasi menunjuk SATU roll fisik.
 "qty_rolls": (1 if r["id"] else None),
            "source_document": source_document or transfer_id, "timestamp": now_iso(),
        }}, upsert=True)
        moved += qty
        segments.add((r["product_id"], r["warehouse_id"], r["owner_entity_id"]))
    for p, w, o in segments:
        await rebuild_balance(p, w, o)
    return {"moved_qty": round(moved, 2), "rolls": len({r["id"] for r in held} | set(jalan))}


async def tinggalkan_transfer(transfer_id: str, roll_ids: List[str], lanjut: bool = False) -> int:
    """PP-03 (PG-918) — roll yang tidak naik truk pindah gudang lepas dari dokumennya, tanpa pernah tercatat di perjalanan: tersedia
    lagi di gudang asal, atau tetap dipegang pesanannya. `lanjut` = diteruskan sesudah server mati: saldonya dihitung ulang."""
    ref = {"type": "wh_transfer", "id": transfer_id}
    rows = await db.inventory_rolls.find({"id": {"$in": list(roll_ids)}}, {"_id": 0}).to_list(None)
    segmen = {(r["product_id"], r["warehouse_id"], r["owner_entity_id"]) for r in rows} if lanjut else set()
    n = 0
    for r in rows:
        if r["status"] not in ("reserved", "committed") or not owned_by_transfer(r, transfer_id):
            continue
        cas = {k: v for k, v in held_cas(r).items() if k not in ("id", "status")}
        if (r.get("reserved_ref") or {}).get("type") == "wh_transfer":
            ok = await _rs.transition(r["id"], "available", from_=r["status"], reason="tidak ikut dimuat, tetap di gudang asal", action="transfer_left_behind", ref=ref,
                                      extra_filter=cas, extra_set={"reserved_ref": None, "transfer_ref": None}, rebuild=False)
        else:      # milik pesanan: hanya penanda pindahnya yang dilepas
            ok = (await db.inventory_rolls.update_one({"id": r["id"], "status": r["status"], **cas}, {"$set": {"transfer_ref": None, "updated_at": now_iso()}})).modified_count
        n += bool(ok)
        segmen.add((r["product_id"], r["warehouse_id"], r["owner_entity_id"]))
    for p, w, o in segmen:
        await rebuild_balance(p, w, o)
    return n


async def receive_wh_transfer_rolls(transfer_id: str, dest_warehouse_id: str, source_document: str = "") -> Dict[str, Any]:
    """Terima: roll in_transit_transfer (ref wh_transfer) → warehouse_id=tujuan, status available, ref None.
    Movement transfer_in. Rebuild segmen sumber (lama) & tujuan (baru). Owner TETAP."""
    held = await db.inventory_rolls.find(
        {"reserved_ref.id": transfer_id, "reserved_ref.type": "wh_transfer", "status": "in_transit_transfer"},
        {"_id": 0},
    ).to_list(10000)
    segments = set()
    moved = 0.0
    for r in held:
        qty = float(r.get("length_remaining", 0) or 0)
        src_wh = r["warehouse_id"]
        # AX-05 — owner tetap → asal perolehan (acquired) TIDAK ditimpa; bin gudang asal
        # tidak valid di gudang tujuan → kosong sampai putaway. Perpindahan tercatat di movement.
        # FIX-10 — CAS status & ref transfer (dulu `{id}` saja sesudah dibaca): roll yang berubah tidak "diterima".
        if not await _rs.transition(
                r["id"], "available", from_="in_transit_transfer", reason="transfer diterima di gudang tujuan",
                action="transfer_receive", ref={"type": "wh_transfer", "id": transfer_id},
                extra_filter={"reserved_ref.id": transfer_id},
                extra_set={"warehouse_id": dest_warehouse_id, "reserved_ref": None, "bin_id": None,
                           "last_transfer": {"ref_id": transfer_id, "from_warehouse_id": src_wh, "date": now_iso()}},
                rebuild=False):
            continue
        # KN-B19 — tag RFID ikut pindah gudang (seperti jalur putaway); dulu tertinggal di gudang lama.
        await db.rfid_tags.update_many({"roll_id": r["id"], "status": "active"},
                                       {"$set": {"warehouse_id": dest_warehouse_id, "updated_at": now_iso()}})
        await db.inventory_movements.insert_one({
            "id": new_id("mov"), "product_id": r["product_id"], "warehouse_id": dest_warehouse_id,
            "owner_entity_id": r["owner_entity_id"], "movement_type": "transfer_in",
            "quantity": round(qty, 2), "unit": r.get("unit", "meter"), "lot": r.get("lot", ""),
            "batch": r.get("batch", ""), "roll_id": r["id"],
 # FASE U — satu baris mutasi menunjuk SATU roll fisik.
 "qty_rolls": (1 if r["id"] else None),
            "source_document": source_document or transfer_id, "timestamp": now_iso(),
        })
        moved += qty
        segments.add((r["product_id"], src_wh, r["owner_entity_id"]))
        segments.add((r["product_id"], dest_warehouse_id, r["owner_entity_id"]))
    for p, w, o in segments:
        await rebuild_balance(p, w, o)
    return {"moved_qty": round(moved, 2), "rolls": len(held)}


async def release_wh_transfer_rolls(transfer_id: str, lanjut: bool = False) -> float:
    """Batal/tolak transfer antar-gudang: roll reserved / in_transit_transfer → available (tetap di gudang asal).
    Untuk roll yang sudah in_transit (sudah dispatch), catat movement transfer_cancelled (+qty) agar ledger seimbang.
    `lanjut` (G7-T2) = diteruskan sesudah server mati: roll yang sudah lepas dilengkapi mutasi dan saldonya.
    PINDAH-1 — roll pesanan yang sudah dilepas ke gudang (`committed`) tidak berubah status, penanda pindahannya saja yang dicabut; begitu juga
    penanda yang tertinggal di roll yang sudah lepas dari pesanannya."""
    held = await transfer_held_rolls(transfer_id, INTRA_TRANSFER_HELD)
    lepas = {r["id"]: r for r in (await _sudah_pindah(transfer_id, "transfer_release") if lanjut else [])}
    segments = set()
    total = 0.0
    for r in [*lepas.values(), *(x for x in held if x["id"] not in lepas)]:
        was_transit = r.get("status") == "in_transit_transfer" if r["id"] not in lepas else any(
            h.get("action") == "transfer_release" and h.get("ref_id") == transfer_id and h.get("from") == "in_transit_transfer"
            for h in r["status_history"])
        so_id = (r.get("transfer_ref") or {}).get("so_id")
        # P03 — roll berkomitmen SO kembali ke komitmennya (reserved), bukan dilepas jadi available.
        keep = bool(so_id) and await so_still_open(so_id)
        cas = {k: v for k, v in held_cas(r).items() if k not in ("id", "status")}
        if r["id"] not in lepas and not await _rs.transition(
                                    r["id"], "reserved" if keep else "available", from_=r["status"],
                                    reason="transfer antar-gudang batal/ditolak" + (" — kembali ke komitmen SO" if keep else ""),
                                    action="transfer_release", ref={"type": "wh_transfer", "id": transfer_id},
                                    extra_filter=cas, extra_set={"reserved_ref": r.get("reserved_ref") if keep else None,
                                                                 "transfer_ref": None}, rebuild=False):
            continue
        if was_transit:
            qty = float(r.get("length_remaining", 0) or 0)
            mov = f"mov_{transfer_id}_{r['id']}_batal"
            await db.inventory_movements.update_one({"id": mov}, {"$setOnInsert": {
                "id": mov, "product_id": r["product_id"], "warehouse_id": r["warehouse_id"],
                "owner_entity_id": r["owner_entity_id"], "movement_type": "transfer_cancelled",
                "quantity": round(qty, 2), "unit": r.get("unit", "meter"), "lot": r.get("lot", ""),
                "roll_id": r["id"],
                # FASE U — satu baris mutasi menunjuk SATU roll fisik.
                "qty_rolls": (1 if r["id"] else None), "source_document": transfer_id, "timestamp": now_iso(),
            }}, upsert=True)
        total += float(r.get("length_remaining", 0) or 0)
        segments.add((r["product_id"], r["warehouse_id"], r["owner_entity_id"]))
    await db.inventory_rolls.update_many({"transfer_ref.id": transfer_id, "status": {"$ne": "in_transit_transfer"}},
                                         {"$set": {"transfer_ref": None, "updated_at": now_iso()}})
    for p, w, o in segments:
        await rebuild_balance(p, w, o)
    return round(total, 2)


def _norm_grade(raw: Any) -> str:
    """Fase A · PS-09/D-01 — grade roll SELALU nilai enum resmi (fallback 'A')."""
    import domain_registry as dr
    return dr.normalize_grade(raw)["value"] or "A"

# ─── INBOUND ROLL & CYCLE-COUNT ADJUSTMENT (roll-based, SSOT-safe) ────────────
#: ADAPTASI P0 — kunci `movement_meta` yang diterima `create_inbound_roll` (diteruskan ke `record_movement`).
#: ADAPTASI P1a — + `tanggal` (tanggal dokumen → `book_date` mutasi) dan tujuan terstruktur `to_warehouse_id`,
#: `to_bin_id`, `to_bin_code` (laporan mutasi "asal → tujuan").
_INBOUND_MOVEMENT_META = frozenset({"source_document", "source_doc_type", "source_doc_id", "actor", "reason",
                                    "adaptasi", "tanggal", "to_warehouse_id", "to_bin_id", "to_bin_code"})


async def create_inbound_roll(
    product_id: str, warehouse_id: str, owner_entity_id: str, quantity: float, *,
    lot: str = "", batch: str = "", bin_id: Optional[str] = None, unit: Optional[str] = None,
    grade: str = "A", acquired_via: str = "manual_inbound", ref_id: str = "",
    created_by: str = "System", roll_no: str = "",
    is_remnant: bool = False, unit_cost: Optional[float] = None,
    status: str = "available", dye_lot: str = "",
    lot_source: str = "manual", lot_source_ref: Optional[Dict[str, Any]] = None,
    parent_lot_ids: Optional[List[str]] = None, supplier_lot: str = "",
    lot_status: str = "",
    roll_id: str = "",
    grade_paksa: bool = False,   # BSK — True: `grade` pemanggil dipakai, bukan grade master (baris terima makloon BS)
    movement_type: str = "",
    movement_meta: Optional[Dict[str, Any]] = None,
    qty_places: int = 2,
) -> Dict[str, Any]:
    """Buat 1 roll `available` (SSOT) + movement + rebuild balance.
    Dipakai inbound manual (/wms/tasks) & surplus cycle-count — MENGGANTIKAN $inc balance.

    ADAPTASI P0 (B-7) — mutasinya (tetap SATU per roll) ditulis lewat `movement_service.record_movement`.
      - `movement_type` kosong = perilaku lama: jenis mutasi = `acquired_via` (bawaan `manual_inbound`).
      - `movement_meta` (opsional): `source_document` (nomor manusia; kosong = `ref_id`), `source_doc_type`,
        `source_doc_id`, `actor` ({id, name}), `reason`, `adaptasi`, `tanggal` (kosong = hari ini WIB),
        `to_warehouse_id`/`to_bin_id`/`to_bin_code`. Kunci lain → `ValueError` sebelum roll lahir.
    ADAPTASI P1a — `qty_places` = desimal panjang roll & qty mutasi (bawaan 2 = perilaku lama). Barang Masuk Manual
    memakai 4, sama dengan konversi satuan `POST /inventory/initial-stock` (55 yd = 50,292 m, bukan 50,29 m).

    M2 (Makloon) — parameter opsional additive:
      - is_remnant: tandai roll sebagai barang sisa (byproduct) kembali ke KN.
      - unit_cost: override HPP per unit (mis. hasil makloon = WIP cost teralokasi).
      - status: override status awal roll (default 'available').
      - dye_lot: override dye_lot (default = lot).

    FASE C (D-10/D-26) — setiap roll WAJIB lahir dengan `lot_id` ke `inventory_lots`:
      - `lot` string yang dikirim pemanggil dipakai sebagai kode pencarian/jejak
        (`legacy_lot_codes`) sehingga tidak ada lot ganda saat dipanggil berulang;
      - `lot_source`/`lot_source_ref`/`parent_lot_ids` membentuk genealogi (mis.
        output makloon = anak dari lot bahan).
    """
    meta = dict(movement_meta or {})
    asing = sorted(set(meta) - _INBOUND_MOVEMENT_META)
    if asing:
        raise ValueError(f"movement_meta tidak dikenal: {', '.join(asing)}")
    movement_type = movement_type or acquired_via
    from services.movement_catalog import MOVEMENT_TYPES
    # sama dengan penolakan record_movement (jenis terdaftar, tanda qty), tetapi SEBELUM roll lahir
    if movement_type not in MOVEMENT_TYPES:
        raise ValueError(f"Jenis mutasi '{movement_type}' belum terdaftar di services/movement_catalog.py")
    if MOVEMENT_TYPES[movement_type]["arah"] == "keluar" or float(quantity) < 0:
        raise ValueError(f"Roll baru tidak bisa lahir dengan mutasi keluar/qty negatif ('{movement_type}', {quantity})")
    prod = await db.products.find_one({"id": product_id}, {"_id": 0}) or {}
    lot = lot or await _lot_for_segment(product_id, warehouse_id)
    from services import lot_service as _lots
    _lot_doc = await _lots.resolve_or_create(
        product_id=product_id, owner_entity_id=owner_entity_id,
        warehouse_id=warehouse_id, lot_code=lot, source=lot_source,
        source_ref=lot_source_ref or {"type": acquired_via, "id": ref_id, "number": ""},
        supplier_lot=supplier_lot, dye_lot=dye_lot or lot,
        status=lot_status or ("released" if status == "available" else "in_process"),
        actor=created_by, parent_lot_ids=parent_lot_ids)
    _uc = round(float(unit_cost), 4) if unit_cost is not None else round(float(prod.get("harga_pokok") or 0), 4)
    # KN-B27 — `unit` pemanggil DIHORMATI: kuantitas dikonversi ke satuan dasar produk
    # (dulu 100 yard lahir sebagai roll "100 meter" karena unit hanya menimpa label).
    # `unit=None` = kuantitas sudah dalam satuan dasar produk (identitas).
    qty_in = float(quantity)
    quantity = await to_base_qty(prod, qty_in, unit)
    # INV-GL-DRIFT — `unit_cost` pemanggil berlaku per satuan PEMANGGIL; bila kuantitas
    # dikonversi, biaya per satuan dasar ikut dikonversi agar NILAI roll tidak berubah.
    if unit_cost is not None and quantity > 0 and abs(quantity - qty_in) > 1e-9:
        _uc = round(float(unit_cost) * qty_in / quantity, 4)
    # G3 V3-MKO-01 — identitas deterministik: retry mengembalikan roll yang sama. G7-T — beserta mutasi & saldonya, yang
    # belum sempat ditulis bila prosesnya mati tepat sesudah roll lahir.
    existing = await db.inventory_rolls.find_one({"id": roll_id}, {"_id": 0}) if roll_id else None
    roll = existing or {
        "id": roll_id or new_id("roll"), "product_id": product_id, "owner_entity_id": owner_entity_id,
        "ownership_type": "internal", "consignor_ref": None,
        "warehouse_id": warehouse_id, "bin_id": bin_id, **({"bin_code": await kode_rak(warehouse_id, bin_id)} if bin_id else {}),   # PP-18 (PG-348)
        "lot": _lot_doc["lot_number"], "lot_id": _lot_doc["id"],
        "supplier_lot": supplier_lot, "dye_lot": dye_lot or lot,
        "batch": batch or (lot.replace("LOT", "BATCH") if lot else ""),
        "roll_no": roll_no or await next_roll_no(),
        "length_initial": round(float(quantity), qty_places), "length_remaining": round(float(quantity), qty_places),
        "unit": prod.get("base_unit") or unit or "meter",
        "grade": _norm_grade(grade if grade_paksa else prod.get("grade", grade)),   # BSK grade_paksa
        # Fase A · PS-01/PS-02 — snapshot stage & jenis kain dari master produk
        **_domain_snapshot(prod),
        "status": status, "tracking_mode": "barcode", "earmarked_for": None,
        "secondary_measures": None, "location_type": "warehouse_bin", "reserved_ref": None,
        "base_unit_cost": _uc,
        "unit_cost": (_uc or None),
        "landed_cost_total": 0.0,
        "acquired": {"via": acquired_via, "ref_id": ref_id, "date": now_iso()},
        "rfid_tag_id": None, "is_remnant": bool(is_remnant),
        "created_at": now_iso(), "updated_at": now_iso(),
        "created_by": created_by, "created_by_name": created_by,
    }
    if not existing:
        await db.inventory_rolls.insert_one(dict(roll))
    # ADAPTASI P0 (B-7) — satu mutasi per roll lewat penulis baku; id tetap bila `roll_id` diberikan (retry idempoten).
    # FASE U — satu baris mutasi menunjuk SATU roll fisik (`qty_rolls` = 1 diisi penulis baku).
    from services.movement_service import record_movement
    if not (existing and await db.inventory_movements.find_one({"roll_id": roll_id, "movement_type": movement_type}, {"_id": 1})):
        await record_movement(
            movement_type=movement_type, quantity=round(float(quantity), qty_places),
            unit=prod.get("base_unit") or unit or "meter", product_id=product_id, warehouse_id=warehouse_id,
            owner_entity_id=owner_entity_id, roll_id=roll["id"], lot=_lot_doc["lot_number"], lot_id=_lot_doc["id"],
            batch=batch, source_document=meta.get("source_document") or ref_id,
            source_doc_type=meta.get("source_doc_type", ""), source_doc_id=meta.get("source_doc_id", ""),
            actor=meta.get("actor"), reason=meta.get("reason", ""), adaptasi=bool(meta.get("adaptasi")),
            tanggal=meta.get("tanggal"), to_warehouse_id=meta.get("to_warehouse_id", ""),
            to_bin_id=meta.get("to_bin_id", ""), to_bin_code=meta.get("to_bin_code", ""),
            movement_id=f"mov_{roll['id']}" if roll_id else "")
    await _lots.recompute(_lot_doc["id"])
    await rebuild_balance(product_id, warehouse_id, owner_entity_id)
    return roll


async def kode_rak(warehouse_id: str, bin_id: str) -> str:
    """Kode rak yang ditulis bersama `bin_id`: layar HP membaca kodenya, tanpa itu raknya tampil "Belum punya rak"."""
    from services.location_service import flatten_bins
    wh = await db.warehouses.find_one({"id": warehouse_id}, {"_id": 0}) or {}
    return next((b.get("code") or "" for b in flatten_bins(wh) if b["bin_id"] == bin_id), "")


def roll_value_cents(roll: Dict[str, Any]) -> int:
    """NILAI satu roll dalam SEN BULAT — SATU sumber untuk semua yang menghitung
    nilai persediaan (rekonsiliasi GL, penjelas selisih, true-up saldo awal).

    `length_remaining × (unit_cost | base_unit_cost)` dibulatkan SEKALI ke sen di
    sini; penjumlahan lintas roll lalu dilakukan sebagai bilangan bulat sehingga
    residu biner mustahil menumpuk (gap iterasi 256: Σ float meninggalkan Rp 0,01).
    """
    cost = float(roll.get("unit_cost") or roll.get("base_unit_cost") or 0)
    length = float(roll.get("length_remaining") or 0)
    return to_cents(length * cost)


# ─── SALES REVAMP V2 — Reservasi roll EKSPLISIT (Beli per Roll + Rekonsiliasi) ───

async def supplier_refs_for_products(product_ids: List[str]) -> Dict[str, List[Dict[str, Any]]]:
    """Nama/kode barang versi supplier per produk (KN_18 A-09) — dipakai picker gudang & katalog MD."""
    ids = [p for p in set(product_ids) if p]
    if not ids:
        return {}
    rows = await db.supplier_items.find({"product_id": {"$in": ids}, "active": {"$ne": False}},
                                        {"_id": 0, "product_id": 1, "supplier_id": 1, "supplier_sku": 1,
                                         "supplier_item_name": 1, "supplier_color_code": 1, "supplier_uom": 1}).to_list(len(ids) * 20)
    sup = {s["id"]: s for s in await db.suppliers.find({"id": {"$in": list({r["supplier_id"] for r in rows})}},
                                                       {"_id": 0, "id": 1, "name": 1, "code": 1}).to_list(len(rows) or 1)}
    out: Dict[str, List[Dict[str, Any]]] = {}
    for r in rows:
        s = sup.get(r["supplier_id"], {})
        out.setdefault(r["product_id"], []).append({
            "supplier_id": r["supplier_id"], "supplier_name": s.get("name", ""), "supplier_code": s.get("code", ""),
            "supplier_sku": r.get("supplier_sku", ""), "supplier_item_name": r.get("supplier_item_name", ""),
            "supplier_color_code": r.get("supplier_color_code", ""), "supplier_uom": r.get("supplier_uom", "")})
    return out


async def list_available_rolls(product_id: str, owner_entity_id: str = "",
                               all_entities: bool = False, sort: str = "fefo",
                               skip: int = 0, limit: int = 0, warehouse_id: str = "",
                               visible_entity_ids: Optional[List[str]] = None,
                               warehouse_ids: Optional[List[str]] = None, city: str = "",
                               penjual: str = "", lokasi: Optional[List[str]] = None) -> Dict[str, Any]:
    """Daftar roll available untuk PICKER (paginasi + FEFO). all_entities=True → lintas-entitas.
    Mengembalikan {items, total} (objek, bukan array telanjang) — khusus picker.
    `visible_entity_ids` (FIX-9, B3a #7) = PT yang boleh dilihat dokumennya; nomor MKO/PR kunci makloon hanya untuk
    roll milik PT itu (None = semua). `warehouse_ids` (G3-A) = gudang tempat kerja pembacanya (None = semua).
    `city` = hanya roll di kota itu (kota jualan sales); kosong = semua kota.
    `penjual` = PT pesanannya: rollnya paling atas (yang di `lokasi`, lokasi kerja pembacanya, dulu), lalu per PT lain; jumlahnya di `milik`."""
    from services import makloon_roll_lock as _mlk
    q: Dict[str, Any] = {"product_id": product_id, "status": "available", **_rs.TIDAK_DITAHAN, "length_remaining": {"$gt": 0},
                         "active_movement": None}
    if not all_entities and owner_entity_id:
        q["owner_entity_id"] = owner_entity_id
    if warehouse_id:
        q["warehouse_id"] = warehouse_id          # picker transfer/outbound: hanya roll di gudang sumber
    elif warehouse_ids is not None:
        q["warehouse_id"] = {"$in": list(warehouse_ids)}
    rolls = await db.inventory_rolls.find(q, {"_id": 0}).to_list(20000)
    # singkirkan roll yang di-earmark untuk demand lain (tetap tampil bila tak di-earmark)
    rolls = [r for r in rolls if not (isinstance(r.get("earmarked_for"), dict) and r["earmarked_for"].get("id"))]
    # G5-B — bagian yang sudah dijanjikan ke pesanan yang menunggu tidak ditawarkan
    from services import hak_roll
    hak = await hak_roll.hitung([product_id], "" if all_entities else owner_entity_id)
    bebas = {r["id"]: round(free_length(r) - hak.lain(r["id"]), 4) for r in rolls}
    rolls = [r for r in rolls if bebas[r["id"]] > QTY_EPS]  # WM-02 — roll dipesan penuh tak ditawarkan
    # FIX-2 (B3a SSOT-3/DUP-1) — definisi tunggal: roll di gudang yang tidak dihitung (non-aktif/data uji) tidak ditawarkan.
    from services import stock_figures as _sf
    _counted = await _sf.counted_warehouse_ids()
    rolls = [r for r in rolls if r.get("warehouse_id") in _counted]
    _kota_lain: Dict[str, str] = {}
    if city and not warehouse_id:   # kota dibaca pintu yang sama dengan pencadangan pesanan
        from services import alokasi_pesanan
        _kota_lain = await alokasi_pesanan.gudang_di_luar(city)
        rolls = [r for r in rolls if r.get("warehouse_id") not in _kota_lain]
    if sort == "lifo":
        rolls.sort(key=lambda r: (r.get("created_at", ""), r.get("roll_no", "")), reverse=True)
    else:  # fefo (default) — tertua/lot paling lama dulu
        rolls.sort(key=lambda r: (r.get("lot", ""), r.get("created_at", ""), r.get("roll_no", "")))
    milik: Dict[str, int] = {}
    if penjual:
        for r in rolls:
            milik[r.get("owner_entity_id") or ""] = milik.get(r.get("owner_entity_id") or "", 0) + 1
        dekat = set(await db.warehouses.distinct("id", {"site_id": {"$in": lokasi}})) if lokasi else set()
        rolls.sort(key=lambda r: ("" if r.get("owner_entity_id") == penjual else r.get("owner_entity_id") or "~", r.get("warehouse_id") not in dekat))
    total = len(rolls)
    rolls_all_listed = list(rolls)
    if limit and limit > 0:
        rolls = rolls[skip: skip + limit]
    elif skip:
        rolls = rolls[skip:]
    # enrich gudang + entitas (badge pembeda)
    wh = {w["id"]: w for w in await db.warehouses.find({}, {"_id": 0, "id": 1, "name": 1, "city": 1}).to_list(200)}
    ent = {e["id"]: e for e in await db.business_entities.find({}, {"_id": 0}).to_list(200)}
    items = []
    prod = await db.products.find_one({"id": product_id}, {"_id": 0, "base_unit": 1, "unit": 1, "name": 1, "sku": 1, "grade": 1})
    kode_grade = (prod or {}).get("grade") or "A"
    for r in rolls:
        w = wh.get(r.get("warehouse_id"), {})
        e = ent.get(r.get("owner_entity_id"), {})
        ename = e.get("short_name") or e.get("name") or e.get("legal_name") or r.get("owner_entity_id", "")
        items.append({
            "id": r["id"], "roll_no": r.get("roll_no"), "lot": r.get("lot"),
            # PP-17 — disebut hanya bila berbeda dari grade kode barangnya. `grade_label` dibuang bagi yang tidak boleh melihat mutu; `beda_mutu` tetap,
            # supaya ia tidak memilih roll itu tanpa tahu mutunya lain
            "beda_mutu": (r.get("grade") or kode_grade) != kode_grade,
            "grade_label": f"Grade {r['grade']}" if (r.get("grade") or kode_grade) != kode_grade else "",
            "dye_lot": r.get("dye_lot") or r.get("lot"),
            # WM-02 — picker menawarkan PANJANG BEBAS (sisa fisik − reservasi potong tertunda)
            "length_remaining": round(bebas[r["id"]], 2),
            "physical_length": round(float(r.get("length_remaining", 0) or 0), 2),
            "length_reserved": round(float(r.get("length_reserved") or 0), 2),
            "warehouse_id": r.get("warehouse_id"), "warehouse_name": w.get("name", r.get("warehouse_id")),
            "warehouse_city": w.get("city", ""),
            "owner_entity_id": r.get("owner_entity_id"),
            "owner_entity_name": ename,
            "owner_entity_code": e.get("code", ""),
            "created_at": r.get("created_at", ""),
            "supplier_roll_no": r.get("supplier_roll_no", ""),
            # UAT 24 Okt (P11.4) — status cek MD Quality / 4-point tampil di pemilih roll pesanan.
            "md_quality_checked": bool(r.get("md_quality_checked")),
            "md_quality_via_sampling": r.get("md_quality_via_sampling") or None,
            "inspected_4point": bool(r.get("inspected_4point")),
            "md_quality_spk": r.get("md_quality_spk", ""), "inspected_4point_spk": r.get("inspected_4point_spk", ""),
            # FIX-9 — sebagian roll terkunci cadangan makloon (nomor MKO/PR hanya bila roll milik PT penjual/terlihat)
            "makloon_lock": _mlk.roll_summary(r, visible=(visible_entity_ids is None
                                                          or r.get("owner_entity_id") in visible_entity_ids)),
        })
    # FIX-2 (B3a SSOT-4) — angka "Tersedia" pemilih = definisi tunggal untuk cakupan yang sama (cadangan makloon
    # dikurangi). FIX-9 — bagian TERKUNCI sudah tidak ditawarkan (panjang bebas roll); `makloon_unlocked_qty` = sisa
    # cadangan yang belum terkunci di roll (stok kurang saat mengunci) — tetap dijaga `makloon_guard`.
    _segs = [x for x in await _sf.segments([product_id])
             if (all_entities or not owner_entity_id or x["owner_entity_id"] == owner_entity_id)
             and (not warehouse_id or x["warehouse_id"] == warehouse_id) and x["warehouse_id"] not in _kota_lain]
    from services.stok_pilih_roll import untuk_layar
    _tot = _sf.sum_segments(_segs)
    _sendiri = _sf.sum_segments([x for x in _segs if x["owner_entity_id"] == penjual]) if penjual else None
    return {"items": items, "total": total,
            **({"milik": {"jumlah": milik, "roll": milik.get(penjual, 0), "tersedia": _sendiri["available_qty"],
                          "nama": (ent.get(penjual) or {}).get("short_name") or (ent.get(penjual) or {}).get("legal_name") or penjual}} if penjual else {}),
            "available_total": _tot["available_qty"], "available_rolls": int(_tot["available_rolls"]),
            "pilih_roll": untuk_layar(_tot["pilih_roll"]),
            "makloon_reserved_qty": round(_tot["makloon_reserved_qty"], 2),
            "makloon_locked_qty": round(_tot.get("makloon_locked_qty", 0.0), 2),
            "makloon_unlocked_qty": round(max(_tot["makloon_reserved_qty"] - _tot.get("makloon_locked_qty", 0.0), 0.0), 2),
            "listed_free_total": round(sum(bebas[r["id"]] for r in rolls_all_listed), 2),
            "base_unit": (prod or {}).get("base_unit") or (prod or {}).get("unit") or "meter",
            "supplier_refs": (await supplier_refs_for_products([product_id])).get(product_id, [])}


async def reserve_specific_rolls(roll_lines: List[Dict[str, Any]], ref: Dict[str, Any],
                                 product_id: str = "", qty_places: int = 2,
                                 rollback: bool = True, periksa_janji: bool = True, pelanggan: str = "") -> List[Dict[str, Any]]:
    """Reservasi EKSAK roll sesuai daftar [{roll_id, take_qty}] dgn reserved_ref generik.
    - take_qty >= length_remaining → reserve roll UTUH.
    - take_qty < length_remaining  → CUT: split roll, child sebesar take_qty di-reserve.
    Atomic per roll; rollback (lepas semua ref ini) bila ada yang gagal. Raise 409/400 jelas.
    Mengembalikan daftar roll ter-reserve (dokumen child untuk cut).

    ADAPTASI P1b — `qty_places` = desimal panjang roll untuk pembulatan take/sisa/induk/anak (bawaan 2 = perilaku lama
    semua pemanggil). Barang Keluar Manual memakai 4 (roll BMM disimpan 4 desimal, mis. 50,292 m): induk + anak = panjang
    asal persis, tanpa susut pembulatan.

    ADAPTASI P1b (tinjauan 1) — `rollback=False`: galat di tengah TIDAK melepas jejak yang sudah dibuat panggilan ini;
    pemanggil yang memegang jejaknya sendiri (Barang Keluar Manual: potongan digabung kembali ke induk, bukan dilepas
    sebagai roll tersendiri seperti `_rollback_reserved`) yang membereskannya. Bawaan `True` = perilaku lama.

    G5-B — bagian roll yang sudah dijanjikan ke pesanan lain ditolak (409 `ROLL_DIJANJIKAN`). `periksa_janji=False` hanya untuk
    mengembalikan roll yang tadinya memang sudah dipegang pesanan ini.

    PP-06 — roll yang disisihkan untuk pelanggan atau pesanan lain ditolak (409 `ROLL_DIPEGANG`); `pelanggan` = pelanggan pesanan yang belum
    tersimpan."""
    from services import hak_roll, pemegang_roll
    berhak = await pemegang_roll.berhak(ref, pelanggan)
    ref_order = ref["id"] if ref.get("type") == "sales_order" else ""
    minta = {ln.get("roll_id") if isinstance(ln, dict) else getattr(ln, "roll_id", None):
             float((ln.get("take_qty") if isinstance(ln, dict) else getattr(ln, "take_qty", 0)) or 0) for ln in roll_lines or []}
    periksa = periksa_janji and await hak_roll.tolak(minta, ref_order)
    reserved: List[Dict[str, Any]] = []
    segments = set()
    mine: List[Dict[str, Any]] = []   # FIX-3b (POT-05) — jejak yang DIBUAT panggilan ini (untuk rollback sempit)
    sisih: Set[str] = set()   # roll yang memang disisihkan untuk dokumen ini: tidak pernah menjadi bagian pesanan lain
    try:
        for line in (roll_lines or []):
            rid = line.get("roll_id") if isinstance(line, dict) else getattr(line, "roll_id", None)
            take_raw = line.get("take_qty") if isinstance(line, dict) else getattr(line, "take_qty", 0)
            if not rid:
                raise HTTPException(status_code=400, detail="roll_id wajib pada pilihan roll.")
            roll = await db.inventory_rolls.find_one({"id": rid}, {"_id": 0})
            if not roll:
                raise HTTPException(status_code=404, detail=f"Roll {rid} tidak ditemukan.")
            if product_id and roll.get("product_id") != product_id:
                raise HTTPException(status_code=400, detail=f"Roll {roll.get('roll_no', rid)} bukan milik produk ini.")
            if _rs.ditahan(roll) or roll.get("status") != "available":   # G3-C — siapa pun yang menahan: tidak masuk pesanan sampai tahanannya lepas
                raise HTTPException(status_code=409, detail=await pemegang_roll.alasan([roll], milik=berhak)
                                    or f"Roll {roll.get('roll_no', rid)} sudah tidak tersedia. Pilih roll lain.")
            if (roll.get("earmarked_for") or {}).get("id") not in (None, "", *berhak):
                await pemegang_roll.tolak([roll], milik=berhak)
            sisih |= {rid} if roll.get("earmarked_for") else set()
            rlen = round(float(roll.get("length_remaining", 0) or 0), qty_places)
            take = round(float(take_raw or 0), qty_places)
            has_rsv = float(roll.get("length_reserved") or 0) > 0
            if ref.get("type") == "sales_order" and (has_rsv or (0 < take < rlen - 0.01)):
                # WM-02 — beli sebagian roll (atau roll yang sudah dipesan sebagian) = reservasi
                # panjang di induk; roll anak lahir saat potong fisik dikonfirmasi.
                free = free_length(roll)
                take = free if take <= 0 else take
                if take > free + 0.01:
                    held_by = _mlk_hold_text(roll) if _mlk_locked(roll) else ""   # FIX-9 — sebut MKO/PR pemegang
                    raise HTTPException(status_code=409 if held_by else 400, detail=(
                        f"Qty roll {roll.get('roll_no', rid)} ({take}) melebihi panjang bebas ({free})"
                        + (f" — {held_by}." if held_by else ".")))
                held = await _reserve_length(roll, take, ref["id"], ref)
                if not held:
                    raise HTTPException(status_code=409, detail=f"Roll {roll.get('roll_no', rid)} keburu diambil transaksi lain.")
                mine.append({"kind": "length", "roll_id": rid, "reservation_id": held["reservation_id"]})
                reserved.append({**held, "length_remaining": take, "pending_cut": True})
                segments.add((roll["product_id"], roll["warehouse_id"], roll["owner_entity_id"]))
                continue
            if has_rsv:
                raise HTTPException(status_code=409, detail=(
                    f"Roll {roll.get('roll_no', rid)} punya panjang yang sudah dipegang ({_mlk_hold_text(roll)}) — "
                    "pilih roll lain atau lepas dulu reservasi/cadangannya." if _mlk_locked(roll) else
                    f"Roll {roll.get('roll_no', rid)} punya reservasi potong yang belum dikonfirmasi."))
            if take <= 0:
                take = rlen  # default: roll utuh
            if take > rlen + 0.01:
                raise HTTPException(status_code=400,
                                    detail=f"Qty roll {roll.get('roll_no', rid)} ({take}) melebihi sisa ({rlen}).")
            if take >= rlen - 0.01:
                updated = await _rs.transition(
                    rid, "reserved", from_="available", reason="roll dipilih untuk dokumen", action="reserve", ref=ref,
                    extra_filter={"length_reserved": NO_LENGTH_RESERVED, "active_movement": None},
                    extra_set={"reserved_ref": ref, "earmarked_for": None}, rebuild=False, return_doc=True, sisihan=berhak)
                if not updated:
                    raise HTTPException(status_code=409, detail=f"Roll {roll.get('roll_no', rid)} keburu diambil transaksi lain.")
                mine.append({"kind": "whole", "roll_id": rid})
                reserved.append(updated)
            else:
                # CUT: kurangi parent + buat child reserved sebesar take (atomic pada parent)
                # ADAPTASI P1b (tinjauan 1) — CAS pada panjang SEPERTI DIBACA: `$set` di bawah menulis sisa dari bacaan itu.
                # Saringan `$gte: take` saja meloloskan dua potong serentak atas bacaan yang sama (50 m dipotong 20 dan 10):
                # induk tertulis 40 atau 30 padahal dua anak lahir — kain bertambah. Bacaan basi → 409 "Coba lagi".
                child = _split_roll_for_ref(roll, take, ref, qty_places)

                async def tulis(r: Dict[str, Any], child=child, take=take, rlen=rlen) -> Optional[Dict[str, Any]]:
                    child.update(harga_roll.foto(r))
                    return await db.inventory_rolls.find_one_and_update(
                        {"id": r["id"], "status": "available", **_rs.boleh_diambil(*berhak), "length_reserved": NO_LENGTH_RESERVED, "active_movement": None,
                         "length_remaining": {"$gte": take, "$eq": r.get("length_remaining")},
                         "length_initial": r.get("length_initial"), **harga_roll.syarat(r)},
                        {"$set": {"length_remaining": round(rlen - take, qty_places),
                                  "length_initial": round(float(r.get("length_initial", rlen)) - take, qty_places),
                                  "updated_at": now_iso()},
                         "$push": {"belah_tertunda": tanda_belah(child, r, str(ref.get("id") or ""))}},   # G7-T
                        projection={"_id": 0}, return_document=ReturnDocument.AFTER)
                upd, roll = await harga_roll.dengan_harga_terbaru(roll, tulis)
                if not upd:
                    raise HTTPException(status_code=409, detail=f"Roll {roll.get('roll_no', rid)} keburu berubah. Coba lagi.")
                child = await insert_child_roll(child, roll)
                mine.append({"kind": "whole", "roll_id": child["id"]})
                reserved.append(child)
            segments.add((roll["product_id"], roll["warehouse_id"], roll["owner_entity_id"]))
        if periksa:
            await _pastikan_bebas([r for r in reserved if r["id"] not in sisih], ref_order)
    except HTTPException:
        # FIX-3b (POT-05) — rollback HANYA reservasi yang dibuat panggilan ini. Dulu `_release_rolls_by_ref_id`
        # melepas SEMUA roll & reservasi potong milik SO (termasuk yang dipertahankan Ganti Roll / alokasi lama).
        if rollback:
            await _rollback_reserved(mine, ref)
        raise
    for p, w, o in segments:
        await rebuild_balance(p, w, o)
    return reserved


async def _pastikan_bebas(diambil: List[Dict[str, Any]], order_id: str = "") -> None:
    """G5-B — 409 bila roll yang baru saja dipegang ternyata memakan bagian yang sudah dijanjikan ke pesanan lain (dua orang
    mengambil pada saat yang sama). Pemanggil melepas lagi yang dipegangnya."""
    from services import hak_roll
    per: Dict[Any, Dict[str, float]] = {}
    for r in diambil:
        per.setdefault((r["product_id"], r["owner_entity_id"]), {})[r["id"]] = float(r["length_remaining"])
    for (pid, pt), isi in per.items():
        if not await hak_roll.masih_boleh(pid, pt, isi, order_id):
            raise HTTPException(status_code=409, detail="Sisa roll ini baru saja dijanjikan ke pesanan lain. Muat ulang lalu pilih lagi.")


async def _rollback_reserved(mine: List[Dict[str, Any]], ref: Dict[str, Any], sisihkan: Optional[Dict[str, Any]] = None) -> None:
    """FIX-3b (POT-05) — kompensasi sempit `reserve_specific_rolls`: roll utuh yang barusan dipesan (CAS ref sama) →
    `available`; reservasi panjang yang barusan dibuat → ditarik per id. Reservasi lain milik dokumen yang sama TIDAK
    disentuh. `sisihkan` (G5-B) = penanda `earmarked_for` yang ditulis bersama lepasnya."""
    segments = set()
    for m in mine:
        if m["kind"] == "length":
            doc = await db.inventory_rolls.find_one_and_update(
                {"id": m["roll_id"], "length_reservations.id": m["reservation_id"]},
                [{"$set": {"length_reservations": {"$filter": {"input": "$length_reservations", "as": "r",
                                                               "cond": {"$ne": ["$$r.id", m["reservation_id"]]}}},
                           "updated_at": now_iso(),
                           **({"earmarked_for": {"$ifNull": ["$earmarked_for", {"$literal": sisihkan}]}} if sisihkan else {})}},
                 _recompute_reserved_stage()],
                projection={"_id": 0, "product_id": 1, "warehouse_id": 1, "owner_entity_id": 1})
        else:
            doc = await _rs.transition(
                m["roll_id"], "available", from_="reserved", reason="pemesanan roll dibatalkan (gagal di tengah)",
                action="reserve_rollback", ref=ref, extra_filter={"reserved_ref.id": ref.get("id")},
                extra_set={"reserved_ref": None, **({"earmarked_for": sisihkan} if sisihkan else {})}, rebuild=False, return_doc=True,
                projection={"_id": 0, "product_id": 1, "warehouse_id": 1, "owner_entity_id": 1})
        if doc:
            segments.add((doc["product_id"], doc["warehouse_id"], doc.get("owner_entity_id")))
    for p, w, o in segments:
        await rebuild_balance(p, w, o)


async def _release_rolls_by_ref_id(ref_id: str) -> float:
    """Lepas semua roll reserved dengan reserved_ref.id == ref_id → available. (rollback umum)"""
    if not ref_id:
        return 0.0
    async for p in db.inventory_rolls.find({"length_reservations.ref.id": ref_id}, {"_id": 0, "id": 1}):
        await db.inventory_rolls.update_one(  # WM-02 — reservasi panjang ikut dilepas
            {"id": p["id"]},
            [{"$set": {"length_reservations": {"$filter": {"input": "$length_reservations", "as": "r",
                                                           "cond": {"$ne": ["$$r.ref.id", ref_id]}}}}},
             _recompute_reserved_stage()])
    # FIX-10 — hanya status yang boleh dilepas (`RELEASABLE_HELD_STATUSES`): roll `in_transit_sales` (sudah di SJ)
    # tidak pernah kembali `available` lewat pelepasan (FIX-3b STM-OUT-1; tabel roll_state menolaknya).
    held = await db.inventory_rolls.find(
        {"reserved_ref.id": ref_id, "status": {"$in": RELEASABLE_HELD_STATUSES}}, {"_id": 0},
    ).to_list(10000)
    segments = set()
    total = 0.0
    for r in held:
        if not await _rs.transition(r["id"], "available", from_=r["status"], reason="reservasi dokumen dibatalkan",
                                    action="release", ref={"type": "", "id": ref_id},
                                    extra_filter={"reserved_ref.id": ref_id}, extra_set={"reserved_ref": None},
                                    rebuild=False):
            continue
        total += float(r.get("length_remaining", 0) or 0)
        segments.add((r["product_id"], r["warehouse_id"], r["owner_entity_id"]))
    for p, w, o in segments:
        await rebuild_balance(p, w, o)
    return round(total, 2)


def allocations_from_reserved_rolls(product_id: str, reserved_rolls: List[Dict[str, Any]],
                                    warehouses: Dict[str, Any], status: str = "allocated") -> List[Dict[str, Any]]:
    """Bangun struktur allocations (per warehouse × owner) dari daftar roll ter-reserve —
    kompatibel dengan output allocate_and_reserve_rolls (dipakai SO line)."""
    groups: Dict[tuple, Dict[str, Any]] = {}
    for r in reserved_rolls:
        key = (r["warehouse_id"], r["owner_entity_id"])
        g = groups.setdefault(key, {"qty": 0.0, "rolls": [], "lots": set(), "dye_lots": set()})
        ln = float(r.get("length_remaining", 0) or 0)
        g["rolls"].append({"roll_id": r["id"], "roll_no": r.get("roll_no"), "lot": r.get("lot"),
                           "dye_lot": r.get("dye_lot") or r.get("lot"), "length": round(ln, 2),
                           **({"pending_cut": True, "reservation_id": r.get("reservation_id")}
                              if r.get("pending_cut") else {})})
        g["lots"].add(r.get("lot"))
        g["dye_lots"].add(r.get("dye_lot") or r.get("lot"))
        g["qty"] += ln
    out = []
    for (wid, owner), info in groups.items():
        wh = warehouses.get(wid, {})
        lots = sorted(x for x in info["lots"] if x)
        dye_lots = sorted(x for x in info["dye_lots"] if x)
        out.append({
            "id": new_id("alloc"), "product_id": product_id, "warehouse_id": wid,
            "warehouse_name": wh.get("name", wid), "warehouse_city": wh.get("city", ""),
            "owner_entity_id": owner, "quantity": round(info["qty"], 2),
            "lot": lots[0] if len(lots) == 1 else None, "lots": lots,
            "dye_lot": dye_lots[0] if len(dye_lots) == 1 else None, "dye_lots": dye_lots,
            "lot_mode": "single" if len(lots) <= 1 else "mixed",
            "allocation_explanation": f"Pilihan roll manual ({len(info['rolls'])} roll) — {status}.",
            "rolls": info["rolls"], "status": status, "selection": "manual_roll",
        })
    return out


async def record_reservation_movements(product_id: str, reserved_rolls: List[Dict[str, Any]],
                                       order_id: str, warehouses: Dict[str, Any]) -> None:
    """Catat movement 'reservation' untuk roll yang dipilih manual (per warehouse×owner)."""
    groups: Dict[tuple, List[Dict[str, Any]]] = {}
    for r in reserved_rolls:
        groups.setdefault((r["warehouse_id"], r["owner_entity_id"]), []).append(r)
    for (wid, owner), rolls_ in groups.items():
        wh = warehouses.get(wid, {})
        qty = round(sum(float(x.get("length_remaining", 0) or 0) for x in rolls_), 2)
        lots = sorted({x.get("lot") for x in rolls_ if x.get("lot")})
        await db.inventory_movements.insert_one({
            "id": new_id("mov"), "product_id": product_id, "warehouse_id": wid,
            "owner_entity_id": owner, "movement_type": "reservation", "quantity": qty,
            "unit": wh.get("unit", "meter"), "lot": lots[0] if lots else "",
            "roll_id": ",".join(x["id"] for x in rolls_), "source_document": order_id,
            "timestamp": now_iso(),
        })



async def compute_roll_reconcile(product_id: str, target_qty: float, selling_entity_id: str = "",
                                 all_entities: bool = False, policy: Optional[Dict[str, Any]] = None,
                                 city: str = "") -> Dict[str, Any]:
    """SALES REVAMP V2 (FASE C2) — Rekonsiliasi roll untuk pesanan per-yard.

    Karena 1 roll = ±90–110 yd, kombinasi roll utuh (FEFO) jarang pas target. Hasilkan opsi:
      - round_up    : set roll utuh terkecil dgn total ≥ target (delta +).
      - round_down  : set roll utuh terbesar dgn total ≤ target (delta −).
      - exact_cut   : round_down (utuh) + POTONG 1 roll agar pas target (opsi terakhir).
      - exact_whole : bila kebetulan ada prefix yang pas (tak perlu rekonsiliasi).
    Bila stok roll < target → feasible=False + opsi take_all (sisanya backorder).

    G1-D — `policy` (aturan toko + kota pilihan; `city` = kota pelanggan) membuat saran memakai urutan roll yang SAMA
    dengan pencadangan. Dulu roll tertua se-PT: lot tercampur untuk toko "wajib satu lot" (pesanannya lalu ditolak) dan
    roll kota lain disarankan walau kota pilihan cukup. Tidak ada satu lot yang cukup → `round_down` = seluruh lot
    terbesar, `take_all` berisi `lot_short` (jumlah tetap; pilihan lotnya ditanya saat checkout).
    """
    data = await list_available_rolls(product_id, selling_entity_id if not all_entities else "",
                                       all_entities=all_entities, sort="fefo", skip=0, limit=0)
    rolls = await _tanpa_draf_perbaikan(data["items"])
    # PP-17 — saran hanya dari yang terhitung Tersedia: kain di bawah grade kodenya dipilih sendiri rollnya, tidak pernah disarankan
    from services.bs_penjualan import di_bawah_kode
    turun = await di_bawah_kode(await db.inventory_rolls.find({"id": {"$in": [r["id"] for r in rolls]}}, {"_id": 0, "id": 1, "product_id": 1, "grade": 1}).to_list(None))
    rolls = [r for r in rolls if r["id"] not in turun]
    for r in rolls:
        r["is_cross_entity"] = bool(selling_entity_id and r.get("owner_entity_id") != selling_entity_id)
    target = round(float(target_qty or 0), 2)
    total_available = round(sum(float(r["length_remaining"]) for r in rolls), 2)
    terhalang = 0.0
    if policy is not None and target > 0:
        plan = _build_allocation_plan(rolls, target, city, await _gudang_alokasi(),
                                      await _lengkapi_lokasi(policy, "", selling_entity_id))
        rolls, terhalang = plan["ordered_rolls"], plan["lot_blocked_qty"]

    def lines(rs, cut=None):
        out = [{"roll_id": r["id"], "take_qty": round(float(r["length_remaining"]), 2)} for r in rs]
        if cut:
            out.append({"roll_id": cut["roll"]["id"], "take_qty": round(cut["take"], 2)})
        return out

    def snap(rs, cut=None):
        out = [{"roll_id": r["id"], "roll_no": r["roll_no"], "length": round(float(r["length_remaining"]), 2),
                "lot": r["lot"], "owner_entity_name": r["owner_entity_name"],
                "is_cross_entity": r.get("is_cross_entity", False), "cut": False} for r in rs]
        if cut:
            cr = cut["roll"]
            out.append({"roll_id": cr["id"], "roll_no": cr["roll_no"], "length": round(cut["take"], 2),
                        "lot": cr["lot"], "owner_entity_name": cr["owner_entity_name"],
                        "is_cross_entity": cr.get("is_cross_entity", False), "cut": True,
                        "roll_full_length": round(float(cr["length_remaining"]), 2)})
        return out

    if target <= 0:
        return {"product_id": product_id, "target_qty": target, "feasible": True,
                "total_available": total_available, "options": {}}

    # akumulasi FEFO sampai >= target
    up_rolls: List[Dict[str, Any]] = []
    cum = 0.0
    for r in rolls:
        up_rolls.append(r)
        cum += float(r["length_remaining"])
        if cum >= target - 0.01:
            break
    sum_up = round(cum, 2)

    options: Dict[str, Any] = {}
    if sum_up < target - 0.01 and terhalang > QTY_EPS:
        options["round_down"] = {"roll_lines": lines(rolls), "snapshot": snap(rolls), "total_qty": sum_up,
                                 "delta": round(sum_up - target, 2), "roll_count": len(rolls)}
        options["take_all"] = {"roll_lines": [], "snapshot": [], "total_qty": target, "delta": 0.0, "roll_count": 0,
                               "backorder_qty": round(max(target - total_available, 0.0), 2),
                               "lot_short": {"largest_lot_qty": sum_up}}
        return {"product_id": product_id, "target_qty": target, "feasible": False,
                "total_available": total_available, "options": options}
    if sum_up < target - 0.01:
        # tak cukup roll utuh untuk menutup target
        options["take_all"] = {"roll_lines": lines(rolls), "snapshot": snap(rolls),
                               "total_qty": total_available, "delta": round(total_available - target, 2),
                               "roll_count": len(rolls), "backorder_qty": round(target - total_available, 2)}
        return {"product_id": product_id, "target_qty": target, "feasible": False,
                "total_available": total_available, "options": options}

    options["round_up"] = {"roll_lines": lines(up_rolls), "snapshot": snap(up_rolls),
                           "total_qty": sum_up, "delta": round(sum_up - target, 2), "roll_count": len(up_rolls)}
    if abs(sum_up - target) < 0.01:
        options["exact_whole"] = options["round_up"]
        return {"product_id": product_id, "target_qty": target, "feasible": True,
                "total_available": total_available, "options": options}

    # L02 LN-021-T01 — turun = set utuh TERBESAR ≤ target: buang roll terpendek yang cukup
    # (panjang ≥ kelebihan), bukan selalu roll FEFO terakhir.
    excess = sum_up - target
    last = min((r for r in up_rolls if float(r["length_remaining"]) >= excess - 0.01),
               key=lambda r: float(r["length_remaining"]), default=up_rolls[-1])
    down_rolls = [r for r in up_rolls if r is not last]
    sum_down = round(sum_up - float(last["length_remaining"]), 2)
    options["round_down"] = {"roll_lines": lines(down_rolls), "snapshot": snap(down_rolls),
                             "total_qty": sum_down, "delta": round(sum_down - target, 2), "roll_count": len(down_rolls)}
    cut_take = round(target - sum_down, 2)
    if 0.01 < cut_take < float(last["length_remaining"]) - 0.01:
        options["exact_cut"] = {"roll_lines": lines(down_rolls, {"roll": last, "take": cut_take}),
                                "snapshot": snap(down_rolls, {"roll": last, "take": cut_take}),
                                "total_qty": target, "delta": 0.0, "roll_count": len(down_rolls) + 1,
                                "cut_qty": cut_take, "cut_roll_no": last["roll_no"]}
    return {"product_id": product_id, "target_qty": target, "feasible": True,
            "total_available": total_available, "options": options}
