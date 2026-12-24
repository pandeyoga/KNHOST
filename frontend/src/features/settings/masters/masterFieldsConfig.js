/**
 * masterFieldsConfig (FASE L) — DEFINISI KOLOM & FIELD untuk layar Master Berlapis.
 *
 * KENAPA BERKAS INI DIPISAH
 * `EntityMastersView.jsx` memegang `COLUMNS` & `CREATE_FIELDS` per jenis master
 * secara hardcode. Dua akibatnya sudah terukur (RENCANA_EKSEKUSI_MD_ERP.md §3.3):
 *   1. Jenis master BARU (lini produk sekarang; tahapan proses, jenis sampling, dan
 *      alasan komplain pada fase berikutnya) akan muncul di daftar kelompok dengan
 *      **tabel tanpa kolom** — layarnya "ada" tetapi tidak memperlihatkan apa pun.
 *   2. Berkasnya sudah 543 baris (panduan repo 500); menambah 4 jenis mendorongnya
 *      ke ±700 baris.
 * Jadi definisinya pindah ke sini: menambah master baru = menambah SATU entri data,
 * bukan menyunting layar.
 *
 * Tipe field yang didukung form:
 *   text (bawaan) · number · select (options) · list (dipisah koma → array) ·
 *   checkbox (boolean)
 * Field boleh punya `default` — dipakai saat form "Baris baru" dibuka. Untuk master
 * yang punya invarian (mis. Tahapan Proses dijaga gate INV-DOMAIN-06), bawaan yang
 * SAH mencegah pemilik membuat baris yang langsung memerahkan gate.
 */

// FASE T — kosakata tahapan proses dipinjam dari SATU sumber (`constants/makloonVocab`)
// supaya tabel master, form master, dan wizard SPK memakai kalimat yang sama; pemilik
// tidak perlu menerjemahkan `service_only` menjadi "jasa murni" di kepalanya.
import { MATERIAL_FLOW_LABELS, STAGE_KIND_LABELS, PROCESS_TYPE_FALLBACK } from "../../../constants/makloonVocab";
import { roleLabel } from "../../../config/roles";
import { DOC_TYPES, RETIRED_DOC_TYPES } from "../approvalRulesConstants";

// UAT 24 Okt (audit UI tahap 2, G5-03) — kolom berjenis enum dulu tercetak sebagai kode (`discount`, `purchase_order`,
// "manager", `pre_treatment`, `invoice`, "benang · tenun · celup · inspect") dan batas diskon (persen) tercetak
// "Rp 0 – Rp 10". Peta label di bawah dipakai `labels`/`format` kolom; kode tak dikenal tetap tampil apa adanya.
// KP-T3 — "Diskon (%)" bukan pilihan lagi, tetapi baris lama tetap terbaca berlabel.
const DOC_TYPE_LABELS = Object.fromEntries([...DOC_TYPES, ...RETIRED_DOC_TYPES].map((t) => [t.value, t.label]));
// G1-fix (Z-M7) — templat Surat Jalan mesin lama dipensiunkan G1-E (410); baris lama tetap terbaca berlabel.
// G7-L6 — jenis lain yang pernah tersimpan ikut bernama biasa (dulu tampil `delivery_note`); jenis tak dikenal dirapikan.
const TEMPLATE_DOC_LABELS = {
  invoice: "Faktur", surat_jalan: "Surat Jalan (tidak dipakai lagi)", delivery_note: "Rekap Pengiriman",
  sales_order: "Pesanan Penjualan", purchase_order: "Pesanan Pembelian", receipt: "Kuitansi", kontrabon: "Kontrabon",
  quotation: "Penawaran", picking_list: "Daftar Ambil Barang", return_note: "Nota Retur",
};
/** Nama biasa sebuah jenis dokumen; kode yang belum bernama dirapikan ("work_order" → "Work order"). */
export const namaJenisDokumen = (kode) => {
  if (!kode) return "";
  const t = String(kode).replace(/_/g, " ");
  return TEMPLATE_DOC_LABELS[kode] || t.charAt(0).toUpperCase() + t.slice(1);
};
const FABRIC_LABELS = { woven: "Woven (tenun)", knit: "Knit (rajut)" };
const STAGE_STEP_LABELS = {
  ...PROCESS_TYPE_FALLBACK, benang: "Benang", pfp: "PFP", pfd: "PFD", grey: "Grey", inspect: "Inspeksi",
  inspection: "Inspeksi", proofing: "Proofing", sampling: "Sampling", finished: "Kain jadi", screen: "Screen / kasa",
};
const MEASURE_LABELS = {
  delta_e: "ΔE", colorfastness_wash: "Tahan luntur cuci", colorfastness_rub: "Tahan luntur gosok",
  gsm_actual: "GSM aktual", lebar: "Lebar", shrinkage_pct: "Susut (%)", handfeel_score: "Skor handfeel",
  repeat_cm: "Repeat (cm)", register_mm: "Register (mm)",
};
const isPercentRule = (row) => row?.is_percent || row?.doc_type === "discount";
const fmtRuleAmount = (v, row, fmtCur) => (v === null || v === undefined || v === ""
  ? "—" : isPercentRule(row) ? `${Number(v).toLocaleString("id-ID")}%` : (fmtCur ? fmtCur(v) : String(v)));

