/**
 * SchedulerWa (R6.5) — WhatsApp untuk pengingat: pengaturan (siapa, kapan, cara kirim) dan riwayat pesan.
 *
 * Mode simulasi: pesan TIDAK dikirim ke jaringan tetapi tercatat lengkap (tujuan + isi) di Riwayat pesan, jadi bisa
 * diperiksa sebelum penyedia sungguhan (Meta / Fonnte) dipasang.
 *
 * KP-T8 (KP-16) — setelah koneksi WhatsApp tunggal ada (`wa.connection_managed`), penyedia & kuncinya diatur di
 * Pengaturan › Sistem › WhatsApp: isian koneksi di sini diganti ringkasan hanya-baca + tautan, dan simpan hanya mengirim
 * isian pemakaian (server menolak isian koneksi).
 */
import { useState } from "react";
import { Eye, RotateCcw, Send } from "lucide-react";
import Button from "../../../components/Button";
import DetailPopup from "../../../components/DetailPopup";
import FilterSelect from "../../../components/FilterSelect";
import KNSelect from "../../../components/KNSelect";
import LinkCard from "../../../components/LinkCard";
import ListToolbar from "../../../components/ListToolbar";
import ResponsiveTable from "../../../components/ResponsiveTable";
import SearchInput from "../../../components/SearchInput";
import StatusBadge from "../../../components/StatusBadge";
import useListSearch from "../../../hooks/useListSearch";
import { roleLabel } from "../../../config/roles";
import { formatDateTime } from "../../../utils/formatters";
import Rincian from "../../settings/Rincian";

const PROVIDER_OPTS = [
  { value: "simulated", label: "Simulasi, tidak dikirim" },
  { value: "fonnte", label: "Fonnte" },
  { value: "meta_cloud", label: "Meta WhatsApp (resmi)" },
];
const namaPenyedia = (v) => PROVIDER_OPTS.find((o) => o.value === v)?.label || "Belum dipilih";
const SEVERITY_OPTS = [
  { value: "info", label: "Semua pemberitahuan" },
  { value: "warning", label: "Perhatian dan penting (disarankan)" },
  { value: "critical", label: "Hanya yang penting" },
];
// R6.6 — cara kirim: cegah staf kebanjiran satu pesan tiap pemberitahuan.
const MODE_OPTS = [
  { value: "instant", label: "Seketika, satu pesan tiap pemberitahuan" },
  { value: "digest", label: "Ringkasan harian, satu pesan sehari" },
];
const STATUS = { sent: ["Terkirim", "success"], simulated: ["Simulasi", "special"], failed: ["Gagal", "danger"] };
const Status = ({ o }) => <StatusBadge testId={`wa-status-${o.status}`} tone={(STATUS[o.status] || [])[1] || "neutral"} label={(STATUS[o.status] || [])[0] || "Menunggu"} />;

const Isian = ({ label, hint, children }) => (
  <div className="grid gap-1"><span className="form-label">{label}</span>{children}{hint ? <span className="text-fs-12 text-kn-text-2">{hint}</span> : null}</div>
);
const Centang = ({ testId, checked, onChange, disabled, children }) => (
  <label className="flex min-h-[40px] items-center gap-2 text-fs-14">
    <input data-testid={testId} type="checkbox" checked={checked} disabled={disabled} onChange={(e) => onChange(e.target.checked)} />
    <span>{children}</span>
  </label>
);

