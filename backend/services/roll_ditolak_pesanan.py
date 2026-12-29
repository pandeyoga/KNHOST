"""Roll yang sudah dipegang pesanan (atau disisihkan) lalu DITAHAN: MD Quality menolak warnanya, QC 4 poin gagal, atau gudang menahan
(G3-C putaran 5). Tahanannya sendiri milik `roll_hold_service`; modul ini mengurus pemakainya.

    belum disiapkan gudang      bagiannya dilepas dari pesanan dan langsung diisi roll lain yang layak; yang tidak ada gantinya menjadi
                                Pending. Rollnya mendarat di Ditahan. Sales dan gudang dikabari sekali, dengan hasilnya.
    sudah disiapkan, belum      rollnya bertanda (`tanda_banyak`) di layar siapkan, muat, dan surat jalan. Surat jalan tidak terbit
    berangkat                   (`periksa_kirim`) sampai rollnya diganti (`ganti`) atau diizinkan dengan alasan (`izinkan`: orang yang
                                berizin melepas tahanan MD Quality; berlaku hanya untuk tahanan yang sedang berlaku itu).
    sudah berangkat             kabar ke sales dan MD Quality.
    disisihkan (`earmarked_for`)   sisihannya tetap tercatat, pemiliknya dikabari, barangnya baru bisa diambil sesudah tahanannya lepas.

TIDAK MENGGAGALKAN TOLAKANNYA. `tangani` dipanggil sesudah tahanannya tersimpan. Pesanan yang sedang dikunci orang ditandai
(`TUNDA`) dan diurus begitu kuncinya lepas (`kunci_pesanan`), atau oleh job "Barang Pending Siap" (`susulkan`).

TAHAN MATI. Roll, pesanan, dan tugas gudangnya berubah di bawah satu kunci bernomor niat (`AKSI`, pelanjut `lanjutkan`): pesanannya
disimpan dulu, baru rollnya dilepas, lalu tugasnya disesuaikan; tiap langkah aman diulang. Pencarian gantinya dan kabarnya dibaca
dari catatan di pesanannya (`roll_ditolak[]`, `kabar: false`), jadi yang terputus di antaranya dituntaskan, bukan hilang.
"""
from __future__ import annotations

import logging
import re
from contextvars import ContextVar
from typing import Any, Dict, Iterable, List, Optional, Tuple

from fastapi import HTTPException

from core_utils import new_id, now_iso, safe_doc
from db import db
from services import alokasi_pesanan as ap
from services import baris_pesanan, hak_roll
from services import roll_hold_service as rh
from services import roll_state as _rs
from services.atomic_claim import LOCK
from services.kunci_pesanan import kunci_pesanan

logger = logging.getLogger(__name__)
EPS = 0.01
AKSI = "roll_ditolak"
TUNDA = "roll_ditolak_tunda"      # pesanan yang sedang dikunci saat rollnya ditolak: id roll yang menunggu diurus
TUNGGU = 5.0                      # detik; orang yang menolak roll tidak menunggu lebih lama dari ini
BERANGKAT = ("in_transit_sales", "delivered")
#: tanda di layar siapkan, muat, dan surat jalan · kalimat di kabar
TANDA = {rh.MD: "Ditolak MD Quality", rh.QC: "Gagal QC 4 poin", rh.ACAK: "Gagal periksa acak", rh.GUDANG: "Ditahan gudang",
         rh.TRANSFER: "Ditahan aturan gudang"}
SEBAB = {rh.MD: "ditolak MD Quality", rh.QC: "gagal QC 4 poin", rh.ACAK: "gagal periksa acak", rh.GUDANG: "ditahan gudang",
         rh.TRANSFER: "ditahan aturan gudang tujuan"}
QC_PESANAN = ("Tidak lolos QC pesanan", "tidak lolos QC pesanan")      # GQ-1 — tahanan QC yang lahir dari SPK QC pesanan
KOLOM = {**rh.KOLOM_BACA, "roll_no": 1, "izin_kirim": 1, "reserved_ref": 1}
#: Sedang mengurus roll yang ditolak: kunci pesanan yang lepas di dalamnya tidak memulai putaran baru.
_mengurus: ContextVar[bool] = ContextVar("mengurus_roll_ditolak", default=False)


# ── membaca ─────────────────────────────────────────────────────────────────────────────────────────────────────────
def izin_sah(roll: Dict[str, Any], order_id: str) -> Optional[Dict[str, Any]]:
    """Izin kirim roll bertahanan ini untuk pesanan ini. Tahanan baru sesudah izinnya (`tahanan_rev` berubah) menggugurkannya."""
    i = roll.get("izin_kirim") or {}
    return i if i.get("order_id") == order_id and order_id and i.get("rev") == roll.get("tahanan_rev") else None


def tanda(roll: Dict[str, Any], order_id: str = "") -> Optional[Dict[str, Any]]:
    """`{label, alasan, izin}` untuk roll yang sedang ditahan; None = tidak ditahan."""
    if not _rs.ditahan(roll) and roll.get("status") != rh.HOLD_STATUS:
        return None
    ada = rh.aktif(roll)
    p = next(iter(ada), rh.GUDANG)
    oid = order_id or (roll.get("reserved_ref") or {}).get("id") or ""
    izin = izin_sah(roll, oid)
    return {"label": _kata(p, ada.get(p))[0], "alasan": _alasan(ada.get(p) or {}), "izin": {k: izin.get(k) or "" for k in ("by", "at", "reason")} if izin else None}


def _kata(pemilik: str, tahanan: Optional[Dict[str, Any]]) -> Tuple[str, str]:
    """(tanda di layar, sebab di kalimat kabar) satu tahanan."""
    return QC_PESANAN if (tahanan or {}).get("pesanan") else (TANDA[pemilik], SEBAB[pemilik])


def _awalan_pesanan(spk: str) -> str:
    return f"{QC_PESANAN[0]} ({spk})"


def _alasan(tahanan: Dict[str, Any]) -> str:
    """Alasannya saja: kata "tidak lolos QC pesanan" sudah disebut tandanya (`_kata`), jadi tidak diulang di kabar dan layar."""
    a = str(tahanan.get("reject_reason") or tahanan.get("reason") or "").strip()
    return a.removeprefix(_awalan_pesanan(tahanan.get("spk") or "")).lstrip(": ").strip() if tahanan.get("pesanan") else a


async def tanda_banyak(roll_ids: Iterable[str]) -> Dict[str, Dict[str, Any]]:
    """{id roll: tanda + nomor rollnya} hanya untuk roll yang sedang ditahan."""
    ids = [r for r in dict.fromkeys(roll_ids) if r]
    if not ids:
        return {}
    return {r["id"]: {**t, "roll_no": r.get("roll_no") or ""} async for r in db.inventory_rolls.find({"id": {"$in": ids}, "$or": [*_rs.ADA_TAHANAN, {"status": rh.HOLD_STATUS}]}, KOLOM)
            if (t := tanda(r))}


# ── gerbang surat jalan ─────────────────────────────────────────────────────────────────────────────────────────────
def galat_kirim(rolls: List[Tuple[str, str]]) -> HTTPException:
    """`rolls` = [(nomor roll, tanda)]."""
    sebut = ", ".join(f"{no} ({t})" for no, t in rolls[:4]) + (f", dan {len(rolls) - 4} roll lain" if len(rolls) > 4 else "")
    return HTTPException(status_code=409, detail={"code": "ROLL_DITOLAK", "rolls": [no for no, _ in rolls], "message": (
        f"Surat jalan belum bisa terbit: {sebut}. Ganti rollnya, atau minta orang yang berizin melepas tahanan mengizinkannya "
        "dikirim dengan alasan.")})


