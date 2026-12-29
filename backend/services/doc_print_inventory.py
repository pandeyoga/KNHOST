"""doc_print_inventory.py — INVENTARIS jenis dokumen bernomor × registri cetak × mesin cetak (G3-D, paket N3-a).

Satu pertanyaan pemilik (N3): "apakah semua dokumen bisa diedit di menu edit dokumen (Desainer PDF)?". Jawabannya tertulis di
sini sebagai DATA yang diuji, bukan catatan yang basi:

* `KIND_PRINT` — jenis nomor (`doc_number_kinds.KINDS`) → jenis cetak di `pdf_resolvers.DOC_REGISTRY` (naskah, kop, tanda tangan,
  tampil/sembunyi diatur di Desainer PDF; O2-1 tahap 1).
* `NOT_PRINTED` — jenis nomor yang BELUM punya jenis cetak, beserta status dan alasan tertulis:
  `tidak_dicetak` (memang bukan dokumen kertas: kode master, nomor internal) atau `ditunda` (akan dicetak; paket/urutan disebut).
* `REGISTRY_TURUNAN` — jenis cetak registri yang BUKAN satu deret nomor sendiri (turunan dokumen lain).
* `OTHER_ENGINES` — cetakan yang memakai mesin selain Desainer PDF (belum dipindah).

`pelanggaran()` dipakai uji penjaga (`tests_mem/test_G3D_inventaris_penjaga.py`): jenis nomor baru tanpa entri di salah satu daftar
memerahkan uji, sehingga dokumen baru tidak lahir tanpa keputusan cetak. `render_markdown()` membangkitkan
`docs/dokumen/INVENTARIS_JENIS_DOKUMEN.md` (uji membandingkan isi berkas dengan hasil bangkitan).
"""
from __future__ import annotations

from typing import Any, Dict, List

#: jenis nomor → jenis cetak registri (Desainer PDF).
KIND_PRINT: Dict[str, str] = {
    # Penjualan
    "so": "sales_order", "sos": "sales_order", "sj": "shipment", "cn": "credit_note", "dn": "credit_note", "cn_retur": "credit_note",
    "sret": "sales_return", "sord": "special_order", "inv": "invoice",
    # Pembelian & produksi
    "po": "purchase_order", "pr": "purchase_requisition", "rfq": "rfq", "pret": "purchase_return",
    "dn_retur_beli": "purchase_return", "vb": "vendor_bill", "vbm": "vendor_bill", "lcv": "landed_cost",
    "mko": "makloon_spk", "msj": "makloon_sj",
    # Keuangan
    "fkt": "tax_invoice", "ar": "ar_receipt", "cb": "contra_bon", "denda": "penalty",
    "je": "journal_entry", "rpb": "payment_plan", "pdn": "fund_transfer",
    "bkk": "cash_voucher_out", "bkm": "cash_voucher_in",   # G5-C (BK-1)
    # Gudang
    "trf": "transfer", "grn": "goods_receipt", "ins": "inspection_spk", "reg": "cycle_count", "lg": "delivery_manifest", "jln": "trip_recap",
    "bkl": "manual_issue",   # ADAPTASI P1b — surat jalan + daftar kemasan Barang Keluar Manual (templat Surat Jalan)
    # Antar-PT, R&D
    "icr": "interco_return", "smp": "md_sample_work_order",
}


def _tdc(alasan: str) -> Dict[str, str]:
    return {"status": "tidak_dicetak", "alasan": alasan, "paket": ""}


def _tunda(alasan: str, paket: str) -> Dict[str, str]:
    return {"status": "ditunda", "alasan": alasan, "paket": paket}


_KODE = "Kode master/identitas (bukan dokumen kertas)."
_RFID = "Nomor internal RFID dekat gerbang (terkunci, H7); label ZPL lewat editor label RFID sendiri."

