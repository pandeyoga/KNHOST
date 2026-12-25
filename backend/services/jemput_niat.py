"""G4-B — perjalanan barang retur di truk yang tahan mati (`services/niat.py`): hasil jemputan sopir, retur yang ditolak selagi
terjadwal atau di truk, dan pengembaliannya ke pelanggan.

Ketiganya menulis beberapa dokumen (perjalanan, retur, pemegang roll, kendaraan, surat jalan, kabar). Rencananya ditulis lebih dulu dan
tiap langkahnya aman diulang, jadi proses yang mati di tengah diteruskan penyapu, tombol Lanjutkan, atau tekanan berikutnya. Semuanya di
bawah kunci retur (`return_logistics_service.pegang`): niat yang belum tuntas di dalam kunci pasti milik proses yang sudah mati.

* `catat_hasil` — sopir: barang dibawa (berfoto) atau tidak terambil (beralasan).
* `siapkan_tolak` + `jalankan` — dipakai `ongkir_retur_niat.penolakan` bersama perubahan statusnya. Yang baru terjadwal keluar dari
  perjalanan; yang sudah dibawa menjadi tugas "Kembalikan ke pelanggan". Sopirnya dikabari.
* `kembalikan` — barang diserahkan lagi ke pelanggan oleh sopir, gudang, atau sales; surat jalan kembalinya terbit saat itu.
"""
from __future__ import annotations

import logging
from typing import Any, Awaitable, Callable, Dict, List, Optional

from fastapi import HTTPException

from core_utils import new_id, now_iso
from db import db
from services import niat, pintu_status
from services import posisi_retur as pr
from services import rencana_kirim as rk
from services import return_logistics_service as rl
from services import return_qc2_flow as qflow

logger = logging.getLogger(__name__)
JENIS = "jemput_retur"
CATATAN_MIN = 5


# ── niatnya ─────────────────────────────────────────────────────────────────────────────────────────────────────────
async def _retur(return_id: str) -> Dict[str, Any]:
    return await db.sales_returns.find_one({"id": return_id}, {"_id": 0}) or {}


async def tuntaskan(return_id: str, actor: Dict[str, Any]) -> Dict[str, Any]:
    """Langkah yang ditinggal proses mati dituntaskan dulu → `{aksi: hasilnya}`. Dipanggil di bawah `pegang`."""
    rows = await db[niat.COLL].find({"jenis": JENIS, "doc_id": return_id, "gl_status": {"$in": ["pending", "failed"]}},
                                    {"_id": 0, "id": 1, "isi.aksi": 1}).sort("created_at", 1).to_list(20)
    return {x["isi"]["aksi"]: await niat.lanjutkan(x["id"], actor, paksa=True) for x in rows}


async def _mulai(ret: Dict[str, Any], actor: Dict[str, Any], aksi: str, **isi: Any) -> Dict[str, Any]:
    return await niat.mulai(JENIS, ret["id"], entity_id=ret.get("entity_id", ""), number=ret.get("number", ""), actor=actor,
                            isi={**isi, "aksi": aksi, "order_id": ret.get("order_id") or ""})


async def jalankan(n: Dict[str, Any], actor: Dict[str, Any]) -> Any:
    try:
        return await _LANGKAH[n["isi"]["aksi"]](n, actor)
    except Exception as exc:
        await niat.gagal(n, exc)
        raise


async def lanjutkan(n: Dict[str, Any], actor: Dict[str, Any]) -> Any:
    """Pelanjut (`niat.PELANJUT_NIAT`)."""
    async with rl.pegang({"id": n["doc_id"], "order_id": n["isi"].get("order_id")}, "meneruskan perjalanan barang retur"):
        await niat.catat(n)      # 409 bila selama menunggu kuncinya sudah diteruskan orang lain
        return await _LANGKAH[n["isi"]["aksi"]](n, n.get("actor") or actor)


