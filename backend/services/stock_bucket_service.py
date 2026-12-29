"""F2 — Multi-bucket Stock: operasi WIP & Hold (Pending SO) + papan bucket.

ADDITIVE di atas engine roll-as-SSOT (roll_service). Bucket WIP & Hold sudah
didukung rebuild_balance (status roll 'wip'/'hold' → wip_qty/hold_qty). Service ini
menambah OPERASI transisi roll (FEFO + split) + papan ringkasan per produk.
PP-06 (keputusan pemilik A04, 28 Des 2026) — menahan dan memproses menurut jumlah sudah ditutup: ia membelah roll yang kainnya masih utuh, dan
tombol Selesainya mengembalikan roll yang masih di bengkel ke stok jual. Menahan = per roll (`roll_hold_service`), mengerjakan = dokumen
Perbaikan atau perintah kerja. Sisa cara lama dilepas dari kartu rollnya (`roll_hold_service.release_roll`).

Catatan ATP: hold & wip = bucket FISIK (masuk on_hand) tapi BUKAN available →
otomatis keluar dari ATP (atp = available + incoming). SSOT-safe (tanpa $inc balance).
"""
from typing import Any, Dict, List, Optional
from datetime import datetime, timezone, timedelta

from fastapi import HTTPException
from db import db
from core_utils import now_iso, new_id
from services import harga_roll
from services.roll_service import insert_child_roll, rebuild_balance, tanda_belah
from services.book_date import hari_ini, tanggal_buku
from services import roll_state as _rs   # FIX-10 (SSOT-1) — satu penulis status roll

# F2b — horizon default ATP future-aware (hari). Incoming dengan ETA dalam horizon
# dihitung sebagai "janji aman"; di luar horizon ditampilkan tapi tak menambah ATP.
from services.atp_policy import ATP_HORIZON_DAYS as DEFAULT_ATP_HORIZON_DAYS, ACTIVE_BACKORDER_STATUSES  # KN-D11
from services.roll_service import OPEN_PO_STATUSES  # KN-A11 — satu definisi bersama

# Bucket yang ditampilkan di papan (urutan tampil)
BOARD_BUCKETS = [
    "available_qty", "reserved_qty", "committed_qty", "picked_qty", "packed_qty",
    "hold_qty", "wip_qty", "subcon_qty", "quarantine_qty", "blocked_qty", "damaged_qty",
    "in_transit_inbound_qty", "in_transit_transfer_qty", "in_transit_intercompany_qty",
    "in_transit_sales_qty",
]
DERIVED = ["on_hand_qty", "in_transit_qty", "incoming_qty", "on_order_qty", "owned_qty", "atp_qty"]


