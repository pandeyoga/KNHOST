/**
 * SettingCard — kartu satu setting di Pusat Pengaturan.
 *
 * Menjawab kebingungan user dengan menampilkan 5 hal SEKALIGUS, bukan hanya field kosong:
 *   1. Label awam + nilai efektif  2. "Artinya:"  3. "Kalau diubah:"
 *   4. Contoh angka konkret        5. Badge lapisan asal + status sambungan
 * Plus 4 aksi: Kenapa nilainya begini? · Coba dulu · Riwayat · Berlaku sejak.
 *
 * KF-T3 (L6) — nilai yang tampil = nilai yang DIPAKAI MESIN. Bila aturan lain menimpanya (`item.overridden_by`, mis.
 * PT bukan PKP → tarif PPN 0), kartu menulis siapa yang menimpa dan nilai tersimpan yang tidak dipakai. Tiap baris
 * jadwal menyebut cakupannya dan bisa dibatalkan (`onCancelScheduled`) oleh yang boleh mengubah kunci itu.
 *
 * KF-T4 (KF-12, KF-UX) — tombol "Default" dihapus. Pengembali nilai berarti persis seperti labelnya:
 *   · Satu PT, PT punya nilai sendiri → **Ikuti nilai grup** (cabut nilai PT; `onClearEntity`)
 *   · Satu PT, PT mengikuti grup → keterangan "Mengikuti nilai grup" (tanpa tombol)
 *   · Satu PT, nilai ≠ bawaan → tautan **Pakai nilai bawaan sistem untuk PT ini** (`onReset(item, "entity")`)
 *   · Semua PT, nilai ≠ bawaan → **Pakai nilai bawaan sistem** (`onReset(item, "global")`)
 * Dialog konfirmasi + alasan ada di `useSettingsBrowser` (SettingsHub). Simpan mati sampai alasan terisi bila wajib;
 * draf/alasan/jadwal dikosongkan saat cakupan berganti. `collapsible` = kartu ringkas satu baris yang terbuka saat
 * diklik (daftar di SettingsBrowser); tanpa itu kartu selalu terbuka.
 *
 * Pola UI (`docs/blueprint/04_POLA_UI.md` §2.D, pemilik 16 Nov — M43 "bertele-tele"): mode daftar = SATU BARIS per
 * pengaturan (nama · ? · nilai · asal) dalam satu kartu bergaris pemisah; dibuka di tempat → nilai + isian + Simpan
 * dulu. Penjelasan (Artinya · Kalau diubah · Contoh · Bisa dibedakan · detail teknis) tetap ada di registri, dibaca
 * lewat ikon ? dan tombol "Penjelasan" — tidak lagi dipajang terbuka. Lencana sambungan hanya tampil bila TIDAK tersambung.
 *
 * G7-L6 (gambar contoh pemilik) — nilai tebal rata kanan, asalnya teks biasa, tautan Ubah atau Tutup di ujung baris
 * (Lihat bila tidak boleh mengubah). Lencana tingkat risiko di setiap baris diganti satu ikon kecil, hanya untuk aturan
 * yang benar-benar berisiko (`tanda_risiko` dari registri); akibat mengubah ditulis di ikon ? dan di bawah isian.
 */
import { useEffect, useState } from "react";
import {
  Layers, FlaskConical, History, Save, RotateCcw, Info, Zap,
  CalendarClock, ShieldAlert, Ban, ChevronDown, ChevronUp, ExternalLink, Lightbulb,
} from "lucide-react";
import SettingEditor from "./SettingEditor";
import { ScopedRulesSummary } from "./ScopedRulesSection";   // KF-T5
import LocationRulesPanel from "./LocationRulesPanel";   // G3-B (4e) — nilai per lokasi di dalam PT
import BerlakuSejakModal, { waktuBerlaku } from "./BerlakuSejakModal";   // G3-B (P1-I3) — simpan kunci bertanggal
import SettingKeyExtra from "./SettingKeyExtra";   // PY-T3 — keterangan/tautan khusus kunci (L6)
import KNDateTimePicker from "@/components/KNDateTimePicker";
import { entityShortById } from "../../../utils/entityLabel";
import { useAppNav } from "../../../context/AppNavContext";
import { askConfirm } from "../../../services/confirmService";
import { openConfig } from "./configDeepLink";
import { HelpTip } from "../../../components/ListPageParts";
import {
  cleanCfgText, formatValue, isDeprecatedSetting, KETERANGAN_BERTANGGAL, peringatanUbah, SCOPE_CAN,
  WIRING_LABEL, WIRING_TONE,
} from "./configApi";