async def periksa_kirim(order_id: str, warehouse_id: Optional[str] = None, roll_ids: Optional[Iterable[str]] = None) -> None:
    """409 bila roll yang sudah disiapkan untuk berangkat sedang ditahan dan belum diizinkan. Roll yang belum dipindai tidak ikut
    diperiksa: bagiannya diganti roll lain. Penentu terakhirnya `roll_service.ship_order_rolls`, di tulisan rollnya."""
    from services.shipment_service import NON_DISPATCHABLE, picked_roll_ids
    if roll_ids is None:
        q: Dict[str, Any] = {"order_id": order_id, "flow_type": "outbound", "status": {"$nin": sorted(NON_DISPATCHABLE)}}
        if warehouse_id:
            q["warehouse_id"] = warehouse_id
        roll_ids = [r async for t in db.wms_tasks.find(q, {"_id": 0, "scan_log": 1}) for r in picked_roll_ids(t)]
    roll_ids = list(roll_ids)
    from services import versi_warna   # VP-3 — versi warna yang tidak disetujui toko ikut ditahan di pintu yang sama
    await versi_warna.pastikan_kirim(order_id, roll_ids=roll_ids)
    tolak = [(r.get("roll_no") or r["id"], t["label"]) async for r in db.inventory_rolls.find(
        {"id": {"$in": roll_ids}, "$or": _rs.ADA_TAHANAN}, KOLOM) if (t := tanda(r, order_id)) and not t["izin"]]
    if tolak:
        raise galat_kirim(sorted(tolak))


# ── roll baru ditahan ───────────────────────────────────────────────────────────────────────────────────────────────
async def tangani(roll_id: str, actor: Optional[Dict[str, Any]] = None, *, tunggu: Optional[float] = None) -> None:
    """Urus pemakai roll yang sedang ditahan. Idempoten: roll yang tidak ditahan atau tidak dipakai siapa pun tidak disentuh."""
    actor = actor or {"name": "Sistem"}
    roll = await db.inventory_rolls.find_one({"id": roll_id}, {"_id": 0})
    if not roll or not (_rs.ditahan(roll) or roll.get("status") == rh.HOLD_STATUS):
        return
    if roll.get("earmarked_for"):
        await _kabari_penyisih(roll)
    ref = roll.get("reserved_ref") or {}
    if ref.get("type") == "sales_order" and roll.get("status") in BERANGKAT:
        await kabari_berangkat(roll)
        return
    pesanan = [ref["id"]] if ref.get("type") == "sales_order" and ref.get("id") else []
    pesanan += [(x.get("ref") or {}).get("id") for x in roll.get("length_reservations") or [] if (x.get("ref") or {}).get("type") == "sales_order"]
    for oid in dict.fromkeys(o for o in pesanan if o):
        await _urus(oid, roll_id, actor, TUNGGU if tunggu is None else tunggu)


async def tahan_gagal_qc(roll_id: str, note: str, actor: Dict[str, Any], spk: str, pesanan: str = "") -> str:
    """Satu roll tidak lolos QC (SPK QC 4 poin, atau SPK QC `pesanan`): tersedia, disisihkan, atau dipegang pesanan → ditahan dan
    pemakainya diurus; masih karantina → ditahan saat karantinanya dilepas; surat jalannya terbit tetapi truknya belum jalan (PP-06, PG-911) →
    tahanannya dipasang juga, jadi truknya tidak bisa berangkat dan rollnya tetap ditahan sesudah surat jalannya dibatalkan; sudah
    berangkat → sales dan MD Quality dikabari, dan tahanannya menempel sampai rollnya pulang; status lain → ditandai gagal untuk diputus
    orang. → kalimat hasilnya untuk baris SPK. Aman diulang."""
    from services.roll_service import RELEASABLE_HELD_STATUSES

    def bisa(roll: Dict[str, Any]) -> None:
        if roll.get("status") not in (*rh.HOLDABLE_STATUSES, rh.HOLD_STATUS, *RELEASABLE_HELD_STATUSES, "in_transit_sales"):
            raise ValueError(roll.get("status") or "-")
    awal = _awalan_pesanan(spk) if pesanan else f"{rh.QC4_HOLD_PREFIX} — SPK {spk}"
    reason = awal + (f": {note}" if note else "")
    try:
        roll = await rh.pasang(roll_id, rh.QC, reason, actor, spk, bisa, pesanan)
        if roll.get("status") != "in_transit_sales":
            return "ditahan saat lepas karantina" if roll.get("status") == "quarantine" else "ditahan"
        sj = await _sj_belum_jalan((roll.get("reserved_ref") or {}).get("id") or "", roll_id)
        return f"ditahan — surat jalan {sj} belum boleh berangkat" if sj else "gagal — roll sudah dikirim, sales dan MD Quality dikabari"
    except ValueError as exc:
        await db.inventory_rolls.update_one({"id": roll_id}, {"$set": {"qc_failed": {"reason": reason, "spk": spk, "at": now_iso()}}})
        if str(exc) not in BERANGKAT:
            return f"gagal — roll berstatus {exc}, putuskan manual"
        await kabari_berangkat(await db.inventory_rolls.find_one({"id": roll_id}, {"_id": 0}) or {}, QC_PESANAN[1] if pesanan else SEBAB[rh.QC], note)
        return "gagal — roll sudah dikirim, sales dan MD Quality dikabari"


async def _urus(order_id: str, roll_id: str, actor: Dict[str, Any], tunggu: float) -> None:
    from services.atomic_claim import sedang_dikunci
    penanda = _mengurus.set(True)
    try:
        async with kunci_pesanan(order_id, "mengganti roll yang ditolak", tunggu=tunggu):
            await _lepas_atau_tandai(order_id, roll_id, actor)
    except HTTPException as exc:
        if not sedang_dikunci(exc):
            raise
        await db.sales_orders.update_one({"id": order_id}, {"$addToSet": {TUNDA: roll_id}})
    finally:
        _mengurus.reset(penanda)


def _bagian(roll: Dict[str, Any], order_id: str) -> List[Dict[str, Any]]:
    """Yang dipegang pesanan ini di roll itu: roll utuh (`reservation_id` kosong) atau bagian yang masih harus dipotong."""
    from services.roll_service import RELEASABLE_HELD_STATUSES
    if (roll.get("reserved_ref") or {}).get("id") == order_id and roll.get("status") in RELEASABLE_HELD_STATUSES:
        return [{"reservation_id": "", "qty": round(float(roll.get("length_remaining") or 0), 2)}]
    return [{"reservation_id": x["id"], "qty": round(float(x.get("qty") or 0), 2)} for x in roll.get("length_reservations") or []
            if (x.get("ref") or {}).get("id") == order_id]


async def _lepas_atau_tandai(order_id: str, roll_id: str, actor: Dict[str, Any], *, ganti: bool = False) -> Optional[Dict[str, Any]]:
    """Dengan kunci pesanan di tangan. `ganti` = diminta orang gudang untuk roll yang sudah disiapkan. → catatan gantinya, atau None
    bila rollnya hanya ditandai (sudah disiapkan) atau tidak lagi dipegang pesanan ini."""
    from services import atomic_claim as saga
    for _ in range(5):
        hasil = await _satu_kali(order_id, roll_id, actor, ganti, saga)
        if hasil != "ulang":
            return hasil
    raise HTTPException(status_code=409, detail="Pesanan ini terus berubah bersamaan. Muat ulang lalu coba lagi.")


