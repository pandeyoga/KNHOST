"""Kelompok antrean Meja Peran (U13): apa akibatnya bila pekerjaan ini tidak dikerjakan. SATU tempat, dipakai server dan layar.

Keputusan pemilik U13 (28 Des 2026): yang menahan barang keluar tampil lebih dulu, lalu yang menahan uang, lalu sisanya; di dalam
tiap kelompok yang paling lama menunggu di atas. Yang bisa diubah pemilik dari layar hanya isi kelompoknya (`desk.antrean_menahan_barang`,
`desk.antrean_menahan_uang`); antrean yang tidak ada di keduanya masuk "Lainnya".

* `ANTREAN` menulis kelompok bawaan dan nama pendek tiap antrean (nama panjangnya tetap di pembangun antreannya).
* `susun` dipanggil router sesudah antreannya jadi: menambah `kelompok` dan `nama_pendek`, lalu mengurutkan. Jumlah dan nilai tidak dihitung ulang.
* `pantau` = pekerjaan pihak lain yang hanya dilihat meja itu (tab Pantau); tidak ikut kelompok dan tidak bisa diatur.
"""
from typing import Any, Dict, List, Sequence, Tuple

BARANG, UANG, LAIN, PANTAU = "barang", "uang", "lain", "pantau"
#: Urutan tampil dan judulnya di daftar antrean.
KELOMPOK: Sequence[Tuple[str, str]] = ((BARANG, "Menahan barang"), (UANG, "Menahan uang"), (LAIN, "Lainnya"))
K_BARANG = "desk.antrean_menahan_barang"
K_UANG = "desk.antrean_menahan_uang"

NAMA_MEJA = {"sales_admin": "Admin Sales", "md": "MD", "warehouse_admin": "Gudang", "sample_admin": "Sample"}

#: meja → antrean → (kelompok bawaan, nama pendek). Urutan baris = urutan bila umurnya sama.
ANTREAN: Dict[str, Dict[str, Tuple[str, str]]] = {
    "sales_admin": {
        "perlu_verifikasi": (BARANG, "Periksa & lepas ke gudang"),
        "siap_dikonfirmasi": (BARANG, "Ditahan, siap dilepas"),
        "perlu_dipenuhi": (BARANG, "Kurang stok"),
        "permintaan_internal": (BARANG, "Permintaan dari sales"),
        "retur_tukar": (BARANG, "Pengganti retur tukar"),
        "od_kunci_harga": (BARANG, "Khusus: kunci harga"),
        "od_acc_pelanggan": (BARANG, "Khusus: jawaban pelanggan"),
        "od_siap_kirim": (BARANG, "Khusus: siapkan kirim"),
        "harga_ditolak": (BARANG, "Harga khusus ditolak"),
        "siap_cetak_dokumen": (UANG, "Cetak dokumen kirim"),
        "jatuh_tempo": (UANG, "Jatuh tempo & pengingat"),
        "retur": (UANG, "Proses dokumen retur"),
        "retur_belum_kembali": (LAIN, "Retur belum kembali"),
        "pelanggan_tanpa_sales": (LAIN, "Pelanggan tanpa sales"),
        "toko_tanpa_belanja": (LAIN, "Toko tanpa belanja"),
        "permintaan_pegang": (LAIN, "Permintaan pegang toko"),
        "verifikasi_toko": (LAIN, "Verifikasi toko"),
        "menunggu_manajer": (PANTAU, "Menunggu manajer"),
    },
    "md": {
        "pr": (BARANG, "Permintaan pembelian"),
        "od_pemenuhan": (BARANG, "Khusus: pilih jalur"),
        "makloon_tanpa_po": (BARANG, "Bahan belum dipesan"),
        "makloon_tenggat": (BARANG, "Makloon lewat tenggat"),
        "acuan": (BARANG, "Inspeksi tanpa acuan"),
        "makloon_faktur": (UANG, "Menunggu faktur mitra"),
        "desain": (LAIN, "Permintaan desain"),
        "sample": (LAIN, "Sample & labdip"),
        "makloon_jalan": (LAIN, "Makloon berjalan"),
        "po_bahan": (LAIN, "PO bahan berjalan"),
    },
    "warehouse_admin": {
        "outbound": (BARANG, "Siapkan barang keluar"),
        "sj_belum_diangkut": (BARANG, "Surat jalan belum diangkut"),
        "qc_pesanan": (BARANG, "Pesanan menunggu QC"),
        "spk": (BARANG, "SPK belum ditugaskan"),
        "inbound": (BARANG, "PO menunggu diterima"),
        "persetujuan_gudang": (BARANG, "Setujui opname & pindah"),
        "logistik": (UANG, "Kiriman belum ditutup"),
        "retur_terima_qc": (UANG, "Retur: terima & periksa"),
        "retur_qc2_menunggu_kiriman": (UANG, "Retur: kirim ke pusat"),
        "retur_qc2_kembalikan": (LAIN, "Retur ditolak, kembalikan"),
    },
    "sample_admin": {
        "siap_gudang": (BARANG, "Teruskan ke gudang"),
        "bayar_sampel": (UANG, "Setujui pembayaran"),
        "di_gudang": (PANTAU, "Dipotong gudang"),
        "kirim_ambil": (PANTAU, "Dikirim atau diambil"),
        "selesai": (PANTAU, "Selesai 7 hari ini"),
    },
}


def kunci(meja: str, qid: str) -> str:
    return f"{meja}.{qid}"


def pilihan() -> List[Dict[str, str]]:
    """Pilihan di Pusat Pengaturan: semua antrean yang bisa dikelompokkan, bernama "Admin Sales: Kurang stok"."""
    return [{"value": kunci(m, q), "label": f"{NAMA_MEJA[m]}: {nama}"}
            for m, isi in ANTREAN.items() for q, (kel, nama) in isi.items() if kel != PANTAU]


def bawaan(kelompok: str) -> List[str]:
    return [kunci(m, q) for m, isi in ANTREAN.items() for q, (kel, _) in isi.items() if kel == kelompok]


async def susun(meja: str, payload: Dict[str, Any]) -> Dict[str, Any]:
    """Tiap antrean mendapat `kelompok` dan `nama_pendek`; urut kelompok (U13), lalu umur tertua, lalu urutan tabel."""
    from services.nilai_pengaturan import nilai
    barang, uang = set(await nilai(K_BARANG, "") or []), set(await nilai(K_UANG, "") or [])
    tabel = ANTREAN.get(meja) or {}
    baris = list(tabel)
    urut = {k: i for i, (k, _) in enumerate(KELOMPOK)}

    def kelompok(qid: str) -> str:
        if (tabel.get(qid) or ("",))[0] == PANTAU:
            return PANTAU
        k = kunci(meja, qid)
        return BARANG if k in barang else UANG if k in uang else LAIN

    antrean = [{**q, "kelompok": kelompok(q["id"]), "nama_pendek": (tabel.get(q["id"]) or ("", q.get("label") or ""))[1]}
               for q in payload.get("queues") or []]
    antrean.sort(key=lambda q: (urut.get(q["kelompok"], len(urut)), -int(q.get("oldest_age_days") or 0),
                                baris.index(q["id"]) if q["id"] in tabel else len(baris)))
    return {**payload, "queues": antrean, "kelompok": [{"id": k, "nama": n} for k, n in KELOMPOK]}
