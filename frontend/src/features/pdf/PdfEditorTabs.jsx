// PdfEditorTabs — panel editor (6 tab) untuk konfigurasi template PDF + branding entitas.
// Semua kontrol memakai komponen baku (Button, KNSelect, Switch, `field`).
// Fase 3 · P2 (L-01) — layar ini kini tab "Desainer PDF" di Template Dokumen (tingkat 1 = hub Dokumen & Cetak,
// tingkat 2 = PageTabs Template Dokumen). Bagian editor (Naskah/Layout/Kop/…) = tingkat 3 → FilterChips, bukan
// pil-tab ke-3; testid `pdf-tab-<id>` dipertahankan.
// KP-T6 — tab Kop Surat: identitas hanya-baca dari Profil PT (+ kotak teks kop lama dengan dua pilihan); saat
// "Berlaku untuk" = satu PT, hanya isian lapisan PT (`ptLayerKeys`) yang aktif — sisanya abu-abu "Diatur untuk semua PT.".
import { useRef, useState } from "react";
import { Tabs, TabsContent } from "@/components/ui/tabs";
import Button, { IconButton } from "../../components/Button";
import ErrorNotice from "../../components/ErrorNotice";
import FilterSelect from "../../components/FilterSelect";
import { Kotak } from "../../components/Kotak";
import OkNotice from "../../components/OkNotice";
import ResponsiveTable from "../../components/ResponsiveTable";
import StatusBadge from "../../components/StatusBadge";
import { Switch } from "@/components/ui/switch";
import KNSelect from "../../components/KNSelect";
import DecimalInput from "../../components/DecimalInput";
import {
  PAPER_SIZES, ORIENTATIONS, FONT_FAMILIES, FONT_SIZES, COLOR_PRESETS, EDITOR_TABS,
  HEADER_MODES, FOOTER_MODES, TABLE_GRIDS, SECTION_LABELS,
} from "./pdfConstants";
import PdfScriptTab from "./PdfScriptTab";
import { Plus, Trash2, Upload, ImageOff, AlertTriangle, CheckCircle2 } from "lucide-react";
import { formatDecimal } from "../../utils/formatters";

function Toggle({ label, checked, onChange, testId, hint, disabled = false }) {
  return (
    <label className={`flex items-center justify-between gap-3 rounded-lg border border-kn-divider px-3 py-2 ${disabled ? "opacity-60" : ""}`}>
      <span className="text-fs-13 font-medium">{label}{hint && <span className="block text-fs-12 font-normal text-kn-text-2">{hint}</span>}</span>
      <Switch checked={!!checked} onCheckedChange={onChange} data-testid={testId} disabled={disabled} />
    </label>
  );
}

/** KP-T6 — keterangan isian yang tidak bisa diatur per PT. */
function GroupOnlyNote({ testId }) {
  return (
    <p className="text-fs-12 text-kn-text-2" data-testid={testId}>
      Diatur untuk semua PT.
    </p>
  );
}