async def _satu_kali(order_id: str, roll_id: str, actor: Dict[str, Any], ganti: bool, saga: Any) -> Any:
    from services.backorder_service import ACTIVE
    if await db.inventory_rolls.find_one({"pending_cut_ops.child_id": roll_id}, {"_id": 1}):
        return None        # potongannya belum selesai dicatat di pesanannya; `confirm_cut` memanggil lagi. Dibaca SEBELUM pesanannya.
    roll = await db.inventory_rolls.find_one({"id": roll_id}, {"_id": 0}) or {}
    order = await db.sales_orders.find_one({"id": order_id}, {"_id": 0})
    bagian = _bagian(roll, order_id)
    if not order or not bagian or order.get("status") not in ACTIVE or not tanda(roll, order_id):
        return None                                   # pesanan yang belum tersimpan diurus `susulkan` sesudah tersimpan
    if izin_sah(roll, order_id) and not ganti:
        return None
    rencana = _rencana(order, roll, bagian)
    tugas = await _tugas(order_id, roll, rencana, ganti)
    if tugas is None and not ganti and any(v.get("pesanan") == order_id for _, v in rh.semua(roll)):
        ganti = True      # GQ-1 — tidak lolos QC pesanan ini sendiri: gantinya tidak menunggu gudang menekan Ganti roll
        tugas = await _tugas(order_id, roll, rencana, ganti)
    if tugas is None:
        await _kabari_disiapkan(order, roll)
        return None
    t = tanda(roll, order_id)
    p = next(iter(rh.aktif(roll)), rh.GUDANG)
    entri = {"id": new_id("rdt"), "roll_id": roll_id, "roll_no": roll.get("roll_no") or roll_id, "product_id": roll.get("product_id"),
             "warehouse_id": roll.get("warehouse_id"), "qty": round(sum(b["qty"] for b in bagian), 2), "unit": roll.get("unit") or "",
             "lot": roll.get("lot") or "", "tanda": t["label"], "sebab": _kata(p, rh.aktif(roll).get(p))[1], "alasan": t["alasan"],
             "diambil": bool(ganti), "pada": now_iso(), "oleh": actor.get("name") or "", "kabar": False}
    pelaku = {k: actor.get(k) for k in ("id", "name", "role") if actor.get(k)}
    terkunci = await saga.claim_tunggu("sales_orders", order_id, AKSI, precondition={"status": order["status"]}, actor=actor.get("name") or "",
                                       niat={"entri": entri, "bagian": bagian, "tugas": tugas, "pelaku": pelaku})
    if _bagian(await db.inventory_rolls.find_one({"id": roll_id}, {"_id": 0}) or {}, order_id) != bagian:
        await saga.release("sales_orders", order_id, terkunci[LOCK]["token"])   # dilepas atau diganti orang tepat sebelum dikunci
        return "ulang"
    try:
        await _jalankan(terkunci)
    except Exception as exc:
        # belum tersimpan: kuncinya lepas dan boleh diulang; sudah tersimpan: kuncinya tinggal, `lanjutkan` meneruskan
        lepas = await db.sales_orders.update_one({"id": order_id, f"{LOCK}.token": terkunci[LOCK]["token"], f"{LOCK}.langkah.simpan": {"$exists": False}},
                                                 {"$unset": {LOCK: ""}})
        if not lepas.modified_count:
            await saga.mark_failed("sales_orders", order_id, str(getattr(exc, "detail", "") or exc))
        raise
    return await tuntaskan(order_id, entri["id"])


async def lanjutkan(doc: Dict[str, Any], _aktor: Dict[str, Any]) -> Dict[str, Any]:
    """Pelanjut `niat.PELANJUT_KUNCI`: servernya mati selagi roll yang ditolak dilepas dari pesanannya."""
    from services import niat
    penanda = _mengurus.set(True)
    try:
        async with kunci_pesanan(doc["id"], "mengganti roll yang ditolak"):
            order = await niat.ambil_kunci("sales_orders", doc, AKSI)
            await _jalankan(order)
            await tuntaskan(doc["id"], order[LOCK]["niat"]["entri"]["id"])
    finally:
        _mengurus.reset(penanda)
    return {"id": doc["id"]}


async def _jalankan(order: Dict[str, Any]) -> None:
    """Pesanan disimpan tanpa roll itu, rollnya dilepas (mendarat di Ditahan), tugas gudangnya disesuaikan, lalu kuncinya lepas."""
    from services import atomic_claim as saga
    kunci = order[LOCK]
    n, token = kunci["niat"], kunci["token"]
    e = n["entri"]
    if not (kunci.get("langkah") or {}).get("simpan"):
        patch = await _tanpa_roll(order, n)
        if not await ap.simpan_pesanan({"id": order["id"], f"{LOCK}.token": token}, {
                "$set": {**patch, f"{LOCK}.langkah.simpan": True}, "$push": {"roll_ditolak": e}},
                aktor=e["oleh"] or "Sistem", catatan=f"Roll {e['roll_no']} {e['sebab']}"):
            raise HTTPException(status_code=409, detail="Pesanan ini sedang diteruskan proses lain. Muat ulang sebentar lagi.")
    await _lepas_roll(order["id"], n)
    await _sesuaikan_tugas(n["tugas"], e)
    await saga.release("sales_orders", order["id"], token)


# ── pesanan tanpa roll itu ──────────────────────────────────────────────────────────────────────────────────────────
def _rencana(order: Dict[str, Any], roll: Dict[str, Any], bagian: List[Dict[str, Any]]) -> Dict[str, float]:
    """{id alokasi: panjang yang keluar darinya}."""
    out: Dict[str, float] = {}
    for a in order.get("allocations") or []:
        n = sum(float(e.get("length") or 0) for e in a.get("rolls") or [] if _entri_roll(e, roll["id"], bagian))
        if n > EPS:
            out[a.get("id") or ""] = round(n, 2)
    if not out:   # alokasi lama tanpa daftar roll
        n = round(sum(b["qty"] for b in bagian), 2)
        a = next((a for a in order.get("allocations") or [] if not a.get("rolls") and a.get("product_id") == roll.get("product_id")
                  and a.get("warehouse_id") == roll.get("warehouse_id") and float(a.get("quantity") or 0) + EPS >= n), None)
        if a:
            out[a.get("id") or ""] = n
    return out


def _entri_roll(e: Dict[str, Any], roll_id: str, bagian: List[Dict[str, Any]]) -> bool:
    if e.get("roll_id") != roll_id:
        return False
    potong = {b["reservation_id"] for b in bagian if b["reservation_id"]}
    return (not e.get("reservation_id") or e["reservation_id"] in potong) if e.get("pending_cut") else not potong


async def _tanpa_roll(order: Dict[str, Any], n: Dict[str, Any]) -> Dict[str, Any]:
    from services.so_status import stage_fields
    e = n["entri"]
    pid, qty = e["product_id"], e["qty"]
    keluar = _rencana(order, {"id": e["roll_id"], "product_id": pid, "warehouse_id": e["warehouse_id"]}, n["bagian"])
    allocs: List[Dict[str, Any]] = []
    for a in order.get("allocations") or []:
        if (a.get("id") or "") not in keluar:
            allocs.append(a)
            continue
        sisa = [x for x in a.get("rolls") or [] if not _entri_roll(x, e["roll_id"], n["bagian"])]
        q = round(float(a.get("quantity") or 0) - keluar[a.get("id") or ""], 2)
        if q <= EPS:
            continue
        lots = sorted({x.get("lot") for x in sisa if x.get("lot")})
        dye = sorted({x.get("dye_lot") or x.get("lot") for x in sisa if x.get("dye_lot") or x.get("lot")})
        allocs.append({**a, "quantity": q, "rolls": sisa, **({
            "lots": lots, "dye_lots": dye, "lot": lots[0] if len(lots) == 1 else None, "dye_lot": dye[0] if len(dye) == 1 else None,
            "lot_mode": "single" if len(lots) <= 1 else "mixed"} if sisa else {})})
    items = [dict(i) for i in order.get("items") or []]
    backorders = [dict(b) for b in order.get("backorders") or []]
    asal = next((a.get("line_id") for a in order.get("allocations") or [] if (a.get("id") or "") in keluar and a.get("line_id")), "")
    for lid, it, jumlah in baris_pesanan.keluar(items, pid, qty, asal):
        buka = baris_pesanan.pending_milik(backorders, pid, lid)
        if buka:
            buka.update({"reserved_qty": it["reserved_qty"], "backorder_qty": round(float(buka.get("backorder_qty") or 0) + jumlah, 2), "updated_at": now_iso()})
        else:
            tersusun = {**order, "items": items, "allocations": allocs}
            backorders.append(ap.baris_kekurangan(it, order.get("entity_id"), ap.kota_kirim(order), it["reserved_qty"], it["backorder_qty"],
                                                  {**await ap.penanda_segar(await ap.dari_pesanan(tersusun), order, pid, it["backorder_qty"]),
                                                   **baris_pesanan.tanda(items, it)}))
    patch = {"items": items, "allocations": allocs, "backorders": backorders,
             "has_backorder": any(float(b.get("backorder_qty") or 0) > EPS for b in backorders),
             "is_split_warehouse": len({a["warehouse_id"] for a in allocs}) > 1, "has_mixed_lot": any(a.get("lot_mode") == "mixed" for a in allocs),
             "updated_at": now_iso()}
    return {**patch, **stage_fields({**order, **patch})}