def _fefo_sort(rolls: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    return sorted(rolls, key=lambda r: (r.get("created_at", ""), -float(r.get("length_remaining", 0) or 0)))


def _own_lock_split(roll: Dict[str, Any], own_ids: List[str], take: float) -> Optional[List[Dict[str, Any]]]:
    """FIX-9 — `length_reservations` baru sesudah `take` dikirim dari roll yang dikunci cadangan SENDIRI: kunci sendiri
    dikurangi sebanyak yang dikirim (kunci lain tidak disentuh). None = roll tanpa kunci sendiri."""
    from services import makloon_roll_lock as _mlk
    if not own_ids or not _mlk.roll_locks(roll, own_ids):
        return None
    left = round(float(take), 2)
    new: List[Dict[str, Any]] = []
    for x in roll.get("length_reservations") or []:
        if left > 0 and _mlk.is_lock(x) and (x.get("ref") or {}).get("id") in own_ids:
            q = round(float(x.get("qty") or 0), 2)
            cut = min(q, left)
            left = round(left - cut, 2)
            if q - cut > _mlk.LOCK_EPS:
                new.append({**x, "qty": round(q - cut, 2)})
            continue
        new.append(x)
    return new


async def move_rolls_by_qty(product_id: str, warehouse_id: str, owner_entity_id: str,
                            qty: float, from_status: str, to_status: str,
                            ref: Optional[Dict[str, Any]] = None,
                            movement_type: str = "bucket_move",
                            own_lock_ids: Optional[List[str]] = None) -> Dict[str, Any]:
    """Pindahkan `qty` roll product×warehouse×owner dari from_status → to_status (FEFO, split).

    FIX-9 (B3a SSOT-4) — roll yang panjangnya DIPEGANG reservasi lain (kunci cadangan makloon, reservasi potong SO)
    tidak dipakai: dulu tahan/WIP/issue-jumlah ikut memindah roll ber-reservasi (panjang yang sudah dijanjikan hilang ke
    ember lain). `own_lock_ids` = cadangan makloon milik dokumen ini (issue MKO): roll yang dikuncinya DIPAKAI DULU dan
    kuncinya dilepas di tulisan CAS yang sama dengan perpindahan roll.

    G5-B — barang yang sudah tiba untuk pesanan yang menunggu (`hak_roll`) dilewati: yang seluruhnya bebas dipakai dulu, lalu
    bagian yang masih bebas dari roll yang sebagian dijanjikan. Tidak cukup → 409 yang menyebut pesanannya."""
    from services import hak_roll, makloon_roll_lock as _mlk
    own = list(own_lock_ids or [])
    qty = round(float(qty), 2)
    if qty <= 0:
        raise HTTPException(status_code=400, detail="Qty harus lebih dari 0")
    bebas = _rs.BEBAS if from_status == "available" else {}   # G3-C, PP-06 — yang ditahan atau disisihkan siapa pun tidak diambil
    found = await db.inventory_rolls.find(
        {"product_id": product_id, "warehouse_id": warehouse_id, "owner_entity_id": owner_entity_id,
         "status": from_status, **bebas, "length_remaining": {"$gt": 0}}, {"_id": 0}).to_list(None)
    rolls = [r for r in found if _mlk.foreign_reserved(r, own) <= 0.001]
    held = [r for r in found if _mlk.foreign_reserved(r, own) > 0.001]
    mine = [r for r in rolls if own and _mlk.roll_locks(r, own)]
    hak = await hak_roll.hitung([product_id], owner_entity_id) if from_status == "available" else hak_roll.Hak()
    boleh = {r["id"]: round(float(r["length_remaining"]) - hak.lain(r["id"]), 4) for r in rolls}
    dijanjikan = [r for r in rolls if hak.lain(r["id"]) > 0.01]
    rolls = _fefo_sort(mine) + _fefo_sort([r for r in rolls if r not in mine and r not in dijanjikan]) \
        + _fefo_sort([r for r in dijanjikan if r not in mine])
    total = sum(boleh.values())
    if total + 0.01 < qty and dijanjikan and sum(float(r["length_remaining"]) for r in rolls) + 0.01 >= qty:
        raise hak_roll.galat_jumlah(hak, [r["id"] for r in dijanjikan], total, qty, dijanjikan[0].get("unit") or "")
    if total + 0.01 < qty:
        why = "; ".join(f"{r.get('roll_no') or r['id']}: {_mlk.hold_text(r)}" for r in held[:3])
        raise HTTPException(
            status_code=409,
            detail=f"Stok '{from_status}' tidak cukup (tersedia {round(total,2)} dari {qty})."
                   + (f" Roll yang panjangnya dipegang dokumen lain tidak dipakai — {why}." if why else ""))
    remaining = qty
    moved: List[Dict[str, Any]] = []
    conflicts = 0
    for roll in rolls:
        if remaining <= 0.01:
            break
        rlen, ambil = float(roll["length_remaining"]), min(boleh[roll["id"]], remaining)
        if ambil <= 0.01:
            continue
        # R-4 — CAS: prasyarat status + sisa panjang; roll yang sudah dipindah/dipotong
        # proses lain TIDAK dipindah dua kali, melainkan dilewati (FEFO lanjut ke roll berikut).
        # FIX-9 — + isi reservasi panjang yang dibaca (tidak ada reservasi baru menyelinap; kunci sendiri dilepas).
        cas = {"id": roll["id"], "status": from_status, "length_remaining": roll["length_remaining"],
               "length_reservations": roll.get("length_reservations") or []} if roll.get("length_reservations") \
            else {"id": roll["id"], "status": from_status, "length_remaining": roll["length_remaining"],
                  "length_reserved": {"$not": {"$gt": 0}}}
        cas.update(bebas)
        if rlen <= ambil + 0.01:
            unlock = {"length_reservations": [], "length_reserved": 0} if roll.get("length_reservations") else {}
            if not await _rs.transition(roll["id"], to_status, from_=from_status, reason=f"pindah ember ({movement_type})",
                                        action=movement_type, ref=ref,
                                        extra_filter={k: v for k, v in cas.items() if k not in ("id", "status")},
                                        extra_set={"bucket_ref": ref, **unlock}, rebuild=False):   # saldo di bawah
                conflicts += 1
                continue
            mid, mlen = roll["id"], rlen
        else:
            ambil = round(ambil, 2)
            new_rsv = _own_lock_split(roll, own, ambil)
            unlock = {} if new_rsv is None else {
                "length_reservations": new_rsv,
                "length_reserved": round(sum(float(x.get("qty") or 0) for x in new_rsv), 2)}
            baru = {"id": new_id("roll"), "length_initial": ambil, "length_remaining": ambil, "status": to_status,
                    "bucket_ref": ref, "is_remnant": False, "created_at": now_iso(), "updated_at": now_iso()}

            async def tulis(r: Dict[str, Any], cas=cas, baru=baru, unlock=unlock, sisa=round(rlen - ambil, 2), ambil=ambil) -> int:
                return (await db.inventory_rolls.update_one(
                    {**cas, **harga_roll.syarat(r)},
                    {"$set": {"length_remaining": sisa, "length_initial": round(float(r["length_initial"]) - ambil, 2),
                              "updated_at": now_iso(), **unlock},
                     "$push": {"belah_tertunda": tanda_belah({**r, **baru}, r, (ref or {}).get("id") or "")}})).matched_count   # G7-T
            pindah, roll = await harga_roll.dengan_harga_terbaru(roll, tulis)
            child = {**{k: v for k, v in roll.items() if k != "_id"}, **baru}
            if not pindah:
                conflicts += 1
                continue
            child = await insert_child_roll(child, roll)
            mid, mlen = child["id"], ambil
        moved.append({"roll_id": mid, "lot": roll.get("lot", ""), "length": round(mlen, 2),
                      "unit": roll.get("unit", "meter")})
        await db.inventory_movements.insert_one({
            "id": new_id("mov"), "product_id": product_id, "warehouse_id": warehouse_id,
            "owner_entity_id": owner_entity_id, "movement_type": movement_type,
            "quantity": round(mlen, 2), "unit": roll.get("unit", "meter"),
            "lot": roll.get("lot", ""), "roll_id": mid,
 # FASE U — satu baris mutasi menunjuk SATU roll fisik.
 "qty_rolls": (1 if mid else None),
            "source_document": (ref or {}).get("id", to_status), "timestamp": now_iso()})
        remaining -= mlen
    await rebuild_balance(product_id, warehouse_id, owner_entity_id)
    # G5-B — orang lain bisa mengambil sisanya pada saat yang sama, sehingga yang tadi bebas kini bagian pesanan.
    termakan = bool(hak.bagian) and not await hak_roll.masih_boleh(
        product_id, owner_entity_id, {m["roll_id"]: m["length"] for m in moved})
    if (remaining > 0.01 and conflicts) or termakan:
        # Kompensasi: roll yang sudah terpindah dikembalikan agar tidak ada hold/WIP setengah jadi.
        if moved and (ref or {}).get("id"):
            await move_rolls_by_ref(ref["id"], from_status, movement_type=f"{movement_type}_rollback",
                                    roll_ids=[m["roll_id"] for m in moved])
        raise HTTPException(
            status_code=409,
            detail=(f"Stok '{from_status}' berubah di proses lain ({conflicts} roll terlewati). Muat ulang lalu coba lagi."
                    if not termakan else "Stok barang ini baru saja diambil orang lain dan sisanya untuk pesanan yang menunggu. "
                                         "Muat ulang lalu coba lagi."))
    return {"moved": round(qty - max(remaining, 0), 2), "rolls": moved, "conflicts": conflicts}


TERMINAL_ROLL_STATUSES = ("consumed", "delivered", "cancelled", "sold")
"""FIX-3b (B2b MKO-03) — roll yang SUDAH habis/keluar tidak pernah "dikembalikan" lewat referensi bucket: dulu roll
`consumed` (dicatat susut/terkonsumsi di mitra, `bucket_ref` masih menempel) hidup lagi `available` panjang 0 saat
retur bahan makloon "semua"."""


async def move_rolls_by_ref(ref_id: str, to_status: str,
                            movement_type: str = "bucket_move",
                            roll_ids: Optional[List[str]] = None,
                            from_statuses: Optional[List[str]] = None) -> Dict[str, Any]:
    """Kembalikan roll dengan bucket_ref.id == ref_id (opsional hanya `roll_ids`) ke `to_status`.
    FIX-3b (MKO-03) — hanya roll HIDUP (bukan `TERMINAL_ROLL_STATUSES`) dan, bila diberikan, berstatus `from_statuses`."""
    q: Dict[str, Any] = {"bucket_ref.id": ref_id,
                         "status": {"$in": list(from_statuses)} if from_statuses
                         else {"$nin": list(TERMINAL_ROLL_STATUSES)}}
    if roll_ids is not None:
        q["id"] = {"$in": list(roll_ids)}
    rolls = await db.inventory_rolls.find(q, {"_id": 0}).to_list(None)
    if not rolls:
        raise HTTPException(status_code=404, detail="Tidak ada roll untuk referensi ini")
    segments = set()
    total = 0.0
    moved_ids: List[str] = []
    for r in rolls:
        if not await _rs.transition(r["id"], to_status, from_=r["status"],   # FIX-3b — CAS status (FIX-10: roll_state)
                                    reason=f"keluar dari ember ({movement_type})", action=movement_type,
                                    ref={"type": (r.get("bucket_ref") or {}).get("type") or "bucket", "id": ref_id},
                                    extra_filter={"bucket_ref.id": ref_id}, extra_set={"bucket_ref": None},
                                    rebuild=False):   # saldo segmen di bawah
            continue
        moved_ids.append(r["id"])
        qty = float(r.get("length_remaining", 0) or 0)
        total += qty
        segments.add((r["product_id"], r["warehouse_id"], r["owner_entity_id"]))
        await db.inventory_movements.insert_one({
            "id": new_id("mov"), "product_id": r["product_id"], "warehouse_id": r["warehouse_id"],
            "owner_entity_id": r["owner_entity_id"], "movement_type": movement_type,
            "quantity": round(qty, 2), "unit": r.get("unit", "meter"), "lot": r.get("lot", ""),
            "roll_id": r["id"],
            # FASE U — satu baris mutasi menunjuk SATU roll fisik.
            "qty_rolls": (1 if r["id"] else None), "source_document": ref_id, "timestamp": now_iso()})
    for p, w, o in segments:
        await rebuild_balance(p, w, o)
    if to_status == "available":   # G5-B — bebas lagi: ditawarkan ke pesanan yang menunggu
        from services import hak_roll
        await hak_roll.sesudah_fakta({"product_id": p, "owner_entity_id": o} for p, _, o in segments)
    return {"released": round(total, 2), "rolls": len(moved_ids), "roll_ids": moved_ids, "ref_id": ref_id}


async def split_off_from_ref(ref_id: str, roll_id: str, take: float, to_status: str = "available",
                             movement_type: str = "bucket_move", keep_in_bucket: bool = False, child_id: str = "") -> Optional[Dict[str, Any]]:
    """L04 — keluarkan SEBAGIAN panjang satu roll dari bucket `ref_id` sebagai roll anak beridentitas sendiri.
    Induk tetap di bucket (sisa). Atomik: guard panjang induk; gagal guard → None. `child_id` (G7-T3) = id anak yang sudah
    ditetapkan rencananya: `keluar_dari_ember` mengenali potongan yang telanjur lahir."""
    from pymongo import ReturnDocument
    take = round(float(take), 2)
    before = await db.inventory_rolls.find_one({"id": roll_id, "bucket_ref.id": ref_id}, {"_id": 0})
    if not before or take <= 0 or take >= float(before.get("length_remaining") or 0) - 0.01:
        return None
    child = {k: v for k, v in before.items() if k != "_id"}
    child.update({"id": child_id or new_id("roll"), "length_initial": take, "length_remaining": take,
                  "status": before.get("status") if keep_in_bucket else to_status,
                  "bucket_ref": before.get("bucket_ref") if keep_in_bucket else None,
                  "split_from_roll_id": roll_id, "is_remnant": False,
                  "created_at": now_iso(), "updated_at": now_iso()})

    async def tulis(r: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        child.update(harga_roll.foto(r))
        return await db.inventory_rolls.find_one_and_update(
            {"id": roll_id, "bucket_ref.id": ref_id, "length_remaining": {"$gt": take + 0.01}, **harga_roll.syarat(r)},
            [{"$set": {"length_remaining": {"$round": [{"$subtract": ["$length_remaining", take]}, 2]},
                       "length_initial": {"$round": [{"$subtract": ["$length_initial", take]}, 2]},
                       "belah_tertunda": {"$concatArrays": [{"$ifNull": ["$belah_tertunda", []]},   # G7-T
                                                            {"$literal": [tanda_belah(child, r, ref_id)]}]},
                       "updated_at": now_iso()}}],
            projection={"_id": 0}, return_document=ReturnDocument.AFTER)
    parent, before = await harga_roll.dengan_harga_terbaru(before, tulis)
    if not parent:
        return None
    child = await insert_child_roll(child, before)
    await db.inventory_movements.insert_one({
        "id": new_id("mov"), "product_id": child["product_id"], "warehouse_id": child["warehouse_id"],
        "owner_entity_id": child["owner_entity_id"], "movement_type": movement_type, "quantity": take,
        "unit": child.get("unit", "meter"), "lot": child.get("lot", ""), "roll_id": child["id"],
        "parent_roll_id": roll_id, "qty_rolls": 1, "source_document": ref_id, "timestamp": now_iso()})
    await rebuild_balance(child["product_id"], child["warehouse_id"], child["owner_entity_id"])
    if child["status"] == "available":
        from services import hak_roll
        await hak_roll.sesudah_fakta([child])
    return child


# ── M2 (Makloon/Subcon) — WIP-at-vendor bucket ───────────────────────────────

async def _value_of_moved(moved: List[Dict[str, Any]]) -> float:
    """Nilai (WAC) total dari roll yang baru dipindah = Σ length × unit_cost roll.
    Dibaca dari roll aktual agar posting GL PERSIS = perubahan subledger (anti-drift)."""
    ids = [m.get("roll_id") for m in moved if m.get("roll_id")]
    if not ids:
        return 0.0
    rolls = await db.inventory_rolls.find({"id": {"$in": ids}}, {"_id": 0}).to_list(None)
    total = 0.0
    for r in rolls:
        uc = float(r.get("unit_cost") or r.get("base_unit_cost") or 0)
        total += float(r.get("length_remaining", 0) or 0) * uc
    return round(total, 2)


async def issue_to_subcon(product_id: str, warehouse_id: str, owner_entity_id: str,
                          qty: float, ref: Dict[str, Any], own_lock_ids: Optional[List[str]] = None) -> Dict[str, Any]:
    """Keluarkan bahan milik KN ke mitra makloon: roll `available` → `subcon`.
    Fisik pindah ke vendor namun tetap OWNED (on_hand/owned), keluar dari ATP.
    Mengembalikan qty dipindah + NILAI WAC (untuk posting GL Dr WIP/Cr Persediaan).
    FIX-9 — `own_lock_ids` = cadangan makloon MKO ini: roll yang dikuncinya dipakai dulu & kuncinya dilepas."""
    res = await move_rolls_by_qty(
        product_id, warehouse_id, owner_entity_id, qty, "available", "subcon",
        ref, movement_type="subcon_issue", own_lock_ids=own_lock_ids)
    res["value"] = await _value_of_moved(res.get("rolls", []))
    return res


async def _lengkapi_mutasi(r: Dict[str, Any], ref_id: str, movement_type: str, qty: float, induk: str = "") -> None:
    """G7-T — baris mutasi satu roll yang prosesnya mati sesudah rollnya pindah; yang sudah tertulis tidak digandakan."""
    kunci = {"roll_id": r["id"], "movement_type": movement_type, "source_document": ref_id}
    if not await db.inventory_movements.find_one(kunci, {"_id": 1}):
        await db.inventory_movements.insert_one({
            **kunci, "id": new_id("mov"), "product_id": r["product_id"], "warehouse_id": r["warehouse_id"],
            "owner_entity_id": r["owner_entity_id"], "quantity": round(qty, 2), "unit": r.get("unit", "meter"),
            "lot": r.get("lot", ""), "lot_id": r.get("lot_id", ""), "qty_rolls": 1, "timestamp": now_iso(),
            **({"parent_roll_id": induk} if induk else {})})


async def keluar_dari_ember(ref_id: str, movement_type: str, rencana: List[Dict[str, Any]]) -> List[str]:
    """G7-T3 — pasangan `pindahan_tertinggal` untuk roll yang KELUAR: `rencana` = `[{id, qty}]` milik proses yang mati di tengah.
    Potongan yang tertunda dilahirkan, mutasi yang belum tertulis dilengkapi, saldonya dihitung ulang. → id yang sudah keluar."""
    from services import hak_roll
    from services.roll_service import lanjutkan_belah
    await lanjutkan_belah(ref_id)
    qty, keluar = {x["id"]: float(x["qty"]) for x in rencana}, []
    for r in await db.inventory_rolls.find({"id": {"$in": list(qty)}}, {"_id": 0}).to_list(None):
        lewat = any(h.get("action") == movement_type and h.get("ref_id") == ref_id for h in r.get("status_history") or [])
        potongan = r.get("split_from_roll_id") and (r.get("bucket_ref") or {}).get("id") != ref_id
        if lewat or potongan:
            await _lengkapi_mutasi(r, ref_id, movement_type, qty[r["id"]], "" if lewat else r["split_from_roll_id"])
            keluar.append(r)
    for p, w, o in {(r["product_id"], r["warehouse_id"], r["owner_entity_id"]) for r in keluar}:
        await rebuild_balance(p, w, o)
    await hak_roll.sesudah_fakta([r for r in keluar if r["status"] != "consumed"])
    return [r["id"] for r in keluar]


async def potong_di_mitra(ref_id: str, potongan: List[Dict[str, Any]], *, lanjut: bool = False) -> None:
    """G7-T3 — susut sebagian panjang: potongannya (`{roll_id, id, qty}`, idnya dari rencana) lahir di mitra. Aman diulang."""
    if lanjut and potongan:
        from services.roll_service import lanjutkan_belah
        await lanjutkan_belah(ref_id)
    for c in potongan:
        anak = await db.inventory_rolls.find_one({"id": c["id"]}, {"_id": 0}) if lanjut else None
        if anak:
            await _lengkapi_mutasi(anak, ref_id, "subcon_split", c["qty"], c["roll_id"])
            await rebuild_balance(anak["product_id"], anak["warehouse_id"], anak["owner_entity_id"])
        elif not await split_off_from_ref(ref_id, c["roll_id"], c["qty"], movement_type="subcon_split", keep_in_bucket=True, child_id=c["id"]):
            raise HTTPException(status_code=409, detail="Roll berubah bersamaan. Muat ulang lalu coba lagi.")


async def pindahan_tertinggal(ref: Dict[str, Any], status: str, movement_type: str) -> List[Dict[str, Any]]:
    """G7-T — pindahan ber-`ref` yang prosesnya mati di tengah: potongan yang tertunda dilahirkan, mutasi yang belum
    tertulis dilengkapi, saldo dihitung ulang. → roll yang sudah pindah (bentuk `rolls` kedua pemindah di atas)."""
    from services.roll_service import lanjutkan_belah
    await lanjutkan_belah(ref["id"])
    out, segmen = [], set()
    for r in await db.inventory_rolls.find({"bucket_ref.id": ref["id"], "status": status}, {"_id": 0}).to_list(10000):
        panjang = round(float(r.get("length_remaining") or 0), 2)
        await _lengkapi_mutasi(r, ref["id"], movement_type, panjang)
        segmen.add((r["product_id"], r["warehouse_id"], r["owner_entity_id"]))
        out.append({"roll_id": r["id"], "roll_no": r.get("roll_no", ""), "lot": r.get("lot", ""), "length": panjang,
                    "unit": r.get("unit", "meter")})
    for p, w, o in segmen:
        await rebuild_balance(p, w, o)
    return out


async def move_specific_rolls(rolls: List[Dict[str, Any]], from_status: str, to_status: str,
                              ref: Dict[str, Any], movement_type: str = "bucket_move",
                              own_lock_ids: Optional[List[str]] = None) -> Dict[str, Any]:
    """Pindahkan roll TERTENTU (utuh, tanpa belah) from_status → to_status, `bucket_ref` = ref.

    Pasangan `move_rolls_by_qty` untuk jalur pilih/pindai roll. CAS per roll (status + sisa panjang + bebas
    pegangan); satu roll kalah balapan → yang sudah pindah DIKEMBALIKAN (semua atau tidak sama sekali) lalu 409
    menyebut nomor rollnya. Mutasi baru ditulis sesudah semua roll pindah (tak ada mutasi rollback)."""
    moved: List[Dict[str, Any]] = []
    from services import hak_roll, makloon_roll_lock as _mlk
    own = list(own_lock_ids or [])
    # G5-B — roll yang sudah dijanjikan ke pesanan tidak dipindah; yang dikunci dokumen ini sendiri sudah miliknya.
    milik_janji = await hak_roll.tolak({r["id"]: 0 for r in rolls}) if from_status == "available" else {}

    async def kembalikan() -> None:
        for m in moved:
            back = {"length_reservations": m["length_reservations"], "length_reserved": m.get("length_reserved") or 0} \
                if m.get("length_reservations") and own and _mlk.roll_locks(m, own) else {}
            await _rs.transition(m["id"], from_status, from_=to_status, action=f"{movement_type}_rollback",
                                 reason="pindah ember dibatalkan — roll lain berubah bersamaan", ref=ref,
                                 extra_filter={"bucket_ref.id": ref.get("id")},
                                 extra_set={"bucket_ref": None, **back}, rebuild=False)

    for r in rolls:
        cas = {"id": r["id"], "status": from_status, "length_remaining": r["length_remaining"],
               "reserved_ref": {"$in": [None, ""]}, "length_reserved": {"$not": {"$gt": 0}},
               "active_movement": None, "repair_open": {"$in": [None, ""]}, **(_rs.BEBAS if from_status == "available" else {})}
        unlock: Dict[str, Any] = {}
        if own and _mlk.roll_locks(r, own) and _mlk.foreign_reserved(r, own) <= 0.001:
            # FIX-9 — roll dikunci cadangan MKO ini sendiri: boleh dikirim; kunci dilepas di tulisan CAS yang sama.
            cas.pop("length_reserved")
            cas["length_reservations"] = r.get("length_reservations") or []
            unlock = {"length_reservations": [], "length_reserved": 0}
        ok = await _rs.transition(r["id"], to_status, from_=from_status, reason=f"pindah ember ({movement_type})",
                                  action=movement_type, ref=ref,
                                  extra_filter={k: v for k, v in cas.items() if k not in ("id", "status")},
                                  extra_set={"bucket_ref": ref, **unlock}, rebuild=False)   # saldo di bawah
        if not ok:
            await kembalikan()
            raise HTTPException(status_code=409, detail=(
                f"Roll {r.get('roll_no') or r['id']} berubah di proses lain (dipesan/dipindah/dipotong) — "
                "muat ulang daftar roll lalu pilih lagi."))
        moved.append(r)
    for pid, pt in dict.fromkeys((r["product_id"], r["owner_entity_id"]) for r in moved if r["id"] in milik_janji):
        if not await hak_roll.masih_boleh(pid, pt, {r["id"]: float(r["length_remaining"]) for r in moved if r["product_id"] == pid}):
            await kembalikan()
            raise HTTPException(status_code=409, detail=(
                "Roll ini baru saja menjadi bagian pesanan yang menunggu. Muat ulang daftar roll lalu pilih lagi."))
    segments = set()
    out: List[Dict[str, Any]] = []
    for r in moved:
        qty = round(float(r.get("length_remaining") or 0), 2)
        segments.add((r["product_id"], r["warehouse_id"], r["owner_entity_id"]))
        out.append({"roll_id": r["id"], "roll_no": r.get("roll_no", ""), "lot": r.get("lot", ""),
                    "length": qty, "unit": r.get("unit", "meter")})
        await db.inventory_movements.insert_one({
            "id": new_id("mov"), "product_id": r["product_id"], "warehouse_id": r["warehouse_id"],
            "owner_entity_id": r["owner_entity_id"], "movement_type": movement_type,
            "quantity": qty, "unit": r.get("unit", "meter"), "lot": r.get("lot", ""), "roll_id": r["id"],
            # FASE U — satu baris mutasi menunjuk SATU roll fisik.
            "qty_rolls": 1, "source_document": ref.get("id", to_status), "timestamp": now_iso()})
    for p, w, o in segments:
        await rebuild_balance(p, w, o)
    return {"moved": round(sum(x["length"] for x in out), 2), "rolls": out, "conflicts": 0}


async def issue_rolls_to_subcon(rolls: List[Dict[str, Any]], ref: Dict[str, Any],
                                own_lock_ids: Optional[List[str]] = None) -> Dict[str, Any]:
    """Issue PER ROLL ke mitra makloon: roll terpilih `available` → `subcon` (bentuk hasil = `issue_to_subcon`).
    FIX-9 — roll yang dikunci cadangan MKO ini (`own_lock_ids`) boleh dikirim; kuncinya dilepas atomik."""
    res = await move_specific_rolls(rolls, "available", "subcon", ref, movement_type="subcon_issue",
                                    own_lock_ids=own_lock_ids)
    res["value"] = await _value_of_moved(res.get("rolls", []))
    return res


async def consume_subcon_by_ref(ref_id: str, movement_type: str = "subcon_consume",
                                roll_ids: Optional[List[str]] = None) -> Dict[str, Any]:
    """Konsumsi (retire) semua roll `subcon` dengan bucket_ref.id == ref_id.
    Bahan bertransformasi jadi output → roll input di-retire (status 'consumed',
    length 0) sehingga hilang dari semua bucket. Kembalikan qty & nilai terkonsumsi."""
    q: Dict[str, Any] = {"bucket_ref.id": ref_id, "status": "subcon"}
    if roll_ids is not None:
        q["id"] = {"$in": list(roll_ids)}   # L01 — susut/hilang di mitra per roll
    found = await db.inventory_rolls.find(q, {"_id": 0}).to_list(None)
    segments = set()
    total_qty = 0.0
    total_val = 0.0
    rolls = []
    for r in found:
        if not await _rs.transition(r["id"], "consumed", from_="subcon", reason=f"bahan makloon terpakai ({movement_type})",
                                    action=movement_type, ref={"type": "makloon", "id": ref_id},
                                    extra_filter={"bucket_ref.id": ref_id},
                                    extra_set={"length_remaining": 0.0, "consumed_ref": ref_id},
                                    rebuild=False):   # saldo segmen di bawah
            continue
        rolls.append(r)
        qty = float(r.get("length_remaining", 0) or 0)
        uc = float(r.get("unit_cost") or r.get("base_unit_cost") or 0)
        total_qty += qty
        total_val += qty * uc
        segments.add((r["product_id"], r["warehouse_id"], r["owner_entity_id"]))
        await db.inventory_movements.insert_one({
            "id": new_id("mov"), "product_id": r["product_id"], "warehouse_id": r["warehouse_id"],
            "owner_entity_id": r["owner_entity_id"], "movement_type": movement_type,
            "quantity": round(qty, 2), "unit": r.get("unit", "meter"), "lot": r.get("lot", ""),
            "lot_id": r.get("lot_id", ""),
            "roll_id": r["id"],
            # FASE U — satu baris mutasi menunjuk SATU roll fisik.
            "qty_rolls": (1 if r["id"] else None), "source_document": ref_id, "timestamp": now_iso()})
    for p, w, o in segments:
        await rebuild_balance(p, w, o)
    return {"consumed_qty": round(total_qty, 2), "consumed_value": round(total_val, 2),
            "roll_count": len(rolls), "ref_id": ref_id, "roll_ids": [r["id"] for r in rolls],
            # FASE C — lot bahan yang dikonsumsi → dipakai sebagai INDUK lot output
            "lot_ids": sorted({r.get("lot_id") for r in rolls if r.get("lot_id")})}


async def subcon_qty_by_ref(ref_id: str) -> float:
    """Total qty roll subcon aktif untuk sebuah referensi (mko/step)."""
    rolls = await db.inventory_rolls.find(
        {"bucket_ref.id": ref_id, "status": "subcon"},
        {"_id": 0, "length_remaining": 1}).to_list(None)
    return round(sum(float(r.get("length_remaining", 0) or 0) for r in rolls), 2)


# ── Papan bucket & daftar hold/wip ───────────────────────────────────────────

async def _enrich_maps(rows: List[Dict[str, Any]]):
    """Gudang, barang, dan PT untuk menamai `rows` (hanya barang yang disebut di sana)."""
    from services.muat_data import produk_untuk
    warehouses = {w["id"]: w for w in await db.warehouses.find({}, {"_id": 0}).to_list(100)}
    products = await produk_untuk((r.get("product_id") for r in rows), ("sku", "name", "category", "base_unit"))
    entities = {e["id"]: e for e in await db.business_entities.find({}, {"_id": 0}).to_list(100)}
    return warehouses, products, entities


async def bucket_board(scope: Dict[str, Any], product_id: Optional[str] = None) -> List[Dict[str, Any]]:
    """Ringkasan multi-bucket per PRODUK (rollup) + breakdown per gudang. Ter-scope owner."""
    q = dict(scope or {})
    if product_id:
        q["product_id"] = product_id
    balances = await db.inventory_balances.find(q, {"_id": 0}).to_list(None)   # FIX-2 — tanpa batas 5.000 senyap
    warehouses, products, entities = await _enrich_maps(balances)
    # FIX-2 (B3a SSOT-4, B1 UI-40) — "Tersedia"/ATP menurut SATU definisi (`stock_figures`): cadangan makloon dikurangi
    # per segmen; gudang yang tidak dihitung (non-aktif/uji/yatim) dilewati. Dulu Multi-Bucket 61.071,16 kg vs Status
    # Stok & ATP 60.996,16 kg (selisih cadangan makloon 75 kg).
    from services import stock_figures as _sf
    _idx = _sf.segment_index(await _sf.segments(list({b.get("product_id") for b in balances if b.get("product_id")})))
    balances = [_sf.adjust_balance_row(b, _idx) for b in balances]
    balances = [b for b in balances if b.get("counted")]
    all_fields = BOARD_BUCKETS + DERIVED + ["makloon_reserved_qty", "pilih_roll_qty"]
    by_product: Dict[str, Dict[str, Any]] = {}
    for b in balances:
        pid = b["product_id"]
        p = products.get(pid, {})
        grp = by_product.setdefault(pid, {
            "product_id": pid, "sku": p.get("sku", ""), "product_name": p.get("name", ""),
            "category": p.get("category", ""), "base_unit": p.get("base_unit", "meter"),
            "totals": {f: 0.0 for f in all_fields}, "warehouses": []})
        wh = warehouses.get(b.get("warehouse_id"), {})
        ent = entities.get(b.get("owner_entity_id"), {})
        row = {f: round(float(b.get(f, 0) or 0), 2) for f in all_fields}
        row["available_rolls"], janji = int(b.get("roll_count") or 0), float(b.get("janji_qty") or 0)
        row.update({
            "warehouse_id": b.get("warehouse_id"), "warehouse_name": wh.get("name", ""),
            "warehouse_city": wh.get("city", ""),
            "owner_entity_id": b.get("owner_entity_id"),
            "owner_entity_name": ent.get("short_name") or ent.get("legal_name", b.get("owner_entity_id", "")),
            "janji_qty": round(janji, 2),   # G5-B — sudah tiba untuk pesanan yang menunggu: tidak dihitung menunggu lagi di ATP
        })
        grp["warehouses"].append(row)
        for f in all_fields:
            grp["totals"][f] = round(grp["totals"][f] + row[f], 2)
        grp["totals"]["available_rolls"] = int(grp["totals"].get("available_rolls") or 0) + row["available_rolls"]
    # UAT 24 Okt (audit UI 057 vs 058) — ATP dihitung SEGAR dengan rumus tunggal atp_policy: per gudang dikurangi
    # backorder gudang itu; total produk dikurangi SELURUH backorder aktif per PT sekali (bukan Σ ATP gudang yang
    # mengurangkan backorder tanpa gudang berkali-kali dan bisa basi).
    from services import atp_policy as _atp
    bmap = await _atp.backorder_map(list(by_product))
    for grp in by_product.values():
        owners = {}
        for row in grp["warehouses"]:
            rec = bmap.get((grp["product_id"], row.get("owner_entity_id") or ""), {})
            row["pending_demand_qty"] = round(max(float((rec.get("by_wh") or {}).get(row.get("warehouse_id") or "", 0)) - row["janji_qty"], 0.0), 2)
            row["atp_qty"] = _atp.compute_atp(row["available_qty"], row["incoming_qty"], row["pending_demand_qty"])
            o = owners.setdefault(row.get("owner_entity_id") or "", {"available": 0.0, "incoming": 0.0, "janji": 0.0})
            o["available"] += row["available_qty"]
            o["incoming"] += row["incoming_qty"]
            o["janji"] += row["janji_qty"]
        menunggu = {eid: max(float((bmap.get((grp["product_id"], eid)) or {}).get("total", 0)) - o["janji"], 0.0) for eid, o in owners.items()}
        grp["totals"]["atp_qty"] = round(sum(_atp.compute_atp(o["available"], o["incoming"], menunggu[eid]) for eid, o in owners.items()), 2)
        grp["totals"]["pending_demand_qty"] = round(sum(menunggu.values()), 2)
    out = list(by_product.values())
    out.sort(key=lambda x: x["product_name"])
    return out


#: PP-06 — kantong "Ditahan" di layar: ditahan dari kartu roll, QC, atau MD Quality (`blocked`), ditahan dokumen (`hold`), dan yang sedang berpindah rak.
#: Sama dengan `hold_qty` + `blocked_qty` di saldo, jadi jumlah daftarnya sama dengan judulnya.
DITAHAN: Dict[str, Any] = {"$or": [{"status": {"$in": ["hold", "blocked"]}}, {"status": "available", "active_movement.id": {"$gt": ""}}]}


def _keterangan(roll: Dict[str, Any], isi: str) -> str:
    """Untuk daftar Ditahan dan Diproses: dokumen yang memegangnya, atau cara melepasnya bila masih memakai cara lama (PP-06)."""
    from services.roll_hold_service import cara_lama
    ref = roll.get("bucket_ref") or {}
    kata = [f"Perbaikan {ref['number']}" if ref.get("type") == "repair" and ref.get("number") else "", isi,
            "cara lama, lepas dari kartu rollnya" if cara_lama(roll) else ""]
    return ", ".join(k for k in kata if k)


async def list_rolls_in_bucket(scope: Dict[str, Any], status: str) -> List[Dict[str, Any]]:
    """Daftar roll aktif pada bucket tertentu (hold/wip) ter-scope owner. "hold" = semua yang ditahan (`DITAHAN`)."""
    from services import pemegang_roll
    q = {"$and": [dict(scope or {}), DITAHAN if status == "hold" else {"status": status}]}
    rolls = await db.inventory_rolls.find(q, {"_id": 0}).sort("updated_at", -1).to_list(None)
    sebab = await pemegang_roll.sebab_ditahan(rolls) if status == "hold" else {}
    warehouses, products, entities = await _enrich_maps(rolls)
    # Group per bucket_ref.id (1 hold/wip = banyak roll)
    grouped: Dict[str, Dict[str, Any]] = {}
    for r in rolls:
        ref = (r.get("bucket_ref") or {}) if r.get("status") == status else {}      # sisa rujukan lama di roll yang ditahan dari kartunya
        rid = ref.get("id") or r["id"]
        p = products.get(r.get("product_id"), {})
        wh = warehouses.get(r.get("warehouse_id"), {})
        ent = entities.get(r.get("owner_entity_id"), {})
        g = grouped.setdefault(rid, {
            "ref_id": rid, "status": status,
            "product_id": r.get("product_id"), "sku": p.get("sku", ""), "product_name": p.get("name", ""),
            "warehouse_id": r.get("warehouse_id"), "warehouse_name": wh.get("name", ""),
            "owner_entity_id": r.get("owner_entity_id"),
            "owner_entity_name": ent.get("short_name") or ent.get("legal_name", r.get("owner_entity_id", "")),
            "unit": r.get("unit", "meter"), "quantity": 0.0, "roll_count": 0,
            "reason": _keterangan(r, ", ".join(x for x in (ref.get("reason") or "", sebab.get(r["id"], "")) if x)), "note": _keterangan(r, ref.get("note") or ""),
            "hold_type": ref.get("hold_type", "general"),
            "ref_type": ref.get("ref_type", ""), "ref_doc_id": ref.get("ref_id", ""),
            "expires_at": ref.get("expires_at", ""), "created_by": ref.get("created_by", ""),
            "created_at": ref.get("created_at", r.get("updated_at", "")),
        })
        g["quantity"] = round(g["quantity"] + float(r.get("length_remaining", 0) or 0), 2)
        g["roll_count"] += 1
        g["roll_nos"] = [*g.get("roll_nos", []), r.get("roll_no") or r["id"]]
    out = list(grouped.values())
    out.sort(key=lambda x: x.get("created_at", ""), reverse=True)
    return out



# ── F2b: ATP Future-Aware + Pending SO (supply/demand) ───────────────────────

def _parse_dt(s: Optional[str]) -> Optional[datetime]:
    """Parse ISO date/datetime → aware datetime (UTC). None bila kosong/invalid."""
    if not s:
        return None
    try:
        dt = datetime.fromisoformat(str(s).replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt
    except Exception:  # noqa: BLE001
        return None


async def _open_po_incoming(product_id: str, owner_entity_id: str) -> List[Dict[str, Any]]:
    """Baris PO terbuka (belum jadi roll) utk product×entitas → incoming supply.
    Mengembalikan list {po_number, po_id, qty, eta, warehouse_id} urut ETA naik.
    FIX-2 (B3a STK-4/DUP-2) — qty = SISA belum diterima dalam SATUAN DASAR (`stock_figures.po_open_base_qty`); dulu qty
    PO penuh tanpa `− received_qty` & tanpa `quantity_base`. PO tanpa `entity_id` tetap dihitung (perilaku lama)."""
    from services.stock_figures import incoming_rows
    out: List[Dict[str, Any]] = []
    for r in await incoming_rows([product_id], sources=("po",)):
        if r["owner_entity_id"] and r["owner_entity_id"] != owner_entity_id:
            continue
        out.append({"po_number": r["number"], "po_id": r["doc_id"], "qty": r["qty"], "eta": r["eta"],
                    "warehouse_id": r["warehouse_id"]})
    out.sort(key=lambda x: (x["eta"] or "9999-12-31"))
    return out


# Status transaksi antar-PT yang barangnya BELUM masuk gudang pembeli — inilah yang
# layak disebut "janji pasokan". `received`/`invoiced`/`settled` sudah jadi roll nyata,
# jadi menghitungnya lagi akan menjanjikan barang dua kali.
# FIX-2 (STK-4) — `draft` tetap ditampilkan (papan Pending SO, E9.2) tetapi bertanda `tentative` dan TIDAK dihitung ATP.
INCOMING_INTERCO_STATUSES = ["draft", "confirmed", "shipped"]


async def _open_interco_incoming(product_id: str, owner_entity_id: str) -> List[Dict[str, Any]]:
    """E9.2 — pasokan yang sedang dijanjikan PT LAIN (pembelian internal antar-PT).

    CACAT YANG DITUTUP: Papan Pending SO dulu hanya melihat PO supplier, sehingga
    kekurangan stok yang SUDAH diurus lewat pembelian internal tetap tampil
    "belum tertutup" (uncovered). Akibatnya Admin Sales/pembelian bisa menerbitkan
    PR/PO kedua untuk barang yang sebenarnya sudah dijanjikan PT sebelah.
    FIX-2 — dibaca lewat `stock_figures.incoming_rows` (qty satuan dasar `quantity_base`, draf = `tentative`).
    """
    from services.stock_figures import incoming_rows
    out: List[Dict[str, Any]] = []
    for r in await incoming_rows([product_id], include_tentative=True, sources=("interco",)):
        if r["owner_entity_id"] != owner_entity_id:
            continue
        out.append({
            "source": "interco",
            "po_number": r["number"],   # kolom lama dipakai layar apa adanya
            "po_id": r["doc_id"],
            "interco_id": r["doc_id"],
            "interco_number": r["number"],
            "interco_status": r["status"],
            "from_entity_id": r.get("from_entity_id", ""),
            "from_entity_name": r.get("from_entity_name", ""),
            "source_order_id": r.get("source_order_id", ""),
            "source_order_number": r.get("source_order_number", ""),
            "qty": r["qty"],
            "eta": r["eta"],
            "warehouse_id": "",
            "tentative": r["tentative"],
        })
    out.sort(key=lambda x: (x["eta"] or "9999-12-31"))
    return out


async def _incoming_supply(product_id: str, owner_entity_id: str) -> List[Dict[str, Any]]:
    """Seluruh pasokan yang sedang berjalan: PO supplier + pembelian internal antar-PT."""
    rows = [{**r, "source": r.get("source") or "po"}
            for r in await _open_po_incoming(product_id, owner_entity_id)]
    rows += await _open_interco_incoming(product_id, owner_entity_id)
    rows.sort(key=lambda x: (x["eta"] or "9999-12-31"))
    return rows


async def _pending_demand_lines(product_id: str, owner_entity_id: str) -> List[Dict[str, Any]]:
    """Baris backorder (Pending SO) aktif utk product×entitas → demand."""
    sos = await db.sales_orders.find(
        {"has_backorder": True, "entity_id": owner_entity_id,
         "status": {"$in": ACTIVE_BACKORDER_STATUSES},
         "backorders.product_id": product_id},
        {"_id": 0, "id": 1, "number": 1, "customer_name": 1, "customer_city": 1,
         "backorders": 1, "created_at": 1},
    ).sort("created_at", 1).to_list(None)
    out: List[Dict[str, Any]] = []
    for so in sos:
        for bo in so.get("backorders", []):
            if bo.get("product_id") != product_id:
                continue
            qty = float(bo.get("backorder_qty", 0) or 0)
            if qty <= 0.01 or bo.get("status") == "fulfilled":
                continue
            out.append({
                "order_id": so.get("id", ""), "order_number": so.get("number", ""),
                "customer_name": so.get("customer_name", ""),
                "customer_city": bo.get("customer_city") or so.get("customer_city", ""),
                "qty": round(qty, 2),
                "created_at": bo.get("created_at") or so.get("created_at", ""),
            })
    return out


def _doc_masuk(i: Dict[str, Any]) -> str:
    return i.get("po_id") or i.get("interco_id") or i.get("doc_id") or ""


def _match_supply(need: float, incoming: List[Dict[str, Any]]) -> Dict[str, Any]:
    """Cocokkan demand `need` ke incoming (urut ETA) → coverage + promise_date (ETA
    saat kumulatif incoming menutupi need)."""
    total_incoming = round(sum(i["qty"] for i in incoming), 2)
    promise_date = ""
    cum = 0.0
    for i in incoming:
        cum += i["qty"]
        if cum + 0.01 >= need:
            promise_date = i["eta"]
            break
    if total_incoming + 0.01 >= need:
        coverage = "covered"            # incoming cukup menutupi
    elif total_incoming > 0.01:
        coverage = "partial"
    else:
        coverage = "uncovered"          # tak ada incoming → perlu PR/PO
    return {"coverage": coverage, "promise_date": promise_date,
            "incoming_total": total_incoming,
            "covered_qty": round(min(need, total_incoming), 2),
            "uncovered_qty": round(max(0.0, need - total_incoming), 2)}


async def atp_detail(scope: Dict[str, Any], product_id: str,
                     owner_entity_id: Optional[str] = None,
                     horizon_days: Optional[int] = None) -> Dict[str, Any]:
    """Detail ATP future-aware untuk satu produk: available + incoming(horizon) −
    pending demand. Menyediakan breakdown supply (PO+ETA) & demand (Pending SO)."""
    q = dict(scope or {})
    q["product_id"] = product_id
    balances = await db.inventory_balances.find(q, {"_id": 0}).to_list(None)
    # FIX-2 (B3a SSOT-4/STK-4) — Tersedia menurut SATU definisi (`stock_figures`, cadangan makloon dikurangi).
    from services import stock_figures as _sf
    _idx = _sf.segment_index(await _sf.segments([product_id]))
    balances = [b for b in (_sf.adjust_balance_row(b, _idx) for b in balances) if b.get("counted")]
    available = round(sum(float(b.get("available_qty", 0) or 0) for b in balances), 2)
    reserved = round(sum(float(b.get("reserved_qty", 0) or 0) for b in balances), 2)
    makloon_reserved = round(sum(float(b.get("makloon_reserved_qty", 0) or 0) for b in balances), 2)
    pilih_roll = round(sum(float(b.get("pilih_roll_qty", 0) or 0) for b in balances), 2)   # PP-17 — di luar Tersedia, disebut terpisah
    owner = owner_entity_id
    if not owner:
        ent = q.get("owner_entity_id")
        owner = ent if isinstance(ent, str) else (balances[0].get("owner_entity_id") if balances else "")
    products = {p["id"]: p for p in await db.products.find({"id": product_id}, {"_id": 0}).to_list(2)}
    p = products.get(product_id, {})

    # E9.2 — ATP ikut menghitung pasokan dari PT sebelah (pembelian internal), bukan
    # hanya PO supplier. Tanpa ini barang yang sudah dijanjikan PT lain tampak tidak ada.
    incoming = await _incoming_supply(product_id, owner) if owner else []
    pending = await _pending_demand_lines(product_id, owner) if owner else []
    # ATP ikut roll yang sudah menuju gudang (in_transit_inbound) — definisi `atp_policy` (dulu terlewat di sini).
    inbound = round(sum(float(b.get("in_transit_inbound_qty") or 0) for b in balances
                        if not owner or b.get("owner_entity_id") == owner), 2)

    from services import atp_policy as _atp_pol
    if not horizon_days:
        horizon_days = await _atp_pol.horizon_days()   # FIX-2 keputusan #4 — setelan, bawaan 14
    horizon = (hari_ini() + timedelta(days=max(1, int(horizon_days or DEFAULT_ATP_HORIZON_DAYS)))).isoformat()   # G2-D — hari WIB
    for i in incoming:
        eta_dt = _parse_dt(i["eta"])
        i["within_horizon"] = (tanggal_buku(eta_dt) <= horizon) if eta_dt else True   # KN-D11 — ETA kosong = dalam horizon
        i["in_atp"] = not i.get("tentative")                             # FIX-2 (STK-4) — draf antar-PT tidak dihitung
    incoming_in_horizon = round(sum(i["qty"] for i in incoming if i.get("within_horizon") and i["in_atp"]) + inbound, 2)
    incoming_total = round(sum(i["qty"] for i in incoming if i["in_atp"]) + inbound, 2)
    pending_total = round(sum(pp["qty"] for pp in pending), 2)

    from services.atp_policy import compute_atp   # KN-D11 — rumus tunggal
    disisihkan = sum(float(b.get("janji_qty") or 0) for b in balances   # G5-B — barangnya sudah ada untuk pesanan yang menunggu
                     if not owner or b.get("owner_entity_id") == owner)
    pending_total = round(max(pending_total - disisihkan, 0.0), 2)
    atp_now = compute_atp(available, 0.0, pending_total)
    atp_horizon = compute_atp(available, incoming_in_horizon, pending_total)
    return {
        "product_id": product_id, "sku": p.get("sku", ""), "product_name": p.get("name", ""),
        "base_unit": p.get("base_unit", "meter"), "owner_entity_id": owner,
        "available": available, "reserved": reserved, "makloon_reserved": makloon_reserved, "pilih_roll": pilih_roll,
        "in_transit_inbound": inbound,
        "incoming": incoming, "incoming_in_horizon": incoming_in_horizon,
        "incoming_total": incoming_total,
        "pending_demand": pending, "pending_total": pending_total, "janji_qty": round(disisihkan, 2),
        "atp_now": atp_now, "atp_horizon": atp_horizon, "horizon_days": horizon_days,
    }


async def pending_so_board(scope: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Papan Pending SO: semua backorder aktif (ter-scope) + pencocokan ke incoming
    supply (PO+ETA) → coverage & promise_date. Reuse data backorder SO (tanpa koleksi baru)."""
    q = dict(scope or {})
    q["has_backorder"] = True
    q["status"] = {"$in": ACTIVE_BACKORDER_STATUSES}
    sos = await db.sales_orders.find(q, {
        "_id": 0, "id": 1, "number": 1, "customer_name": 1, "customer_city": 1,
        "entity_id": 1, "backorders": 1, "created_at": 1, "status": 1,
    }).sort("created_at", 1).to_list(None)
    from services.muat_data import produk_untuk
    products = await produk_untuk((b.get("product_id") for so in sos for b in so.get("backorders") or []),
                                  ("sku", "name", "base_unit"))
    entities = {e["id"]: e for e in await db.business_entities.find({}, {"_id": 0}).to_list(100)}
    # G5-B — kedatangan yang sudah diikat saat pesanan disimpan tetap milik pesanan itu; hanya sisanya yang dibagi FIFO.
    from services.pasokan_bebas import dijanjikan
    diikat = await dijanjikan(sorted({bo.get("product_id") for so in sos for bo in so.get("backorders") or []
                                               if bo.get("product_id")}))
    # G5-B — barang PO dan makloon yang sudah tiba dan menunggu periksa mutu: pasokan paling awal, tanpa tanggal.
    from services.pasokan_bebas import di_karantina
    mutu: Dict[str, List[Dict[str, Any]]] = {}
    for r in await di_karantina({bo.get("product_id") for so in sos for bo in so.get("backorders") or []}) if sos else []:
        mutu.setdefault(f"{r['product_id']}|{r['owner_entity_id']}", []).append(
            {"source": r["source"], "po_number": r["number"], "doc_id": r["doc_id"], "tahap": r["tahap"], "qty": r["qty"], "eta": ""})
    # cache incoming per (product, entity) agar tak query berulang
    incoming_cache: Dict[str, List[Dict[str, Any]]] = {}
    # G3 D4-PLAN-05 — pasokan masuk = PERKIRAAN (tidak dicadangkan). Dibagi FIFO: SO tertua
    # didahulukan; SO berikutnya hanya melihat SISA, jadi satu PO tidak dijanjikan dua kali.
    remaining: Dict[str, List[Dict[str, Any]]] = {}
    rows: List[Dict[str, Any]] = []
    for so in sos:
        ent = so.get("entity_id", "")
        for bo in so.get("backorders", []):
            qty = float(bo.get("backorder_qty", 0) or 0)
            if qty <= 0.01 or bo.get("status") == "fulfilled":
                continue
            pid = bo.get("product_id")
            ck = f"{pid}|{ent}"
            if ck not in incoming_cache:
                incoming_cache[ck] = mutu.get(ck, []) + await _incoming_supply(pid, ent)
                remaining[ck] = [dict(i) for i in incoming_cache[ck]]
            punya = diikat.get((pid, ent)) or {}
            milik: Dict[str, Dict[str, Any]] = {}
            for k in punya.pop(so["id"], []):   # satu dokumen bisa sebagian sudah tiba, sebagian masih di jalan
                milik[k["doc_id"]] = {**k, "qty": round(k["qty"] + (milik.get(k["doc_id"]) or {}).get("qty", 0.0), 2)}
            lain: Dict[str, float] = {}
            for k in (k for ks in punya.values() for k in ks):
                lain[k["doc_id"]] = lain.get(k["doc_id"], 0.0) + k["qty"]
            ada: Dict[str, float] = {}
            for i in remaining[ck]:
                ada[_doc_masuk(i)] = ada.get(_doc_masuk(i), 0.0) + i["qty"]
            tambahan = []   # bagian yang tidak ada di daftar di atas: makloon, pindahan, dan yang rollnya menunggu dibagikan
            for d, k in milik.items():
                n = round(k["qty"] - max(ada.get(d, 0.0) - lain.get(d, 0.0), 0.0), 2)
                if n > 0.01:
                    tambahan.append({"qty": n, "eta": k["eta"], "source": k["source"], "doc_id": d})
            incoming_cache[ck] += [dict(i) for i in tambahan]
            remaining[ck] += tambahan
            left = []
            for i in remaining[ck]:
                d = _doc_masuk(i)
                pakai = min(i["qty"], lain.get(d, 0.0))
                lain[d] = lain.get(d, 0.0) - pakai
                if i["qty"] - pakai > 0.01:
                    left.append({**i, "asal": i, "qty": round(i["qty"] - pakai, 4)})
            left.sort(key=lambda i: _doc_masuk(i) not in milik)
            match = _match_supply(qty, left)
            all_total = round(sum(i["qty"] for i in incoming_cache[ck]), 2)
            match["incoming_total_all"] = all_total
            match["incoming_claimed_by_older"] = round(all_total - match["incoming_total"], 2)
            match["supply_is_forecast"] = True
            match["coverage_label"] = {"covered": "Perkiraan tertutup (tidak dijamin)",
                                       "partial": "Perkiraan tertutup sebagian (tidak dijamin)",
                                       "uncovered": "Tidak ada pasokan tersisa"}[match["coverage"]]
            need = qty
            for i in left:
                take = min(i["qty"], need)
                i["asal"]["qty"] = round(i["asal"]["qty"] - take, 4)
                need -= take
                if need <= 0.01:
                    break
            # E9.2 — sebutkan SIAPA yang menjanjikan: PO supplier atau PT sebelah.
            ic_rows = [i for i in incoming_cache[ck] if i.get("source") == "interco"]
            match["interco_promises"] = [{
                "interco_id": i.get("interco_id", ""),
                "interco_number": i.get("interco_number", ""),
                "from_entity_id": i.get("from_entity_id", ""),
                "from_entity_name": i.get("from_entity_name", ""),
                "qty": i.get("qty", 0), "eta": i.get("eta", ""),
                "status": i.get("interco_status", ""),
                "source_order_number": i.get("source_order_number", ""),
            } for i in ic_rows]
            match["interco_incoming"] = round(sum(float(i.get("qty") or 0) for i in ic_rows), 2)
            p = products.get(pid, {})
            e = entities.get(ent, {})
            rows.append({
                "backorder_id": bo.get("id", ""),
                "order_id": so.get("id", ""), "order_number": so.get("number", ""),
                "order_status": so.get("status", ""),
                "customer_name": so.get("customer_name", ""),
                "customer_city": bo.get("customer_city") or so.get("customer_city", ""),
                "product_id": pid, "sku": p.get("sku", "") or bo.get("sku", ""),
                "product_name": p.get("name", "") or bo.get("product_name", ""),
                "unit": p.get("base_unit", "meter"),
                "owner_entity_id": ent,
                "owner_entity_name": e.get("short_name") or e.get("legal_name", ent),
                "requested_qty": round(float(bo.get("requested_qty", 0) or 0), 2),
                "reserved_qty": round(float(bo.get("reserved_qty", 0) or 0), 2),
                "backorder_qty": round(qty, 2),
                "created_at": bo.get("created_at") or so.get("created_at", ""),
                **match,
            })
    # urut: uncovered dulu (paling berisiko), lalu partial, lalu covered; tertua dulu
    rank = {"uncovered": 0, "partial": 1, "covered": 2}
    rows.sort(key=lambda r: (rank.get(r["coverage"], 9), r.get("created_at", "")))
    return rows