/** Kolom yang ditampilkan per jenis master (label manusia + cara render). */
export const COLUMNS = {
  "payment-terms": [
    { key: "code", label: "Kode", mono: true },
    { key: "name", label: "Nama" },
    // Audit UI 102 — kode mentah (cash/credit/dp/installment) → label yang sama dengan form tambah.
    { key: "type", label: "Jenis", labels: { cash: "Tunai", credit: "Kredit", dp: "DP + pelunasan", installment: "Bertahap" } },
    { key: "net_days", label: "Jatuh tempo (hari)", align: "right" },
    { key: "dp_percent", label: "DP %", align: "right" },
  ],
  "expense-categories": [
    { key: "code", label: "Kode", mono: true },
    { key: "label", label: "Nama kategori" },
    { key: "account_code", label: "Akun buku besar", mono: true },
    // Fase 3 · P2 (D-02) — status ikut tampil: editor tunggal Kategori Beban memuat baris nonaktif (bisa diaktifkan lagi).
    { key: "active", label: "Status", labels: { true: "Aktif", false: "Nonaktif" } },
  ],
  "document-templates": [
    { key: "document_type", label: "Jenis dokumen", format: (v) => namaJenisDokumen(v) },
    { key: "name", label: "Nama template", wrap: true },
    { key: "header", label: "Judul kop", wrap: true },
    { key: "paper_size", label: "Kertas" },
  ],
  "sales-return-policies": [
    { key: "name", label: "Nama kebijakan" },
    { key: "scope", label: "Cakupan" },
    { key: "window_days", label: "Jendela (hari)", align: "right" },
    { key: "restocking_fee_pct", label: "Biaya restocking %", align: "right" },
  ],
  "incentive-rates": [
    { key: "category", label: "Kategori produk" },
    { key: "per_unit_amount", label: "Per satuan dasar", align: "right", money: true },   // KM-T4 — tanpa kolom Satuan
    { key: "margin_cap_pct", label: "Batas margin %", align: "right" },
  ],
  "approval-rules": [
    { key: "doc_type", label: "Dokumen", labels: DOC_TYPE_LABELS },
    { key: "min_amount", label: "Dari", align: "right", format: fmtRuleAmount },
    { key: "max_amount", label: "Sampai", align: "right", format: fmtRuleAmount },
    { key: "required_role", label: "Wajib disetujui", format: (v) => (v ? roleLabel(v) : "Tanpa persetujuan") },
  ],
  // ── FASE L — LINI PRODUK (pembagian kerja MD). Kolom dipilih supaya pemilik bisa
  // menjawab tiga pertanyaan langsung dari tabel: lini ini untuk kain apa
  // (`fabric_type_required`), satuan yang biasa dipakai, dan urutan tahapannya.
  "product-lines": [
    { key: "code", label: "Kode", mono: true },
    { key: "name", label: "Nama lini" },
    { key: "fabric_type_required", label: "Khusus jenis kain", empty: "bebas", labels: FABRIC_LABELS },
    { key: "measure_unit_default", label: "Satuan usulan" },
    { key: "stage_sequence", label: "Urutan tahap", list: true, labels: STAGE_STEP_LABELS },
    { key: "sort", label: "Urut", align: "right" },
  ],
  // ── FASE T — TAHAPAN PROSES (termasuk pembuatan SCREEN/kasa). Kolom dipilih supaya
  // pemilik bisa menjawab EMPAT pertanyaan langsung dari tabel, tanpa membuka baris:
  // tahap ini mesinnya apa (`process_type`), apakah kainnya BERUBAH tahap
  // (`changes_stage`), apakah kainnya benar-benar DIKIRIM (`material_flow`), dan
  // siapa yang mengerjakan (`needs_vendor`). Tiga yang terakhir itulah yang
  // menentukan aksi mana yang muncul di SPK — kalau tak terlihat di sini, pemilik
  // baru tahu akibatnya saat petugas tertahan di layar SPK.
  "process-stages": [
    { key: "code", label: "Kode", mono: true },
    { key: "name", label: "Nama tahap" },
    { key: "kind", label: "Jenis", labels: STAGE_KIND_LABELS },
    { key: "process_type", label: "Mesin tarif/estimasi", empty: "—", labels: PROCESS_TYPE_FALLBACK },
    { key: "changes_stage", label: "Mengubah kain?",
      labels: { true: "Ya — kain naik tahap", false: "Tidak — hanya jasa" } },
    { key: "material_flow", label: "Aliran kain", labels: MATERIAL_FLOW_LABELS, empty: "—" },
    { key: "needs_vendor", label: "Mitra wajib?",
      labels: { true: "Ya — dikerjakan mitra", false: "Tidak" } },
    { key: "applies_to_lines", label: "Lini", list: true, empty: "semua lini" },
    { key: "seq", label: "Urut", align: "right" },
  ],
  // ── FASE S — JENIS SAMPLING. Kolom dipilih supaya pemilik bisa menjawab TIGA
  // pertanyaan langsung dari tabel, tanpa membuka baris: jenis ini menuntut kode
  // desain atau tidak (`requires_design` — dulu tertanam sebagai `if == proofing`
  // di dalam kode), hasil ukur apa yang WAJIB diisi petugas saat menutup round
  // (`measurement_fields` — dulu 5 field TETAP di skema, sehingga handfeel &
  // proofing kehilangan kolom yang relevan), dan untuk lini apa. Kalau tiga hal itu
  // tak terlihat di sini, pemilik baru tahu akibatnya saat petugasnya tertahan di
  // form setor hasil.
  "sample-types": [
    { key: "code", label: "Kode", mono: true },
    { key: "name", label: "Nama jenis" },
    { key: "requires_design", label: "Wajib kode desain?",
      labels: { true: "Ya — harus ada desain", false: "Tidak" } },
    { key: "measurement_fields", label: "Hasil ukur wajib", list: true,
      empty: "tidak ada", labels: MEASURE_LABELS },
    { key: "applies_to_lines", label: "Lini", list: true, empty: "semua lini" },
    { key: "seq", label: "Urut", align: "right" },
  ],
  // FASE I — ALASAN KELUHAN RETUR. Dua kolom keputusan ditampilkan dengan sengaja:
  // pemilik perlu melihat sekali pandang keluhan mana yang MEMAKSA pemeriksaan fisik
  // dan mana yang wajar diklaim ke supplier. Tanpa itu, kedua aturan hanya terasa
  // saat petugas retur tertahan atau klaim ditolak.
  "complaint-reasons": [
    { key: "code", label: "Kode", mono: true },
    { key: "name", label: "Alasan keluhan" },
    { key: "needs_inspection", label: "Wajib diperiksa fisik?",
      labels: { true: "Ya — harus ada SPK inspeksi", false: "Tidak" } },
    { key: "claimable", label: "Bisa diklaim ke supplier?",
      labels: { true: "Ya", false: "Tidak" } },
    { key: "applies_to_lines", label: "Lini", list: true, empty: "semua lini" },
    { key: "seq", label: "Urut", align: "right" },
  ],
};

