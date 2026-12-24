/**
 * EntityMastersView (FASE E-4 · E4d) — Pengaturan › Perusahaan (PT) › Master per PT.
 *
 * Semua master yang dulu "bersama" bisa berbeda per PT (keputusan pemilik #6). Aturan lapisannya (semua PT → satu PT,
 * salinan PT menang) ditulis SEKALI di `EntityMasterKindPanel`; layar ini hanya memilih jenis masternya.
 *
 * Fase 3 · P2 (D-01..D-04) — jenis yang punya layar sendiri (Template Dokumen, Kategori Beban, Skema & Tarif, Aturan
 * Persetujuan, Kebijakan Retur) tidak ditampilkan sebagai tabel kedua: cukup tautan satu baris di bawah daftar.
 * G7-L6 — jenis dipilih dari satu kotak pilihan di bilah (dulu kolom kiri berisi delapan kartu dan sederet pintasan ke
 * layar lain yang memakan setengah layar; layar itu sendiri tetap ada di menunya masing-masing).
 */
import { useCallback, useEffect, useState } from "react";
import axios, { API } from "../../../services/apiClient";
import EmptyState from "../../../components/EmptyState";
import ErrorNotice from "../../../components/ErrorNotice";
import FilterSelect from "../../../components/FilterSelect";
import LinkCard from "../../../components/LinkCard";
import LoadingLine from "../../../components/LoadingLine";
import { useAppNav } from "../../../context/AppNavContext";
import EntityMasterKindPanel from "./EntityMasterKindPanel";

/** Fase 3 · P2 — jenis master yang dikelola di layar domainnya: di sini hanya TAUTAN (bukan tabel kedua). */
export const DOMAIN_HOME = {
  "document-templates": { view: "pdf-templates", preset: { tab: "dasar" }, where: "Pengaturan › Dokumen & Notifikasi › Template Dokumen" },
  "expense-categories": { view: "expense-categories", where: "Pengaturan › Keuangan & Pajak › Kategori Beban" },
  // MN-T1; KM-T5 — tab Komisi Otomatis dicabut; KA-9 — tarif per kategori/artikel/varian di tab Skema & Tarif
  "incentive-rates": { view: "incentive-scheme", where: "SDM › Kinerja & Insentif › Skema & Tarif" },
  "approval-rules": { view: "approval-rules", where: "Pengaturan › Persetujuan › Aturan Persetujuan" },
  "sales-return-policies": { view: "return-policies", where: "Pengaturan › Penjualan › Kebijakan Retur" },
};
// Editor lengkap yang tetap DIPASANGKAN dengan tabel berlapis di sini (bukan duplikat — cakupannya berbeda).
const FULL_EDITOR = {
  "process-stages": { view: "domain-registry", where: "Pengaturan › Sistem › Kamus Aturan Kain" },
};

/** Satu baris tautan ke master yang diatur di layarnya sendiri; yang tidak boleh dibuka tidak ditampilkan. */
function MasterLain({ groups }) {
  const { go, canOpen } = useAppNav();
  const items = groups.filter((g) => DOMAIN_HOME[g.kind] && canOpen(DOMAIN_HOME[g.kind].view));
  if (!items.length) return null;
  return (
    <p className="cfg-halaman-cocok mt-2" data-testid="em-domain-index">
      <span>Diatur di layarnya sendiri:</span>
      {items.map((g) => (
        <button key={g.kind} type="button" className="cfg-link-btn" title={DOMAIN_HOME[g.kind].where} data-testid={`em-home-${g.kind}`}
          onClick={() => go(DOMAIN_HOME[g.kind].view, { preset: DOMAIN_HOME[g.kind].preset })}>{g.label}</button>
      ))}
    </p>
  );
}

export default function EntityMastersView({ entities = [], selectedEntity = "all" }) {
  const [groups, setGroups] = useState([]);
  const [kind, setKind] = useState("payment-terms");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);

  const loadGroups = useCallback(async () => {
    setLoading(true);
    try {
      const res = await axios.get(`${API}/entity-masters`);
      setGroups(Array.isArray(res.data) ? res.data : []);
      setError(null);
    } catch (e) {
      setError(e);
    } finally { setLoading(false); }
  }, []);
  useEffect(() => { loadGroups(); }, [loadGroups, selectedEntity]);

  const disini = groups.filter((g) => !DOMAIN_HOME[g.kind]);
  const full = FULL_EDITOR[kind];

  return (
    <div data-testid="entity-masters-view">
      <ErrorNotice message={error} onRetry={loadGroups} testId="em-error-groups" />
      {loading && !groups.length ? <LoadingLine text="Memuat daftar master…" testId="em-groups-loading" /> : null}
      {!loading && !error && !groups.length ? (
        <EmptyState testId="em-groups-empty" title="Belum ada master yang terdaftar." />
      ) : null}
      {disini.length ? (
        <EntityMasterKindPanel key={kind} kind={kind} entities={entities} selectedEntity={selectedEntity} showRibbon
          onChanged={loadGroups}
          bilahAwal={(
            <FilterSelect testId="em-kind" ariaLabel="Jenis master" value={kind} onChange={setKind}
              options={disini.map((g) => ({ key: g.kind, label: g.label, count: (g.global || 0) + (g.entity || 0) }))} />
          )}
          notice={full ? (
            <LinkCard testId="em-full-editor-link" what="Editor lengkap" where={full.where} view={full.view}
              label="Buka editor lengkap" hideWhenDenied />
          ) : null} />
      ) : null}
      <MasterLain groups={groups} />
    </div>
  );
}
