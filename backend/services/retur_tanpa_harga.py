"""PP-07 — retur beli yang harga belinya belum diketahui. SATU tempat untuk nilai retur, tanda "Harga belum diisi", dan pengisiannya.

Keputusan 28 Des 2026 (bisa diubah pemilik, kartu PP-07 §10): barang fisik tidak tertahan karena harga. Returnya tersimpan dan terkirim, nilainya KOSONG (`None`, bukan 0) dengan
tanda `harga_belum_diisi`, muncul di antrean `retur_harga` milik yang boleh mengisi, dan tidak bisa disetujui atau dibukukan sampai harganya diisi.

`harga_belum_diisi` ada di baris dan di dokumennya (nama dan arti yang sama dengan `nilai_retur_beli.hargai`, PP-12): tidak ada satu pun sumber harganya. Barang yang memang
ada di PO-nya dengan harga 0 adalah barang gratis (`GRATIS`), bukan belum diketahui, dan nilainya tetap 0 walau pernah dibeli dengan harga.

* `hitung` = nilai baris dan dokumen retur tanpa PO; `kosongkan` = yang belum diketahui ditulis kosong, juga untuk retur ber-PO. Pintu nilai semua retur:
  `nilai_retur_beli.hargai`. Satu baris tanpa harga membuat jumlah dokumennya kosong, bukan jumlah sebagian.
* `belum` / `KUERI` = retur yang masih menunggu harga; retur lama tanpa PO yang tersimpan berharga 0 dan belum dibukukan termasuk.
* `tandai` = bentuk untuk layar, unduhan, dan Tanya KN: nilai yang belum diketahui selalu kosong, juga bila tersimpannya 0.
* `wajib_berharga` = pagar sebelum persetujuan, nota debit, dan jurnal.
* `isi_harga` = satu-satunya pintu yang mengisi harga sesudah returnya tersimpan.
"""
from typing import Any, Dict, List, Optional

from core_utils import now_iso, safe_doc
from db import db

DIISI = "diisi"   # `price_source` baris yang harganya diisi lewat `isi_harga`
GRATIS = "gratis"   # `price_source` barang bonus: ada di PO-nya dengan harga 0
_BUKA = ("draft", "pending_approval", "approved")
_TANPA = {"$in": [None, ""]}
KUERI: Dict[str, Any] = {"status": {"$in": list(_BUKA)}, "gl_status": _TANPA, "ap_basis": _TANPA, "debit_note_number": _TANPA, "$or": [
    {"harga_belum_diisi": True}, {"po_id": _TANPA, "items": {"$elemMatch": {"quantity": {"$gt": 0}, "price": {"$in": [None, 0]}, "price_source": {"$ne": GRATIS}}}}]}
#: Kolom yang dibaca `belum` dan `tandai`, untuk pemanggil yang memuat sebagian isi returnya.
DIBACA = ("items.quantity", "items.price", "items.price_source", "items.harga_belum_diisi", "po_id", "status", "gl_status", "ap_basis", "debit_note_number", "ppn_rate", "harga_belum_diisi")


async def barang_di_po(po: Optional[Dict[str, Any]], product_id: str) -> str:
    """Barang di PO yang datang sebagai barang ini: dirinya, atau varian mutu lainnya (roll yang mutunya turun sesudah QC). "" = tidak ada di PO-nya."""
    di_po = {x.get("product_id") for x in (po or {}).get("items") or []}
    if product_id in di_po or not di_po:
        return product_id if di_po else ""
    from services.grade_variant_service import saudara_grade
    return next((x["id"] for x in await saudara_grade(product_id) if x["id"] in di_po), "")


def _kosong(items: List[Dict[str, Any]], tanpa_po: bool = False) -> List[int]:
    """Baris yang barangnya ikut diretur tetapi harganya belum diketahui. Baris yang semua rollnya sudah dikeluarkan tidak perlu harga."""
    return [i for i, it in enumerate(items) if float(it.get("quantity") or 0) > 0 and not float(it.get("price") or 0) > 0
            and (it.get("harga_belum_diisi") or (tanpa_po and it.get("price_source") != GRATIS))]


def _baris_kosong(ret: Dict[str, Any]) -> List[int]:
    return _kosong(ret.get("items") or [], not ret.get("po_id"))   # retur lama tanpa PO: 0 = belum diketahui


