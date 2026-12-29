"""ALUR-KIRIM (C2) — barang pesanan yang sudah diambil dibawa dari gudang penyimpanan ke gedung Transit. Bukan surat jalan: barangnya tetap
milik PT dan pesanan yang sama, hanya pindah tempat. Stok baru keluar saat truknya berangkat (`terbit_sj`).

  bawa(...)     tombol "Bawa N roll ke Transit" di picking list. Satu tekanan = satu dokumen bawa (`warehouse_transfers`, `jenis` =
                `bawa_transit`), dari satu gudang untuk satu kiriman. Berlaku saat itu juga, jadi ditekan sebelum lewat gerbang: gerbang gudang
                itu hanya mengenal roll di dokumennya sendiri. Boleh bertahap.
  tiba(...)     di Transit: jumlahnya dicocokkan, atau rollnya dipindai. Roll, alokasi, dan pindaian ambilnya pindah ke tugas di Transit.
  batal(...)    tidak jadi dibawa: dokumennya tidak berlaku lagi, rollnya sedang pulang (`kembali`)
  kembali(...)  sampai lagi di gudang asal: rollnya "sudah diambil" lagi di picking list yang sama

Penerimaan memakai pintu yang sama dengan pindah gudang (`transfer_receipt_service.receive`); yang beda hanya tugas ambilnya sudah
dikerjakan, jadi tugas itu ikut pindah beserta pindaiannya (`pindah_alamat`). Dokumen ini tidak tampil di daftar Pindah Gudang dan tidak
meminta persetujuan: pesanannya sudah disetujui.

TAHAN MATI. Niatnya ditulis sebelum roll pertama ditandai. Yang mengunci pesanannya sesudah itu menuntaskan dulu (`bereskan`).
"""
from __future__ import annotations

import logging
from types import SimpleNamespace
from typing import Any, Dict, Iterable, List, Optional

from fastapi import HTTPException
from pymongo import ReturnDocument

from core_utils import new_id, next_doc_number, now_iso
from db import db
from services import jalur_kirim, outbound_task_state as ots
from services import rencana_kirim as rk

logger = logging.getLogger(__name__)
COLL = "warehouse_transfers"
BAWA = "bawa_transit"              # `warehouse_transfers.jenis` dan jenis niatnya
KEMBALI = "kembali_bawaan"         # niat pulangnya
EPS = 0.01
JALAN = ("dispatched", "partially_received")
LABEL = {"dibawa": "Sedang dibawa", "kembali": "Dibawa kembali ke gudang asal", "selesai": "Sudah tiba", "batal": "Kembali di gudang asal"}
BUKAN_BAWAAN = {"jenis": {"$ne": BAWA}}      # saringan daftar Pindah Gudang


def bawaan(t: Optional[Dict[str, Any]]) -> bool:
    return (t or {}).get("jenis") == BAWA


def keadaan(t: Dict[str, Any]) -> str:
    return ("dibawa" if t["status"] in JALAN or t["status"] == "approved" else "kembali" if t["status"] == "returning"
            else "selesai" if t["status"] == "completed" else "batal")


def isi_roll(t: Dict[str, Any]) -> List[Dict[str, Any]]:
    return [{**x, "product_id": it["product_id"], "product_name": it.get("product_name", ""), "unit": it.get("unit", "")} for it in t.get("items") or [] for x in it.get("rolls") or []]


KOLOM_ROLL = {"_id": 0, "id": 1, "status": 1, "reserved_ref": 1, "transfer_ref": 1, "last_transfer": 1, "returned_from_transfer": 1}


def keadaan_roll(t: Dict[str, Any], rid: str, r: Dict[str, Any], kendala: Iterable[str] = ()) -> str:
    """Satu roll di dokumen bawa ini: `di_jalan`, `kendala` (tidak ada saat dihitung), `tiba`, atau `kembali`. `r` = rollnya sekarang (`KOLOM_ROLL`)."""
    from services.roll_service import owned_by_transfer
    if (r.get("last_transfer") or {}).get("ref_id") == t["id"]:
        return "tiba"
    if r.get("status") == "in_transit_transfer" and owned_by_transfer(r, t["id"]):
        return "kendala" if rid in kendala else "di_jalan"
    if (r.get("returned_from_transfer") or {}).get("ref_id") == t["id"]:
        return "kembali"
    return "tiba" if t["status"] == "completed" else "kembali"      # sudah berpindah lagi sesudahnya


