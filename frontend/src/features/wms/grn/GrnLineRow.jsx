import { useState } from "react";
import { parseDecimal, teksBaku } from "../../../utils/decimalInput";
import { BookPlus, CheckCircle2, Pencil, Trash2 } from "lucide-react";
import { KNSelect } from "../../../components/KNSelect";
import Button, { IconButton } from "../../../components/Button";
import ResponsiveTable from "../../../components/ResponsiveTable";
import RowMenu from "../../../components/RowMenu";
import StatusBadge from "../../../components/StatusBadge";
import DecimalInput from "../../../components/DecimalInput";
import { formatQty } from "../../../utils/formatters";
import { LineDoubtBody, writtenQty } from "./GrnOcrBits";
import { grnApi } from "./grnApi";
import { targetLabel } from "./grnTargets";

export const tgtKey = (t) => (t ? (t.type === "po_task" ? `po_task:${t.task_id}` : `mko_step:${t.mko_id}:${t.step_seq}`) : "");
export const tgtBody = (k) => {
  if (!k) return null;
  const [type, a, b] = k.split(":");
  return type === "po_task" ? { type, task_id: a } : { type, mko_id: a, step_seq: Number(b) };
};
export const ROLE_OPTIONS = [{ value: "output", label: "Output" }, { value: "byproduct", label: "Barang sisa" }];
// FIX-3a (B3b INP-10) — koma desimal Indonesia ("1.234,5") tidak lagi hilang diam-diam (dulu NaN → roll dibuang).
const num = (v) => (v === "" || v == null ? null : parseDecimal(v));
const VIA = { profile: "riwayat SJ mitra", supplier_sku: "kode barang supplier", supplier_name: "nama barang supplier",
  internal_name: "nama internal KN (cadangan)", supplier_color: "warna supplier", supplier_color_code: "kode warna supplier", internal_color: "warna internal" };
/** Panjang per roll → baris packing list. Baris tersimpan dikenali dari urutannya; bila ada baris yang ditambah atau dihapus,
 *  dari panjangnya, supaya lot dan grade tidak bergeser ke roll lain. `seq` = nomor roll yang tersimpan (kosong = baris baru). */
export const parseRolls = (text, unit, prev, lot) => {
  const isi = text.split(/[\n;]+|,(?!\d{1,2}\b)/).map((x) => parseDecimal(x.trim())).filter((x) => x > 0);
  let mulai = 0;
  return isi.map((length, i) => {
    let j = i;
    if (isi.length !== prev.length) {
      j = prev.findIndex((r, k) => k >= mulai && Number(r.length) === length);
      if (j >= 0) mulai = j + 1;
    }
    const lama = prev[j];
    return { ...(lama?.seq ? { seq: lama.seq } : {}), length, length_unit: unit, lot: lama?.lot || lot, grade: lama?.grade || "",
      ...(lama?.weight_kg ? { weight_kg: lama.weight_kg } : {}) };
  });
};
export function lineState(ln) {
  const uom = ln.checks?.uom;
  const doubt = ["ambiguous", "mismatch"].includes(ln.checks?.qty_parse);
  const unchecked = ln.read?.source === "ocr" && !ln.verified;
  if (ln.decision === "reject_line") return ["Ditolak", "neutral"];
  if (!ln.is_non_stock && !ln.target) return ["Pilih target", "danger"];
  if (doubt) return ["Angka ragu", "danger"];
  if (ln.role === "") return ["Hasil atau sisa?", "danger"];
  if (!ln.is_non_stock && uom === "uom_unknown") return ["Satuan belum dikenal", "danger"];
  if (unchecked) return ["Belum dicek", "warning"];
  return [ln.is_non_stock ? "Bukan stok" : "Siap", "success"];
}

/** PO baris; bila dikoreksi manusia, nilai asli AI dicoret — koreksi ini jadi petunjuk AI untuk mitra yang sama. */
export function PoValue({ ln }) {
  const fixed = ln.ocr_po_ref !== undefined && (ln.ocr_po_ref || "") !== (ln.read?.po_ref || "");
  return (
    <span data-testid={`grn-line-po-${ln.line_no}`} className="font-mono">
      {ln.read?.po_ref || (fixed ? "—" : "")}
      {fixed && <span data-testid={`grn-line-po-ai-${ln.line_no}`} className="block text-fs-12 text-kn-text-2">AI: <s>{ln.ocr_po_ref || "kosong"}</s></span>}
    </span>
  );
}

