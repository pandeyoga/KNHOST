"""Lepas roll: satu pintu melepas roll pesanan, sebagian (AS-03 / G5-B) atau semuanya (PP-28, keputusan pemilik A15).

SEMUANYA. Pesanannya tetap hidup sebagai Pending, bukan kembali ke draf: seluruh barangnya tercatat ditunggu, tempatnya di antrean tetap, dan
uang, kode bayar, serta permintaan persetujuannya tetap berlaku karena pesanannya masih akan dikirim. Yang sudah disetujui tetap disetujui; batas
bayarnya berhenti selama tidak ada barang yang ditahan. `pesan_ulang` menahan barangnya lagi tanpa pesanan baru, juga untuk pesanan draf lama.

SEBAGIAN: melepas roll satu baris pesanan, untuk pesanan lain.

Dua cara, dipilih orangnya di jendela "Lepas Reservasi Sebagian":
* "Pesanan yang menunggu paling lama" (bawaan): rollnya bebas dan menjadi hak antrean (`hak_roll`), dibagikan sesudah
  permintaannya dijawab. Siapa penerimanya ditampilkan sebelum disimpan (`tujuan`).
* Pesanan pilihan, untuk yang mendesak: rollnya disisihkan untuk pesanan itu di tulisan yang sama dengan pelepasannya
  (`earmarked_for`, `roll_service.TAHAN_ALIH`), lalu langsung diisikan. Tidak ada saat rollnya bebas tanpa pemilik. Pesanannya
  sedang dibuka orang: rollnya tetap disisihkan dan diisikan begitu kuncinya lepas. Sales pesanan yang terlewati dikabari sekali.

Pesanan asalnya tidak mengambil kembali roll yang dilepasnya (`stok_sejak`); tempatnya di antrean barang berikutnya tetap.
Server mati di tengahnya: `lanjutkan` mengulang dari niat di kunci pesanannya; mutasi, catatan, dan kabarnya ber-id tetap.
"""
from __future__ import annotations

import re
from typing import Any, Dict, List, Optional, Tuple

from fastapi import HTTPException

from core_utils import new_id, now_iso
from db import db
from services import alokasi_pesanan as ap
from services import atomic_claim as saga
from services import baris_pesanan, hak_roll
from services.pesanan_tuntas import kunci_pesanan
from services.roll_service import TAHAN_ALIH, _recompute_reserved_stage, free_length, pending_cuts, rebuild_balance, roll_mentah
from services.so_status import stage_fields

EPS = 0.01
AKSI = "so_rolls_release_partial"
BISA = ("reserved", "waiting_approval", "approved", "waiting_stock")
#: Sudah di gudang: rollnya tidak bisa dilepas lagi, tetapi sisa yang terlanjur dilepas masih bisa dipesan ulang.
SISA = ("confirmed", "partially_picked", "picked", "partially_shipped")
#: Paling banyak sekian pesanan di daftar pilihan; selebihnya dicari dengan nomor atau nama tokonya.
PILIHAN = 20


async def _dipegang(order_id: str, product_id: str) -> List[Dict[str, Any]]:
    """Roll baris itu: yang utuh, dan panjang yang dipesan di roll yang belum dipotong (`pending_cut`)."""
    utuh = await db.inventory_rolls.find(   # FIX-3b (STM-OUT-3) — roll `committed` (SO disetujui) ikut terlihat
        {"reserved_ref.id": order_id, "product_id": product_id, "status": {"$in": ["reserved", "committed"]}}, {"_id": 0}).to_list(1000)
    return utuh + [{"id": p["roll_id"], "roll_no": p["roll_no"], "warehouse_id": p["warehouse_id"], "owner_entity_id": p["owner_entity_id"],
                    "length_remaining": p["qty"], "unit": p["unit"], "lot": p.get("lot"), "pending_cut": True,
                    "reservation_id": p["reservation_id"]} for p in await pending_cuts(order_id) if p["product_id"] == product_id]


def _panjang(rolls: List[Dict[str, Any]]) -> float:
    return round(sum(float(r.get("length_remaining") or 0) for r in rolls), 2)


def _baris_barang(order: Dict[str, Any], product_id: str) -> Dict[str, Any]:
    if order.get("status") not in BISA:
        raise HTTPException(status_code=409, detail="Roll hanya bisa dilepas sebelum pesanannya dikonfirmasi atau diambil gudang.")
    item = next((i for i in order.get("items") or [] if i.get("product_id") == product_id), None)
    if not item:
        raise HTTPException(status_code=404, detail="Barang itu tidak ada di pesanan ini.")
    return item


