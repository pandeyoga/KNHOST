"""G4-A — barang yang sudah dicadangkan dibagi per kiriman, lalu tugas ambil gudang mengikutinya.

Satu tugas ambil tetap = satu alokasi (`allocation_id`), jadi yang dibagi adalah ALOKASI: potongan alokasi membawa
`rencana_id`. Pesanan satu kiriman tidak disentuh sama sekali.

Aturan bagi (`rancang`, tanpa basis data):
  * alokasi yang tugasnya sudah mulai dikerjakan gudang tidak dipindah;
  * kiriman dengan tanggal terdekat dilayani dulu, jadi kekurangan stok (Pending) jatuh ke kiriman yang belakangan;
  * roll utuh dipasangkan dulu; sisanya dari roll yang memang akan dipotong; terakhir satu roll utuh dibagi dua dan
    menjadi dua bagian yang dipotong gudang (barang yang dibeli per roll tidak pernah dibagi);
  * barang yang diambil sendiri hanya memakai stok di kota tempat ambilnya.
Jumlah semua bagian selalu sama dengan yang dicadangkan.

Membagi roll ditulis di rollnya dulu, baru di pesanan. Mati di antaranya: `_samakan` membaca bagian yang sudah tertulis di
roll, jadi mengulang `bagi` memberi hasil yang sama.
"""
from __future__ import annotations

import logging
from datetime import datetime
from typing import Any, Dict, Iterable, List, Optional, Set, Tuple

from core_utils import new_id, now_iso
from db import db
from services import rencana_kirim as rk

logger = logging.getLogger(__name__)
EPS = 0.01
BELUM_MULAI = ("created", "scheduled")


def _sen(x: Any) -> int:
    return int(round(float(x or 0) * 100))


def _pas(panjang: List[int], target: int) -> List[int]:
    """Indeks potongan yang jumlahnya paling besar tetapi tidak melebihi `target` (dalam 1/100 satuan)."""
    if target <= 0:
        return []
    if sum(panjang) <= target:
        return list(range(len(panjang)))
    capai: Dict[int, Tuple[int, ...]] = {0: ()}
    for i, p in enumerate(panjang):
        if p > target:
            continue
        for s, idx in list(capai.items()):
            if s + p <= target and s + p not in capai:
                capai[s + p] = (*idx, i)
        if target in capai or len(capai) > 20000:   # batas kerja: jumlah roll yang tidak wajar tetap selesai cepat
            break
    return list(capai[max(capai)])