export function WaSettingsPanel({ wa, perms, saving, onSave, onTest, testing, onPreviewDigest }) {
  const [form, setForm] = useState({
    enabled: !!wa.enabled,
    provider: wa.provider || "simulated",
    pic_number: wa.pic_number || "",
    send_to_roles: wa.send_to_roles !== false,
    min_severity: wa.min_severity || "warning",
    delivery_mode: wa.delivery_mode || "instant",
    critical_bypass: wa.critical_bypass !== false,
    phone_number_id: wa.phone_number_id || "",
    template_name: wa.template_name || "",
    template_lang: wa.template_lang || "id",
    access_token: "",
    fonnte_token: "",
  });
  const [testPhone, setTestPhone] = useState(wa.pic_number || "");
  const set = (k, v) => setForm((f) => ({ ...f, [k]: v }));
  const managed = !!wa.connection_managed;   // KP-T8 — koneksi tunggal diatur di layar WhatsApp › Sambungan
  const conn = wa.connection || {};
  const tutup = !perms.configure;
  const penyedia = managed ? conn.provider : form.provider;

  const submit = () => {
    const payload = {
      enabled: form.enabled,
      pic_number: form.pic_number, send_to_roles: form.send_to_roles,
      min_severity: form.min_severity,
      delivery_mode: form.delivery_mode, critical_bypass: form.critical_bypass,
    };
    if (managed) { onSave(payload); return; }
    payload.provider = form.provider;
    if (form.provider === "meta_cloud") {
      payload.phone_number_id = form.phone_number_id;
      payload.template_name = form.template_name;
      payload.template_lang = form.template_lang;
    }
    // Kirim kunci HANYA bila diisi (kosong = jangan ubah yang tersimpan).
    if (form.access_token) payload.access_token = form.access_token;
    if (form.fonnte_token) payload.fonnte_token = form.fonnte_token;
    onSave(payload);
  };

  return (
    <div className="grid max-w-3xl gap-5" data-testid="wa-settings">
      <section className="grid gap-3">
        <h3 className="cfg-section-title">Pengingat lewat WhatsApp</h3>
        <Centang testId="wa-enabled-toggle" checked={form.enabled} disabled={tutup} onChange={(v) => set("enabled", v)}>Kirim pengingat lewat WhatsApp</Centang>
        {penyedia === "simulated" || !penyedia ? (
          <p className="cfg-pita warn" data-testid="wa-simulasi">Sambungan masih simulasi: pesan dicatat di Riwayat pesan, tidak dikirim ke siapa pun.</p>
        ) : null}
        <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
          <Isian label="Pemberitahuan yang dikirim">
            <KNSelect data-testid="wa-severity-select" value={form.min_severity} onValueChange={(v) => set("min_severity", v)} options={SEVERITY_OPTS} className="field" disabled={tutup} />
          </Isian>
          <Isian label="Cara kirim">
            <KNSelect data-testid="wa-mode-select" value={form.delivery_mode} onValueChange={(v) => set("delivery_mode", v)} options={MODE_OPTS} className="field" disabled={tutup} />
          </Isian>
        </div>
        {form.delivery_mode === "digest" ? (
          <Centang testId="wa-critical-bypass-toggle" checked={form.critical_bypass} disabled={tutup} onChange={(v) => set("critical_bypass", v)}>Yang penting tetap dikirim seketika, tidak menunggu ringkasan</Centang>
        ) : null}
        <div><Button icon={Eye} testId="wa-digest-preview" onClick={() => onPreviewDigest?.()}>Lihat contoh ringkasan hari ini</Button></div>
      </section>

      <section className="grid gap-3">
        <h3 className="cfg-section-title">Penerima</h3>
        <Centang testId="wa-roles-toggle" checked={form.send_to_roles} disabled={tutup} onChange={(v) => set("send_to_roles", v)}>Kirim ke nomor pengguna yang menjadi penerima tiap pengingat</Centang>
        <Isian label="Nomor tambahan" hint="Semua pengingat juga dikirim ke nomor ini. Kosongkan bila tidak perlu.">
          <input data-testid="wa-pic-input" className="field max-w-xs" inputMode="tel" value={form.pic_number} disabled={tutup} placeholder="mis. 0812xxxxxxx" onChange={(e) => set("pic_number", e.target.value)} />
        </Isian>
      </section>

      <section className="grid gap-3">
        <h3 className="cfg-section-title">Sambungan</h3>
        {managed ? (
          <div className="grid gap-2" data-testid="wa-connection-managed">
            <p className="text-fs-14">
              {conn.provider_label || namaPenyedia(conn.provider)}{conn.phone_number_id ? `, nomor pengirim ${conn.phone_number_id}` : ""}. Kunci {conn.has_access_token || conn.has_fonnte_token ? "sudah terisi" : "belum terisi"}.
            </p>
            <LinkCard testId="wa-connection-link" what="Sambungan WhatsApp" label="Atur sambungan" where="Pengaturan › Sistem › Integrasi & Audit" view="admin" />
          </div>
        ) : (
          <>
            <Isian label="Penyedia">
              <KNSelect data-testid="wa-provider-select" value={form.provider} onValueChange={(v) => set("provider", v)} options={PROVIDER_OPTS} className="field max-w-xs" disabled={tutup} />
            </Isian>
            {form.provider === "fonnte" ? (
              <Isian label="Kunci Fonnte" hint={wa.has_fonnte_token ? "Sudah tersimpan. Kosongkan bila tidak diganti." : "Lihat di Fonnte, menu Device, lalu Token."}>
                <input data-testid="wa-fonnte-token-input" type="password" autoComplete="new-password" className="field" disabled={tutup} value={form.fonnte_token} onChange={(e) => set("fonnte_token", e.target.value)} />
              </Isian>
            ) : null}
            {form.provider === "meta_cloud" ? (
              <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
                <Isian label="Nomor pengirim (Phone Number ID)">
                  <input data-testid="wa-phone-number-id-input" className="field" disabled={tutup} value={form.phone_number_id} placeholder="mis. 104561239581234" onChange={(e) => set("phone_number_id", e.target.value)} />
                </Isian>
                <Isian label="Kunci akses Meta" hint={wa.has_access_token ? "Sudah tersimpan. Kosongkan bila tidak diganti." : ""}>
                  <input data-testid="wa-access-token-input" type="password" autoComplete="new-password" className="field" disabled={tutup} value={form.access_token} onChange={(e) => set("access_token", e.target.value)} />
                </Isian>
                <Isian label="Nama template pesan" hint="Template berjenis Utility yang sudah disetujui Meta: isian 1 judul, isian 2 isi pengingat.">
                  <input data-testid="wa-template-input" className="field" disabled={tutup} value={form.template_name} placeholder="mis. erp_alert_internal" onChange={(e) => set("template_name", e.target.value)} />
                </Isian>
                <Isian label="Bahasa template">
                  <input data-testid="wa-template-lang-input" className="field" disabled={tutup} value={form.template_lang} onChange={(e) => set("template_lang", e.target.value)} />
                </Isian>
              </div>
            ) : null}
          </>
        )}
        {perms.configure ? (
          <Isian label="Coba kirim ke nomor">
            <div className="flex flex-wrap gap-2">
              <input data-testid="wa-test-phone-input" className="field max-w-xs flex-1" inputMode="tel" value={testPhone} placeholder="mis. 0812xxxxxxx" onChange={(e) => setTestPhone(e.target.value)} />
              <Button icon={Send} testId="wa-test-button" sibuk={testing} disabled={!testPhone.trim()} onClick={() => onTest(testPhone)}>Kirim pesan uji</Button>
            </div>
          </Isian>
        ) : null}
      </section>

      {perms.configure ? (
        <div className="flex flex-wrap items-center gap-2">
          <Button jenis="utama" testId="wa-save-button" sibuk={saving} onClick={submit}>Simpan</Button>
          {!managed && (wa.has_access_token || wa.has_fonnte_token) ? (
            <Button jenis="bahaya" testId="wa-clear-tokens" disabled={saving} onClick={() => onSave({ clear_tokens: true, provider: "simulated", enabled: form.enabled })}>Hapus kunci tersimpan</Button>
          ) : null}
        </div>
      ) : <p className="text-fs-13 text-kn-text-2">Anda dapat melihat, tetapi tidak dapat mengubah pengaturan WhatsApp.</p>}
    </div>
  );
}