/** KF-T3 — cakupan satu baris jadwal untuk manusia: "Semua PT" atau nama PT (bukan id). */
const SCHED_SCOPE = { customer: "Pelanggan tertentu", supplier: "Pemasok tertentu", product: "Produk tertentu",
  location: "Lokasi tertentu",   // G3-B (4e)
  document: "Dokumen tertentu" };
function scheduleScopeLabel(s, entities = []) {
  if (!s?.scope_type || s.scope_type === "global") return "Semua PT";
  if (s.scope_type === "entity") return entityShortById(entities, s.scope_id, "PT");
  return SCHED_SCOPE[s.scope_type] || "Cakupan khusus";
}

const same = (a, b) => JSON.stringify(a) === JSON.stringify(b);

/** KF-T4 — lencana asal: "Bawaan sistem" · "Aturan grup" · "Khusus {nama PT}". */
export function originLabel(item, scopeLabel = "") {
  const l = item.source_layer;
  if (l === "code_default") return "Bawaan sistem";
  if (l === "global" || l === "legacy_global") return "Aturan grup";
  if (l === "entity" || l === "legacy_entity") return scopeLabel ? `Khusus ${scopeLabel}` : "Khusus PT";
  if (l === "location") return "Khusus lokasi";   // G3-B (4e)
  return item.source_label || "";
}