/** KP-T6 — identitas kop yang tercetak (hanya-baca, dari Profil PT) + kotak teks kop lama. */
function IdentityBlock({ branding, ptName, onResolve, resolving, canResolve, onOpenProfile }) {
  const conflicts = branding?.identity_conflicts || [];
  const rows = [["company_name", "Nama"], ["address", "Alamat"], ["npwp", "NPWP"], ["phone", "Telepon"],
    ["email", "Email"], ["tagline", "Slogan"], ["website", "Situs web"]];
  const fromProfile = branding?.identity_source !== "teks_lama";
  return (
    <div className="grid gap-2" data-testid="pdf-brand-identity">
      <div className="rounded-lg border border-kn-divider px-3 py-2">
        <div className="mb-1 flex flex-wrap items-center gap-2">
          <span className="text-fs-12 font-semibold text-kn-text-2">Identitas di kop</span>
          {onOpenProfile && (
            <Button kecil className="ml-auto" onClick={onOpenProfile} testId="pdf-brand-open-profile">Ubah di Profil PT</Button>
          )}
        </div>
        <dl className="grid grid-cols-[96px_minmax(0,1fr)] gap-x-2 gap-y-0.5 text-fs-12">
          {rows.map(([k, lbl]) => (
            <div key={k} className="contents" data-testid={`pdf-brand-identity-${k}`}>
              <dt className="text-kn-text-2">{lbl}</dt>
              <dd className="break-words text-kn-text">{(branding?.[k] && branding[k] !== "-") ? branding[k] : "Belum diisi"}</dd>
            </div>
          ))}
        </dl>
        <p className={`mt-1 flex items-center gap-1 text-fs-12 ${fromProfile ? "text-kn-success-text" : "text-kn-warning-text"}`}
          data-testid="pdf-brand-identity-source">
          {fromProfile ? <CheckCircle2 size={13} className="shrink-0" /> : <AlertTriangle size={13} className="shrink-0" />}
          <span>{fromProfile ? "Diambil dari Profil PT." : "Masih memakai teks kop lama sampai dipilih di bawah."}</span>
        </p>
      </div>
      {conflicts.length > 0 && (
        <div className="rounded-lg border border-kn-warning-text bg-kn-warning-soft px-3 py-2" data-testid="pdf-brand-conflicts">
          <p className="flex items-center gap-1.5 text-fs-13 font-bold text-kn-warning-text">
            <AlertTriangle size={14} /> Kop PT ini masih memakai teks lama
          </p>
          <p className="mt-0.5 text-fs-12 text-kn-text">
            Teks kop {ptName} berbeda dari Profil PT. Sampai Anda memilih, dokumen tetap mencetak teks lama.
          </p>
          <div className="mt-2">
            <ResponsiveTable testId="pdf-brand-conflicts-table" what="isian" rows={conflicts} rowKey="field" rowTestId={(c) => `pdf-brand-conflict-${c.field}`}
              columns={[
                { key: "label", header: "Isian", mobile: "title" },
                { key: "print_value", header: "Yang tercetak sekarang", wrap: true, mobileWrap: true, render: (c) => c.print_value || "Kosong" },
                { key: "profile_value", header: "Di Profil PT", wrap: true, mobileWrap: true, render: (c) => c.profile_value || "Kosong" },
              ]} />
          </div>
          {canResolve ? (
            <div className="mt-2 flex flex-wrap gap-2">
              <Button disabled={resolving} onClick={() => onResolve("pakai_profil")} testId="pdf-brand-use-profile">Pakai data Profil PT</Button>
              <Button disabled={resolving} onClick={() => onResolve("salin_ke_profil")} testId="pdf-brand-copy-to-profile">Salin teks kop ke Profil PT</Button>
            </div>
          ) : (
            <p className="mt-1.5 text-fs-12 text-kn-text-2" data-testid="pdf-brand-conflicts-noaccess">
              Untuk memilih, Anda perlu akses mengubah template PDF dan Profil PT.
            </p>
          )}
        </div>
      )}
    </div>
  );
}

function ImageUpload({ label, hint, src, onFile, onRemove, testId }) {
  const ref = useRef(null);
  return (
    <Row label={label} hint={hint}>
      <div className="flex items-center gap-3">
        <div className="flex h-16 min-w-[64px] max-w-[220px] items-center justify-center overflow-hidden rounded-md border border-kn-divider bg-kn-neutral-soft px-1">
          {src ? <img src={src} alt={label} className="max-h-full max-w-full object-contain" /> : <ImageOff size={20} className="text-kn-text-2" />}
        </div>
        <div className="flex flex-col gap-1">
          <input ref={ref} type="file" accept="image/png,image/jpeg,image/webp" className="hidden"
            onChange={(e) => e.target.files?.[0] && onFile(e.target.files[0])} data-testid={`${testId}-input`} />
          <Button kecil icon={Upload} onClick={() => ref.current?.click()} testId={`${testId}-upload`}>Unggah</Button>
          {src && <Button jenis="teks" kecil onClick={onRemove} testId={`${testId}-remove`}>Hapus</Button>}
        </div>
      </div>
    </Row>
  );
}

