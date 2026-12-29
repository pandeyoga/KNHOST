"""P10 — stock opname: scope hitung per bin, adjustment per baris (CAS) + jurnal selisih.

G3-A — tiap baris aman diulang. Sebelum stok disentuh, rencananya disimpan di baris itu (`adjustment.status = "proses"`);
roll yang dipotong membawa penanda `opname_potong` (ditulis bersama perubahan panjangnya) sampai mutasinya tercatat; roll
lebih dan jurnal ber-id tetap per sesi + baris. Percobaan ulang menyusulkan yang tertinggal, tidak mengulang yang sudah.

Kebijakan valuasi DEFAULT (menunggu konfirmasi pemilik buku, dicatat di IMPLEMENTATION P10):
  - Kekurangan  : nilai = Σ(panjang dipotong × unit_cost roll) → Dr 5-9500 Beban Kerugian Persediaan / Cr 1-1300.
  - Kelebihan   : roll baru dinilai WAC segmen (produk×gudang×pemilik → produk×pemilik → biaya standar
                  produk) → Dr 1-1300 / Cr 4-9000 Pendapatan Lain-lain (selisih lebih opname).
  - Biaya 0     : wajib `zero_cost_reason` eksplisit saat approve (else 409).
"""
import hashlib
import math
from typing import Any, Dict, List, Optional, Tuple

from fastapi import HTTPException

from db import db
from core_utils import new_id, now_iso
from services import harga_roll
from services import adaptasi_service, hak_roll
from services.opname_per_pt import COLL, PROSES
from services.roll_service import PHYSICAL_ROLL_STATUSES, create_inbound_roll, rebuild_balance
from services.roll_state import TANPA_PEMEGANG

# Urutan potong kekurangan (risiko terendah dulu). Semua bucket fisik ikut — sama dengan scope expected.
SHORTAGE_ORDER = {"available": 0, "hold": 1, "quarantine": 1, "blocked": 1, "damaged": 1, "wip": 1,
                  "reserved": 2, "committed": 2, "picked": 3, "packed": 3}
assert set(SHORTAGE_ORDER) == set(PHYSICAL_ROLL_STATUSES)
EPS = 0.001


def count_key(item: Dict[str, Any]) -> Tuple[str, str, str]:
    return (item.get("product_id") or "", item.get("owner_entity_id") or "", item.get("bin_id") or "")


def _scope_q(product_id: str, warehouse_id: str, owner: str, bin_id: str) -> Dict[str, Any]:
    q: Dict[str, Any] = {"product_id": product_id, "warehouse_id": warehouse_id, "owner_entity_id": owner,
                         "status": {"$in": PHYSICAL_ROLL_STATUSES}, "length_remaining": {"$gt": 0}}
    if bin_id:
        q["bin_id"] = bin_id
    return q


async def scope_qty(product_id: str, warehouse_id: str, owner: str, bin_id: str = "") -> float:
    """WM-07 — expected = roll fisik pada scope hitung (bin bila diisi), satu definisi dengan on_hand."""
    rows = await db.inventory_rolls.aggregate([
        {"$match": _scope_q(product_id, warehouse_id, owner, bin_id)},
        {"$group": {"_id": None, "q": {"$sum": "$length_remaining"}}}]).to_list(1)
    return round(float(rows[0]["q"]) if rows else 0.0, 2)


async def owners_in_scope(product_id: str, warehouse_id: str, bin_id: str = "") -> List[str]:
    """G3-A — PT yang memiliki barang ini secara fisik di tempat hitung (gudang, atau satu rak bila `bin_id` diisi)."""
    q = _scope_q(product_id, warehouse_id, "", bin_id)
    q.pop("owner_entity_id")
    return sorted(o for o in await db.inventory_rolls.distinct("owner_entity_id", q) if o)


def valid_qty(v: Any) -> float:
    try:
        f = float(v)
    except (TypeError, ValueError):
        raise HTTPException(status_code=400, detail="Jumlah aktual tidak valid")
    if not math.isfinite(f) or f < 0:
        raise HTTPException(status_code=400, detail="Jumlah aktual wajib angka ≥ 0 (bukan negatif/NaN/∞)")
    return round(f, 4)


