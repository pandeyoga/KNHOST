import { useCallback, useEffect, useId, useRef } from "react";
import { createPortal } from "react-dom";
import { X, Loader2 } from "lucide-react";
import { overlayDismiss } from "@/utils/overlayDismiss";
import { useEscapeClose } from "@/utils/escapeLayers";
import { useZLapis } from "@/utils/lapisan";
import { isianBeda, rekamIsian } from "@/utils/isianBerubah";
import { daftarPenjaga, tanyaBuang } from "@/utils/penjagaIsian";
import useSimpanLama, { TEKS_BELUM_DIJAWAB } from "@/hooks/useSimpanLama";
import BentrokIsian from "@/components/BentrokIsian";
import JendelaPortal from "@/components/JendelaPortal";
import { JendelaBiasa, useFormDiPanel } from "@/context/FormDiPanelContext";

/**
 * FormModal — **standar pop-up "Buat/Ubah"** untuk seluruh layar KN (FASE P4).
 *
 * MASALAH YANG DISELESAIKAN (PERF_UX_AUDIT.md §P4, keluhan pemilik)
 * ================================================================
 * Tombol "+ Buat" dulu berperilaku tiga cara berbeda: memunculkan pop-up, MENYELIPKAN
 * form di tengah halaman (daftar data terdorong ke bawah — pengguna sering tak sadar
 * formnya terbuka di bawah lipatan lalu menyimpulkan "tombolnya tidak berfungsi"), atau
 * pindah halaman penuh. Komponen ini menjadikan pop-up sebagai perilaku BAKU sehingga
 * konteks (tabel/daftar di belakang) tidak pernah hilang.
 *
 * Yang sudah dibereskan di satu tempat — supaya tiap layar tidak menyelesaikannya sendiri
 * dengan cara berbeda:
 *  · **Tak tertutup salah** — backdrop memakai `overlayDismiss()` (INV-UI-01: memilih opsi
 *    pada dropdown ber-portal Radix TIDAK boleh menutup modal & membuang isian pengguna).
 *  · **Esc menutup**, dan fokus otomatis pindah ke isian pertama (tanpa itu pengguna
 *    keyboard harus men-tab dari awal halaman).
 *  · **Halaman di belakang tidak bisa ikut ter-scroll** (`overflow: hidden` saat terbuka).
 *  · **Isi panjang tetap terbaca**: badan modal yang bisa di-scroll, kepala & tombol aksi
 *    tetap di tempat sehingga "Simpan" tak pernah hilang dari pandangan.
 *  · **Galat tampil di dalam modal** (bukan `alert`) tepat di atas tombol aksi.
 *
 * Pemakaian:
 *   <FormModal open={showCreate} onClose={() => setShowCreate(false)}
 *              title="Supplier Baru" subtitle="Data pemasok & syarat bayar"
 *              icon={Truck} testId="supplier-form"
 *              onSubmit={simpan} submitLabel="Simpan Supplier" busy={saving} error={err}>
 *     …isian form…
 *   </FormModal>
 *
 * Catatan: `onSubmit` opsional. Bila layar butuh tombol aksi khusus (mis. dua tombol
 * "Simpan draf" & "Ajukan"), kirim lewat prop `footer` — elemen, atau fungsi `({ tutup }) => …` supaya tombol Batal
 * buatan layar ikut bertanya.
 *
 * ISIAN TIDAK HILANG (Des 2026, audit: 71 dari 71 form) — Esc, klik luar, tombol tutup, Batal, dan Kembali di HP pada form
 * yang SUDAH DIISI bertanya "Buang isian?"; form yang belum disentuh langsung tertutup. Terdeteksi sendiri dari isian yang
 * tampil (`utils/isianBerubah`). Isian di luar kotak isian (mis. daftar hasil pindai): kirim `dirty={true|false}`.
 *
 * SIMPANAN ORANG LAIN (P1-C) — formulir ubah menyerahkan hasil `useSimpanUsang` lewat `usang`: bila isian yang sama sudah diubah
 * orang lain, kaki form menyebut siapa dan kapan, dengan pilihan memakai nilai terbaru atau tetap isian sendiri.
 *
 * DI PANEL MEJA PERAN (`context/FormDiPanelContext`) — form yang sama digambar di tempat, tanpa latar dan tanpa kepala jendela;
 * tombol dan galatnya di kaki panel, dan tombol Batal tidak digambar (pindah pekerjaan = meninggalkan form). Pertanyaannya sama, dan berlaku
 * untuk semua jalan keluar dari halamannya (`utils/penjagaIsian`).
 *
 * Fase 3 · P1 (L-03/L-04) — di layar ≤640 px pop-up ini LAYAR PENUH (tinggi 100dvh, kepala & kaki tetap,
 * badan bergulir; grid `sm:grid-cols-*` tanpa kolom dasar → 1 kolom). Isian TIDAK diringkas (keputusan
 * pemilik: form HP = form desktop). API tidak berubah; gaya di `styles/components.css` (`.kn-modal-*`).
 */