def kosongkan(items: List[Dict[str, Any]], tanpa_po: bool = False) -> Dict[str, Any]:
    """Baris yang harganya belum diketahui ditulis kosong dan bertanda, dan jumlah dokumennya ikut kosong."""
    kosong = _kosong(items, tanpa_po)
    for i, it in enumerate(items):
        if i in kosong:
            it.update(price=None, subtotal=None, price_source="", price_ref="", harga_belum_diisi=True)
        else:
            it.pop("harga_belum_diisi", None)
    return {"total_amount": None, "ppn_amount": None, "grand_total": None, "harga_belum_diisi": True} if kosong else {"harga_belum_diisi": False}


def hitung(items: List[Dict[str, Any]], ppn_rate: Any, tanpa_po: bool = False) -> Dict[str, Any]:
    """Nilai retur dari barisnya (`subtotal` baris ikut ditulis): barang, PPN menurut tarif PO asalnya, dan totalnya."""
    for it in items:
        it["subtotal"] = round(float(it.get("price") or 0) * float(it.get("quantity") or 0), 2)
    tanda = kosongkan(items, tanpa_po)
    if tanda["harga_belum_diisi"]:
        return tanda
    total = round(sum(it["subtotal"] for it in items), 2)
    ppn = round(total * float(ppn_rate or 0) / 100.0, 2)
    return {"total_amount": total, "ppn_amount": ppn, "grand_total": round(total + ppn, 2), **tanda}


def belum(ret: Dict[str, Any]) -> bool:
    """Retur ini masih menunggu harga? Yang sudah dibukukan, ditolak, atau batal tidak menunggu apa pun."""
    return ret.get("status") in _BUKA and not any(ret.get(k) for k in ("gl_status", "ap_basis", "debit_note_number")) and bool(_baris_kosong(ret))


def tandai(ret: Dict[str, Any]) -> Dict[str, Any]:
    """Yang dibaca orang: nilai yang belum diketahui kosong dan bertanda, juga bila tersimpannya 0 atau baru jumlah sebagian."""
    if not belum(ret):
        return ret
    kosong = _baris_kosong(ret)
    items = [{**it, "price": None, "subtotal": None, "harga_belum_diisi": True} if i in kosong else it for i, it in enumerate(ret["items"])]
    return {**ret, "items": items, "total_amount": None, "ppn_amount": None, "grand_total": None, "harga_belum_diisi": True}


async def ditunggu() -> str:
    """Peran yang bisa mengisi harganya menurut matriks izin, untuk kalimat di layar: memegang izin mengubah retur dan harga belinya tidak tertutup. Admin
    memegang semuanya, jadi hanya disebut bila tidak ada peran lain."""
    from dependencies import permission_matrix
    from services.nominal import tersembunyi_peran
    from services.notification_audience import sebut_pemegang
    tertutup = [r for r, izin in (await permission_matrix()).items() if "harga_beli" in tersembunyi_peran(r, izin)]
    return await sebut_pemegang(("purchase_return", "update"), ("purchase_return", "view"), kecuali=("admin", *tertutup)) or "Admin"


