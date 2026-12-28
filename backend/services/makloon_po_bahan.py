"""PO bahan order makloon "Beli + Proses" (T-26 lanjutan, 28 Des 2026).

Dulu PO-nya dibuat sebelum ordernya tersimpan, dan kegagalannya hanya masuk catatan server: ordernya tetap lahir tanpa PO, tidak ada yang
tahu bahannya belum dipesan, dan server yang mati di antaranya meninggalkan PO tanpa order. Sekarang:

1. Isian PO-nya diperiksa sebelum apa pun ditulis, dengan pemeriksa PO itu sendiri (`_create_po_core(periksa_saja=True)`), dan ditolak
   dengan alasannya. Harga 0 dicarikan oleh `harga_beli.cari` (kontrak, harga terakhir di PO yang sah, daftar harga); tidak ada = ditolak,
   tidak pernah jatuh ke harga jual.
2. Ordernya tersimpan dulu, sekaligus memegang kunci `mko_po_bahan` beserta isiannya. Server mati sesudahnya → diteruskan penyapu niat.
3. Order yang bahannya tidak (lagi) dipesan bertanda "PO bahan belum dibuat" beserta sebabnya (`tandai`), di daftar, rincian, dan meja:
   PO-nya gagal dibuat, ditolak, atau dibatalkan. Bisa dibuat lagi (`buat_lagi`), atau menautkan PO yang sudah dibuat sendiri. Kunci yang sama
   membuat dua klik tidak pernah melahirkan dua PO; PO yang sempat tertulis sebelum prosesnya mati ditemukan lagi lewat catatannya.
4. Isiannya hanya untuk yang boleh melihat PO (`beli_tertutup`), jadi riwayat, peringatan, dan jejak audit order tidak pernah memuatnya."""
from __future__ import annotations

import logging
from typing import Any, Dict, List, Optional

from fastapi import HTTPException

from core_utils import now_iso, rupiah
from db import db
from services import atomic_claim as saga
from services import beli_tertutup, harga_beli, pintu_status

logger = logging.getLogger(__name__)
COLL, AKSI = "makloon_orders", "mko_po_bahan"
BELI = "buy_process"
CATATAN = "Bahan untuk Order Makloon "
#: Isian Wizard yang dibutuhkan PO-nya, disimpan di order supaya bisa dibuat lagi tanpa mengetik ulang.
ISIAN = ("supplier_id", "supplier_name", "material_product_id", "material_unit", "material_price", "expected_delivery_date")
#: Ikut dari sumber harganya (PO terakhir atau Kontrak Pembelian), hilang begitu harganya diketik.
IKUT_HARGA = ("diskon", "termasuk_ppn", "sumber_harga")
#: PO yang tidak memesan apa pun lagi.
PO_MATI = {"rejected": "ditolak", "cancelled": "dibatalkan"}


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
        price_includes_ppn=isian.get("termasuk_ppn"),
        items=[POItemCreate(product_id=isian["material_product_id"], quantity=qty, unit=isian["material_unit"], discount_percent=float(isian.get("diskon") or 0),
                            price=float(isian.get("material_price") or 0), expected_grade=(await _mutu(isian["material_product_id"]))["grade"])],
        expected_delivery_date=isian.get("expected_delivery_date") or "", notes=catatan, separate_reason=catatan,   # PP-07 — bahan order ini sendiri, bukan pengganti permintaan stok
        entity_id=entity_id, created_by=pembuat)