def rancang(rencana: List[Dict[str, Any]], allocs: List[Dict[str, Any]], mulai: Set[str], *,
            utuh: Iterable[str] = (), kota_gudang: Optional[Dict[str, str]] = None, jalan: Iterable[str] = ()) \
        -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    """→ (alokasi baru, roll yang harus dibagi `[{roll_id, reservation_id, jadi: [{id, qty}]}]`). `mulai` = id alokasi yang
    tugasnya sudah dikerjakan; `utuh` = barang yang dibeli per roll; `jalan` = roll yang di jalan antar gudang (tidak dibagi sampai diterima)."""
    from services.kota import sama_kota
    utuh, kota_gudang, jalan = set(utuh), kota_gudang or {}, set(jalan)
    urut = rk.urut_tanggal(rencana)
    per_id = {r["id"]: r for r in rencana}
    butuh: Dict[Tuple[str, str], int] = {}
    for r in rencana:
        for b in r["baris"]:
            k = (r["id"], b["product_id"])
            butuh[k] = butuh.get(k, 0) + _sen(b["qty_dasar"])

    def boleh(r: Dict[str, Any], wid: str) -> bool:
        return r["cara"] != "ambil" or not r.get("kota") or wid not in kota_gudang or sama_kota(kota_gudang[wid], r["kota"])

    kota_ambil = [r.get("kota") for r in rencana if r["cara"] == "ambil" and r.get("kota")]
    out: List[Dict[str, Any]] = []
    bagian: List[Dict[str, Any]] = []      # {a: alokasi asal, e: entri roll, n: panjang, rid}
    for a in allocs:
        pid = a.get("product_id")
        if a.get("source") == "sample_cut" or not any(k[1] == pid for k in butuh):
            out.append(a)
            continue
        if a.get("id") in mulai:
            rid = a.get("rencana_id") if a.get("rencana_id") in per_id else next(
                (r["id"] for r in urut if butuh.get((r["id"], pid), 0) > 0), urut[0]["id"])
            butuh[(rid, pid)] = butuh.get((rid, pid), 0) - _sen(a.get("quantity"))
            out.append(a if a.get("rencana_id") == rid else {**a, "rencana_id": rid})
            continue
        for e in a.get("rolls") or []:
            bagian.append({"a": a, "e": e, "n": _sen(e.get("length")), "rid": ""})
        if not a.get("rolls"):             # alokasi lama tanpa daftar roll: tidak bisa dibagi, ikut satu kiriman
            bagian.append({"a": a, "e": None, "n": _sen(a.get("quantity")), "rid": ""})

    belah: List[Dict[str, Any]] = []
    for pid in dict.fromkeys(b["a"]["product_id"] for b in bagian):
        kolam = [b for b in bagian if b["a"]["product_id"] == pid]
        for b in kolam:                    # yang sudah cocok tetap di tempatnya
            rid = b["a"].get("rencana_id")
            if rid in per_id and butuh.get((rid, pid), 0) >= b["n"] and boleh(per_id[rid], b["a"]["warehouse_id"]):
                b["rid"] = rid
                butuh[(rid, pid)] -= b["n"]
        for r in urut:
            k = (r["id"], pid)
            for tahap in ("utuh", "potong", "bagi"):
                sisa = butuh.get(k, 0)
                bebas = [b for b in kolam if not b["rid"] and boleh(r, b["a"]["warehouse_id"])]
                if sisa <= 0 or not bebas:
                    break
                if r["cara"] == "kirim" and kota_ambil:   # sisakan stok kota tempat ambil untuk yang diambil sendiri
                    bebas.sort(key=lambda b: any(sama_kota(kota_gudang.get(b["a"]["warehouse_id"]), x) for x in kota_ambil))
                if tahap == "utuh":
                    calon = [b for b in bebas if not (b["e"] or {}).get("pending_cut")]
                    for i in _pas([b["n"] for b in calon], sisa):
                        calon[i]["rid"] = r["id"]
                        butuh[k] -= calon[i]["n"]
                    continue
                for b in bebas:
                    sisa = butuh[k]
                    if sisa <= 0:
                        break
                    potong = bool((b["e"] or {}).get("pending_cut"))
                    if tahap == "potong" and not potong:
                        continue
                    if b["n"] <= sisa:
                        b["rid"] = r["id"]
                        butuh[k] -= b["n"]
                        continue
                    if not b["e"] or pid in utuh or b["e"].get("roll_id") in jalan:
                        continue
                    lain = {**b, "n": b["n"] - sisa}
                    asal = b["e"].get("reservation_id") if potong else ""
                    awal = asal or new_id("rsv")
                    akhir = new_id("rsv")
                    lain["e"] = {**b["e"], "pending_cut": True, "reservation_id": akhir, "length": round(lain["n"] / 100, 2)}
                    b["e"] = {**b["e"], "pending_cut": True, "reservation_id": awal, "length": round(sisa / 100, 2)}
                    b["n"], b["rid"] = sisa, r["id"]
                    butuh[k] = 0
                    kolam.append(lain)
                    bagian.append(lain)
                    belah.append({"roll_id": b["e"]["roll_id"], "reservation_id": asal, "jadi": [
                        {"id": awal, "qty": b["e"]["length"]}, {"id": akhir, "qty": lain["e"]["length"]}]})
        for b in kolam:                    # roll utuh yang tidak pas di mana pun: ke kiriman yang paling kurang
            if not b["rid"]:
                calon = [r for r in urut if boleh(r, b["a"]["warehouse_id"])] or urut
                r = max(calon, key=lambda x: butuh.get((x["id"], pid), 0))
                b["rid"] = r["id"]
                butuh[(r["id"], pid)] = butuh.get((r["id"], pid), 0) - b["n"]
    for a in allocs:
        milik = [b for b in bagian if b["a"] is a]
        if not milik:
            continue
        rids = list(dict.fromkeys(b["rid"] for b in milik))
        if a.get("rencana_id") in rids:
            rids.sort(key=lambda x: x != a["rencana_id"])
        for i, rid in enumerate(rids):
            isi = [b for b in milik if b["rid"] == rid]
            out.append(_alokasi(a, rid, isi, baru=i > 0))
    return out, belah


