"""G1-G — SATU pengambil alamat untuk semua cetakan (surat jalan, faktur, pesanan, retur, faktur pajak, mesin cetak lama).

Aturan:

* alamat pelanggan ada di `customers.addresses[]` (alamat utama = `customer_identity.alamat_utama`). Pelanggan TIDAK punya
  kolom `address`/`shipping_address` di tingkat atas; pembaca kolom itu mencetak surat jalan tanpa alamat;
* dokumen yang sudah menyimpan potret alamat (`ship_to` pada kiriman, `shipping_address` pada pesanan) dicetak memakai
  potret itu, sehingga surat yang sudah keluar tidak ikut berubah saat pelanggan pindah alamat;
* data pelanggan terkini hanya cadangan untuk dokumen lama yang belum menyimpan potret;
* G2-A — faktur memakai alamat TAGIH (`alamat_faktur`): potret `billing_address` di pesanan. Alamat tagih yang belum lengkap
  dicetak apa adanya (kota domisili) dengan keterangan, tidak dikosongkan diam-diam.
"""
from typing import Any, Dict, Optional

from services.customer_identity import alamat_tagih, alamat_utama, kekurangan_alamat, kontak_penerima

#: kolom potret alamat pada dokumen, menurut urutan kepercayaan (alamat kiriman lebih dulu daripada alamat pesanan).
KOLOM_POTRET = ("ship_to", "shipping_address")
_ISI_POTRET = ("label", "recipient_name", "phone", "address", "district", "city", "province", "postal_code", "country")


def teks_alamat(val: Any) -> str:
    """Alamat satu baris: "jalan, kota". Menerima dict alamat atau teks (dokumen lama)."""
    if not val:
        return ""
    if not isinstance(val, dict):
        return str(val)
    jalan, kota = str(val.get("address") or "").strip(), str(val.get("city") or "").strip()
    if jalan and kota and jalan.lower().endswith(kota.lower()):   # kotanya sudah tertulis di ujung alamat
        return jalan
    return ", ".join(x for x in (jalan, kota) if x)


def potret_alamat(alamat: Optional[Dict[str, Any]], pelanggan: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """Salinan alamat untuk DISIMPAN di dokumen kiriman. `alamat` kosong → alamat utama pelanggan. Nama & telepon penerima
    yang kosong diisi dari kontak pelanggan saat itu."""
    src = alamat if isinstance(alamat, dict) and alamat else (alamat_utama(pelanggan or {}) or {})
    out = {k: src[k] for k in _ISI_POTRET if src.get(k)}
    if isinstance(alamat, str) and alamat.strip():
        out["address"] = alamat.strip()
    if out and pelanggan and not out.get("phone"):
        kontak = kontak_penerima(pelanggan)
        if kontak["phone"]:
            out["phone"] = kontak["phone"]
    return out


async def potret_kiriman(order_id: str = "", customer_id: str = "") -> Dict[str, Any]:
    """Potret alamat kirim untuk dokumen yang berangkat HARI INI: alamat kirim pesanannya, atau alamat utama pelanggan."""
    from db import db   # di dalam fungsi: `pdf_resolvers` juga dimuat penjaga statik tanpa database
    order = await db.sales_orders.find_one(
        {"id": order_id}, {"_id": 0, "shipping_address": 1, "customer_id": 1, "customer_phone": 1}) if order_id else None
    cid = customer_id or (order or {}).get("customer_id") or ""
    pelanggan = await db.customers.find_one(
        {"id": cid}, {"_id": 0, "addresses": 1, "pic_name": 1, "phone": 1, "contacts": 1}) if cid else None
    return potret_alamat((order or {}).get("shipping_address"), pelanggan)


def alamat_cetak(dokumen: Optional[Dict[str, Any]], pelanggan: Optional[Dict[str, Any]] = None) -> Dict[str, str]:
    """`{nama, alamat, telepon}` penerima untuk dicetak: potret di dokumen, lalu alamat utama pelanggan (dokumen lama)."""
    d = dokumen or {}
    potret = next((d[k] for k in KOLOM_POTRET if d.get(k)), None) or alamat_utama(pelanggan or {}) or {}
    if not isinstance(potret, dict):
        potret = {"address": potret}
    telepon = potret.get("phone") or d.get("customer_phone") or ""
    if not telepon and pelanggan:
        telepon = kontak_penerima(pelanggan)["phone"]
    return {"nama": str(potret.get("recipient_name") or ""), "alamat": teks_alamat(potret), "telepon": str(telepon or "")}


def alamat_pelanggan(pelanggan: Optional[Dict[str, Any]]) -> str:
    """Alamat tagih pelanggan satu baris (dipakai sekali saat faktur pajak dibuat, lalu tersimpan di fakturnya)."""
    return teks_alamat(alamat_tagih(pelanggan or {}))


TAGIH_KURANG = "alamat tagih belum lengkap"


def _berjalan(alamat: Any) -> bool:
    """Punya jalan dan kota (nama & telepon penerima tidak dipakai di faktur)."""
    return isinstance(alamat, dict) and not {"alamat jalan", "kota"} & set(kekurangan_alamat(alamat))


def potret_tagih(pelanggan: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    """Potret alamat tagih untuk disimpan di pesanan (`billing_address`); belum lengkap → `{}` (dibaca lagi saat dicetak)."""
    alamat = alamat_tagih(pelanggan or {})
    return {k: alamat[k] for k in ("id", *_ISI_POTRET) if alamat.get(k)} if _berjalan(alamat) else {}


def alamat_faktur(pesanan: Optional[Dict[str, Any]], pelanggan: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """`{alamat, telepon, lengkap}` untuk kotak "Tagihan Kepada" (telepon milik alamat yang sama, boleh kosong).
    Urutan: potret alamat tagih pesanan → alamat kirim pesanan lama (sebelum ada potret tagih) → alamat tagih pelanggan
    sekarang → kota domisili + keterangan belum lengkap."""
    d, p = pesanan or {}, pelanggan or {}
    for alamat in (d.get("billing_address"), None if "billing_address" in d else d.get("shipping_address"), alamat_tagih(p)):
        if _berjalan(alamat):
            return {"alamat": teks_alamat(alamat), "telepon": alamat.get("phone") or "", "lengkap": True}
        if isinstance(alamat, str) and alamat.strip():   # pesanan lama: alamat berupa teks
            return {"alamat": alamat.strip(), "telepon": "", "lengkap": True}
    kota = p.get("city") or d.get("customer_city") or (alamat_tagih(p) or {}).get("city") or ""
    return {"alamat": f"{kota} ({TAGIH_KURANG})" if kota else TAGIH_KURANG.capitalize(), "telepon": "", "lengkap": False}


def alamat_pemasok(pemasok: Optional[Dict[str, Any]]) -> str:
    """Alamat pemasok / mitra: `suppliers.address` + `suppliers.city` (dulu kotanya tidak tercetak)."""
    p = pemasok or {}
    return teks_alamat({"address": teks_alamat(p.get("address")), "city": p.get("city")})