async def untuk_layar(docs: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """`tandai` untuk daftar atau rincian; yang menunggu harga juga menyebut siapa yang ditunggu (`harga_ditunggu`)."""
    out = [tandai(r) for r in docs]
    siapa = await ditunggu() if any(belum(r) for r in out) else ""
    return [{**r, "harga_ditunggu": siapa} if belum(r) else r for r in out]


async def tandai_ekspor(docs: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Kait baris unduhan retur beli: nilainya kosong dan bertanda seperti di layar, supaya tidak terjumlah sebagai nol."""
    return [tandai(d) for d in docs]


def _nama(ret: Dict[str, Any]) -> str:
    items = ret.get("items") or []
    return ", ".join(dict.fromkeys(items[i].get("product_name") or items[i].get("sku") or "barangnya" for i in _baris_kosong(ret)))


def wajib_berharga(ret: Dict[str, Any]) -> None:
    """Harga yang tidak diketahui bukan Rp 0: tidak disetujui dan tidak dibukukan."""
    if _baris_kosong(ret):
        raise ValueError(f"Harga {_nama(ret)} belum ada di tagihan maupun PO-nya. Isi harganya dulu, baru returnya disetujui.")


def pengaju(ret: Dict[str, Any]) -> List[Any]:
    """Orang yang ikut menentukan retur ini, untuk kontrol dua orang: pembuatnya, dan SEMUA yang pernah mengisi harganya (`harga_riwayat`)."""
    return [ret.get("created_by_id"), ret.get("created_by"), ret.get("harga_diisi_oleh_id"), *(r.get("by_id") for r in ret.get("harga_riwayat") or [])]


async def isi_harga(ret: Dict[str, Any], prices: List[Dict[str, Any]], user: Dict[str, Any]) -> Dict[str, Any]:
    """Isi harga beli per satuan barisnya, tanpa PPN. Hanya baris yang belum berharga atau yang diisi lewat pintu ini juga (salah ketik), dan hanya
    selama returnya belum dibukukan. Dua orang bersamaan: satu tercatat, yang lain diminta memuat ulang."""
    nomor, items, kosong = ret.get("number", ""), [dict(it) for it in ret.get("items") or []], _baris_kosong(ret)
    if ret.get("status") not in _BUKA or any(ret.get(k) for k in ("gl_status", "ap_basis", "debit_note_number")):
        raise ValueError(f"Harga retur {nomor} tidak bisa diubah lagi karena returnya sudah selesai, ditolak, atau dibatalkan.")
    boleh = {*kosong, *(i for i, it in enumerate(items) if it.get("price_source") == DIISI)}
    if ret.get("status") == "approved" and not kosong:
        raise ValueError(f"Retur {nomor} sudah disetujui, jadi harganya tidak bisa diubah lagi. Batalkan returnya bila harganya salah.")
    for p in prices:
        baris, harga = int(p.get("line") or 0), round(float(p.get("price") or 0), 2)
        if baris not in boleh:
            raise ValueError("Harga barang ini sudah diambil dari PO atau rollnya, jadi tidak diubah di sini.")
        if harga <= 0:
            raise ValueError(f"Isi harga beli {items[baris].get('sku') or 'barangnya'} lebih dari 0.")
        items[baris].update(price=harga, price_source=DIISI, price_ref="")
    if _baris_kosong(sisa := {**ret, "items": items}):
        raise ValueError(f"Harga beli {_nama(sisa)} masih kosong. Isi semua harganya dulu.")
    saat = now_iso()
    po = await db.purchase_orders.find_one({"id": ret["po_id"]}, {"_id": 0}) if ret.get("po_id") else None
    from services.nilai_retur_beli import hargai
    nilai = await hargai(items, po, kecuali=ret["id"])   # PP-12 — harga yang diisi hanya sumbernya; tagihan, PPN, dan jumlahnya dari pintu yang sama
    res = await db.purchase_returns.update_one(
        {"id": ret["id"], "status": ret["status"], "updated_at": ret.get("updated_at"), "saga_lock": {"$exists": False}},
        {"$set": {**nilai, "harga_diisi_oleh": user.get("name", ""), "harga_diisi_oleh_id": user.get("id", ""), "harga_diisi_at": saat, "updated_at": saat},
         "$push": {"harga_riwayat": {"by": user.get("name", ""), "by_id": user.get("id", ""), "at": saat,
                                     "prices": [{"line": int(p.get("line") or 0), "price": round(float(p.get("price") or 0), 2)} for p in prices]}}})
    if not res.matched_count:
        raise ValueError(f"Retur {nomor} baru saja diubah orang lain. Muat ulang, periksa harganya, lalu simpan lagi.")
    return safe_doc(await db.purchase_returns.find_one({"id": ret["id"]}, {"_id": 0}))


async def antrean(saring: Dict[str, Any], pembaca: Optional[Dict[str, Any]] = None) -> List[Dict[str, Any]]:
    """Antrean `retur_harga` (Meja Saya dan Meja Keuangan): siapa pun yang boleh mengisi harga melihat isi yang sama. Tanpa nilai: memang belum ada.
    Draf masih di tangan pembuatnya, jadi belum masuk. Kosong bagi yang harga belinya tertutup (pintu pengisiannya juga menolaknya)."""
    from services.nominal import tersembunyi_untuk
    if "harga_beli" in await tersembunyi_untuk(pembaca):
        return []
    from services.work_desk_service import _age_days, _queue, _row
    docs = await db.purchase_returns.find({"$and": [saring, KUERI, {"status": {"$ne": "draft"}}]}, {"_id": 0}).sort("created_at", 1).to_list(None)
    return [_queue(
        "retur_harga", "Retur beli menunggu harga", "Barangnya sudah diretur gudang, tetapi harga belinya tidak ada di PO mana pun. Isi harganya supaya bisa disetujui.",
        [_row(ref_type="purchase_return", ref_id=r["id"], number=r.get("number", ""), title=r.get("supplier_name", "—"), subtitle=_nama(r), value=None,
              age_days=_age_days(r.get("created_at")), at=r.get("created_at"), badge="harga belum diisi", action="Isi harga", entity_id=r.get("entity_id", "")) for r in docs],
        action_label="Isi harga", owner="manager", total=False)]
