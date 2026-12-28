"""P1-C — satu pintu untuk "layar ini sudah usang": simpanan orang lain tidak tertimpa diam-diam.

Formulir dulu mengirim seluruh isinya dan server menimpanya begitu saja, jadi orang yang membuka layar lebih dulu dan menyimpan
belakangan mengembalikan rekening, harga, atau termin yang baru diganti rekannya. Sekarang layar menyertakan `dilihat`, yaitu nilai
tiap isian saat layarnya dibuka:

    {"data": {"payment_term_code": "NET14"}, "dilihat": {"payment_term_code": "NET30"}}      (atau `dilihat` di samping isiannya)

* isian yang dikirim sama dengan yang dilihat berarti tidak diubah penyimpannya. Bila orang lain sudah mengubahnya, isian itu dilepas
  dari simpanan ini, bukan dikembalikan;
* isian yang memang diubah penyimpannya sementara nilainya di server sudah lain dari yang dilihat → 409 `ISIAN_USANG`: isian mana,
  diubah siapa, kapan. Nilai terbarunya ada di `terkini` (nama kunci asli, jadi ikut disamarkan penjaga tampilan), tidak di kalimat;
* layar lama yang tidak mengirim `dilihat` tetap diterima, kecuali mengubah isian uang (`uang`: harga, rekening, termin) → 409
  `PENANDA_KURANG`.

Pemakaian di rute: `dilihat = Depends(simpan_usang.penanda)`, lalu `periksa(...)` sebelum isiannya dirapikan dan `tulis_isian(...)` untuk
menulisnya (hanya bila isian yang ditimpa masih seperti yang dibaca, jadi dua simpanan yang benar-benar bersamaan juga ketahuan).
Penjaga: `scripts/guardrails/verify_simpan_usang.py`. Pembantu layarnya: `frontend/src/hooks/useSimpanUsang.js`.
"""
from __future__ import annotations

from typing import Any, Dict, Iterable, List, Optional, Tuple

from fastapi import HTTPException, Request
from pymongo import ReturnDocument

from core_utils import parse_decimal
from db import db
from services.badan_permintaan import baca_json

#: Nama isian di kalimat galat. Yang tidak terdaftar tampil sebagai "Isian lain".
LABEL: Dict[str, str] = {
    "name": "Nama", "npwp": "NPWP", "pic_name": "Nama kontak", "phone": "Telepon", "email": "Email", "address": "Alamat", "city": "Kota",
    "province": "Provinsi", "country": "Negara", "notes": "Catatan", "status": "Status", "bank": "Rekening bank",
    "payment_term_code": "Termin bayar", "lead_time_days": "Lama kirim", "goods_type": "Jenis barang", "origin_type": "Asal barang",
    "return_policy": "Aturan retur", "label_pattern": "Pola label", "kode_singkat": "Kode singkat", "entity_id": "PT",
    "price": "Harga", "unit": "Satuan", "min_qty": "Jumlah minimum", "valid_from": "Berlaku dari", "valid_until": "Berlaku sampai",
    "valid_to": "Berlaku sampai", "currency": "Mata uang", "sell_price": "Harga jual", "base_price": "Harga dasar",
    "harga_pokok": "Harga pokok", "hpp_perkiraan": "Perkiraan harga pokok", "tariff_rate": "Tarif", "tariff_basis": "Dasar tarif",
    "tariff_formula": "Rumus tarif", "default_tariff": "Tarif", "min_charge": "Biaya minimum", "aux_fees": "Biaya tambahan",
    "tolerance_pct": "Toleransi susut", "shrinkage_pct": "Susut", "title": "Judul", "category": "Kategori", "motif": "Motif",
    "grade": "Grade", "color": "Warna", "axes": "Pilihan varian", "description": "Deskripsi", "reorder_point": "Titik restock",
    "reorder_qty": "Jumlah sekali pesan", "bank_name": "Nama bank", "account_number": "Nomor rekening", "holder_name": "Atas nama",
    "opening_balance": "Saldo awal", "dana_tetap": "Dana tetap", "purposes": "Kegunaan rekening",
    "payment_method_codes": "Cara bayar", "default_receiving_methods": "Bawaan penerimaan", "cash_type": "Jenis kas",
    "location_id": "Lokasi kerja", "is_active": "Status aktif", "show_on_documents": "Tampil di dokumen pelanggan",
    "bank_acc_no": "Nomor rekening", "bank_acc_name": "Atas nama rekening", "courier_name": "Ekspedisi", "service_level": "Layanan kirim",
    "tracking_no": "Nomor resi", "vehicle_plate": "Nomor kendaraan", "vehicle_id": "Kendaraan", "driver_name": "Nama sopir",
    "driver_user_id": "Sopir", "eta": "Perkiraan tiba", "destination": "Alamat tujuan", "receiver_phone": "Telepon penerima",
    "shipping_cost": "Ongkos kirim", "mode": "Cara kirim", "district": "Kecamatan", "village": "Kelurahan", "postal_code": "Kode pos",
    "default_expense_account_code": "Akun beban", "product_id": "Barang", "supplier_id": "Pemasok", "supplier_sku": "Kode dari pemasok",
    "supplier_item_name": "Nama dari pemasok", "supplier_color": "Warna dari pemasok", "supplier_color_code": "Kode warna dari pemasok",
    "internal_color_code": "Kode warna kita", "supplier_uom": "Satuan pemasok", "conv_factor": "Isi satuan", "last_price": "Harga terakhir",
    "moq": "Pesanan paling sedikit", "expected_grade": "Grade yang dijanjikan", "barcode": "Barcode", "note": "Catatan", "price_per_unit": "Harga sample",
    "net_days": "Jatuh tempo (hari)", "dp_percent": "DP %", "installment_count": "Jumlah angsuran", "account_code": "Akun beban",
    "label": "Nama", "code": "Kode", "header": "Kop dokumen", "footer": "Catatan kaki", "columns": "Kolom tabel", "section_order": "Urutan bagian",
    "paper_size": "Ukuran kertas", "orientation": "Arah kertas", "logo_url": "Logo", "active": "Status aktif", "sort": "Urutan tampil",
}
#: Pengganti nilai "••••" di dalam `dilihat` (`frontend/src/utils/simpanUsang.js`): bagian itu tidak tampil bagi penyimpannya, jadi tidak
#: dibandingkan.
TAK_TAMPIL = "(tidak tampil)"
_BARU_SAJA = {"code": "STATE_CHANGED", "message": "Data ini baru saja diubah orang lain. Muat ulang halaman, lalu simpan lagi."}
#: Cap yang selalu ikut tertulis: bukan isian yang bisa bentrok.
CAP = frozenset({"updated_at", "updated_by", "updated_by_id"})


