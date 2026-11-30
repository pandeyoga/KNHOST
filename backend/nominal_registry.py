"""G3-C (permintaan pemilik 29 Nov; keputusan M36–M42) — REGISTRI SATU SUMBER visibilitas nominal (data murni).

KENAPA BERKAS INI ADA
=====================
Pemilik: "ada admin sales yang tidak boleh melihat berapa nominal harga dari SO … yang tidak bisa dilihat hanya
nominalnya saja, list atau kolom di fiturnya tidak perlu dihapus, misal hanya dibintangi … masuk dalam custom hak akses
dan role". Sebelum berkas ini ada EMPAT mekanisme penyembunyian yang terpisah dan semuanya MEMBUANG angka
(`core_utils.strip_cost_fields`, middleware `field_visibility`, middleware biaya Pesanan Khusus, kartu pelanggan K-18) —
tidak satu pun untuk harga jual (audit `docs/audit/permintaan-pemilik-2026-11-29/07_visibilitas_nominal.md` §1).

Di sini SATU tempat yang menjawab "angka mana milik kelompok nominal mana": katalog kelompok, sumber pemberian awal,
kunci uang per jenis data, jalur API → jenis, antrean meja → kelompok, jenis cetak → kelompok, dataset ekspor →
kelompok, metrik Tanya KN → kelompok. Pelaksananya `services/nominal.py` (redaktor) dan `services/redaksi_respons.py`
(satu middleware respons). Mekanisme lama membaca kuncinya dari sini (12-NM-07: disatukan, bukan ditambah keempat).

Aturan kelompok:
* Satu kelompok = satu izin positif `nominal.<kelompok>` ("boleh melihat"), mengikuti preseden
  `field_visibility.grade|lot|origin`. Wewenang hanya dari izin, tidak pernah dari nama peran (`02_STANDAR.md` §3).
* Hanya kelompok berstatus `aktif` yang punya izin — izin yang tidak diperiksa server tidak boleh ada (`02_STANDAR.md`
  §3.2, §4 L5; penjaga INV-PERM-01). Kelompok `rencana` sudah memetakan isiannya (paket berikut "terdaftar sejak lahir");
  izinnya lahir bersama penegakannya (program induk G9-A, langkah 16).
* Pemberian awal = siapa yang HARI INI sudah melihat angka itu (`SUMBER`): hari pertama tidak ada yang berubah (M40).
* Angka dalam satu rantai disamarkan bersama (M36 d): total ÷ qty membuka harga, jadi total, DPP, PPN, sisa, bayar,
  nilai persetujuan, dan teks "Rp …" di dokumen penjualan ikut kelompok harga jual.

Berkas ini TIDAK mengimpor `db`, `permissions_config`, atau layanan apa pun selain tabel antrean meja (data murni).
"""
from __future__ import annotations

from typing import Any, Dict, List, Mapping, Optional, Sequence, Tuple

from services.desk_queue_access import QUEUE_PERMISSIONS as _ANTREAN_IZIN

Pasangan = Tuple[str, str]
Alternatif = Tuple[Pasangan, ...]

#: Sumber daya izin.
SUMBER_DAYA = "nominal"
#: Penanda pengganti angka (bukan `null`: `formatCurrency(null)` di layar menulis "Rp 0", angka palsu — audit 07 §1.6).
MASK = "••••"
#: Teks pengganti Rupiah di kalimat (alasan persetujuan, subjudul meja, catatan).
MASK_RP = "Rp ••••"
#: Header respons yang menyebut kelompok yang disamarkan (untuk layar dan uji).
HEADER = "X-KN-Nominal-Hidden"
#: Kunci penanda di objek akar respons/dokumen yang disamarkan.
FLAG = "_nominal_hidden"