export default function SettingCard({
  item, scopeType, scopeId, scopeLabel = "", wiring, canEdit, onSave, onReset,
  onClearEntity, onWhy, onSimulate, onHistory, onCancelScheduled, entities = [],
  collapsible = false, open: openProp, onToggle, onDirty, onPickEntity, restore, peers = null,
}) {
  const nav = useAppNav();
  const [draft, setDraft] = useState(undefined);
  const [reason, setReason] = useState("");
  const [effFrom, setEffFrom] = useState("");
  const [showSched, setShowSched] = useState(false);
  const [showMore, setShowMore] = useState(false);
  const [busy, setBusy] = useState(false);
  const [usang, setUsang] = useState("");   // P1-C — orang lain sudah mengubah pengaturan ini sejak kartunya terbuka
  const [tanyaTanggal, setTanyaTanggal] = useState(false);   // G3-B (P1-I3) — dialog Berlaku sejak kunci bertanggal

  // G5-61 — setting usang berlabel "(Lama) … TIDAK DIPAKAI LAGI" dulu tetap berlencana hijau "Aktif & tersambung".
  const notUsed = isDeprecatedSetting(item);
  // KF-T3 — yang diubah adalah nilai TERSIMPAN; bila ditimpa aturan lain, nilai tampil (mesin) ≠ nilai tersimpan.
  const over = item.overridden_by || null;
  const baseValue = over ? item.stored_value : item.value;
  const dirty = draft !== undefined && !same(draft, baseValue);
  const editAt = item.edit_at || null;   // KF-T4 — diubah di layar lain (kartu tanpa editor)
  const editable = canEdit && !notUsed && !editAt;
  const wStatus = notUsed ? "NOT_USED" : (wiring?.wiring_status || "OK");
  const globalOnly = (item.scopes || []).length === 1 && (item.scopes || [])[0] === "global";
  // FASE E-4 (E4.6) — apakah nilai yang tampil BENAR-BENAR milik PT ini?
  const ownedByEntity = scopeType === "entity" && Boolean(scopeId) && !globalOnly
    && ["entity", "legacy_entity"].includes(item.source_layer);
  const inheritedGlobal = scopeType === "entity" && Boolean(scopeId) && !globalOnly && !ownedByEntity;
  // KF-T4 — kunci hanya-grup disimpan pada aturan grup walau bilah cakupan menunjuk satu PT.
  const saveScope = globalOnly ? { scope_type: "global", scope_id: "" } : { scope_type: scopeType, scope_id: scopeId };
  const forPt = scopeType === "entity" && !globalOnly;
  const notDefault = !same(baseValue, item.default);
  const reasonMissing = !!item.requires_reason && !reason.trim();
  const expanded = !collapsible || !!openProp;
  // KF-T3 — penimpa terdaftar (server `config_overrides`): tautan ke kunci lain atau ke layar sumbernya.
  const overLink = over?.link || {};
  const canOpenSource = Boolean(overLink.key) || Boolean(overLink.view && nav.canOpen(overLink.view));
  const openSource = () => {
    if (overLink.key) openConfig({ key: overLink.key });
    else if (overLink.view) nav.go(overLink.view);
  };

  // KF-T4 (KF-UX-23) — draf, alasan, dan jadwal milik cakupan lama dikosongkan saat cakupan berganti.
  useEffect(() => {
    setDraft(undefined); setReason(""); setEffFrom(""); setShowSched(false); setUsang("");
  }, [scopeType, scopeId]);
  // KF-T4 — "Pulihkan nilai ini" dari riwayat mengisi draf (penyimpanan tetap lewat Simpan).
  useEffect(() => {
    if (restore && restore.key === item.key) setDraft(restore.value);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [restore?.nonce]);
  useEffect(() => {
    if (typeof onDirty === "function") onDirty(item.key, dirty);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [dirty, item.key]);

  const scopeName = forPt ? (scopeLabel || "PT ini") : "Semua PT";
  const simpan = async (effectiveFrom, opsi = {}) => {
    setBusy(true); setUsang("");
    // Tinjauan akhir G3 (B-I1) — "Berlakukan juga sejak …" dari dialog: tanggal titik ubah yang ikut ditimpa.
    const juga = (opsi.juga_sejak || []).length ? { juga_sejak: opsi.juga_sejak } : {};
    const ok = await onSave({
      key: item.key, value: draft, ...saveScope, reason, effective_from: effectiveFrom, dilihat: baseValue,
    }, { bertanggal: !!item.bertanggal, ...juga });
    setBusy(false);
    // P1-C — nilainya baru saja berganti: dialog tanggal ditutup dan pemberitahuannya di kartu, supaya terbaca sebelum disimpan lagi.
    if (ok?.usang) { setUsang(ok.usang); setTanyaTanggal(false); return; }
    if (ok) { setDraft(undefined); setReason(""); setEffFrom(""); setShowSched(false); setTanyaTanggal(false); }
  };
  const submit = async () => {
    // G3-B (P1-I3, keputusan lead) — kunci BERTANGGAL (berisiko apa pun): selalu lewat dialog "Berlaku sejak" (bawaan hari
    // ini) yang menulis bahwa dokumen bertanggal sebelum tanggal itu tetap memakai nilai lama.
    if (item.bertanggal) { setTanyaTanggal(true); return; }
    const awas = peringatanUbah(item, draft);   // G1-I
    if (item.risk === "high" || awas) {
      const ok = await askConfirm({
        title: item.risk === "high" ? "Ubah pengaturan berisiko tinggi?" : "Ubah pengaturan?",
        message: `Ubah '${cleanCfgText(item.label)}'? Dari ${formatValue(item, baseValue)} menjadi `
          + `${formatValue(item, draft)} untuk ${scopeName}. ${awas || cleanCfgText(item.impact)}`,
        confirmLabel: "Ubah", cancelLabel: "Batal", danger: true, testId: `cfg-confirm-save-${item.key}`,
      });
      if (!ok) return;
    }
    await simpan(effFrom);
  };
  const goEditAt = () => { if (editAt?.view) nav.go(editAt.view, { preset: editAt.preset || undefined }); };

  const valueText = formatValue(item, item.value);
  const origin = originLabel(item, scopeLabel);
  const tekan = collapsible ? () => onToggle && onToggle(item.key) : undefined;
  // G7-L6 — ikon ?: arti aturan DAN akibatnya bila diubah (dulu akibatnya hanya di "Penjelasan").
  const bantuan = [cleanCfgText(item.help), item.impact ? `Kalau diubah: ${cleanCfgText(item.impact)}` : ""]
    .filter(Boolean).join(" ");
  // G7-L6 (gambar contoh) — satu baris: nama + ? · nilai tebal di kanan · asalnya · tautan Ubah / Tutup.
  const head = (
    <header className="cfg-card-head">
      <div className="cfg-card-title">
        {/* G5-61 — kunci teknis pindah ke "Detail teknis" + tooltip. */}
        <h3 data-testid={`cfg-card-label-${item.key}`} title={item.key} onClick={tekan}
          className={collapsible ? "cursor-pointer" : ""}>{cleanCfgText(item.label)}</h3>
        <HelpTip text={bantuan} testId={`cfg-help-tip-${item.key}`} label="Arti dan akibat aturan ini" />
        {item.tanda_risiko ? (
          <span className="cfg-risk" role="img" title="Berisiko: alasan wajib diisi saat mengubah"
            aria-label="Berisiko: alasan wajib diisi saat mengubah" data-testid={`cfg-risk-${item.key}`}>
            <ShieldAlert size={14} aria-hidden="true" />
          </span>
        ) : null}
        {notUsed ? <span className="badge-muted">Tidak dipakai</span> : null}
        {dirty ? <span className="badge-orange" data-testid={`cfg-dirty-badge-${item.key}`}>belum disimpan</span> : null}
        {expanded && wStatus !== "OK" && !notUsed ? (
          <span className={`badge-${WIRING_TONE[wStatus]}`} title="Tersambung ke sistem?"
            data-testid={`cfg-wiring-badge-${item.key}`}>
            {WIRING_LABEL[wStatus]}
          </span>
        ) : null}
        {/* G3-B (4d) — kunci bertanggal dibaca menurut tanggal dokumennya. */}
        {expanded && item.bertanggal ? (
          <span className="badge-blue" title={KETERANGAN_BERTANGGAL} data-testid={`cfg-bertanggal-badge-${item.key}`}>
            <CalendarClock size={12} aria-hidden="true" /> Ikut tanggal dokumen
          </span>
        ) : null}
      </div>
      <div className="cfg-card-sisi">
        <span className="cfg-card-compact-val" title={valueText}
          data-testid={expanded ? `cfg-value-${item.key}` : `cfg-compact-value-${item.key}`}>{valueText}</span>
        <span className="cfg-card-asal" title="Asal nilai yang berlaku sekarang" data-testid={`cfg-layer-badge-${item.key}`}>
          {origin}
        </span>
        {collapsible ? (
          <button type="button" className="cfg-card-toggle" onClick={tekan} aria-expanded={expanded}
            aria-label={`${expanded ? "Tutup" : editable ? "Ubah" : "Lihat"} ${cleanCfgText(item.label)}`}
            data-testid={`cfg-card-toggle-${item.key}`}>
            {expanded ? "Tutup" : editable ? "Ubah" : "Lihat"}
          </button>
        ) : null}
      </div>
    </header>
  );
  if (!expanded) {
    return (
      <article className={`cfg-card cfg-card-compact ${notUsed ? "not-used" : ""} ${dirty ? "dirty" : ""}`}
        data-testid={`cfg-card-${item.key}`}>
        {head}
      </article>
    );
  }

  return (
    <article className={`cfg-card ${notUsed ? "not-used" : ""} ${dirty ? "dirty" : ""}`}
      data-testid={`cfg-card-${item.key}`}>
      {head}

      {/* Tinjauan akhir G3 (B-I1) — kunci bertanggal: sejak kapan nilai yang menang berlaku. */}
      {item.bertanggal && item.effective_from ? (
        <p className="cfg-hint-sm" data-testid={`cfg-value-sejak-${item.key}`}>
          Berlaku sejak {waktuBerlaku(item.effective_from)}
        </p>
      ) : null}
      {over ? (
        <p className="cfg-override-box" data-testid={`cfg-override-note-${item.key}`}>
          <span className="badge-red" data-testid={`cfg-overridden-${item.key}`}
            title="Nilai ini ditentukan aturan lain, bukan nilai yang tersimpan">Ditimpa</span>
          <span>
            Ditimpa oleh: {over.label}. Nilai yang tersimpan ({formatValue(item, item.stored_value)}) tidak dipakai.
          </span>
          {canOpenSource ? (
            <button type="button" className="cfg-link-btn" onClick={openSource}
              data-testid={`cfg-override-open-${item.key}`}>
              Buka sumbernya
            </button>
          ) : null}
        </p>
      ) : null}
      {/* KF-T4 (KF-UX-09) — cakupan grup: PT yang punya nilai sendiri; klik = pindah ke cakupan PT itu. */}
      {scopeType === "global" && (item.entity_overrides || []).length ? (
        <p className="cfg-hint-sm" data-testid={`cfg-entity-overrides-${item.key}`}>
          PT dengan nilai sendiri:{" "}
          {item.entity_overrides.map((o, i) => (
            <span key={o.entity_id}>
              {i ? ", " : ""}
              <button type="button" className="cfg-link-btn" onClick={() => onPickEntity && onPickEntity(o.entity_id)}
                data-testid={`cfg-entity-override-${item.key}-${o.entity_id}`}>
                {o.entity_label} = {formatValue(item, o.value)}
              </button>
            </span>
          ))}
        </p>
      ) : null}
      {globalOnly ? (
        <p className="cfg-hint-sm" data-testid={`cfg-global-only-${item.key}`}>
          Satu nilai untuk seluruh grup — tidak dibedakan per PT.
          {scopeType === "entity" && editable ? " Mengubah di sini berlaku untuk semua PT." : ""}
        </p>
      ) : null}

      {/* KF-T5 — kunci berlapis pelanggan/barang menyebut jumlah yang diatur khusus. */}
      <ScopedRulesSummary item={item} />
      {/* G3-B (4e) — kunci berlapis lokasi: nilai per lokasi di dalam PT yang dipilih di bilah "Berlaku untuk". */}
      {(item.scopes || []).includes("location") && !notUsed ? (
        <LocationRulesPanel item={item} entityId={scopeType === "entity" ? scopeId : ""} entityLabel={scopeLabel} />
      ) : null}
      {/* PY-T3 — catatan pengali tunggal saat mode bertingkat; "Lihat dampaknya" di bawah sumber lembur. */}
      <SettingKeyExtra item={item} peers={peers} scopeType={scopeType} scopeId={scopeId} />
      {/* G1-I — keadaan data yang dipengaruhi kunci ini, dari server (mis. berapa barang ikut titik pesan bawaan). */}
      {item.catatan ? <p className="cfg-hint-sm" data-testid={`cfg-catatan-${item.key}`}>{item.catatan}</p> : null}
      {item.catatan_aksi && nav.canOpen(item.catatan_aksi.view) ? (
        <button type="button" className="cfg-link-btn" data-testid={`cfg-catatan-aksi-${item.key}`}
          onClick={() => nav.go(item.catatan_aksi.view, { preset: item.catatan_aksi.preset || undefined })}>
          {item.catatan_aksi.label}
        </button>
      ) : null}

      {notUsed ? (
        <div className="cfg-notused-box" data-testid={`cfg-notused-${item.key}`}>
          <Ban size={14} />
          <div>
            <b>Pengaturan ini TIDAK dipakai sistem saat ini.</b>
            <p>{cleanCfgText(item.not_used_reason || item.help)}</p>
          </div>
        </div>
      ) : null}



      {(item.scheduled || []).length > 0 ? (
        <div className="cfg-sched-list" data-testid={`cfg-scheduled-${item.key}`}>
          {/* KF-T3 — satu baris per jadwal: nilai · mulai (WIB) · cakupan, + Batalkan jadwal bagi yang boleh mengubah. */}
          {item.scheduled.map((s, i) => (
            <div key={s.id || i} className="cfg-sched-box" data-testid={`cfg-sched-row-${item.key}-${i}`}>
              <CalendarClock size={13} />
              <span className="cfg-sched-text">
                Terjadwal: <b>{formatValue(item, s.value)}</b> mulai {waktuBerlaku(s.effective_from)}
                {" · "}{scheduleScopeLabel(s, entities)}
              </span>
              {canEdit && s.id && onCancelScheduled ? (
                <button type="button" className="cfg-link-btn" disabled={busy}
                  onClick={() => onCancelScheduled(item, s)} data-testid={`cfg-sched-cancel-${item.key}-${i}`}>
                  Batalkan jadwal
                </button>
              ) : null}
            </div>
          ))}
        </div>
      ) : null}

      {editAt && !notUsed ? (
        <p className="cfg-readonly" data-testid={`cfg-edit-at-${item.key}`}>
          <button type="button" className="cfg-link-btn" onClick={goEditAt} data-testid={`cfg-edit-at-link-${item.key}`}>
            <ExternalLink size={12} /> Ubah di {editAt.label || "layarnya sendiri"}
          </button>
        </p>
      ) : editable ? (
        <div className="cfg-edit-zone">
          <div className="cfg-edit-row">
            <SettingEditor
              entry={item}
              value={draft !== undefined ? draft : baseValue}
              onChange={setDraft}
              disabled={busy}
            />
            <div className="cfg-edit-actions">
              <button type="button" className="btn-primary btn-sm" disabled={!dirty || busy || reasonMissing}
                onClick={submit} data-testid={`cfg-save-${item.key}`}
                title={reasonMissing && dirty ? "Isi alasan dulu — pengaturan ini berisiko tinggi" : undefined}>
                <Save size={13} /> {busy ? "Menyimpan…" : "Simpan"}
              </button>
              {ownedByEntity ? (
                <button type="button" className="btn-secondary btn-sm" disabled={busy}
                  onClick={() => onClearEntity && onClearEntity(item)}
                  data-testid={`cfg-clear-entity-${item.key}`}
                  title={`Cabut nilai khusus ${scopeLabel || "PT ini"} — kembali mengikuti nilai grup`}>
                  <RotateCcw size={13} /> Ikuti nilai grup
                </button>
              ) : null}
              {!forPt && notDefault && onReset ? (
                <button type="button" className="btn-secondary btn-sm" disabled={busy}
                  onClick={() => onReset(item, "global")} data-testid={`cfg-reset-${item.key}`}>
                  <RotateCcw size={13} /> Pakai nilai bawaan sistem
                </button>
              ) : null}
            </div>
          </div>
          {forPt && notDefault && onReset ? (
            <button type="button" className="cfg-link-btn" disabled={busy}
              onClick={() => onReset(item, "entity")} data-testid={`cfg-reset-${item.key}`}>
              Pakai nilai bawaan sistem untuk PT ini
            </button>
          ) : null}
          {!dirty ? (
            <p className="cfg-akibat" data-testid={`cfg-akibat-${item.key}`}>
              {cleanCfgText(item.impact)}
              {inheritedGlobal ? (
                <span data-testid={`cfg-inherited-${item.key}`}> {scopeLabel || "PT ini"} masih mengikuti nilai grup; menyimpan di
                  sini membuat nilai khusus.</span>
              ) : null}
            </p>
          ) : null}
          {dirty ? (
            <div className="cfg-dirty-box" data-testid={`cfg-dirty-${item.key}`}>
              {usang ? <p className="cfg-dirty-line" role="alert" data-testid={`cfg-usang-${item.key}`}><b>{usang}</b></p> : null}
              <p className="cfg-dirty-line">
                Akan berubah: <b>{formatValue(item, baseValue)}</b> →{" "}
                <b className="cfg-new">{formatValue(item, draft)}</b>
                {" "}untuk <b>{scopeName}</b>
              </p>
              <p className="cfg-hint-sm" data-testid={`cfg-dirty-scope-note-${item.key}`}>
                {forPt
                  ? `Hanya ${scopeLabel || "PT ini"} yang terpengaruh — PT lain tidak berubah.`
                  : "Berlaku untuk semua PT yang tidak punya nilai sendiri."}
              </p>
              <input
                className="form-input cfg-input-wide"
                placeholder={item.requires_reason
                  ? "Alasan perubahan (WAJIB — pengaturan berisiko tinggi)"
                  : "Alasan perubahan (opsional, sangat dianjurkan)"}
                value={reason}
                onChange={(e) => setReason(e.target.value)}
                data-testid={`cfg-reason-${item.key}`}
              />
              {/* G3-B (P1-I3) — kunci bertanggal: tanggal berlaku dipilih di dialog simpan (bawaan hari ini). */}
              {item.bertanggal ? (
                <p className="cfg-hint-sm" data-testid={`cfg-efffrom-bertanggal-${item.key}`}>
                  <CalendarClock size={12} className="mr-1 inline align-[-2px]" aria-hidden="true" />
                  {KETERANGAN_BERTANGGAL} Tanggal berlaku dipilih saat menyimpan.
                </p>
              ) : (
                <button className="cfg-link-btn" onClick={() => setShowSched((v) => !v)}
                  data-testid={`cfg-sched-toggle-${item.key}`}>
                  <CalendarClock size={12} /> {showSched ? "Berlaku sekarang" : "Jadwalkan berlaku sejak…"}
                </button>
              )}
              {showSched && !item.bertanggal ? (
                <label className="cfg-sched-field">
                  <span>Berlaku sejak</span>
                  <KNDateTimePicker
                    value={effFrom} onChange={setEffFrom} placeholder="Sekarang (langsung berlaku)"
                    data-testid={`cfg-efffrom-${item.key}`} />
                  <em>Sebelum tanggal ini, nilai lama tetap dipakai mesin.</em>
                </label>
              ) : null}
            </div>
          ) : null}
        </div>
      ) : (
        <p className="cfg-readonly" data-testid={`cfg-readonly-${item.key}`}>
          {notUsed ? "Tidak bisa diubah karena tidak dipakai sistem."
            : `Hanya pemegang akses '${item.permission_label || "Pengaturan, Pengguna & Hak Akses"}' yang boleh mengubah pengaturan ini.`}
        </p>
      )}

      <footer className="cfg-card-foot">
        <button className="cfg-link-btn" onClick={() => setShowMore((v) => !v)} aria-expanded={showMore}
          data-testid={`cfg-more-${item.key}`}>
          {showMore ? <ChevronUp size={13} /> : <ChevronDown size={13} />} Penjelasan
        </button>
        <button className="cfg-link-btn" onClick={() => onWhy(item)}
          data-testid={`cfg-why-${item.key}`}>
          <Layers size={13} /> Kenapa nilainya begini?
        </button>
        {item.simulate ? (
          <button className="cfg-link-btn" onClick={() => onSimulate(item, dirty ? draft : undefined)}
            data-testid={`cfg-sim-${item.key}`}>
            <FlaskConical size={13} /> Coba dulu
          </button>
        ) : null}
        <button className="cfg-link-btn" onClick={() => onHistory(item)}
          data-testid={`cfg-hist-${item.key}`}>
          <History size={13} /> Riwayat
        </button>
      </footer>
      {item.bertanggal ? (
        <BerlakuSejakModal open={tanyaTanggal} label={cleanCfgText(item.label)} dari={formatValue(item, baseValue)}
          ke={formatValue(item, draft)} untuk={scopeName} dampak={item.risk === "high" ? cleanCfgText(item.impact) : ""}
          awal={String(effFrom || "").slice(0, 10)} busy={busy} onCancel={() => setTanyaTanggal(false)}
          onConfirm={(tgl, opsi) => simpan(tgl, opsi)} testId={`cfg-berlaku-${item.key}`}
          format={(v) => formatValue(item, v)}
          pratinjau={tanyaTanggal ? { key: item.key, scope_type: saveScope.scope_type, scope_id: saveScope.scope_id,
            ctx: saveScope.scope_type === "entity" ? { entity_id: saveScope.scope_id } : {}, value: draft } : null} />
      ) : null}
      {showMore ? (
        <div className="cfg-more" data-testid={`cfg-explain-${item.key}`}>
          <p className="cfg-help"><Info size={13} /> <span><b>Artinya:</b> {cleanCfgText(item.help)}</span></p>
          <p className="cfg-impact"><Zap size={13} /> <span><b>Kalau diubah:</b> {cleanCfgText(item.impact)}</span></p>
          {item.example ? (
            <p className="cfg-example" data-testid={`cfg-example-${item.key}`}>
              <Lightbulb size={13} /> <span><b>Contoh:</b> {cleanCfgText(item.example)}</span>
            </p>
          ) : null}
          <p className="cfg-hint-sm" data-testid={`cfg-scope-can-${item.key}`}>
            Bisa dibedakan untuk: {(item.scopes || []).map((sc) => SCOPE_CAN[sc] || sc).join(" · ")}
          </p>
          <p className="cfg-hint-sm">Kunci teknis: <code className="cfg-key">{item.key}</code></p>
          {(item.consumers || []).length ? (
            <p className="cfg-hint-sm">
              Dipakai oleh: {item.consumers.map((c) => <code key={c}>{c}</code>)}
            </p>
          ) : null}
          {(item.related || []).length ? (
            <p className="cfg-hint-sm">Terkait: {item.related.join(" · ")}</p>
          ) : null}
        </div>
      ) : null}
    </article>
  );
}