/** Nama & warna di SJ = VERSI SUPPLIER; tampilkan jembatan ke produk KN dan dasar pencocokannya. */
export function MappingCaption({ ln }) {
  const v = ln.match?.via || {};
  const how = [VIA[v.name_via], VIA[v.color_via]].filter(Boolean).join(" + ");
  const sup = [ln.read?.description, ln.read?.color].filter(Boolean).join(" · ");
  return (
    <span data-testid={`grn-line-mapping-${ln.line_no}`} className="mt-0.5 block text-fs-12 leading-snug text-kn-text-2">
      SJ: <span className="font-mono">{sup || "-"}</span> → KN: <b className="text-kn-text">{ln.target.product_name}</b>
      {ln.match?.method === "manual" ? " · dipilih manual" : how ? ` · via ${how}` : ln.match?.method === "single_line" ? " · satu-satunya baris PO" : ""}
    </span>
  );
}

/** Kenapa barangnya perlu dicek orang (kode pemasok yang dipakai beberapa warna); hilang begitu barisnya dikonfirmasi. */
export function AlasanCek({ ln }) {
  if (ln.verified || !ln.match?.alasan) return null;
  return <p data-testid={`grn-line-alasan-${ln.line_no}`} className="text-fs-12 font-semibold text-kn-warning-text">{ln.match.alasan}</p>;
}

function CatalogRow({ grn, ln, onDone }) {
  const [sku, setSku] = useState(ln.read?.item_code || "");
  const [name, setName] = useState(ln.read?.description || "");
  const [msg, setMsg] = useState("");
  const save = async () => {
    try {
      const r = await grnApi.saveCatalog(grn.id, ln.line_no, { expected_version: grn.version, supplier_sku: sku.trim(), supplier_item_name: name.trim() });
      setMsg(r.existing ? "Sudah ada di katalog pemasok." : "Tersimpan. Surat jalan berikutnya dikenali lewat kode atau nama ini.");
      setTimeout(onDone, 1500);
    } catch (e) { const dt = e?.response?.data?.detail; setMsg(typeof dt === "string" ? dt : dt?.message || "Gagal menyimpan."); }
  };
  return (
        <div data-testid={`grn-line-catalog-form-${ln.line_no}`} className="flex flex-wrap items-center gap-2 text-fs-13">
          <span className="font-semibold">Simpan ke katalog pemasok untuk {ln.target.product_name}:</span>
          <input data-testid={`grn-catalog-sku-${ln.line_no}`} className="field !w-40" placeholder="Kode barang pemasok" value={sku} onChange={(e) => setSku(e.target.value)} />
          <input data-testid={`grn-catalog-name-${ln.line_no}`} className="field !w-64" placeholder="Nama barang versi pemasok" value={name} onChange={(e) => setName(e.target.value)} />
          <Button kecil onClick={onDone}>Batal</Button>
          <Button kecil jenis="utama" testId={`grn-catalog-save-${ln.line_no}`} disabled={!sku.trim()} onClick={save}>Simpan</Button>
          {msg && <span data-testid={`grn-catalog-msg-${ln.line_no}`} className="text-kn-success-text">{msg}</span>}
        </div>
  );
}