async def penanda(request: Request) -> Optional[Dict[str, Any]]:
    """`dilihat` dari badan permintaan; `None` = layar lama yang belum mengirimnya."""
    isi = await baca_json(request)
    dilihat = isi.get("dilihat") if isinstance(isi, dict) else None
    return dilihat if isinstance(dilihat, dict) else None


def _kosong(v: Any) -> bool:
    if isinstance(v, dict):
        return all(_kosong(x) for x in v.values())
    return v is None or v is False or v == 0 or (isinstance(v, str) and not v.strip()) or (isinstance(v, (list, tuple)) and not v)


def _angka(v: Any) -> Optional[float]:
    if isinstance(v, bool):
        return None
    try:
        return parse_decimal(v, 6) if isinstance(v, (int, float, str)) else None
    except ValueError:
        return None


def sama(a: Any, b: Any, *, nol_bermakna: bool = False) -> bool:
    """Nilai yang artinya sama walau bentuknya lain (30000 dan "30000", kosong dan tidak ada). `nol_bermakna` = 0 bukan kosong."""
    if TAK_TAMPIL in (a if isinstance(a, str) else "", b if isinstance(b, str) else ""):
        return True
    if nol_bermakna and (a in (None, "")) != (b in (None, "")):
        return False
    if _kosong(a) and _kosong(b):
        return True
    if isinstance(a, dict) and isinstance(b, dict):   # `line_id` baris lama baru dibuat saat dibaca layar: dibandingkan hanya bila keduanya punya
        return all(sama(a.get(k), b.get(k)) for k in {*a, *b} if k != "line_id" or (k in a and k in b))
    if isinstance(a, (list, tuple)) and isinstance(b, (list, tuple)):
        return len(a) == len(b) and all(sama(x, y) for x, y in zip(a, b))
    if isinstance(a, bool) or isinstance(b, bool):   # sakelar: bukan angka, `_angka` tidak membacanya
        return a == b
    if isinstance(a, (int, float)) or isinstance(b, (int, float)):
        x, y = _angka(a), _angka(b)
        return x is not None and y is not None and abs(x - y) <= 1e-6 * max(1.0, abs(x))
    if isinstance(a, str) and isinstance(b, str):
        return a.strip() == b.strip()
    return a == b


