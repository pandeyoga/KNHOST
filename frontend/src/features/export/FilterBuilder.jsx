/** FilterBuilder — syarat baris yang ikut di berkas: beberapa syarat digabung DAN/ATAU, bisa berkelompok sampai tiga tingkat. */
import { createElement } from "react";
import { Brackets, Plus, X } from "lucide-react";
import Button, { IconButton } from "../../components/Button";
import FilterSelect from "../../components/FilterSelect";
import KNDatePicker from "../../components/KNDatePicker";
import KNSelect from "../../components/KNSelect";
import DecimalInput from "../../components/DecimalInput";

const TYPE_CMPS = {
  string: ["eq", "ne", "contains", "not_contains", "starts", "in", "empty", "not_empty"],
  number: ["eq", "ne", "gt", "gte", "lt", "lte", "empty", "not_empty"],
  money: ["eq", "ne", "gt", "gte", "lt", "lte", "empty", "not_empty"],
  date: ["eq", "gt", "gte", "lt", "lte", "empty", "not_empty"],
  datetime: ["gt", "gte", "lt", "lte", "empty", "not_empty"],
  bool: ["eq"],
};
const TANDA = { eq: "sama dengan", ne: "tidak sama dengan", gt: "lebih dari", gte: "paling sedikit", lt: "kurang dari", lte: "paling banyak" };
const TANDA_TANGGAL = { eq: "pada", gt: "sesudah", gte: "mulai", lt: "sebelum", lte: "sampai" };
export const emptyGroup = (op = "and") => ({ op, items: [] });

/** Isian nilai mengikuti jenis kolomnya. */
function Nilai({ col, node, onChange, path }) {
  const testId = `export-cond-value-${path}`;
  const isi = (value) => onChange({ ...node, value });
  if (col?.type === "bool") {
    return <KNSelect data-testid={testId} aria-label="Nilai" className="field sm:!w-28" value={String(node.value ?? "true")} searchable={false}
      options={[{ value: "true", label: "Ya" }, { value: "false", label: "Tidak" }]} onValueChange={isi} />;
  }
  if (["date", "datetime"].includes(col?.type)) return <KNDatePicker data-testid={testId} value={node.value || ""} onChange={(v) => isi(v || "")} />;
  if (["number", "money"].includes(col?.type)) {
    return <DecimalInput data-testid={testId} aria-label="Nilai" className="field sm:!w-48" value={node.value ?? ""} placeholder="Nilai" onChange={isi} />;
  }
  return <input data-testid={testId} aria-label="Nilai" className="field sm:!w-48" value={node.value ?? ""} type="text"
    placeholder={node.cmp === "in" ? "Pisahkan dengan koma" : "Nilai"} onChange={(e) => isi(e.target.value)} />;
}

function Condition({ node, cols, labels, onChange, onRemove, path }) {
  const col = cols.find((c) => c.key === node.field) || cols[0];
  const tanda = ["date", "datetime"].includes(col?.type) ? { ...TANDA, ...TANDA_TANGGAL } : TANDA;
  return (
    <div data-testid={`export-cond-${path}`} className="flex flex-wrap items-center gap-2">
      <KNSelect data-testid={`export-cond-field-${path}`} aria-label="Kolom" className="field sm:!w-56" value={node.field}
        options={cols.map((c) => ({ value: c.key, label: c.label }))}
        onValueChange={(v) => onChange({ ...node, field: v, cmp: (TYPE_CMPS[cols.find((c) => c.key === v)?.type] || ["eq"])[0] })} />
      <KNSelect data-testid={`export-cond-cmp-${path}`} aria-label="Syarat" className="field sm:!w-44" value={node.cmp} searchable={false}
        options={(TYPE_CMPS[col?.type] || TYPE_CMPS.string).map((c) => ({ value: c, label: tanda[c] || labels[c] || c }))} onValueChange={(v) => onChange({ ...node, cmp: v })} />
      {!["empty", "not_empty"].includes(node.cmp) && <Nilai col={col} node={node} onChange={onChange} path={path} />}
      <IconButton kecil icon={X} label="Hapus syarat ini" testId={`export-cond-remove-${path}`} onClick={onRemove} />
    </div>
  );
}

export default function FilterGroup({ node, cols, labels, onChange, onRemove, depth = 0, path = "0" }) {
  const set = (i, child) => onChange({ ...node, items: node.items.map((x, j) => (j === i ? child : x)) });
  const drop = (i) => onChange({ ...node, items: node.items.filter((_, j) => j !== i) });
  const addCond = () => onChange({ ...node, items: [...node.items, { field: cols[0]?.key, cmp: "eq", value: "" }] });
  const addGroup = () => onChange({ ...node, items: [...node.items, emptyGroup(node.op === "and" ? "or" : "and")] });
  return (
    <div data-testid={`export-group-${path}`} className={`space-y-2 ${depth ? "rounded-lg border border-kn-divider bg-kn-neutral-soft p-3" : ""}`}>
      {(node.items.length > 1 || depth > 0) && (
        <div className="flex flex-wrap items-center gap-2">
          <FilterSelect testId={`export-group-op-${path}`} ariaLabel="Cara menggabungkan syarat" value={node.op} onChange={(op) => onChange({ ...node, op })}
            options={[{ key: "and", label: "Semua syarat terpenuhi" }, { key: "or", label: "Salah satu syarat terpenuhi" }]} />
          {onRemove && <Button jenis="teks" kecil testId={`export-group-remove-${path}`} onClick={onRemove}>Hapus kelompok</Button>}
        </div>
      )}
      {node.items.map((it, i) => (it.items
        /* Kelompok di dalam kelompok: ditulis dengan createElement karena penanda layar saat pengembangan dan uji menelusuri
           tag JSX sampai asalnya, dan komponen yang memuat dirinya sendiri membuatnya berputar tanpa henti. */
        ? createElement(FilterGroup, { key: i, node: it, cols, labels, depth: depth + 1, path: `${path}-${i}`, onChange: (c) => set(i, c), onRemove: () => drop(i) })
        : <Condition key={i} node={it} cols={cols} labels={labels} path={`${path}-${i}`} onChange={(c) => set(i, c)} onRemove={() => drop(i)} />))}
      <div className="flex flex-wrap gap-2">
        <Button kecil icon={Plus} testId={`export-add-cond-${path}`} onClick={addCond} disabled={!cols.length}>Tambah syarat</Button>
        {depth < 3 && node.items.length > 0 && <Button jenis="teks" kecil icon={Brackets} testId={`export-add-group-${path}`} onClick={addGroup}>Tambah kelompok syarat</Button>}
      </div>
    </div>
  );
}