# ── membawa ─────────────────────────────────────────────────────────────────────────────────────────────────────────
async def bawa(warehouse_id: str, order_id: str, rencana_id: str, roll_ids: Iterable[str], actor: Dict[str, Any]) -> Dict[str, Any]:
    """→ dokumen bawanya. Ditekan dua kali dengan roll yang sama → dokumen yang pertama."""
    from services import niat as _niat, so_cancel_service
    from services.cutting_service import pending_handoffs
    from services.loading_check_service import roll_siap
    from services.pesanan_tuntas import kunci_pesanan
    from services.roll_ditolak_pesanan import periksa_kirim
    minta = list(dict.fromkeys(str(x) for x in roll_ids if x))
    if not minta:
        raise rk.galat("ROLL_KOSONG", "Belum ada roll yang dipilih. Pindai dulu roll yang dibawa.", 400)
    j = await jalur_kirim.satu(warehouse_id)
    if j["cara"] != jalur_kirim.TRANSIT:
        raise rk.galat("BUKAN_TRANSIT", f"{j['gudang']} mengirim langsung, tidak lewat Transit. Barangnya sudah tampil di Siap dimuat.", 409)
    async with kunci_pesanan(order_id, "membawa barang ke Transit", tunggu=30.0):
        order = await db.sales_orders.find_one({"id": order_id}, {"_id": 0}) or {}
        r = rk.satu(order, rencana_id) if order else None
        if not r:
            raise rk.galat("KIRIMAN_HILANG", "Kiriman ini sudah berubah. Muat ulang daftarnya.", 409)
        lama = await db[COLL].find_one({"jenis": BAWA, "sales_order_id": order_id, "source_warehouse_id": warehouse_id, "status": {"$in": list(JALAN)},
                                        "items.rolls.roll_id": {"$in": minta}}, {"_id": 0})
        if lama and {x["roll_id"] for x in isi_roll(lama)} == set(minta):
            return lama
        await so_cancel_service.assert_not_pending(order_id)
        siap = {x["id"]: x for x in await roll_siap(order_id, warehouse_id, r["id"], so=order)}
        asing = [i for i in minta if i not in siap]
        if asing:
            no = [x.get("roll_no") or x["id"] async for x in db.inventory_rolls.find({"id": {"$in": asing}}, {"_id": 0, "id": 1, "roll_no": 1})] or asing
            raise rk.galat("ROLL_BERUBAH", f"Roll {', '.join(no[:5])} tidak bisa dibawa: belum diambil, sudah dibawa, atau bukan milik kiriman ini. Muat ulang daftarnya.", 409)
        tunggu = await pending_handoffs(order_id, r["id"], "", minta)
        if tunggu:
            raise rk.galat("BELUM_DITERIMA_CUTTING", f"{len(tunggu)} hasil potong belum diterima Admin Cutting. Serahkan dulu, baru dibawa ke Transit.", 409)
        await periksa_kirim(order_id, warehouse_id, minta)
        from services import registration_freeze as _rfz
        for tid in {siap[i]["task_id"] for i in minta if siap[i]["task_id"]}:
            await _rfz.assert_task_movable(await db.wms_tasks.find_one({"id": tid}, {"_id": 0}) or {}, "membawa barang ke Transit")
        pt = order.get("entity_id") or ""
        isi = {"order_id": order_id, "rencana_id": r["id"], "asal": warehouse_id, "tujuan": j["transit_id"], "roll_ids": minta}
        n = await _niat.mulai(BAWA, new_id("trn"), entity_id=pt, number=await next_doc_number(COLL, "code", "TRF-", entity_id=pt or None), isi=isi, actor=actor)
        try:
            return await _kerjakan(n, actor)
        except Exception as exc:
            if not await _tidak_jadi(n, exc):
                await _niat.gagal(n, exc)
            raise


async def _kerjakan(n: Dict[str, Any], actor: Dict[str, Any]) -> Dict[str, Any]:
    """Semua langkahnya aman diulang: roll ditandai, dokumennya lahir, rollnya berangkat, lalu isi dokumen disamakan dengan yang berangkat."""
    from dependencies import audit
    from services import niat as _niat, pindah_gudang, roll_service, status_history as _sh
    from services.loading_check_service import EXPECTED_STATUSES
    tid, isi = n["doc_id"], n["isi"]
    t = await db[COLL].find_one({"id": tid}, {"_id": 0}) or await _lahirkan(n, actor)
    if t["status"] == "approved":
        await roll_service.dispatch_wh_transfer_rolls(tid, source_document=f"transfer_{t['code']}", lanjut=True, status=EXPECTED_STATUSES)
        berangkat = await pindah_gudang.isi_berangkat(t)
        await db[COLL].update_one({"id": tid, "status": "approved"}, {
            "$set": {**berangkat, "status": "dispatched", "dispatched_at": now_iso(), "updated_at": now_iso()},
            "$push": {"status_history": _sh.entry("dispatched", user=actor.get("name", ""), note="dibawa ke Transit", action="bawa")}})
    await db.sales_orders.update_one({"id": isi["order_id"]}, {"$addToSet": {"linked_transfer_ids": tid}})
    await _niat.tutup(n)
    t = await db[COLL].find_one({"id": tid}, {"_id": 0})
    await audit(actor.get("name", ""), "transit_carry_started", "transfer", tid, {"code": t["code"], "order_id": isi["order_id"], "roll": len(isi_roll(t))})
    await _kabari_transit(t)
    return t


async def _lahirkan(n: Dict[str, Any], actor: Dict[str, Any]) -> Dict[str, Any]:
    """Roll ditandai milik dokumen ini (komitmen pesanannya tetap), lalu dokumennya ditulis."""
    from services import line_scope, roll_service
    isi, tid = n["isi"], n["doc_id"]
    order = await db.sales_orders.find_one({"id": isi["order_id"]}, {"_id": 0, "number": 1, "customer_name": 1, "entity_id": 1}) or {}
    rolls = {r["id"]: r async for r in db.inventory_rolls.find({"id": {"$in": isi["roll_ids"]}}, {"_id": 0})}
    for rid in isi["roll_ids"]:
        r = rolls.get(rid) or {}
        if roll_service.owned_by_transfer(r, tid):
            continue
        res = await db.inventory_rolls.update_one(
            {**roll_service.held_cas(r), "reserved_ref.id": isi["order_id"], "warehouse_id": isi["asal"], "transfer_ref": r.get("transfer_ref"), "length_remaining": r["length_remaining"]},
            {"$set": {"transfer_ref": {"type": "wh_transfer", "id": tid, "so_id": isi["order_id"]}, "updated_at": now_iso()}}) if r else None
        if not res or not res.matched_count:
            raise rk.galat("ROLL_BERUBAH", f"Roll {r.get('roll_no') or rid} baru saja berubah. Muat ulang daftarnya, lalu bawa lagi.", 409)
    prod = {p["id"]: p async for p in db.products.find({"id": {"$in": list({r["product_id"] for r in rolls.values()})}}, {"_id": 0, "id": 1, "sku": 1, "name": 1, "base_unit": 1, "line_code": 1})}
    per: Dict[str, List[Dict[str, Any]]] = {}
    for rid in isi["roll_ids"]:
        per.setdefault(rolls[rid]["product_id"], []).append(rolls[rid])
    barang = [{"product_id": pid, "sku": (prod.get(pid) or {}).get("sku", ""), "product_name": (prod.get(pid) or {}).get("name", ""), "unit": rs[0].get("unit") or (prod.get(pid) or {}).get("base_unit") or "",
               "owner_entity_id": rs[0].get("owner_entity_id"), "qty": round(sum(float(r["length_remaining"]) for r in rs), 2), "qty_rolls": len(rs), "roll_ids": [r["id"] for r in rs],
               "lots": sorted({r["lot"] for r in rs if r.get("lot")}), "line_code": str((prod.get(pid) or {}).get("line_code") or "").strip().lower(),
               "rolls": [{"roll_id": r["id"], "roll_no": r.get("roll_no"), "lot": r.get("lot"), "length": float(r["length_remaining"]), "committed_so": isi["order_id"]} for r in rs]}
              for pid, rs in per.items()]
    kini = now_iso()
    t = {"id": tid, "code": n["number"], "transfer_kind": "intra_entity", "jenis": BAWA, "entity_id": order.get("entity_id"), "source_warehouse_id": isi["asal"], "dest_warehouse_id": isi["tujuan"],
         "status": "approved", "items": barang, "line_codes": line_scope.codes_from_items(barang), "notes": "", "requested_by": actor.get("name", ""), "requested_by_id": actor.get("id", ""),
         "approved_by": None, "approved_at": None, "sales_order_id": isi["order_id"], "sales_order_number": order.get("number", ""), "sales_order_customer": order.get("customer_name", ""),
         "rencana_id": isi["rencana_id"], "created_at": kini, "updated_at": kini}
    await db[COLL].update_one({"id": tid}, {"$setOnInsert": t}, upsert=True)
    return t