// PM-T1 — daftar induk cara bayar: kolom & isian (kode kanonik huruf kecil; "Kata lama" = alias dokumen lama).
const NEEDS_ACCOUNT_LABELS = { bank: "Rekening bank", kas: "Kas", tidak: "Tidak perlu rekening" };
const DIRECTION_LABELS = { masuk: "Penerimaan", keluar: "Pembayaran" };
COLUMNS["payment-methods"] = [
  { key: "code", label: "Kode", mono: true },
  { key: "name", label: "Nama cara bayar" },
  { key: "needs_account", label: "Rekening", labels: NEEDS_ACCOUNT_LABELS },
  { key: "directions", label: "Dipakai untuk", list: true, labels: DIRECTION_LABELS },
  { key: "needs_reference", label: "Wajib no. referensi?", labels: { true: "Ya", false: "Tidak" } },
  { key: "aliases", label: "Kata lama", list: true, empty: "—" },
  { key: "sort", label: "Urut", align: "right" },
];

/** Field yang bisa diisi saat menambah baris baru, per jenis master. */
export const CREATE_FIELDS = {
  "payment-terms": [
    { key: "code", label: "Kode", required: true, placeholder: "mis. NET45" },
    { key: "name", label: "Nama", required: true, placeholder: "Kredit NET 45 Hari" },
    { key: "type", label: "Jenis", type: "select",
      options: [
        { value: "cash", label: "Tunai" }, { value: "credit", label: "Kredit" },
        { value: "dp", label: "DP + pelunasan" }, { value: "installment", label: "Bertahap" },
      ] },
    { key: "net_days", label: "Jatuh tempo (hari)", type: "number" },
    { key: "dp_percent", label: "DP (%)", type: "number" },
  ],
  "payment-methods": [
    { key: "code", label: "Kode", required: true, placeholder: "mis. ewallet",
      hint: "Huruf kecil tanpa spasi. Kode ini yang tersimpan di dokumen; jangan diganti sesudah dipakai." },
    { key: "name", label: "Nama cara bayar", required: true, placeholder: "mis. Dompet digital" },
    { key: "needs_account", label: "Rekening yang dipilih", type: "select", default: "bank",
      options: Object.entries(NEEDS_ACCOUNT_LABELS).map(([value, label]) => ({ value, label })) },
    { key: "directions", label: "Dipakai untuk", type: "list", default: ["masuk"],
      hint: "masuk = penerimaan dari pelanggan, keluar = pembayaran; pisahkan dengan koma." },
    { key: "needs_reference", label: "Wajib nomor referensi", type: "checkbox", default: true },
    { key: "needs_due_date", label: "Wajib tanggal jatuh tempo (giro)", type: "checkbox", default: false },
    { key: "aliases", label: "Kata lama", type: "list", hint: "Kata di dokumen lama yang berarti cara bayar ini; pisahkan dengan koma." },
    { key: "sort", label: "Urutan tampil", type: "number" },
    { key: "active", label: "Aktif (muncul di pilihan)", type: "checkbox", default: true },
  ],
  "expense-categories": [
    { key: "code", label: "Kode", required: true, placeholder: "mis. bensin_operasional" },
    { key: "label", label: "Nama kategori", required: true, placeholder: "Bensin Operasional" },
    { key: "account_code", label: "Akun buku besar", required: true, placeholder: "6-4300" },
    // Fase 3 · P2 (D-02) — aktif/nonaktif lewat form ubah (dulu centang per baris di editor lama).
    { key: "active", label: "Aktif (bisa dipilih di LPJ)", type: "checkbox", default: true },
  ],
  "document-templates": [
    { key: "document_type", label: "Jenis dokumen", required: true, placeholder: "surat_jalan" },
    { key: "name", label: "Nama template", required: true, placeholder: "Template SJ Kanda" },
    { key: "header", label: "Kop surat", placeholder: "CV KANDA SUKA — Tekstil" },
    { key: "footer", label: "Catatan kaki" },
  ],
  // FASE L — menambah lini keempat (mis. "Denim") cukup lewat form ini; chipnya
  // langsung muncul di 12 layar karena nilainya dibaca dari master, bukan kode.
  "product-lines": [
    { key: "code", label: "Kode lini", required: true, placeholder: "mis. denim" },
    { key: "name", label: "Nama lini", required: true, placeholder: "Denim" },
    { key: "fabric_type_required", label: "Khusus jenis kain", type: "select",
      hint: "Kosongkan bila lini ini boleh untuk woven maupun knit (mis. printing).",
      options: [
        { value: "", label: "Bebas (woven & knit)" },
        { value: "woven", label: "Hanya woven (tenun)" },
        { value: "knit", label: "Hanya knit (rajut)" },
      ] },
    { key: "measure_unit_default", label: "Satuan usulan", type: "select",
      hint: "USULAN saat membuat produk/PO. Satuan kendali tetap dari jenis kain.",
      // FASE U — pilihannya datang dari MASTER SATUAN (`uoms`), bukan diketik di sini.
      // Dulu daftarnya 4 nilai tetap; satuan baru yang ditambah pemilik (mis. satuan
      // lokal seperti `lembar`) tidak pernah bisa dijadikan usulan, jadi masternya
      // ada tetapi tak berpengaruh — bentuk paling langsung dari keluhan pemilik.
      optionsFrom: "uom" },
    { key: "stage_sequence", label: "Urutan tahap", type: "list",
      placeholder: "yarn, tenun, celup, inspect" },
    { key: "sample_types_default", label: "Jenis sampling usulan", type: "list",
      placeholder: "labdip, proofing" },
    { key: "sort", label: "Urutan tampil", type: "number" },
    { key: "notes", label: "Catatan" },
  ],
  // ── FASE T — menambah tahap baru (mis. "Sanforize") = mengisi form ini, bukan
  // menunggu programmer (user story T.F-1). Bawaan sengaja dipilih yang PALING AMAN:
  // `changes_stage` MATI, karena tahap yang mengubah kain wajib punya pasangan di
  // `STAGE_TRANSITIONS` (gate INV-DOMAIN-06 aturan D) — bawaan yang menyala akan
  // membuat tahap baru langsung memerahkan gate dan menawarkan langkah yang mesin
  // makloon pasti menolak.
  "process-stages": [
    { key: "code", label: "Kode tahap", required: true, placeholder: "mis. sanforize",
      hint: "Huruf kecil tanpa spasi. Kode ini yang tersimpan di langkah SPK." },
    { key: "name", label: "Nama tahap", required: true, placeholder: "Sanforize (anti susut)" },
    { key: "kind", label: "Jenis tahap", type: "select", default: "makloon",
      hint: "Hanya jenis 'Dikerjakan mitra' & 'Sampling' yang bisa jadi langkah SPK.",
      options: Object.entries(STAGE_KIND_LABELS).map(([value, label]) => ({ value, label })) },
    { key: "process_type", label: "Mesin tarif/estimasi", type: "select",
      hint: "Menyambung tahap ini ke rumus tarif & estimasi yang sudah ada.",
      options: [
        { value: "", label: "— tidak memakai mesin makloon —" },
        { value: "tenun", label: "Tenun" }, { value: "rajut", label: "Rajut" },
        { value: "pre_treatment", label: "Pre-treatment (PFD/PFP)" },
        { value: "celup", label: "Celup" }, { value: "screen", label: "Screen / kasa" },
        { value: "printing", label: "Printing" }, { value: "finishing", label: "Finishing" },
        { value: "lainnya", label: "Lainnya" },
      ] },
    { key: "material_flow", label: "Aliran kain", type: "select", default: "moves",
      hint: "Menentukan aksi di SPK: kain dikirim → Issue & Terima Hasil; jasa murni → Catat Jasa.",
      options: Object.entries(MATERIAL_FLOW_LABELS).map(([value, label]) => ({ value, label })) },
    { key: "material_flow_default", label: "Bawaan bila 'boleh dua-duanya'", type: "select",
      default: "moves",
      hint: "Dipakai bila langkah SPK tidak memilih. Wajib konkret — mesin tidak boleh menebak.",
      options: [
        { value: "moves", label: MATERIAL_FLOW_LABELS.moves },
        { value: "service_only", label: MATERIAL_FLOW_LABELS.service_only },
      ] },
    { key: "changes_stage", label: "Mengubah tahap kain?", type: "checkbox", default: false,
      hint: "Centang HANYA bila kain berpindah tahap (mis. grey → PFP). Tahap seperti "
            + "pembuatan kasa tidak mengubah kain: qty keluar = qty masuk." },
    { key: "from_stage", label: "Dari tahap kain", type: "select", default: "",
      hint: "Diisi bila tahap ini mengubah kain.",
      options: [
        { value: "", label: "— tidak relevan —" }, { value: "yarn", label: "Benang" },
        { value: "grey", label: "Grey" }, { value: "pfd", label: "PFD" },
        { value: "pfp", label: "PFP" }, { value: "finished", label: "Jadi (finished)" },
      ] },
    { key: "to_stage", label: "Menjadi tahap kain", type: "select", default: "",
      options: [
        { value: "", label: "— tidak relevan —" }, { value: "yarn", label: "Benang" },
        { value: "grey", label: "Grey" }, { value: "pfd", label: "PFD" },
        { value: "pfp", label: "PFP" }, { value: "finished", label: "Jadi (finished)" },
      ] },
    { key: "needs_vendor", label: "Wajib dikerjakan mitra?", type: "checkbox", default: true,
      hint: "SPK tanpa mitra tetap bisa disimpan, tetapi membawa peringatan — dan gate "
            + "memerah bila belum ada satu pun mitra yang mencantumkan proses ini." },
    { key: "tariff_basis_default", label: "Basis tarif usulan", type: "select",
      options: [
        { value: "", label: "— ikut kontrak mitra —" }, { value: "kg", label: "Per kg" },
        { value: "yard", label: "Per yard" }, { value: "meter", label: "Per meter" },
        { value: "roll", label: "Per roll" }, { value: "pick", label: "Per pick (PPI)" },
        { value: "lumpsum", label: "Borongan / lumpsum" },
      ] },
    { key: "applies_to_lines", label: "Berlaku untuk lini", type: "list",
      placeholder: "woven, knit", hint: "Kosong = berlaku untuk SEMUA lini." },
    { key: "seq", label: "Urutan tampil", type: "number", default: 100 },
    { key: "notes", label: "Catatan" },
  ],
  // ── FASE S — menambah jenis sampling baru (mis. "Wash test") = mengisi form ini,
  // bukan menunggu programmer. Dua field di bawah adalah ATURAN yang dulu hidup di
  // dalam kode: `requires_design` (dulu `if stype == "proofing"`) dan
  // `measurement_fields` (dulu 5 field tetap di skema). Bawaan sengaja dipilih yang
  // PALING AMAN: tanpa kewajiban desain, dan tanpa hasil ukur wajib — jenis baru
  // tidak boleh langsung menahan petugas di form setor hasil sebelum pemiliknya
  // memutuskan apa yang mau diukur.
  "sample-types": [
    { key: "code", label: "Kode jenis", required: true, placeholder: "mis. wash_test",
      hint: "Huruf kecil tanpa spasi. Kode ini yang tersimpan di permintaan sample "
            + "dan di tiap round (`type_code`)." },
    { key: "name", label: "Nama jenis", required: true,
      placeholder: "Wash test (uji cuci)" },
    { key: "requires_design", label: "Wajib merujuk kode desain?", type: "checkbox",
      default: false,
      hint: "Centang untuk jenis yang mustahil dikerjakan tanpa artwork (mis. "
            + "proofing printing). Server akan MENOLAK permintaan tanpa desain." },
    { key: "measurement_fields", label: "Hasil ukur wajib", type: "list",
      placeholder: "delta_e, colorfastness_wash",
      hint: "Kolom yang WAJIB diisi saat menutup round jenis ini. Pilihan yang "
            + "dikenal: delta_e · colorfastness_wash · colorfastness_rub · "
            + "gsm_actual · lebar · shrinkage_pct · handfeel_score · repeat_cm · "
            + "register_mm. Nama di luar daftar itu akan memerahkan gate "
            + "INV-SAMPLE-01 (kolom tanpa label & tanpa batas wajar)." },
    { key: "applies_to_lines", label: "Berlaku untuk lini", type: "list",
      placeholder: "printing", hint: "Kosong = berlaku untuk SEMUA lini." },
    { key: "seq", label: "Urutan tampil", type: "number", default: 100 },
    { key: "notes", label: "Catatan" },
  ],
  // FASE I — alasan keluhan retur. Bawaan `needs_inspection` SENGAJA tidak dicentang:
  // kode baru tidak boleh langsung memaksa setiap retur menunggu pemeriksaan fisik
  // sebelum pemiliknya sadar memilih itu.
  "complaint-reasons": [
    { key: "code", label: "Kode alasan", required: true, placeholder: "mis. bau_apek",
      hint: "Huruf kecil tanpa spasi. Kode ini yang tersimpan di dokumen retur "
            + "(`complaint_code`) dan dipakai laporan “keluhan tersering”." },
    { key: "name", label: "Alasan keluhan", required: true,
      placeholder: "Bau apek / lembap" },
    { key: "needs_inspection", label: "Wajib dibuktikan lewat inspeksi fisik?",
      type: "checkbox", default: false,
      hint: "Centang untuk keluhan yang bisa diperdebatkan (warna, cacat, kurang "
            + "meteran). Retur ber-alasan ini menunggu SPK Inspeksi selesai sebelum "
            + "kredit/ganti diberikan." },
    { key: "claimable", label: "Wajar diklaim ke supplier?", type: "checkbox",
      default: false,
      hint: "Centang bila sebabnya biasanya berasal dari supplier/makloon. Keluhan "
            + "administrasi (mis. salah kirim) sebaiknya TIDAK dicentang." },
    { key: "applies_to_lines", label: "Berlaku untuk lini", type: "list",
      placeholder: "printing", hint: "Kosong = berlaku untuk SEMUA lini." },
    { key: "seq", label: "Urutan tampil", type: "number", default: 100 },
    { key: "notes", label: "Catatan" },
  ],
};