async def _lepas_roll(order_id: str, n: Dict[str, Any]) -> None:
    """Pegangan pesanan ini dilepas; roll yang masih ditahan mendarat di Ditahan (`roll_state`). Aman diulang."""
    from services.roll_service import _recompute_reserved_stage, rebuild_balance
    e, ref = n["entri"], {"type": "sales_order", "id": order_id}
    kembali = {"bin_id": None, "bin_code": "", "return_to_rack": {"from_bin_id": "", "order_id": order_id, "why": f"roll {e['sebab']}", "at": now_iso()}}
    for i, b in enumerate(n["bagian"]):
        roll = await db.inventory_rolls.find_one({"id": e["roll_id"]}, {"_id": 0}) or {}
        if b["reservation_id"]:
            await db.inventory_rolls.update_one(
                {"id": e["roll_id"], "length_reservations.id": b["reservation_id"]},
                [{"$set": {"length_reservations": {"$filter": {"input": "$length_reservations", "as": "r", "cond": {"$ne": ["$$r.id", b["reservation_id"]]}}},
                           "updated_at": now_iso()}}, _recompute_reserved_stage()])
            await rebuild_balance(roll["product_id"], roll["warehouse_id"], roll.get("owner_entity_id"))
        elif _bagian(roll, order_id):
            if e["diambil"]:
                kembali["return_to_rack"]["from_bin_id"] = roll.get("bin_id") or ""
            if not await _rs.transition(roll["id"], "available", from_=roll["status"], actor=e["oleh"], action="release_partial", ref=ref,
                                        reason=f"dilepas dari pesanan: roll {e['sebab']}", extra_filter={"reserved_ref.id": order_id},
                                        extra_set={"reserved_ref": None, "izin_kirim": None, **(kembali if e["diambil"] else {})}):
                raise HTTPException(status_code=409, detail=f"Roll {e['roll_no']} baru saja berubah. Muat ulang lalu coba lagi.")
        await db.inventory_movements.update_one({"id": f"mov_{e['id']}_{i}"}, {"$setOnInsert": {
            "id": f"mov_{e['id']}_{i}", "product_id": e["product_id"], "warehouse_id": e["warehouse_id"], "owner_entity_id": roll.get("owner_entity_id"),
            "movement_type": "release_reservation", "quantity": b["qty"], "unit": e["unit"] or "meter", "lot": e["lot"], "roll_id": e["roll_id"],
            "qty_rolls": None if b["reservation_id"] else 1, "source_document": order_id, "timestamp": now_iso(),
            "note": f"dilepas dari pesanan: roll {e['sebab']}"}}, upsert=True)
    from services import daftar_muat
    await daftar_muat.roll_keluar(order_id, e["roll_id"])      # ALUR-KIRIM — juga dari truk yang sudah disiapkan
    kini = await db.inventory_rolls.find_one({"id": e["roll_id"]}, {"_id": 0}) or {}
    if kini.get("status") == "available":            # tahanannya keburu dilepas: ditawarkan lagi seperti roll yang baru bebas
        await hak_roll.sesudah_fakta([kini])


# ── tugas gudang ────────────────────────────────────────────────────────────────────────────────────────────────────
async def _tugas(order_id: str, roll: Dict[str, Any], rencana: Dict[str, float], ganti: bool) -> Optional[List[Dict[str, Any]]]:
    """Tugas ambil yang jumlahnya ikut turun, sudah dihitung hasil akhirnya. None = rollnya sudah disiapkan gudang: dipindai, atau
    tugasnya tidak punya sisa yang belum diambil (diambil tanpa pindai)."""
    from services import outbound_task_state as ots
    from services.shipment_service import picked_roll_ids
    semua = await db.wms_tasks.find({"order_id": order_id, "flow_type": "outbound", "task_subtype": {"$ne": "sample_cut"},
                                     "product_id": roll.get("product_id"), "warehouse_id": roll.get("warehouse_id"),
                                     "status": {"$nin": list(ots.TERMINAL)}}, {"_id": 0}).sort("created_at", 1).to_list(None)
    pemindai = next((t for t in semua if roll["id"] in picked_roll_ids(t)), None)
    if pemindai and not ganti:
        return None
    angka = {t["id"]: [float(t.get("quantity") or 0), float(t.get("picked_qty") or 0)] for t in semua}
    kena: Dict[str, Dict[str, Any]] = {}
    for alokasi, n in rencana.items():
        muat = [t for t in semua if angka[t["id"]][0] - angka[t["id"]][1] + EPS >= n]
        t = pemindai or next((t for t in muat if t.get("allocation_id") == alokasi), muat[0] if muat else None)
        if not t:
            if semua:
                return None
            continue
        angka[t["id"]][0] = round(max(angka[t["id"]][0] - n, 0.0), 2)
        if t is pemindai:
            angka[t["id"]][1] = round(max(angka[t["id"]][1] - sum(float(x.get("actual_qty") or 0) for x in t.get("scan_log") or []
                                                                  if x.get("scan_type") == "pick" and x.get("roll_id") == roll["id"]), 0.0), 4)
        kena[t["id"]] = t
    out = []
    for tid, t in kena.items():
        out.append({"id": tid, "quantity": angka[tid][0], "picked_qty": angka[tid][1], "batal_pindai": t is pemindai})
    return out


async def _sesuaikan_tugas(tugas: List[Dict[str, Any]], e: Dict[str, Any]) -> None:
    from services import outbound_task_state as ots
    sebab = f"roll {e['roll_no']} {e['sebab']}"
    for t in tugas:
        if t["batal_pindai"]:
            await db.wms_tasks.update_one({"id": t["id"], "scan_log": {"$elemMatch": {"roll_id": e["roll_id"], "scan_type": "pick"}}}, {"$set": {
                "scan_log.$.scan_type": "pick_batal", "scan_log.$.batal_pada": now_iso(), "scan_log.$.batal_oleh": e["oleh"], "scan_log.$.batal_sebab": sebab}})
        for _ in range(5):      # statusnya bisa dipindah yang tidak memegang kunci pesanan (dilaporkan, dirilis tanggalnya)
            kini = await db.wms_tasks.find_one({"id": t["id"]}, {"_id": 0}) or {}
            dari, q = kini.get("status"), t["quantity"]
            if not kini or kini.get("roll_diganti") == e["id"] or dari in ots.TERMINAL:
                break
            ke = "cancelled" if q <= EPS else dari if dari in ("scheduled", "escalated") else ots.derived_status(q, t["picked_qty"], kini.get("shipped_qty") or 0)
            ke = "staging" if (dari, ke) == ("staging", "packing") else ke
            if await ots.transition(t["id"], "ganti_roll", ke, actor_name=e["oleh"] or "Sistem", from_status=(dari,), prev_status=dari, note=sebab, set_fields={
                    "quantity": q, "picked_qty": t["picked_qty"], "roll_diganti": e["id"],
                    **({"cancel_reason": f"Diganti: {sebab}", "cancelled_by": e["oleh"], "cancelled_at": now_iso()} if ke == "cancelled" else {})}):
                break


