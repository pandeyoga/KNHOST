/**
 * DomainRegistryParts — bagian layar Kamus Aturan Kain (Fase A · PS-01/02/03/09).
 *
 * G7-L6 — matriks lebar (tahap × 8 proses) diganti daftar perpindahan yang diperbolehkan, satu baris satu aturan, supaya
 * tidak terpotong di komputer maupun HP. Kombinasi yang tidak ada di daftar ditolak server.
 */
import { useMemo, useState } from "react";
import { ArrowRight } from "lucide-react";
import DetailPopup from "../../../components/DetailPopup";
import FilterSelect from "../../../components/FilterSelect";
import ListToolbar from "../../../components/ListToolbar";
import ResponsiveTable from "../../../components/ResponsiveTable";
import SearchInput from "../../../components/SearchInput";
import StatusBadge from "../../../components/StatusBadge";
import useListSearch from "../../../hooks/useListSearch";
import { stripInternalCodes } from "../../../utils/cleanText";

// Audit UI 105 — layar ini untuk pemilik, bukan pengembang: kode enum/API diganti label.
const DEV_TERMS = [
  [/target_use\s*=\s*dye/g, "tujuan celup"], [/target_use\s*=\s*print/g, "tujuan printing"],
  [/`?fabric_type`?/g, "jenis kain"], [/`?pre_treatment`?/g, "pra-proses"], [/`?process_type`?/g, "jenis proses"],
  [/`?target_use`?/g, "tujuan pra-proses"], [/`?tariff_basis`?/g, "basis tarif"], [/`?yarn_count`?/g, "nomor benang"], [/`([^`]+)`/g, "$1"],
  [/\brank 1\.\.5\b/g, "urutan 1 sampai 5"], [/\bconfigurable: warn \(default\) \/ block, tanpa deploy/g, "bisa diatur: diperingatkan (bawaan) atau dicegah"],
  [/\bstage\b/gi, "tahap"], [/\bdefault\b/g, "bawaan"], [/\boverride\b/g, "perubahan"], [/\s*→\s*/g, ", lalu "],
];
export function cleanDevText(text) {
  const plain = DEV_TERMS.reduce((t, [re, to]) => t.replace(re, to), String(text || ""));
  return stripInternalCodes(plain
    .replace(/[;,]?\s*(?:lihat\s+)?(?:GET|POST)\s+\/api\/[\w/.-]+/gi, "")
    .replace(/\s*\(HTTP\s*\d{3}\)/g, ""));
}
/** Catatan server yang masih memuat nama kolom data tidak ditampilkan (bukan bacaan pengguna). */
export function catatanLayak(note) {
  const t = cleanDevText(note);
  return /[a-z]+_[a-z]+|\bINV-|\bwarn\b|\|/.test(t) ? "" : t;
}

/** Jalur utama bahan: benang → grey → PFD/PFP → kain jadi. */
export function StageChain({ stages }) {
  const label = (v) => stages.find((s) => s.value === v)?.label || v;
  const Jalur = ({ nama, isi }) => (
    <div className="flex flex-wrap items-center gap-1.5 text-fs-13">
      <span className="w-24 shrink-0 text-kn-text-2">{nama}</span>
      {isi.map((v, i) => (
        <span key={v} className="flex items-center gap-1.5">
          {i ? <ArrowRight size={14} className="text-kn-text-2" aria-label="lalu" /> : null}
          <span data-testid={`stage-node-${v}`} className="rounded-md bg-kn-neutral-soft px-2.5 py-1 font-semibold">{label(v)}</span>
        </span>
      ))}
    </div>
  );
  return (
    <div className="grid gap-2" data-testid="domain-stage-chain">
      <Jalur nama="Jalur celup" isi={["yarn", "grey", "pfd", "finished"]} />
      <Jalur nama="Jalur printing" isi={["yarn", "grey", "pfp", "finished"]} />
    </div>
  );
}

/** Perpindahan tahap yang diperbolehkan: satu baris satu aturan. */
export function TransitionList({ transitions, labelOf }) {
  const [asal, setAsal] = useState("");
  const rows = useMemo(() => (transitions || []).map((t, i) => ({ ...t, id: `${t.from_stage}-${t.process_type}-${t.target_use || i}`,
    dari: labelOf("stage", t.from_stage), proses: labelOf("process_type", t.process_type), ke: labelOf("stage", t.to_stage),
    syarat: [t.target_use && `tujuan ${labelOf("target_use", t.target_use)}`, t.fabric_type && `kain ${labelOf("fabric_type", t.fabric_type)}`].filter(Boolean).join(", ") })), [transitions, labelOf]);
  const tahap = [...new Map(rows.map((r) => [r.from_stage, r.dari])).entries()];
  const { q, setQ, shown, pageRows, pager } = useListSearch(rows.filter((r) => !asal || r.from_stage === asal), ["dari", "proses", "ke", "syarat"], { testId: "domain-transisi", pageSize: 25 });
  return (
    <>
      <ListToolbar testId="domain-transisi-bilah" count={`${shown.length} perpindahan`}>
        <SearchInput value={q} onChange={setQ} placeholder="Cari tahap atau proses" testId="domain-transisi-search" />
        <FilterSelect testId="domain-transisi-asal" ariaLabel="Tahap asal" value={asal} onChange={setAsal} options={[{ key: "", label: "Semua tahap asal" }, ...tahap.map(([key, label]) => ({ key, label }))]} />
      </ListToolbar>
      <ResponsiveTable testId="domain-transition-matrix" rows={pageRows} footer={pager} what="perpindahan tahap" rowTestId={(r) => `matrix-row-${r.id}`}
        filtered={!!(q.trim() || asal)} onReset={() => { setQ(""); setAsal(""); }}
        columns={[
          { key: "dari", header: "Dari tahap", mobile: "title", render: (r) => <span className="font-semibold">{r.dari}</span> },
          { key: "proses", header: "Proses", mobile: "subtitle" },
          { key: "ke", header: "Menjadi", mobile: "field" },
          { key: "syarat", header: "Hanya bila", mobile: "field", wrap: true },
        ]} empty={(q.trim() || asal) ? null : "Belum ada perpindahan tahap yang terdaftar."} />
    </>
  );
}

/** Isian wajib per tahap (woven dan knit). */
export function FieldRuleTable({ stages, fieldRules, fieldLabels }) {
  const teks = (arr) => (arr.length ? arr.map((f) => stripInternalCodes(fieldLabels[f] || f).replace(/\s*\([^)]*\)$/, "")).join(", ") : "Tidak ada");
  const rows = stages.map((s) => ({ id: s.value, label: s.label, woven: teks(fieldRules(s.value, "woven").required), knit: teks(fieldRules(s.value, "knit").required), saran: teks(fieldRules(s.value, "knit").recommended) }));
  return (
    <ResponsiveTable testId="domain-field-rules" rows={rows} what="tahap" rowTestId={(r) => `field-rule-row-${r.id}`} columns={[
      { key: "label", header: "Tahap", mobile: "title", render: (r) => <span className="font-semibold">{r.label}</span> },
      { key: "woven", header: "Wajib untuk kain woven", mobile: "field", wrap: true },
      { key: "knit", header: "Wajib untuk kain knit", mobile: "field", wrap: true },
      { key: "saran", header: "Disarankan untuk knit", mobile: "field", wrap: true },
    ]} />
  );
}

/** Daftar pilihan baku; klik satu daftar menampilkan semua isinya. */
export function EnumList({ enums }) {
  const [buka, setBuka] = useState("");
  const rows = useMemo(() => Object.entries(enums || {}).map(([id, m]) => {
    const values = (Array.isArray(m?.values) ? m.values : []).map((v) => ({ ...v, teks: stripInternalCodes(v.label) }));
    return { id, label: cleanDevText(m?.label), inUse: !!m?.in_use, note: catatanLayak(m?.note), values, isi: values.map((v) => v.teks).join(", ") };
  }), [enums]);
  const { q, setQ, shown, pageRows, pager } = useListSearch(rows, ["label", "isi"], { testId: "domain-enum", pageSize: 25 });
  const d = rows.find((r) => r.id === buka);
  const Dipakai = ({ r }) => <StatusBadge tone={r.inUse ? "success" : "neutral"} label={r.inUse ? "Dipakai" : "Belum dipakai"} />;
  return (
    <>
      <ListToolbar testId="domain-enum-bilah" count={`${shown.length} daftar`}><SearchInput value={q} onChange={setQ} placeholder="Cari daftar atau isinya" testId="domain-enum-search" /></ListToolbar>
      <ResponsiveTable testId="domain-enum" rows={pageRows} footer={pager} what="daftar" rowTestId={(r) => `enum-card-${r.id}`} onRowClick={(r) => setBuka(r.id)} activeKey={buka}
        filtered={!!q.trim()} onReset={() => setQ("")} columns={[
          { key: "label", header: "Daftar", mobile: "title", render: (r) => <span className="font-semibold">{r.label}</span> },
          { key: "isi", header: "Isi", mobile: "field", wrap: true },
          { key: "inUse", header: "Keadaan", mobile: "badge", render: (r) => <Dipakai r={r} /> },
        ]} />
      <DetailPopup open={!!d} onClose={() => setBuka("")} title={d?.label || ""} testId="domain-enum-rincian" maxWidth="max-w-xl" badges={d ? <Dipakai r={d} /> : null}>
        {d ? (
          <>
            {d.note ? <p className="mb-3 text-fs-14 text-kn-text-2">{d.note}</p> : null}
            <ol className="grid gap-2 text-fs-14">
              {d.values.map((v) => {
                const ket = catatanLayak(v.description);
                return <li key={v.value} data-testid={`enum-value-${d.id}-${v.value}`}><span className="font-semibold">{v.rank ? `${v.rank}. ` : ""}{v.teks}</span>{ket && ket !== v.teks ? <span className="block text-fs-13 text-kn-text-2">{ket}</span> : null}</li>;
              })}
            </ol>
          </>
        ) : null}
      </DetailPopup>
    </>
  );
}
