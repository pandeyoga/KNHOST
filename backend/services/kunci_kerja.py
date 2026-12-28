"""Kunci pekerjaan (G8-B): satu pekerjaan punya SATU identitas = (jenis dokumen, id dokumen, jenis pekerjaan), ditambah gudang
bila pekerjaannya per gudang.

Dipakai semua asal pekerjaan di Kotak Kerja: tugas otomatis, antrean Meja Saya, tugas gudang, meja kerja peran, dan giliran
dari notifikasi. `kotak_kerja_service.satukan` hanya menggabungkan baris yang kuncinya sama. Dokumen yang sama dengan pekerjaan
yang berbeda ("ambil barang" dan "terbitkan faktur") tetap dua baris. Baris tanpa kunci (tugas manual, kabar) tidak pernah
menyembunyikan apa pun. Tahap atau antrean baru yang pekerjaannya sama dengan yang sudah ada dicatat di tabel di bawah.
"""
from __future__ import annotations

from typing import Any, Dict, Iterable, List, NamedTuple, Optional, Tuple

import doc_status_registry as kamus

SETUJUI, PENUHI, KONFIRMASI, AMBIL, KIRIM, FAKTUR = "setujui", "penuhi_stok", "konfirmasi", "ambil", "kirim", "faktur"
TERIMA, TINDAK, TAGIHAN, PERIKSA, PUTUS_PERIKSA = "terima", "tindak_lanjut", "cocokkan_tagihan", "periksa", "putus_periksa"
PUTUSKAN, UANG, ULANG, KABARI, TAGIH, TAHU_BATAL = "putuskan", "proses_uang", "ulang", "kabari", "tagih", "tahu_batal"
ISI_HARGA = "isi_harga"


class Kunci(NamedTuple):
    jenis: str
    id: str
    pekerjaan: str
    gudang: str = ""


#: Status dokumen → pekerjaan yang ditunggunya (giliran dari notifikasi dan aturan tugas "Status dokumen").
STATUS: Dict[Tuple[str, str], str] = {
    ("sales_order", "waiting_approval"): SETUJUI, ("sales_order", "waiting_stock"): PENUHI, ("sales_order", "approved"): KONFIRMASI,
    ("sales_order", "confirmed"): AMBIL, ("sales_order", "picked"): KIRIM, ("sales_order", "partially_shipped"): KIRIM,
    ("sales_order", "shipped"): FAKTUR, ("sales_order", "cancelled"): TAHU_BATAL,
    ("purchase_order", "waiting_approval"): SETUJUI, ("purchase_order", "pending"): TERIMA, ("purchase_order", "receiving"): TERIMA,
    ("purchase_order", "partial"): TINDAK, ("purchase_order", "completed"): TAGIHAN,
    ("sales_return", "pending_approval"): SETUJUI, ("sales_return", "approved"): PERIKSA, ("sales_return", "inspecting"): PUTUS_PERIKSA,
    ("sales_return", "inspected"): PUTUSKAN,
    ("purchase_return", "pending_approval"): SETUJUI, ("purchase_return", "approved"): KIRIM,
}
#: Aturan tugas otomatis → pekerjaannya.
ATURAN: Dict[str, str] = {"ambil_barang": AMBIL, "retur_diperiksa": PERIKSA, "labdip_ditolak": ULANG, "perkiraan_mundur": KABARI,
                          "faktur_lewat_tempo": TAGIH}
#: Antrean Meja Saya dan meja kerja peran → pekerjaan barisnya. Tugas gudang dinilai per baris (`_gudang`).
ANTREAN: Dict[str, str] = {
    "so_acc": SETUJUI, "po_acc": SETUJUI, "retur_acc": SETUJUI, "retur_harga": ISI_HARGA, "so_konfirmasi": KONFIRMASI, "so_ditolak": TAHU_BATAL,
    "po_terima": TERIMA, "retur_terima_qc": PERIKSA,
    "perlu_verifikasi": KONFIRMASI, "siap_dikonfirmasi": KONFIRMASI, "menunggu_manajer": SETUJUI, "perlu_dipenuhi": PENUHI,   # Admin Sales
    "siap_faktur_pajak": FAKTUR, "retur_putus_nilai": PUTUSKAN, "retur_qc2_proses_uang": UANG,                                # Keuangan
    "po_bahan": TINDAK,                                                                                                      # MD
    "inbound": TERIMA,                                                                                                       # Gudang
}