/** Ubah hasil baca per baris: OCR hanya usulan — semua isian bisa dikoreksi manusia (tabel desktop & kartu HP). */
export function LineEditForm({ ln, gradeOptions, onSave, onCancel }) {
  const d = ln.declared || {};
  const [f, setF] = useState({ item_code: ln.read?.item_code || "", description: ln.read?.description || "", po_ref: ln.read?.po_ref || "",
    qty: d.qty ?? "", unit: d.unit || "", rolls: d.rolls ?? "", weight_kg: d.weight_kg ?? "", grade: d.grade || "", lot: d.lot || "", is_non_stock: !!ln.is_non_stock,
    pl: (ln.expected_rolls || []).map((r) => teksBaku(r.length)).join("\n"), pl_unit: (ln.expected_rolls || [])[0]?.length_unit || "" });
  const plBefore = (ln.expected_rolls || []).map((r) => teksBaku(r.length)).join("\n");
  const set = (k) => (e) => setF((x) => ({ ...x, [k]: e?.target ? (e.target.type === "checkbox" ? e.target.checked : e.target.value) : e }));
  const inp = "w-full rounded border border-kn-divider px-1.5 py-1.5 text-fs-12 sm:py-1 sm:text-fs-12 focus:border-kn-action focus:outline-none";
  const n = ln.line_no;
  const aiPo = ln.ocr_po_ref !== undefined ? ln.ocr_po_ref : ln.read?.source === "ocr" ? ln.read?.po_ref || "" : null;
  const save = () => onSave({ item_code: f.item_code, description: f.description, po_ref: f.po_ref, is_non_stock: f.is_non_stock,
    declared: { qty: num(f.qty), unit: f.unit, rolls: num(f.rolls), weight_kg: num(f.weight_kg), weight_basis: d.weight_basis || null, grade: f.grade, lot: f.lot },
    ...(f.pl !== plBefore ? { expected_rolls: parseRolls(f.pl, f.pl_unit, ln.expected_rolls || [], f.lot) } : {}) });
  return (
    <div data-testid={`grn-line-edit-form-${n}`} className="text-fs-12">
      <div className="grid grid-cols-2 gap-2 sm:grid-cols-6">
        <input data-testid={`grn-edit-code-${n}`} className={inp} placeholder="Kode" value={f.item_code} onChange={set("item_code")} />
        <input data-testid={`grn-edit-desc-${n}`} className={`${inp} col-span-2 max-sm:order-first`} placeholder="Deskripsi" value={f.description} onChange={set("description")} />
        <input data-testid={`grn-edit-po-${n}`} className={`${inp} font-mono`} placeholder="PO di baris" value={f.po_ref} onChange={set("po_ref")} />
        <DecimalInput data-testid={`grn-edit-qty-${n}`} className={`${inp} font-mono`} placeholder="Qty" value={f.qty} onChange={set("qty")} />
        <input data-testid={`grn-edit-unit-${n}`} className={inp} placeholder="Satuan (yard/meter/kg)" value={f.unit} onChange={set("unit")} />
        <input data-testid={`grn-edit-rolls-${n}`} type="number" inputMode="numeric" className={inp} placeholder="Roll" value={f.rolls} onChange={set("rolls")} />
        <DecimalInput data-testid={`grn-edit-kg-${n}`} className={inp} placeholder="Kg" value={f.weight_kg} onChange={set("weight_kg")} />
        <KNSelect data-testid={`grn-edit-grade-${n}`} value={f.grade} onValueChange={set("grade")} options={gradeOptions} placeholder="Grade" searchable={false} />
        <input data-testid={`grn-edit-lot-${n}`} className={inp} placeholder="Lot" value={f.lot} onChange={set("lot")} />
        <label className="col-span-2 flex items-center gap-1 font-semibold sm:col-span-1"><input data-testid={`grn-edit-nonstock-${n}`} type="checkbox" checked={f.is_non_stock} onChange={set("is_non_stock")} /> Non-stok</label>
        <div className="col-span-2 flex gap-2 sm:col-span-4">
          <textarea data-testid={`grn-edit-pl-${n}`} rows={2} className={`${inp} font-mono`} placeholder="Packing list: panjang per roll (satu per baris atau pisahkan dengan ;)" value={f.pl} onChange={set("pl")} />
          <input data-testid={`grn-edit-pl-unit-${n}`} className={`${inp} !w-20`} placeholder="yd / m" value={f.pl_unit} onChange={set("pl_unit")} />
        </div>
        <div className="col-span-2 flex items-center justify-end gap-2">
          <button data-testid={`grn-edit-cancel-${n}`} className="ghost-button btn-sm" onClick={onCancel}>Batal</button>
          <button data-testid={`grn-edit-save-${n}`} className="primary-button !py-1.5" onClick={save}>Simpan & tandai dicek</button>
        </div>
      </div>
      {aiPo !== null && (f.po_ref || "") !== (aiPo || "") && (
        <p data-testid={`grn-edit-po-learn-${n}`} className="mt-1 text-fs-12 text-kn-success-text">AI membaca PO «{aiPo || "kosong"}» — koreksi Anda disimpan sebagai petunjuk untuk SJ mitra ini berikutnya.</p>
      )}
      {ln.read?.source === "ocr" && <p className="mt-1 text-fs-12 text-kn-text-2">Dibaca otomatis: <span className="font-mono">{writtenQty(ln) || "-"}</span>{ln.read?.row_text ? <> · baris tercetak <span className="font-mono">"{ln.read.row_text}"</span></> : null}</p>}
    </div>
  );
}