# ─── Katalog kelompok ──────────────────────────────────────────────────────────────────────────────────────────────
#: Urutan = urutan tampil di editor peran. `status`: `aktif` (izin ada & ditegakkan) · `rencana` (isian terpetakan,
#: izin lahir bersama penegakannya). Label ≤ 45 huruf, bahasa sehari-hari.
KELOMPOK: Dict[str, Dict[str, str]] = {
    "harga_jual": {"label": "Lihat harga jual & nilai penjualan", "status": "aktif",
                   "isi": "Pesanan penjualan, sample, harga khusus, meja, pelacak, beranda/KPI penjualan, cetak, WA, "
                          "ekspor dan Tanya KN; total, DPP, PPN, sisa tagihan, pembayaran dan nilai persetujuan per "
                          "pesanan ikut (satu rantai). Katalog, daftar harga, harga pelanggan, keranjang dan POS belum "
                          "(menunggu keputusan pemilik M38)."},
    "harga_pokok": {"label": "Lihat HPP, biaya, nilai stok & margin", "status": "aktif",
                    "isi": "Syarat tambahan untuk izin biaya yang sudah ada (HPP & margin produk, biaya Pesanan "
                           "Khusus, margin & nilai stok di Tanya KN, margin insentif; keputusan M41 b), nilai stok, "
                           "nilai barang di mitra makloon."},
    "harga_beli": {"label": "Lihat harga & nilai pembelian", "status": "rencana",
                   "isi": "PO, harga & kontrak pemasok, GR/IR, biaya masuk."},
    "piutang": {"label": "Lihat piutang & uang masuk pelanggan", "status": "rencana",
                "isi": "Kwitansi, umur piutang, rekening koran, plafon, denda."},
    "hutang": {"label": "Lihat hutang & pembayaran pemasok", "status": "rencana",
               "isi": "Tagihan pemasok, kontrabon, pembayaran."},
    "komisi_gaji": {"label": "Lihat komisi, insentif & gaji", "status": "rencana",
                    "isi": "Insentif, tarif komisi, penggajian."},
    "laporan_keuangan": {"label": "Lihat angka laporan keuangan & KPI", "status": "rencana",
                         "isi": "Laporan keuangan, buku besar, setor pajak, KPI keuangan."},
    "kas_bank": {"label": "Lihat saldo kas & bank", "status": "rencana",
                 "isi": "Saldo kasir & kas kecil, opname, Pindah Dana, uang muka karyawan (keputusan M41 a)."},
}
AKTIF: Tuple[str, ...] = tuple(k for k, v in KELOMPOK.items() if v["status"] == "aktif")
#: Tanda "menunggu keputusan pemilik": isian terdaftar tetapi TIDAK disamarkan sampai pemilik memutus.
MENUNGGU_M38 = "menunggu M38 (harga katalog/daftar harga/keranjang/POS belum diputus)"

