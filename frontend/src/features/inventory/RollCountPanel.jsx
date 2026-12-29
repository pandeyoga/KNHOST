/** L10 LN-101 — opname per roll: scope node → scan → rekonsiliasi → finalisasi (wewenang ACC). */
import { useEffect, useMemo, useRef, useState } from "react";
import Button from "../../components/Button";
import DecimalInput from "../../components/DecimalInput";
import ErrorNotice from "../../components/ErrorNotice";
import KNSelect from "../../components/KNSelect";
import axios, { API } from "../../services/apiClient";
import { apiErrorText } from "../../utils/apiError";
import RollReconcileTable from "./RollReconcileTable";
import UnknownRollForm, { isianTemuan } from "./UnknownRollForm";
import { kodeTakDikenal, simpanTemuan, tutupBukanRoll } from "./temuanOpname";   // G3-A
import OpnamePerPt from "./OpnamePerPt";   // G3-A
import { askReason } from "../../services/confirmService";
import { parseDecimal } from "../../utils/decimalInput";
import { formatDateTime } from "../../utils/formatters";
import { CetakUlangButton } from "../rfid/CetakUlangDialog";   // G1-B — centang roll lalu cetak ulang

function nodeOptions(zones = []) {
  const out = [{ value: "", label: "Seluruh gudang" }];
  zones.forEach((z) => {
    out.push({ value: z.id, label: (/^(zona|zone)/i.test(z.name) ? z.name : `Zona ${z.name}`) });
    (z.racks || []).forEach((r) => {
      out.push({ value: r.id, label: `  ${z.name} › ${r.name}` });
      (r.levels || []).forEach((l) => out.push({ value: l.id, label: `    ${z.name} › ${r.name} › ${l.name}` }));
    });
  });
  return out;
}

const JEDA_MUAT = 15000;
const LUAR_RAK = "luar-rak";   // PP-18 — roll yang belum ditaruh di rak; server menerimanya sebagai rak kosong

