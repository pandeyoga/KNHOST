"""G4-A — menerbitkan surat jalan: satu nomor per KIRIMAN per ARMADA (surat jalan selalu milik satu PT, PT pesanannya).

  rancang(...)     baca saja: roll yang sudah diambil dibagi ke armada menurut perjalanan yang disusun logistik
  terbitkan(...)   terbitkan semuanya; pengiriman logistik tiap armada lahir bersama surat jalannya
  lanjutkan(...)   pelanjut proses yang mati di tengah (jenis niat `terbit_sj`)

Yang tertulis di surat jalan = roll yang benar-benar dimuat armada itu. Roll dibagi dari hasil pindai gudang; petugas boleh
memilih sendiri roll mana naik armada mana (`muat`). Yang tidak kebagian armada tetap di gudang dan disebut di jawabannya.

TAHAN MATI. Rancangan lengkap (roll per armada, id surat jalan) ditulis sebagai niat sebelum roll pertama bergerak. Nomor
tiap surat jalan dicatat sebelum dipakai, jadi meneruskan memakai nomor yang sama. Dua klik: yang kedua menunggu kunci
pesanan, lalu tidak menemukan barang yang siap dikirim.
"""
from __future__ import annotations

from typing import Any, Dict, List, Optional

from fastapi import HTTPException

from core_utils import new_id
from db import db
from services import rencana_kirim as rk
from services.pesanan_tuntas import kunci_pesanan
from services.rencana_tugas import _pas, _sen

JENIS = "terbit_sj"
EPS = 0.01
BERJALAN = ("pending", "failed")


# ── isi satu kiriman untuk surat jalannya ───────────────────────────────────────────────────────────────────────────
async def kiriman_tugas(task: Dict[str, Any]) -> Dict[str, Any]:
    """Potret kiriman untuk surat jalan tugas ini: alamat, cara, dan id kiriman."""
    from services.alamat_cetak import potret_alamat, potret_kiriman
    order = await db.sales_orders.find_one({"id": task.get("order_id") or "__none__"}, {"_id": 0})
    r = rk.satu(order, task.get("rencana_id") or "") if order else None
    if not r:
        return {"ship_to": await potret_kiriman(task.get("order_id") or ""), "rencana_id": task.get("rencana_id") or "",
                "fulfillment_method": (order or {}).get("fulfillment_method") or "kirim"}
    pelanggan = await db.customers.find_one({"id": order.get("customer_id")}, {"_id": 0, "addresses": 1, "pic_name": 1, "phone": 1,
                                                                               "contacts": 1})
    return {"ship_to": potret_alamat(r["alamat"], pelanggan), "rencana_id": r["id"], "fulfillment_method": r["cara"],
            "rencana_tanggal": r["tanggal"]}


async def digantikan_oleh(task_id: str, rolls: List[Dict[str, Any]]) -> Dict[str, Any]:
    """Surat jalan batal terakhir yang rollnya dibawa surat jalan baru ini; {} bila rollnya memang roll lain."""
    lama = await db.shipments.find_one({"task_id": task_id, "status": "cancelled", "rolls.roll_id": {"$in": [x["roll_id"] for x in rolls or []]}},
                                       {"_id": 0, "id": 1, "shipment_no": 1}, sort=[("batal.pada", -1)])
    return {"menggantikan": lama} if lama else {}


# ── membagi roll ke armada ──────────────────────────────────────────────────────────────────────────────────────────
async def _tugas_siap(order_id: str, warehouse_id: str, rencana_id: str = "") -> List[Dict[str, Any]]:
    from services.shipment_service import NON_DISPATCHABLE
    q: Dict[str, Any] = {"order_id": order_id, "warehouse_id": warehouse_id, "flow_type": "outbound",
                         "status": {"$nin": list(NON_DISPATCHABLE)}}
    if rencana_id:
        q["rencana_id"] = rencana_id
    rows = await db.wms_tasks.find(q, {"_id": 0}).sort([("created_at", 1), ("id", 1)]).to_list(500)
    return [t for t in rows if round(min(float(t.get("quantity") or 0), float(t.get("picked_qty") or 0))
                                     - float(t.get("shipped_qty") or 0), 2) > EPS]


