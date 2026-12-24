"""ADAPTASI P0 (spec `docs/superpowers/specs/2026-12-20-mode-adaptasi-inventory-design.md` §5 butir 3, §6.1) —
SATU katalog jenis mutasi stok (`inventory_movements.movement_type`).

Dipakai laporan mutasi, riwayat roll (`roll_timeline_service`), dan layar (`GET /api/inventory/movement-types` →
`frontend/src/features/wms/inventory/useMovementTypes.js`). Daftar label lama di `inventoryConstants.jsx` dan
`roll_timeline_service.MOV_LABEL` DIGANTI katalog ini — jangan menulis daftar label jenis mutasi di tempat lain.
Jenis baru WAJIB didaftarkan di sini lebih dulu: `movement_service.record_movement` menolak jenis yang tidak ada, dan
`tests_mem/test_ADP0_katalog_mutasi.py` memeriksa setiap `movement_type` literal di `backend/`.

Arti kolom (B-6 — saldo laporan = stok FISIK di gudang: roll berstatus `roll_state` ber-kind `physical`):
  * `arah` — akibat mutasi terhadap saldo fisik segmen (produk × gudang × PT) tempat mutasi itu ditulis:
      `masuk` menambah, `keluar` mengurangi, `pindah` tidak mengubah jumlah (pindah rak/lokasi, belah roll),
      `non_fisik` hanya pencatatan status/reservasi (roll tetap fisik di gudang yang sama, atau sudah di luar
      gudang — mis. di mitra makloon), `None` = dua arah (koreksi ±): arah dibaca dari tanda qty (`arah_dari`).
  * `fisik` — mutasi ikut saldo fisik. `False` ⇔ `arah == "non_fisik"`.
  * Tanda qty: penulis baru menulis qty BERTANDA (keluar negatif). Sebagian penulis lama menulis qty tanpa tanda
    (mis. `subcon_issue`, `hold`, `return_disposal`, `bs_dihapus`, `repair_loss`, mutasi retur ber-`direction`). Maka
    untuk jenis ber-arah `masuk`/`keluar`, tanda mengikuti ARAH katalog (|qty|); `pindah`/`non_fisik` = 0 terhadap saldo.
    Penulis BARU (`movement_service.record_movement`) wajib bertanda: `masuk` qty ≥ 0, `keluar` qty ≤ 0.
Jenis tak dikenal (data lama) tampil "Mutasi lain (<kode>)", arah menurut tanda qty, dan pembacanya memberi peringatan;
baris tanpa jenis tampil "Mutasi tanpa jenis". `TANPA_PENYARING` = jenis data lama/skrip uji: labelnya tetap terbaca
untuk baris yang sudah ada, tetapi tidak ditawarkan di penyaring jenis layar.
"""
from typing import Any, Dict, Optional, Tuple

M, K, P, N = "masuk", "keluar", "pindah", "non_fisik"


def _j(label: str, arah: Optional[str]) -> Dict[str, Any]:
    return {"label": label, "arah": arah, "fisik": arah != N}