#: jenis nomor tanpa jenis cetak registri: status + alasan (WAJIB beralasan).
NOT_PRINTED: Dict[str, Dict[str, str]] = {
    # Penjualan
    "amd": _tunda("Amandemen dokumen dikirim ke pelanggan lewat nota kredit/debit yang lahir darinya; naskah amandemen sendiri belum dirancang.", "N3 tahap lanjut"),
    "scr": _tdc("Pemakaian saldo pelanggan: catatan internal, tampil di rekening koran."),
    "cf": _tdc("Masukan pelanggan: catatan internal CRM."),
    "pin": _tdc("Permintaan internal antar-PT: catatan internal; dokumen cetaknya adalah transaksi antar-PT."),
    # RQC-T6 — kiriman retur ke Rancamalang: daftar roll tampil di layar Kiriman (Task 12); naskah manifes belum dirancang.
    "krt": _tunda("Kiriman retur ke Rancamalang (manifes): daftar roll per retur tampil di layar Kiriman; naskah surat "
                  "jalan manifes belum dirancang.", "belum dijadwalkan"),
    # RQC-T9 — draf klaim retur ke pemasok/makloon: rincian tampil di tab Klaim pemasok (Task 13); surat klaim belum ada.
    "krp": _tunda("Klaim retur ke pemasok/makloon: rincian baris & ongkir tampil di layar Klaim pemasok; naskah surat "
                  "klaim ke pemasok/makloon belum dirancang.", "belum dijadwalkan"),
    # Pembelian & produksi
    "sct": _tunda("Kontrak pemasok berisi pasal bebas; butuh rancangan naskah sebelum didaftarkan.", "N3 tahap lanjut"),
    "wo": _tunda("Perintah kerja produksi: belum ada layar produksi yang mencetak (modul manufaktur belum aktif).", "belum dijadwalkan"),
    # Keuangan
    "fpm": _tdc("Faktur pajak masukan: dokumen milik pemasok (dicatat, tidak diterbitkan KN)."),
    "lb": _tdc("Laporan bayar pelanggan: masukan dari pelanggan, bukan dokumen terbit KN."),
    "cash": _tdc("Transaksi kas/bank dicetak sebagai Bukti Kas Keluar/Masuk (jenis nomor bkk/bkm) yang menunjuk satu atau "
                 "beberapa transaksi kas."),
    "slb": _tdc("Keputusan selisih bayar: catatan keputusan internal."),
    "case": _tdc("Kasus keuangan: catatan internal Pusat Kasus."),
    "fa": _tunda("Voucher aset tetap: dicetak auditor; menunggu paket aset tetap.", "AT-1/AT-2 (G3-E, G6-C)"),
    "pd": _tunda("Uang muka karyawan (PD): kas pencairannya dicetak sebagai BKK (G5-C); formulir PD masih dicetak di layar "
                 "(docPrint.js).", "N3 tahap lanjut"),
    "stl": _tunda("Pertanggungjawaban uang muka (LPJ): kas pengembalian/bayar kelebihannya dicetak sebagai BKM/BKK (G5-C); "
                  "lembar LPJ masih dicetak di layar (docPrint.js).", "N3 tahap lanjut"),
    "mcc": _tdc("Biaya kampanye pemasaran: catatan internal."),
    "pkr": _tdc("Pengajuan perubahan profil kredit: alur persetujuan internal."),
    "ttp": _tunda("Titipan tunai sales: tanda terima titipan belum dirancang.", "belum dijadwalkan"),
    "stt": _tunda("Setoran titipan tunai sales: bukti setor belum dirancang.", "belum dijadwalkan"),
    "pkk": _tdc("Pengajuan kas keluar manual: kas yang terbit sesudah disetujui dicetak sebagai BKK (G5-C)."),
    "opk": _tunda("Opname kas: berita acara hitung kas belum dirancang; kas penyesuaiannya dicetak sebagai BKK/BKM.",
                  "belum dijadwalkan"),
    "stp": _tunda("Setor pajak: bukti setor (NTPN) dicetak di paket pajak.", "belum dijadwalkan"),
    "exp": _tdc("Pengeluaran kas kecil: catatan pencatatan; kertasnya Bukti Kas Keluar (BKK) dari transaksi kasnya."),
    "rmb": _tunda("Klaim reimbursement karyawan: formulir klaim belum dirancang; bukti bayar Finance = BKK dari kas bayarnya.",
                  "belum dijadwalkan"),
    # G5-B (E7 + VB-4) — uang muka pemasok: kas keluarnya tercatat sebagai transaksi kas; kertasnya BKK (BK-1, G5-C).
    "ump": _tdc("Uang muka pemasok: catatan persetujuan; kertasnya Bukti Kas Keluar (BKK) dari transaksi kas bayarnya."),
    # Gudang
    "lot": _tdc("Nomor lot: atribut stok; dicetak sebagai label roll, bukan dokumen."),
    "rtn": _tdc("Nomor roll hasil retur: label roll (editor label RFID)."),
    "rpr": _tunda("Perintah perbaikan/celup ulang: lembar kerja belum dirancang.", "belum dijadwalkan"),
    "vhl": _tdc("Catatan pemakaian kendaraan: catatan internal."),
    "cc": _tdc(_RFID),
    "btg": _tdc(_RFID),
    "pa": _tdc(_RFID),
    "pj": _tdc(_RFID),
    "hbs": _tdc("Penghapusan barang BS: catatan persetujuan internal; barangnya dibuang, bukan dikirim."),   # BSK-T10
    # ADAPTASI P1a — Barang Masuk Manual: yang dicetak label RFID tiap roll (sumber cetak `manual_receipt:<id>`).
    "bmm": _tdc("Barang Masuk Manual (mode adaptasi): catatan internal gudang; yang dicetak adalah label RFID tiap roll "
                "(sumber cetak manual_receipt:<id>)."),
    # Antar-PT
    "ic": _tunda("Transaksi antar-PT: faktur antar-PT sudah lewat Faktur Pajak/Retur Antar-PT; lembar transaksi sendiri belum dirancang.", "N3 tahap lanjut"),
    "ics": _tunda("Pelunasan antar-PT: bukti pelunasan belum dirancang.", "N3 tahap lanjut"),
    "icl": _tunda("Pinjaman antar-PT: perjanjian pinjaman belum dirancang.", "N3 tahap lanjut"),
    "icc": _tdc("Tagihan insentif antar-PT: catatan internal grup."),
    # R&D
    "dsr": _tdc("Permintaan desain: catatan alur R&D."),
    "spec": _tunda("Spesifikasi produk R&D: lembar spesifikasi belum dirancang.", "N3 tahap lanjut"),
    # SDM
    "lv": _tdc("Pengajuan cuti: alur persetujuan internal."),
    "ot": _tdc("Pengajuan lembur: alur persetujuan internal."),
    "pay": _tdc("Proses penggajian: rekap internal; cetakannya adalah slip gaji."),
    "slip": _tunda("Slip gaji: dicetak reportlab di `hr_payroll_pdf.py` (mesin lain); ditulis ulang ke Desainer menjadi butir terakhir urutan cetak (O2-3).", "PY-6a (G8-A)"),
    "str": _tdc("Setoran kewajiban gaji (BPJS/PPh 21): dibuktikan dokumen setor instansi."),
    "emp": _tdc(_KODE),
    "lin": _tdc("Lembar insentif: rekap internal."),
    # Master
    "sup": _tdc(_KODE), "mak": _tdc(_KODE), "cust": _tdc(_KODE),
}