# ── gantinya dan kabarnya ───────────────────────────────────────────────────────────────────────────────────────────
async def tuntaskan(order_id: str, entri_id: str) -> Optional[Dict[str, Any]]:
    """Cari ganti roll yang sudah dilepas, lalu kabari sales dan gudang sekali. Dibaca dari catatan pesanannya; aman diulang."""
    from services import backorder_service as bs
    from services.fulfillment_status import recompute_so_status
    dulu = await db.sales_orders.find_one({"id": order_id}, {"_id": 0})
    e = next((x for x in (dulu or {}).get("roll_ditolak") or [] if x["id"] == entri_id and not x.get("kabar")), None)
    if not e:
        return None
    diam = bs.tanpa_kabar.set(order_id)      # kabarnya satu, dari sini
    try:
        async with kunci_pesanan(order_id, "mencari ganti roll yang ditolak"):
            await bs._fill_order({"id": order_id}, e["product_id"], dulu.get("entity_id") or "", reason=f"Ganti roll {e['roll_no']} yang {e['sebab']}")
    except Exception:  # noqa: BLE001 — barangnya sudah tercatat Pending; antrean Pending yang meneruskan
        logger.exception("[roll_ditolak] ganti roll %s di %s belum ada", e["roll_no"], dulu.get("number"))
    finally:
        bs.tanpa_kabar.reset(diam)
    if dulu.get("status") in ("reserved", "waiting_stock"):
        await _status_menunggu(order_id)
    else:
        await recompute_so_status(order_id)
    kini = await db.sales_orders.find_one({"id": order_id}, {"_id": 0}) or dulu
    lama = {_kunci(x) for a in dulu.get("allocations") or [] for x in a.get("rolls") or []}
    baru = [x for a in kini.get("allocations") or [] if a.get("product_id") == e["product_id"] for x in a.get("rolls") or [] if _kunci(x) not in lama]
    dapat = round(sum(float(x.get("length") or 0) for x in baru), 2)
    e = {**e, "ganti": [{"roll_id": x.get("roll_id"), "roll_no": x.get("roll_no") or "", "qty": x.get("length"), "potong": bool(x.get("pending_cut"))} for x in baru],
         "pending": round(max(e["qty"] - dapat, 0.0), 2), "kabar": True}
    if e["pending"] <= EPS:
        e["pending"] = 0.0
    tulis = await db.sales_orders.update_one({"id": order_id, "roll_ditolak": {"$elemMatch": {"id": entri_id, "kabar": False}}},
                                             {"$set": {"roll_ditolak.$": e, "updated_at": now_iso()}})
    if tulis.modified_count:
        await _kabari_diganti(kini, e)
    return e


def _kunci(x: Dict[str, Any]) -> Tuple[Any, Any]:
    return x.get("roll_id"), x.get("reservation_id") if x.get("pending_cut") else ""


async def _status_menunggu(order_id: str) -> None:
    """Pesanan yang belum disetujui dan kini tidak memegang roll sama sekali = menunggu stok."""
    from services import pintu_status
    from services.so_status import stage_fields
    o = await db.sales_orders.find_one({"id": order_id}, {"_id": 0}) or {}
    if o.get("status") == "reserved" and sum(float(i.get("reserved_qty") or 0) for i in o.get("items") or []) <= EPS:
        await pintu_status.tulis("sales_orders", {"id": order_id, "status": "reserved", "items": o["items"], LOCK: {"$exists": False}},
                                 {"$set": {"status": "waiting_stock", **stage_fields({**o, "status": "waiting_stock"}), "updated_at": now_iso()}},
                                 aktor="Sistem", catatan="Roll yang dipegang ditolak dan belum ada gantinya")


# ── tindakan orang ──────────────────────────────────────────────────────────────────────────────────────────────────
async def _tahan_rusak(order_id: str, roll_id: str, alasan: str, actor: Dict[str, Any]) -> None:
    """PP-03 (PG-983) — roll pesanan yang ternyata rusak saat disiapkan: ditahan gudang dengan alasannya, supaya tidak ikut berangkat dan
    tidak ditawarkan lagi sesudah keluar dari pesanan."""
    from input_rules import require_reason
    from services.roll_service import SHIPPABLE_STATUSES
    alasan = require_reason(alasan, label="Apa yang rusak pada roll ini")

    def syarat(kini: Dict[str, Any]) -> None:
        if (kini.get("reserved_ref") or {}).get("id") != order_id or kini.get("status") not in SHIPPABLE_STATUSES:
            raise ValueError("Roll ini sudah tidak dipegang pesanan ini, atau sudah berangkat. Muat ulang daftarnya.")
    try:
        if not _rs.ditahan(await db.inventory_rolls.find_one({"id": roll_id}, {"_id": 0}) or {}):
            await rh.pasang(roll_id, rh.GUDANG, alasan, actor, syarat=syarat)
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


async def ganti(order_id: str, roll_id: str, actor: Dict[str, Any], *, rusak: str = "") -> Dict[str, Any]:
    """Gudang mengganti roll ditolak yang sudah terlanjur disiapkan: pindaiannya dibatalkan, rollnya keluar dari pesanan dan masuk
    antrean kembali ke rak, bagiannya diisi roll lain atau menjadi Pending. `rusak` = yang dilihat gudang, untuk roll yang belum ditahan."""
    if rusak:
        await _tahan_rusak(order_id, roll_id, rusak, actor)
        # belum dipindai: tahanannya sendiri sudah mencarikan gantinya
        so = await db.sales_orders.find_one({"id": order_id}, {"_id": 0, "roll_ditolak": 1}) or {}
        sudah = [x for x in so.get("roll_ditolak") or [] if x.get("roll_id") == roll_id]
        if sudah and not await db.inventory_rolls.find_one({"id": roll_id, "$or": [{"reserved_ref.id": order_id}, {"length_reservations.ref.id": order_id}]}, {"_id": 1}):
            return sudah[-1]
    penanda = _mengurus.set(True)
    try:
        async with kunci_pesanan(order_id, "mengganti roll yang ditolak"):
            e = await _lepas_atau_tandai(order_id, roll_id, actor, ganti=True)
    finally:
        _mengurus.reset(penanda)
    if not e:
        raise HTTPException(status_code=409, detail="Roll ini tidak perlu diganti lagi: tahanannya sudah lepas, atau rollnya sudah keluar dari pesanan ini.")
    return e


