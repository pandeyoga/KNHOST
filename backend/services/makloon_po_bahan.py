"""PO bahan order makloon "Beli + Proses" (T-26 lanjutan, 28 Des 2026).

Dulu PO-nya dibuat sebelum ordernya tersimpan, dan kegagalannya hanya masuk catatan server: ordernya tetap lahir tanpa PO, tidak ada yang
tahu bahannya belum dipesan, dan server yang mati di antaranya meninggalkan PO tanpa order. Sekarang:

1. Isian PO-nya diperiksa sebelum apa pun ditulis, dengan pemeriksa PO itu sendiri (`_create_po_core(periksa_saja=True)`), dan ditolak
   dengan alasannya. Harga 0 dicarikan dari kontrak atau harga terakhir pemasoknya; tidak ada = ditolak, tidak pernah jatuh ke harga jual.
2. Ordernya tersimpan dulu, sekaligus memegang kunci `mko_po_bahan` beserta isiannya. Server mati sesudahnya → diteruskan penyapu niat.
3. PO tetap gagal (keadaan berubah, anggaran) → ordernya bertanda "PO bahan belum dibuat" beserta sebabnya (`keadaan`), di daftar, rincian,
   dan meja, dan bisa dibuat lagi (`buat_lagi`). Kunci yang sama membuat dua klik tidak pernah melahirkan dua PO; PO yang sempat tertulis
   sebelum prosesnya mati ditemukan lagi lewat catatannya."""
from __future__ import annotations

import logging
from typing import Any, Dict, Optional

from fastapi import HTTPException

from core_utils import now_iso, rupiah
from db import db
from services import atomic_claim as saga
from services import pintu_status

logger = logging.getLogger(__name__)
COLL, AKSI = "makloon_orders", "mko_po_bahan"
BELI = "buy_process"
CATATAN = "Bahan untuk Order Makloon "
#: Isian Wizard yang dibutuhkan PO-nya, disimpan di order supaya bisa dibuat lagi tanpa mengetik ulang.
ISIAN = ("supplier_id", "supplier_name", "material_product_id", "material_unit", "material_price", "expected_delivery_date")
#: Harga beli yang boleh dipakai bila harganya tidak diketik (pemilik 28 Des: boleh harga terakhir). Harga jual dan HPP tidak termasuk.
SUMBER_HARGA = {"contract": "kontrak", "supplier_item": "harga terakhir", "price_list": "daftar harga"}


def _pesan(exc: BaseException) -> str:
    d = getattr(exc, "detail", None) or getattr(exc, "message", None) or str(exc)
    return str(d.get("message") or d) if isinstance(d, dict) else str(d)


async def _mutu(product_id: str) -> Dict[str, str]:
    """Grade yang diharapkan di PO turunan sistem: dari data barang (D-19); belum ada di sana → A (T-30: grade baru diketahui sesudah
    barangnya diperiksa). Dulu bahan tanpa grade membuat PO-nya gagal diam-diam."""
    from services.grade_service import resolve_expected_grade
    m = resolve_expected_grade("", await db.products.find_one({"id": product_id}, {"_id": 0, "grade": 1}), allow_derive=True)
    return m if m["grade"] else {"grade": "A", "source": "default"}


async def _isi_po(isian: Dict[str, Any], *, qty: float, entity_id: str, gudang: str, catatan: str, pembuat: str) -> Any:
    from schemas import POItemCreate, PurchaseOrderCreate
    return PurchaseOrderCreate(
        supplier_id=isian.get("supplier_id") or "", supplier_name=isian.get("supplier_name") or "", warehouse_id=gudang,
        items=[POItemCreate(product_id=isian["material_product_id"], quantity=qty, unit=isian["material_unit"],
                            price=float(isian.get("material_price") or 0), expected_grade=(await _mutu(isian["material_product_id"]))["grade"])],
        expected_delivery_date=isian.get("expected_delivery_date") or "", notes=catatan, entity_id=entity_id, created_by=pembuat)


