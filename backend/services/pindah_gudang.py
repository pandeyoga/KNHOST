"""PINDAH-1 — melahirkan pindah gudang, menjaga isinya, dan melepas roll yang tertahan tanpa pindahan. Satu pintu; penerimaannya di
`transfer_receipt_service`, rollnya di `roll_service`.

Sebabnya: roll ditahan dulu, dokumennya menyusul. Server yang mati di antaranya meninggalkan roll "dipesan" oleh pindahan yang tidak pernah
ada. Sekarang niatnya ditulis dulu (`niat.py`, jenis `buat_pindah`) beserta id dan nomor pindahannya: diteruskan → pindahan yang sama;
tidak bisa lagi (rollnya keburu diambil, pesanannya batal) → semua yang sempat ditahan dilepas dan niatnya ditutup.
"""
from __future__ import annotations

import logging
from typing import Any, Dict, Iterable, List, Optional

from fastapi import HTTPException

from core_utils import new_id, next_doc_number, now_iso, safe_doc
from db import db
from services import dual_qty_service as _dual  # FASE U — dua satuan (roll + ukuran)
from services import line_scope, roll_service, transfer_receipt_service as trs
from services import roll_state as _rs

logger = logging.getLogger(__name__)
COLL = "warehouse_transfers"
JENIS_BUAT = "buat_pindah"
JENIS_LEPAS = "lepas_tertahan"


# ── membuat ─────────────────────────────────────────────────────────────────────────────────────────────────────────
async def buat(kepala: Dict[str, Any], bagian: List[Dict[str, Any]], actor: Dict[str, Any], *, kiriman: Any = None) -> List[Dict[str, Any]]:
    """`kepala` = {asal, tujuan, catatan, diminta_oleh, pesanan, pt_aktif, boleh}; `bagian` = [{pt, items}], satu pindahan per PT pemilik roll.
    `boleh` = PT yang stoknya boleh dipakai pembuatnya. Semua lahir atau tidak satu pun. `kiriman` = isi permintaannya: yang sama persis dikirim lagi
    (jawaban hilang, server mati) → pindahan yang pertama."""
    from services import niat as _niat
    from services.pesanan_tuntas import kunci_pesanan
    kunci = _niat.kunci_niat(JENIS_BUAT, kiriman) if kiriman is not None else ""
    lama = await _niat.kiriman_ulang(JENIS_BUAT, kunci)
    if lama:
        if lama["gl_status"] != "posted":
            await _niat.lanjutkan(lama["id"], actor, paksa=True)
            lama = await db.niat_transaksi.find_one({"id": lama["id"]}, {"_id": 0})
        if (lama.get("langkah") or {}).get("urung"):
            raise await _tidak_jadi(lama)
        return await _dokumennya(lama["isi"])
    if kepala["pesanan"]:
        await _bukan_ke_transitnya(kepala["asal"], kepala["tujuan"])
    isi = {**kepala, "bagian": [{**b, "id": new_id("trn"), "kode": await next_doc_number(
        COLL, "code", "TRF-", entity_id=b["pt"] or kepala["pt_aktif"] or None)} for b in bagian]}   # FASE E-1 (E1.7) — nomor per PT
    async with kunci_pesanan([kepala["pesanan"]] if kepala["pesanan"] else [], "memindahkan roll pesanan"):
        n = await _niat.mulai(JENIS_BUAT, isi["bagian"][0]["id"], entity_id=isi["bagian"][0]["pt"] or kepala["pt_aktif"] or "",
                              number=isi["bagian"][0]["kode"], isi=isi, actor=actor, kunci=kunci)
        await _kerjakan(n, actor)
    return await _dokumennya(isi)


async def _bukan_ke_transitnya(asal: str, tujuan: str) -> None:
    """ALUR-KIRIM (INV-KIRIM-02) — barang pesanan sampai di Transit hanya lewat picking list gudangnya. Ke gudang lain tetap pindah gudang biasa."""
    from services import jalur_kirim
    j = await jalur_kirim.satu(asal)
    if j["cara"] == jalur_kirim.TRANSIT and j["transit_id"] == tujuan:
        raise HTTPException(status_code=409, detail=f"Barang pesanan dari {j['gudang']} ke {j['transit_nama']} dibawa lewat picking list: buka pesanannya di Barang Keluar, "
                                                    "lalu tekan Bawa ke Transit.")