#: jenis cetak registri yang bukan deret nomor sendiri (turunan dokumen lain).
REGISTRY_TURUNAN: Dict[str, str] = {
    "quotation": "Penawaran: tampilan pesanan (`sales_orders`) sebelum konfirmasi.",
    "picking_list": "Surat Pengambilan Barang: turunan pesanan.",
    "delivery_note": "Rekap Pengiriman: turunan pesanan (G1-E).",
    "surat_jalan_siap": "Surat Jalan yang dicetak sebelum truknya berangkat: turunan pengiriman, nomornya dipakai surat jalan yang berlaku kemudian.",
    "put_away": "Daftar Put-Away: turunan PO.",
    "po_receipt": "Bukti Terima per PO: turunan PO.",
}

#: cetakan di luar Desainer PDF (belum dipindah). `mesin`: reportlab · desainer-bawaan · window.print · zpl · html-sendiri.
#: Tinjauan akhir G3 (C-1) — setiap mesin menyatakan `nominal` (kelompok `nominal_registry.KELOMPOK`; `None` = tanpa
#: nominal) dan `penjaga` (`PENJAGA_LABEL`): kelompok AKTIF wajib `tersamar` (berkasnya memanggil redaktor nominal),
#: kelompok `rencana` boleh `rencana` (disamarkan saat izinnya lahir, G9-A). Mesin cetak baru tidak lahir tanpa keputusan.
_SEMUA_KELOMPOK = ("harga_jual", "harga_pokok", "harga_beli", "piutang", "hutang", "komisi_gaji", "laporan_keuangan",
                   "kas_bank")