async def surplus_unit_cost(product_id: str, warehouse_id: str, owner: str) -> Tuple[float, str]:
    for basis, q in (("wac_gudang", {"warehouse_id": warehouse_id}), ("wac_pemilik", {})):
        rows = await db.inventory_rolls.aggregate([
            {"$match": {"product_id": product_id, "owner_entity_id": owner, "length_remaining": {"$gt": 0},
                        "status": {"$in": PHYSICAL_ROLL_STATUSES}, **q}},
            {"$project": {"l": "$length_remaining", "v": {"$multiply": ["$length_remaining",
                                                                       {"$ifNull": ["$unit_cost", {"$ifNull": ["$base_unit_cost", 0]}]}]}}},
            {"$group": {"_id": None, "l": {"$sum": "$l"}, "v": {"$sum": "$v"}}}]).to_list(1)
        if rows and rows[0]["l"] > EPS and rows[0]["v"] > EPS:
            return round(rows[0]["v"] / rows[0]["l"], 4), basis
    prod = await db.products.find_one({"id": product_id}, {"_id": 0}) or {}
    # FIX-3a (B2a OPN-03, K-OPN-02) — urutan acuan biaya: rata-rata gudang → rata-rata pemilik → HARGA POKOK MASTER
    # produk (`harga_pokok`, field yang dipakai penerimaan & `costing_service`). Dulu field ini dilewati (279 produk
    # ber-`harga_pokok`, 0 ber-`standard_cost`) → roll temuan bernilai 0 tanpa jurnal.
    for k in ("harga_pokok", "standard_cost", "cost_price", "purchase_price", "base_price_cost"):
        if float(prod.get(k) or 0) > 0:
            return float(prod[k]), f"produk.{k}"
    return 0.0, "tidak_ada"


async def _tuntaskan_potong(roll: Dict[str, Any]) -> None:
    """Langkah sesudah panjang roll dipotong, dibaca dari penandanya: tag roll habis dicabut, mutasi ditulis (id tetap),
    penanda dicabut. Aman diulang; juga menyusulkan potongan sesi lain yang prosesnya terhenti."""
    m = roll.get("opname_potong") or {}
    if not m:
        return
    if m.get("habis"):   # FIX-3a (B2a OPN-04) — roll habis lewat opname: tag RFID-nya dicabut
        from services.stock_count_roll_service import retire_tags_of_roll
        await retire_tags_of_roll(roll["id"], f"opname {m['ref']}")
    await db.inventory_movements.update_one({"id": m["mutasi"]["id"]}, {"$setOnInsert": m["mutasi"]}, upsert=True)
    await db.inventory_rolls.update_one({"id": roll["id"], "opname_potong.mutasi.id": m["mutasi"]["id"]},
                                        {"$unset": {"opname_potong": ""}})


async def _sudah_dipotong(ref: str) -> Dict[str, Any]:
    """Potongan baris `ref` yang sudah tercatat di mutasi: jumlah, nilai, roll, dan pesanan yang rollnya terkena."""
    rows = await db.inventory_movements.find({"source_document": ref, "movement_type": "cycle_count_adjustment"},
                                             {"_id": 0}).sort("timestamp", 1).to_list(None)
    return {"applied": round(sum(-float(m["quantity"]) for m in rows), 2),
            "value": round(sum(-float(m["quantity"]) * float(m.get("unit_cost") or 0) for m in rows), 2),
            "touched_orders": sorted({str(m["reserved_order_id"]) for m in rows if m.get("reserved_order_id")}),
            "rolls": [{"roll_id": m["roll_id"], "status": m.get("roll_status", ""), "qty": -float(m["quantity"]),
                       "unit_cost": float(m.get("unit_cost") or 0)} for m in rows]}