async def lanjutkan_buat(n: Dict[str, Any], actor: Dict[str, Any]) -> None:
    """`niat.PELANJUT_NIAT`. Yang tidak bisa lagi dibuat bukan sisa pekerjaan: rollnya sudah dilepas dan niatnya ditutup."""
    from services import niat as _niat
    from services.kunci_pesanan import kunci_pesanan
    async with kunci_pesanan([n["isi"]["pesanan"]] if n["isi"]["pesanan"] else [], "memindahkan roll pesanan"):
        for b in n["isi"]["bagian"]:
            await roll_service.lanjutkan_belah(b["id"])   # potongan yang belum lahir milik pindahan ini
        try:
            if (n.get("langkah") or {}).get("urung"):     # mati selagi diurungkan: pengurungannya yang diteruskan, bukan pembuatannya
                await _tuntaskan_urung(n)
                raise await _tidak_jadi(n)
            await _kerjakan(n, n.get("actor") or actor, lanjut=True)
        except HTTPException as exc:
            if actor.get("id") != _niat.SISTEM["id"] or n.get("gl_status") not in ("not_required", "posted"):
                raise
            logger.info("[pindah] %s tidak jadi dibuat: %s", n.get("number"), exc.detail)


async def batalkan_buat(n: Dict[str, Any], actor: Dict[str, Any]) -> None:
    """`niat.PEMBATAL_NIAT`: orang memutuskan pindahan yang terhenti tidak dibuat. Ditolak bila sudah ada yang memakainya."""
    from services import niat as _niat
    from services.kunci_pesanan import kunci_pesanan
    async with kunci_pesanan([n["isi"]["pesanan"]] if n["isi"]["pesanan"] else [], "memindahkan roll pesanan"):
        if not (n.get("langkah") or {}).get("urung"):
            dok = await _dokumennya(n["isi"])
            dipakai = [t["code"] for t in dok if not _belum_dipakai(t) and t["status"] not in TIDAK_JADI]
            if dipakai and len(dok) == len(n["isi"]["bagian"]):      # semuanya sudah lahir: tidak ada lagi yang perlu diteruskan
                await _niat.tutup(n)
                raise HTTPException(status_code=409, detail=(
                    f"{', '.join(dipakai)} sudah dibuat dan sudah disetujui atau berjalan, jadi tidak dibatalkan. Kalau pindahannya memang tidak jadi, batalkan di Pindah Gudang."))
            if dipakai:                     # tetap menunggu: sisanya dituntaskan penyapu, tidak tertahan sampai ada yang menekan
                raise _niat.belum_berubah(HTTPException(status_code=409, detail=(
                    f"{', '.join(dipakai)} sudah disetujui atau berjalan, jadi tidak bisa dibatalkan dari sini. Sisanya dituntaskan sendiri beberapa menit "
                    "lagi, atau tekan Lanjutkan sekarang. Kalau pindahannya memang tidak jadi, batalkan di Pindah Gudang.")))
            await _niat.catat(n, urung=f"tidak diteruskan oleh {actor.get('name') or 'Admin'}")
        if await _tuntaskan_urung(n):
            raise await _tidak_jadi(n)


#: Status pindahan yang tidak memegang roll karena tidak jadi. `completed` dan `returned` = sudah dijalankan orang.
TIDAK_JADI = ("cancelled", "rejected")


def _belum_dipakai(t: Dict[str, Any]) -> bool:
    return t["status"] == "waiting_approval" and "saga_lock" not in t


async def _dokumennya(isi: Dict[str, Any]) -> List[Dict[str, Any]]:
    ada = {t["id"]: safe_doc(t) async for t in db[COLL].find({"id": {"$in": [b["id"] for b in isi["bagian"]]}}, {"_id": 0})}
    return [ada[b["id"]] for b in isi["bagian"] if b["id"] in ada]


