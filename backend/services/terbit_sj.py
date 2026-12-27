"""G4-A — menerbitkan surat jalan: satu nomor per KIRIMAN per TRUK (surat jalan selalu milik satu PT, PT pesanannya).

  rancang(...)     baca saja: roll yang sudah diambil, per truk, menurut daftar roll truknya (`daftar_muat`)
  terbitkan(...)   terbitkan SATU truk; pengiriman logistiknya lahir bersama surat jalannya
  lanjutkan(...)   pelanjut proses yang mati di tengah (jenis niat `terbit_sj`)

PP-03 — yang tertulis di surat jalan = roll di daftar truk itu, sama persis dengan yang dilihat penekan tombolnya. Sistem tidak pernah
membagi roll ke beberapa truk sendiri. Layar wajib menyebut truknya (kiriman yang diantar) dan daftar rollnya; roll yang diambil rekan
sesudahnya, atau milik truk lain, tidak ikut. Yang tertinggal di gudang disebut di jawabannya. Barang yang diambil sendiri atau dijemput
kurir pelanggan tidak punya truk kita: rollnya dipilih saat diserahkan, boleh sebagian.

SEMUA ATAU TIDAK. Seluruh isi truk diperiksa dulu, lalu semua rollnya keluar bersama (`roll_service.angkat_roll`), baru surat jalannya
ditulis. Satu barang belum boleh jalan → tidak ada satu roll pun yang bergerak dan tidak ada yang dibukukan.

TAHAN MATI. Rancangan lengkap (roll, id surat jalan) ditulis sebagai niat sebelum roll pertama bergerak. Nomor surat jalan dicatat
sebelum dipakai, jadi meneruskan memakai nomor yang sama. Dua klik: yang kedua menunggu kunci pesanan, lalu diberi tahu bahwa surat
jalan truk itu sudah terbit.
"""
from __future__ import annotations

from typing import Any, Dict, List, Optional

from fastapi import HTTPException

from core_utils import new_id
from db import db
from services import daftar_muat as dm
from services import rencana_kirim as rk
from services.pesanan_tuntas import kunci_pesanan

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


# ── isi tiap truk ───────────────────────────────────────────────────────────────────────────────────────────────────
async def _tugas(order: Dict[str, Any], warehouse_id: str) -> Dict[str, Dict[str, Any]]:
    from services.shipment_service import NON_DISPATCHABLE
    rows = await db.wms_tasks.find({"order_id": order["id"], "warehouse_id": warehouse_id, "flow_type": "outbound",
                                    "status": {"$nin": list(NON_DISPATCHABLE)}}, {"_id": 0}).sort([("created_at", 1), ("id", 1)]).to_list(None)
    return {t["id"]: t for t in rows}