# ── hasil jemputan sopir ────────────────────────────────────────────────────────────────────────────────────────────
async def catat_hasil(p: Dict[str, Any], return_id: str, hasil: str, catatan: str, foto: Optional[Dict[str, Any]], actor: Dict[str, Any]) -> None:
    """Sekali per titik jemput; menekan lagi sesudah prosesnya mati meneruskan catatan pertama."""
    from input_rules import require_reason
    from services import perjalanan_service as pj
    if hasil not in ("dibawa", "gagal"):
        raise rk.galat("HASIL_SALAH", "Pilih sudah dibawa atau tidak terambil.")
    if hasil == "gagal":
        catatan = require_reason(catatan, label="Alasan barang retur tidak terambil")
    elif not foto:
        raise rk.galat("FOTO_KOSONG", "Ambil foto barang yang dibawa dulu.")
    ret = await _retur(return_id)
    if not ret:
        raise HTTPException(status_code=404, detail="Retur tidak ditemukan.")
    async with rl.pegang(ret, "mencatat jemputan retur"):
        lanjut = await tuntaskan(return_id, actor)
        ret, p = await _retur(return_id), await pj.ambil(p["id"])
        titik = next((j for j in p.get("jemput") or [] if j["return_id"] == return_id), {})
        if "hasil" in lanjut and titik.get("status") == hasil:
            return      # tekanan pertamanya baru saja dituntaskan
        if ret.get("status") in qflow.END_STATUSES and titik.get("status") != "dibawa":
            raise rk.galat("RETUR_DITOLAK", "Retur ini sudah ditolak atau dibatalkan. Barangnya tidak jadi dijemput.", 409)
        if p["status"] != "berangkat":
            raise rk.galat("BELUM_BERANGKAT", "Perjalanan ini belum berangkat atau sudah selesai.", 409)
        if titik.get("status") != "rencana":
            raise rk.galat("STATE_CHANGED", "Barang retur ini sudah dicatat. Muat ulang layarnya.", 409)
        n = await _mulai(ret, actor, "hasil", perjalanan_id=p["id"], foto=foto, jejak={
            "status": hasil, "pada": now_iso(), "oleh": actor.get("name", ""), "catatan": " ".join((catatan or "").split())[:300], "foto_id": (foto or {}).get("id", "")})
        await jalankan(n, actor)


async def _hasil(n: Dict[str, Any], actor: Dict[str, Any]) -> None:
    from services import perjalanan_service as pj
    pid, rid, foto, isi = n["isi"]["perjalanan_id"], n["doc_id"], n["isi"].get("foto"), n["isi"]["jejak"]
    res = await db.perjalanan_kirim.update_one(
        {"id": pid, "status": "berangkat", "jemput": {"$elemMatch": {"return_id": rid, "status": "rencana"}}},
        {"$set": {**{f"jemput.$.{k}": v for k, v in isi.items()}, "updated_at": now_iso()}, "$inc": {"versi": 1},
         "$push": {"timeline": pj._acara(f"jemput_{isi['status']}", actor, isi["catatan"]), **({"photos": foto} if foto else {})}})
    p = await pj.ambil(pid)
    if not res.modified_count and next((j.get("pada") for j in p["jemput"] if j["return_id"] == rid), "") != isi["pada"]:
        await niat.tutup(n, batal=True)
        raise rk.galat("STATE_CHANGED", "Barang retur ini sudah dicatat. Muat ulang layarnya.", 409)
    ret = await db.sales_returns.find_one_and_update({"id": rid}, {"$set": {"jemput": {**isi, "perjalanan_id": pid, "perjalanan": p["number"]}, "updated_at": now_iso()}},
                                                     projection={"_id": 0}, return_document=True)
    if ret and isi["status"] == "dibawa":
        await _catat_pemegang(ret, p, isi)
    elif ret:
        await _kabari_gagal(ret, p, isi, actor)
    await pj.selesai_di_jalan(pid)
    await niat.tutup(n)


async def _catat_pemegang(ret: Dict[str, Any], p: Dict[str, Any], isi: Dict[str, Any]) -> None:
    """Roll yang masih di pelanggan (atau di tangan orang lain) kini dibawa sopir; yang sudah dipindai gudang dibiarkan. Gagal memindah
    pemegangnya tidak membatalkan catatan sopir: posisinya tetap terbaca dari `jemput`."""
    from services import kabar_retur
    from services import return_journey_service as journey
    pemegang = {"type": "armada", "name": p.get("driver_name") or isi["oleh"], "user_id": p.get("driver_user_id") or ""}
    tercatat = False
    for tahap, dari in (("picked_up", None), ("handover", "with_holder")):
        for _ in range(4):      # gudang bisa memindai pada detik yang sama: baca ulang
            ret = await _retur(ret["id"])
            lokasi = ret.get("roll_locations") or {}
            sisa = qflow.expected_rolls(ret) if qflow.is_qc2(ret) else []
            ids = [r for r in sisa if (lokasi.get(r) or {}).get("stage") == dari and (lokasi.get(r) or {}).get("doc_ref") != p["number"]]
            if not ids:
                break
            try:
                await journey.scan(ret["id"], tahap, ids, "", isi["oleh"], note=isi["catatan"], holder=pemegang, doc_ref=p["number"], sekarang=isi["pada"])
                tercatat = True
                break
            except journey.JourneyConflict:
                continue
            except (ValueError, LookupError, HTTPException) as exc:
                logger.warning("[jemput] pemegang barang retur %s tidak tercatat: %s", ret.get("number"), exc)
                break
    ret = await _retur(ret["id"])
    sisa_truk = pr.di_truk(ret, p)
    if not tercatat and sisa_truk["gudang"] + sisa_truk["toko"]:   # alur lama tidak punya pindai pemegang; yang sudah diterima gudang tidak dikabarkan
        await kabar_retur.pindai(ret, {"stage": "picked_up", "holder": pemegang, "doc_ref": p["number"], "by": isi["oleh"], "roll_ids": sisa_truk["rolls"]})