#: kode → {label, arah, fisik}. Urutan = kelompok bisnis (tampilan penyaring diurutkan menurut label).
MOVEMENT_TYPES: Dict[str, Dict[str, Any]] = {
    # ── Stok masuk ────────────────────────────────────────────────────────────────────────────────────────────
    "initial_stock": _j("Stok Awal", M),
    "initial_registration": _j("Pendaftaran Awal", M),
    "inbound_receiving": _j("Penerimaan Barang", M),
    "manual_inbound": _j("Penerimaan Manual (Tugas Gudang)", M),
    "manual_receipt": _j("Barang Masuk Manual", M),                       # ADAPTASI (BMM)
    "production_output": _j("Hasil Produksi", M),
    "subcon_receipt": _j("Terima dari Makloon", M),
    "subcon_receipt_byproduct": _j("Sisa/Hasil Samping Makloon", M),
    "bs_karung": _j("Karung BS Masuk", M),
    # create_inbound_roll(acquired_via=…) dari skrip POC lama (`backend/test_*_poc.py`, gate POC FASE D)
    "initial": _j("Stok Awal (skrip lama)", M),
    "poc_seed": _j("Data Uji POC", M),
    # ── Stok keluar ───────────────────────────────────────────────────────────────────────────────────────────
    "outbound_ship": _j("Pengiriman Keluar", K),
    "outbound_ship_cancelled": _j("Pengiriman Dibatalkan", M),            # G4-A — surat jalan batal, barang kembali
    "outbound_dispatch": _j("Pengiriman Keluar (data lama)", K),          # hanya seed lama
    "manual_issue": _j("Barang Keluar Manual", K),                        # ADAPTASI (BKM)
    "sample_issue": _j("Ambil Bahan Sample (R&D)", K),
    "production_consume": _j("Konsumsi Produksi", K),
    "production_consume_reversal": _j("Pembalikan Konsumsi Produksi", M),
    "subcon_issue": _j("Kirim ke Makloon", K),
    "subcon_issue_rollback": _j("Batal Kirim ke Makloon", M),
    "subcon_return_cancel": _j("Bahan Kembali dari Makloon", M),
    # di mitra makloon: roll sudah di luar saldo gudang sejak dikirim
    "subcon_consume": _j("Konsumsi Makloon", N),
    "subcon_loss": _j("Susut di Makloon", N),
    "subcon_split": _j("Pecah Roll di Makloon", N),
    "mdq_cut": _j("Potong Sample MD Quality", K),
    "cut_waste": _j("Susut Potong", K),
    "bs_dihapus": _j("Penghapusan Barang BS", K),
    "bs_jadi_kiloan": _j("Turun ke BS Kiloan", K),
    # ── Pindah gudang / PT / rak ──────────────────────────────────────────────────────────────────────────────
    "transfer_out": _j("Transfer Keluar", K),
    "transfer_in": _j("Transfer Masuk", M),
    "transfer_cancelled": _j("Transfer Dibatalkan", M),
    "putaway_transfer_out": _j("Keluar Gudang (Perintah Simpan)", K),
    "putaway_transfer_in": _j("Masuk Gudang (Perintah Simpan)", M),
    "ownership_transfer_out": _j("Alih Kepemilikan Keluar", K),
    "ownership_transfer_in": _j("Alih Kepemilikan Masuk", M),
    "putaway": _j("Penempatan Rak", P),                                   # B-7: juga pindah rak
    "roll_cut": _j("Potong Roll", P),
    "sample_cut": _j("Potong Sample", P),
    # ── Opname & koreksi ──────────────────────────────────────────────────────────────────────────────────────
    "cycle_count_adjustment": _j("Penyesuaian Stock Opname", None),
    "cycle_count_adjust": _j("Penyesuaian Stock Opname (data lama)", None),
    "cycle_count_found": _j("Opname: Roll Ditemukan", M),
    "cycle_count_write_off": _j("Opname: Roll Dihapus", K),
    "cycle_count_relocation": _j("Opname: Pindah Lokasi", P),
    "roll_correction": _j("Koreksi Data Roll", None),                     # ADAPTASI (±/0)
    # KODE Task 7 (P-13; ruling pengendali 22 Des: pasangan ± diterima) — ganti grade roll = pindah varian: SATU
    # peristiwa ditulis SEPASANG baris (−qty produk lama, +qty produk baru, id `mov_<op>_keluar|masuk`, dokumen sama,
    # `qty_rolls` −1/+1). Barang tidak bergerak; saldo PER PRODUK yang berpindah (pola alih kepemilikan) sehingga
    # pemeriksaan diri laporan mutasi (`SELISIH_BUKU`) tetap cocok dengan roll. Laporan Mutasi TIDAK menghitungnya
    # sebagai masuk/keluar gudang: kolom tersendiri `ganti_varian` (Σ satu gudang = 0), baris rincian bertanda
    # `ganti_varian` ("pindah varian grade — stok gudang tetap") — `movement_report_service.GANTI_VARIAN`.
    "ganti_varian_grade": _j("Ganti Varian Grade", None),
    # ── QC & mutu (status di dalam gudang) ────────────────────────────────────────────────────────────────────
    "qc_accept": _j("Diterima QC", N),
    "qc_reject_damaged": _j("Ditolak QC (Rusak)", N),
    "qc_reject_return": _j("Ditolak QC (Retur Supplier)", K),
    "hold": _j("Tahan Stok", N),
    "hold_release": _j("Lepas Tahanan", N),
    "hold_rollback": _j("Batal Tahan Stok", N),
    "wip_start": _j("Mulai WIP", N),
    "wip_complete": _j("WIP Selesai", N),
    "wip_start_rollback": _j("Batal Mulai WIP", N),
    # bawaan `stock_bucket_service.*(movement_type="bucket_move")` (hari ini semua pemanggil menyebut jenisnya sendiri)
    "bucket_move": _j("Pindah Ember Stok", N),
    "bucket_move_rollback": _j("Batal Pindah Ember Stok", N),
    "repair_send": _j("Kirim Perbaikan", N),
    "repair_cancel": _j("Perbaikan Dibatalkan", N),
    "repair_loss": _j("Susut Perbaikan", K),
    "repair_receive": _j("Terima Hasil Perbaikan", N),
    # G1-I — celup ulang ke barang lain: keluar dari barang asal, masuk ke barang tujuan (susutnya `repair_loss`)
    "repair_ganti_keluar": _j("Celup Ulang Jadi Barang Lain", K),
    "repair_ganti_masuk": _j("Hasil Celup Ulang dari Barang Lain", M),
    # ── Retur ─────────────────────────────────────────────────────────────────────────────────────────────────
    "return_out": _j("Retur Keluar", K),
    "return_out_reversal": _j("Pembalikan Retur", M),
    # G1-I (X1-10) — barang yang ditolak pemasok kembali: roll tetap stok fisik (karantina) selama di pemasok dan
    # pengirimannya tidak menulis mutasi keluar → kembalinya hanya catatan. Pindah gudang = pasangan transfer.
    "goods_back": _j("Barang Kembali", N),
    "qc_return_rejected_back": _j("Retur Beli Ditolak, Kembali ke Gudang", M),
    "return_quarantine_in": _j("Retur Masuk Karantina", M),
    "return_quarantine_out": _j("Karantina Retur Dikirim", K),
    "return_qc_adjust": _j("Koreksi Qty QC Retur", None),
    "return_reversal_out": _j("Pembalikan Retur Jual", K),
    "quarantine_release": _j("Lepas Karantina", N),
    "quarantine_scrap": _j("Karantina Dimusnahkan", N),
    "writeoff_reversal": _j("Pembalikan Penghapusan", N),
    "return_disposal": _j("Barang Retur Dibuang", K),
    "return_cutloss_intake": _j("Roll Cutloss Masuk Gudang", M),
    "cutloss_return_customer": _j("Potongan Cutloss Dikirim Balik", K),
    # ── Reservasi (bukan perubahan fisik) ─────────────────────────────────────────────────────────────────────
    "reservation": _j("Reservasi", N),
    "release_reservation": _j("Lepas Reservasi", N),
}