def _baris(rolls: List[Dict[str, Any]], tugas: Dict[str, Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Roll satu truk → satu baris surat jalan per tugas ambil."""
    per: Dict[str, List[Dict[str, Any]]] = {}
    for x in rolls:
        per.setdefault(x["task_id"], []).append(x)
    out = []
    for tid, isi in per.items():
        t = tugas.get(tid)
        if not t:
            raise rk.galat("TUGAS_BERUBAH", f"Tugas ambil roll {isi[0].get('roll_no') or isi[0]['id']} baru saja berubah. Muat ulang lalu coba lagi.", 409)
        out.append({"task_id": tid, "product_id": t["product_id"], "product_name": t.get("product_name", ""), "roll_ids": [x["id"] for x in isi],
                    "rolls": [_roll(x) for x in isi], "satuan": t.get("unit") or "", "qty": round(sum(float(x.get("length_remaining") or 0) for x in isi), 2)})
    urut = list(tugas)
    return sorted(out, key=lambda b: urut.index(b["task_id"]))


def _roll(x: Dict[str, Any]) -> Dict[str, Any]:
    return {"roll_id": x["id"], "roll_no": x.get("roll_no") or "", "lot": x.get("lot") or "", "panjang": round(float(x.get("length_remaining") or 0), 2),
            "satuan": x.get("unit") or ""}


async def rancang(order_id: str, warehouse_id: str, *, rencana_id: str = "", perjalanan_id: str = "", roll_ids: Optional[List[str]] = None) -> Dict[str, Any]:
    """→ `{kelompok: [{rencana_id, perjalanan_id, armada, sumber, baris: [{task_id, roll_ids, qty, …}]}], sisa, belum, entity_id, order_number}`.

    `roll_ids` = roll yang dilihat penekan tombol, untuk satu truk; tanpa itu isi daftar truknya sekarang. `belum` = truk yang rollnya
    belum dipilih; `sisa` = roll yang sudah diambil tetapi tidak ikut kelompok mana pun dan tidak di daftar truk lain."""
    order = await db.sales_orders.find_one({"id": order_id}, {"_id": 0})
    if not order:
        raise HTTPException(status_code=404, detail="Pesanan tidak ditemukan.")
    from services.loading_check_service import roll_siap
    semua = rk.baca(order)
    tugas = await _tugas(order, warehouse_id)
    kelompok: List[Dict[str, Any]] = []
    sisa: List[Dict[str, Any]] = []
    belum: List[Dict[str, Any]] = []
    for r in semua:
        if rencana_id and len(semua) > 1 and r["id"] != rencana_id:
            continue
        siap = await roll_siap(order_id, warehouse_id, r["id"], so=order)
        if not siap:
            continue
        truk = await dm.truk(order, r["id"])
        if perjalanan_id and not any(t["perjalanan_id"] == perjalanan_id for t in truk):
            continue
        ikut = set()
        for t in [x for x in truk if not perjalanan_id or x["perjalanan_id"] == perjalanan_id] or [None]:
            isi = await dm.isi(order, r, warehouse_id, t["perjalanan_id"] if t else "", siap=siap)
            rolls = await dm.periksa(isi, roll_ids) if roll_ids is not None else isi["rolls"]
            if roll_ids is None and isi["sumber"] == dm.BELUM:
                belum.append({"rencana_id": r["id"], **dm.ringkas_truk([t])[0]})
                continue
            ikut |= {x["id"] for x in rolls}
            if rolls:
                kelompok.append({"rencana_id": r["id"], "perjalanan_id": t["perjalanan_id"] if t else "", "armada": t["armada"] if t else "", "sumber": isi["sumber"],
                                 "baris": _baris(rolls, tugas)})
        di_truk = {x["roll_id"] for t in truk for z in t["roll"].values() for x in z} - ikut
        sisa += [{**_roll(x), "task_id": x["task_id"], "product_name": (tugas.get(x["task_id"]) or {}).get("product_name", "")} for x in siap
                 if x["id"] not in ikut and x["id"] not in di_truk]
    if not kelompok and not sisa and not belum:
        raise HTTPException(status_code=400, detail="Tidak ada tugas pesanan ini di gudang ini yang siap dikirim.")
    return {"kelompok": kelompok, "sisa": sisa, "belum": belum, "entity_id": order.get("entity_id") or "", "order_number": order.get("number", "")}


async def tolak_per_tugas(task: Dict[str, Any]) -> None:
    """Kirim per barang sudah ditutup (A08): surat jalan satu truk, atau satu pengambilan sendiri, memuat seluruh isinya sekaligus. Dipakai
    "maju satu tahap" di layar tugas gudang, yang hanya memindahkan tahap kerja dan tidak menerbitkan surat jalan."""
    if task.get("order_id"):
        raise rk.galat("LEWAT_TRUK", "Surat jalan pesanan ini terbit sekaligus dengan barang lain di muatannya. Buka Barang Keluar, pilih muatannya, lalu berangkatkan.", 409)


# ── menerbitkan ─────────────────────────────────────────────────────────────────────────────────────────────────────
async def _sasaran(order_id: str, warehouse_id: str, rencana_id: str, perjalanan_id: str) -> tuple:
    """(kiriman, truk) yang dimaksud layar. Kiriman yang diantar kita wajib punya truk; beberapa truk wajib dipilih (A08)."""
    order = await db.sales_orders.find_one({"id": order_id}, {"_id": 0})
    if not order:
        raise HTTPException(status_code=404, detail="Pesanan tidak ditemukan.")
    r = rk.satu(order, rencana_id)
    if not r:
        raise rk.galat("PILIH_KIRIMAN", "Pesanan ini dikirim ke beberapa tujuan. Pilih kiriman yang sedang dimuat.", 409)
    pj = dm.pilih_truk(r, await dm.truk(order, r["id"]), perjalanan_id)
    if pj:
        await dm.pastikan_belum_terbit(order_id, r["id"], pj, warehouse_id)
    return r["id"], pj


async def terbitkan(order_id: str, warehouse_id: str, actor: Dict[str, Any], *, rencana_id: str = "", perjalanan_id: str = "",
                    roll_ids: Optional[List[str]] = None, cek_muat: bool = False) -> Dict[str, Any]:
    """`cek_muat` (wajib bagi pemanggil dari layar): truk dan daftar rollnya harus disebut, dan semua syarat berangkat (bayar, QC, serah
    terima potongan, label, cek muat, izin) dinilai di dalam kunci pesanan atas roll itu saja."""
    from services import niat as _niat
    from services.shipment_service import TUNGGU_KIRIM   # G6-B — dua gudang satu pesanan: yang kedua menunggu gilirannya
    async with kunci_pesanan(order_id, "menerbitkan surat jalan", tunggu=TUNGGU_KIRIM):
        # Kunci pesanan sudah di tangan, jadi proses sebelumnya pasti mati: teruskan yang itu, jangan buat yang kedua.
        terhenti = await db[_niat.COLL].find_one({"jenis": JENIS, "isi.order_id": order_id, "isi.warehouse_id": warehouse_id,
                                                  "gl_status": {"$in": list(BERJALAN)}}, {"_id": 0, "id": 1, "isi.kelompok": 1})
        if terhenti:
            hasil = await _niat.lanjutkan(terhenti["id"], actor, paksa=True)
            if not cek_muat or any(k["perjalanan_id"] == perjalanan_id and (not rencana_id or k["rencana_id"] == rencana_id) for k in terhenti["isi"]["kelompok"]):
                return hasil      # truk yang sama; truk lain yang ditekan orang ini tetap diterbitkan di bawah
        from services import loading_check_service as lcs
        if cek_muat:
            rencana_id, perjalanan_id = await _sasaran(order_id, warehouse_id, rencana_id, perjalanan_id)
            if roll_ids is None:
                raise rk.galat("ROLL_BELUM_DIPILIH", "Daftar roll yang naik belum disebut. Muat ulang layar ini, periksa rollnya, lalu terbitkan lagi.", 409)
        r = await rancang(order_id, warehouse_id, rencana_id=rencana_id, perjalanan_id=perjalanan_id, roll_ids=roll_ids)
        if not r["kelompok"]:
            raise rk.galat("TIDAK_ADA_MUATAN", dm.SEBUT_BELUM if r["belum"] else "Tidak ada roll yang siap dimuat ke truk yang dipilih.")
        naik = [i for k in r["kelompok"] for b in k["baris"] for i in b["roll_ids"]]
        if cek_muat:
            await lcs.dispatch_guard(order_id, warehouse_id, rencana_id, "", perjalanan_id, naik)
        else:      # G3-C — roll yang ditahan tetap diperiksa sebelum nomor surat jalan pertama dipakai
            from services.roll_ditolak_pesanan import periksa_kirim
            await periksa_kirim(order_id, warehouse_id, naik)
        kelompok = [{"id": new_id("shb"), "rencana_id": k["rencana_id"], "perjalanan_id": k["perjalanan_id"], "delivery_id": new_id("lgs"), "daftar_truk": True,
                     "baris": [{"task_id": b["task_id"], "product_id": b["product_id"], "roll_ids": b["roll_ids"], "qty": b["qty"], "shipment_id": new_id("shp")}
                               for b in k["baris"]]} for k in r["kelompok"]]
        await _semua_boleh(order_id, r["entity_id"], kelompok)
        n = await _niat.mulai(JENIS, order_id, entity_id=r["entity_id"], number=r["order_number"], actor=actor, isi={
            "order_id": order_id, "warehouse_id": warehouse_id, "kelompok": kelompok,
            "sisa": [{k: x.get(k) for k in ("roll_id", "roll_no", "product_name", "panjang", "satuan")} for x in r["sisa"]]})
        try:
            return await _jalankan(n, actor)
        except Exception as exc:
            if not await _tutup_bila_utuh(n):
                await _niat.gagal(n, exc)
            raise


async def _tutup_bila_utuh(n: Dict[str, Any]) -> bool:
    """Belum ada roll yang bergerak dan belum ada surat jalan: niatnya ditutup, jadi boleh diulang dari awal dengan isi yang lain."""
    from services import niat as _niat
    kelompok = n["isi"]["kelompok"]
    if await db.shipments.find_one({"batch_id": {"$in": [k["id"] for k in kelompok]}}, {"_id": 1}) or await _tertahan(kelompok):
        return False
    await _niat.tutup(n, batal=True)
    return True


async def pastikan_tuntas(perjalanan_id: str) -> None:
    """Isi truk tidak diubah selagi penerbitan surat jalannya terhenti di tengah: rollnya mungkin sudah keluar."""
    from services import niat as _niat
    if await db[_niat.COLL].find_one({"jenis": JENIS, "isi.kelompok.perjalanan_id": perjalanan_id, "gl_status": {"$in": list(BERJALAN)}}, {"_id": 1}):
        raise rk.galat("MASIH_DIPROSES", "Surat jalan truk ini sedang diterbitkan. Tunggu sebentar, lalu tekan Terbitkan surat jalan sekali lagi bila belum selesai.", 409)


async def _semua_boleh(order_id: str, entity_id: str, kelompok: List[Dict[str, Any]]) -> None:
    """Syarat yang dinilai per tugas dan per PT, untuk seluruh isi truk sekaligus dan sebelum apa pun ditulis (PG-981)."""
    from services import atomic_claim as saga
    from services import registration_freeze as _rfz
    from services.book_date import periksa_periode_dokumen_409
    await periksa_periode_dokumen_409(entity_id, None, jenis="surat jalan")
    if await db.sales_orders.find_one({"id": order_id, "$or": [{"status": "cancelled"}, {"saga_lock.action": "order_cancel"}]}, {"_id": 1}):
        raise HTTPException(status_code=409, detail="Pesanan ini sedang atau sudah dibatalkan. Barangnya jangan dikirim.")
    for b in (x for k in kelompok for x in k["baris"]):
        t = await db.wms_tasks.find_one({"id": b["task_id"]}, {"_id": 0})
        if t.get(saga.LOCK):
            raise rk.galat("TUGAS_DIPAKAI", f"Tugas gudang {t.get('product_name', '')} sedang diproses. Coba lagi sebentar lagi.", 409)
        siap = round(min(float(t.get("quantity") or 0), float(t.get("picked_qty") or 0)) - float(t.get("shipped_qty") or 0), 2)
        if b["qty"] > siap + EPS:
            raise rk.galat("LEBIH_DARI_DIAMBIL", f"{t.get('product_name', 'Barang')}: yang tercatat diambil {siap:g} {t.get('unit') or ''}, roll yang dipilih {b['qty']:g}. "
                                                 "Pilih roll yang memang diambil.", 409)
        await _rfz.assert_task_movable(t, "pengiriman outbound")


async def _tertahan(kelompok: List[Dict[str, Any]]) -> bool:
    ids = [b["shipment_id"] for k in kelompok for b in k["baris"]]
    return bool(await db.wms_tasks.find_one({"saga_lock.niat.shipment_id": {"$in": ids}}, {"_id": 1})
                or await db.inventory_rolls.find_one({"ship_ref": {"$in": ids}}, {"_id": 1}))


async def lanjutkan(n: Dict[str, Any], actor: Dict[str, Any]) -> Dict[str, Any]:
    async with kunci_pesanan(n["isi"]["order_id"], "meneruskan surat jalan"):
        try:
            return await _jalankan(n, actor)
        except HTTPException:
            await _tutup_bila_utuh(n)
            raise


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
    keluar = await db.inventory_rolls.find_one({"ship_ref": b["shipment_id"]}, {"_id": 1})      # rollnya sudah keluar untuk baris ini: surat jalannya WAJIB ada
    if not keluar and b["roll_ids"] and not set(b["roll_ids"]) & {*picked_roll_ids(task or {}), (task or {}).get("roll_id")}:
        return None        # rollnya sudah keluar lewat surat jalan lain selagi proses ini terhenti
    if not keluar and (not task or round(float(task.get("picked_qty") or 0) - float(task.get("shipped_qty") or 0), 2) <= EPS):
        return None        # G3-C — isinya sudah diganti roll lain (rollnya ditolak) selagi proses ini terhenti
    _t, shp = await dispatch_task(task, b["qty"], actor.get("name", ""), shipment_no=nomor, batch_id=k["id"],
                                  muat={"shipment_id": b["shipment_id"], "roll_ids": b["roll_ids"], "perjalanan_id": k["perjalanan_id"],
                                        "daftar_truk": bool(k.get("daftar_truk") and k["perjalanan_id"])})
    return shp


async def _angkat(n: Dict[str, Any]) -> None:
    """Semua roll keluar bersama sebelum surat jalan pertama ditulis. Meneruskan proses yang mati: yang sudah keluar dilewati, dan baris
    yang surat jalannya sudah ada tidak disentuh lagi. Baris dari versi lama yang tidak menyebut rollnya diurus `ship_order_rolls`."""
    from services.roll_service import angkat_roll
    baris = [b for k in n["isi"]["kelompok"] for b in k["baris"] if b.get("roll_ids") and b.get("qty") and b.get("product_id")]
    ada = {s["id"] async for s in db.shipments.find({"id": {"$in": [b["shipment_id"] for b in baris]}}, {"_id": 0, "id": 1})}
    sisa = [{**b, "warehouse_id": n["isi"]["warehouse_id"]} for b in baris if b["shipment_id"] not in ada]
    if sisa:
        await angkat_roll(n["isi"]["order_id"], sisa)
    for k in n["isi"]["kelompok"]:      # daftar truknya = roll surat jalannya, juga bila tadinya "semua yang sudah diambil"
        if k.get("daftar_truk") and k["perjalanan_id"]:
            await dm.tetapkan(n["isi"]["order_id"], k["rencana_id"], k["perjalanan_id"], n["isi"]["warehouse_id"],
                              [i for b in k["baris"] for i in b["roll_ids"]], (n.get("actor") or {}).get("name") or "", "surat_jalan", lunak=True)


async def _jalankan(n: Dict[str, Any], actor: Dict[str, Any]) -> Dict[str, Any]:
    from services import niat as _niat
    from services import perjalanan_service
    from services.shipment_service import _next_shipment_no, catat_terbit
    hasil: List[Dict[str, Any]] = []
    await _angkat(n)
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