const penerima = (o) => [o.to_name, o.to_role === "pic" ? "nomor tambahan" : o.to_role ? roleLabel(o.to_role) : ""].filter(Boolean).join(", ");

export function WaOutboxTable({ items, stats, loading, perms, busyId, onRetry, filter, onFilter }) {
  const [bukaId, setBukaId] = useState("");
  const srch = useListSearch(items || [], ["to", "to_name", "title", "text"], { testId: "wa-outbox", pageSize: 20 });
  const buka = (items || []).find((o) => o.id === bukaId);
  const ulangi = (o, di = "") => (perms.run && (di || o.status === "failed")
    ? <Button kecil={!di} icon={RotateCcw} sibuk={busyId === o.id} testId={`wa-retry-${o.id}${di}`} onClick={() => onRetry(o.id)}>Kirim ulang</Button> : null);
  const kolom = [
    { key: "created_at", header: "Waktu", mobile: "subtitle", render: (o) => formatDateTime(o.created_at) },
    { key: "title", header: "Isi pesan", mobile: "title", render: (o) => <span className="font-semibold" title={o.title}>{o.title || "Pesan uji"}</span> },
    { key: "to_name", header: "Penerima", mobile: "field", render: penerima },
    { key: "to", header: "Nomor", mobile: "field" },
    { key: "provider", header: "Lewat", mobile: "field", render: (o) => namaPenyedia(o.provider) },
    { key: "status", header: "Status", mobile: "badge", render: (o) => <Status o={o} /> },
  ];
  return (
    <div data-testid="wa-outbox">
      <ListToolbar testId="wa-outbox-bilah" count={`${srch.shown.length} dari ${stats?.total ?? 0} pesan`}>
        <SearchInput value={srch.q} onChange={srch.setQ} placeholder="Cari penerima, nomor, atau isi" testId="wa-outbox-search" />
        <FilterSelect testId="wa-outbox-filter" ariaLabel="Status" value={filter} onChange={onFilter}
          options={[{ key: "", label: "Semua status" }, ...["sent", "simulated", "failed"].map((k) => ({ key: k, label: STATUS[k][0], count: stats?.by_status?.[k] }))]} />
      </ListToolbar>
      <ResponsiveTable testId="wa-outbox-tabel" rows={srch.pageRows} columns={kolom} loading={loading} what="pesan" footer={srch.pager}
        rowTestId={(o) => `wa-row-${o.id}`} onRowClick={(o) => setBukaId(o.id)} activeKey={bukaId} actions={perms.run ? (o) => ulangi(o) : undefined}
        filtered={!!(srch.q.trim() || filter)} onReset={() => { srch.setQ(""); onFilter(""); }}
        empty={(srch.q.trim() || filter) ? null : <span data-testid="wa-outbox-empty">Belum ada pesan. Nyalakan pengingat WhatsApp di tab Pengaturan; pesan berikutnya tercatat di sini.</span>} />
      <DetailPopup open={!!buka} onClose={() => setBukaId("")} title={buka?.title || "Pesan uji"} testId="wa-rincian" maxWidth="max-w-xl"
        badges={buka ? <Status o={buka} /> : null} footer={buka ? ulangi(buka, "-rincian") : null}>
        {buka ? (
          <>
            <Rincian isi={[["Waktu", formatDateTime(buka.created_at)], ["Penerima", penerima(buka)], ["Nomor", buka.to], ["Lewat", namaPenyedia(buka.provider)],
              buka.error ? ["Sebab gagal", buka.error] : null]} />
            <h4 className="cfg-section-title mt-4">Isi lengkap</h4>
            <p className="whitespace-pre-wrap rounded-lg bg-kn-neutral-soft p-3 text-fs-13">{buka.text}</p>
          </>
        ) : null}
      </DetailPopup>
    </div>
  );
}