async def _harga(isian: Dict[str, Any], qty: float, entity_id: str) -> Dict[str, Any]:
    """Isian harga per satuan bahan: yang diketik, atau harga beli yang sudah diketahui dari pemasoknya beserta diskon dan sumbernya."""
    if float(isian.get("material_price") or 0) > 0:
        return {}
    prod = await db.products.find_one({"id": isian["material_product_id"]}, {"_id": 0}) or {}
    src = await harga_beli.cari(supplier_id=isian.get("supplier_id") or "", product_id=isian["material_product_id"], qty=qty, unit=isian["material_unit"],
                                entity_id=entity_id, prod=prod)
    if src["price"] <= 0:
        nama = isian.get("supplier_name") or ((await db.suppliers.find_one({"id": isian.get("supplier_id")}, {"_id": 0, "name": 1})) or {}).get("name") or "pemasok ini"
        # Harga yang ada tetapi tidak bisa dipakai disebut sebabnya, bukan "belum ada".
        sebab = [] if src["masalah"] else [x for x in src["explain"] if "belum bisa dipakai" in x or "bukan harga per satuan" in x]
        raise HTTPException(status_code=400, detail=" ".join([harga_beli.pesan_belum_ada(src, prod, nama), *sebab]))
    return {"material_price": round(src["price"], 2), "diskon": src["discount_percent"], "termasuk_ppn": src["price_includes_ppn"],
            "sumber_harga": harga_beli.SUMBER[src["source"]]}


async def periksa(isian: Dict[str, Any], *, qty: float, entity_id: str, gudang: str, satuan: str, pembuat: str = "") -> Dict[str, Any]:
    """Isian PO bahan yang pasti (harganya terisi), atau galat berkalimat jelas. Tidak menulis apa pun."""
    isian = {**{k: isian.get(k) for k in (*ISIAN, *IKUT_HARGA)}, "material_unit": isian.get("material_unit") or satuan}
    if not (isian.get("supplier_id") or str(isian.get("supplier_name") or "").strip()):
        raise HTTPException(status_code=400, detail="Pemasok bahan belum dipilih, padahal bahannya dibeli untuk order ini.")
    isian.update(await _harga(isian, qty, entity_id))
    from routers.purchase_orders import _create_po_core
    try:
        po = await _create_po_core(await _isi_po(isian, qty=qty, entity_id=entity_id, gudang=gudang, catatan=CATATAN, pembuat=pembuat),
                                   {"name": pembuat}, active_entity_id=entity_id, periksa_saja=True)
    except (HTTPException, ValueError) as exc:
        raise HTTPException(status_code=getattr(exc, "status_code", 400), detail=f"PO bahannya tidak bisa dibuat: {_pesan(exc)}") from exc
    return {**isian, "supplier_name": po["supplier_name"]}