OTHER_ENGINES: List[Dict[str, Any]] = [
    {"nama": "Rekening koran pelanggan", "berkas": "backend/services/customer_statement_service.py", "mesin": "desainer-bawaan",
     "catatan": "Memakai gaya `__default__` saja; cukup didaftarkan ke registri. Tagihan & pembayaran per pesanan = rantai "
     "harga jual (M36 d): tersamar per pembaca (`statement_html(viewer=…)`).",
     "nominal": ("harga_jual", "piutang"), "penjaga": "tersamar"},
    {"nama": "Rekening koran gabungan pelanggan & rekening koran pemasok", "berkas": "backend/services/party_statement_service.py",
     "mesin": "desainer-bawaan",
     "catatan": "G5-A (Kartu Bagian 2): gaya `__default__`. Pelanggan = rantai harga jual × piutang (M36 d), pemasok = hutang; "
     "tersamar per pembaca (`html(st, jenis, viewer=…)`).",
     "nominal": ("harga_jual", "piutang", "hutang"), "penjaga": "tersamar"},
    {"nama": "Jejak dokumen", "berkas": "backend/services/trace_print_service.py", "mesin": "desainer-bawaan",
     "catatan": "Memakai `__default__`; cukup didaftarkan. Nominal per simpul menurut jenis dokumennya "
     "(`doc_refs_service.redact_node` → `nominal_registry.JEJAK`/`CETAK`).",
     "nominal": _SEMUA_KELOMPOK, "penjaga": "tersamar"},
    {"nama": "Slip gaji", "berkas": "backend/services/hr_payroll_pdf.py", "mesin": "reportlab",
     "catatan": "Tata letak di kode; ditulis ulang ke HTML (butir terakhir O2-3).",
     "nominal": ("komisi_gaji",), "penjaga": "rencana"},
    {"nama": "Kalender pemasaran", "berkas": "backend/routers/marketing.py", "mesin": "html-sendiri", "catatan": "Cetakan sendiri.",
     "nominal": None, "penjaga": "tanpa_nominal"},
    {"nama": "Kartu warna", "berkas": "backend/services/color_card_pdf.py", "mesin": "reportlab", "catatan": "Cetakan sendiri.",
     "nominal": None, "penjaga": "tanpa_nominal"},
    {"nama": "Label RFID", "berkas": "backend/services/rfid_label_template.py", "mesin": "zpl", "catatan": "Editor label sendiri.",
     "nominal": None, "penjaga": "tanpa_nominal"},
    {"nama": "Manifest dan rencana trip (layar)", "berkas": "frontend/src/features/logistics/ManifestPanel.jsx", "mesin": "window.print",
     "catatan": "Manifest resmi sudah di registri (`delivery_manifest`, G1-E); cetak layar tetap tersedia.",
     "nominal": None, "penjaga": "tanpa_nominal"},
    {"nama": "Lembar inspeksi", "berkas": "frontend/src/features/inspections/InspectSheetGrid.jsx", "mesin": "window.print",
     "catatan": "SPK Inspeksi sudah di registri; lembar isian grid dicetak dari layar.",
     "nominal": None, "penjaga": "tanpa_nominal"},
    {"nama": "Templat lama `document_templates`", "berkas": "backend/routers/documents.py", "mesin": "document_templates",
     "catatan": "Mesin kedua (header/footer/kolom/logo, khusus pesanan); pensiun di N3-c (G9-B). Nominal per pembaca "
     "(`nominal_registry.CETAK_LAMA`; generate, cetak tersimpan, pratinjau templat & pesanan).",
     "nominal": ("harga_jual",), "penjaga": "tersamar"},
]
#: penjaga nominal mesin cetak lain (bahasa awam untuk dokumen inventaris).
PENJAGA_LABEL = {"tersamar": "Tersamar per pembaca (redaktor nominal)",
                 "rencana": "Kelompok masih rencana — disamarkan saat izinnya lahir (G9-A)",
                 "tanpa_nominal": "Tanpa nominal"}