async def _tidak_jadi(n: Dict[str, Any], exc: Exception) -> bool:
    """Belum ada satu roll pun yang berangkat dan penolakannya aturan: tandanya dilepas, dokumennya batal, niatnya ditutup. False = diteruskan nanti."""
    from services import niat as _niat, roll_service
    tid = n["doc_id"]
    if not isinstance(exc, HTTPException) or await roll_service.transfer_held_rolls(tid, ["in_transit_transfer"]):
        return False
    await db.inventory_rolls.update_many({"id": {"$in": n["isi"]["roll_ids"]}, "transfer_ref.id": tid}, {"$set": {"transfer_ref": None}})
    await db[COLL].update_one({"id": tid, "status": "approved"}, {"$set": {"status": "cancelled", "cancelled_at": now_iso(), "cancelled_reason": _niat._pesan(exc)[:300]}})
    await _niat.tutup(n, batal=True)
    return True


async def lanjutkan(n: Dict[str, Any], actor: Dict[str, Any]) -> Any:
    from services.pesanan_tuntas import kunci_pesanan
    async with kunci_pesanan(n["isi"]["order_id"], "membawa barang ke Transit", kecuali=n["id"]):
        try:
            return await _kerjakan(n, n.get("actor") or actor)
        except Exception as exc:
            if await _tidak_jadi(n, exc):
                return None
            raise


async def bereskan(order_id: str, kecuali: str = "") -> None:
    """Bawaan pesanan ini yang prosesnya mati (dibawa, diterima, atau dikembalikan) dituntaskan. Dipanggil sambil memegang kunci pesanannya, jadi
    pemiliknya pasti sudah mati."""
    from services import niat as _niat, transfer_receipt_service as trs
    dok = await db[COLL].distinct("id", {"sales_order_id": order_id, "jenis": BAWA})      # niat bawanya sendiri dicari lewat pesanannya: dokumennya mungkin belum sempat jadi
    for n in await db[_niat.COLL].find({"gl_status": {"$in": ["pending", "failed"]}, "id": {"$ne": kecuali}, "$or": [
            {"isi.order_id": order_id, "jenis": {"$in": [BAWA, KEMBALI]}}, *([{"doc_id": {"$in": dok}, "jenis": trs.JENIS_TERIMA}] if dok else [])]}, {"_id": 0, "id": 1}).sort("created_at", 1).to_list(None):
        await _niat.lanjutkan(n["id"], mati=True)