async def _kabari_gagal(ret: Dict[str, Any], p: Dict[str, Any], isi: Dict[str, Any], actor: Dict[str, Any]) -> None:
    from services import kabar_retur
    from services.so_override_service import notify_sales
    pesanan = await db.sales_orders.find_one({"id": ret.get("order_id") or "__none__"}, {"_id": 0})
    if pesanan:
        await notify_sales(pesanan, actor, f"Barang retur {ret.get('number', '')} tidak terambil", f"{ret.get('customer_name', '')}: {isi['catatan']}.")
    await kabar_retur.perlu_dijemput(ret, actor, ulang=p["number"])


# ── retur ditolak ───────────────────────────────────────────────────────────────────────────────────────────────────
async def siapkan_tolak(ret: Dict[str, Any], actor: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """Niatnya, sebelum status returnya berubah; None = barangnya belum pernah disentuh. Di bawah `pegang`."""
    await tuntaskan(ret["id"], actor)
    jadwal = [p["id"] async for p in db.perjalanan_kirim.find({"status": {"$in": ["disusun", "berangkat"]}, "jemput": {"$elemMatch": {
        "return_id": ret["id"], "status": "rencana"}}}, {"_id": 0, "id": 1})]
    kini = await _retur(ret["id"])
    ada = jadwal or qflow.is_qc2(kini) or kini.get("roll_locations") or (kini.get("jemput") or {}).get("status") == "dibawa"
    return await _mulai(ret, actor, "tolak", jadwal=jadwal) if ada else None


async def _tolak(n: Dict[str, Any], actor: Dict[str, Any]) -> None:
    from services import kabar_retur
    from services import perjalanan_service as pj
    ret = await _retur(n["doc_id"])
    if ret.get("status") not in qflow.END_STATUSES:
        await niat.tutup(n, batal=True)      # penolakannya tidak jadi
        return
    # ekor `return_service.reject_return`, aman diulang: roll karantinanya bukan stok kita, dan tahap barangnya dihitung lagi
    from services import return_intake_service
    if ret["status"] == "rejected":
        await return_intake_service.reverse(ret, None, actor.get("name", ""), f"Retur {ret.get('number', '')} ditolak: {ret.get('reject_reason') or ''}")
    await qflow.refresh_goods_stage(ret["id"])
    for pid in n["isi"]["jadwal"]:
        await db.perjalanan_kirim.update_one(
            {"id": pid, "jemput": {"$elemMatch": {"return_id": ret["id"], "status": "rencana"}}},
            {"$pull": {"jemput": {"return_id": ret["id"], "status": "rencana"}}, "$inc": {"versi": 1}, "$set": {"updated_at": now_iso()},
             "$push": {"timeline": pj._acara("jemput_keluar", actor, f"{ret.get('number', '')}: returnya ditolak")}})
        p = await pj.ambil(pid)
        if p["status"] == "berangkat":
            await pj.selesai_di_jalan(pid)
        elif p["status"] == "disusun" and not p.get("muatan") and not p.get("jemput"):   # tidak ada lagi yang dibawa
            alasan = f"Retur {ret.get('number', '')} ditolak, tidak ada muatan lain"
            await pintu_status.tulis("perjalanan_kirim", {"id": pid, "status": "disusun", "muatan": [], "jemput": []}, {
                "$set": {"status": "batal", "alasan_batal": alasan, "updated_at": now_iso()}, "$inc": {"versi": 1}, "$push": {"timeline": pj._acara("batal", actor, alasan)}})
        await kabar_retur.tidak_dijemput(ret, p, actor)
    jemput = ret.get("jemput") or {}
    if jemput.get("status") == "dibawa":
        p = await db.perjalanan_kirim.find_one({"id": jemput.get("perjalanan_id") or "__none__"}, {"_id": 0})
        if p and pr.di_truk(ret, p)["toko"]:
            await kabar_retur.kembalikan(ret, p, actor)
    await niat.tutup(n)


async def lepas_jadwal(return_id: str, actor: Dict[str, Any]) -> None:
    """Retur dibatalkan di luar penolakan (pembalikan uangnya): jemputannya ikut gugur. Tidak pernah menggagalkan pembatalannya."""
    ret = await _retur(return_id)
    if ret.get("status") not in qflow.END_STATUSES:
        return
    try:
        async with rl.pegang(ret, "melepas jemputan retur"):
            n = await siapkan_tolak(ret, actor)
            if n:
                await jalankan(n, actor)
    except Exception as exc:  # noqa: BLE001 — returnya sudah batal; niatnya menunggu di daftar proses terhenti
        logger.warning("[jemput] jemputan retur %s belum dilepas: %s", ret.get("number"), exc)


# ── dikembalikan ke pelanggan ───────────────────────────────────────────────────────────────────────────────────────
async def _harus_pulang(ret: Dict[str, Any], p: Optional[Dict[str, Any]]) -> Optional[List[str]]:
    """Roll yang harus dikembalikan; dengan `p` hanya yang ada di truk itu. [] = barangnya tanpa nomor roll; None = tidak ada."""
    if p:
        t = pr.di_truk(ret, p)
        pulang = [r for r in t["rolls"] if ret.get("status") in qflow.END_STATUSES or pr.pulang_lama(ret) or r in qflow.return_pending_rolls(ret)]
        return pulang if t["toko"] else None
    if not qflow.is_qc2(ret) and not pr.pulang_lama(ret):
        return None
    lokasi = ret.get("roll_locations") or {}
    semua = qflow.return_pending_rolls(ret) if qflow.is_qc2(ret) else [r for r in qflow._claimed(ret) if (lokasi.get(r) or {}).get("stage") != "returned_to_customer"]
    di_sini = [r for r in semua if (lokasi.get(r) or {}).get("stage") != "in_transit"]
    if semua and not di_sini:
        raise rk.galat("MASIH_DIKIRIM", "Barangnya masih dalam kiriman ke gudang lain. Terima dulu di sana, lalu kembalikan ke pelanggan.", 409)
    return di_sini if semua or not qflow.is_qc2(ret) else None


async def kembalikan(return_id: str, actor: Dict[str, Any], *, codes: Optional[List[str]] = None, catatan: str = "", foto: Optional[Dict[str, Any]] = None,
                     p: Optional[Dict[str, Any]] = None, sekarang: Optional[str] = None) -> Dict[str, Any]:
    """Barang retur yang ditolak diserahkan lagi ke pelanggan. `p` = perjalanan sopir yang membawanya (berfoto); tanpa `p` = gudang atau
    sales. `codes` kosong = semua yang harus dikembalikan. → `{event, shipment_no, …}`."""
    ret = await _retur(return_id)
    if not ret:
        raise HTTPException(status_code=404, detail="Retur tidak ditemukan")
    catatan = " ".join(str(catatan or "").split())[:500]
    if p and not foto:
        raise rk.galat("FOTO_KOSONG", "Ambil foto barang yang diserahkan dulu.")
    if p and len(catatan) < CATATAN_MIN:
        catatan = f"Diserahkan sopir {actor.get('name', '')}" + (f": {catatan}" if catatan else "")
    async with rl.pegang(ret, "mengembalikan barang retur"):
        lanjut = await tuntaskan(return_id, actor)
        ret = await _retur(return_id)
        rolls = await _harus_pulang(ret, p) if not codes else codes
        if rolls is None and "kembali" in lanjut:
            return lanjut["kembali"]
        if rolls is None:
            raise rk.galat("TIDAK_ADA_BARANG", "Tidak ada barang retur ini yang harus dikembalikan. Muat ulang layarnya.", 409)
        n = await _mulai(ret, actor, "kembali", perjalanan_id=(p or {}).get("id", ""), rolls=rolls, foto=foto, catatan=catatan, pada=sekarang or now_iso(), sj_id=new_id("shp"),
                         semula=len(ret.get("journey_events") or []))
        return await jalankan(n, actor)


async def _kembali(n: Dict[str, Any], actor: Dict[str, Any]) -> Dict[str, Any]:
    from services import kabar_retur
    from services import perjalanan_service as pj
    from services.return_custody_service import _pindai
    rid, isi = n["doc_id"], n["isi"]
    ret, out = await _retur(rid), {}
    event = next((e for e in (ret.get("journey_events") or [])[isi["semula"]:] if e["stage"] == "returned" and e.get("at") == isi["pada"]), None)
    if isi["rolls"] and not event:
        try:
            out = await _pindai(rid, "returned", isi["rolls"], actor, note=isi["catatan"], sekarang=isi["pada"])
        except HTTPException:
            await niat.tutup(n, batal=True)      # pindainya langkah pertama: ditolak = tidak ada yang terjadi
            raise
        event = out["event"]
    elif not isi["rolls"]:      # barang lama tanpa nomor roll
        res = await db.sales_returns.update_one({"id": rid, "jemput.dikembalikan_pada": {"$in": [None, ""]}}, {"$set": {"jemput.dikembalikan_pada": isi["pada"]}})
        event = {"stage": "returned", "by": actor.get("name", ""), "note": isi["catatan"], "roll_ids": [], "at": isi["pada"]}
        if res.modified_count:
            await kabar_retur.pindai(await _retur(rid), event)
    if isi["perjalanan_id"]:
        await db.perjalanan_kirim.update_one(
            {"id": isi["perjalanan_id"], "jemput": {"$elemMatch": {"return_id": rid, "dikembalikan_pada": {"$ne": isi["pada"]}}}},
            {"$set": {"jemput.$.dikembalikan_pada": isi["pada"], "updated_at": now_iso()}, "$inc": {"versi": 1},
             "$push": {"timeline": pj._acara("jemput_dikembalikan", actor, f"{ret.get('number', '')}: {isi['catatan']}"), **({"photos": isi["foto"]} if isi.get("foto") else {})}})
    nomor = await _surat_jalan(n, await _retur(rid), event, actor)
    await niat.tutup(n)
    return {**out, "event": event, "shipment_no": nomor}


async def _surat_jalan(n: Dict[str, Any], ret: Dict[str, Any], event: Dict[str, Any], actor: Dict[str, Any]) -> str:
    """Surat jalan kembali: satu per pengembalian (id tetap), tanpa jurnal karena barangnya milik pelanggan."""
    from services.alamat_cetak import potret_kiriman
    from services.doc_events import catat_dibuat
    from services.return_custody_service import _roll_line
    from services.shipment_service import _next_shipment_no, catat_kirim_balik
    nomor = (n.get("langkah") or {}).get("nomor")
    if not nomor:
        nomor = await _next_shipment_no(ret.get("entity_id", ""))
        await niat.catat(n, nomor=nomor)
    ids = event.get("roll_ids") or []
    nos = event.get("roll_nos") or ids
    stok = {r["id"]: r async for r in db.inventory_rolls.find({"id": {"$in": ids}}, {"_id": 0, "id": 1, "length_remaining": 1, "unit": 1})}
    baris = [(r, _roll_line(ret, r, no), stok.get(r) or {}) for r, no in zip(ids, nos)]
    rolls = [{"roll_id": r, "roll_no": x["roll_no"], "qty": x["qty"] or float(d.get("length_remaining") or 0), "unit": x["unit"] or d.get("unit", "")} for r, x, d in baris]
    jumlah = sum(x["qty"] for x in rolls) if rolls else sum(float(i.get("quantity_returned") or 0) for i in ret.get("items") or [])
    doc = {"id": n["isi"]["sj_id"], "shipment_no": nomor, "kind": "return_back", "entity_id": ret.get("entity_id", ""), "order_id": "",
           "ref_order_id": ret.get("order_id", ""), "ref_order_number": ret.get("order_number", ""), "return_id": ret["id"], "return_number": ret.get("number", ""),
           "customer_id": ret.get("customer_id", ""), "customer_name": ret.get("customer_name", ""), "rolls": rolls, "quantity": round(jumlah, 2),
           "ship_to": await potret_kiriman(ret.get("order_id", ""), ret.get("customer_id", "")), "status": "dispatched",
           "created_by": actor.get("name", ""), "created_at": n["isi"]["pada"], "logistics_id": ""}
    await db.shipments.update_one({"id": doc["id"]}, {"$setOnInsert": doc}, upsert=True)
    await catat_dibuat("shipments", doc, actor)
    await catat_kirim_balik(doc, "barang")
    return nomor


_LANGKAH: Dict[str, Callable[[Dict[str, Any], Dict[str, Any]], Awaitable[Any]]] = {"hasil": _hasil, "tolak": _tolak, "kembali": _kembali}