function Row({ label, hint, children }) {
  return (
    <div className="grid gap-1">
      <label className="field-label !mb-0">{label}</label>
      {children}
      {hint && <p className="text-fs-12 text-kn-text-2 leading-snug">{hint}</p>}
    </div>
  );
}

function ColorField({ value, onChange, testId }) {
  return (
    <div className="flex items-center gap-2">
      <input
        type="color" value={value || "#0058CC"} onChange={(e) => onChange(e.target.value)}
        className="h-9 w-12 cursor-pointer rounded-md border border-kn-divider bg-white p-0.5"
        data-testid={testId}
        aria-label="Pilih warna"
      />
      <input
        type="text" value={value || ""} onChange={(e) => onChange(e.target.value)}
        className="field !w-[110px]"
        data-testid={testId ? `${testId}-hex` : undefined}
      />
      <div className="flex items-center gap-1">
        {COLOR_PRESETS.map((c) => (
          <button key={c} type="button" onClick={() => onChange(c)} title={c}
            className="h-5 w-5 rounded-full border border-black/10 transition-transform hover:scale-110"
            style={{ background: c }} />
        ))}
      </div>
    </div>
  );
}

export default function PdfEditorTabs({
  config, patch, branding,
  onLogoFile, onRemoveLogo, onSaveBranding, savingBrand, brandingMsg, brandingErr, newLogoPreview,
  onImageFile, newImages = {}, placeholders = [], defaultEffective = null, isDefault = false,
  ptScope = false, ptLayerKeys = [], groupConfig = null, ptName = "PT ini",
  onResolveIdentity, resolving = false, canResolveIdentity = false, onOpenProfile = null,
}) {
  const fileRef = useRef(null);
  const [part, setPart] = useState("layout");
  const cf = config || {};
  const patchNested = (group, k, v) => patch(group, { ...(cf[group] || {}), [k]: v });
  const tb = cf.table || {};
  const sec = cf.sections || {};
  // Penanda "berbeda dari bawaan" per kunci (pola override sipro) — hanya di jenis dokumen.
  const differs = (k) => !ptScope && !isDefault && defaultEffective && JSON.stringify(cf[k]) !== JSON.stringify(defaultEffective[k]);
  const Diff = ({ k }) => differs(k) ? <span className="ml-1 rounded bg-kn-warning-soft px-1 text-fs-12 font-bold text-kn-warning-text" title="Menimpa bawaan seluruh dokumen">menimpa</span> : null;
  // KP-T6 — lapisan PT: isian di luar `ptLayerKeys` dikunci; yang berbeda dari aturan semua PT diberi tanda.
  const locked = (k) => ptScope && !ptLayerKeys.includes(k);
  const ptDiffers = (k) => ptScope && ptLayerKeys.includes(k) && groupConfig
    && JSON.stringify(cf[k] ?? null) !== JSON.stringify(groupConfig[k] ?? null);
  const PtMark = ({ k }) => (ptDiffers(k) ? (
    <span className="ml-1 inline-flex items-center gap-1 normal-case tracking-normal" data-testid={`pdf-pt-mark-${k}`}>
      <StatusBadge tone="special" label="khusus PT ini" />
      <Button jenis="teks" kecil onClick={() => patch(k, groupConfig[k])} testId={`pdf-pt-revert-${k}`}>Kembali ke aturan semua PT</Button>
    </span>
  ) : null);
  const img = (key) => (newImages[key] !== undefined ? newImages[key] : branding?.[`${key.replace("_b64", "")}_src`] || "");

  // ── custom fields helpers ───────────────────────────────
  const customFields = cf.custom_fields || [];
  const setCustom = (arr) => patch("custom_fields", arr);
  const addCustom = () => setCustom([...customFields, { label: "", value: "" }]);
  const updCustom = (i, k, v) => setCustom(customFields.map((r, idx) => (idx === i ? { ...r, [k]: v } : r)));
  const delCustom = (i) => setCustom(customFields.filter((_, idx) => idx !== i));

  // ── signature slots helpers ─────────────────────────────
  const sigs = cf.signature_slots || [];
  const setSigs = (arr) => patch("signature_slots", arr);
  const addSig = () => setSigs([...sigs, { label: "", role: "", name: "", show_stamp: false }]);
  const updSig = (i, k, v) => setSigs(sigs.map((r, idx) => (idx === i ? { ...r, [k]: v } : r)));
  const delSig = (i) => setSigs(sigs.filter((_, idx) => idx !== i));

  // ── hidden fields (comma separated) ─────────────────────
  const hiddenStr = (cf.hidden_fields || []).join(", ");
  const setHidden = (str) => patch("hidden_fields", str.split(",").map((s) => s.trim()).filter(Boolean));

  const logoSrc = newLogoPreview || branding?.logo_src || "";

  return (
    <Kotak tepi testId="pdf-editor">
      <Tabs value={part} onValueChange={setPart} className="w-full">
        <div className="flex items-center gap-2 border-b border-kn-divider px-4 py-2 text-fs-13">
          <span className="shrink-0 font-semibold text-kn-text">Yang diatur</span>
          <FilterSelect testId="pdf-editor-parts" ariaLabel="Bagian editor PDF" className="flex-1"
            value={part} onChange={(k) => k && setPart(k)} options={EDITOR_TABS.map((t) => ({ key: t.id, label: t.label }))} />
        </div>

        <div className="grid gap-3 p-4">
          {/* ── NASKAH (placeholder) ───────────────────────── */}
          <TabsContent value="naskah" className="mt-0">
            <PdfScriptTab config={cf} patch={patch} placeholders={placeholders} mark={(k) => <PtMark k={k} />} />
          </TabsContent>

          {/* ── LAYOUT ─────────────────────────────────────── */}
          <TabsContent value="layout" className="mt-0">
            {ptScope && <GroupOnlyNote testId="pdf-group-only-layout" />}
            <fieldset disabled={ptScope} className={`grid gap-3 ${ptScope ? "mt-2 opacity-60" : ""}`} data-testid="pdf-fieldset-layout">
            <Row label={<>Kop surat<Diff k="header_mode" /></>} hint="Pilih tanpa kop untuk kertas yang sudah berkop.">
              <KNSelect value={cf.header_mode || "system"} onValueChange={(v) => patch("header_mode", v)} options={HEADER_MODES} className="field" data-testid="pdf-header-mode" />
            </Row>
            <Row label={<>Kaki halaman<Diff k="footer_mode" /></>}>
              <KNSelect value={cf.footer_mode || "text"} onValueChange={(v) => patch("footer_mode", v)} options={FOOTER_MODES} className="field" data-testid="pdf-footer-mode" />
            </Row>
            <Row label={<>Bagian dokumen<Diff k="sections" /></>} hint="Bagian yang dimatikan tidak dicetak. Angkanya tidak berubah.">
              <div className="grid gap-1.5">
                {SECTION_LABELS.map(([k, lbl]) => (
                  <Toggle key={k} label={lbl} checked={sec[k] !== false} onChange={(v) => patchNested("sections", k, v)} testId={`pdf-section-${k}`} />
                ))}
              </div>
            </Row>
            <Row label="Ukuran kertas">
              <KNSelect value={cf.paper_size || "A4"} onValueChange={(v) => patch("paper_size", v)}
                options={PAPER_SIZES} className="field" data-testid="pdf-paper-size" />
            </Row>
            <Row label="Orientasi">
              <KNSelect value={cf.orientation || "portrait"} onValueChange={(v) => patch("orientation", v)}
                options={ORIENTATIONS} className="field" data-testid="pdf-orientation" />
            </Row>
            <Row label="Margin (mm)" hint="Urutannya atas, kanan, bawah, kiri.">
              <div className="grid grid-cols-4 gap-2">
                {["margin_top", "margin_right", "margin_bottom", "margin_left"].map((k) => (
                  <DecimalInput key={k} min="0" max="60" className="field w-full text-center"
                    value={cf[k] ?? 0} onChange={(v) => patch(k, Number(v))}
                    data-testid={`pdf-${k}`} />
                ))}
              </div>
            </Row>
            <Row label="Judul dokumen" hint="Kosongkan untuk memakai judul bawaan dokumen.">
              <input type="text" className="field w-full" value={cf.title_override || ""}
                onChange={(e) => patch("title_override", e.target.value)}
                placeholder="Contoh: SURAT PESANAN" data-testid="pdf-title-override" />
            </Row>
            <label className="flex items-center justify-between gap-3 rounded-lg border border-kn-divider px-3 py-2">
              <span className="text-fs-13 font-medium">Tampilkan logo perusahaan</span>
              <Switch checked={!!cf.show_logo} onCheckedChange={(v) => patch("show_logo", v)} data-testid="pdf-show-logo" />
            </label>
            <label className="flex items-center justify-between gap-3 rounded-lg border border-kn-divider px-3 py-2">
              <span className="text-fs-13 font-medium">Tampilkan nominal dalam huruf (terbilang)</span>
              <Switch checked={!!cf.show_terbilang} onCheckedChange={(v) => patch("show_terbilang", v)} data-testid="pdf-show-terbilang" />
            </label>
            </fieldset>
          </TabsContent>

          {/* ── KOP SURAT (branding per entitas) ───────────── */}
          <TabsContent value="kop" className="grid gap-3 mt-0">
            <p className="text-fs-12 text-kn-text-2">Nama, alamat, NPWP, dan kontak di kop diambil dari Profil PT. Logo, gambar kop, dan cap disimpan di sini, untuk tiap PT.</p>
            <IdentityBlock branding={branding} ptName={ptName} onResolve={onResolveIdentity} resolving={resolving}
              canResolve={canResolveIdentity} onOpenProfile={onOpenProfile} />
            <ImageUpload label="Gambar kop" hint="PNG atau JPG selebar halaman, paling besar 1 MB. Dipakai bila Kop surat di Tata letak memakai gambar." src={img("header_image_b64")} onFile={(f) => onImageFile("header_image_b64", f)} onRemove={() => onImageFile("header_image_b64", null)} testId="pdf-brand-header-image" />
            <ImageUpload label="Gambar kaki halaman" hint="Selebar halaman, paling besar 1 MB." src={img("footer_image_b64")} onFile={(f) => onImageFile("footer_image_b64", f)} onRemove={() => onImageFile("footer_image_b64", null)} testId="pdf-brand-footer-image" />
            <ImageUpload label="Cap perusahaan (stempel)" hint="PNG transparan. Muncul di tanda tangan yang mencentang “Cap”." src={img("stamp_b64")} onFile={(f) => onImageFile("stamp_b64", f)} onRemove={() => onImageFile("stamp_b64", null)} testId="pdf-brand-stamp" />
            <Row label="Logo" hint="PNG atau JPG, sebaiknya di bawah 200 KB.">
              <div className="flex items-center gap-3">
                <div className="flex h-16 w-16 items-center justify-center overflow-hidden rounded-md border border-kn-divider bg-kn-neutral-soft">
                  {logoSrc ? <img src={logoSrc} alt="logo" className="max-h-full max-w-full object-contain" /> : <ImageOff size={20} className="text-kn-text-2" />}
                </div>
                <div className="flex flex-col gap-1">
                  <input ref={fileRef} type="file" accept="image/png,image/jpeg,image/webp" className="hidden"
                    onChange={(e) => e.target.files?.[0] && onLogoFile(e.target.files[0])} data-testid="pdf-brand-logo-input" />
                  <Button kecil icon={Upload} onClick={() => fileRef.current?.click()} testId="pdf-brand-logo-upload">Unggah logo</Button>
                  {logoSrc && <Button jenis="teks" kecil onClick={onRemoveLogo} testId="pdf-brand-logo-remove">Hapus logo</Button>}
                </div>
              </div>
            </Row>
            <OkNotice message={brandingMsg} />
            <ErrorNotice message={brandingErr} />
            <div className="flex flex-wrap items-center gap-2 pt-1">
              <Button sibuk={savingBrand} onClick={onSaveBranding} disabled={savingBrand} testId="pdf-brand-save">Simpan logo dan gambar</Button>
              <span className="text-fs-12 text-kn-text-2">Berlaku untuk semua dokumen PT ini. Pratinjau memakai gambar baru sesudah disimpan.</span>
            </div>
          </TabsContent>

          {/* ── FONT & WARNA ───────────────────────────────── */}
          <TabsContent value="typografi" className="mt-0">
            {ptScope && <GroupOnlyNote testId="pdf-group-only-typografi" />}
            <fieldset disabled={ptScope} className={`grid gap-3 ${ptScope ? "mt-2 opacity-60" : ""}`}>
            <Row label="Jenis huruf">
              <KNSelect value={cf.font_family || "'DejaVu Sans'"} onValueChange={(v) => patch("font_family", v)}
                options={FONT_FAMILIES} className="field" data-testid="pdf-font-family" />
            </Row>
            <Row label="Ukuran huruf dasar">
              <KNSelect value={String(cf.font_size || 10)} onValueChange={(v) => patch("font_size", Number(v))}
                options={FONT_SIZES} className="field !w-[140px]" data-testid="pdf-font-size" />
            </Row>
            <Row label="Warna utama" hint="Judul, garis kop, dan kepala tabel.">
              <ColorField value={cf.color_primary} onChange={(v) => patch("color_primary", v)} testId="pdf-color-primary" />
            </Row>
            <Row label="Warna aksen" hint="Teks isi dan label.">
              <ColorField value={cf.color_accent} onChange={(v) => patch("color_accent", v)} testId="pdf-color-accent" />
            </Row>
            </fieldset>
          </TabsContent>

          {/* ── TABEL (gaya tabel rincian) ─────────────────── */}
          <TabsContent value="tabel" className="mt-0">
            {ptScope && <GroupOnlyNote testId="pdf-group-only-tabel" />}
            <fieldset disabled={ptScope} className={`grid gap-3 ${ptScope ? "mt-2 opacity-60" : ""}`}>
            <Row label={<>Garis tabel<Diff k="table" /></>} hint="Transparan cocok untuk kertas berkop dengan garis cetakan sendiri.">
              <KNSelect value={tb.grid || "full"} onValueChange={(v) => patchNested("table", "grid", v)} options={TABLE_GRIDS} className="field" data-testid="pdf-table-grid" />
            </Row>
            <Toggle label="Cetak nama kolom (kepala tabel)" checked={tb.show_header !== false} onChange={(v) => patchNested("table", "show_header", v)} testId="pdf-table-show-header" />
            <Toggle label="Kepala tabel berwarna aksen" checked={tb.header_fill !== false} onChange={(v) => patchNested("table", "header_fill", v)} testId="pdf-table-header-fill" />
            <Toggle label="Baris berselang warna" checked={!!tb.zebra} onChange={(v) => patchNested("table", "zebra", v)} testId="pdf-table-zebra" />
            <Toggle label="Sorot baris total" checked={tb.total_highlight !== false} onChange={(v) => patchNested("table", "total_highlight", v)} testId="pdf-table-total-highlight" />
            <div className="grid grid-cols-2 gap-2">
              <Row label="Ukuran huruf tabel (pt)">
                <DecimalInput min="6" max="14" className="field w-full" value={tb.font_size ?? 9} onChange={(v) => patchNested("table", "font_size", Number(v))} data-testid="pdf-table-font-size" />
              </Row>
              <Row label="Warna garis">
                <ColorField value={tb.grid_color || "#bbbbbb"} onChange={(v) => patchNested("table", "grid_color", v)} testId="pdf-table-grid-color" />
              </Row>
            </div>
            </fieldset>
          </TabsContent>

          {/* ── FIELD (custom + hidden) ────────────────────── */}
          <TabsContent value="field" className="mt-0">
            {ptScope && <GroupOnlyNote testId="pdf-group-only-field" />}
            <fieldset disabled={ptScope} className={`grid gap-3 ${ptScope ? "mt-2 opacity-60" : ""}`}>
            <div className="flex items-center justify-between">
              <span className="text-fs-12 font-semibold text-kn-text-2">Isian tambahan</span>
              <Button kecil icon={Plus} onClick={addCustom} testId="pdf-custom-add">Tambah</Button>
            </div>
            {customFields.length === 0 && <p className="text-fs-12 text-kn-text-2">Belum ada isian tambahan. Isian ini tercetak di bagian info dokumen.</p>}
            {customFields.length > 0 && (
              <div className="flex items-center gap-2 text-fs-12 font-semibold text-kn-text-2" aria-hidden="true">
                <span className="flex-1">Label</span><span className="flex-1">Nilai</span><span className="w-8" />
              </div>
            )}
            <div className="grid gap-2">
              {customFields.map((r, i) => (
                <div key={i} className="flex items-center gap-2" data-testid={`pdf-custom-row-${i}`}>
                  <input className="field min-w-0 flex-1" aria-label={`Label isian ${i + 1}`} placeholder="Contoh: No. kontrak" value={r.label} onChange={(e) => updCustom(i, "label", e.target.value)} />
                  <input className="field min-w-0 flex-1" aria-label={`Nilai isian ${i + 1}`} placeholder="Contoh: KTR-2026-01" value={r.value} onChange={(e) => updCustom(i, "value", e.target.value)} />
                  <IconButton icon={Trash2} label="Hapus isian" onClick={() => delCustom(i)} testId={`pdf-custom-del-${i}`} />
                </div>
              ))}
            </div>
            <Row label="Sembunyikan baris info dokumen" hint="Tulis label baris info (di bawah judul dokumen) yang tidak ingin dicetak, pisahkan dengan koma. Contoh: Termin, Referensi">
              <input className="field w-full" value={hiddenStr} onChange={(e) => setHidden(e.target.value)} data-testid="pdf-hidden-fields" />
            </Row>
            </fieldset>
          </TabsContent>

          {/* ── TANDA TANGAN (slots) ───────────────────────── */}
          <TabsContent value="ttd" className="grid gap-3 mt-0">
            <div className="flex items-center justify-between">
              <span className="text-fs-12 font-semibold text-kn-text-2">Tanda tangan<PtMark k="signature_slots" /></span>
              <Button kecil icon={Plus} onClick={addSig} testId="pdf-sig-add">Tambah tanda tangan</Button>
            </div>
            {sigs.length === 0 && <p className="text-fs-12 text-kn-text-2">Belum diatur, jadi dokumen memakai tanda tangan bawaannya. Tambahkan untuk menggantinya.</p>}
            {sigs.length > 0 && (
              <div className="grid grid-cols-[1fr_1fr_1fr_auto_auto] gap-2 text-fs-12 font-semibold text-kn-text-2" aria-hidden="true">
                <span>Label</span><span>Peran / jabatan</span><span>Nama</span><span>Cap</span><span className="w-8" />
              </div>
            )}
            <div className="grid gap-2">
              {sigs.map((r, i) => (
                <div key={i} className="grid grid-cols-[1fr_1fr_1fr_auto_auto] items-center gap-2" data-testid={`pdf-sig-row-${i}`}>
                  <input className="field w-full min-w-0" aria-label={`Label slot ${i + 1}`} placeholder="Contoh: Hormat kami" value={r.label} onChange={(e) => updSig(i, "label", e.target.value)} />
                  <input className="field w-full min-w-0" aria-label={`Peran slot ${i + 1}`} placeholder="Contoh: Keuangan" value={r.role} onChange={(e) => updSig(i, "role", e.target.value)} />
                  <input className="field w-full min-w-0" aria-label={`Nama slot ${i + 1}`} placeholder="Contoh: Dewi" value={r.name} onChange={(e) => updSig(i, "name", e.target.value)} />
                  <label className="flex items-center gap-1 text-fs-12 whitespace-nowrap" title="Tempel cap perusahaan di slot ini"><input type="checkbox" checked={!!r.show_stamp} onChange={(e) => updSig(i, "show_stamp", e.target.checked)} data-testid={`pdf-sig-stamp-${i}`} /> Cap</label>
                  <IconButton icon={Trash2} label="Hapus tanda tangan" onClick={() => delSig(i)} testId={`pdf-sig-del-${i}`} />
                </div>
              ))}
            </div>
          </TabsContent>

          {/* ── FOOTER / WATERMARK ─────────────────────────── */}
          <TabsContent value="footer" className="grid gap-3 mt-0">
            <Toggle label="Nomor halaman (Hal. 1 / 2)" checked={cf.show_page_numbers !== false} onChange={(v) => patch("show_page_numbers", v)} testId="pdf-show-page-numbers" hint={locked("show_page_numbers") ? "Diatur untuk semua PT." : undefined} disabled={locked("show_page_numbers")} />
            <Toggle label={<>Tempat &amp; tanggal sebelum tanda tangan<PtMark k="show_place_date" /></>} hint="Contoh: Bandung, 03 Sep 2026" checked={!!cf.show_place_date} onChange={(v) => patch("show_place_date", v)} testId="pdf-show-place-date" />
            {cf.show_place_date && <Row label={<>Tempat<PtMark k="place" /></>}><input className="field w-full" value={cf.place || ""} onChange={(e) => patch("place", e.target.value)} placeholder="Bandung" data-testid="pdf-place" /></Row>}
            <Toggle label="Catatan meterai di slot tanda tangan pertama" checked={!!cf.show_materai} onChange={(v) => patch("show_materai", v)} testId="pdf-show-materai" hint={locked("show_materai") ? "Diatur untuk semua PT." : undefined} disabled={locked("show_materai")} />
            {cf.show_materai && <Row label="Teks meterai" hint={locked("materai_note") ? "Diatur untuk semua PT." : undefined}><input className="field w-full" value={cf.materai_note || ""} onChange={(e) => patch("materai_note", e.target.value)} data-testid="pdf-materai-note" disabled={locked("materai_note")} /></Row>}
            <Toggle label="Catatan “dihasilkan oleh sistem” di kaki dokumen" checked={!!cf.show_generated_note} onChange={(v) => patch("show_generated_note", v)} testId="pdf-show-generated-note" hint={locked("show_generated_note") ? "Diatur untuk semua PT." : undefined} disabled={locked("show_generated_note")} />
            <Row label={<>Teks kaki halaman<PtMark k="footer_text" /></>} hint="Muncul di bagian bawah setiap halaman.">
              <input className="field w-full" value={cf.footer_text || ""} onChange={(e) => patch("footer_text", e.target.value)}
                placeholder="Contoh: Dokumen ini sah tanpa tanda tangan basah." data-testid="pdf-footer-text" />
            </Row>
            <Row label={<>Tanda air<PtMark k="watermark_text" /></>} hint="Teks miring transparan di tengah halaman. Kosongkan untuk menonaktifkan.">
              <input className="field w-full" value={cf.watermark_text || ""} onChange={(e) => patch("watermark_text", e.target.value)}
                placeholder="Contoh: SALINAN" data-testid="pdf-watermark-text" />
            </Row>
            {cf.watermark_text && <Row label={<>{`Ketebalan tanda air (${formatDecimal(cf.watermark_opacity ?? 6)}%)`}<PtMark k="watermark_opacity" /></>}>
              <input type="range" min="1" max="40" value={cf.watermark_opacity ?? 6} onChange={(e) => patch("watermark_opacity", Number(e.target.value))} data-testid="pdf-watermark-opacity" className="w-full" />
            </Row>}
          </TabsContent>
        </div>
      </Tabs>
    </Kotak>
  );
}