async def _tidak_jadi(n: Dict[str, Any]) -> HTTPException:
    """Galat untuk pembuatnya: apa yang tidak jadi, kenapa, dan mana yang tetap berjalan."""
    sebab = str((n.get("langkah") or {}).get("urung") or "").rstrip(". ")
    hidup = [t["code"] for t in await _dokumennya(n["isi"]) if t["status"] not in TIDAK_JADI]
    if not hidup:
        return HTTPException(status_code=409, detail=f"Pindah gudang ini tidak jadi dibuat: {sebab}. Ajukan lagi.")
    return HTTPException(status_code=409, detail=(
        f"{', '.join(hidup)} sudah dibuat dan sudah dipakai, jadi tetap berjalan. Sisanya tidak jadi: {sebab}. Ajukan lagi sisanya saja."))


async def _kerjakan(n: Dict[str, Any], actor: Dict[str, Any], lanjut: bool = False) -> None:
    from dependencies import audit
    from services import niat as _niat, pegangan
    isi = n["isi"]
    try:
        for b in isi["bagian"]:
            t = await db[COLL].find_one({"id": b["id"]}, {"_id": 0, "items": 1})
            if not t:
                t = await _lahirkan(isi, b, actor, lanjut)
            if isi["pesanan"]:
                await db.sales_orders.update_one({"id": isi["pesanan"]}, {"$addToSet": {"linked_transfer_ids": b["id"]}})
            await audit(actor.get("name", ""), "transfer_created", "transfer", b["id"], {"code": b["kode"], "items": len(t["items"])})
    except Exception as exc:
        if isinstance(exc, HTTPException) and isinstance(exc.detail, dict) and exc.detail.get("code") == pegangan.KODE:
            raise                       # sudah diteruskan proses lain: tidak ada yang ditulis dari sini
        try:
            await _niat.catat(n, urung=_niat._pesan(exc))    # ditulis dulu: mati sesudah ini meneruskan pengurungannya
            hidup = await _tuntaskan_urung(n)
        except Exception as sisa:
            await _niat.belum_jadi(n, sisa)
            raise
        if hidup:
            raise await _tidak_jadi(n) from exc
        raise
    await _niat.tutup(n)


async def _tuntaskan_urung(n: Dict[str, Any]) -> bool:
    """Tidak meninggalkan sebagian: pindahan yang belum dipakai siapa pun dibatalkan DULU, baru rollnya dilepas. Yang sudah disetujui, dikirim,
    diterima, atau sedang diputuskan orang dibiarkan hidup beserta rollnya. → ada yang dibiarkan hidup. Aman diulang."""
    from services import niat as _niat
    hidup = []
    for b in n["isi"]["bagian"]:
        await db[COLL].update_one({"id": b["id"], "status": "waiting_approval", "saga_lock": {"$exists": False}}, {"$set": {
            "status": "cancelled", "cancelled_reason": f"Tidak jadi dibuat: {n['langkah']['urung']}"[:300], "cancelled_at": now_iso(), "updated_at": now_iso()}})
        t = await db[COLL].find_one({"id": b["id"]}, {"_id": 0, "status": 1})
        if t and t["status"] not in TIDAK_JADI:
            hidup.append(b["kode"])
        else:
            await roll_service.release_wh_transfer_rolls(b["id"], lanjut=True)
    if hidup:
        await _kabari_sebagian(n, hidup)
    n["gl_status"] = "posted" if hidup else "not_required"
    await _niat.tutup(n, batal=not hidup)
    return bool(hidup)


async def _kabari_sebagian(n: Dict[str, Any], hidup: List[str]) -> None:
    """Pembuatnya tidak lagi di depan layar saat penyapu menemukan ini: dikabari sekali."""
    from services.notification_service import notify_pindah_sebagian
    try:
        await notify_pindah_sebagian(n, hidup)
    except Exception as exc:  # noqa: BLE001 — kabar tidak boleh menahan rollnya
        logger.warning("[pindah] kabar %s belum terkirim: %s", n.get("number"), exc)