async def _roll_siap(tasks: List[Dict[str, Any]]) -> Dict[str, List[Dict[str, Any]]]:
    """{tugas: [roll yang sudah dipindai dan belum berangkat]}."""
    from services.shipment_service import picked_roll_ids
    per = {t["id"]: picked_roll_ids(t) for t in tasks}
    ids = [r for rs in per.values() for r in rs]
    rolls = {r["id"]: r async for r in db.inventory_rolls.find(
        {"id": {"$in": ids}}, {"_id": 0, "id": 1, "roll_no": 1, "length_remaining": 1, "unit": 1, "lot": 1})}
    return {tid: [{"roll_id": x, "roll_no": rolls[x].get("roll_no", ""), "lot": rolls[x].get("lot", ""),
                   "panjang": round(float(rolls[x].get("length_remaining") or 0), 2), "satuan": rolls[x].get("unit", "")}
                  for x in rs if x in rolls and float(rolls[x].get("length_remaining") or 0) > EPS] for tid, rs in per.items()}


async def _armada(order_id: str) -> Dict[str, List[Dict[str, Any]]]:
    """{kiriman: [perjalanan yang disusun + muatannya]} pesanan ini, urut nomor."""
    out: Dict[str, List[Dict[str, Any]]] = {}
    async for p in db.perjalanan_kirim.find({"status": "disusun", "muatan.order_id": order_id}, {"_id": 0}).sort("number", 1):
        for m in p["muatan"]:
            if m["order_id"] == order_id:
                out.setdefault(m["rencana_id"], []).append({**p, "baris": m.get("baris") or []})
    return out


async def tolak_per_tugas(task: Dict[str, Any]) -> None:
    """Kirim per barang tidak dipakai bila kirimannya sudah dimuat ke perjalanan: surat jalan armada itu harus utuh."""
    order = await db.sales_orders.find_one({"id": task.get("order_id") or "__none__"}, {"_id": 0})
    semua = rk.baca(order) if order else []
    armada = await _armada(order["id"]) if order else {}
    trip = armada.get((task.get("rencana_id") or "") if len(semua) > 1 else (semua[0]["id"] if semua else ""))
    if trip:
        raise rk.galat("ADA_PERJALANAN", f"Kiriman ini sudah masuk perjalanan {trip[0]['number']}. Terbitkan surat jalannya sekaligus "
                                         "lewat Kirim satu pesanan, atau dari perjalanan itu.", 409)


async def _sudah_termuat(perjalanan_ids: List[str], order_id: str, rencana_id: str) -> Dict[tuple, float]:
    """{(perjalanan, barang): jumlah} yang surat jalannya sudah terbit untuk armada itu."""
    out: Dict[tuple, float] = {}
    async for s in db.shipments.find({"perjalanan_id": {"$in": perjalanan_ids}, "order_id": order_id, "rencana_id": rencana_id,
                                      "status": {"$nin": ["cancelled", "void"]}}, {"_id": 0, "perjalanan_id": 1, "product_id": 1, "qty": 1}):
        k = (s["perjalanan_id"], s["product_id"])
        out[k] = round(out.get(k, 0.0) + float(s.get("qty") or 0), 2)
    return out