async def izinkan(order_id: str, roll_id: str, reason: str, actor: Dict[str, Any]) -> Dict[str, Any]:
    """Roll bertahanan boleh dikirim untuk pesanan ini dengan alasan. Tahanannya tidak dilepas: bila rollnya kembali, tetap ditahan."""
    from dependencies import audit
    from input_rules import require_reason
    if not await rh.boleh_lepas_mutu(actor):
        raise HTTPException(status_code=403, detail="Mengirim roll yang ditolak perlu izin melepas tahanan barang. Minta MD Quality atau manajer.")
    alasan = require_reason(reason, label="Alasan mengirim roll ini")
    async with kunci_pesanan(order_id, "mengizinkan roll dikirim"):
        roll = await db.inventory_rolls.find_one({"id": roll_id}, {"_id": 0}) or {}
        order = await db.sales_orders.find_one({"id": order_id}, {"_id": 0}) or {}
        t = tanda(roll, order_id) if roll and order and (_bagian(roll, order_id) or await _di_atas_truk(roll, order_id)) else None
        if not t:
            raise HTTPException(status_code=409, detail="Roll ini tidak sedang ditahan untuk pesanan ini. Muat ulang daftarnya.")
        izin = {"order_id": order_id, "rev": roll.get("tahanan_rev"), "by": actor.get("name") or "", "by_id": actor.get("id") or "", "at": now_iso(), "reason": alasan}
        res = await db.inventory_rolls.update_one({"id": roll_id, "tahanan_rev": roll.get("tahanan_rev"), "status": roll["status"]},
                                                  {"$set": {"izin_kirim": izin, "updated_at": now_iso()}})
        if not res.matched_count:
            raise HTTPException(status_code=409, detail="Roll ini baru saja berubah. Muat ulang lalu coba lagi.")
    no = roll.get("roll_no") or roll_id
    await audit(actor.get("name") or "", "roll_ditolak_diizinkan_kirim", "inventory_roll", roll_id, {
        "order_id": order_id, "number": order.get("number"), "roll_no": no, "tanda": t["label"], "alasan_tahanan": t["alasan"]}, reason=alasan)
    await _catat(order, "Roll ditolak diizinkan dikirim", f"Roll {no} ({t['label']}) boleh dikirim: {alasan}", actor)
    await _kabari_gudang(order, roll.get("warehouse_id"), f"izin:{roll_id}:{izin['at']}", f"Roll {no} boleh dikirim",
                         f"{actor.get('name') or 'Orang berizin'} mengizinkan roll {no} ({t['label']}) dikirim untuk {order.get('number', '')}: {alasan}")
    return {**t, "izin": {k: izin[k] for k in ("by", "at", "reason")}}


# ── menyusulkan ─────────────────────────────────────────────────────────────────────────────────────────────────────
async def susulkan(order_ids: Optional[Iterable[str]] = None) -> int:
    """Roll bertahanan yang masih dipegang pesanan dan belum diurus: pesanannya baru tersimpan, tadinya dikunci orang, atau servernya
    mati di tengah. `order_ids` kosong = semua (job "Barang Pending Siap"). Tidak pernah melempar. → jumlah roll yang diperiksa."""
    from services.roll_service import RELEASABLE_HELD_STATUSES
    n = 0
    try:
        ids = list(order_ids) if order_ids is not None else None
        milik = {"$in": ids} if ids is not None else {"$nin": [None, ""]}
        q = {"$and": [{"$or": [*_rs.ADA_TAHANAN, {"status": rh.HOLD_STATUS}]},
                      {"$or": [{"reserved_ref.type": "sales_order", "reserved_ref.id": milik, "status": {"$in": RELEASABLE_HELD_STATUSES}},
                               {"length_reservations": {"$elemMatch": {"ref.type": "sales_order", "ref.id": milik}}}]}]}
        for rid in await db.inventory_rolls.distinct("id", q):
            await tangani(rid, tunggu=None if ids is not None else 1.0)
            n += 1
        if ids is None:
            async for o in db.sales_orders.find({"roll_ditolak.kabar": False, LOCK: {"$exists": False}}, {"_id": 0, "id": 1, "roll_ditolak": 1}):
                for e in o["roll_ditolak"]:
                    if not e.get("kabar"):
                        await tuntaskan(o["id"], e["id"])
            for rid in await rh.disisihkan_dan_ditahan({}):   # data lama: bertahanan tetapi masih Tersedia
                await rh.selaraskan(rid)
                await tangani(rid, tunggu=1.0)
            for ref in await db.notifications.distinct("ref", {"type": "roll_ditolak", "ref": {"$regex": f"^{SIAP}:"}, "resolved_at": {"$exists": False}}):
                await kabari_dilepas(ref.split(":")[2])      # tahanannya lepas, servernya mati sebelum mengabari
    except Exception:  # noqa: BLE001 — dicoba lagi pada putaran berikutnya
        logger.exception("[roll_ditolak] belum semua roll yang ditolak diurus")
    return n


async def yang_tertunda(order_ids: Iterable[str]) -> None:
    """Kunci pesanan-pesanan ini baru saja lepas: roll yang ditolak selagi terkunci diurus sekarang."""
    if _mengurus.get():
        return
    for oid in order_ids:
        o = await db.sales_orders.find_one_and_update({"id": oid, TUNDA: {"$exists": True}}, {"$unset": {TUNDA: ""}}, {"_id": 0, TUNDA: 1})
        for rid in (o or {}).get(TUNDA) or []:
            await tangani(rid, tunggu=0)


# ── kabar ───────────────────────────────────────────────────────────────────────────────────────────────────────────
def _angka(x: Any) -> str:
    from services.special_order_status import angka
    return angka(x)


def _sejak(roll: Dict[str, Any]) -> str:
    """Penanda satu masa tahanan: tahanan lain yang menyusul tidak membuat kabar kedua, tahanan baru sesudah lepas membuatnya."""
    return min((str(v.get("at") or "") for _, v in rh.semua(roll)), default="")


async def _kabar(ref: str, **kw: Any) -> None:
    from services.notification_service import create_notification
    try:
        await create_notification(notif_type="roll_ditolak", ref=ref, dedupe_scope="ever", severity=kw.pop("severity", "warning"), **kw)
    except Exception as exc:  # noqa: BLE001 — kabar tidak menggagalkan pekerjaannya
        logger.warning("[roll_ditolak] kabar %s gagal: %s", ref, exc)


async def _kabari_sales(order: Dict[str, Any], ref: str, title: str, body: str) -> None:
    from services.alert_ops_service import _sales_pesanan
    for uid in await _sales_pesanan(order):
        await _kabar(f"{ref}#{uid}", title=title, body=body, link="orders", entity_id=order.get("entity_id"), recipient_role="", recipient_user=uid,
                     doc_type="sales_order", doc_id=order.get("id") or "")


async def _kabari_gudang(order: Dict[str, Any], warehouse_id: Any, ref: str, title: str, body: str) -> None:
    await _kabar(f"{ref}#gudang", title=title, body=body, link="wms-outbound", entity_id=order.get("entity_id"), recipient_role="warehouse_admin",
                 warehouse_id=warehouse_id or "", doc_type="sales_order", doc_id=order.get("id") or "")


async def _catat(order: Dict[str, Any], kejadian: str, isi: str, actor: Dict[str, Any]) -> None:
    from services.doc_events import catat_kejadian
    await catat_kejadian("sales_order", {**safe_doc(order), "updated_at": now_iso()}, kejadian, aktor=actor.get("name") or "Sistem", catatan=isi)


async def _barang(roll: Dict[str, Any]) -> str:
    prod = await db.products.find_one({"id": roll.get("product_id")}, {"_id": 0, "name": 1, "sku": 1}) or {}
    n = roll.get("qty") if roll.get("qty") is not None else roll.get("length_remaining")
    return f"{prod.get('name') or prod.get('sku') or 'Barang'} {_angka(n)} {roll.get('unit') or ''}".strip()


def _titik(kalimat: str) -> str:
    kalimat = kalimat.strip()
    return kalimat if not kalimat or kalimat.endswith((".", "!", "?")) else f"{kalimat}."


def _bahan(roll: Dict[str, Any]) -> Tuple[str, str, str]:
    """(nomor roll, sebab, alasan) untuk kalimat kabar."""
    ada = rh.aktif(roll)
    p = next(iter(ada), rh.GUDANG)
    return roll.get("roll_no") or roll["id"], _kata(p, ada.get(p))[1], _alasan(ada.get(p) or {})