async def _harga(isian: Dict[str, Any], qty: float, entity_id: str) -> Dict[str, Any]:
    """{"harga", "sumber"} per satuan bahan: yang diketik, atau harga beli yang sudah diketahui dari pemasoknya."""
    ketik = float(isian.get("material_price") or 0)
    if ketik > 0:
        return {"harga": ketik, "sumber": ""}
    from services import uom_rules_service as uomr
    from services.pr_sourcing_service import price_in_unit, resolve_line_sourcing
    prod = await db.products.find_one({"id": isian["material_product_id"]}, {"_id": 0}) or {}
    src = await resolve_line_sourcing(supplier_id=isian.get("supplier_id") or "", product_id=isian["material_product_id"], qty=qty,
                                      entity_id=entity_id, unit=isian["material_unit"])
    harga = 0.0
    if src.get("source") in SUMBER_HARGA:
        try:
            harga = await price_in_unit(prod, float(src.get("price") or 0), src.get("unit") or "", isian["material_unit"])
        except uomr.UomRuleError:
            harga = 0.0
    if harga <= 0:
        nama = isian.get("supplier_name") or ((await db.suppliers.find_one({"id": isian.get("supplier_id")}, {"_id": 0, "name": 1})) or {}).get("name") or "pemasok ini"
        raise HTTPException(status_code=400, detail=(
            f"Harga beli {prod.get('name') or 'bahan'} belum diisi, dan {nama} belum punya kontrak atau harga terakhir untuk bahan ini. "
            f"Isi harga belinya per {isian['material_unit']}, atau catat harga terakhirnya di Barang Pemasok."))
    return {"harga": round(harga, 2), "sumber": SUMBER_HARGA[src["source"]] + (f" {src['contract_number']}" if src["source"] == "contract" else "")}


async def periksa(isian: Dict[str, Any], *, qty: float, entity_id: str, gudang: str, satuan: str, pembuat: str = "") -> Dict[str, Any]:
    """Isian PO bahan yang pasti (harganya terisi), atau galat berkalimat jelas. Tidak menulis apa pun."""
    isian = {**{k: isian.get(k) for k in ISIAN}, "material_unit": isian.get("material_unit") or satuan}
    if not (isian.get("supplier_id") or str(isian.get("supplier_name") or "").strip()):
        raise HTTPException(status_code=400, detail="Pemasok bahan belum dipilih, padahal bahannya dibeli untuk order ini.")
    h = await _harga(isian, qty, entity_id)
    isian.update(material_price=h["harga"], sumber_harga=h["sumber"])
    from routers.purchase_orders import _create_po_core
    try:
        po = await _create_po_core(await _isi_po(isian, qty=qty, entity_id=entity_id, gudang=gudang, catatan=CATATAN, pembuat=pembuat),
                                   {"name": pembuat}, active_entity_id=entity_id, periksa_saja=True)
    except (HTTPException, ValueError) as exc:
        raise HTTPException(status_code=getattr(exc, "status_code", 400), detail=f"PO bahannya tidak bisa dibuat: {_pesan(exc)}") from exc
    return {**isian, "supplier_name": po["supplier_name"]}


async def _sudah_ada(mko_id: str) -> Optional[Dict[str, str]]:
    """PO bahan order ini yang sudah tertulis, termasuk yang prosesnya mati sebelum tautannya sempat dipasang."""
    from services.makloon_order_service import CANCELLED
    po = await db.purchase_orders.find_one({"status": {"$ne": CANCELLED}, "$or": [{"makloon_order_id": mko_id}, {"notes": CATATAN + mko_id}]},
                                           {"_id": 0, "id": 1, "po_number": 1, "makloon_order_id": 1, "items.product_id": 1})
    if po and not po.get("makloon_order_id"):
        await db.purchase_orders.update_one({"id": po["id"]}, {"$set": {
            "makloon_order_id": mko_id, "items.0.expected_grade_source": (await _mutu(po["items"][0]["product_id"]))["source"]}})
    return {"id": po["id"], "po_number": po.get("po_number") or ""} if po else None