#: bahasa awam untuk status tampil di dokumen inventaris.
STATUS_LABEL = {"tidak_dicetak": "Tidak dicetak", "ditunda": "Ditunda (akan dicetak)"}


def pelanggaran() -> List[str]:
    """Daftar pelanggaran penjaga (kosong = lulus). Dipakai uji; satu pesan per pelanggaran, berkalimat manusia."""
    import doc_number_kinds as dnk
    from services.pdf_resolvers import DOC_REGISTRY
    out: List[str] = []
    katalog = set(dnk.KINDS)
    for k in sorted(katalog):
        dalam_cetak, dalam_pengecualian = k in KIND_PRINT, k in NOT_PRINTED
        if dalam_cetak and dalam_pengecualian:
            out.append(f"Jenis nomor '{k}' ada di KIND_PRINT dan NOT_PRINTED sekaligus.")
        elif not dalam_cetak and not dalam_pengecualian:
            out.append(f"Jenis nomor baru '{k}' ({dnk.KINDS[k].get('label')}) belum punya entri registri cetak: daftarkan ke "
                       "DOC_REGISTRY + KIND_PRINT, atau catat di NOT_PRINTED beserta alasan.")
    for k, jenis in KIND_PRINT.items():
        if k not in katalog:
            out.append(f"KIND_PRINT memuat jenis nomor '{k}' yang tidak ada di katalog (entri basi).")
        if jenis not in DOC_REGISTRY:
            out.append(f"KIND_PRINT['{k}'] menunjuk jenis cetak '{jenis}' yang tidak ada di DOC_REGISTRY.")
    for k, e in NOT_PRINTED.items():
        if k not in katalog:
            out.append(f"NOT_PRINTED memuat jenis nomor '{k}' yang tidak ada di katalog (entri basi).")
        if e.get("status") not in STATUS_LABEL:
            out.append(f"NOT_PRINTED['{k}'] berstatus '{e.get('status')}' (harus tidak_dicetak atau ditunda).")
        if not str(e.get("alasan") or "").strip():
            out.append(f"NOT_PRINTED['{k}'] tanpa alasan tertulis.")
        if e.get("status") == "ditunda" and not str(e.get("paket") or "").strip():
            out.append(f"NOT_PRINTED['{k}'] ditunda tanpa paket/urutan.")
    terpetakan = set(KIND_PRINT.values()) | set(REGISTRY_TURUNAN)
    for jenis in sorted(DOC_REGISTRY):
        if jenis not in terpetakan:
            out.append(f"Jenis cetak '{jenis}' di DOC_REGISTRY tidak dipetakan dari jenis nomor mana pun: tambahkan ke "
                       "KIND_PRINT (deret nomornya) atau REGISTRY_TURUNAN.")
    for jenis in REGISTRY_TURUNAN:
        if jenis not in DOC_REGISTRY:
            out.append(f"REGISTRY_TURUNAN memuat '{jenis}' yang tidak ada di DOC_REGISTRY (entri basi).")
    for jenis, reg in DOC_REGISTRY.items():   # ADAPTASI P1b — peminjam templat menunjuk templat yang sungguh ada
        milik = reg.get("template_of")
        if milik and (milik not in DOC_REGISTRY or DOC_REGISTRY[milik].get("template_of")):
            out.append(f"Jenis cetak '{jenis}' meminjam templat '{milik}' yang tidak ada / juga peminjam.")
    out += _pelanggaran_nominal()
    return out