async def _sudah_ada(mko_id: str) -> Optional[Dict[str, str]]:
    """PO bahan order ini yang masih berlaku, termasuk yang prosesnya mati sebelum tautannya sempat dipasang."""
    po = await db.purchase_orders.find_one({"status": {"$nin": list(PO_MATI)}, "$or": [{"makloon_order_id": mko_id}, {"notes": CATATAN + mko_id}]},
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


def riwayat(po: Dict[str, str], pelaku: str, isian: Dict[str, Any], lama: Optional[Dict[str, str]] = None) -> Dict[str, Any]:
    """Satu baris riwayat order. Sebab kegagalan tidak ditulis di sini: ia ada di tandanya, bagi yang boleh melihat PO."""
    from services.makloon_persetujuan import baris_riwayat
    if not po.get("id"):
        return baris_riwayat("material_po_failed", "PO bahan belum dibuat", pelaku)
    ganti = f", menggantikan {lama['number']} yang {PO_MATI.get(lama['status'], 'tidak ada lagi')}" if lama else ""
    if po.get("ditautkan"):
        return baris_riwayat("material_po_linked", f"PO bahan {po['po_number']} ditautkan ke order ini{ganti}", pelaku)
    sumber = f" dengan {isian['sumber_harga']} pemasoknya" if isian.get("sumber_harga") else ""
    return baris_riwayat("material_po_created", f"PO bahan {po['po_number']} dibuat{sumber}{ganti}", pelaku)


async def _tautkan(lk: Dict[str, Any], po_id: str) -> Dict[str, Any]:
    """Pasang tautan PO yang dibuat sendiri. Yang keburu ditautkan ke order lain, batal, atau ditolak → {"sebab"}."""
    kini = await db.purchase_orders.find_one_and_update(
        {"id": po_id, "status": {"$nin": [*PO_MATI, "draft"]}, "makloon_order_id": {"$in": ["", None, lk["id"]]}},
        {"$set": {"makloon_order_id": lk["id"], "updated_at": now_iso()}}, projection={"_id": 0, "id": 1, "po_number": 1})
    return {"id": kini["id"], "po_number": kini.get("po_number") or "", "ditautkan": True} if kini else {"sebab": "PO yang dipilih sudah berubah. Pilih lagi."}


async def jalankan(lk: Dict[str, Any]) -> Dict[str, Any]:
    """Buat (atau tautkan) PO-nya di bawah kunci order, lalu catat hasilnya. Proses mati di tengah → `lanjutkan`."""
    from services.makloon_order_service import taut_dokumen_order
    n = lk[saga.LOCK]["niat"]
    po = await _tautkan(lk, n["taut"]) if n.get("taut") else await buat(lk, n["isian"], n["pelaku"])
    lama = n.get("lama") if po.get("id") and (n.get("lama") or {}).get("id") != po.get("id") else None
    if po.get("id"):
        await taut_dokumen_order({**lk, "po_id": po["id"]})
    import penjaga_isian
    with penjaga_isian.boleh("sebab kegagalan yang lama hilang begitu PO bahannya jadi"):
        res = await pintu_status.tulis(COLL, {"id": lk["id"], f"{saga.LOCK}.token": lk[saga.LOCK]["token"]}, {
            "$set": {**isian_order(lk, po, n["isian"]), **({"material_est_price": n["harga_nilai"]} if po.get("id") and n.get("harga_nilai") else {}), "updated_at": now_iso()},
            "$unset": {saga.LOCK: ""}, "$push": {"timeline": riwayat(po, n["pelaku"], n["isian"], lama), **({"po_bahan_lama": lama} if lama else {})}})
    if not res.matched_count:
        await saga.tolak_kalah(COLL, lk["id"])
    return await db[COLL].find_one({"id": lk["id"]}, {"_id": 0})


async def lanjutkan(doc: Dict[str, Any], _aktor: Dict[str, Any]) -> Dict[str, Any]:
    """G7-T — ordernya sudah tersimpan, prosesnya mati sebelum PO-nya tercatat."""
    from services import niat
    return await jalankan(await niat.ambil_kunci(COLL, doc, AKSI))


def _mati(po: Optional[Dict[str, Any]]) -> bool:
    """PO-nya tidak memesan apa pun lagi. {} = tidak ditemukan. Yang barangnya telanjur diterima tidak dianggap mati."""
    return po == {} or bool(po) and po.get("status") in PO_MATI and not any(float(i.get("received_qty") or 0) > 0 for i in po.get("items") or [])


def _isian_dari_po(order: Dict[str, Any], po: Dict[str, Any]) -> Dict[str, Any]:
    baris = next((i for i in po.get("items") or [] if i.get("product_id") == order.get("material_product_id")), None)
    return {"supplier_id": po.get("supplier_id"), "supplier_name": po.get("supplier_name"), "material_product_id": order.get("material_product_id"), "material_unit": baris.get("unit"),
            "material_price": baris.get("price"), "expected_delivery_date": po.get("expected_delivery_date"), "diskon": baris.get("discount_percent")} if baris else {}


def keadaan(order: Dict[str, Any], po: Optional[Dict[str, Any]] = None) -> Optional[Dict[str, Any]]:
    """Tanda "PO bahan belum dibuat": {"sebab", "umum", "sedang", "isian"}, atau None. Dihitung, bukan disimpan, supaya order lama yang gagal
    diam-diam ikut terlihat. `po` = PO yang ditunjuk ordernya ({} = tidak ada lagi; None = belum dibaca, dianggap berlaku). `umum` = kalimat
    tanpa isi pembelian, untuk yang tidak boleh melihat PO. Bahan yang sudah dikirim dan order yang menunggu persetujuan tidak bertanda."""
    from services.makloon_order_service import CANCELLED, COMPLETED
    from services.makloon_persetujuan import MENUNGGU
    langkah, mati = order.get("steps") or [], bool(order.get("po_id")) and _mati(po)
    if order.get("mode") != BELI or (order.get("po_id") and not mati) or order.get("status") in (CANCELLED, COMPLETED) or order.get("approval_status") == MENUNGGU \
            or (langkah and langkah[0].get("status") != "pending"):
        return None
    kunci, isi = order.get(saga.LOCK) or {}, order.get("po_bahan") or {}
    sedang = kunci.get("action") == AKSI and not saga.terhenti(kunci)
    isian = isi.get("isian") or (kunci.get("niat") or {}).get("isian") or (order.get("approval_request") or {}).get("material_po") or (_isian_dari_po(order, po) if mati else {})
    umum = "Sedang dibuat. Muat ulang sebentar lagi." if sedang else (
        f"PO bahan {order.get('po_number') or ''} {PO_MATI.get((po or {}).get('status'), 'tidak ditemukan lagi')}." if mati else "")
    sebab = umum if sedang else " ".join(filter(None, [umum, isi.get("gagal")])) or (
        "Prosesnya terhenti sebelum PO-nya jadi." if isi or kunci.get("action") == AKSI else
        "Sebabnya tidak tercatat. Periksa dulu di Pesanan Pembelian, mungkin PO-nya sudah dibuat sendiri.")
    return {"sebab": sebab, "umum": umum or beli_tertutup.SEBAB_UMUM, "sedang": sedang, "isian": {k: isian.get(k) or ("" if k != "material_price" else 0) for k in ISIAN}}


async def tandai(orders: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Pasang `po_bahan_belum` di tiap order (daftar, rincian, meja), sesudah membaca keadaan PO yang ditunjuknya."""
    ids = [o["po_id"] for o in orders if o.get("po_id") and o.get("mode") == BELI and o.get("status") == "draft"]
    po = {p["id"]: p async for p in db.purchase_orders.find({"id": {"$in": ids}}, {"_id": 0, "id": 1, "status": 1, "supplier_id": 1, "supplier_name": 1, "expected_delivery_date": 1,
                                                                                   "items": 1})} if ids else {}
    for o in orders:
        o["po_bahan_belum"] = keadaan(o, po.get(o["po_id"], {}) if o.get("po_id") in ids else None)
    return orders


async def _tercakup(order: Dict[str, Any], harga: float) -> float:
    """Harga bahan untuk nilai order bila PO-nya memakai `harga`; 409 bila nilainya melewati yang sudah disetujui. Order yang lahir sebelum
    harganya dicatat dinilai saat itu juga."""
    from services import makloon_persetujuan as mpj
    from services import pr_nilai_makloon as pnm
    lama = float(order.get("material_est_price") or 0)
    try:
        baru = max(lama, await pnm.harga_bahan_order({**order, "material_price": harga}))
    except ValueError:
        baru = max(lama, harga)
    if lama > 0 and baru <= lama + 0.01:
        return baru
    jumlah = await mpj.nilai({**order, "material_est_price": baru})
    if not await mpj._tercakup(order, jumlah):   # noqa: SLF001
        disetujui = float(order.get("approval_amount") or 0)
        raise HTTPException(status_code=409, detail=(
            f"Dengan harga itu nilai order menjadi {rupiah(jumlah)}, " + (
                f"melewati {rupiah(disetujui)} yang sudah disetujui. Pakai harga yang tidak lebih tinggi, atau batalkan" if disetujui > 0 else
                "yang wajib disetujui, padahal order ini belum pernah disetujui. Batalkan") + " order ini dan buat lagi supaya nilainya disetujui."))
    return baru


# ─── PO yang sudah dibuat sendiri ────────────────────────────────────────────────────────────────────────────────────
async def _butuh_dasar(order: Dict[str, Any], prod: Dict[str, Any]) -> float:
    """Jumlah bahan order dalam satuan dasar barangnya."""
    from services import uom_rules_service as uomr
    dasar, satuan = prod.get("base_unit") or "", order.get("material_unit") or prod.get("base_unit") or ""
    jumlah = float(order.get("material_qty") or 0)
    if not dasar or satuan.strip().lower() == dasar.strip().lower():
        return jumlah
    try:
        return float((await uomr.convert_with_trail(prod, jumlah, satuan, dasar))["base_qty"])
    except uomr.UomRuleError:
        return float("inf")   # tidak bisa dibandingkan: tidak ada yang ditawarkan


async def calon_po(order: Dict[str, Any], po_id: str = "") -> List[Dict[str, Any]]:
    """PO yang memang bisa menjadi PO bahan order ini: PT dan barangnya sama, jumlahnya cukup, masih berlaku, dibuat sendiri (bukan dari
    permintaan pembelian), dan belum ditautkan ke order makloon mana pun."""
    prod = await db.products.find_one({"id": order.get("material_product_id")}, {"_id": 0}) or {}
    butuh, kosong = await _butuh_dasar(order, prod), {"$in": ["", None]}
    rows = await db.purchase_orders.find({
        **({"id": po_id} if po_id else {}), "entity_id": order.get("entity_id"), "items.product_id": order.get("material_product_id"), "status": {"$nin": [*PO_MATI, "draft"]},
        "po_type": {"$ne": "blanket"}, "makloon_order_id": kosong, "pr_id": kosong, "source_pr_number": kosong}, {"_id": 0}).sort("created_at", -1).to_list(200)
    dipakai = {o["po_id"] async for o in db[COLL].find({"po_id": {"$in": [r["id"] for r in rows]}}, {"_id": 0, "po_id": 1})} if rows else set()
    out = []
    for r in rows:
        baris = [i for i in r.get("items") or [] if i.get("product_id") == order.get("material_product_id")]
        ada = sum(float(i.get("quantity_base") or i.get("quantity") or 0) for i in baris)
        if r["id"] in dipakai or r.get("pr_ids") or ada + 0.01 < butuh:
            continue
        out.append({"id": r["id"], "po_number": r.get("po_number") or "", "supplier_id": r.get("supplier_id") or "", "supplier_name": r.get("supplier_name") or "", "status": r.get("status"),
                    "created_at": r.get("created_at"), "quantity": ada, "unit": prod.get("base_unit") or "", "warehouse_name": r.get("warehouse_name") or "", "_baris": baris[0]})
    return out


async def _harga_dasar(order: Dict[str, Any], baris: Dict[str, Any]) -> float:
    """Harga bersih baris PO per satuan dasar barangnya."""
    jumlah, dasar = float(baris.get("quantity") or 0), float(baris.get("quantity_base") or 0)
    return round(float(baris.get("price") or 0) * (1 - float(baris.get("discount_percent") or 0) / 100) * (jumlah / dasar if dasar > 0 else 1), 2)


async def buat_lagi(mko_id: str, isian: Dict[str, Any], actor: Dict[str, Any], po_id: str = "") -> Dict[str, Any]:
    """Tombol "Buat PO bahan" dan "Tautkan PO yang sudah ada" (`po_id`). `isian` = yang dibetulkan orangnya (pemasok, harga, tanggal); yang
    tidak dikirim memakai isian semula. Yang PO-nya masih berlaku dikembalikan apa adanya: klik kedua tidak membuat apa pun."""
    from services.makloon_persetujuan import TIDAK_MENUNGGU
    order = await db[COLL].find_one({"id": mko_id}, {"_id": 0})
    if not order:
        raise HTTPException(status_code=404, detail="Order makloon tidak ditemukan")
    kunci = order.get(saga.LOCK) or {}
    if kunci.get("action") == AKSI and saga.terhenti(kunci):
        order = await lanjutkan(order, actor)
    tanda = (await tandai([order]))[0].pop("po_bahan_belum")
    if not tanda and order.get("po_id"):
        if po_id and po_id != order["po_id"]:
            raise HTTPException(status_code=409, detail=f"{order.get('mko_number')} sudah punya PO bahan {order.get('po_number') or ''}. Muat ulang halaman ini.")
        return order
    if not tanda:
        raise HTTPException(status_code=409, detail=f"{order.get('mko_number')} tidak memerlukan PO bahan: ordernya sudah berjalan, dibatalkan, atau menunggu persetujuan.")
    if tanda["sedang"]:
        raise HTTPException(status_code=409, detail="PO bahannya sedang dibuat. Muat ulang sebentar lagi.")
    pelaku, boleh = actor.get("name", ""), await beli_tertutup.boleh_lihat(actor)
    niat: Dict[str, Any] = {"pelaku": pelaku}
    if order.get("po_id"):
        mati = await db.purchase_orders.find_one({"id": order["po_id"]}, {"_id": 0, "status": 1}) or {}
        niat["lama"] = {"id": order["po_id"], "number": order.get("po_number") or "", "status": mati.get("status") or ""}
    if po_id:
        calon = await calon_po(order, po_id)
        if not calon:
            raise HTTPException(status_code=409, detail="PO itu tidak bisa ditautkan: barang, PT, atau jumlahnya tidak cocok, sudah tidak berlaku, atau sudah milik order lain.")
        c = calon[0]
        niat.update(taut=c["id"], harga_nilai=await _tercakup(order, await _harga_dasar(order, c["_baris"])),
                    isian={**{k: tanda["isian"].get(k) for k in ISIAN}, "supplier_id": c["supplier_id"], "supplier_name": c["supplier_name"], "material_unit": c["_baris"].get("unit"),
                           "material_price": c["_baris"].get("price"), "diskon": c["_baris"].get("discount_percent")})
    else:
        ubah = {k: v for k, v in (isian or {}).items() if k in ISIAN and v is not None and (boleh or v)}   # yang tidak melihat isinya: kosong = tidak diubah
        semula = {**{k: ((order.get("po_bahan") or {}).get("isian") or {}).get(k) for k in IKUT_HARGA}, **tanda["isian"]}
        baru = {**semula, **ubah, "material_product_id": order["material_product_id"], **({k: None for k in IKUT_HARGA} if "material_price" in ubah else {})}
        if ubah.get("supplier_id") and not ubah.get("supplier_name"):
            baru["supplier_name"] = ""   # nama pemasok lama tidak menempel di pemasok baru
        try:
            baru = await periksa(baru, qty=order["material_qty"], entity_id=order["entity_id"], gudang=order.get("from_warehouse_id") or "",
                                 satuan=order.get("material_unit") or "", pembuat=pelaku)
            niat.update(isian=baru, harga_nilai=await _tercakup(order, baru["material_price"]))
        except HTTPException as exc:
            if boleh or ubah.get("supplier_id"):
                raise
            raise HTTPException(status_code=exc.status_code, detail="PO bahannya belum bisa dibuat dengan isian semula. Minta yang mengurus pembelian membukanya.") from exc
    lk = await saga.claim(COLL, mko_id, AKSI, actor=pelaku, niat=niat,
                          precondition={"po_id": order["po_id"] if order.get("po_id") else {"$in": ["", None]}, "status": order.get("status"), **TIDAK_MENUNGGU})
    return await jalankan(lk)