def pilah(dok: Dict[str, Any], isian: Dict[str, Any], dilihat: Optional[Dict[str, Any]], *, uang: Iterable[str] = (),
          tertutup: Iterable[str] = (), nol_bermakna: Iterable[str] = ()) -> Tuple[Dict[str, Any], List[str], List[str]]:
    """(isian yang boleh ditulis, isian yang usang, isian uang yang berubah tanpa penanda)."""
    uang, tertutup, nol = set(uang), set(tertutup), set(nol_bermakna)
    boleh, usang, kurang = {}, [], []
    for k, baru in isian.items():
        kini, beda = dok.get(k), {"nol_bermakna": k in nol}
        if k in tertutup or sama(kini, baru, **beda):
            boleh[k] = baru
        elif dilihat is None or k not in dilihat:
            if k in uang:
                kurang.append(k)
            boleh[k] = baru
        elif sama(kini, dilihat[k], **beda):
            boleh[k] = baru
        elif not sama(baru, dilihat[k], **beda):
            usang.append(k)
        # selebihnya: penyimpan tidak mengubahnya, orang lain sudah → tidak ikut ditulis
    return boleh, usang, kurang


async def pengubah(field: str, nilai: Any, dok: Dict[str, Any], jejak: Optional[Dict[str, Any]] = None) -> Dict[str, str]:
    """Siapa dan kapan `field` menjadi `nilai`, dari jejak audit (baris tertua yang nilainya berturut-turut sama sampai sekarang)."""
    from dependencies import _REDACTED
    baris = None
    cari = {**(jejak or {"entity_id": dok.get("id")}), f"after.{field}": {"$exists": True}}
    async for r in db.audit_logs.find(cari, {"_id": 0, "actor": 1, "actor_id": 1, "timestamp": 1, f"after.{field}": 1}).sort("timestamp", -1).limit(20):
        lalu = (r.get("after") or {}).get(field)
        if lalu != _REDACTED and not sama(lalu, nilai):
            break
        baris = r
        if lalu == _REDACTED:
            break
    if not baris:
        return siapa(None, dok.get("updated_by_name"), dok.get("updated_at"))
    return siapa(baris.get("actor_id"), baris.get("actor"), baris.get("timestamp"))


def siapa(actor_id: Any, nama: Any, saat: Any) -> Dict[str, str]:
    """{oleh, pada} untuk satu perubahan; pelakunya penyimpan itu sendiri disebut begitu."""
    from request_context import get_actor
    from services.atomic_claim import _jam_wib
    saya = (get_actor() or {}).get("id")
    return {"oleh": "Anda sendiri dari layar lain" if saya and actor_id == saya else str(nama or "orang lain"), "pada": _jam_wib(saat) if saat else ""}


def _rangkai(bagian: List[str]) -> str:
    return bagian[0] if len(bagian) == 1 else f"{', '.join(bagian[:-1])} dan {bagian[-1]}"


def _label(k: str, label: Optional[Dict[str, str]]) -> str:
    return (label or {}).get(k) or LABEL.get(k) or "Isian lain"


def galat_usang(isian: List[Dict[str, str]], terkini: Optional[Dict[str, Any]] = None, **lain: Any) -> HTTPException:
    """409 `ISIAN_USANG` untuk `isian` [{field, label, oleh, pada}]. Dipakai juga oleh pintu yang membandingkan versi dokumen."""
    kelompok: Dict[Tuple[str, str], List[str]] = {}
    for x in isian:
        nama = kelompok.setdefault((x["oleh"], x["pada"]), [])
        if x["label"] not in nama:
            nama.append(x["label"])
    kalimat = _rangkai([f"{_rangkai(n)} sudah diubah {oleh}{f' ({pada})' if pada else ''}" for (oleh, pada), n in kelompok.items()])
    return HTTPException(status_code=409, detail={
        "code": "ISIAN_USANG", "message": f"{kalimat} sejak layar ini dibuka. Simpanan Anda belum masuk. Lihat nilai terbarunya, lalu simpan lagi.",
        "isian": isian, "terkini": terkini or {}, **lain})


def galat_penanda(nama: List[str]) -> HTTPException:
    """409 `PENANDA_KURANG`: layar lama mengubah isian uang."""
    return HTTPException(status_code=409, detail={
        "code": "PENANDA_KURANG", "message": f"{_rangkai(nama)} belum tersimpan karena layar ini dibuka sebelum aplikasi diperbarui. "
                                             "Muat ulang halaman, lalu isi dan simpan lagi."})


async def _tolak(dok: Dict[str, Any], usang: List[str], label: Optional[Dict[str, str]], jejak: Optional[Dict[str, Any]]) -> None:
    raise galat_usang([{"field": k, "label": _label(k, label), **await pengubah(k, dok.get(k), dok, jejak)} for k in usang],
                      {k: dok.get(k) for k in usang})


