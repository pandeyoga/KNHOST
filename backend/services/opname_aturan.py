"""PP-18 — aturan opname per roll yang dipakai lebih dari satu tempat.

    tanggal_hitung      selisih dibukukan pada hari barangnya dihitung, selama bulan itu belum ditutup (keputusan C17)
    sebab_tercatat_keluar  roll yang ketemu di rak padahal tercatat sudah pergi: kalimat dan jalannya
    keluar_sesudah_dihitung  roll yang pergi sesudah dihitung: dilewati, bukan diminta dihitung lagi tanpa akhir
    sebab_ukuran_tertahan  ukuran roll yang dipegang dokumen lain tidak diubah diam-diam; `kabari_sales` memberi tahu salesnya
    sedang_dihitung     roll yang hitungannya belum diputus, untuk peringatan di layar yang mengubah roll
    PER_BARANG_DITUTUP  opname per barang tidak tahu roll mana yang hilang (keputusan A03)
"""
from __future__ import annotations

import logging
from typing import Any, Dict, Iterable, List, Optional

from fastapi import HTTPException

from core_utils import now_iso
from db import db
from services.roll_service import PHYSICAL_ROLL_STATUSES

logger = logging.getLogger(__name__)
EPS = 0.001
PER_BARANG_DITUTUP = ("Opname ini dihitung per barang, jadi tidak diketahui roll mana yang hilang atau lebih. Hitung rollnya: tekan Hitung ulang bila opnamenya "
                      "sudah dikirim, pilih bagian gudangnya, lalu pindai rollnya satu per satu. Hitungan lamanya tetap tersimpan sebagai catatan.")
#: Roll di bengkel atau di mitra tidak dihitung di gudang asalnya: barangnya memang tidak di situ (PG-313).
TIDAK_DI_BENGKEL = {"repair_open": {"$in": [None, ""]}}


async def tanggal_hitung(stempel: Any, entity_id: str) -> str:
    """Tanggal buku selisih yang dihitung pada `stempel`: hari itu (WIB) selama bulannya belum ditutup PT itu, selain itu hari ini. Jam HP yang
    kelewat maju tidak membuat tanggal di masa depan."""
    from services.book_date import tanggal_buku
    from services.closing_service import status_for_date
    hari_ini = tanggal_buku()
    try:
        d = tanggal_buku(stempel) if stempel else hari_ini
    except ValueError:
        return hari_ini
    if d >= hari_ini or (await status_for_date(d, entity_id))["closed"]:
        return hari_ini
    return d


def saat_dihitung(dibuat: Optional[str], dicatat: Any) -> Optional[str]:
    """Saat pindaian ini dibuat orangnya, di dalam umur opname itu: tidak lebih tua dari saat stoknya dicatat (`dicatat`) dan tidak di masa depan. Di luar
    itu batas terdekat yang dipakai; pindaiannya tetap diterima. None = tidak diketahui."""
    return min(max(dibuat, str(dicatat or "")), now_iso()) if dibuat else dibuat


def sebab_tidak_dihitung(session: Dict[str, Any]) -> str:
    """Kalimat untuk yang masih memindai opname yang sudah tidak dihitung, atau "" bila opnamenya masih dihitung."""
    if session.get("status") == "open":
        return ""
    if session.get("dibatalkan"):
        alasan = str(session.get("rejection_reason") or "").strip().rstrip(".")
        return (f"Opname ini sudah dibatalkan {session.get('rejected_by') or 'orang lain'}{': ' + alasan if alasan else ''}. Pindaian ini tidak dipakai. "
                "Bila rollnya masih harus dihitung, minta Admin Gudang membuat opname baru.")
    return "Opname ini sudah dikirim atau diputus, jadi pindaian ini tidak dipakai. Bila rollnya harus dihitung lagi, minta opnamenya dibuka kembali."