def _alokasi(a: Dict[str, Any], rid: str, isi: List[Dict[str, Any]], *, baru: bool) -> Dict[str, Any]:
    out = {**a, "rencana_id": rid}
    if baru:
        out["id"] = new_id("alloc")
        out["asal_alokasi"] = a.get("id")
        out.pop("makloon_overlap_qty", None)
    if isi[0]["e"] is None:
        return out
    rolls = [b["e"] for b in isi]
    lots = sorted({x.get("lot") for x in rolls if x.get("lot")})
    dye = sorted({x.get("dye_lot") or x.get("lot") for x in rolls if x.get("dye_lot") or x.get("lot")})
    out.update({"quantity": round(sum(b["n"] for b in isi) / 100, 2), "rolls": rolls, "lots": lots, "dye_lots": dye,
                "lot": lots[0] if len(lots) == 1 else None, "dye_lot": dye[0] if len(dye) == 1 else None,
                "lot_mode": "single" if len(lots) <= 1 else "mixed"})
    return out


# ── roll: satu bagian menjadi dua ───────────────────────────────────────────────────────────────────────────────────
async def _belah(order_id: str, op: Dict[str, Any]) -> None:
    """Bagi reservasi potong (atau satu roll utuh) menjadi beberapa bagian dalam SATU tulisan roll. Panjang yang dicadangkan
    untuk pesanan ini tidak berubah, jadi pesanan lain tidak bisa menyela."""
    from fastapi import HTTPException
    from services import roll_state as _rs
    from services.roll_service import _recompute_reserved_stage, rebuild_balance
    roll = await db.inventory_rolls.find_one({"id": op["roll_id"]}, {"_id": 0}) or {}
    asal = op["reservation_id"]
    if asal:
        lama = next((x for x in roll.get("length_reservations") or [] if x.get("id") == asal
                     and (x.get("ref") or {}).get("id") == order_id), None)
        ok = False
        if lama and abs(float(lama.get("qty") or 0) - sum(x["qty"] for x in op["jadi"])) <= EPS:
            baru = [{**lama, "id": x["id"], "qty": x["qty"], **({"asal": asal} if x["id"] != asal else {})} for x in op["jadi"]]
            res = await db.inventory_rolls.update_one(
                {"id": roll["id"], "length_reservations": {"$elemMatch": {"id": asal, "qty": lama["qty"]}}},
                [{"$set": {"length_reservations": {"$concatArrays": [
                    {"$filter": {"input": "$length_reservations", "as": "r", "cond": {"$ne": ["$$r.id", asal]}}},
                    {"$literal": baru}]}, "updated_at": now_iso()}}, _recompute_reserved_stage()])
            ok = bool(res.modified_count)
    else:
        ref = {"type": "sales_order", "id": order_id}
        baru = [{"id": x["id"], "ref": ref, "qty": x["qty"], "status": roll.get("status"), "created_at": now_iso(),
                 "asal_roll": roll.get("id"), "note": "satu roll dibagi untuk beberapa kiriman"} for x in op["jadi"]]
        ok = bool(roll) and abs(float(roll.get("length_remaining") or 0) - sum(x["qty"] for x in op["jadi"])) <= EPS \
            and bool(await _rs.transition(
                roll["id"], "available", from_=roll["status"], reason="roll dibagi untuk beberapa kiriman, menunggu dipotong",
                action="release_partial", ref=ref, extra_filter={"reserved_ref.id": order_id}, extra_set={"reserved_ref": None},
                pipeline=[{"$set": {"length_reservations": {"$concatArrays": [
                    {"$ifNull": ["$length_reservations", []]}, {"$literal": baru}]}}}, _recompute_reserved_stage()],
                rebuild=False))
        if ok:
            await rebuild_balance(roll["product_id"], roll["warehouse_id"], roll["owner_entity_id"])
    if not ok:
        raise HTTPException(status_code=409, detail="Roll pesanan ini baru saja berubah. Muat ulang lalu coba lagi.")