async def rancang(order_id: str, warehouse_id: str, *, rencana_id: str = "", perjalanan_id: str = "",
                  muat: Optional[Dict[str, List[str]]] = None) -> Dict[str, Any]:
    """→ `{kelompok: [{rencana_id, perjalanan_id, armada, baris: [{task_id, roll_ids, qty}]}], sisa: [...]}`.

    `muat` = pilihan petugas `{id perjalanan: [id roll]}`; tanpa itu dibagi otomatis menurut jumlah di tiap perjalanan."""
    from services import perjalanan_service
    order = await db.sales_orders.find_one({"id": order_id}, {"_id": 0})
    if not order:
        raise HTTPException(status_code=404, detail="Pesanan tidak ditemukan.")
    semua = rk.baca(order)
    satu = len(semua) == 1
    tasks = await _tugas_siap(order_id, warehouse_id, "" if satu else rencana_id)
    if not tasks:
        raise HTTPException(status_code=400, detail="Tidak ada tugas pesanan ini di gudang ini yang siap dikirim.")
    rolls, armada = await _roll_siap(tasks), await _armada(order_id)
    kelompok: List[Dict[str, Any]] = []
    sisa: List[Dict[str, Any]] = []
    for r in semua:
        ts = tasks if satu else [t for t in tasks if (t.get("rencana_id") or semua[0]["id"]) == r["id"]]
        if not ts:
            continue
        trip = armada.get(r["id"], [])
        dipilih = {p["id"]: set((muat or {}).get(p["id"]) or []) for p in trip} if muat else {}
        if not trip or (len(trip) == 1 and not trip[0]["baris"] and not dipilih):
            p = trip[0] if trip else {}
            if perjalanan_id and p.get("id") != perjalanan_id:
                continue
            kelompok.append({"rencana_id": r["id"], "perjalanan_id": p.get("id", ""), "armada": perjalanan_service.sebut(p) if p else "",
                             "baris": [{"task_id": t["id"], "roll_ids": [], "qty": None} for t in ts]})
            continue
        tanpa = next((t for t in ts if not rolls.get(t["id"])), None)
        if tanpa:
            raise rk.galat("ROLL_BELUM_DIPINDAI", f"{tanpa.get('product_name', 'Barang')} belum dipindai per roll, jadi belum bisa dibagi "
                                                  "ke beberapa armada. Pindai rollnya dulu.")
        faktor = {b["line_id"]: (b["product_id"], b["qty_dasar"] / b["qty"] if b["qty"] else 1.0) for b in r["baris"]}
        termuat = await _sudah_termuat([p["id"] for p in trip], order_id, r["id"])
        bebas = {t["id"]: list(rolls[t["id"]]) for t in ts}
        per: Dict[str, List[Dict[str, Any]]] = {p["id"]: [] for p in trip}
        for p in sorted(trip, key=lambda x: not x["baris"]):      # yang jumlahnya ditentukan dulu; "semua sisanya" terakhir
            for t in ts:
                ada = bebas[t["id"]]
                if dipilih:
                    ikut = [x for x in ada if x["roll_id"] in dipilih[p["id"]]]
                elif not p["baris"]:
                    ikut = list(ada)
                else:
                    jatah = _sen(sum(b["qty"] * faktor[b["line_id"]][1] for b in p["baris"]
                                     if b["line_id"] in faktor and faktor[b["line_id"]][0] == t["product_id"]))
                    sudah = _sen(sum(x["panjang"] for y in per[p["id"]] if y["product_id"] == t["product_id"] for x in y["rolls"]))
                    sudah += _sen(termuat.get((p["id"], t["product_id"]), 0.0))   # terbit sebelumnya untuk armada yang sama
                    ikut = [ada[i] for i in _pas([_sen(x["panjang"]) for x in ada], jatah - sudah)]
                if ikut:
                    ambil = {x["roll_id"] for x in ikut}
                    bebas[t["id"]] = [x for x in ada if x["roll_id"] not in ambil]
                    per[p["id"]].append({"task_id": t["id"], "product_id": t["product_id"], "product_name": t.get("product_name", ""),
                                         "roll_ids": [x["roll_id"] for x in ikut], "rolls": ikut,
                                         "qty": round(sum(x["panjang"] for x in ikut), 2)})
        for p in trip:
            if per[p["id"]] and (not perjalanan_id or p["id"] == perjalanan_id):
                kelompok.append({"rencana_id": r["id"], "perjalanan_id": p["id"], "armada": perjalanan_service.sebut(p),
                                 "baris": per[p["id"]]})
        nama = {t["id"]: t for t in ts}
        sisa += [{**x, "task_id": tid, "product_name": nama[tid].get("product_name", "")} for tid, rs in bebas.items() for x in rs]
    return {"kelompok": kelompok, "sisa": sisa, "entity_id": order.get("entity_id") or "", "order_number": order.get("number", "")}


