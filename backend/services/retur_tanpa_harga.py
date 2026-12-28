"""PP-07 — retur beli yang harga belinya belum diketahui. SATU tempat untuk nilai retur, tanda "Harga belum diisi", dan pengisiannya.

Keputusan 28 Des 2026 (bisa diubah pemilik, kartu PP-07 §10): barang fisik tidak tertahan karena harga. Returnya tersimpan dan terkirim, nilainya KOSONG (`None`, bukan 0) dengan
tanda `harga_belum`, muncul di antrean `retur_harga` milik yang boleh mengisi, dan tidak bisa disetujui atau dibukukan sampai harganya diisi.

* `hitung` = nilai baris dan dokumen retur tanpa PO, dan tanda "belum" untuk yang ber-PO (`nilai_retur_beli.hargai`, pintu semua retur); satu baris tanpa harga membuat jumlah dokumennya kosong, bukan jumlah sebagian.
* `belum` / `KUERI` = retur yang masih menunggu harga; retur lama yang tersimpan berharga 0 dan belum dibukukan termasuk (`tandai` untuk layar).
* `wajib_berharga` = pagar sebelum persetujuan, nota debit, dan jurnal.
* `isi_harga` = satu-satunya pintu yang mengisi harga sesudah returnya tersimpan.
"""
from typing import Any, Dict, List, Optional

from core_utils import now_iso, safe_doc
from db import db

BELUM, DIISI = "belum", "diisi"   # `price_source` baris
GRATIS = "gratis"   # PP-12 — barangnya memang tidak dibayar (diskon 100% di PO, atau Rp 0 di fakturnya): nilainya 0, tidak menunggu siapa pun
#: Yang dibaca orang gudang; mereka tidak melihat angka dan tidak mengisinya.
MENUNGGU = "Menunggu harga dari Pembelian"
_BUKA = ("draft", "pending_approval", "approved")
KUERI: Dict[str, Any] = {"status": {"$in": list(_BUKA)}, "gl_status": {"$in": [None, ""]}, "debit_note_number": {"$in": [None, ""]},
                         "items": {"$elemMatch": {"quantity": {"$gt": 0}, "price": {"$in": [None, 0]}, "price_source": {"$ne": GRATIS}}}}
#: Kolom yang dibaca `belum` dan `tandai`, untuk pemanggil yang memuat sebagian isi returnya.
DIBACA = ("items.quantity", "items.price", "items.price_source", "status", "gl_status", "debit_note_number", "ppn_rate", "harga_belum")


def _kosong(items: List[Dict[str, Any]]) -> List[int]:
    """Baris yang barangnya ikut diretur tetapi harganya belum ada. Baris yang semua rollnya sudah dikeluarkan tidak perlu harga."""
    return [i for i, it in enumerate(items) if float(it.get("quantity") or 0) > 0 and not float(it.get("price") or 0) > 0
            and it.get("price_source") != GRATIS]


def kosongkan(items: List[Dict[str, Any]]) -> Dict[str, Any]:
    """Baris yang belum berharga ditulis kosong dan bertanda, dan jumlah dokumennya ikut kosong. {} = semuanya berharga."""
    kosong = _kosong(items)
    for i in kosong:
        items[i].update(price=None, subtotal=None, price_source=BELUM)
    return {"total_amount": None, "ppn_amount": None, "grand_total": None, "harga_belum": True} if kosong else {}


def hitung(items: List[Dict[str, Any]], ppn_rate: Any) -> Dict[str, Any]:
    """Nilai retur dari barisnya (`subtotal` baris ikut ditulis): barang, PPN menurut tarif PO asalnya, dan totalnya."""
    for it in items:
        it["subtotal"] = round(float(it.get("price") or 0) * float(it.get("quantity") or 0), 2)
    if kosong := kosongkan(items):
        return kosong
    total = round(sum(it["subtotal"] for it in items), 2)
    ppn = round(total * float(ppn_rate or 0) / 100.0, 2)
    return {"total_amount": total, "ppn_amount": ppn, "grand_total": round(total + ppn, 2), "harga_belum": False}


def belum(ret: Dict[str, Any]) -> bool:
    """Retur ini masih menunggu harga? Yang sudah dibukukan, ditolak, atau batal tidak menunggu apa pun."""
    return ret.get("status") in _BUKA and not ret.get("gl_status") and not ret.get("debit_note_number") and bool(_kosong(ret.get("items") or []))


def tandai(ret: Dict[str, Any]) -> Dict[str, Any]:
    """Untuk layar: retur lama yang tersimpan berharga 0 tampil sama dengan yang baru (nilai kosong dan bertanda), bukan Rp 0."""
    return {**ret, **hitung(ret["items"], ret.get("ppn_rate"))} if belum(ret) and not ret.get("harga_belum") else ret