#: Jenis data lama / skrip uji yang TIDAK ditawarkan di penyaring jenis layar (`tampil_filter: False` di API); label
#: tetap terbaca untuk baris yang sudah tersimpan.
TANPA_PENYARING = frozenset({"outbound_dispatch", "cycle_count_adjust", "initial", "poc_seed"})


def info(code: Optional[str]) -> Dict[str, Any]:
    """Data katalog satu jenis + `dikenal`. Jenis tak dikenal → label "Mutasi lain (<kode>)", arah `None`, fisik;
    jenis kosong → "Mutasi tanpa jenis"."""
    hit = MOVEMENT_TYPES.get(code or "")
    if hit:
        return {**hit, "dikenal": True}
    label = f"Mutasi lain ({code})" if code else "Mutasi tanpa jenis"
    return {"label": label, "arah": None, "fisik": True, "dikenal": False}


def arah_dari(mov: Dict[str, Any]) -> str:
    """Arah satu baris mutasi: arah katalog; bila `None` (jenis ± atau tak dikenal) → `direction` lama
    (`in`/`out`, dipakai penulis yang menulis qty tanpa tanda) → tanda qty (>0 masuk, <0 keluar, 0 pindah)."""
    arah = info(mov.get("movement_type") or mov.get("type") or "")["arah"]
    if arah:
        return arah
    d = str(mov.get("direction") or "").lower()
    if d in ("in", "out"):
        return M if d == "in" else K
    try:
        q = float(mov.get("quantity") or 0)
    except (TypeError, ValueError):
        q = 0.0
    return M if q > 0 else K if q < 0 else P


def status_fisik() -> Tuple[str, ...]:
    """Status roll yang dihitung saldo fisik gudang (B-6): `roll_state.STATUSES` ber-kind `physical`."""
    from services.roll_state import STATUSES
    return tuple(s for s, v in STATUSES.items() if v["kind"] == "physical")