def di_sini(roll: Optional[Dict[str, Any]], warehouse_id: str) -> bool:
    """Roll ini menurut catatan ada di gudang itu dan bisa dihitung."""
    r = roll or {}
    return r.get("status") in PHYSICAL_ROLL_STATUSES and r.get("warehouse_id") == warehouse_id and float(r.get("length_remaining") or 0) > EPS and not r.get("repair_open")


_KELUAR = {
    "delivered": ("sudah dikirim", "Bila barangnya kembali, catat lewat retur. Bila tidak jadi berangkat, batalkan surat jalannya."),
    "in_transit_transfer": ("sedang dalam perjalanan pindah gudang", "Terima dulu di Pindah Gudang."),
    "in_transit_intercompany": ("sedang dalam perjalanan antar-PT", "Terima dulu di dokumen antar-PT itu."),
    "in_transit_sales": ("sedang dalam perjalanan ke pelanggan", "Batalkan surat jalannya bila barangnya tidak jadi berangkat."),
    "in_transit_inbound": ("masih dalam perjalanan dari pemasok", "Tutup dulu penerimaannya di Kedatangan."),
    "receiving": ("masih dihitung di Kedatangan", "Tutup dulu penerimaannya di Kedatangan."),
    "subcon": ("sedang di mitra makloon", "Terima atau kembalikan bahannya di order makloon itu."),
    "returned_supplier": ("sudah dikembalikan ke pemasok", "Bila pemasok menolaknya, catat kembalinya di dokumen returnya."),
    "consumed": ("sudah habis dipakai", "Minta Admin Gudang mencatat sisanya lewat Barang Masuk Manual."),
    "damaged": ("sudah dibuang atau rusak", "Minta Admin Gudang memeriksa dokumennya."),
}


async def _surat_jalan(roll_id: str) -> str:
    s = await db.shipments.find_one({"rolls.roll_id": roll_id, "status": {"$ne": "cancelled"}}, {"_id": 0, "shipment_no": 1}, sort=[("created_at", -1)])
    return str((s or {}).get("shipment_no") or "")


async def sebab_tercatat_keluar(roll: Dict[str, Any]) -> str:
    """Ketemu di rak, tetapi catatannya bilang sudah pergi. Opname tidak menghidupkannya sendiri: dokumennya yang harus dibetulkan."""
    st = "perbaikan" if roll.get("repair_open") else roll.get("status") or ""
    if st == "perbaikan":
        from services import pemegang_roll
        return (await pemegang_roll.kalimat([roll])).get(roll["id"], "")
    apa, jalan = _KELUAR.get(st, ("tidak ada di stok gudang", "Minta Admin Gudang memeriksa dokumennya."))
    sj = await _surat_jalan(roll["id"]) if st == "delivered" else ""
    return f"Roll {roll.get('roll_no') or roll['id']} tercatat {apa}{f' ({sj})' if sj else ''}, jadi stoknya belum diubah. {jalan}"


async def keluar_sesudah_dihitung(roll: Dict[str, Any], warehouse_id: str) -> str:
    """Kalimat untuk roll yang pergi sesudah dihitung; "" bila rollnya masih di gudang itu (berubah karena sebab lain → dihitung lagi)."""
    if not roll or di_sini(roll, warehouse_id):
        return ""
    st = "perbaikan" if roll.get("repair_open") else roll.get("status") or ""
    sj = await _surat_jalan(roll["id"]) if st == "delivered" else ""
    apa = "sedang diperbaiki" if st == "perbaikan" else "sudah di gudang lain" if st in PHYSICAL_ROLL_STATUSES and roll.get("warehouse_id") != warehouse_id \
        else _KELUAR.get(st, ("tidak ada lagi di stok", ""))[0]
    return f"Sesudah dihitung, roll ini {apa}{f' ({sj})' if sj else ''}. Hitungannya dilewati dan stoknya tidak diubah."