async def _kabari_diganti(order: Dict[str, Any], e: Dict[str, Any]) -> None:
    no, toko, nomor = e["roll_no"], order.get("customer_name") or "pelanggan", order.get("number", "")
    ganti_ = ", ".join(f"{x['roll_no']} ({_angka(x['qty'])} {e['unit']}{', dipotong' if x['potong'] else ''})" for x in e["ganti"][:5])
    pending = f"{_angka(e['pending'])} {e['unit']} menjadi Pending karena belum ada roll lain yang cocok." if e["pending"] > EPS else ""
    isi = _titik(f"Roll {no} ({await _barang(e)}) {e['sebab']}" + (f": {e['alasan']}" if e["alasan"] else ""))
    isi += (f" Gantinya {ganti_}." if ganti_ else "") + (f" {pending}" if pending else "")
    await _catat(order, "Roll diganti" if ganti_ else "Roll ditolak", isi, {"name": e["oleh"]})
    judul = f"Roll pesanan {nomor} " + ("ditolak, barangnya Pending" if not ganti_ else "diganti sebagian" if pending else "diganti")
    await _kabari_sales(order, f"roll_ditolak:{e['id']}", judul, isi + (f" Kabari {toko} bila tanggal kirimnya berubah." if pending else ""))
    kembali = "Kembalikan roll itu ke rak; sekarang statusnya Ditahan." if e["diambil"] else "Jangan ambil roll itu; sekarang statusnya Ditahan."
    await _kabari_gudang(order, e["warehouse_id"], f"roll_ditolak:{e['id']}", f"Roll {no} untuk {nomor} diganti" if ganti_ else f"Roll {no} keluar dari {nomor}",
                         f"{isi} {kembali}")


async def _kabari_disiapkan(order: Dict[str, Any], roll: Dict[str, Any]) -> None:
    no, sebab, alasan = _bahan(roll)
    nomor, ref = order.get("number", ""), f"{SIAP}:{order['id']}:{roll['id']}:{_sejak(roll)}"
    isi = _titik(f"Roll {no} ({await _barang(roll)}) {sebab}" + (f": {alasan}" if alasan else ""))
    await _kabari_sales(order, ref, f"Roll pesanan {nomor} ditolak sebelum berangkat",
                        f"{isi} Rollnya sudah disiapkan gudang. Surat jalannya menunggu roll itu diganti, atau diizinkan dikirim dengan alasan.")
    await _kabari_gudang(order, roll.get("warehouse_id"), ref, f"Jangan muat roll {no}",
                         f"{isi} Sudah disiapkan untuk {nomor}. Tekan Ganti roll di daftar ambil, atau minta orang yang berizin mengizinkannya dikirim.")


SIAP, BOLEH = "roll_ditolak_siap", "roll_boleh_muat"      # awalan `ref`: "Jangan muat roll …" dan penutupnya


async def kabari_dilepas(roll_id: str) -> None:
    """Semua tahanan roll ini sudah lepas: yang dulu menerima "Jangan muat roll …" dikabari bahwa rollnya boleh dimuat lagi, dan kabar lamanya ditandai
    selesai. Roll yang sudah diganti atau sudah berangkat: hanya ditandai selesai. Masih ada tahanan lain: belum ada yang dikabari. Aman diulang."""
    from services.notification_service import tutup_kabar
    from services.roll_service import RELEASABLE_HELD_STATUSES
    lama = await db.notifications.find({"type": "roll_ditolak", "ref": {"$regex": rf"^{SIAP}:[^:]+:{re.escape(roll_id)}:"}, "resolved_at": {"$exists": False}}, {"_id": 0}).to_list(None)
    roll = await db.inventory_rolls.find_one({"id": roll_id}, {"_id": 0}) or {}
    if not lama or tanda(roll):
        return
    lepas = next((h for h in reversed(roll.get("hold_history") or []) if str(h.get("action") or "").startswith("release")), {})
    no, oleh, note = roll.get("roll_no") or roll_id, lepas.get("by") or "Sistem", lepas.get("reason") or ""
    masih = (roll.get("reserved_ref") or {}).get("id") if roll.get("status") in RELEASABLE_HELD_STATUSES else ""
    for n in lama:
        if masih and n.get("doc_id") == masih:
            order = await db.sales_orders.find_one({"id": masih}, {"_id": 0, "number": 1}) or {}
            nomor, isi = order.get("number", ""), _titik(f"Tahanan roll {no} ({await _barang(roll)}) sudah dilepas {oleh}" + (f": {note}" if note else ""))
            await _kabar(n["ref"].replace(SIAP, BOLEH, 1), severity="info", **{k: n.get(k) or "" for k in ("link", "entity_id", "recipient_role", "warehouse_id", "doc_type", "doc_id")},
                         recipient_user=n.get("recipient_user"), **({"title": f"Roll {no} boleh dimuat lagi", "body": f"{isi} Rollnya tetap untuk {nomor}; muat seperti biasa."}
                                                                    if n.get("recipient_role") else {"title": f"Roll pesanan {nomor} boleh dikirim lagi",
                                                                                                     "body": f"{isi} Surat jalannya tidak lagi menunggu roll ini."}))
    await tutup_kabar({"id": {"$in": [n["id"] for n in lama]}}, outcome="tahanannya sudah dilepas" if masih else "rollnya sudah keluar dari pesanan itu", actor=oleh)


async def kabari_berangkat(roll: Dict[str, Any], sebab: str = "", alasan: str = "") -> None:
    """Roll yang ditolak sesudah berangkat: tidak ada yang diubah, sales dan MD Quality dikabari. `sebab`/`alasan` diisi bila hasilnya
    tidak menjadi tahanan (gagal QC 4 poin sesudah terkirim)."""
    order = await db.sales_orders.find_one({"id": (roll.get("reserved_ref") or {}).get("id") or "__none__"}, {"_id": 0})
    if not order:
        return
    no, s, a = _bahan(roll)
    s, a = sebab or s, alasan or a
    nomor, ref = order.get("number", ""), f"roll_ditolak_berangkat:{order['id']}:{roll['id']}:{s}:{'' if sebab else _sejak(roll)}"
    isi = _titik(f"Roll {no} ({await _barang(roll)}) {s}" + (f": {a}" if a else ""))
    sj = await _sj_belum_jalan(order["id"], roll["id"])
    if sj:      # surat jalannya sudah terbit, truknya belum tercatat jalan: gudang masih bisa menahannya
        isi += f" Surat jalannya {sj} untuk {nomor} sudah terbit."
        batal = f"Bila barangnya masih di gudang, batalkan surat jalan {sj} lalu ganti rollnya."
        await _kabari_gudang(order, roll.get("warehouse_id"), ref, f"Periksa roll {no} di surat jalan {sj}", f"{isi} {batal}")
    else:
        isi += f" Rollnya sudah berangkat untuk {nomor}."
        batal = f"Hubungi {order.get('customer_name') or 'pelanggan'} sebelum kainnya dipakai."
    await _kabari_sales(order, ref, f"Roll {no} yang sudah dikirim {s}", f"{isi} {batal}")
    await _kabar(f"{ref}#md", title=f"Roll {no} yang {s} sudah dikirim", body=f"{isi} Salesnya sudah diberi tahu.", link="inspections",
                 entity_id=order.get("entity_id"), recipient_role="md_quality", doc_type="sales_order", doc_id=order["id"])


async def _di_atas_truk(roll: Dict[str, Any], order_id: str) -> bool:
    """Rollnya sudah keluar di surat jalan pesanan ini, tetapi truknya belum tercatat jalan: masih bisa diizinkan atau diturunkan."""
    return roll.get("status") == "in_transit_sales" and (roll.get("reserved_ref") or {}).get("id") == order_id \
        and bool(await _sj_belum_jalan(order_id, roll["id"]))