# ── menerbitkan ─────────────────────────────────────────────────────────────────────────────────────────────────────
async def terbitkan(order_id: str, warehouse_id: str, actor: Dict[str, Any], *, rencana_id: str = "", perjalanan_id: str = "",
                    muat: Optional[Dict[str, List[str]]] = None, cek_muat: bool = False) -> Dict[str, Any]:
    """`cek_muat` (P1-B, wajib bagi pemanggil dari layar) — label, cek muat, dan izin dinilai lagi di dalam kunci pesanan, jadi roll
    yang diambil sesudah pemeriksaan pertama tidak ikut terbawa tanpa dicek."""
    from services import niat as _niat
    from services.shipment_service import TUNGGU_KIRIM   # G6-B — dua gudang satu pesanan: yang kedua menunggu gilirannya
    async with kunci_pesanan(order_id, "menerbitkan surat jalan", tunggu=TUNGGU_KIRIM):
        # Kunci pesanan sudah di tangan, jadi proses sebelumnya pasti mati: teruskan yang itu, jangan buat yang kedua.
        terhenti = await db[_niat.COLL].find_one({"jenis": JENIS, "isi.order_id": order_id, "isi.warehouse_id": warehouse_id,
                                                  "gl_status": {"$in": list(BERJALAN)}}, {"_id": 0, "id": 1})
        if terhenti:
            return await _niat.lanjutkan(terhenti["id"], actor, paksa=True)
        from services import loading_check_service as lcs
        if cek_muat:
            from services import syarat_kirim   # C5 — kwitansi yang dibatalkan atau izin yang dicabut sesudah pemeriksaan pertama
            await syarat_kirim.pastikan_kirim(order_id)
            await lcs.pastikan_muat(order_id, warehouse_id, rencana_id)
        else:      # G3-C — roll yang ditahan tetap diperiksa sebelum nomor surat jalan pertama dipakai
            from services.roll_ditolak_pesanan import periksa_kirim
            await periksa_kirim(order_id, warehouse_id, [r["id"] for r in await lcs.roll_siap(order_id, warehouse_id, rencana_id) if r["pasti"]])
        r = await rancang(order_id, warehouse_id, rencana_id=rencana_id, perjalanan_id=perjalanan_id, muat=muat)
        if not r["kelompok"]:
            raise rk.galat("TIDAK_ADA_MUATAN", "Tidak ada roll yang bisa dimuat ke armada yang dipilih. Periksa jumlah di perjalanannya.")
        kelompok = [{"id": new_id("shb"), "rencana_id": k["rencana_id"], "perjalanan_id": k["perjalanan_id"], "delivery_id": new_id("lgs"),
                     "baris": [{"task_id": b["task_id"], "roll_ids": b["roll_ids"], "qty": b["qty"], "shipment_id": new_id("shp")}
                               for b in k["baris"]]} for k in r["kelompok"]]
        n = await _niat.mulai(JENIS, order_id, entity_id=r["entity_id"], number=r["order_number"], actor=actor, isi={
            "order_id": order_id, "warehouse_id": warehouse_id, "kelompok": kelompok,
            "sisa": [{k: x.get(k) for k in ("roll_id", "roll_no", "product_name", "panjang", "satuan")} for x in r["sisa"]]})
        try:
            return await _jalankan(n, actor)
        except Exception as exc:
            if not await db.shipments.find_one({"batch_id": {"$in": [k["id"] for k in kelompok]}}, {"_id": 1}) \
                    and not await _tertahan(kelompok):
                await _niat.tutup(n, batal=True)     # belum ada roll yang bergerak: boleh diulang dari awal
            else:
                await _niat.gagal(n, exc)
            raise


async def _tertahan(kelompok: List[Dict[str, Any]]) -> bool:
    ids = [b["shipment_id"] for k in kelompok for b in k["baris"]]
    return bool(await db.wms_tasks.find_one({"saga_lock.niat.shipment_id": {"$in": ids}}, {"_id": 1})
                or await db.inventory_rolls.find_one({"ship_ref": {"$in": ids}}, {"_id": 1}))


async def lanjutkan(n: Dict[str, Any], actor: Dict[str, Any]) -> Dict[str, Any]:
    async with kunci_pesanan(n["isi"]["order_id"], "meneruskan surat jalan"):
        return await _jalankan(n, actor)