async def _lahirkan(isi: Dict[str, Any], b: Dict[str, Any], actor: Dict[str, Any], lanjut: bool) -> Dict[str, Any]:
    """Satu pindahan (satu PT): tahan rollnya di gudang asal, susun baris, simpan. Aman diulang: yang sudah ditahannya dipakai lagi."""
    tid, so_id = b["id"], isi["pesanan"]
    so = await trs.validate_so_link(so_id, "") if so_id else None
    dest = await db.warehouses.find_one({"id": isi["tujuan"]}, {"_id": 0})
    baris: List[Dict[str, Any]] = []
    terpakai = {x for i in b["items"] for x in i.get("roll_ids") or []}      # barang yang sama bisa dua baris: roll baris lain tidak dihitung dua kali
    ditahan = sorted(await roll_service.transfer_held_rolls(tid, ["reserved"]), key=lambda r: str(r.get("updated_at") or "")) if lanjut else []
    # Roll-as-SSOT (KN_15 §9): reservasi roll di gudang sumber SAAT create (kunci stok).
    for item in b["items"]:
        prod = await db.products.find_one({"id": item["product_id"]}, {"_id": 0})
        if not prod:
            raise HTTPException(status_code=404, detail=f"Product {item['product_id']} tidak ditemukan")
        pilih = list(item.get("roll_ids") or [])
        if float(item["qty"]) <= 0 and not pilih:
            raise HTTPException(status_code=400, detail="Pilih roll yang akan dipindah.")
        # P03 IMP-26 — roll yang sudah berkomitmen ke SO ikut TANPA reservasi kedua (juga yang terkonfirmasi, `committed`).
        milik_so = await db.inventory_rolls.find(
            {"id": {"$in": pilih}, "reserved_ref.id": so_id, "status": {"$in": list(trs.SO_HELD)}},
            {"_id": 0, "id": 1, "owner_entity_id": 1}).to_list(len(pilih)) if so and pilih else []
        ikut_so = [r["id"] for r in milik_so]
        rest = [x for x in pilih if x not in ikut_so]
        punya: List[Dict[str, Any]] = []
        for r in ditahan:               # urut saat ditahannya, secukupnya untuk baris ini
            kurang = float(item["qty"]) - sum(float(x["length_remaining"]) for x in punya) > 0.01
            if r["product_id"] == item["product_id"] and (r["id"] in rest if pilih else r["id"] not in terpakai and kurang):
                punya.append(r)
        if milik_so:
            owner = milik_so[0]["owner_entity_id"]
            await trs.validate_so_link(so_id, owner)
        else:
            owner = punya[0]["owner_entity_id"] if punya else await roll_service.resolve_stock_owner(
                item["product_id"], isi["asal"], b["pt"], allowed_owners=list(isi["boleh"]))
        dipegang: List[Dict[str, Any]] = []
        if ikut_so:
            dipegang += await trs.attach_committed_rolls(tid, so_id, ikut_so, isi["asal"], item["product_id"])
        if rest or not pilih:
            dipegang += await roll_service.reserve_rolls_for_wh_transfer(
                item["product_id"], isi["asal"], owner, float(item["qty"]), tid, roll_ids=rest, punya=punya)
        terpakai |= {r["id"] for r in dipegang}
        # P02 DEV-G04 — gudang tujuan wajib lolos rules gudang (AND) untuk SETIAP roll yang dipindah
        from services import placement_rules as _pr
        for r in dipegang:
            langgar = await _pr.warehouse_violations(dest, r, prod, attrs=False)
            if langgar:
                raise HTTPException(status_code=400, detail=f"Roll {r.get('roll_no')}: {langgar[0]}")
        await _pr.tolak_bila_melanggar(dest, dipegang, saran="Pilih gudang lain.")   # ATURAN-GUDANG
        panjang = round(sum(float(r.get("length_remaining", 0) or 0) for r in dipegang), 2)
        baris.append({
            **item, "qty": panjang if pilih else float(item["qty"]), "unit": prod.get("base_unit") or prod.get("unit") or "meter",   # satuan dari master
            "owner_entity_id": owner, "sku": prod.get("sku", ""), "product_name": prod.get("name", ""),
            "lots": sorted({r.get("lot") for r in dipegang if r.get("lot")}),
            "rolls": [{"roll_id": r["id"], "roll_no": r.get("roll_no"), "lot": r.get("lot"), "length": float(r.get("length_remaining", 0) or 0),
                       **({"committed_so": so_id} if r["id"] in ikut_so else {})} for r in dipegang],
            "line_code": str(prod.get("line_code") or "").strip().lower(),   # FASE L — dipakai penyaring layar Transfer
            **(await _dual.stamp(item, rolls=len(dipegang)))})   # FASE U — jumlah roll dari yang benar-benar ditahan
    kini = now_iso()
    t = {"id": tid, "code": b["kode"], "transfer_kind": "intra_entity", "entity_id": b["pt"] or isi["pt_aktif"],
         "source_warehouse_id": isi["asal"], "dest_warehouse_id": isi["tujuan"], "status": "waiting_approval",
         "items": baris, "line_codes": line_scope.codes_from_items(baris), "notes": isi["catatan"], "requested_by": isi["diminta_oleh"],
         "requested_by_id": actor.get("id", ""),   # KF-T6 — pengaju andal (nama dari isian bisa apa saja)
         "approved_by": None, "approved_at": None, "rejected_by": None, "rejected_at": None, "rejected_reason": None,
         "created_at": kini, "updated_at": kini,
         **({"sales_order_id": so_id, "sales_order_number": so.get("number", ""), "sales_order_customer": so.get("customer_name", "")} if so else {})}
    await db[COLL].insert_one(dict(t))
    return t


