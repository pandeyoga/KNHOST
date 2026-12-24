/**
 * SettingsScopeBar — bilah SATU BARIS di atas daftar pengaturan (G7-L6, gambar contoh pemilik):
 * cari · Berlaku untuk · kelompok · tampilkan · jumlah aturan · muat ulang + Riwayat perubahan.
 *
 * "Berlaku untuk" = satu pilihan (aturan grup atau satu PT); dulu dua kotak (jenis cakupan, lalu PT) dan sebuah pita
 * penjelas. Pita itu tinggal satu kalimat, hanya saat yang diubah adalah aturan grup atau PT belum dipilih. Berganti
 * cakupan dengan isian yang belum disimpan tetap bertanya dulu (`s.confirmLeave`).
 *
 * Kotak carinya: di layar `settings-cfg-*` mencari di SEMUA pengaturan (`s.cariSemua`); di layar yang dikunci ke
 * beberapa aturan saja (Kebijakan Retur, Jadwal bayar antar-PT) tetap di aturan itu.
 */
import { useMemo } from "react";
import { AlertTriangle, CheckCircle2, Globe2, History, RefreshCw, ShieldCheck, X } from "lucide-react";
import Button, { IconButton } from "../../../components/Button";
import FilterSelect from "../../../components/FilterSelect";
import KNSelect from "../../../components/KNSelect";
import ListToolbar from "../../../components/ListToolbar";
import SearchInput from "../../../components/SearchInput";
import { CARD_FILTERS, SCOPE_LABEL } from "./configApi";
import { entityOptions } from "../../../utils/entityLabel";

/** Pita notifikasi simpan/galat. */
export function SettingsNotice({ s, testId = "cfg-notice" }) {
  if (!s.notice) return null;
  return (
    <div className={`cfg-notice ${s.notice.tone}`} data-testid={testId}>
      {s.notice.tone === "err" ? <AlertTriangle size={15} /> : <CheckCircle2 size={15} />}
      <span>{s.notice.msg}</span>
      <IconButton icon={X} label="Tutup" kecil onClick={() => s.setNotice(null)} />
    </div>
  );
}

/** Pilihan "Berlaku untuk": aturan grup atau satu PT. */
export function PilihCakupan({ s, entities = [], testId = "cfg-scope" }) {
  const pt = useMemo(() => entityOptions(entities), [entities]);
  const ganti = async (v) => {
    if (s.confirmLeave && !(await s.confirmLeave())) return;
    if (v === "global") { s.setScopeType("global"); s.setScopeId(""); } else { s.setScopeType("entity"); s.setScopeId(v); }
  };
  return (
    <span className="cfg-scope-box" data-testid="cfg-scope-box">
      <span className="cfg-scope-caption">Berlaku untuk</span>
      <KNSelect value={s.scopeType === "global" ? "global" : s.scopeId || ""} className="field cfg-select-sm"
        data-testid={testId} aria-label="Berlaku untuk" placeholder="Pilih PT…" onValueChange={ganti}
        options={[
          // IX-06 — aturan grup hanya untuk peran lintas PT (keputusan server)
          { value: "global", disabled: !s.caps.global_write,
            label: s.caps.global_write ? SCOPE_LABEL.global : `${SCOPE_LABEL.global} — khusus peran lintas PT` },
          ...pt,
        ]} />
    </span>
  );
}

export default function SettingsScopeBar({ s, entities = [], jumlah = null, searchPlaceholder = "", onRiwayat = null, tanpaCari = false }) {
  const { caps, items, groups } = s;
  const editableShown = items.filter((i) => i.can_edit !== false).length;
  const kelompok = [
    ...(s.bolehSemua ? [{ key: "", label: "Semua kelompok" }] : []),
    ...groups.map((g) => ({ key: g.id, label: g.label, count: g.count })),
  ];
  return (
    <>
      <ListToolbar testId="cfg-bilah" count={jumlah === null ? "" : `${jumlah} aturan`}
        actions={(
          <>
            <IconButton icon={RefreshCw} label="Muat ulang" kecil onClick={s.load} disabled={s.loading} testId="cfg-refresh" />
            {onRiwayat ? (
              <Button jenis="teks" kecil icon={History} onClick={onRiwayat} testId="cfg-group-history">Riwayat perubahan</Button>
            ) : null}
          </>
        )}>
        {tanpaCari ? null : (
          <SearchInput value={s.q} onChange={s.setQ} testId="cfg-search" className="cfg-cari"
            placeholder={searchPlaceholder || "Cari di semua pengaturan"} />
        )}
        <PilihCakupan s={s} entities={entities} />
        {!s.tema && !tanpaCari && groups.length > 1 ? (
          <FilterSelect testId="cfg-group-select" ariaLabel="Kelompok pengaturan" options={kelompok}
            value={s.bolehSemua && s.semua ? "" : s.group} onChange={(k) => s.pickGroup(k)} />
        ) : null}
        {s.setFilter && !tanpaCari ? (
          <FilterSelect testId="cfg-filter" ariaLabel="Tampilkan" value={s.filter || "all"} onChange={(v) => s.setFilter(v || "all")}
            options={CARD_FILTERS.map((f) => ({ key: f.key, label: f.key === "all" ? "Tampilkan semua" : f.label }))} />
        ) : null}
      </ListToolbar>

      {s.scopeType === "entity" && !s.scopeId ? (
        <p className="cfg-pita warn" data-testid="cfg-scope-need-entity">Pilih PT dulu supaya perubahan tersimpan pada PT yang benar.</p>
      ) : s.scopeType === "global" ? (
        <p className="cfg-pita" data-testid="cfg-scope-ribbon">
          <Globe2 size={14} aria-hidden="true" /> Yang diubah di sini adalah aturan grup: berlaku untuk semua PT yang tidak punya
          nilai sendiri.
        </p>
      ) : null}
      {/* KF-T1 — tanpa izin baca penuh, server hanya mengirim aturan yang menjadi wewenang peran ini. */}
      {!caps.settings_view && caps.read_scope ? (
        <p className="cfg-pita" data-testid="cfg-read-scope">
          <ShieldCheck size={14} aria-hidden="true" /> <span>Anda melihat aturan {caps.read_scope} saja, sesuai wewenang peran Anda.
          {items.length > 0 ? ` Bisa Anda ubah: ${editableShown} dari ${items.length}.` : ""}</span>
        </p>
      ) : caps.settings_view && !caps.settings_manage ? (
        <p className="cfg-pita" data-testid="cfg-limited-rights">
          <ShieldCheck size={14} aria-hidden="true" /> <span>Semua aturan bisa Anda baca; yang bisa Anda ubah hanya yang menjadi
          wewenang peran Anda{items.length > 0 ? ` (${editableShown} dari ${items.length})` : ""}.</span>
        </p>
      ) : null}
    </>
  );
}