export default function RollCountPanel({ session, canApprove, onChanged }) {
  const sid = session.id;
  const [loc, setLoc] = useState(null);
  const [rec, setRec] = useState(null);
  const [node, setNode] = useState("");
  const [scan, setScan] = useState({ code: "", bin_id: "", measured_qty: "", tag: "ok" });
  const [reason, setReason] = useState("");
  const [zeroCost, setZeroCost] = useState("");
  const [specs, setSpecs] = useState({});
  const [owners, setOwners] = useState([]);
  const [msg, setMsg] = useState("");
  const [err, setErr] = useState("");
  const open = session.status === "open";

  const load = () => axios.get(`${API}/cycle-count/sessions/${sid}/roll-reconcile`).then((r) => setRec(r.data)).catch((e) => setErr(apiErrorText(e)));
  useEffect(() => {
    load();
    axios.get(`${API}/warehouses/${session.warehouse_id}/locations`).then((r) => setLoc(r.data)).catch(() => setLoc(null));
    axios.get(`${API}/entities`).then((r) => setOwners((Array.isArray(r.data) ? r.data : r.data?.items || [])
      .map((e) => ({ value: e.id, label: e.short_name || e.legal_name || e.name || "PT tanpa nama" })))).catch(() => setOwners([]));
  }, [sid]); // eslint-disable-line

  // PP-05 (PG-913) — opname besar: memindai hanya menggeser kemajuannya; daftarnya disusun ulang tiap `JEDA_MUAT`, bukan setiap kali siapa pun memindai.
  const besar = Boolean(rec?.baris?.has_more);
  const muat = useRef(null);
  muat.current = load;
  useEffect(() => { if (!besar) return undefined; const t = setInterval(() => muat.current(), JEDA_MUAT); return () => clearInterval(t); }, [besar]);
  const sesudahPindai = async (d) => {
    if (!besar) { await load(); onChanged?.(); } else if (Number.isFinite(d?.scanned_rolls)) setRec((r) => ({ ...r, scanned_rolls: d.scanned_rolls }));
  };
  const binOpts = useMemo(() => [...(rec?.node_id ? [] : [{ value: LUAR_RAK, label: "Di luar rak" }]), ...(loc?.bins || []).map((b) => ({ value: b.bin_id, label: `${b.code}, ${b.path}` }))], [loc, rec?.node_id]);
  const run = async (fn, okMsg, sesudah = null) => {
    setErr(""); setMsg("");
    try { const r = await fn(); if (okMsg) setMsg(typeof okMsg === "function" ? okMsg(r.data) : okMsg); if (sesudah) await sesudah(r.data); else { await load(); onChanged?.(); } return r.data; }
    catch (e) { await load(); onChanged?.(); setErr(apiErrorText(e)); return null; }   // G3-A — sebagian bisa sudah diterapkan
  };
  const snapshot = () => run(() => axios.post(`${API}/cycle-count/sessions/${sid}/roll-scope`, { node_id: node }), (d) => `${d.expected_rolls} roll seharusnya ada di bagian ini. Mulai pindai.`);
  const doScan = async () => {
    if (!scan.code || !scan.bin_id) { setErr("Isi nomor roll dan rak tempat roll itu ditemukan."); return; }
    const d = await run(() => axios.post(`${API}/cycle-count/sessions/${sid}/roll-scans`, { ...scan, bin_id: scan.bin_id === LUAR_RAK ? "" : scan.bin_id, measured_qty: scan.measured_qty === "" ? "" : parseDecimal(scan.measured_qty) }),
      (x) => (x.duplicate || x.diganti ? x.message : `Tercatat: ${x.scan.roll_no || x.scan.code} (${(x.scan.kinds || []).map((k) => rec?.labels?.[k] || k).join(", ")})`), sesudahPindai);
    if (d) setScan((s) => ({ ...s, code: "", measured_qty: "", tag: "ok" }));
  };
  // label rusak/hilang yang ketahuan saat menghitung: roll yang sudah dipindai (bukan yang tidak ditemukan)
  const rollOpname = [...new Map((rec?.lines || []).filter((l) => l.roll_id && !l.kinds.includes("missing"))
    .map((l) => [l.roll_id, { id: l.roll_id, roll_no: l.roll_no || l.code, product_name: l.product_name, warehouse_id: session.warehouse_id }])).values()];
  const unknownLines = (rec?.lines || []).filter((l) => kodeTakDikenal(l) && !l.adjustment);   // yang ditutup pun masih bisa dijadikan roll
  const lupakan = (id) => setSpecs(({ [id]: _, ...sisa }) => sisa);
  const simpanKode = async (ln, isi) => {
    const qty = isi.qty === "" || isi.qty == null ? null : isi.qty;
    if (await run(() => simpanTemuan(sid, ln.id, { product_id: isi.product_id, owner_entity_id: isi.owner_entity_id, qty }), `Kode ${ln.code} tersimpan. Rollnya dibuat saat opname disetujui.`)) lupakan(ln.id);
  };
  const bukanRoll = async (ln, panjang) => {
    if (await run(async () => (await tutupBukanRoll(sid, ln, panjang)) || { data: null })) { lupakan(ln.id); setMsg(`Kode ${ln.code} ditutup sebagai salah pindai.`); }
  };
  const recountMissing = (rollId) => run(() => axios.post(`${API}/cycle-count/sessions/${sid}/roll-missing-recount`, { roll_id: rollId }),
    "Tercatat. Rollnya keluar dari stok saat opname diselesaikan.");
  const belumKetemu = (rec?.missing || []).filter((m) => !m.recount && !m.adjustment);
  const semuaDicari = async () => {   // PP-18 (PG-971) — satu alasan untuk banyak roll, misalnya satu rak yang rusak
    const alasan = await askReason({ title: `${belumKetemu.length} roll sudah dicari dan tetap tidak ada?`, message: "Semuanya keluar dari stok saat opname disetujui.", reasonLabel: "Apa yang terjadi?",
      confirmLabel: "Tandai semua", danger: true, testId: "roll-hilang-semua" });
    if (alasan) await run(() => axios.post(`${API}/cycle-count/sessions/${sid}/roll-missing-recount`, { roll_ids: belumKetemu.map((m) => m.roll_id), note: alasan }), `${belumKetemu.length} roll ditandai tidak ada.`);
  };
  const buang = (s) => run(() => axios.post(`${API}/cycle-count/sessions/${sid}/roll-scans/${s.id}/hapus`), `Pindaian ${s.roll_no || s.code} dibuang.`);
  const finalize = () => {
    const new_rolls = unknownLines.filter((l) => specs[l.id]).map((l) => [l.id, isianTemuan(l, specs)]).filter(([, v]) => v.product_id && v.owner_entity_id)
      .map(([scan_id, v]) => ({ scan_id, product_id: v.product_id, owner_entity_id: v.owner_entity_id, qty: v.qty === "" || v.qty == null ? null : v.qty }));
    return run(() => axios.post(`${API}/cycle-count/sessions/${sid}/roll-finalize`, { reason, new_rolls, zero_cost_reason: zeroCost }),
      (d) => (d.recount?.length || d.status === "diproses" ? d.message : `Opname per roll selesai, stoknya sudah disesuaikan. ${d.message || ""}`.trim()));
  };

  const kunciDipasang = Boolean(rec?.enabled);
  return (
    <section className="grid gap-3" data-testid="roll-count-panel">
      <div className="flex flex-wrap items-baseline justify-between gap-2">
        <h4 className="font-bold">Hitung per roll</h4>
        <span className="flex flex-wrap items-center gap-2">
          {kunciDipasang && <span className="text-kn-text-2" data-testid="roll-count-scope">{rec.node_label}, stok dicatat {formatDateTime(rec.snapshot_at)}{rec.di_bengkel > 0 ? `, ${rec.di_bengkel} roll di perbaikan tidak ikut dihitung` : ""}</span>}
          <CetakUlangButton rolls={rollOpname} judulDokumen="Roll yang dihitung" testId="roll-count-cetak-ulang" />
        </span>
      </div>
      <ErrorNotice message={err} onDismiss={() => setErr("")} testId="roll-count-error" />
      {msg && <p className="font-semibold text-kn-success-text" data-testid="roll-count-msg">{msg}</p>}
      {open && !(rec?.lines || []).length && (
        <div className="flex flex-wrap items-center gap-2">
          <KNSelect data-testid="roll-count-node" className="field min-w-48 flex-1" aria-label="Bagian gudang yang dihitung" value={node} onValueChange={setNode} options={nodeOptions(loc?.zones)} />
          <Button testId="roll-count-snapshot" onClick={snapshot}>{kunciDipasang ? "Ganti bagian yang dihitung" : "Mulai hitung bagian ini"}</Button>
        </div>
      )}
      {open && kunciDipasang && (
        <form className="flex flex-wrap items-center gap-2" onSubmit={(e) => { e.preventDefault(); doScan(); }}>
          <input className="field w-52" placeholder="Pindai atau ketik nomor roll" aria-label="Nomor roll" value={scan.code} data-testid="roll-scan-code"
            onChange={(e) => setScan({ ...scan, code: e.target.value })} />
          <KNSelect data-testid="roll-scan-bin" className="field min-w-48 flex-1" aria-label="Rak tempat roll ditemukan" value={scan.bin_id} placeholder="Rak tempat ditemukan"
            onValueChange={(v) => setScan({ ...scan, bin_id: v })} options={binOpts} />
          <div className="w-40"><DecimalInput min={0} placeholder="Panjang diukur" aria-label="Panjang diukur, boleh kosong" value={scan.measured_qty} data-testid="roll-scan-qty"
            onChange={(v) => setScan({ ...scan, measured_qty: v })} /></div>
          <KNSelect data-testid="roll-scan-tag" className="field w-44" aria-label="Keadaan label" value={scan.tag} onValueChange={(v) => setScan({ ...scan, tag: v })}
            options={[{ value: "ok", label: "Label baik" }, { value: "damaged", label: "Label rusak" }, { value: "unreadable", label: "Label tidak terbaca" }]} />
          <Button type="submit" testId="roll-scan-submit">Catat</Button>
        </form>
      )}
      {open && !besar && belumKetemu.length > 1 && <Button className="justify-self-start" testId="roll-hilang-semua-tombol" onClick={semuaDicari}>{belumKetemu.length} roll belum ketemu, semuanya sudah dicari</Button>}
      {kunciDipasang && <RollReconcileTable sid={sid} rec={rec} open={open} onRecount={recountMissing} onBuang={buang} owners={owners}
        binName={(id) => (loc?.bins || []).find((b) => b.bin_id === id)?.code} />}
      {kunciDipasang && <OpnamePerPt rows={rec.per_pt} ditutup={rec.tindak_lanjut?.ditutup} testId="roll-count-per-pt" />}
      {(open || (canApprove && session.status === "submitted")) && kunciDipasang && <UnknownRollForm lines={unknownLines} owners={owners} specs={specs} setSpecs={setSpecs}
        onSimpan={simpanKode} onBukanRoll={bukanRoll} />}
      {open && kunciDipasang && canApprove && (
        <div className="grid grid-cols-1 items-end gap-3 border-t border-kn-divider pt-3 sm:grid-cols-[1fr_1fr_auto]">
          <label className="grid gap-1"><span className="text-fs-13 font-semibold">Alasan menyelesaikan opname, minimal 5 huruf</span>
            <input className="field" value={reason} data-testid="roll-finalize-reason" onChange={(e) => setReason(e.target.value)} /></label>
          <label className="grid gap-1"><span className="text-fs-13 font-semibold">Alasan biaya nol, bila roll baru belum punya harga pokok</span>
            <input className="field" value={zeroCost} data-testid="roll-finalize-zero-cost" onChange={(e) => setZeroCost(e.target.value)} /></label>
          <Button jenis="utama" testId="roll-finalize-button" onClick={finalize}>Selesaikan dan ubah stok</Button>
        </div>
      )}
    </section>
  );
}