# ── isi pindahan yang berubah selagi menunggu ───────────────────────────────────────────────────────────────────────
def _lepas(t: Dict[str, Any], dipegang: Iterable[str]) -> List[Dict[str, Any]]:
    ada = set(dipegang)
    return [x for i in t.get("items") or [] for x in i.get("rolls") or [] if x.get("roll_id") and x["roll_id"] not in ada]


async def pastikan_berisi(t: Dict[str, Any]) -> None:
    """Sebelum disetujui, disiapkan, atau dikirim: 409 bila SEMUA rollnya sudah lepas dari pindahan ini. Pesanannya batal, cadangannya dilepas,
    atau rollnya ditukar; tanpa ini pindahannya berakhir "Selesai" padahal tidak ada yang pindah."""
    if t.get("transfer_kind") == "inter_entity" or not any(i.get("rolls") for i in t.get("items") or []):
        return
    ada = [r["id"] for r in await roll_service.transfer_held_rolls(t["id"], [*trs.SO_HELD, "in_transit_transfer"])]
    if ada:
        return
    raise await _kosong(t)


async def _kosong(t: Dict[str, Any]) -> HTTPException:
    return HTTPException(status_code=409, detail={"code": "PINDAHAN_KOSONG", "message": (
        f"Semua roll di {t.get('code') or 'pindahan ini'} sudah lepas{await _sebab(t)}. Tidak ada yang bisa dipindah. Batalkan pindahannya.")})


async def _sebab(t: Dict[str, Any]) -> str:
    so = await db.sales_orders.find_one({"id": t.get("sales_order_id") or "__none__"}, {"_id": 0, "number": 1, "status": 1}) or {}
    if not so:
        return ""
    return f", karena pesanan {so.get('number')} dibatalkan" if so.get("status") == "cancelled" else f", karena rollnya tidak lagi dipakai pesanan {so.get('number')}"


async def isi_berangkat(t: Dict[str, Any]) -> Dict[str, Any]:
    """Sesudah dikirim: isi dokumennya = roll yang benar-benar berangkat. Yang lepas sebelum itu keluar dari dokumen dan tercatat sebabnya.
    → kolom yang diganti ({} bila semuanya berangkat); tidak satu pun berangkat → ditolak, tidak jadi "Dalam Perjalanan"."""
    from services.niat import belum_berubah
    jalan = {r["id"] for r in await roll_service.transfer_held_rolls(t["id"], ["in_transit_transfer"])}
    lepas = _lepas(t, jalan)
    if not lepas:
        return {}
    if not jalan:
        raise belum_berubah(await _kosong(t))
    keluar = {x["roll_id"] for x in lepas}
    items = []
    for i in t["items"]:
        rolls = [x for x in i.get("rolls") or [] if x.get("roll_id") not in keluar]
        if rolls:
            items.append({**i, "rolls": rolls, "roll_ids": [x for x in i.get("roll_ids") or [] if x not in keluar], "qty": round(sum(float(x.get("length") or 0) for x in rolls), 2),
                          **({"qty_rolls": len(rolls)} if i.get("qty_rolls") is not None else {})})
    await db.inventory_rolls.update_many({"id": {"$in": sorted(keluar)}, "transfer_ref.id": t["id"]}, {"$set": {"transfer_ref": None}})
    sebab = (await _sebab(t)).lstrip(", ") or "rollnya sudah lepas dari pindahan ini"
    return {"items": items, "roll_lepas": [*(t.get("roll_lepas") or []), *({**x, "sebab": sebab, "pada": now_iso()} for x in lepas)]}