async def _satu_baris(k: Dict[str, Any], b: Dict[str, Any], nomor: str, actor: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    from services import atomic_claim as saga
    from services import niat as _niat
    from services.shipment_service import dispatch_task, picked_roll_ids
    ada = await db.shipments.find_one({"id": b["shipment_id"]}, {"_id": 0})
    task = await db.wms_tasks.find_one({"id": b["task_id"]}, {"_id": 0})
    kunci = (task or {}).get(saga.LOCK) or {}
    if (kunci.get("niat") or {}).get("shipment_id") == b["shipment_id"]:
        await _niat.lanjutkan_kunci("wms_tasks", b["task_id"], actor)
        return await db.shipments.find_one({"id": b["shipment_id"]}, {"_id": 0})
    if ada:
        return ada
    if b["roll_ids"] and not set(b["roll_ids"]) & set(picked_roll_ids(task or {})):
        return None        # rollnya sudah keluar lewat surat jalan lain selagi proses ini terhenti
    if not task or round(float(task.get("picked_qty") or 0) - float(task.get("shipped_qty") or 0), 2) <= EPS:
        return None        # G3-C — isinya sudah diganti roll lain (rollnya ditolak) selagi proses ini terhenti
    _t, shp = await dispatch_task(task, b["qty"], actor.get("name", ""), shipment_no=nomor, batch_id=k["id"],
                                  muat={"shipment_id": b["shipment_id"], "roll_ids": b["roll_ids"], "perjalanan_id": k["perjalanan_id"]})
    return shp


async def _jalankan(n: Dict[str, Any], actor: Dict[str, Any]) -> Dict[str, Any]:
    from services import niat as _niat
    from services import perjalanan_service
    from services.shipment_service import _next_shipment_no, catat_terbit
    hasil: List[Dict[str, Any]] = []
    for i, k in enumerate(n["isi"]["kelompok"]):
        nomor = (n.get("langkah") or {}).get(f"nomor_{i}")
        if not nomor:
            nomor = await _next_shipment_no(n["entity_id"])
            await _niat.catat(n, **{f"nomor_{i}": nomor})
        baris = [x for x in [await _satu_baris(k, b, nomor, actor) for b in k["baris"]] if x]
        if not baris:
            continue
        await _tautkan_pengganti(baris)
        kirim = await _pengiriman(k, baris, actor) if k["perjalanan_id"] else None
        await catat_terbit(baris)
        hasil.append({"shipment_no": nomor, "batch_id": k["id"], "rencana_id": k["rencana_id"], "perjalanan_id": k["perjalanan_id"],
                      "logistics_number": (kirim or {}).get("number", ""), "lines": len(baris),
                      "qty": round(sum(float(x.get("qty") or 0) for x in baris), 2), "unit": baris[0].get("unit", ""),
                      "shipments": baris})
    await perjalanan_service.isi_gudang_sj(s for h in hasil for s in h["shipments"])
    await _niat.tutup(n)
    semua = [s for h in hasil for s in h["shipments"]]
    kepala = hasil[0] if hasil else {"shipment_no": "", "batch_id": "", "unit": ""}
    return {"shipment_no": kepala["shipment_no"], "batch_id": kepala["batch_id"], "lines": len(semua), "unit": kepala["unit"],
            "qty": round(sum(h["qty"] for h in hasil), 2), "shipments": semua, "surat_jalan": hasil, "sisa": n["isi"].get("sisa") or []}


async def _tautkan_pengganti(baris: List[Dict[str, Any]]) -> None:
    """Surat jalan batal menyebut penggantinya, dan sebaliknya."""
    for s in baris:
        lama = s.get("menggantikan")
        if lama:
            await db.shipments.update_one({"id": lama["id"], "status": "cancelled"}, {"$addToSet": {
                "batal.pengganti": {"id": s["id"], "shipment_no": s["shipment_no"]}}})


async def _pengiriman(k: Dict[str, Any], baris: List[Dict[str, Any]], actor: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """Pengiriman logistik satu tujuan di perjalanan ini. Id-nya tetap, jadi mengulang tidak membuat yang kedua."""
    from services import logistics_service as lg
    from services import perjalanan_service
    ada = await db.logistics_deliveries.find_one({"id": k["delivery_id"]}, {"_id": 0})
    if ada:
        return ada
    if any(s.get("logistics_id") and s["logistics_id"] != k["delivery_id"] for s in baris):
        return None
    p = await perjalanan_service.ambil(k["perjalanan_id"])
    # pengaitan surat jalan yang tertinggal dari percobaan sebelumnya dilepas dulu, supaya klaimnya bisa diulang
    await db.shipments.update_many({"logistics_id": k["delivery_id"]}, {"$set": {"logistics_id": None}})
    try:
        return await lg.create_delivery({
            **{f: p.get(f) or "" for f in ("mode", "vehicle_id", "vehicle_plate", "driver_user_id", "driver_name", "courier_name",
                                           "service_level", "tracking_no", "ekspedisi_id")},
            "id": k["delivery_id"], "perjalanan_id": p["id"], "rencana_id": k["rencana_id"], "eta": p.get("tanggal") or "",
            "shipment_ids": [s["id"] for s in baris]}, actor, baris[0].get("entity_id") or "", armada_bersama=True)
    except ValueError as exc:
        raise rk.galat("PENGIRIMAN_GAGAL", str(exc), 409)