/** Isi di bawah baris: target penerimaan, hal yang masih ragu, dan formulir ubah atau katalog bila dibuka. */
function BawahBaris({ grn, ln, targets, gradeOptions, patch, edit, cat, tutup }) {
  const n = ln.line_no;
  const ocr = ln.read?.source === "ocr";
  if (edit) return <LineEditForm ln={ln} gradeOptions={gradeOptions} onCancel={tutup} onSave={async (b) => { if (await patch(b)) tutup(); }} />;
  return (
    <div className="space-y-1.5 text-fs-12">
      <div className="flex flex-wrap items-center gap-2">
        <span className="w-[300px] max-w-full">
          <KNSelect data-testid={`grn-line-target-${n}`} aria-label={`Target baris ${n}`} value={tgtKey(ln.target)} onValueChange={(v) => patch({ target: tgtBody(v) })}
            options={targets.map((t) => ({ value: tgtKey(t), label: targetLabel(t) }))} placeholder="Pilih target penerimaan" />
        </span>
        {ln.target?.type === "mko_step" && !ln.is_non_stock && (
          <span className={`w-[220px] max-w-full rounded ${ln.role === "" ? "ring-1 ring-kn-warning-text" : ""}`}>
            <KNSelect data-testid={`grn-line-role-${n}`} aria-label={`Peran baris ${n}`} value={ln.role || ""} onValueChange={(v) => patch({ role: v })} options={ROLE_OPTIONS} placeholder="Hasil utama atau barang sisa?" searchable={false} />
          </span>
        )}
        {ln.converted && <span className="text-kn-text-2">= {formatQty(ln.converted.qty)} {ln.converted.unit}</span>}
        {(ln.expected_rolls || []).length > 0 && (
          <span data-testid={`grn-line-pl-${n}`} className="font-semibold text-kn-action">
            Daftar kemasan: {ln.expected_rolls.length} roll, {formatQty(ln.expected_rolls.reduce((a, r) => a + (r.length || 0), 0))} {ln.expected_rolls[0]?.length_unit || ""}
          </span>
        )}
      </div>
      {ocr && ln.target && <MappingCaption ln={ln} />}
      <AlasanCek ln={ln} />
      {(ln.expected_rolls || []).length === 0 && ln.pl_check?.basis === "total_only" && !ln.is_non_stock && (
        <p data-testid={`grn-line-total-only-${n}`} className="font-semibold text-kn-warning-text">
          Surat jalan hanya menulis total. Ukuran tiap roll wajib diukur saat hitung, tidak dibagi rata.</p>
      )}
      {ln.checks?.role_question && ln.role === "" && <p data-testid={`grn-line-role-question-${n}`} className="text-kn-warning-text">{ln.checks.role_question}</p>}
      {ln.checks?.uom_message && <p className="text-kn-danger-text">{ln.checks.uom_message}</p>}
      {ln.corrected && <p data-testid={`grn-line-corrected-${n}`} className="font-semibold text-kn-action">Dikoreksi: {(ln.corrected_fields || []).join(", ")}</p>}
      <div data-testid={`grn-line-doubt-${n}`}><LineDoubtBody ln={ln} onPick={(declared) => patch({ declared })} /></div>
      {cat && <CatalogRow grn={grn} ln={ln} onDone={tutup} />}
    </div>
  );
}