/** Nilai sel → teks. Dipakai tabel (list dirender "a · b · c"). */
export function cellText(col, row, formatCurrency) {
  const v = row[col.key];
  if (typeof col.format === "function") return col.format(v, row, formatCurrency);
  if (Array.isArray(v)) {
    if (!v.length) return col.empty || "—";
    return v.map((x) => (col.labels && col.labels[String(x)]) || String(x)).join(" · ");
  }
  // `labels` mendahului pemformatan bawaan: "Tidak" tidak memberi tahu apa pun,
  // sedangkan "Tidak — hanya jasa" menjelaskan akibatnya di layar SPK.
  if (col.labels && v !== null && v !== undefined && v !== "") {
    const hit = col.labels[String(v)];
    if (hit) return hit;
  }
  if (v === null || v === undefined || v === "") return col.empty || "—";
  if (col.money && typeof formatCurrency === "function") return formatCurrency(v);
  if (typeof v === "boolean") return v ? "Ya" : "Tidak";
  return String(v);
}

/** Nilai bawaan form "Baris baru" per jenis master (kosong bila tak didefinisikan). */
export function defaultsFor(kind) {
  const out = {};
  for (const f of CREATE_FIELDS[kind] || []) {
    if (f.default !== undefined) out[f.key] = f.default;
  }
  return out;
}

/** Nilai form → bentuk yang dikirim API (list: "a, b" → ["a","b"]). */
export function parseFieldValue(field, raw) {
  if (!field) return raw;
  if (field.type === "number") return raw === "" || raw === null ? "" : Number(raw);
  if (field.type === "list") {
    return String(raw || "").split(",").map((s) => s.trim()).filter(Boolean);
  }
  if (field.type === "checkbox") return Boolean(raw);
  return raw;
}

/** Bentuk API → nilai yang bisa diketik di form (array → "a, b"). */
export function toInputValue(field, value) {
  if (Array.isArray(value)) return value.join(", ");
  if (value === null || value === undefined) return "";
  return value;
}

/** Definisi field (untuk sel yang bisa disunting inline). */
export function fieldOf(kind, key) {
  return (CREATE_FIELDS[kind] || []).find((f) => f.key === key) || null;
}
