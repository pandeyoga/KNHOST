import { useCallback, useEffect, useState } from "react";
import axios, { API } from "../../services/apiClient";
import { askConfirm } from "../../services/confirmService";
import { HelpTip } from "../../components/ListPageParts";
import { JEDA_PILIH } from "./useStokVarian";

/**
 * P01 IMP-14 — dipakai di mana + kebijakan hapus master (Admin/MD; hanya bila belum dipakai).
 *
 *  · `useMasterUsage` — data pemakaian + aksi hapus (dipanggil rincian varian untuk butir menu "Lainnya");
 *  · `MasterUsageText` — "61 roll stok, 61 mutasi stok" di baris "Dipakai di"; kebijakannya di ikon "?".
 */
export function useMasterUsage(kind, id, enabled = true) {
  const [info, setInfo] = useState(null);
  const [err, setErr] = useState("");
  useEffect(() => {
    setInfo(null); setErr("");
    if (!enabled || !id) return undefined;
    let hidup = true;   // jawaban untuk varian yang sudah ditinggalkan tidak ikut tampil
    const t = setTimeout(() => {
      axios.get(`${API}/master/usage/${kind}/${id}`).then((r) => { if (hidup) setInfo(r.data); })
        .catch((e) => { if (hidup) setErr(e?.response?.data?.detail || "Gagal memuat jejak pemakaian."); });
    }, JEDA_PILIH);
    return () => { hidup = false; clearTimeout(t); };
  }, [kind, id, enabled]);
  const purge = useCallback(async (onPurged) => {
    if (!info) return;
    if (!await askConfirm({ title: "Hapus permanen?", message: `${info.name} belum pernah dipakai dan akan dihapus permanen.`, confirmLabel: "Hapus", danger: true })) return;
    try { await axios.delete(`${API}/master/${kind}/${id}/purge`); onPurged?.(); }
    catch (e) { const d = e?.response?.data?.detail; setErr(typeof d === "object" ? d.message : d || "Gagal menghapus."); }
  }, [info, kind, id]);
  return { info, err, purge };
}

const kecil = (s) => (/^[A-Z][a-z]/.test(s) ? s.charAt(0).toLowerCase() + s.slice(1) : s);   // "Roll stok" → "roll stok"; "PO" tetap

export function MasterUsageText({ kind, info, err }) {
  if (err) return <span data-testid={`master-usage-error-${kind}`} className="text-kn-danger-text">{err}</span>;
  if (!info) return <span className="text-kn-text-2">…</span>;
  return (
    <span data-testid={`master-usage-${kind}`} className="[&_button]:relative [&_button]:top-0.5 [&_button]:-my-2 [&_button]:align-middle">
      {info.refs.length ? info.refs.map((r, i) => <span key={r.collection} data-testid={`master-usage-ref-${r.collection}`}>{Number(r.count).toLocaleString("id-ID")} {kecil(r.label)}{i < info.refs.length - 1 ? ", " : " "}</span>)
        : <span data-testid="master-usage-none">Belum dipakai </span>}
      <HelpTip text={info.policy} testId="master-usage-policy" label="Kebijakan hapus master" />
    </span>
  );
}