async def tandai_ekspor(docs: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Kait baris unduhan retur beli: nilainya kosong dan bertanda seperti di layar, supaya tidak terjumlah sebagai nol."""
    return [tandai(d) for d in docs]


def _nama(ret: Dict[str, Any]) -> str:
    items = ret.get("items") or []
    return ", ".join(dict.fromkeys(items[i].get("sku") or items[i].get("product_name") or "barang" for i in _kosong(items)))


def wajib_berharga(ret: Dict[str, Any], aksi: str = "disetujui") -> None:
    if _kosong(ret.get("items") or []):
        raise ValueError(f"Harga beli {_nama(ret)} di retur {ret.get('number', '')} belum diisi, jadi returnya belum bisa {aksi}. Isi harganya di rincian retur ini, "
                         "atau minta Pembelian yang mengisinya.")


def pengaju(ret: Dict[str, Any]) -> List[Any]:
    """Orang yang ikut menentukan retur ini, untuk kontrol dua orang: pembuatnya, dan yang mengisi harganya."""
    return [ret.get("created_by_id"), ret.get("created_by"), ret.get("harga_diisi_oleh_id")]


async def isi_harga(ret: Dict[str, Any], prices: List[Dict[str, Any]], user: Dict[str, Any]) -> Dict[str, Any]:
    """Isi harga beli per satuan barisnya, tanpa PPN. Hanya baris yang belum berharga atau yang diisi lewat pintu ini juga (salah ketik), dan hanya
    selama returnya belum dibukukan. Dua orang bersamaan: satu tercatat, yang lain diminta memuat ulang."""
    nomor, items = ret.get("number", ""), [dict(it) for it in ret.get("items") or []]
    if ret.get("status") not in _BUKA or ret.get("gl_status") or ret.get("debit_note_number"):
        raise ValueError(f"Harga retur {nomor} tidak bisa diubah lagi karena returnya sudah selesai, ditolak, atau dibatalkan.")
    boleh = {*_kosong(items), *(i for i, it in enumerate(items) if it.get("price_source") == DIISI)}
    if ret.get("status") == "approved" and not _kosong(items):
        raise ValueError(f"Retur {nomor} sudah disetujui, jadi harganya tidak bisa diubah lagi. Batalkan returnya bila harganya salah.")
    for p in prices:
        baris, harga = int(p.get("line") or 0), round(float(p.get("price") or 0), 2)
        if baris not in boleh:
            raise ValueError("Harga barang ini sudah diambil dari PO atau rollnya, jadi tidak diubah di sini.")
        if harga <= 0:
            raise ValueError(f"Isi harga beli {items[baris].get('sku') or 'barangnya'} lebih dari 0.")
        items[baris].update(price=harga, price_source=DIISI, price_ref="")
    if _kosong(items):
        raise ValueError(f"Harga beli {_nama({'items': items})} masih kosong. Isi semua harganya dulu.")
    saat = now_iso()
    po = await db.purchase_orders.find_one({"id": ret["po_id"]}, {"_id": 0}) if ret.get("po_id") else None
    from services.nilai_retur_beli import hargai
    nilai = await hargai(items, po, kecuali=ret["id"])
    res = await db.purchase_returns.update_one(
        {"id": ret["id"], "status": ret["status"], "updated_at": ret.get("updated_at"), "saga_lock": {"$exists": False}},
        {"$set": {**nilai, "harga_diisi_oleh": user.get("name", ""), "harga_diisi_oleh_id": user.get("id", ""), "harga_diisi_at": saat, "updated_at": saat}})
    if not res.matched_count:
        raise ValueError(f"Retur {nomor} baru saja diubah orang lain. Muat ulang, periksa harganya, lalu simpan lagi.")
    return safe_doc(await db.purchase_returns.find_one({"id": ret["id"]}, {"_id": 0}))


async def antrean(saring: Dict[str, Any], pembaca: Optional[Dict[str, Any]] = None) -> List[Dict[str, Any]]:
    """Antrean `retur_harga` (Meja Saya dan Meja Keuangan): siapa pun yang boleh mengisi harga melihat isi yang sama. Tanpa nilai: memang belum ada.
    Kosong bagi yang harga belinya tertutup (pintu pengisiannya juga menolaknya)."""
    from services.nominal import tersembunyi_untuk
    if "harga_beli" in await tersembunyi_untuk(pembaca):
        return []
    from services.work_desk_service import _age_days, _queue, _row
    docs = await db.purchase_returns.find({"$and": [saring, KUERI]}, {"_id": 0}).sort("created_at", 1).to_list(None)
    return [_queue(
        "retur_harga", "Retur beli menunggu harga", "Barangnya sudah diretur gudang, tetapi harga belinya tidak ada di PO mana pun. Isi harganya supaya bisa disetujui.",
        [_row(ref_type="purchase_return", ref_id=r["id"], number=r.get("number", ""), title=r.get("supplier_name", "—"), subtitle=_nama(r), value=None,
              age_days=_age_days(r.get("created_at")), at=r.get("created_at"), badge="harga belum diisi", action="Isi harga", entity_id=r.get("entity_id", "")) for r in docs],
        action_label="Isi harga", owner="manager", total=False)]