async def buat(order: Dict[str, Any], isian: Dict[str, Any], pembuat: str) -> Dict[str, str]:
    """{"id", "po_number"}, atau {"sebab"} bila tidak bisa dibuat. Aman diulang. Pemanggil memegang kunci ordernya."""
    if po := await _sudah_ada(order["id"]):
        return po
    from routers.purchase_orders import _create_po_core
    try:
        await _create_po_core(await _isi_po({**isian, "material_unit": isian.get("material_unit") or order.get("material_unit") or ""}, qty=order["material_qty"],
                                            entity_id=order["entity_id"], gudang=order.get("from_warehouse_id") or "", catatan=CATATAN + order["id"], pembuat=pembuat),
                              {"name": pembuat}, active_entity_id=order["entity_id"])
    except Exception as exc:  # noqa: BLE001 — ordernya sudah tersimpan: sebabnya ditulis di sana, bukan hanya di catatan server
        logger.warning("PO bahan %s gagal dibuat: %s", order.get("mko_number") or order["id"], exc)
        if not (po := await _sudah_ada(order["id"])):
            biasa = isinstance(exc, (HTTPException, ValueError))
            return {"sebab": _pesan(exc) if biasa else "Ada gangguan di server saat membuat PO-nya. Coba lagi."}
        return po
    return await _sudah_ada(order["id"]) or {"sebab": "Ada gangguan di server saat membuat PO-nya. Coba lagi."}


def isian_order(order: Dict[str, Any], po: Dict[str, str], isian: Dict[str, Any]) -> Dict[str, Any]:
    """Yang ditulis ke order sesudah PO-nya dibuat atau gagal."""
    if po.get("id"):
        return {"po_id": po["id"], "po_number": po["po_number"], "po_bahan": {"isian": isian, "at": now_iso()}}
    return {"po_bahan": {"isian": isian, "gagal": po.get("sebab") or "", "at": now_iso()}}


def riwayat(po: Dict[str, str], pelaku: str, isian: Dict[str, Any]) -> Dict[str, Any]:
    from services.makloon_persetujuan import baris_riwayat
    sumber = f" dengan {isian['sumber_harga']} pemasoknya" if isian.get("sumber_harga") else ""
    return baris_riwayat("material_po_created", f"PO bahan {po['po_number']} dibuat{sumber}", pelaku) if po.get("id") else \
        baris_riwayat("material_po_failed", f"PO bahan belum dibuat. {po.get('sebab') or ''}".strip(), pelaku)


async def jalankan(lk: Dict[str, Any]) -> Dict[str, Any]:
    """Buat PO-nya di bawah kunci order, lalu catat hasilnya. Proses mati di tengah → `lanjutkan`."""
    from services.makloon_order_service import taut_dokumen_order
    n = lk[saga.LOCK]["niat"]
    po = await buat(lk, n["isian"], n["pelaku"])
    if po.get("id"):
        await taut_dokumen_order({**lk, "po_id": po["id"]})
    res = await pintu_status.tulis(COLL, {"id": lk["id"], f"{saga.LOCK}.token": lk[saga.LOCK]["token"]}, {
        "$set": {**isian_order(lk, po, n["isian"]), **({"material_est_price": n["harga_nilai"]} if po.get("id") and n.get("harga_nilai") else {}), "updated_at": now_iso()},
        "$unset": {saga.LOCK: ""}, "$push": {"timeline": riwayat(po, n["pelaku"], n["isian"])}})
    if not res.matched_count:
        await saga.tolak_kalah(COLL, lk["id"])
    return await db[COLL].find_one({"id": lk["id"]}, {"_id": 0})


async def lanjutkan(doc: Dict[str, Any], _aktor: Dict[str, Any]) -> Dict[str, Any]:
    """G7-T — ordernya sudah tersimpan, prosesnya mati sebelum PO-nya tercatat."""
    from services import niat
    return await jalankan(await niat.ambil_kunci(COLL, doc, AKSI))