# ── roll yang tertahan tanpa pindahan ───────────────────────────────────────────────────────────────────────────────
async def cari_tertahan(gudang: Optional[List[str]] = None, pt: Optional[List[str]] = None) -> List[Dict[str, Any]]:
    """Roll yang ditandai milik pindahan yang tidak ada, atau sudah selesai/batal. Hanya membaca. `gudang`/`pt` = batas pembacanya.

    `di_jalan` = tercatat masih di perjalanan: barangnya harus terlihat dulu di gudangnya, jadi layarnya tidak mencentangnya sendiri.
    Yang dokumennya belum ada tetapi baru saja ditulis dilewati: pindahannya mungkin sedang dibuat."""
    from services.niat import batas_basi
    baru = batas_basi()
    q: Dict[str, Any] = {"$or": [{f"{k}.id": {"$gt": ""}, f"{k}.type": "wh_transfer"} for k in ("reserved_ref", "transfer_ref")],   # lewat index parsialnya
                         **({"warehouse_id": {"$in": gudang}} if gudang is not None else {}), **({"owner_entity_id": {"$in": pt}} if pt is not None else {})}
    rolls = await db.inventory_rolls.find(q, {"_id": 0, "id": 1, "roll_no": 1, "product_id": 1, "warehouse_id": 1, "owner_entity_id": 1, "status": 1,
                                              "length_remaining": 1, "unit": 1, "reserved_ref": 1, "transfer_ref": 1, "updated_at": 1}).to_list(None)
    def rujukan(r: Dict[str, Any]) -> str:
        ref = r.get("reserved_ref") or {}
        return str((ref if ref.get("type") == "wh_transfer" else r.get("transfer_ref") or {}).get("id") or "")
    ids = sorted({rujukan(r) for r in rolls})
    dok = {t["id"]: t async for t in db[COLL].find({"id": {"$in": ids}}, {"_id": 0, "id": 1, "code": 1, "status": 1})}
    jalan = {b["id"] async for n in db.niat_transaksi.find({"jenis": JENIS_BUAT, "gl_status": {"$in": ["pending", "failed"]}}, {"_id": 0, "isi.bagian.id": 1})
             for b in n["isi"]["bagian"]}
    jalan |= {n["doc_id"] async for n in db.niat_transaksi.find({"jenis": "bawa_transit", "gl_status": {"$in": ["pending", "failed"]}}, {"_id": 0, "doc_id": 1})}      # ALUR-KIRIM — sedang dibawa ke Transit
    out = []
    for r in rolls:
        t = dok.get(rujukan(r))
        if rujukan(r) in jalan or (t["status"] not in trs.DONE | {"returned"} if t else str(r.get("updated_at") or "") > baru):
            continue
        ditahan = (r.get("reserved_ref") or {}).get("type") == "wh_transfer"
        out.append({**{k: r.get(k) for k in ("id", "roll_no", "product_id", "warehouse_id", "owner_entity_id", "status", "length_remaining", "unit", "updated_at")},
                    "pindahan_id": rujukan(r), "pindahan": (t or {}).get("code") or "", "pindahan_status": (t or {}).get("status") or "",
                    "menahan": ditahan,                                          # False = penandanya saja yang tertinggal, rollnya tetap bisa dipakai
                    "di_jalan": r["status"] == "in_transit_transfer",
                    "sebab": f"{t['code']} sudah selesai atau batal" if t else "pindahannya tidak pernah jadi"})
    return sorted(out, key=lambda x: (not x["menahan"], str(x["roll_no"])))