def _pelanggaran_nominal() -> List[str]:
    """C-1 (tinjauan akhir G3) — mesin cetak lain tanpa keputusan nominal, atau berkelompok AKTIF tanpa penyamaran."""
    import nominal_registry as nr
    out: List[str] = []
    for m in OTHER_ENGINES:
        nama = m.get("nama", "?")
        if "nominal" not in m or m.get("penjaga") not in PENJAGA_LABEL:
            out.append(f"Mesin cetak '{nama}' belum menyatakan kelompok nominal & penjaganya (OTHER_ENGINES: `nominal`, "
                       f"`penjaga` ∈ {sorted(PENJAGA_LABEL)}).")
            continue
        kel = tuple(m["nominal"] or ())
        if set(kel) - set(nr.KELOMPOK):
            out.append(f"Mesin cetak '{nama}' merujuk kelompok nominal yang tidak ada: {sorted(set(kel) - set(nr.KELOMPOK))}.")
        if not kel and m["penjaga"] != "tanpa_nominal":
            out.append(f"Mesin cetak '{nama}' tanpa kelompok nominal harus berpenjaga 'tanpa_nominal'.")
        if kel and m["penjaga"] == "tanpa_nominal":
            out.append(f"Mesin cetak '{nama}' memuat nominal ({', '.join(kel)}) tetapi ditulis 'tanpa_nominal'.")
        if set(kel) & set(nr.AKTIF) and m["penjaga"] != "tersamar":
            out.append(f"Mesin cetak '{nama}' memuat kelompok aktif ({', '.join(sorted(set(kel) & set(nr.AKTIF)))}) — "
                       "wajib disamarkan per pembaca (penjaga 'tersamar').")
    return out