async def sebab_ukuran_tertahan(roll: Dict[str, Any], ukuran: float) -> str:
    """Kenapa panjang roll ini tidak boleh diubah opname; "" = boleh. Pesanan, retur, pindah gudang, dan pengajuan hapus memegang jumlahnya: mengubahnya
    di sini membuat dokumen itu menjanjikan kain yang tidak ada. Yang baru sebagian dipesan boleh berubah selama bagian pesanannya masih utuh."""
    from services import pemegang_roll
    dijanjikan = float(roll.get("length_reserved") or 0)
    cukup = dijanjikan <= float(ukuran) + EPS
    r = {**roll, "length_reservations": []} if cukup else roll
    sebab = (await pemegang_roll.kalimat([r], abaikan=("tahanan", "qc_datang", "sisihan", "rak"))).get(roll["id"], "")
    if not sebab and roll.get("status") in ("reserved", "committed", "picked", "packed"):      # data lama tanpa rujukan pesanannya
        sebab = f"Roll {roll.get('roll_no') or roll['id']} sudah dipesan. Lepas dari pesanannya dulu."
    return sebab


async def kabari_sales(roll: Dict[str, Any], ukuran: Optional[float], session: Dict[str, Any]) -> None:
    """Sales yang pesanannya memegang roll ini tahu hasil hitungnya. `ukuran` None = tidak ketemu. Gagal mengabari tidak menggagalkan opnamenya."""
    from services.roll_ditolak_pesanan import kabari_beda_ukuran
    try:
        await kabari_beda_ukuran(roll, ukuran, session)
    except Exception:  # noqa: BLE001
        logger.exception("[opname] sales pemakai roll %s belum dikabari", roll.get("roll_no"))


async def sedang_dihitung(roll_ids: Iterable[str]) -> Dict[str, str]:
    """PG-1328 — {id roll: nama opnamenya} untuk roll yang sudah dihitung di opname yang belum diputus. Mengubahnya sekarang membuatnya diminta dihitung lagi."""
    from services.isi_opname import roll_terhitung
    ids = [r for r in dict.fromkeys(roll_ids) if r]
    return await roll_terhitung(ids) if ids else {}


def selisih_barang(session: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Selisih tiap barang di opname lama per barang yang penerapannya harus dituntaskan (yang baru dihitung per roll: kosong). Barang yang masih harus
    dihitung lagi menahannya: hitungan berikutnya per roll."""
    items = session.get("items") or []
    if not session.get("roll_count") and any(i.get("status") != "counted" for i in items):
        raise HTTPException(status_code=409, detail=PER_BARANG_DITUTUP)
    return [{"item_id": i["id"], "product_id": i["product_id"], "sku": i.get("sku", ""), "product_name": i.get("product_name", ""),
             "owner_entity_id": i.get("owner_entity_id", ""), "bin_id": i.get("bin_id") or "", "expected_qty": i.get("expected_qty", 0),
             "actual_qty": i.get("actual_qty", 0), "difference": d} for i in items
            if abs(d := round(float(i.get("actual_qty") or 0) - float(i.get("expected_qty") or 0), 4)) > EPS]


async def pindah_ke_per_roll(session: Dict[str, Any], terbuka: Dict[str, Any]) -> bool:
    """A03 — opname lama yang dihitung per barang dilanjutkan per roll di sesi yang sama: barang yang belum disesuaikan menjadi catatan (`items_lama`), yang
    stoknya sudah disesuaikan tetap di hasilnya. False = sesinya baru saja berubah."""
    from core_utils import now_iso
    from services.opname_per_pt import status_sesuai
    tetap = [i for i in session.get("items") or [] if status_sesuai(i)]
    lama = [i for i in session.get("items") or [] if not status_sesuai(i)]
    if not lama:
        return True
    r = await db.cycle_count_sessions.update_one({**terbuka, "updated_at": session.get("updated_at")}, {
        "$set": {"items": tetap, "discrepancies": [], "updated_at": now_iso()}, "$push": {"items_lama": {"$each": lama}}})
    return r.modified_count == 1