async def lepas_tertahan(roll_ids: List[str], alasan: str, actor: Dict[str, Any], *, gudang: Optional[List[str]] = None,
                         pt: Optional[List[str]] = None) -> Dict[str, Any]:
    """Orang yang berwenang melepas roll itu, dengan alasan. Yang masih milik pindahan hidup tidak disentuh; roll pesanan kembali ke pesanannya."""
    from input_rules import require_reason
    alasan = require_reason(alasan, label="Alasan melepas roll")
    boleh = {r["id"]: r for r in await cari_tertahan(gudang, pt)}
    minta = [x for x in dict.fromkeys(roll_ids)]
    if not minta:
        raise HTTPException(status_code=400, detail="Pilih roll yang akan dilepas.")
    if any(x not in boleh for x in minta):
        raise HTTPException(status_code=409, detail="Sebagian roll sudah tidak tertahan, atau pindahannya masih berjalan. Muat ulang daftarnya.")
    from services import niat as _niat
    baris = [{k: boleh[x][k] for k in ("id", "roll_no", "product_id", "warehouse_id", "owner_entity_id", "pindahan_id", "menahan", "di_jalan")} for x in minta]
    n = await _niat.mulai(JENIS_LEPAS, minta[0], entity_id=baris[0]["owner_entity_id"], number=str(baris[0]["roll_no"]), isi={"roll": baris, "alasan": alasan}, actor=actor)
    try:
        return await lanjutkan_lepas(n, actor)
    except Exception as exc:
        await _niat.belum_jadi(n, exc)
        raise


async def lanjutkan_lepas(n: Dict[str, Any], _aktor: Dict[str, Any]) -> Dict[str, Any]:
    """Juga `niat.PELANJUT_NIAT`. Roll yang sudah lepas dilewati; saldonya selalu dihitung ulang (server bisa mati di antara keduanya)."""
    from dependencies import audit
    from services import niat as _niat
    from services.alokasi_pesanan import barang_berubah   # G5-B — yang baru bebas ditawarkan ke pesanan yang menunggu
    actor, alasan, baris = n.get("actor") or _aktor, n["isi"]["alasan"], n["isi"]["roll"]
    for x in baris:
        r = await db.inventory_rolls.find_one({"id": x["id"]}, {"_id": 0}) or {}
        if x["di_jalan"]:               # pernah keluar dari gudang asal: baliknya bermutasi, sama dengan jalur kembali lainnya
            t = await db[COLL].find_one({"id": x["pindahan_id"]}, {"_id": 0}) or {"id": x["pindahan_id"], "code": x["pindahan_id"]}
            await trs.kembalikan_roll(r, t, alasan, actor, aksi="transfer_release_yatim", sebab="dilepas dari pindahan yang tidak ada")
            continue
        ref, tanda = r.get("reserved_ref") or {}, r.get("transfer_ref") or {}
        if x["pindahan_id"] not in (ref.get("id"), tanda.get("id")):
            continue
        if x["menahan"]:
            await _rs.transition(x["id"], "available", from_=r["status"], reason=f"dilepas dari pindahan yang tidak ada: {alasan}",
                                 actor=actor.get("name", ""), action="transfer_release_yatim", ref=ref, extra_filter={"reserved_ref": ref},
                                 extra_set={"reserved_ref": None, "transfer_ref": None}, rebuild=False)
        else:
            await db.inventory_rolls.update_one({"id": x["id"], "transfer_ref": tanda}, {"$set": {"transfer_ref": None}})
    segmen = {(x["product_id"], x["warehouse_id"], x["owner_entity_id"]) for x in baris}
    for p, w, o in sorted(segmen):
        await roll_service.rebuild_balance(p, w, o)
    for o in sorted({g[2] for g in segmen}):
        await barang_berubah(o, {g[0] for g in segmen if g[2] == o})
    nomor = [x["roll_no"] for x in baris]
    await audit(actor.get("name", ""), "roll_tertahan_dilepas", "inventory_roll", ",".join(x["id"] for x in baris)[:200], {"roll": nomor}, reason=alasan)
    await _niat.tutup(n)
    return {"dilepas": nomor}