# ─── Sumber pemberian awal (siapa yang hari ini melihat angka itu) ──────────────────────────────────────────────────
#: Antrean meja → kelompok nominal nilainya. Kunci = (meja, id antrean); meja = kunci `desk_queue_access.QUEUE_PERMISSIONS`
#: atau `md` / `warehouse_admin` (meja berpintu tunggal). Nilai = tuple kelompok (disamarkan bila SALAH SATU tersembunyi;
#: rantai M36 d) · `None` = antrean tanpa nominal (jumlah/qty). Baris campuran memakai `ANTREAN_PER_REF` di bawah.
ANTREAN: Dict[Tuple[str, str], Optional[Tuple[str, ...]]] = {
    # Meja Admin Sales — nilai = total pesanan / retur / Pesanan Khusus (harga jual)
    ("sales_admin", "perlu_verifikasi"): ("harga_jual",),
    ("sales_admin", "siap_dikonfirmasi"): ("harga_jual",),
    ("sales_admin", "menunggu_manajer"): ("harga_jual",),
    ("sales_admin", "harga_ditolak"): ("harga_jual",),
    ("sales_admin", "perlu_dipenuhi"): None,                     # qty kurang
    ("sales_admin", "siap_cetak_dokumen"): ("harga_jual",),
    ("sales_admin", "jatuh_tempo"): ("harga_jual", "piutang"),   # sisa tagihan per pesanan (M36 d)
    ("sales_admin", "pelanggan_tanpa_sales"): None,              # qty
    ("sales_admin", "retur"): ("harga_jual",),
    ("sales_admin", "retur_tukar"): ("harga_jual",),
    ("sales_admin", "permintaan_internal"): ("harga_jual",),     # nilai pesanan asal permintaan
    ("sales_admin", "od_acc_pelanggan"): ("harga_jual",),
    ("sales_admin", "od_kunci_harga"): ("harga_jual",),
    ("sales_admin", "od_siap_kirim"): ("harga_jual",),
    # Meja Keuangan — rantai pesanan (sisa, bayar, kode bayar, DP) = harga jual + piutang (M36 d)
    ("finance", "uang_masuk"): ("harga_jual", "piutang"),
    ("finance", "bayar_sebelum_kirim"): ("harga_jual", "piutang"),
    ("finance", "lapor_bayar"): ("harga_jual", "piutang"),
    ("finance", "mutasi_berkode"): ("harga_jual", "piutang", "kas_bank"),
    ("finance", "selisih_bayar"): ("harga_jual", "piutang"),
    ("finance", "siap_faktur_pajak"): ("harga_jual",),
    ("finance", "nota_batal_item"): ("harga_jual",),
    ("finance", "hutang_jatuh_tempo"): ("hutang",),
    ("finance", "denda_draft"): ("piutang",),
    ("finance", "jatuh_tempo"): ("harga_jual", "piutang"),
    ("finance", "sample_acc_bayar"): ("harga_jual",),
    ("finance", "retur_putus_nilai"): ("harga_jual",),
    ("finance", "opname_kas_jatuh_tempo"): ("kas_bank",),
    ("finance", "lpj_uang_muka_lewat_tenggat"): ("kas_bank",),
    ("finance", "uang_muka_belum_kirim"): ("harga_jual", "piutang"),
    # Meja Saya
    ("me", "giliran_saya"): None,
    ("me", "so_acc"): ("harga_jual",), ("me", "po_acc"): ("harga_beli",),
    ("me", "retur_acc"): ("harga_jual", "harga_beli"),           # campuran — per baris lewat ANTREAN_PER_REF
    ("me", "harga_khusus"): ("harga_jual",),
    ("me", "so_menunggu"): ("harga_jual",), ("me", "so_konfirmasi"): ("harga_jual",),
    ("me", "so_ditolak"): ("harga_jual",), ("me", "sampel_saya"): None,
    ("me", "tugas_wms"): None, ("me", "po_terima"): ("harga_beli",), ("me", "sampel_potong"): None,
    ("me", "retur_terima_qc"): None, ("me", "desain_saya"): None, ("me", "desain_bebas"): None,
    ("me", "kiriman"): None, ("me", "eskalasi_keputusan"): None,
    # Meja MD (`/api/md/desk`, pintu `design_request.view`)
    ("md", "desain"): None, ("md", "sample"): None, ("md", "od_pemenuhan"): None, ("md", "acuan"): None,
    ("md", "pr"): ("harga_beli",), ("md", "po_bahan"): ("harga_beli",),
    ("md", "makloon_jalan"): ("harga_beli",), ("md", "makloon_faktur"): ("harga_beli", "hutang"),
    # Meja Admin Gudang (`/api/warehouse-admin/desk`, pintu `wms.view`)
    ("warehouse_admin", "sj_belum_diangkut"): None, ("warehouse_admin", "outbound"): None,
    ("warehouse_admin", "inbound"): ("harga_beli",), ("warehouse_admin", "qc_pesanan"): None,
    ("warehouse_admin", "spk"): None, ("warehouse_admin", "persetujuan_gudang"): None,
    ("warehouse_admin", "logistik"): None,
    # Meja Sample (`/api/sample-orders/desk`, pintu `sample_order.view`)
    ("sample", "bayar_sampel"): ("harga_jual",), ("sample", "siap_gudang"): None, ("sample", "di_gudang"): None,
    ("sample", "kirim_ambil"): None, ("sample", "selesai"): None,
}
#: Antrean campuran: kelompok per `ref_type` baris (retur jual = harga jual, retur beli = harga beli; 12-NM-01).
ANTREAN_PER_REF: Dict[Tuple[str, str], Dict[str, Tuple[str, ...]]] = {
    ("me", "retur_acc"): {"sales_return": ("harga_jual",), "purchase_return": ("harga_beli",)},
}
#: Pintu meja berpintu tunggal (bukan tabel `desk_queue_access`) — dipakai `SUMBER`.
PINTU_MEJA: Dict[str, List[Alternatif]] = {
    "md": [(("design_request", "view"),)], "warehouse_admin": [(("wms", "view"),)],
    "sample": [(("sample_order", "view"),)],
}