async def periksa(dok: Dict[str, Any], isian: Dict[str, Any], dilihat: Optional[Dict[str, Any]], *, uang: Iterable[str] = (),
                  tertutup: Iterable[str] = (), nol_bermakna: Iterable[str] = (), label: Optional[Dict[str, str]] = None,
                  jejak: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """Isian yang boleh ditulis atas `dok` (isi terakhir dari database). Menolak 409 bila isian yang diubah sudah usang.

    `isian` = nilai mentah dari layar, sebelum dirapikan. `tertutup` = isian yang tidak boleh dilihat penyimpannya: tidak dibandingkan
    dan tidak pernah disebut nilainya. `jejak` = saringan `audit_logs` bila jejaknya tidak memakai id dokumennya."""
    boleh, usang, kurang = pilah(dok, isian, dilihat, uang=uang, tertutup=tertutup, nol_bermakna=nol_bermakna)
    if usang:
        await _tolak(dok, usang, label, jejak)
    if kurang:
        raise galat_penanda([_label(k, label) for k in kurang])
    return boleh


def periksa_berlaku(kini: Optional[Dict[str, Any]], dilihat: Optional[Dict[str, Any]], field: str = "sell_price") -> None:
    """Untuk yang ditambahkan sebagai baris baru (harga bertanggal): `kini` = baris yang berlaku sekarang, atau None. Yang dilihat
    penetapnya sudah lain → 409 menyebut pembuat baris itu. Tanpa penanda = diterima, karena baris lamanya tidak hilang."""
    from services.atomic_claim import _jam_wib
    if dilihat is None or field not in dilihat or sama((kini or {}).get(field), dilihat[field]):
        return
    raise galat_usang([{"field": field, "label": _label(field, None), "oleh": str((kini or {}).get("created_by") or "orang lain"),
                        "pada": _jam_wib(kini["created_at"]) if kini and kini.get("created_at") else ""}], {field: (kini or {}).get(field)})


def syarat(dok: Dict[str, Any], isian: Iterable[str]) -> Dict[str, Any]:
    """Saringan Mongo: isian yang ditimpa masih persis seperti yang dibaca (tidak ada = `None`)."""
    return {k: dok.get(k) for k in isian if k not in CAP}


async def tolak_bila_berubah(kini: Dict[str, Any], dok: Dict[str, Any], isi: Iterable[str], *, tertutup: Iterable[str] = (),
                             label: Optional[Dict[str, str]] = None, jejak: Optional[Dict[str, Any]] = None) -> None:
    """409 bila isian yang akan ditimpa di `kini` (dibaca ulang) sudah lain dari `dok` (yang dibaca di awal)."""
    usang = [k for k in syarat(dok, isi) if kini.get(k) != dok.get(k)]
    if usang and not set(tertutup) & set(usang):
        await _tolak(kini, usang, label, jejak)
    if usang:
        raise HTTPException(status_code=409, detail=_BARU_SAJA)


async def tulis_isian(koleksi: str, dok: Dict[str, Any], isi: Dict[str, Any], *, tertutup: Iterable[str] = (),
                      label: Optional[Dict[str, str]] = None, jejak: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """`$set` `isi` atas `dok` hanya bila isian yang ditimpa belum disentuh orang lain sejak `dok` dibaca. → dokumen barunya."""
    baru = await db[koleksi].find_one_and_update({"id": dok["id"], **syarat(dok, isi)}, {"$set": isi},
                                                 projection={"_id": 0}, return_document=ReturnDocument.AFTER)
    if not baru:
        await tolak_kalah(koleksi, dok, isi, tertutup=tertutup, label=label, jejak=jejak)
    return baru


async def tolak_kalah(koleksi: str, dok: Dict[str, Any], isi: Iterable[str], *, tertutup: Iterable[str] = (),
                      label: Optional[Dict[str, str]] = None, jejak: Optional[Dict[str, Any]] = None) -> None:
    """Tulisan bersyarat `syarat(dok, isi)` tidak kena: orang lain mendahului. Selalu menolak, menyebut isian dan orangnya bila ada."""
    kini = await db[koleksi].find_one({"id": dok["id"]}, {"_id": 0})
    if not kini:
        raise HTTPException(status_code=404, detail="Data ini sudah tidak ada. Muat ulang halaman.")
    await tolak_bila_berubah(kini, dok, isi, tertutup=tertutup, label=label, jejak=jejak)
    raise HTTPException(status_code=409, detail=_BARU_SAJA)