const KG = { net: "netto", gross: "bruto" };
/** Tabel baris surat jalan di komputer (di HP tiap baris = `GrnLineCard`). */
export default function GrnLinesTable({ grn, targets, gradeOptions, run }) {
  const [buka, setBuka] = useState({});   // line_no → "ubah" | "katalog"
  const patchOf = (ln) => (body) => run(() => grnApi.patch(grn.id, `lines/${ln.line_no}`, { expected_version: grn.version, ...body }));
  const set = (n, v) => setBuka((x) => ({ ...x, [n]: x[n] === v ? "" : v }));
  return (
    <ResponsiveTable testId="grn-lines-table" mode="table" rows={grn.lines || []} rowKey="line_no" rowTestId={(ln) => `grn-line-row-${ln.line_no}`} what="baris"
      empty="Belum ada baris. Salin baris barang dari surat jalan di bawah."
      columns={[
        { key: "line_no", header: "No" },
        { key: "item_code", header: "Kode", lebar: 120, render: (ln) => ln.read?.item_code },
        { key: "description", header: "Barang di surat jalan", lebar: 200, render: (ln) => ln.read?.description },
        { key: "po", header: "PO", render: (ln) => <PoValue ln={ln} /> },
        { key: "tertulis", header: "Tertulis", lebar: 130, render: (ln) => <span data-testid={`grn-line-written-${ln.line_no}`}>{writtenQty(ln) || "—"}</span> },
        { key: "qty", header: "Jumlah", align: "right", render: (ln) => <><b data-testid={`grn-line-qty-${ln.line_no}`}>{ln.declared?.qty ?? "—"}</b> {ln.declared?.unit}</> },
        { key: "rolls", header: "Roll", align: "right", render: (ln) => ln.declared?.rolls },
        { key: "kg", header: "Kg", align: "right", render: (ln) => (ln.declared?.weight_kg == null ? null
          : `${ln.declared.weight_kg}${ln.declared.weight_basis ? ` ${KG[ln.declared.weight_basis] || "belum jelas"}` : ""}`) },
        { key: "grade", header: "Grade", render: (ln) => ln.declared?.grade },
        { key: "lot", header: "Lot", render: (ln) => ln.declared?.lot },
        { key: "status", header: "Status", render: (ln) => { const [teks, nada] = lineState(ln); return <StatusBadge tone={nada} label={teks} testId={`grn-line-status-${ln.line_no}`} />; } },
      ]}
      stickyActions actions={(ln) => {
        const n = ln.line_no;
        const ocr = ln.read?.source === "ocr";
        return (
          <span className="inline-flex items-center gap-1">
            {ocr && !ln.verified && ln.decision !== "reject_line" && (
              <Button kecil icon={CheckCircle2} testId={`grn-line-verify-${n}`} onClick={() => patchOf(ln)({ verified: true })}>Sesuai foto</Button>
            )}
            <IconButton kecil icon={Pencil} label={`Ubah baris ${n}`} testId={`grn-line-edit-${n}`} onClick={() => set(n, "ubah")} />
            <RowMenu label={`Aksi lain baris ${n}`} testId={`grn-line-menu-${n}`} items={[
              grn.partner_type === "supplier" && ocr && ln.target?.type === "po_task" && !["supplier_sku", "profile"].includes(ln.match?.via?.name_via)
                && { key: "katalog", label: "Simpan ke katalog pemasok", icon: BookPlus, testId: `grn-line-catalog-${n}`, onClick: () => set(n, "katalog") },
              { key: "tolak", label: ln.decision === "reject_line" ? "Terima baris ini" : "Tolak baris ini", testId: `grn-line-toggle-${n}`,
                onClick: () => patchOf(ln)({ decision: ln.decision === "reject_line" ? "accept" : "reject_line" }) },
              { key: "hapus", label: "Hapus baris", icon: Trash2, bahaya: true, testId: `grn-line-delete-${n}`,
                onClick: () => run(() => grnApi.del(grn.id, `lines/${n}`, { expected_version: grn.version })) },
            ]} />
          </span>);
      }}
      below={(ln) => (
        <BawahBaris grn={grn} ln={ln} targets={targets} gradeOptions={gradeOptions} patch={patchOf(ln)}
          edit={buka[ln.line_no] === "ubah"} cat={buka[ln.line_no] === "katalog"} tutup={() => setBuka((x) => ({ ...x, [ln.line_no]: "" }))} />)} />
  );
}

/** Ringkasan validasi manual: OCR hanya baca cepat; keputusan tetap di pengguna. */
export function VerifySummary({ grn }) {
  const ocrLines = (grn.lines || []).filter((ln) => ln.read?.source === "ocr" && ln.decision !== "reject_line");
  const dnOcr = grn.dn?.source === "ocr";
  if (!ocrLines.length && !dnOcr) return null;
  const done = ocrLines.filter((ln) => ln.verified).length;
  const all = done === ocrLines.length && (!dnOcr || grn.dn?.verified);
  return (
    <div data-testid="grn-verify-summary" className={`text-fs-13 ${all ? "text-kn-success-text" : "text-kn-warning-text"}`}>
      <p className="font-semibold">{all ? "Semua hasil baca sudah dicek pengguna." : "Hasil baca otomatis hanya usulan. Cocokkan dengan foto, perbaiki bila salah."}</p>
      <p className="mt-0.5">
        Kepala SJ: <b data-testid="grn-verify-dn">{!dnOcr || grn.dn?.verified ? "dikonfirmasi" : "belum dikonfirmasi"}</b>. Baris dicek:{" "}
        <b data-testid="grn-verify-count">{done}/{ocrLines.length}</b>. Hitung fisik baru bisa dimulai setelah semuanya dicek.
      </p>
    </div>
  );
}