def _alternatif_antrean(meja: str, qid: str) -> List[Alternatif]:
    return list((_ANTREAN_IZIN.get(meja) or {}).get(qid) or PINTU_MEJA.get(meja) or [])


#: Kelompok → alternatif pasangan izin (semua pasangan satu alternatif wajib) yang HARI INI membuka angka kelompok itu.
#: Dipakai preset bawaan (`permissions_config` blok G3-C) dan migrasi sekali jalan (`custom_role_service.
#: migrate_nominal_permission`). Uji `test_G3C_T1` memeriksa setiap jalur & antrean terdaftar tercakup di sini.
SUMBER: Dict[str, List[Alternatif]] = {
    "harga_jual": [
        (("order", "view"),),            # /sales-orders*, /dashboard orders[], /desks/so-tracker, /sales/kpi …
        (("sample_order", "view"),),     # /sample-orders*
        (("price_approval", "view"),),   # /price-approvals*
        (("customer", "view"),),         # /customers/{id}/360 riwayat pesanan & harga khusus
        (("sales_force", "view"),),      # /sales/leaderboard
        (("manager_home", "view"),),     # /home/manager · /home/admin (KPI penjualan)
    ],
    # Izin biaya lama yang mendapat syarat tambahan "harga pokok" (M41 b) + layar yang sudah memakai `costing.view`.
    "harga_pokok": [(("costing", "view"),), (("od_pricing", "view_cost"),), (("ai", "view_margin"),),
                    (("ai", "view_stock_value"),), (("incentive", "view_margin"),)],
}
for (_meja, _qid), _kel in ANTREAN.items():
    if _kel and "harga_jual" in _kel:
        for _alt in _alternatif_antrean(_meja, _qid):
            if _alt and _alt not in SUMBER["harga_jual"]:
                SUMBER["harga_jual"].append(_alt)
del _meja, _qid, _kel


def _pegang(perms: Mapping[str, Any], res: str, act: str) -> bool:
    acts = (perms or {}).get(res) or []
    return act in acts or "*" in acts


def sumber_terpenuhi(perms: Mapping[str, Any], kelompok: str) -> bool:
    """Peran berizin `perms` HARI INI melihat angka kelompok ini (salah satu alternatif sumber dipenuhi)?"""
    return any(all(_pegang(perms, r, a) for r, a in alt) for alt in SUMBER.get(kelompok) or [])


def kelompok_awal(perms: Mapping[str, Any]) -> Tuple[str, ...]:
    """Aksi `nominal.*` pemberian awal untuk peran berizin `perms` (= kelompok yang sumbernya dipenuhi)."""
    return tuple(k for k in AKTIF if sumber_terpenuhi(perms, k))