def render_markdown() -> str:
    """Isi `docs/dokumen/INVENTARIS_JENIS_DOKUMEN.md` (dibangkitkan; jangan ubah tangan — ubah data di modul ini)."""
    import doc_number_kinds as dnk
    from services.pdf_resolvers import DOC_REGISTRY
    L: List[str] = [
        "# Inventaris jenis dokumen — nomor × registri cetak × mesin",
        "",
        "> Dibangkitkan dari `backend/services/doc_print_inventory.py` (jangan diubah tangan; uji "
        "`test_G3D_inventaris_penjaga.py` membandingkan isi berkas ini). Paket N3-a, gelombang G3-D.",
        "",
        "Jawaban atas pertanyaan pemilik (N3) \"apakah semua dokumen bisa diedit di menu edit dokumen?\": **semua jenis yang "
        "terdaftar di registri cetak** bisa diatur naskah, kop, tanda tangan, dan bagian tampil/sembunyi-nya di Desainer PDF "
        "(keputusan O2-1, tahap 1; kolom tabel tahap berikut). Jenis lain tercantum di bawah dengan alasannya.",
        "",
        f"* Jenis nomor di katalog: **{len(dnk.KINDS)}** · dicetak lewat registri: **{len(KIND_PRINT)}** · "
        f"tidak dicetak: **{sum(1 for e in NOT_PRINTED.values() if e['status'] == 'tidak_dicetak')}** · "
        f"ditunda: **{sum(1 for e in NOT_PRINTED.values() if e['status'] == 'ditunda')}**.",
        f"* Jenis cetak di registri (`DOC_REGISTRY`): **{len(DOC_REGISTRY)}**.",
        "",
        "## 1. Jenis nomor × cetakan",
        "",
        "| Jenis nomor | Nama | Kelompok | Koleksi | Jenis cetak (Desainer PDF) | Status / alasan |",
        "|---|---|---|---|---|---|",
    ]
    for k in dnk.KINDS_LIST:
        kd = k["kind"]
        if kd in KIND_PRINT:
            jenis = KIND_PRINT[kd]
            ket = f"`{jenis}` — {DOC_REGISTRY[jenis]['label']}"
            milik = DOC_REGISTRY[jenis].get("template_of")
            sts = (f"Dapat diedit lewat templat `{milik}` ({DOC_REGISTRY[milik]['label']})" if milik
                   else "Dapat diedit")
        else:
            e = NOT_PRINTED[kd]
            ket = "—"
            sts = f"{STATUS_LABEL[e['status']]}: {e['alasan']}" + (f" ({e['paket']})" if e["paket"] else "")
        L.append(f"| `{kd}` | {k['label']} | {k['group']} | `{k['collection']}` | {ket} | {sts} |")
    L += ["", "## 2. Jenis cetak registri", "", "| Jenis cetak | Nama | Koleksi | Modul (izin lihat) | E-sign | Deret nomor |", "|---|---|---|---|---|---|"]
    dari: Dict[str, List[str]] = {}
    for kd, jenis in KIND_PRINT.items():
        dari.setdefault(jenis, []).append(kd)
    for jenis, reg in DOC_REGISTRY.items():
        nomor = ", ".join(f"`{x}`" for x in dari.get(jenis, [])) or ("turunan: " + REGISTRY_TURUNAN.get(jenis, "—"))
        nama = reg["label"] + (f" (memakai templat `{reg['template_of']}`)" if reg.get("template_of") else "")
        L.append(f"| `{jenis}` | {nama} | `{reg['collection']}` | `{reg['module']}` | "
                 f"{'ya' if reg.get('esignable') else 'tidak'} | {nomor} |")
    L += ["", "## 3. Cetakan di luar Desainer PDF (mesin lain)", "",
          "| Cetakan | Berkas | Mesin | Nominal | Penjaga nominal | Catatan |", "|---|---|---|---|---|---|"]
    for m in OTHER_ENGINES:
        kel = ", ".join(f"`{k}`" for k in (m.get("nominal") or ())) or "—"
        L.append(f"| {m['nama']} | `{m['berkas']}` | {m['mesin']} | {kel} | "
                 f"{PENJAGA_LABEL.get(m.get('penjaga') or '', '—')} | {m['catatan']} |")
    L += ["", "## 4. Urutan dokumen baru dicetak (keputusan O2-3)", "",
          "1. Surat Jalan per pengiriman — **sudah** (G1-E, `shipment`).",
          "2. BKK/BKM (`cash`, `pkk`, `pd`, `stl`, `opk`) — ditunda ke paket BK-1 (G5-C).",
          "3. Nota kredit/debit (`cn`, `dn`, `cn_retur`) — **sudah** (G3-D).",
          "4. Nota denda (`denda`) — **sudah** (G3-D).",
          "5. Slip gaji (`slip`) — ditunda (PY-6a, G8-A).", "",
          "## 5. Cara menjaga daftar ini", "",
          "Jenis nomor baru di `doc_number_kinds.py` tanpa entri di `KIND_PRINT` atau `NOT_PRINTED` memerahkan "
          "`test_G3D_inventaris_penjaga.py`. Pengecualian wajib beralasan; yang `ditunda` wajib menyebut paket. Setelah mengubah "
          "data, bangkitkan ulang berkas ini: `python -c \"from services import doc_print_inventory as d; "
          "open('../docs/dokumen/INVENTARIS_JENIS_DOKUMEN.md','w').write(d.render_markdown())\"` dari folder `backend/`.", ""]
    return "\n".join(L)