async def _samakan(order_id: str, allocs: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Daftar roll alokasi disamakan dengan bagian yang sudah tertulis di rollnya (pembagian yang terhenti di tengah)."""
    ids = list({e.get("roll_id") for a in allocs for e in a.get("rolls") or [] if e.get("roll_id")})
    rolls = {r["id"]: r async for r in db.inventory_rolls.find(
        {"id": {"$in": ids}, "length_reservations.ref.id": order_id}, {"_id": 0, "id": 1, "status": 1, "length_reservations": 1})}
    dikenal = {e.get("reservation_id") for a in allocs for e in a.get("rolls") or [] if e.get("reservation_id")}
    out = []
    for a in allocs:
        isi, ubah = [], False
        for e in a.get("rolls") or []:
            milik = [x for x in (rolls.get(e.get("roll_id")) or {}).get("length_reservations") or []
                     if (x.get("ref") or {}).get("id") == order_id]
            rid = e.get("reservation_id")
            sendiri = next((x for x in milik if e.get("pending_cut") and x["id"] == rid), None)
            tambahan = [x for x in milik if x["id"] not in dikenal and (
                (sendiri and x.get("asal") == rid) or (not e.get("pending_cut") and x.get("asal_roll") == e.get("roll_id")))]
            if not tambahan and not (sendiri and abs(float(sendiri["qty"]) - float(e.get("length") or 0)) > EPS):
                isi.append(e)
                continue
            ubah = True
            for x in ([sendiri] if sendiri else []) + tambahan:
                dikenal.add(x["id"])
                isi.append({**e, "pending_cut": True, "reservation_id": x["id"], "length": round(float(x["qty"]), 2)})
        out.append({**a, "rolls": isi, "quantity": round(sum(float(x.get("length") or 0) for x in isi), 2)} if ubah else a)
    return out


async def alokasi_mulai(order_id: str) -> Set[str]:
    """Id alokasi yang tugas ambilnya sudah dikerjakan gudang (termasuk yang selesai); tugas batal tidak dihitung."""
    return {t.get("allocation_id") async for t in db.wms_tasks.find(
        {"order_id": order_id, "flow_type": "outbound", "status": {"$ne": "cancelled"},
         "$or": [{"status": {"$nin": list(BELUM_MULAI)}}, {"picked_qty": {"$gt": 0}}]}, {"_id": 0, "allocation_id": 1})}


async def rencana_mulai(order: Dict[str, Any]) -> Set[str]:
    """Id kiriman yang barangnya sudah mulai disiapkan gudang."""
    rencana = rk.baca(order)
    per = {a.get("id"): a.get("rencana_id") for a in order.get("allocations") or []}
    out: Set[str] = set()
    async for t in db.wms_tasks.find(
            {"order_id": order["id"], "flow_type": "outbound", "status": {"$ne": "cancelled"},
             "$or": [{"status": {"$nin": list(BELUM_MULAI)}}, {"picked_qty": {"$gt": 0}}]},
            {"_id": 0, "allocation_id": 1, "rencana_id": 1}):
        rid = t.get("rencana_id") or per.get(t.get("allocation_id"))
        out |= {rid} if any(r["id"] == rid for r in rencana) else {r["id"] for r in rencana}
    return out


async def _di_jalan(order_id: str) -> List[str]:
    return await db.inventory_rolls.distinct("id", {"reserved_ref.id": order_id, "status": "in_transit_transfer"})


async def bagi(order_id: str) -> Dict[str, List[str]]:
    """Bagi alokasi pesanan ini menurut kirimannya. → {id alokasi lama: [id alokasi baru yang lahir darinya]}. Aman
    diulang; pesanan satu kiriman langsung kembali."""
    for _ in range(5):
        order = await db.sales_orders.find_one({"id": order_id}, {"_id": 0})
        if not order or not rk.dipecah(order) or not order.get("allocations"):
            return {}
        lama = order["allocations"]
        mulai = await alokasi_mulai(order_id)
        dasar = await _samakan(order_id, lama)
        gudang = {w["id"]: w async for w in db.warehouses.find({}, {"_id": 0, "id": 1, "city": 1, "site_id": 1})}
        situs = {s["id"]: s async for s in db.warehouse_sites.find({}, {"_id": 0})}
        from services.kota import kota_gudang
        baru, belah = rancang(
            rk.baca(order, await rencana_mulai(order)), dasar, mulai,
            utuh=[i["product_id"] for i in order.get("items") or [] if i.get("purchase_mode") == "roll"],
            kota_gudang={k: kota_gudang(w, situs) for k, w in gudang.items()}, jalan=await _di_jalan(order_id))
        if baru == lama:
            return {}
        for op in belah:
            await _belah(order_id, op)
        res = await db.sales_orders.update_one({"id": order_id, "allocations": lama},
                                               {"$set": {"allocations": baru, "updated_at": now_iso()}})
        if res.matched_count:
            peta: Dict[str, List[str]] = {}
            for a in baru:
                if a.get("asal_alokasi") and a["id"] not in {x.get("id") for x in lama}:
                    peta.setdefault(a["asal_alokasi"], []).append(a["id"])
            return peta
    from fastapi import HTTPException
    raise HTTPException(status_code=409, detail="Pesanan ini terus berubah bersamaan. Muat ulang lalu coba lagi.")


async def sisihkan(order_id: str, batas: Dict[str, float]) -> Dict[str, Tuple[str, float]]:
    """C5 — alokasi yang tumbuh melebihi `batas` {id alokasi: jumlah yang boleh di tugasnya sekarang} dibagi dua: bagian pertama tetap ber-id
    sama, kelebihannya jadi alokasi sendiri yang menunggu syarat bayar. → {id alokasi: (id alokasi kelebihannya, jumlah yang tetap)}; id yang
    sama dengan jumlah 0 = rollnya tidak bisa dibagi, jadi seluruhnya menunggu. Rollnya dipilih seperti membagi kiriman (`rancang`), dan aman diulang bila terhenti di tengah."""
    order = await db.sales_orders.find_one({"id": order_id}, {"_id": 0}) or {}
    utuh = {i["product_id"] for i in order.get("items") or [] if i.get("purchase_mode") == "roll"}
    lama, out, jadi, jalan = order.get("allocations") or [], [], {}, await _di_jalan(order_id)
    for a in await _samakan(order_id, lama):
        boleh, semua = _sen(batas.get(a.get("id"), a.get("quantity"))), _sen(a.get("quantity"))
        if semua <= boleh:
            out.append(a)
            continue
        if not a.get("rolls") and boleh > 0:   # alokasi lama tanpa daftar roll: jumlahnya saja yang dibagi
            isi, belah = [{**a, "quantity": boleh / 100}, {**a, "quantity": (semua - boleh) / 100}], []
        else:
            isi, belah = rancang([{"id": k, "cara": "kirim", "baris": [{"product_id": a["product_id"], "qty_dasar": n / 100}]}
                                  for k, n in (("jalan", boleh), ("tunggu", semua - boleh))], [{**a, "rencana_id": ""}], set(), utuh=utuh, jalan=jalan)
            isi.sort(key=lambda x: x["rencana_id"] != "jalan")
        if len(isi) != 2 or _sen(isi[0]["quantity"]) > boleh:
            jadi[a["id"]] = (a["id"], 0.0)
            out.append(a)
            continue
        for op in belah:
            await _belah(order_id, op)
        jadi[a["id"]] = (new_id("alloc"), round(float(isi[0]["quantity"]), 2))
        for x, tetap in ((isi[0], {"id": a["id"]}), (isi[1], {"id": jadi[a["id"]][0], "asal_alokasi": a["id"]})):
            x = {k: v for k, v in x.items() if k not in ("rencana_id", "asal_alokasi")}
            out.append({**x, **({"rencana_id": a["rencana_id"]} if a.get("rencana_id") else {}), **tetap})
    if jadi and not (await db.sales_orders.update_one({"id": order_id, "allocations": lama}, {"$set": {"allocations": out, "updated_at": now_iso()}})).matched_count:
        from fastapi import HTTPException
        raise HTTPException(status_code=409, detail="Pesanan ini baru saja berubah. Muat ulang lalu coba lagi.")
    return jadi


# ── tugas gudang ────────────────────────────────────────────────────────────────────────────────────────────────────
def _tahan(cara: str, tanggal: str) -> bool:
    from services.analytics_time import now_wib
    try:
        return cara == "ambil" and bool(tanggal) and datetime.fromisoformat(tanggal).date() > now_wib().date()
    except ValueError:
        return False


def isian_tugas(order: Dict[str, Any], alloc: Dict[str, Any], rencana: Optional[List[Dict[str, Any]]] = None) -> Dict[str, Any]:
    """Isian tugas ambil dari kirimannya: `rencana_id`, cara, dan tahan sampai tanggal ambil (`scheduled`)."""
    semua = rencana if rencana is not None else rk.baca(order)
    r = next((x for x in semua if x["id"] == alloc.get("rencana_id")), semua[0] if semua else {})
    tahan = _tahan(r.get("cara") or "kirim", r.get("tanggal") or "")
    return {"rencana_id": r.get("id") or "", "fulfillment_method": r.get("cara") or "kirim",
            "hold_until": r["tanggal"] if tahan else "", "status": "scheduled" if tahan else "created"}


async def selaraskan_tugas(order_id: str, actor_name: str) -> int:
    """Tugas yang BELUM dikerjakan mengikuti kirimannya sekarang: jumlah, cara, dan tahan/lepas tanggal ambil. Yang sudah
    dipindai gudang tidak disentuh (tulisan bersyarat)."""
    from services import outbound_task_state as ots
    from services import pintu_status
    order = await db.sales_orders.find_one({"id": order_id}, {"_id": 0})
    if not order:
        return 0
    semua, per = rk.baca(order), {a.get("id"): a for a in order.get("allocations") or []}
    n = 0
    async for t in db.wms_tasks.find({"order_id": order_id, "flow_type": "outbound", "status": {"$in": list(BELUM_MULAI)}},
                                     {"_id": 0}):
        a = per.get(t.get("allocation_id"))
        if not a:
            continue
        isi = isian_tugas(order, a, semua)
        if t.get("task_subtype") != "sample_cut":
            isi["quantity"] = round(float(a.get("quantity") or 0), 2)
        ubah = {k: v for k, v in isi.items() if t.get(k) != v}
        if not ubah:
            continue
        push = {"$push": {"status_history": ots.history_entry(ubah["status"], actor_name, "rencana_kirim",
                                                              "mengikuti rencana kirim")}} if "status" in ubah else {}
        res = await pintu_status.tulis(
            "wms_tasks", {"id": t["id"], "status": t["status"], "picked_qty": {"$in": [0, 0.0, None]}},
            {"$set": {**ubah, "updated_at": now_iso()}, **push})
        n += res.modified_count
    return n