async def _shortage(item: Dict[str, Any], warehouse_id: str, need: float, ref: str,
                    tanda: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """WM-08 — potong roll dengan CAS (length & status saat dibaca); balapan → baca ulang, bukan menimpa. Percobaan ulang
    menuntaskan roll yang mutasinya belum tertulis, lalu hanya memotong sisa yang belum tercatat."""
    q = _scope_q(item["product_id"], warehouse_id, item["owner_entity_id"], item.get("bin_id") or "")
    async for r in db.inventory_rolls.find({"product_id": item["product_id"], "warehouse_id": warehouse_id,
                                            "opname_potong.ref": ref}, {"_id": 0}):
        await _tuntaskan_potong(r)
    applied = (await _sudah_dipotong(ref))["applied"]
    from services import pemegang_roll
    dipegang: Dict[str, str] = {}
    hak = await hak_roll.hitung([item["product_id"]], item["owner_entity_id"])   # G5-B — yang belum dijanjikan dipotong dulu
    for _attempt in range(3):
        semua = await db.inventory_rolls.find(q, {"_id": 0}).to_list(10000)
        # PP-06 — roll yang dipegang dokumen (pesanan, bengkel, pindah gudang, retur, sisihan) tidak hilang diam-diam dari dokumennya: selisihnya
        # tinggal, dengan sebabnya, sampai dokumen itu diputus orang. Aturan yang sama dengan opname per roll (`write_off_missing`). Roll yang
        # sebagian panjangnya dipesan hanya dipotong di bagian bebasnya.
        bebas = {r["id"]: round(float(r["length_remaining"]) - float(r.get("length_reserved") or 0), 2) for r in semua}
        dipegang = await pemegang_roll.kalimat([r if bebas[r["id"]] <= EPS else {**r, "length_reservations": []} for r in semua], abaikan=("tahanan", "qc_datang"))
        rolls = [r for r in semua if r["id"] not in dipegang]
        rolls.sort(key=lambda r: (SHORTAGE_ORDER.get(r.get("status"), 9), hak.lain(r["id"]) > EPS, r.get("created_at", ""),
                                  -float(r.get("length_remaining", 0))))
        for r in rolls:
            if need - applied <= EPS:
                break
            await _tuntaskan_potong(r)
            rlen = float(r["length_remaining"])
            take = round(min(bebas[r["id"]], need - applied), 2)
            syarat = {"length_reserved": r["length_reserved"], "length_reservations": r.get("length_reservations")} if float(r.get("length_reserved") or 0) > 0 else TANPA_PEMEGANG
            new_len = round(rlen - take, 2)
            cost = harga_roll.satuan(r)
            pesanan = r.get("reserved_ref") if r.get("status") in ("reserved", "committed", "picked", "packed") else None
            penanda = {"ref": ref, "habis": new_len <= EPS, "mutasi": {
                "id": new_id("mov"), "product_id": item["product_id"], "warehouse_id": warehouse_id,
                "owner_entity_id": item["owner_entity_id"], "movement_type": "cycle_count_adjustment",
                "quantity": -take, "unit": r.get("unit", "meter"), "lot": r.get("lot", ""), "roll_id": r["id"],
                "qty_rolls": 1, "source_document": ref, "unit_cost": cost, "roll_status": r["status"],
                **({"reserved_order_id": str(pesanan.get("id") if isinstance(pesanan, dict) else pesanan)} if pesanan else {}),
                "timestamp": now_iso(), **(tanda or {})}}
            if new_len <= EPS:
                # FIX-10 (SSOT-1) — roll habis lewat opname → `consumed` lewat roll_state (CAS status & panjang
                # seperti dibaca, jejak status roll). Saldo dibangun ulang pemanggil sesudah semua selisih.
                from services import roll_state as _rs
                ok = await _rs.transition(r["id"], "consumed", from_=r["status"], reason=f"opname — selisih kurang ({ref})",
                                          action="cycle_count", ref={"type": "cycle_count", "id": ref},
                                          extra_filter={"length_remaining": r["length_remaining"], **syarat, **harga_roll.syarat(r)},
                                          extra_set={"length_remaining": 0.0, "opname_potong": penanda}, rebuild=False)
            else:
                res = await db.inventory_rolls.update_one(
                    {"id": r["id"], "length_remaining": r["length_remaining"], "status": r["status"], **syarat, **harga_roll.syarat(r)},
                    {"$set": {"length_remaining": new_len, "opname_potong": penanda, "updated_at": now_iso()}})
                ok = res.modified_count == 1
            if not ok:
                continue  # roll berubah bersamaan (mis. reservasi) — lewati, dicoba di putaran berikut
            await _tuntaskan_potong({"id": r["id"], "opname_potong": penanda})
            applied = round(applied + take, 2)
        if need - applied <= EPS:
            break
    sebab = list(dipegang.values())[:5] or ["Barangnya baru saja dipakai atau dipindah orang lain selagi opname ini disetujui. Hitung ulang barang ini."]
    return {**await _sudah_dipotong(ref), "dipegang": sebab if need - applied > EPS else []}


async def jurnal_selisih(source_id: str, entity_id: str, amount_signed: float, label: str, *,
                         tanpa: bool, tanggal: str = "") -> Dict[str, Any]:
    """Jurnal selisih opname satu baris → `{journal_id, tanpa_jurnal?}` (idempoten per `source_id`: jurnal percobaan
    sebelumnya dikembalikan). `tanpa` = hasil `adaptasi_service.penyesuaian_tanpa_jurnal(PT)`."""
    from services import gl_service as gl
    if tanpa:
        return {"journal_id": None, "tanpa_jurnal": True}
    je = await gl.post_cycle_count_variance(source_id=source_id, entity_id=entity_id, amount_signed=amount_signed,
                                            label=label, tanggal=tanggal)
    if not je:   # sudah diposting pada percobaan sebelumnya (atau nilainya nol)
        je = await db.journal_entries.find_one({"source_type": "cycle_count_variance", "source_id": source_id,
                                                "status": {"$ne": "void"}}, {"_id": 0, "id": 1})
    return {"journal_id": (je or {}).get("id")}


async def apply_line(session: Dict[str, Any], item: Dict[str, Any], diff: float, actor: str,
                     zero_cost_reason: str = "") -> Dict[str, Any]:
    """Terapkan selisih SATU baris hitung → roll + movement + jurnal. Hasil: requested/applied/unresolved. Rencananya
    (biaya acuan, tanpa jurnal atau tidak) disimpan di baris sebelum stok berubah; percobaan ulang memakainya lagi."""
    wh, owner = session["warehouse_id"], item["owner_entity_id"]
    ref = f"{session['id']}:{item['id']}"
    label = f"Opname {session.get('name', session['id'])} · {item.get('sku') or item['product_id']}"
    rencana = item.get("adjustment") or {}
    if rencana.get("status") != PROSES:
        cost, basis = await surplus_unit_cost(item["product_id"], wh, owner) if diff > 0 else (0.0, "")
        rencana = {"status": PROSES, "requested": round(diff, 2), "at": now_iso(), "by": actor, "unit_cost": cost,
                   "cost_basis": basis,
                   "tanpa_jurnal": await adaptasi_service.penyesuaian_tanpa_jurnal(owner)}   # G1-I
        await db[COLL].update_one({"id": session["id"], "items.id": item["id"]}, {"$set": {"items.$.adjustment": rencana}})
    tanpa = bool(rencana["tanpa_jurnal"])
    adj: Dict[str, Any] = {"requested": round(diff, 2), "at": now_iso(), "by": actor}
    if diff > 0:
        cost, basis = float(rencana["unit_cost"]), rencana["cost_basis"]
        roll = await create_inbound_roll(item["product_id"], wh, owner, round(diff, 2), bin_id=item.get("bin_id") or None,
                                         roll_id="roll_" + hashlib.sha1(f"{ref}:lebih".encode()).hexdigest()[:12],
                                         acquired_via="cycle_count_adjustment", ref_id=session["id"],
                                         created_by=actor, unit_cost=cost,
                                         movement_meta={"adaptasi": True} if tanpa else None)
        value = round(diff * cost, 2)
        adj.update({"applied": round(diff, 2), "unit_cost": cost, "cost_basis": basis, "value": value,
                    "roll_ids": [roll.get("id")], "zero_cost_reason": zero_cost_reason if cost <= 0 else ""})
    else:
        res = await _shortage(item, wh, -diff, ref, tanda={"adaptasi": True} if tanpa else {})
        adj.update({"applied": -res["applied"], "value": -res["value"], "rolls": res["rolls"],
                    "touched_orders": res["touched_orders"], **({"sebab": " ".join(res["dipegang"])} if res["dipegang"] else {})})
        if res["touched_orders"]:
            try:
                from services.notification_service import notify_cycle_count_hit_reservation
                await notify_cycle_count_hit_reservation(product_id=item["product_id"], warehouse_id=wh, entity_id=owner,
                                                         order_ids=res["touched_orders"], shortage_qty=-diff,
                                                         session_number=session.get("name", ""))
            except Exception:  # noqa: BLE001 — notifikasi bukan bagian kontrak stok
                pass
    await rebuild_balance(item["product_id"], wh, owner)
    await hak_roll.sesudah_fakta([{"product_id": item["product_id"], "owner_entity_id": owner}])
    adj["unresolved"] = round(adj["requested"] - adj["applied"], 2)
    from services.opname_aturan import tanggal_hitung
    adj.update(await jurnal_selisih(ref, owner, adj["value"], label, tanpa=tanpa, tanggal=await tanggal_hitung(item.get("counted_at"), owner)))
    adj["status"] = "applied" if abs(adj["unresolved"]) <= EPS else "exception"
    return adj


async def feasibility(session: Dict[str, Any], lines: List[Tuple[Dict[str, Any], float]], zero_cost_reason: str) -> None:
    """Validasi SEBELUM mutasi: shortage harus tertutup stok eligible scope; surplus biaya 0 butuh alasan."""
    problems: List[str] = []
    nol = 0
    for item, diff in lines:
        if diff < 0:
            have = await scope_qty(item["product_id"], session["warehouse_id"], item["owner_entity_id"], item.get("bin_id") or "")
            if have + EPS < -diff:
                problems.append(f"{item.get('sku')}: kurang {-diff:g} tetapi stok eligible {have:g}")
        elif diff > 0 and not zero_cost_reason:
            cost, _ = await surplus_unit_cost(item["product_id"], session["warehouse_id"], item["owner_entity_id"])
            if cost <= 0:
                problems.append(f"{item.get('sku')}: kelebihan tanpa biaya acuan — isi alasan biaya nol")
                nol += 1
    if problems:
        pesan = "Opname tidak dapat diterapkan: " + "; ".join(problems[:5])
        # G3-A — hanya alasannya yang kurang: layar mengenali tandanya, menanyakannya, lalu meneruskan
        raise HTTPException(status_code=409, detail=pesan if nol < len(problems) else {"code": "alasan_biaya_nol", "message": pesan})