async def _yang_dilepas(order: Dict[str, Any], product_id: str, roll_ids: List[str]) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    """(dilepas, dipertahankan)."""
    minta = {x for x in roll_ids if x}
    if not minta:
        raise HTTPException(status_code=400, detail="Pilih minimal satu roll yang akan dilepas.")
    ada = await _dipegang(order["id"], product_id)
    hilang = minta - {r["id"] for r in ada}
    if hilang:
        raise HTTPException(status_code=400, detail=f"{len(hilang)} roll tidak sedang dipegang baris ini. Muat ulang pesanannya.")
    return [r for r in ada if r["id"] in minta], [r for r in ada if r["id"] not in minta]


async def _seolah_bebas(dilepas: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Roll-roll itu seandainya sudah dilepas; `length_remaining` = panjang yang dilepas. Yang ditahan (mutu, sengketa) tidak ikut:
    begitu dilepas ia kembali ke tahanannya."""
    from services import roll_hold_service as rh
    n: Dict[str, float] = {}
    for r in dilepas:
        n[r["id"]] = round(n.get(r["id"], 0.0) + float(r["length_remaining"]), 2)
    return [{**r, "status": "available", "reserved_ref": None, "length_remaining": n[r["id"]], "length_reserved": 0.0, "length_reservations": []}
            async for r in db.inventory_rolls.find({"id": {"$in": list(n)}}, {"_id": 0}) if not rh.aktif(r)]


# ── sebelum disimpan: siapa yang menerimanya ────────────────────────────────────────────────────────────────────────
async def tujuan(order: Dict[str, Any], product_id: str, roll_ids: List[str], cari: str = "") -> Dict[str, Any]:
    """{"dilepas", "bawaan": [{so_id, number, customer_name, qty}] = penerimanya bila tidak dipilih, "sisa" = yang tidak ditunggu
    siapa pun, "pilihan": [{…, butuh, qty, created_at}] = pesanan Pending yang bisa memakainya, tertua dulu}."""
    from services.backorder_service import ACTIVE
    _baris_barang(order, product_id)
    dilepas, _ = await _yang_dilepas(order, product_id, roll_ids)
    pt, bebas = order.get("entity_id") or "", await _seolah_bebas(dilepas)
    total = _panjang(bebas)
    kini = [r for r in await roll_mentah([product_id], pt) if free_length(r) > EPS]
    tambah = {r["id"]: r for r in bebas}
    nanti = [{**r, "length_reserved": round(float(r.get("length_reserved") or 0) - tambah.pop(r["id"])["length_remaining"], 4)}
             if r["id"] in tambah else r for r in kini] + list(tambah.values())
    dulu, hak = await hak_roll.hitung([product_id], pt, kini), await hak_roll.hitung([product_id], pt, nanti, tanpa_pesanan=order["id"])
    dapat = {so: round(sum(hak.milik(so).values()) - sum(dulu.milik(so).values()), 2) for so, _, _ in hak.pemilik()}
    bawaan = [(so, n) for so, n in dapat.items() if n > EPS]
    q: Dict[str, Any] = {"has_backorder": True, "status": {"$in": ACTIVE}, "entity_id": pt, "id": {"$ne": order["id"]},
                         "backorders": {"$elemMatch": {"product_id": product_id, "backorder_qty": {"$gt": EPS}, "status": {"$ne": "fulfilled"}}}}
    if cari.strip():
        pola = {"$regex": re.escape(cari.strip()), "$options": "i"}
        q["$or"] = [{"number": pola}, {"customer_name": pola}]
    kolom = {"_id": 0, "id": 1, "number": 1, "customer_name": 1, "created_at": 1, "backorders": 1}
    calon = await db.sales_orders.find(q, kolom).sort("created_at", 1).to_list(PILIHAN)
    pakai = await hak_roll.bisa_memakai(product_id, pt, bebas, [o["id"] for o in calon]) if calon and bebas else {}
    sebut = {o["id"]: o for o in calon}
    sebut.update({o["id"]: o async for o in db.sales_orders.find({"id": {"$in": [so for so, _ in bawaan if so not in sebut]}}, kolom)})
    return {"dilepas": total, "sisa": round(max(total - sum(n for _, n in bawaan), 0.0), 2),
            "bawaan": [{"so_id": so, "number": sebut[so].get("number"), "customer_name": sebut[so].get("customer_name") or "", "qty": n}
                       for so, n in bawaan if so in sebut],
            "pilihan": [{"so_id": o["id"], "number": o.get("number"), "customer_name": o.get("customer_name") or "", "qty": pakai[o["id"]],
                         "butuh": round(sum(float(b.get("backorder_qty") or 0) for b in o["backorders"]
                                            if b.get("product_id") == product_id and b.get("status") != "fulfilled"), 2),
                         "created_at": o.get("created_at")} for o in calon if pakai.get(o["id"], 0.0) > EPS]}


async def _bukan_diajukan_batal(order_id: str, actor: Dict[str, Any]) -> None:
    """PP-27 (PG-034) — orang tidak melepas roll pesanan yang sedang diajukan batal atau tutup sisa; batas tahan yang lewat tetap berjalan."""
    if actor.get("role") != SISTEM["role"]:
        from services import so_cancel_service
        await so_cancel_service.assert_not_pending(order_id)


# ── melepas ─────────────────────────────────────────────────────────────────────────────────────────────────────────
async def lepas(order: Dict[str, Any], product_id: str, roll_ids: List[str], alasan: str, actor: Dict[str, Any],
                penerima: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """Lepas roll-roll itu dari baris pesanan ini. `penerima` = pesanan Pending pilihan orangnya (sudah diperiksa aksesnya), None =
    yang menunggu paling lama. → pesanan asal sesudahnya, dengan `dialihkan` bila ada penerima pilihan."""
    async with kunci_pesanan(order["id"], "melepas roll"):
        order = await db.sales_orders.find_one({"id": order["id"]}, {"_id": 0})
        await _bukan_diajukan_batal(order["id"], actor)
        _baris_barang(order, product_id)
        dilepas, _ = await _yang_dilepas(order, product_id, roll_ids)
        lewat: List[str] = []
        if penerima:
            sisa = _panjang(dilepas) - await _periksa_penerima(order, product_id, dilepas, penerima)
            for b in (await tujuan(order, product_id, roll_ids))["bawaan"]:   # yang tidak lagi kebagian karena pilihan ini
                if b["so_id"] != penerima["id"]:
                    lewat += [b["so_id"]] if b["qty"] > sisa + EPS else []
                    sisa -= min(sisa, b["qty"])
        doc = await saga.claim_terbaca("sales_orders", order, AKSI, precondition={"status": order["status"]}, actor=actor.get("name", ""), niat={
            "id": new_id("rel"), "product_id": product_id, "roll_ids": sorted({r["id"] for r in dilepas}), "alasan": alasan, "waktu": now_iso(),
            "untuk": {"id": penerima["id"], "number": penerima.get("number") or ""} if penerima else None, "lewat": lewat,
            "rolls": [{k: r.get(k) for k in ("id", "roll_no", "warehouse_id", "owner_entity_id", "length_remaining", "unit", "lot",
                                             "reservation_id", "status")} for r in dilepas],
            "pelaku": {k: actor.get(k) for k in ("id", "name", "role") if actor.get(k)}})
        return await _jalankan(doc)


async def _periksa_penerima(order: Dict[str, Any], product_id: str, dilepas: List[Dict[str, Any]], penerima: Dict[str, Any]) -> float:
    """→ panjang yang akan diterimanya."""
    from services.backorder_service import ACTIVE
    nomor = penerima.get("number") or "Pesanan itu"
    if penerima["id"] == order["id"]:
        raise HTTPException(status_code=409, detail="Pilih pesanan lain sebagai penerimanya.")
    if penerima.get("entity_id") != order.get("entity_id"):
        raise HTTPException(status_code=409, detail=f"{nomor} milik PT lain. Pindahkan barangnya lewat pembelian antar-PT.")
    kurang = sum(float(b.get("backorder_qty") or 0) for b in penerima.get("backorders") or []
                 if b.get("product_id") == product_id and b.get("status") != "fulfilled")
    if penerima.get("status") not in ACTIVE or kurang <= EPS:
        raise HTTPException(status_code=409, detail=f"{nomor} tidak sedang menunggu barang ini. Pilih pesanan lain.")
    pakai = await hak_roll.bisa_memakai(product_id, order.get("entity_id") or "", await _seolah_bebas(dilepas), [penerima["id"]])
    if pakai.get(penerima["id"], 0.0) <= EPS:
        raise HTTPException(status_code=409, detail=(
            f"Roll itu tidak bisa dipakai {nomor}: lot, mutu, atau kota gudangnya tidak cocok dengan permintaan tokonya. "
            "Pilih roll atau pesanan lain."))
    return pakai[penerima["id"]]


async def lanjutkan(doc: Dict[str, Any], _aktor: Dict[str, Any]) -> Dict[str, Any]:
    """Pelanjut `niat.PELANJUT_KUNCI`: servernya mati selagi melepas."""
    from services import niat
    async with kunci_pesanan(doc["id"], "melepas roll"):
        return await _jalankan(await niat.ambil_kunci("sales_orders", doc, AKSI))


async def _jalankan(order: Dict[str, Any]) -> Dict[str, Any]:
    kunci = order[saga.LOCK]
    n, oid = kunci["niat"], order["id"]
    if not any(e.get("id") == n["id"] for e in order.get("reservation_releases") or []):
        try:
            await _bebaskan(oid, n)
            order = await _simpan(order, n)
        except Exception as exc:
            await saga.mark_failed("sales_orders", oid, str(getattr(exc, "detail", None) or exc))
            raise
    dapat = await _serahkan(order, n) if n["untuk"] else 0.0
    await saga.release("sales_orders", oid, kunci["token"])
    order.pop(saga.LOCK, None)
    return {**order, "dialihkan": {**n["untuk"], "qty": dapat}} if n["untuk"] else order


async def _bebaskan(oid: str, n: Dict[str, Any]) -> None:
    """Roll dilepas dari pesanan asal; untuk penerima pilihan, disisihkan untuknya di tulisan yang sama. Aman diulang."""
    from services import pembagian, roll_state
    pid, who = n["product_id"], n["pelaku"].get("name") or ""
    sisih = {"type": "order", "id": n["untuk"]["id"], "name": n["untuk"]["number"], "note": f"Dialihkan oleh {who}: {n['alasan']}",
             "by": who, "at": n["waktu"], "source": TAHAN_ALIH} if n["untuk"] else None
    segmen = {(r["warehouse_id"], r["owner_entity_id"]) for r in n["rolls"]}
    await pembagian.catat((pt, pid) for _, pt in segmen)
    for r in n["rolls"]:
        if r["reservation_id"]:   # WM-02 — panjang yang dipesan di roll yang belum dipotong: rollnya sendiri tidak berpindah
            await db.inventory_rolls.update_one({"id": r["id"], "length_reservations.id": r["reservation_id"]}, [
                {"$set": {"length_reservations": {"$filter": {"input": "$length_reservations", "as": "r",
                                                              "cond": {"$ne": ["$$r.id", r["reservation_id"]]}}}, "updated_at": now_iso(),
                          **({"earmarked_for": {"$ifNull": ["$earmarked_for", {"$literal": sisih}]}} if sisih else {})}},
                _recompute_reserved_stage()])
        else:
            await roll_state.transition(r["id"], "available", from_=["reserved", "committed"], actor=who, action="release_partial",
                                        reason=f"lepas reservasi sebagian: {n['alasan']}", ref={"type": "sales_order", "id": oid},
                                        extra_filter={"reserved_ref.id": oid},
                                        extra_set={"reserved_ref": None, **({"earmarked_for": sisih} if sisih else {})}, rebuild=False)
        await db.inventory_movements.update_one({"id": f"{n['id']}_{r['reservation_id'] or r['id']}"}, {"$setOnInsert": {
            "id": f"{n['id']}_{r['reservation_id'] or r['id']}", "product_id": pid, "warehouse_id": r["warehouse_id"],
            "owner_entity_id": r["owner_entity_id"], "movement_type": "release_reservation",
            "quantity": round(float(r["length_remaining"] or 0), 2), "unit": r["unit"] or "meter", "lot": r["lot"] or "", "roll_id": r["id"],
            "qty_rolls": 1, "source_document": oid, "timestamp": n["waktu"],
            "note": f"Lepas reservasi sebagian oleh {who}: {n['alasan']}"}}, upsert=True)
    for wid, pt in segmen:
        await rebuild_balance(pid, wid, pt)


async def _simpan(order: Dict[str, Any], n: Dict[str, Any]) -> Dict[str, Any]:
    from dependencies import audit
    pid, who, oid = n["product_id"], n["pelaku"].get("name") or "", order["id"]
    item = next(i for i in order["items"] if i.get("product_id") == pid)
    sisa = await _dipegang(oid, pid)
    dilepas, dipegang = _panjang(n["rolls"]), _panjang(sisa)
    baru, kurang = await baris_pesanan.susun(
        await ap.dari_pesanan(order), order, pid, sisa, {w["id"]: w async for w in db.warehouses.find({}, {"_id": 0})},
        f"{len(n['roll_ids'])} roll dilepas sebagian oleh {who} ({dilepas:g}) — {len(sisa)} roll dipertahankan.", {"stok_sejak": now_iso()})
    alokasi = [a for a in order.get("allocations") or [] if a.get("product_id") != pid] + baru
    tunggu = [b for b in order.get("backorders") or [] if b.get("product_id") != pid] + kurang
    catatan = {"id": n["id"], "product_id": pid, "sku": item.get("sku", ""), "product_name": item.get("product_name", ""),
               "roll_ids": n["roll_ids"], "roll_nos": [r["roll_no"] or "" for r in n["rolls"]], "qty": dilepas, "unit": item.get("unit", ""),
               "by": who, "by_id": n["pelaku"].get("id") or "", "at": n["waktu"], "reason": n["alasan"], "untuk": n["untuk"], **_siap(order)}
    ubah = {"items": order["items"], "allocations": alokasi, "backorders": tunggu,
            "has_backorder": any(float(b.get("backorder_qty") or 0) > EPS for b in tunggu),
            "is_split_warehouse": len({a["warehouse_id"] for a in alokasi}) > 1,
            "has_mixed_lot": any(a.get("lot_mode") == "mixed" for a in alokasi), "updated_at": now_iso()}
    if not alokasi:   # PP-28 — roll terakhirnya: sama dengan melepas semuanya
        ubah["status"] = status_tanpa_roll(order["status"])
        if (order.get("pay_hold") or {}).get("due_at"):
            ubah["pay_hold"] = {k: v for k, v in order["pay_hold"].items() if k != "due_at"}
    ubah.update(stage_fields({**order, **ubah}))
    saved = await ap.simpan_pesanan({"id": oid, **saga.milik(order)}, {"$set": ubah, "$push": {"reservation_releases": catatan}},
                                    hanya_dari=order["status"])
    await audit(who, "so_rolls_released_partial", "sales_order", oid, {
        "product_id": pid, "released": len(n["roll_ids"]), "kept": len(sisa), "qty": dilepas, "reserved_qty": dipegang,
        "backorder_qty": round(sum(b["backorder_qty"] for b in kurang), 2), "untuk": (n["untuk"] or {}).get("number", "")}, reason=n["alasan"])
    return saved


async def _serahkan(order: Dict[str, Any], n: Dict[str, Any]) -> float:
    """Isikan roll yang disisihkan ke penerima pilihan. Yang tidak terpakai bebas lagi untuk antrean. → panjang yang diterimanya."""
    from services import alert_ops_service as ops
    from services.backorder_service import _fill_order, _masih_bebas, lepas_sisa_alih, tandai_tertunda
    pid, pt, untuk = n["product_id"], order.get("entity_id") or "", n["untuk"]
    saring = {"id": {"$in": n["roll_ids"]}, "earmarked_for.id": untuk["id"], "earmarked_for.source": TAHAN_ALIH}
    # P1-G — roll yang sudah habis dibagi ke beberapa baris penerimanya tidak diisikan lagi (pelanjut sesudah server mati)
    rolls = await _masih_bebas(await db.inventory_rolls.distinct("id", saring))
    r: Dict[str, Any] = {"got": 0.0}
    if rolls:
        r = await _fill_order({"id": untuk["id"]}, pid, pt, cap=_panjang(n["rolls"]), actor_name=n["pelaku"].get("name") or "system",
                              reason=f"Dialihkan dari {order.get('number')}: {n['alasan']}", roll_ids=[x for x in n["roll_ids"] if x in rolls],
                              saring_lot=True)
    if r.get("busy"):   # sedang dibuka orang: rollnya tetap disisihkan, diisikan begitu kuncinya lepas
        await tandai_tertunda(untuk["id"], pid)
    else:
        await lepas_sisa_alih(untuk["id"], pid, pt)
    async for o in db.sales_orders.find({"id": {"$in": n["lewat"]}}, {"_id": 0}):
        await ops.notify_dilewati(o, pid, n)
    return r["got"]


# ── lepas semuanya: pesanannya tetap hidup sebagai Pending ──────────────────────────────────────────────────────────
#: Isian alamatnya untuk semua barang sekaligus: `/items/semua/release-rolls`.
SEMUA = "semua"
AKSI_SEMUA = "release_reservation"
SISTEM = {"id": "", "name": "Sistem", "role": "system"}


async def lepas_semua(order: Dict[str, Any], alasan: str, actor: Dict[str, Any], *, syarat: Optional[Dict[str, Any]] = None,
                      batas_tunggu: str = "", tunggu: float = 8.0) -> Dict[str, Any]:
    """Semua roll pesanan ini lepas; pesanannya tetap hidup (A15). `syarat` = keadaan yang harus masih berlaku saat diklaim. `batas_tunggu`
    (C32) = batas menunggu manajer yang lewat; salesnya dan penyetujunya dikabari sekali."""
    from services import niat
    async with kunci_pesanan(order["id"], "melepas roll", tunggu=tunggu):   # PINDAH-1 — rollnya tidak keburu dikirim ke gudang lain di tengahnya
        if order.get("status") not in BISA:
            raise HTTPException(status_code=409, detail="Roll hanya bisa dilepas sebelum pesanannya dikonfirmasi atau diambil gudang.")
        await _bukan_diajukan_batal(order["id"], actor)
        if not batas_tunggu and not await _memegang(order):   # ditekan dua kali, atau semuanya memang masih Pending
            raise HTTPException(status_code=409, detail="Pesanan ini tidak sedang menahan roll apa pun. Muat ulang untuk melihat keadaannya.")
        kunci = await saga.claim("sales_orders", order["id"], AKSI_SEMUA, precondition={"status": order["status"], **(syarat or {})}, actor=actor["name"],
                                 niat={"perbuatan": new_id("lpr"), "dari": order["status"], "alasan": alasan, "waktu": now_iso(),
                                       "batas_tunggu": batas_tunggu, "pelaku": niat.pelaku(actor)})
        return await niat.jalankan("sales_orders", kunci, _tuntaskan_lepas_semua)


async def _memegang(order: Dict[str, Any]) -> bool:
    """Ada roll (utuh, sebagian panjangnya, atau sedang di jalan) yang masih atas nama pesanan ini, atau masih tertulis di pembagiannya."""
    kini = await db.sales_orders.find_one({"id": order["id"]}, {"_id": 0, "allocations.quantity": 1}) or {}
    return any(float(a.get("quantity") or 0) > EPS for a in kini.get("allocations") or []) or bool(
        await db.inventory_rolls.find_one({"$or": [{"reserved_ref.id": order["id"]}, {"length_reservations.ref.id": order["id"]}]}, {"_id": 1}))


async def lanjutkan_lepas_semua(doc: Dict[str, Any], _aktor: Dict[str, Any]) -> Dict[str, Any]:
    from services import niat
    async with kunci_pesanan(doc["id"], "melepas roll"):
        return await niat.teruskan("sales_orders", doc, AKSI_SEMUA, _tuntaskan_lepas_semua)


async def _tuntaskan_lepas_semua(order: Dict[str, Any], n: Dict[str, Any]) -> Dict[str, Any]:
    """G7-T2 — roll lepas lalu pesanannya dicatat Pending, di bawah satu kunci; aman diulang. Dulu server yang mati di antaranya
    meninggalkan pesanan "dipesan" yang rollnya sudah bebas."""
    from dependencies import audit
    from services.roll_service import dilepas_dari, release_order_rolls
    order_id, alasan, who = order["id"], n.get("alasan") or "", n["pelaku"]["name"]
    if not any(e.get("perbuatan") == n["perbuatan"] for e in order.get("reservation_releases") or []):
        await release_order_rolls(order_id, kunci=n["perbuatan"], why=alasan)   # di level ROLL (KN_15)
        ubah = await _isi_tanpa_roll(order, n)
        hasil = await ap.simpan_pesanan({"id": order_id, **saga.milik(order)}, ubah, hanya_dari=n["dari"])
        if not hasil:
            await saga.tolak_kalah("sales_orders", order_id)
    else:   # diteruskan: ekor tulisan statusnya yang mungkin belum jalan
        hasil = dict(order)
        await ap.rapikan_tahanan(order)
        await ap.bagikan_ulang(order)
    if order[saga.LOCK].get("sejak"):   # rollnya mungkin sudah lepas semua tetapi saldonya belum dihitung
        await dilepas_dari(order_id, n["perbuatan"])
    await audit(who, "reservation_released", "sales_order", order_id, {"status": hasil["status"], "note": "Semua roll dilepas"}, reason=alasan)
    if n.get("batas_tunggu") and any(e.get("perbuatan") == n["perbuatan"] and e["qty"] > EPS for e in hasil.get("reservation_releases") or []):
        from services.notification_service import kabari_lepas_menunggu
        await kabari_lepas_menunggu(hasil, n["perbuatan"])
    hasil.pop(saga.LOCK, None)
    return hasil


def _siap(order: Dict[str, Any]) -> Dict[str, bool]:
    """Pesanan khusus yang tugasnya tinggal menunggu bayar atau putusan saat rollnya dilepas (`syarat_kirim.khusus_siap`)."""
    return {"siap": True} if order.get("source_special_order_id") and order.get("tugas_tertahan") else {}


async def _isi_tanpa_roll(order: Dict[str, Any], n: Dict[str, Any]) -> Dict[str, Any]:
    """Tulisan pesanan yang semua rollnya baru saja lepas: tiap barisnya ditunggu penuh, dan catatan siapa, kapan, dan alasannya."""
    who, kapan = n["pelaku"]["name"], n.get("waktu") or now_iso()
    semula: Dict[str, List[Dict[str, Any]]] = {}
    for a in order.get("allocations") or []:
        semula.setdefault(a.get("product_id") or "", []).append(a)
    ctx, gudang, tunggu = await ap.dari_pesanan(order), {}, []
    barang = list(dict.fromkeys(i["product_id"] for i in order.get("items") or [] if i.get("product_id") and not i.get("is_sample")))
    for pid in barang:
        _alokasi, kurang = await baris_pesanan.susun(ctx, order, pid, [], gudang, "", {"stok_sejak": now_iso()})   # sesudah rollnya lepas
        tunggu += kurang
    catatan = [{"id": new_id("rel"), "perbuatan": n["perbuatan"], "semua": True, "product_id": pid, "sku": it.get("sku", ""),
                "product_name": it.get("product_name", ""), "roll_ids": [r.get("roll_id") for a in semula.get(pid, []) for r in a.get("rolls") or []],
                "roll_nos": [r.get("roll_no") or "" for a in semula.get(pid, []) for r in a.get("rolls") or []],
                "qty": round(sum(float(a.get("quantity") or 0) for a in semula.get(pid, [])), 2), "unit": it.get("base_unit") or it.get("unit", ""),
                "by": who, "by_id": n["pelaku"].get("id") or "", "at": kapan, "reason": n.get("alasan") or "", "untuk": None, **_siap(order)}
               for pid in barang or [""] for it in [next((i for i in order.get("items") or [] if i.get("product_id") == pid), {})]]
    isi = {"items": order.get("items") or [], "allocations": [], "backorders": tunggu, "has_backorder": bool(tunggu), "is_split_warehouse": False,
           "has_mixed_lot": False, "updated_at": now_iso(), "status": status_tanpa_roll(n["dari"])}
    lepas_batas = {"pay_hold": {k: v for k, v in order["pay_hold"].items() if k != "due_at"}} if (order.get("pay_hold") or {}).get("due_at") else {}
    isi.update(lepas_batas)
    isi.update(stage_fields({**order, **isi}))
    return {"$set": isi, "$push": {"reservation_releases": {"$each": [c for c in catatan if c["qty"] > EPS] or catatan[:1]}}}


def status_tanpa_roll(status: str) -> str:
    """Status pesanan yang tidak lagi memegang satu roll pun: Pending. Yang sudah disetujui tetap disetujui (keputusannya tidak diulang)."""
    return status if status == "approved" else "waiting_stock"


# ── dipesan ulang ───────────────────────────────────────────────────────────────────────────────────────────────────
#: Tanda "sudah diminta lagi, barangnya belum selesai dibagikan": ditulis bersama perubahannya, dicabut di akhir. Yang tertinggal (server mati)
#: diteruskan `teruskan_pesan_ulang`, dan boleh ditekan lagi.
DIMINTA = "pesan_ulang_pada"


def bisa_dipesan_ulang(order: Dict[str, Any]) -> bool:
    """Barangnya pernah dilepas orang dan belum diminta lagi, atau pesanan draf lama (dari "Lepas reservasi" yang sudah ditutup). Juga sisa
    pesanan yang barang lainnya sudah di gudang: tugas ambilnya menyusul."""
    if order.get("status") == "draft" or order.get(DIMINTA):
        return True
    return order.get("status") in (*BISA, *SISA) and any(b.get("stok_sejak") and b.get("status") != "fulfilled" and float(b.get("backorder_qty") or 0) > EPS
                                               for b in order.get("backorders") or [])


async def pesan_ulang(order: Dict[str, Any], actor: Dict[str, Any]) -> Dict[str, Any]:
    """Barang pesanan ini ditahan lagi dari stok yang ada sekarang, tanpa membuat pesanan baru; yang belum ada tetap ditunggu. Pembagiannya
    sama dengan pesanan lain: yang menunggu lebih lama didahulukan. Pesanan draf lama hidup lagi, dan roll yang masih dikuncinya ikut tercatat.
    Aman ditekan dua kali dan aman bila servernya mati (`DIMINTA`). → {pesanan, ditahan, kurang}."""
    from dependencies import audit
    order_id = order["id"]
    async with kunci_pesanan(order_id, "memesan ulang barangnya"):
        order = await db.sales_orders.find_one({"id": order_id}, {"_id": 0}) or {}
        if not bisa_dipesan_ulang(order):
            raise HTTPException(status_code=409, detail="Barang pesanan ini sudah diminta lagi atau sudah ditahan. Muat ulang untuk melihat keadaannya.")
        dari = order["status"]
        if not order.get(DIMINTA):
            ubah = await _hidupkan_draf(order) if dari == "draft" else {
                "backorders": [{k: v for k, v in b.items() if k != "stok_sejak"} for b in order["backorders"]]}
            ubah.update({"updated_at": now_iso(), DIMINTA: now_iso()})
            ubah.update(stage_fields({**order, **ubah}))
            # tidak ada yang berubah sejak dibaca di sini, dan tidak sedang dipegang proses lain
            if not await ap.simpan_pesanan({"id": order_id, "updated_at": order.get("updated_at")}, {"$set": ubah}, aktor=actor, hanya_dari=dari,
                                           catatan="Barangnya dipesan ulang"):
                await saga.tolak_kalah("sales_orders", order_id)
            await audit(actor.get("name", ""), "reservation_requested_again", "sales_order", order_id, {"dari": dari, "status": ubah.get("status") or dari})
    kini = await _bagikan_yang_diminta(order, actor)
    return {**kini, "ditahan": round(sum(float(a.get("quantity") or 0) for a in kini.get("allocations") or []), 2),
            "kurang": round(sum(float(b.get("backorder_qty") or 0) for b in kini.get("backorders") or [] if b.get("status") != "fulfilled"), 2)}


async def _bagikan_yang_diminta(order: Dict[str, Any], actor: Dict[str, Any]) -> Dict[str, Any]:
    from services import syarat_kirim
    from services.backorder_service import auto_fulfill_backorders
    order_id = order["id"]
    for pid in dict.fromkeys(i["product_id"] for i in order.get("items") or [] if i.get("product_id") and not i.get("is_sample")):
        await auto_fulfill_backorders(pid, order.get("entity_id") or "", reason=f"Dipesan ulang oleh {actor.get('name') or 'Sistem'}")
    kini = await db.sales_orders.find_one({"id": order_id}, {"_id": 0}) or {}
    if kini.get("status") == "approved" or syarat_kirim.khusus_siap(kini):
        await syarat_kirim.lanjutkan_aman(order_id, actor, "barangnya dipesan ulang")   # sudah diperiksa: langsung ke gudang bila syarat bayarnya terpenuhi
    await db.sales_orders.update_one({"id": order_id}, {"$unset": {DIMINTA: ""}})
    return await db.sales_orders.find_one({"id": order_id}, {"_id": 0}) or {}


async def teruskan_pesan_ulang() -> int:
    """Penyapu (`syarat_kirim.sapu`): yang diminta lagi dan belum selesai dibagikan. Yang ternyata masih berjalan tidak terganggu: pembagiannya
    berkunci dan hanya mengisi yang kurang. → banyaknya yang diteruskan."""
    n = 0
    for o in await db.sales_orders.find({DIMINTA: {"$exists": True}}, {"_id": 0}).to_list(None):
        await _bagikan_yang_diminta(o, SISTEM)
        n += 1
    return n


async def _hidupkan_draf(order: Dict[str, Any]) -> Dict[str, Any]:
    """Isi pesanan draf lama dari roll yang benar-benar masih dikuncinya (bisa nol, bisa sebagian)."""
    ctx = await ap.dari_pesanan(order)
    gudang = {w["id"]: w async for w in db.warehouses.find({}, {"_id": 0})}
    alokasi: List[Dict[str, Any]] = []
    tunggu: List[Dict[str, Any]] = []
    contoh = any(i.get("is_sample") for i in order.get("items") or [])
    for pid in dict.fromkeys(i["product_id"] for i in order.get("items") or [] if i.get("product_id") and not i.get("is_sample")):
        a, k = await baris_pesanan.susun(ctx, order, pid, await _dipegang(order["id"], pid), gudang, "Masih dipegang sejak sebelum pesanannya menjadi draf.")
        alokasi += a
        tunggu += k
    return {"items": order.get("items") or [], "allocations": alokasi, "backorders": tunggu, "has_backorder": bool(tunggu),
            "is_split_warehouse": len({a["warehouse_id"] for a in alokasi}) > 1, "has_mixed_lot": any(a.get("lot_mode") == "mixed" for a in alokasi),
            "status": "reserved" if alokasi or contoh else "waiting_stock"}