const SIZES = {
  sm: "max-w-md",
  md: "max-w-2xl",
  lg: "max-w-4xl",
  xl: "max-w-6xl",
};

export default function FormModal({
  open,
  onClose,
  title,
  subtitle = "",
  icon: Icon = null,
  size = "md",
  children,
  footer = null,
  onSubmit = null,
  submitLabel = "Simpan",
  cancelLabel = "Batal",
  busy = false,
  error = "",
  submitDisabled = false,
  dirty,
  testId = "form-modal",
  submitTestId = "",
  cancelTestId = "",
  usang = null,
}) {
  const panel = useFormDiPanel();
  const idForm = useId();
  const jendela = open && !panel;
  const cardRef = useRef(null);
  const asal = useRef(new Map());        // potret isian sebelum pengguna menyentuh apa pun
  const disentuh = useRef(false);        // pengguna sudah mengetik/memilih
  const bertanya = useRef(false);
  const lama = useSimpanLama(open && !!panel && busy);   // di panel: simpanan yang tidak dijawab tidak menahan jalan keluar selamanya
  const state = useRef({});
  state.current = { onClose, busy, dirty, lama };

  const berisi = useCallback(() => (typeof state.current.dirty === "boolean" ? state.current.dirty
    : disentuh.current && isianBeda(asal.current, rekamIsian(cardRef.current))), []);
  const tutup = useCallback(() => {
    const { onClose: jalan, busy: sibuk } = state.current;
    if (sibuk || bertanya.current) return false;
    if (!berisi()) { jalan?.(); return true; }
    bertanya.current = true;
    tanyaBuang().then((ya) => { bertanya.current = false; if (ya) state.current.onClose?.(); });
    return false;
  }, [berisi]);
  // Di panel form ini bisa ditinggalkan lewat menu, tab, atau pekerjaan lain: semuanya bertanya lewat `utils/penjagaIsian`.
  const penjaga = useRef(null);
  if (!penjaga.current) penjaga.current = { berisi, sibuk: () => state.current.busy && !state.current.lama, belumDijawab: () => state.current.lama };
  const diPanel = open && !!panel;
  useEffect(() => (diPanel ? daftarPenjaga(penjaga.current) : undefined), [diPanel]);
  // Penolakan terakhir dititipkan ke panelnya: tetap terbaca walau form ini diganti karena pekerjaannya sudah berubah tahap.
  const titip = panel?.titipGalat;
  useEffect(() => {
    if (!titip) return undefined;
    titip(idForm, error, true);
    return () => titip(idForm, error, false);
  }, [titip, idForm, error]);

  // Potret awal mengikuti isian yang datang belakangan (data dimuat, nilai bawaan) selama pengguna belum menyentuh form.
  const potret = () => { if (!disentuh.current) asal.current = rekamIsian(cardRef.current); };
  const sentuh = () => { disentuh.current = true; if (panel) daftarPenjaga(penjaga.current); };
  // Pilihan di daftar ber-portal (KNSelect, tanggal) naik lewat pohon React, bukan DOM → ditangkap di sini juga.
  const tekan = (e) => {
    if (e.target?.closest?.(".kn-modal-head, .kn-modal-foot")) return;
    potret();
    if (e.target?.closest?.("input:not([type=checkbox]):not([type=radio]), textarea")) return;   // mengetik ditandai lewat `input`
    if (e.type === "click" || e.key === "Enter" || e.key === " ") sentuh();
  };

  useEffect(() => {
    if (!open) return undefined;
    disentuh.current = false;
    bertanya.current = false;
    asal.current = rekamIsian(cardRef.current);
    // Mengetik: potret diambil SEBELUM nilai berubah (beforeinput), ditandai saat berubah (input/change).
    const kartu = cardRef.current;
    const sebelum = () => potret();
    // Pilihan (select tersembunyi milik pustaka) mengabari `change` juga saat nilainya diisi sistem; pilihan pengguna sendiri
    // sudah tertangkap di `tekan`.
    const berubah = (e) => { if (!e.target?.matches?.('select[aria-hidden="true"]')) sentuh(); };
    kartu?.addEventListener("beforeinput", sebelum, true);
    kartu?.addEventListener("focusin", sebelum, true);
    kartu?.addEventListener("input", sentuh, true);
    kartu?.addEventListener("change", berubah, true);
    return () => {
      kartu?.removeEventListener("beforeinput", sebelum, true);
      kartu?.removeEventListener("focusin", sebelum, true);
      kartu?.removeEventListener("input", sentuh, true);
      kartu?.removeEventListener("change", berubah, true);
    };
  }, [open]);

  // Sesudah menyimpan, form yang tetap terbuka dengan isian DIGANTI/DIKOSONGKAN ("simpan & tambah lagi", tampilan hasil) =
  // titik awal baru. Isian yang masih sama tetap dijaga: bisa jadi simpannya gagal.
  const saatKirim = useRef(null);
  useEffect(() => {
    if (busy) { saatKirim.current = rekamIsian(cardRef.current); return; }
    if (saatKirim.current && !error && isianBeda(saatKirim.current, rekamIsian(cardRef.current))) {
      disentuh.current = false;
      potret();
    }
    saatKirim.current = null;
  }, [busy, error]);

  // Esc (komputer) & Kembali (HP) — lewat `useEscapeClose` (INV-UI-10), BUKAN pendengar sendiri.
  // Dulu modal ini memasang `keydown` sendiri: satu tekan Esc di dalam dropdown
  // KNSelect menutup dropdown-nya **dan** seluruh modal, jadi isian yang sudah
  // diketik (pemasok, gudang, 12 roll · 540 yard) HILANG. Kembaran INV-UI-01
  // untuk jalur papan tombol.
  useEscapeClose(jendela, tutup, busy);
  const z = useZLapis(jendela);   // yang terakhir dibuka tampil paling atas

  // Kunci scroll halaman di belakang selama modal terbuka.
  useEffect(() => {
    if (!jendela) return undefined;
    const sebelumnya = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    return () => { document.body.style.overflow = sebelumnya; };
  }, [jendela]);

  // Fokus ke isian pertama yang bisa diisi (bukan tombol) begitu modal terbuka. Isian yang letaknya di bawah layar tidak dituju:
  // jendela yang isinya dibaca dulu (daftar periksa) terbuka dari atas, dan HP tidak langsung memunculkan papan ketik.
  useEffect(() => {
    if (!jendela) return undefined;
    const t = setTimeout(() => {
      const el = cardRef.current?.querySelector(
        "input:not([type=hidden]):not([disabled]), textarea:not([disabled]), select:not([disabled])");
      const badan = cardRef.current?.querySelector(".kn-modal-body");
      const diBawah = el && badan && badan.clientHeight > 0 && el.getBoundingClientRect().bottom > badan.getBoundingClientRect().bottom;
      if (diBawah) cardRef.current.focus({ preventScroll: true });
      else el?.focus();
    }, 60);
    return () => clearTimeout(t);
  }, [jendela]);

  if (!open) return null;

  //: Bila layar menyerahkan aksinya ke FormModal → bungkus <form>; bila tidak, cukup <div>
  //: (isinya kemungkinan sudah komponen ber-<form> sendiri).
  const Wrapper = onSubmit ? "form" : "div";
  const kaki = typeof footer === "function" ? footer({ tutup }) : footer;

  const submit = (e) => {
    e?.preventDefault?.();
    if (busy || submitDisabled) return;
    onSubmit?.(e);
  };

  if (panel) {
    return (
      <Wrapper ref={cardRef} id={idForm} role="group" aria-label={title} data-testid={testId} className="grid grid-cols-[minmax(0,1fr)]"
        onClickCapture={tekan} onKeyDownCapture={tekan} {...(onSubmit ? { onSubmit: submit, noValidate: true } : {})}>
        <div data-testid={`${testId}-body`} className={panel.rapat ? undefined : "px-3.5 py-3"}><JendelaBiasa>{children}</JendelaBiasa></div>
        {panel.galat && createPortal(<><BentrokIsian usang={usang} testId={testId} />
          {lama && <p data-testid={`${testId}-belum-dijawab`} role="alert" className="notice-bar warning !mb-2">{TEKS_BELUM_DIJAWAB}</p>}
          {error && <p data-testid={`${testId}-error`} role="alert" className="kn-modal-error">{error}</p>}</>, panel.galat)}
        {panel.kaki && createPortal(kaki || (onSubmit && (
          <button type="submit" form={idForm} className="primary-button" data-kerja-utama data-testid={submitTestId || `${testId}-submit`}
            disabled={busy || submitDisabled}>{busy && <Loader2 size={14} className="animate-spin" />} {submitLabel}</button>
        )), panel.kaki)}
      </Wrapper>
    );
  }

  return (
    <JendelaPortal>
    <div className="modal-overlay kn-modal-overlay fixed inset-0 flex items-start justify-center overflow-y-auto p-4 sm:items-center" style={{ zIndex: z }}
      data-testid={`${testId}-overlay`} {...overlayDismiss(busy ? undefined : tutup)}>
      <div ref={cardRef} role="dialog" aria-modal="true" aria-label={title} tabIndex={-1}
        data-testid={testId}
        className={`kn-modal-card kn-form-modal outline-none flex max-h-[calc(100dvh-2rem)] w-full flex-col ${SIZES[size] || SIZES.md} my-auto`}
        onClickCapture={tekan} onKeyDownCapture={tekan}
        onClick={(e) => e.stopPropagation()}>
        {/* KEPALA — menempel supaya judul tetap terlihat saat isi di-scroll */}
        <div className="kn-modal-head z-10 shrink-0">
          <div className="kn-modal-titles">
            {Icon && <span className="kn-modal-icon"><Icon size={15} /></span>}
            <div className="min-w-0">
              <h3 data-testid={`${testId}-title`} className="kn-modal-title">{title}</h3>
              {subtitle && <p className="kn-modal-subtitle">{subtitle}</p>}
            </div>
          </div>
          <button type="button" className="icon-button btn-sm" aria-label="Tutup" title="Tutup (Esc)"
            data-testid={`${testId}-close`} onClick={tutup}>
            <X size={16} />
          </button>
        </div>

        {/* Badan modal dibungkus <form> HANYA bila layar ini menyerahkan aksinya ke
            FormModal (`onSubmit`). Bila isinya sudah komponen form sendiri (mis.
            `ApprovalRuleForm` yang punya <form> & tombolnya sendiri), membungkusnya lagi
            akan membuat FORM DI DALAM FORM — HTML tak sah dan tombol simpan bisa
            memicu submit ganda. */}
        <Wrapper className="kn-modal-main flex min-h-0 flex-1 flex-col" {...(onSubmit ? { onSubmit: submit, noValidate: true } : {})}>
          {/* BADAN — bisa di-scroll bila isian panjang */}
          <div className="kn-modal-body min-h-0 flex-1 overflow-y-auto px-[18px] py-4" data-testid={`${testId}-body`}>
            {children}
          </div>

          {/* KAKI — galat + aksi, menempel di bawah */}
          {(kaki || onSubmit) && (
            <div className="kn-modal-foot shrink-0">
              <BentrokIsian usang={usang} testId={testId} />
              {error && <p data-testid={`${testId}-error`} role="alert" className="kn-modal-error">{error}</p>}
              {kaki || (
                <div className="kn-modal-actions">
                  <button type="button" className="secondary-button"
                    data-testid={cancelTestId || `${testId}-cancel`} onClick={tutup} disabled={busy}>
                    {cancelLabel}
                  </button>
                  <button type="submit" className="primary-button"
                    data-testid={submitTestId || `${testId}-submit`}
                    disabled={busy || submitDisabled}>
                    {busy && <Loader2 size={14} className="animate-spin" />} {submitLabel}
                  </button>
                </div>
              )}
            </div>
          )}
        </Wrapper>
      </div>
    </div>
    </JendelaPortal>
  );
}