# ── tiba di Transit ─────────────────────────────────────────────────────────────────────────────────────────────────
async def menuju(roll: Dict[str, Any], actor: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """Bawaan yang sedang mengantar roll ini, bila yang memindai bekerja di gudang tempat ia diterima (Transit; gudang asal bila sedang kembali)."""
    from services import location_scope
    if roll.get("status") != "in_transit_transfer":
        return None
    t = await db[COLL].find_one({"id": (roll.get("transfer_ref") or {}).get("id") or "", "jenis": BAWA}, {"_id": 0, "id": 1, "code": 1, "status": 1, "source_warehouse_id": 1, "dest_warehouse_id": 1})
    ids = await location_scope.warehouse_ids_for(actor) if t else None
    return t if t and (ids is None or t["source_warehouse_id" if t["status"] == "returning" else "dest_warehouse_id"] in ids) else None


async def _di_jalan(t: Dict[str, Any]) -> List[Dict[str, Any]]:
    from services.roll_service import transfer_held_rolls
    return await transfer_held_rolls(t["id"], ["in_transit_transfer"])


async def _pilih(t: Dict[str, Any], jumlah: Optional[int], roll_ids: Iterable[str], kode: Iterable[str]) -> List[Dict[str, Any]]:
    """Roll yang dimaksud penekannya, dari yang masih di jalan. Jumlahnya beda → diminta memindai; yang bukan isinya disebut."""
    from services.daftar_muat import _kenali
    jalan = await _di_jalan(t)
    minta = [str(x).strip() for x in [*(roll_ids or []), *(kode or [])] if str(x).strip()]
    if not minta:
        if jumlah is None:
            raise rk.galat("JUMLAH_KOSONG", "Isi jumlah roll yang sampai, atau pindai rollnya.", 400)
        if int(jumlah) != len(jalan):
            raise rk.galat("JUMLAH_BEDA", f"Tercatat {len(jalan)} roll, yang dihitung {int(jumlah)}. Pindai roll yang ada satu per satu.", 409, tercatat=len(jalan), dihitung=int(jumlah))
        return jalan
    kenal = await _kenali(minta)
    per = {r["id"]: r for r in jalan}
    semua = {x["roll_id"] for x in isi_roll(t)}
    asing = [k for k in minta if kenal.get(k) not in semua]
    if asing:
        raise rk.galat("ROLL_LAIN", f"{', '.join(asing[:5])} bukan bagian {t['code']}. Sisihkan rollnya.", 409, kode=asing)
    return [per[i] for i in dict.fromkeys(kenal[k] for k in minta) if i in per]


async def tiba(t: Dict[str, Any], actor: Dict[str, Any], *, jumlah: Optional[int] = None, roll_ids: Iterable[str] = (), kode: Iterable[str] = (), sisanya_tidak_ada: bool = False,
               catatan: str = "") -> Dict[str, Any]:
    """Roll yang sampai di Transit menjadi stok Transit, tetap untuk pesanannya. Ditekan lagi: tidak menambah apa pun."""
    from services.pesanan_tuntas import kunci_pesanan
    async with kunci_pesanan(t.get("sales_order_id") or "", "menerima barang di Transit", tunggu=30.0):      # penerimaan sebelumnya yang servernya mati dituntaskan dulu
        t = await _terima(await db[COLL].find_one({"id": t["id"]}, {"_id": 0}), actor, jumlah, roll_ids, kode, sisanya_tidak_ada, catatan)
    if t["status"] == "completed":
        await _kabari_lengkap(t)
    return t


async def _terima(t: Dict[str, Any], actor: Dict[str, Any], jumlah: Optional[int], roll_ids: Iterable[str], kode: Iterable[str], sisanya_tidak_ada: bool, catatan: str) -> Dict[str, Any]:
    from services import transfer_receipt_service as trs
    if t["status"] == "completed":
        return t
    if t["status"] not in JALAN:
        raise rk.galat("TIDAK_DIBAWA", f"{t['code']} {LABEL[keadaan(t)].lower()}, jadi tidak bisa diterima di sini.", 409)
    pilih = await _pilih(t, jumlah, roll_ids, kode)
    if pilih:
        await trs.receive(t, SimpleNamespace(bin_id="", note=catatan, rule_exception_reason="", lines=[
            SimpleNamespace(roll_id=r["id"], code="", outcome="received", note="", evidence="") for r in pilih]), actor)
        await _simpan_lagi([t])      # yang tidak dipesan lagi sejak di jalan
    t = await db[COLL].find_one({"id": t["id"]}, {"_id": 0})
    if sisanya_tidak_ada:
        dilapor = {e.get("roll_id") for e in t.get("exceptions") or [] if e.get("status") == "open"}
        alasan = catatan.strip() if len(catatan.strip()) >= 5 else "Tidak ada saat dihitung di Transit"
        for r in await _di_jalan(t):
            if r["id"] not in dilapor:
                await trs.report(t, SimpleNamespace(kind="missing", roll_id=r["id"], code="", evidence="", reason=alasan), actor)
        t = await db[COLL].find_one({"id": t["id"]}, {"_id": 0})
    return t


SALIN_TUGAS = ("entity_id", "flow_type", "source_type", "order_id", "order_number", "product_id", "product_name", "sku", "unit", "stages", "rencana_id", "fulfillment_method", "pickup_date", "rencana_tanggal",
               "line_id", "line_product_id", "customer_name", "rencana_versi", "tanggal_kirim", "kiriman_ke", "versi_warna")


async def pindah_alamat(so_id: str, rolls: List[Dict[str, Any]], dest: Dict[str, Any], transfer: Dict[str, Any], actor: Dict[str, Any]) -> None:
    """Roll yang tiba di Transit: baris alokasi pesanannya dan catatan ambilnya pindah ke satu tugas di Transit per barang per kiriman.
    Dipanggil penerimaan sambil memegang kunci pesanan. Aman diulang: yang sudah pindah dilewati, dan roll yang masih tercatat di tugas asal
    dipindahkan walau alokasinya sudah."""
    from services import fulfillment_status as _fs
    so = await db.sales_orders.find_one({"id": so_id}, {"_id": 0, "allocations": 1, "status": 1})
    if not so or so.get("status") in _fs.TERMINAL_SO:
        return
    tugas = await db.wms_tasks.find({"order_id": so_id, "flow_type": "outbound", "status": {"$ne": "cancelled"}}, {"_id": 0}).to_list(None)
    terbuka = {t.get("allocation_id") for t in tugas if t["warehouse_id"] == dest["id"] and t["status"] in ots.ACTIVE_PICK}
    allocs, pindah, baru = list(so.get("allocations") or []), False, set()
    sama = ("product_id", "owner_entity_id", "line_id", "rencana_id")      # baris pesanan dan kirimannya tidak tercampur
    for roll in rolls:
        src = next((a for a in allocs if any(x.get("roll_id") == roll["id"] for x in a.get("rolls") or [])), None)
        if not src or src.get("warehouse_id") == dest["id"]:
            continue
        entry = next(x for x in src["rolls"] if x.get("roll_id") == roll["id"])
        ln = float(entry.get("length") or roll.get("length_remaining") or 0)
        dst = next((a for a in allocs if a.get("warehouse_id") == dest["id"] and a.get("bawaan") and (a["id"] in terbuka or a["id"] in baru) and all(a.get(k) == src.get(k) for k in sama)), None)
        if not dst:
            dst = {**{k: v for k, v in src.items() if k not in ("id", "rolls", "quantity")}, "id": new_id("alloc"), "warehouse_id": dest["id"], "warehouse_name": dest.get("name", ""),
                   "warehouse_city": dest.get("city", ""), "rolls": [], "quantity": 0.0, "bawaan": True, "allocation_explanation": f"Dibawa dari {src.get('warehouse_name', '')} ({transfer.get('code')})."}
            allocs.append(dst)
            baru.add(dst["id"])
        src["rolls"] = [x for x in src["rolls"] if x.get("roll_id") != roll["id"]]
        src["quantity"] = round(max(float(src.get("quantity") or 0) - ln, 0.0), 2)
        dst["rolls"].append(entry)
        dst["quantity"] = round(float(dst["quantity"]) + ln, 2)
        pindah = True
    if pindah:
        from services import alokasi_pesanan
        await alokasi_pesanan.simpan_pesanan({"id": so_id}, {"$set": {"allocations": [a for a in allocs if a.get("rolls") or float(a.get("quantity") or 0) > EPS], "updated_at": now_iso()}}, aktor=actor)
    ke = {x["roll_id"]: a for a in allocs if a.get("warehouse_id") == dest["id"] for x in a.get("rolls") or [] if x.get("roll_id")}
    ids = {r["id"] for r in rolls}
    for t in [t for t in tugas if t["warehouse_id"] != dest["id"]]:
        if t.get("task_subtype") != "sample_cut":
            await _pindah_tugas(t, rolls, ke, dest, transfer, actor)
        elif t.get("roll_id") in ids:      # satu tugas potong = satu hasil potong: tugasnya sendiri yang pindah
            await db.wms_tasks.update_one({"id": t["id"], "warehouse_id": t["warehouse_id"]}, {"$set": {
                "warehouse_id": dest["id"], "warehouse_name": dest.get("name", ""), "warehouse_city": dest.get("city", ""), "asal_bawaan": [t["warehouse_id"]], "updated_at": now_iso()}})
    from services import daftar_muat
    await daftar_muat.ikut_dibawa(so_id, ids, dest["id"])
    await _fs.recompute_so_status(so_id)


async def _pindah_tugas(t: Dict[str, Any], rolls: List[Dict[str, Any]], ke: Dict[str, Dict[str, Any]], dest: Dict[str, Any], transfer: Dict[str, Any], actor: Dict[str, Any]) -> None:
    """Pindaian ambil roll yang tiba pindah dari tugas gudang asal ke tugas Transit. Tugas Transit ditulis dulu, baru tugas asalnya dikurangi: mati di
    antaranya membuat rollnya tercatat di dua tempat sesaat, tidak pernah hilang, dan pengulangannya merapikan."""
    from services import pintu_status
    log = [dict(e) for e in t.get("scan_log") or []]
    sudah = {e.get("roll_id") for e in log if e.get("scan_type") == "pick_dibawa"}
    per_tujuan: Dict[str, List[Dict[str, Any]]] = {}
    jumlah, banyak = 0.0, 0
    for r in rolls:
        a = ke.get(r["id"])
        if not a or r["product_id"] != t["product_id"] or r["id"] in sudah:
            continue
        e = next((e for e in log if e.get("scan_type") == "pick" and e.get("roll_id") == r["id"]), None)
        if not e:      # diambil tanpa pindai (jalur darurat): rollnya baru diketahui saat dibawa
            panjang = float(r["length_remaining"])
            induk = next((e for e in log if e.get("scan_type") == "pick" and not e.get("roll_id") and float(e.get("actual_qty") or 0) >= panjang - EPS), None)
            if not induk:
                continue
            induk["actual_qty"] = round(float(induk["actual_qty"]) - panjang, 4)
            e = {**induk, "id": f"{induk['id']}_{r['id']}", "roll_id": r["id"], "actual_qty": panjang}
            log.append(e)
        per_tujuan.setdefault(a["id"], []).append({**e, "asal_gudang": t["warehouse_id"], "bawaan_id": transfer["id"]})
        e.update({"scan_type": "pick_dibawa", "bawaan_id": transfer["id"]})
        jumlah, banyak = jumlah + float(e.get("actual_qty") or 0), banyak + 1
    if not per_tujuan:
        return
    for aid, entri in per_tujuan.items():
        await _tugas_transit(t, aid, entri, dest, actor)
    q, p, s = round(max(float(t.get("quantity") or 0) - jumlah, 0.0), 2), round(max(float(t.get("picked_qty") or 0) - jumlah, 0.0), 4), float(t.get("shipped_qty") or 0)
    status = ("dispatched" if s > EPS else "cancelled") if q <= s + EPS else t["status"] if t["status"] == "escalated" else ots.derived_status(q, p, s)
    selesai = {"cancel_reason": f"Selesai dibawa ke {dest.get('name', 'Transit')}", "cancelled_by": actor.get("name", ""), "dibawa_ke": dest["id"]} if status == "cancelled" else {}
    res = await pintu_status.ambil("wms_tasks", {"id": t["id"], "status": t["status"], "picked_qty": t.get("picked_qty"), "saga_lock": {"$exists": False}}, {
        "$set": {"scan_log": log, "quantity": q, "picked_qty": p, "status": status, "updated_at": now_iso(), **selesai},
        "$push": {"status_history": ots.history_entry(status, actor.get("name", ""), "dibawa", f"{transfer.get('code')}: {banyak} roll tiba di {dest.get('name', '')}", dari=t["status"])}},
        aktor=actor, catatan=transfer.get("code", ""))
    if not res:
        raise HTTPException(status_code=409, detail="Tugas ambilnya baru saja berubah. Tekan Tiba sekali lagi.")


async def _tugas_transit(asal: Dict[str, Any], allocation_id: str, entri: List[Dict[str, Any]], dest: Dict[str, Any], actor: Dict[str, Any]) -> None:
    from services import doc_refs_service as _refs, pintu_status
    kini = now_iso()
    t = await db.wms_tasks.find_one({"allocation_id": allocation_id, "status": {"$ne": "cancelled"}}, {"_id": 0})
    if not t:
        t = {**{k: asal[k] for k in SALIN_TUGAS if k in asal}, "id": f"wms_{allocation_id}", "allocation_id": allocation_id, "warehouse_id": dest["id"], "warehouse_name": dest.get("name", ""),
             "warehouse_city": dest.get("city", ""), "quantity": 0.0, "picked_qty": 0.0, "shipped_qty": 0.0, "bin_id": "", "batch": "", "lot": "", "roll_id": "", "status": "created", "scan_log": [],
             "asal_bawaan": [], "status_history": [], "created_by": actor.get("name", ""), "created_at": kini, "updated_at": kini}
        await db.wms_tasks.update_one({"id": t["id"]}, {"$setOnInsert": t}, upsert=True)
        await _refs.safe_link(("picking_task", t["id"]), ("sales_order", asal["order_id"]), "parent", note="barang yang dibawa ke Transit")
    punya = {e.get("roll_id") for e in t.get("scan_log") or [] if e.get("scan_type") == "pick"}
    tambah = [e for e in entri if e["roll_id"] not in punya]
    if not tambah:
        return
    n = sum(float(e.get("actual_qty") or 0) for e in tambah)
    q, p = round(float(t["quantity"]) + n, 2), round(float(t.get("picked_qty") or 0) + n, 4)
    status = ots.derived_status(q, p, t.get("shipped_qty") or 0)
    res = await pintu_status.ambil("wms_tasks", {"id": t["id"], "status": t["status"], "picked_qty": t.get("picked_qty")}, {
        "$set": {"quantity": q, "picked_qty": p, "status": status, "roll_id": tambah[-1]["roll_id"], "updated_at": kini}, "$addToSet": {"asal_bawaan": asal["warehouse_id"]},
        "$push": {"scan_log": {"$each": tambah}, "status_history": ots.history_entry(status, actor.get("name", ""), "tiba", f"{len(tambah)} roll dari {asal.get('warehouse_name', '')}", dari=t["status"])}}, aktor=actor)
    if not res:
        raise HTTPException(status_code=409, detail="Barang pesanan ini di Transit baru saja berubah. Tekan Tiba sekali lagi.")


# ── tidak jadi dibawa ───────────────────────────────────────────────────────────────────────────────────────────────
async def batal(t: Dict[str, Any], alasan: str, actor: Dict[str, Any]) -> Dict[str, Any]:
    """Dokumennya berhenti berlaku sekarang juga (gerbang tidak lagi meluluskannya); rollnya ditunggu di gudang asal (`kembali`)."""
    from input_rules import require_reason
    from services.pesanan_tuntas import kunci_pesanan
    alasan = require_reason(alasan, label="Alasan membatalkan")
    async with kunci_pesanan(t.get("sales_order_id") or "", "membatalkan bawaan", tunggu=30.0):
        return await _batalkan(await db[COLL].find_one({"id": t["id"]}, {"_id": 0}), alasan, actor)


async def _batalkan(t: Dict[str, Any], alasan: str, actor: Dict[str, Any]) -> Dict[str, Any]:
    if t["status"] == "returning":
        return t
    if t["status"] == "partially_received":
        raise rk.galat("SEBAGIAN_TIBA", "Sebagian rollnya sudah tiba di Transit. Sisanya dikembalikan lewat Sudah kembali di gudang asal.", 409)
    if t["status"] != "dispatched":
        raise rk.galat("SUDAH_SELESAI", f"{t['code']} {LABEL[keadaan(t)].lower()}. Muat ulang daftarnya.", 409)
    res = await _berhenti(t, ("dispatched",), alasan, actor.get("name", ""))
    if not res:
        raise rk.galat("STATE_CHANGED", "Bawaan ini baru saja berubah. Muat ulang daftarnya.", 409)
    return res


async def _berhenti(t: Dict[str, Any], dari: Iterable[str], alasan: str, oleh: str) -> Optional[Dict[str, Any]]:
    """Dokumennya tidak berlaku lagi mulai sekarang; roll yang masih di jalan ditunggu di gudang asal. None = keburu berubah."""
    from services import status_history as _sh
    return await db[COLL].find_one_and_update({"id": t["id"], "status": {"$in": list(dari)}, "saga_lock": {"$exists": False}}, {
        "$set": {"status": "returning", "return_requested": {"by": oleh, "at": now_iso(), "reason": alasan, "from_status": t["status"]}, "updated_at": now_iso()},
        "$push": {"status_history": _sh.entry("returning", user=oleh, note=alasan, action="cancel_in_transit")}}, projection={"_id": 0}, return_document=ReturnDocument.AFTER)


async def kembali(t: Dict[str, Any], actor: Dict[str, Any], *, jumlah: Optional[int] = None, roll_ids: Iterable[str] = (), kode: Iterable[str] = ()) -> Dict[str, Any]:
    """Roll yang masih tercatat di jalan sampai lagi di gudang asalnya: tetap terambil untuk pesanannya, atau bebas dan menunggu ditaruh di rak
    bila pesanannya sudah batal."""
    from services import niat as _niat
    from services.pesanan_tuntas import kunci_pesanan
    async with kunci_pesanan(t.get("sales_order_id") or "", "mengembalikan roll ke gudang asal", tunggu=30.0):
        t = await db[COLL].find_one({"id": t["id"]}, {"_id": 0})
        if t["status"] in ("cancelled", "returned"):
            return t
        if t["status"] not in (*JALAN, "returning"):
            raise rk.galat("SUDAH_SELESAI", f"{t['code']} {LABEL[keadaan(t)].lower()}. Muat ulang daftarnya.", 409)
        pilih = await _pilih(t, jumlah, roll_ids, kode)
        if not pilih:
            return t
        n = await _niat.mulai(KEMBALI, t["id"], entity_id=t.get("entity_id") or "", number=t["code"], actor=actor, isi={
            "order_id": t.get("sales_order_id") or "", "roll_ids": [r["id"] for r in pilih], "alasan": (t.get("return_requested") or {}).get("reason") or "Tidak jadi dibawa ke Transit"})
        try:
            await _pulangkan(n, actor)
        except Exception as exc:
            await _niat.gagal(n, exc)
            raise
    return await db[COLL].find_one({"id": t["id"]}, {"_id": 0})


async def lanjutkan_kembali(n: Dict[str, Any], actor: Dict[str, Any]) -> None:
    from services.pesanan_tuntas import kunci_pesanan
    async with kunci_pesanan(n["isi"]["order_id"], "mengembalikan roll ke gudang asal", kecuali=n["id"]):
        await _pulangkan(n, n.get("actor") or actor)


async def _pulangkan(n: Dict[str, Any], actor: Dict[str, Any]) -> None:
    from services import location_service, niat as _niat, transfer_receipt_service as trs
    t = await db[COLL].find_one({"id": n["doc_id"]}, {"_id": 0})
    for rid in n["isi"]["roll_ids"]:
        r = await db.inventory_rolls.find_one({"id": rid}, {"_id": 0})
        if not r or not await trs.kembalikan_roll(r, t, n["isi"]["alasan"], actor):
            continue
        await db[COLL].update_one({"id": t["id"], "exceptions": {"$elemMatch": {"roll_id": rid, "status": "open"}}}, {"$set": {
            "exceptions.$.status": "resolved", "exceptions.$.resolution": "return_to_source", "exceptions.$.resolved_by": actor.get("name", ""), "exceptions.$.resolved_at": now_iso()}})
        await location_service.menunggu_rak(r, t.get("sales_order_id") or "", n["isi"]["alasan"])      # hanya bila pesanannya sudah batal dan rollnya bebas
    await trs._refresh_status(t["id"], actor.get("name", ""))
    await _niat.tutup(n)


async def sesudah_lepas(order_id: str, alasan: str) -> None:
    """Pesanannya baru melepas rollnya: batal, sisanya ditutup, atau satu barangnya dibatalkan. Dipanggil `roll_service` di ujung tiap pelepasan, jadi
    tidak ada pintu yang bisa melewatkannya. Bawaan yang seluruh isinya di jalan tidak dipesan lagi berhenti berlaku dan pulang ke gudang asalnya;
    yang sebagian masih dipesan jalan terus. Yang bebas dan sudah berdiri di Transit masuk draf Perintah simpan. Aman diulang."""
    rows = await db[COLL].find({"jenis": BAWA, "sales_order_id": order_id, "status": {"$ne": "cancelled"}}, {"_id": 0}).to_list(None)
    for t in rows:
        if t["status"] not in (*JALAN, "returning"):
            continue
        jalan = await _di_jalan(t)
        if not jalan or any((r.get("reserved_ref") or {}).get("id") == order_id for r in jalan):
            continue
        if t["status"] == "returning" or await _berhenti(t, JALAN, alasan or "Tidak dipesan lagi", "Sistem"):
            await _kabari_asal(t, len(jalan))
    await _simpan_lagi(rows)


async def _simpan_lagi(rows: List[Dict[str, Any]]) -> None:
    """Roll dari bawaan ini yang bebas dan masih berdiri di Transit langsung masuk draf Perintah simpan, supaya tidak menumpuk di sana."""
    from services import location_service
    from services.inbound_qc_common import auto_draft_after_release
    for t in rows:
        bebas = await db.inventory_rolls.find({"last_transfer.ref_id": t["id"], "warehouse_id": t["dest_warehouse_id"], "status": "available", "reserved_ref": None,
                                               "journey.putaway_order_id": {"$in": [None, ""]}}, {"_id": 0, "id": 1, "bin_id": 1}).to_list(None)
        if not bebas:
            continue
        for r in bebas:
            await location_service.menunggu_rak(r, t["sales_order_id"], "Tidak dipesan lagi")
        ids = [r["id"] for r in bebas]
        await db.inventory_rolls.update_many({"id": {"$in": ids}, "status": "available"}, {"$set": {"journey.stage": "received_transit", "journey.routing": "store", "updated_at": now_iso()}})
        await auto_draft_after_release(ids, {"type": "sales_order_cancel", "id": t["sales_order_id"], "number": t["sales_order_number"]}, "Sistem")


# ── kabar ───────────────────────────────────────────────────────────────────────────────────────────────────────────
async def _kabar(gudang: str, jenis: str, judul: str, isi: str, link: str, ref: str, t: Dict[str, Any], izin: tuple = ("wms", "update")) -> None:
    from services import notification_service as notif
    try:
        await notif.create_addressed(permission=izin, entity_id=t.get("entity_id"), warehouse_id=gudang, notif_type=jenis, title=judul, body=isi, severity="info", link=link, ref=ref,
                                     doc_type="sales_order", doc_id=t.get("sales_order_id"))
    except Exception as exc:  # noqa: BLE001 — kabar tidak menggagalkan barangnya
        logger.warning("[bawa] kabar %s gagal: %s", ref, exc)


async def _nama(wid: str) -> str:
    return (await db.warehouses.find_one({"id": wid}, {"_id": 0, "name": 1}) or {}).get("name", "gudang")


async def _kabari_transit(t: Dict[str, Any]) -> None:
    await _kabar(t["dest_warehouse_id"], "bawaan_ke_transit", f"{len(isi_roll(t))} roll sedang dibawa ke Transit",
                 f"Dari {await _nama(t['source_warehouse_id'])} untuk {t['sales_order_number']}, {t['sales_order_customer']}.", "bawaan", f"{t['id']}:dibawa", t)


async def _kabari_asal(t: Dict[str, Any], banyak: int) -> None:
    await _kabar(t["source_warehouse_id"], "bawaan_kembali", f"{banyak} roll {t['sales_order_number']} dibawa kembali",
                 "Barangnya tidak dipesan lagi. Terima lagi rollnya di gudang asal, lalu taruh di raknya.", "wms-outbound", f"{t['id']}:kembali", t)


async def _kabari_lengkap(t: Dict[str, Any]) -> None:
    from services import siap_dimuat
    b = await siap_dimuat.kiriman(t["sales_order_id"], t.get("rencana_id") or "", t["dest_warehouse_id"])
    if b and b["lengkap"]:
        await _kabar(t["dest_warehouse_id"], "kiriman_siap_dimuat", f"{t['sales_order_number']} siap dimuat",
                     f"{b['siap']['roll']} roll untuk {t['sales_order_customer']} sudah lengkap di {await _nama(t['dest_warehouse_id'])}.", "siap-dimuat", f"{t['id']}:siap", t, izin=("logistics", "manage"))


# ── membaca ─────────────────────────────────────────────────────────────────────────────────────────────────────────
async def tampil(rows: List[Dict[str, Any]], boleh: Optional[Iterable[str]] = None) -> List[Dict[str, Any]]:
    """Dokumen bawa untuk layar. `boleh` = gudang tugas pembacanya (None = semua): tombolnya hanya di sisi gudangnya sendiri."""
    from services.handheld_tasks import wh_names
    if not rows:
        return []
    nama = await wh_names(list({w for t in rows for w in (t["source_warehouse_id"], t["dest_warehouse_id"])}))
    rolls = {r["id"]: r async for r in db.inventory_rolls.find({"id": {"$in": [x["roll_id"] for t in rows for x in isi_roll(t)]}}, KOLOM_ROLL)}
    gudang = None if boleh is None else set(boleh)
    out = []
    for t in rows:
        kendala = {e.get("roll_id") for e in t.get("exceptions") or [] if e.get("status") == "open"}
        isi = [{"roll_id": x["roll_id"], "roll_no": x.get("roll_no") or "", "product_name": x["product_name"], "lot": x.get("lot") or "", "panjang": round(float(x.get("length") or 0), 2), "satuan": x["unit"],
                "keadaan": keadaan_roll(t, x["roll_id"], rolls.get(x["roll_id"]) or {}, kendala)} for x in isi_roll(t)]
        jumlah: Dict[str, float] = {}
        for x in isi:
            jumlah[x["satuan"]] = round(jumlah.get(x["satuan"], 0.0) + x["panjang"], 2)
        jalan, k = sum(1 for x in isi if x["keadaan"] in ("di_jalan", "kendala")), keadaan(t)
        asal, tujuan = (gudang is None or t["source_warehouse_id"] in gudang), (gudang is None or t["dest_warehouse_id"] in gudang)
        out.append({"id": t["id"], "kode": t["code"], "status": k, "status_label": LABEL[k], "order_id": t["sales_order_id"], "order_number": t["sales_order_number"], "customer_name": t["sales_order_customer"],
                    "entity_id": t.get("entity_id"), "rencana_id": t.get("rencana_id") or "", "asal": {"id": t["source_warehouse_id"], "nama": nama.get(t["source_warehouse_id"], "")},
                    "tujuan": {"id": t["dest_warehouse_id"], "nama": nama.get(t["dest_warehouse_id"], "")}, "oleh": t.get("requested_by", ""), "pada": t["created_at"],
                    "alasan_batal": (t.get("return_requested") or {}).get("reason", ""),
                    "roll": {"total": len(isi), "tiba": sum(1 for x in isi if x["keadaan"] == "tiba"), "di_jalan": jalan, "kendala": sum(1 for x in isi if x["keadaan"] == "kendala")},
                    "jumlah": [{"qty": q, "unit": u} for u, q in jumlah.items()], "rolls": isi,
                    "aksi": {"tiba": bool(jalan) and t["status"] in JALAN and tujuan, "batal": t["status"] == "dispatched" and asal,
                             "kembali": bool(jalan) and asal and (t["status"] in ("returning", "partially_received") or bool(kendala))}})
    return out


STATUS = {"dibawa": ["approved", *JALAN], "kembali": ["returning"], "selesai": ["completed", "cancelled", "returned"]}


async def daftar(arah: str, gudang: Optional[List[str]], pts: Iterable[str], *, status: str = "", cari: str = "", boleh: Optional[Iterable[str]] = None, pesanan: Optional[List[str]] = None) -> List[Dict[str, Any]]:
    """`gudang` = gudang yang sedang dilihat (None = semua); `pts` = PT pembacanya; `boleh` = gudang tugas akunnya."""
    from pagination import build_search
    sisi = {"masuk": ["dest_warehouse_id"], "keluar": ["source_warehouse_id"]}.get(arah, ["dest_warehouse_id", "source_warehouse_id"])
    dan: List[Dict[str, Any]] = [{"$or": [{k: {"$in": list(gudang)}} for k in sisi]}] if gudang is not None else []
    if pesanan is not None:
        dan.append({"sales_order_id": {"$in": pesanan}})
    s = build_search(cari, ["code", "sales_order_number", "sales_order_customer", "items.rolls.roll_no"])
    if s:
        dan.append(s)
    q = {"jenis": BAWA, "entity_id": {"$in": list(pts)}, "status": {"$in": STATUS.get(status, [*STATUS["dibawa"], *STATUS["kembali"]])}, **({"$and": dan} if dan else {})}
    if status == "selesai" and not cari:      # riwayatnya sejauh yang ditampilkan picking list; yang lebih lama lewat pencarian
        from datetime import datetime, timedelta, timezone

        from services.picking_list import HARI_SELESAI
        q["updated_at"] = {"$gte": (datetime.now(timezone.utc) - timedelta(days=HARI_SELESAI)).isoformat()}
    return await tampil(await db[COLL].find(q, {"_id": 0}).sort([("created_at", -1), ("id", -1)]).to_list(None), boleh)