async def periksa_berangkat(shipment_ids: Iterable[str]) -> None:
    """PP-06 (PG-911) — 409 bila surat jalan di truk ini membawa roll yang sedang ditahan dan belum diizinkan. Dibaca tepat sebelum truknya
    dicatat jalan, dari pintu mana pun (perjalanan atau pengiriman satuan)."""
    from services.shipment_load_service import INACTIVE
    kena: Dict[str, List[str]] = {}
    async for s in db.shipments.find({"id": {"$in": [x for x in shipment_ids if x]}, "status": {"$nin": list(INACTIVE)}},
                                     {"_id": 0, "order_id": 1, "shipment_no": 1, "rolls.roll_id": 1}):
        for t in (await _tertahan(s.get("order_id") or "", [r.get("roll_id") for r in s.get("rolls") or []])):
            kena.setdefault(s.get("shipment_no") or "", []).append(t)
    if kena:
        raise HTTPException(status_code=409, detail={"code": "ROLL_DITOLAK", "message": (
            "Truk belum bisa berangkat: " + "; ".join(f"{', '.join(v[:4])}{f' dan {len(v) - 4} roll lain' if len(v) > 4 else ''} di surat jalan {k}" for k, v in kena.items())
            + ". Batalkan surat jalan itu lalu ganti rollnya, atau minta orang yang berizin melepas tahanan mengizinkannya dikirim dengan alasan.")})


async def _tertahan(order_id: str, roll_ids: Iterable[Optional[str]]) -> List[str]:
    """`["RL-1 (Gagal QC 4 poin)"]` roll bertahanan di daftar ini yang belum diizinkan dikirim untuk pesanan ini."""
    return [f"{r.get('roll_no') or r['id']} ({t['label']})" async for r in db.inventory_rolls.find(
        {"id": {"$in": [x for x in roll_ids if x]}, "$or": _rs.ADA_TAHANAN}, KOLOM) if (t := tanda(r, order_id)) and not t["izin"]]


async def _sj_belum_jalan(order_id: str, roll_id: str) -> str:
    """Nomor surat jalan yang membawa roll ini selama truknya belum tercatat berangkat; "" = sudah jalan atau tidak diketahui."""
    from services.shipment_load_service import INACTIVE, stage_of
    s = await db.shipments.find_one({"order_id": order_id, "rolls.roll_id": roll_id, "status": {"$nin": list(INACTIVE)}}, {"_id": 0}, sort=[("created_at", -1)])
    return (s.get("shipment_no") or "") if s and stage_of(s) in ("", "prepared", "loaded") else ""


async def kabari_turun_mutu(roll_id: str, riwayat: Dict[str, Any]) -> None:
    """PP-17 — roll yang dipesan, dijanjikan dipotong, atau disisihkan turun mutunya: sales tiap pesanannya dikabari. Pesanannya tidak diubah sendiri."""
    roll = await db.inventory_rolls.find_one({"id": roll_id}, {"_id": 0}) or {}
    refs = [roll.get("reserved_ref") or {}, *((x.get("ref") or {}) for x in roll.get("length_reservations") or [])]
    no, lama, baru, masa = roll.get("roll_no") or roll_id, riwayat["grade_before"] or "-", riwayat["grade_after"], riwayat["changed_at"]
    isi = f"Roll {no} ({await _barang(roll)}) turun mutu dari {lama} menjadi {baru}, {str(riwayat.get('source_label') or '').lower() or 'diubah di gudang'}."
    for oid in dict.fromkeys(r["id"] for r in refs if r.get("type") == "sales_order" and r.get("id")):
        order = await db.sales_orders.find_one({"id": oid}, {"_id": 0})
        if order and roll.get("status") != "delivered":
            await _kabari_sales(order, f"turun_mutu:{oid}:{roll_id}:{masa}", f"Roll pesanan {order.get('number', '')} turun mutu", (
                f"{isi} Rollnya masih dipegang {order.get('number', '')}. Ganti rollnya di pesanan itu, atau sepakati mutu dan harganya dengan toko sebelum dikirim."))
    if (roll.get("earmarked_for") or {}).get("id"):
        await _kabari_penyisih(roll, (no, f"turun mutu dari {lama} menjadi {baru}", ""), masa, " Sisihkan roll lain bila mutunya tidak sesuai.")


async def kabari_beda_ukuran(roll: Dict[str, Any], ukuran: Optional[float], opname: Dict[str, Any]) -> None:
    """PP-18 (PG-312, 915) — roll pesanan atau sisihan ini beda ukuran, atau tidak ketemu (`ukuran` None), saat opname. Stoknya tidak diubah; salesnya yang
    memilih jalannya sebelum barangnya dimuat."""
    from services.pdf_resolvers import fmt_num
    no, u, refs = roll.get("roll_no") or roll["id"], roll.get("unit") or "", [roll.get("reserved_ref") or {}, *((x.get("ref") or {}) for x in roll.get("length_reservations") or [])]
    hasil = "tidak ketemu saat opname" if ukuran is None else f"diukur {fmt_num(ukuran)} {u} saat opname, catatannya {fmt_num(float(roll.get('length_remaining') or 0))} {u}"
    for oid in dict.fromkeys(r["id"] for r in refs if r.get("id") and r.get("type") in ("sales_order", None)):
        if order := await db.sales_orders.find_one({"id": oid}, {"_id": 0}):
            await _kabari_sales(order, f"opname_roll:{oid}:{roll['id']}:{opname['id']}", f"Roll pesanan {order.get('number', '')} {'tidak ketemu' if ukuran is None else 'beda ukuran'}", (
                f"Roll {no} ({await _barang(roll)}) {hasil}. Ganti rollnya atau ubah jumlah pesanannya sebelum barangnya dimuat. Sesudah rollnya lepas dari pesanan "
                "ini, gudang membetulkan stoknya."))


async def kabari_sisihan_habis(roll: Dict[str, Any], sebab: str) -> None:
    """PP-06 — roll sisihan keluar dari stok atas keputusan orang (mis. penghapusan BS): sales pemilik sisihannya tahu."""
    await _kabari_penyisih(roll, (roll.get("roll_no") or roll["id"], sebab, ""), "habis", " Sisihkan roll lain bila barangnya masih dibutuhkan.")


async def _kabari_penyisih(roll: Dict[str, Any], bahan: Optional[Tuple[str, str, str]] = None, masa: str = "", ekor: str = (
        " Sisihannya tetap tercatat, tetapi rollnya belum bisa dipakai sampai tahanannya dilepas. Sisihkan roll lain bila barangnya mendesak.")) -> None:
    """Sales pemilik sisihan: pesanan atau pelanggan yang untuknya roll ini disisihkan."""
    from services.alert_ops_service import _sales_owner, _sales_pesanan
    ear = roll["earmarked_for"]
    no, sebab, alasan = bahan or _bahan(roll)
    if ear.get("type") == "order":
        order = await db.sales_orders.find_one({"id": ear.get("id")}, {"_id": 0}) or {}
        ids, dok = await _sales_pesanan(order) if order else [], {"doc_type": "sales_order", "doc_id": ear.get("id") or "", "link": "orders"}
    else:
        ids, dok = [x for x in [(await _sales_owner(ear.get("id") or "")).get("id")] if x], {"link": "customers"}
    for uid in ids:
        await _kabar(f"sisihan_ditolak:{roll['id']}:{masa or _sejak(roll)}#{uid}", title=f"Roll sisihan untuk {ear.get('name') or 'pelanggan'} {sebab}",
                     body=_titik(f"Roll {no} ({await _barang(roll)}) {sebab}" + (f": {alasan}" if alasan else ""))
                     + ekor,
                     entity_id=roll.get("owner_entity_id"), recipient_role="", recipient_user=uid, **dok)