def keadaan(order: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """Tanda "PO bahan belum dibuat": {"sebab", "sedang", "isian"}, atau None. Dihitung, bukan disimpan, supaya order lama yang gagal
    diam-diam ikut terlihat. Bahan yang sudah dikirim dan order yang menunggu persetujuan tidak bertanda."""
    from services.makloon_order_service import CANCELLED, COMPLETED
    from services.makloon_persetujuan import MENUNGGU
    langkah = order.get("steps") or []
    if order.get("mode") != BELI or order.get("po_id") or order.get("status") in (CANCELLED, COMPLETED) or order.get("approval_status") == MENUNGGU \
            or (langkah and langkah[0].get("status") != "pending"):
        return None
    kunci, isi = order.get(saga.LOCK) or {}, order.get("po_bahan") or {}
    sedang = kunci.get("action") == AKSI and not saga.terhenti(kunci)
    isian = isi.get("isian") or (kunci.get("niat") or {}).get("isian") or (order.get("approval_request") or {}).get("material_po") or {}
    sebab = "Sedang dibuat. Muat ulang sebentar lagi." if sedang else isi.get("gagal") or (
        "Prosesnya terhenti sebelum PO-nya jadi." if isi or kunci.get("action") == AKSI else
        "Sebabnya tidak tercatat. Periksa dulu di Pesanan Pembelian, mungkin PO-nya sudah dibuat sendiri.")
    return {"sebab": sebab, "sedang": sedang, "isian": {k: isian.get(k) or ("" if k != "material_price" else 0) for k in ISIAN}}


async def _tercakup(order: Dict[str, Any], harga: float) -> float:
    """Harga bahan untuk nilai order bila PO-nya memakai `harga`; 409 bila nilainya melewati yang sudah disetujui."""
    from services import makloon_persetujuan as mpj
    from services import pr_nilai_makloon as pnm
    lama = float(order.get("material_est_price") or 0)
    try:
        baru = max(lama, await pnm.harga_bahan_order({**order, "material_price": harga}))
    except ValueError:
        baru = max(lama, harga)
    if lama <= 0 or baru <= lama + 0.01:
        return baru
    jumlah = await mpj.nilai({**order, "material_est_price": baru})
    if not await mpj._tercakup(order, jumlah):   # noqa: SLF001
        raise HTTPException(status_code=409, detail=(
            f"Dengan harga itu nilai order menjadi {rupiah(jumlah)}, melewati {rupiah(float(order.get('approval_amount') or 0))} yang sudah disetujui. "
            "Pakai harga yang tidak lebih tinggi, atau batalkan order ini dan buat lagi supaya nilainya disetujui."))
    return baru


async def buat_lagi(mko_id: str, isian: Dict[str, Any], actor: Dict[str, Any]) -> Dict[str, Any]:
    """Tombol "Buat PO bahan". `isian` = yang dibetulkan orangnya (pemasok, harga, tanggal); yang tidak dikirim memakai isian semula. Yang PO-nya sudah
    ada dikembalikan apa adanya: klik kedua tidak membuat apa pun."""
    from services.makloon_persetujuan import TIDAK_MENUNGGU
    order = await db[COLL].find_one({"id": mko_id}, {"_id": 0})
    if not order:
        raise HTTPException(status_code=404, detail="Order makloon tidak ditemukan")
    kunci = order.get(saga.LOCK) or {}
    if kunci.get("action") == AKSI and saga.terhenti(kunci):
        order = await lanjutkan(order, actor)
    if order.get("po_id"):
        return order
    tanda = keadaan(order)
    if not tanda:
        raise HTTPException(status_code=409, detail=f"{order.get('mko_number')} tidak memerlukan PO bahan: ordernya sudah berjalan, dibatalkan, atau menunggu persetujuan.")
    if tanda["sedang"]:
        raise HTTPException(status_code=409, detail="PO bahannya sedang dibuat. Muat ulang sebentar lagi.")
    baru = {**tanda["isian"], **{k: v for k, v in (isian or {}).items() if k in ISIAN and v is not None}, "material_product_id": order["material_product_id"]}
    if isian.get("supplier_id") and not isian.get("supplier_name"):
        baru["supplier_name"] = ""   # nama pemasok lama tidak menempel di pemasok baru
    pelaku = actor.get("name", "")
    baru = await periksa(baru, qty=order["material_qty"], entity_id=order["entity_id"], gudang=order.get("from_warehouse_id") or "",
                         satuan=order.get("material_unit") or "", pembuat=pelaku)
    harga_nilai = await _tercakup(order, baru["material_price"])
    lk = await saga.claim(COLL, mko_id, AKSI, actor=pelaku, niat={"isian": baru, "pelaku": pelaku, "harga_nilai": harga_nilai},
                          precondition={"po_id": {"$in": ["", None]}, "status": order.get("status"), **TIDAK_MENUNGGU})
    return await jalankan(lk)