def pekerjaan_gudang(t: Dict[str, Any]) -> str:
    """Pekerjaan satu tugas gudang keluar menurut statusnya: masih ada yang diambil, tinggal dikirim, atau belum waktunya ('')."""
    from services.outbound_task_state import EPS
    st = str(t.get("status") or "")
    if st in ("created", "pending", "picking", "escalated"):
        return AMBIL
    if st == "partially_shipped":
        return AMBIL if float(t.get("picked_qty") or 0) < float(t.get("quantity") or 0) - EPS else KIRIM
    return KIRIM if st in ("picked", "packing", "staging", "qc_pending") else ""


def _gudang(r: Dict[str, Any]) -> Optional[Kunci]:
    """Baris tugas gudang (`wms_tasks`): pekerjaannya milik pesanan atau PO-nya."""
    if r.get("po_id"):
        return Kunci("purchase_order", r["po_id"], TERIMA) if r.get("status") in ("created", "receiving") else None
    kerja = r.get("pekerjaan") or pekerjaan_gudang(r)
    return Kunci("sales_order", r["order_id"], kerja, str(r.get("warehouse_id") or "")) if r.get("order_id") and kerja else None


def tugas(t: Dict[str, Any]) -> Optional[Kunci]:
    """Kunci satu tugas (`todo_tasks` atau barisnya). Tugas yang dibuat orang tidak punya kunci."""
    ref, aturan = t.get("doc_ref") or {}, str(t.get("aturan") or "")
    if not aturan or not ref.get("id"):
        return None
    if aturan.startswith("status:"):
        _, jenis, status = aturan.split(":", 2)
        kerja = STATUS.get((jenis, status)) or f"status:{status}"
    else:
        kerja = ATURAN.get(aturan) or aturan
    return Kunci(str(ref.get("type") or ""), str(ref["id"]), kerja, str(t.get("gudang_id") or ""))


def baris(antrean: str, r: Dict[str, Any]) -> Optional[Kunci]:
    """Kunci satu baris antrean, atau `None` bila pekerjaannya tidak bisa juga datang dari tempat lain."""
    jenis, rid = str(r.get("ref_type") or ""), str(r.get("ref_id") or "")
    if antrean == "tugas_saya":
        return tugas(r)
    if antrean in ("tugas_wms", "outbound"):
        return _gudang(r)
    if antrean == "giliran_saya":
        status = str(r.get("status") or "")
        if jenis == "sales_return" and r.get("alur") == "qc2" and status == "approved":
            kerja = UANG
        elif jenis == "purchase_return" and r.get("alur") == ISI_HARGA:   # PP-07 — tahapnya sama, pekerjaannya mengisi harga dulu
            kerja = ISI_HARGA
        else:
            kerja = STATUS.get((jenis, status)) or (f"status:{status}" if jenis in kamus.JENIS and status else "")
    else:
        kerja = ANTREAN.get(antrean) or ""
    if antrean == "po_terima":
        jenis = "purchase_order"
    return Kunci(jenis, rid, kerja) if kerja and rid else None


def wakil(antrean: str, r: Dict[str, Any]) -> List[Kunci]:
    """Semua pekerjaan yang diwakili satu baris; yang pertama kuncinya sendiri. Baris retur yang sedang diperiksa mewakili juga
    "selesaikan inspeksi"."""
    k = baris(antrean, r)
    if k and antrean == "retur_terima_qc" and r.get("badge") == "inspecting":
        return [k, k._replace(pekerjaan=PUTUS_PERIKSA)]
    return [k] if k else []


class Kumpulan:
    """Kunci yang sudah diwakili, masing-masing dengan keterangannya. Gudang yang kosong cocok dengan gudang mana pun."""

    def __init__(self, isi: Iterable[Tuple[Optional[Kunci], str]] = ()) -> None:
        self._isi: Dict[Tuple[str, str, str], Dict[str, str]] = {}
        for k, ket in isi:
            self.tambah(k, ket)

    def tambah(self, k: Optional[Kunci], ket: str = "") -> None:
        if k:
            self._isi.setdefault(k[:3], {}).setdefault(k.gudang, ket)

    def cari(self, k: Optional[Kunci]) -> Optional[str]:
        """Keterangan kunci yang sama, atau `None` bila belum ada."""
        ada = self._isi.get(k[:3]) if k else None
        if not ada:
            return None
        if not k.gudang:
            return next(iter(ada.values()))
        return ada.get(k.gudang, ada.get(""))

    def __contains__(self, k: Optional[Kunci]) -> bool:
        return self.cari(k) is not None


def id_dokumen(antrean: List[Dict[str, Any]]) -> List[str]:
    """Id dokumen semua baris yang punya kunci."""
    return sorted({k.id for q in antrean for r in q.get("rows") or [] if (k := baris(q["id"], r))})
