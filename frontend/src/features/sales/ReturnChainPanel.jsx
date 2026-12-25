/**
 * ReturnChainPanel (FASE E-9 · E9.6 · user story 29)
 * ---------------------------------------------------
 * Menjawab satu pertanyaan yang dulu tidak bisa dijawab layar mana pun:
 * **"kain yang diretur pelanggan itu akhirnya ke mana?"**
 *
 * Rantainya bisa tiga tingkat — retur pelanggan → retur antar-PT → retur ke supplier
 * (atau disimpan sendiri oleh badan usaha penerima). Panel ini sengaja diletakkan DI
 * DALAM dokumen retur (bukan layar terpisah) supaya tidak ada jalan buntu: dari
 * dokumen mana pun dalam rantai, pengguna melihat rantai yang sama.
 *
 * Sumber: GET /api/returns/chain/{docId} — read-only.
 */
import { useCallback, useEffect, useState } from "react";
import { Route } from "lucide-react";
import axios, { API } from "../../services/apiClient";
import ErrorNotice from "../../components/ErrorNotice";
import { Kotak, Pesan } from "../../components/Kotak";
import ResponsiveTable from "../../components/ResponsiveTable";
import StatusBadge from "../../components/StatusBadge";
import ReturnChainMap from "./ReturnChainMap";
import { apiErrorText } from "../../utils/apiError";
import { docStatusLabel } from "../../utils/docStatus";      // 23 Okt — tanpa kode status mentah
import { formatDate, formatQty } from "../../utils/formatters";

const asalRoll = (r) => [r.supplier_name, r.po_number, r.origin_interco_number && `antar-PT ${r.origin_interco_number}`].filter(Boolean).join(", ") || "—";
const KOLOM_ROLL = [
  { key: "roll", header: "Roll dan lot", mobile: "title", render: (r) => (
    <span><b>{r.roll_no || (r.redacted ? "—" : r.roll_id)}</b>
      <span className="block text-fs-12 font-normal text-kn-text-2">{r.lot || (r.redacted ? "rincian milik PT lain" : "")}</span></span>
  ) },
  { key: "grade", header: "Grade", render: (r) => r.grade || "—" },
  { key: "qty", header: "Jumlah", align: "right", mobile: "amount", render: (r) => `${formatQty(r.qty)} ${r.unit || ""}` },
  { key: "status", header: "Status", mobile: "badge", render: (r) => <StatusBadge status={r.status} label={docStatusLabel(r.status)} /> },
  { key: "pemilik", header: "Pemilik", render: (r) => r.owner_entity_name || "—" },
  { key: "asal", header: "Asal", wrap: true, render: asalRoll },
];

export default function ReturnChainPanel({ docId }) {
  const [data, setData] = useState(null);
  const [loading, setLoading] = useState(true);
  const [err, setErr] = useState("");

  const load = useCallback(async () => {
    if (!docId) return;
    setLoading(true);
    setErr("");
    try {
      const res = await axios.get(`${API}/returns/chain/${docId}`);
      setData(res.data);
    } catch (e) {
      setErr(apiErrorText(e, "Jejak retur gagal dimuat."));
    } finally {
      setLoading(false);
    }
  }, [docId]);

  useEffect(() => { load(); }, [load]);

  const steps = data?.steps || [];
  const rolls = data?.rolls || [];
  const keadaan = loading ? "return-chain-loading" : err ? "return-chain-error" : "return-chain-panel";

  return (
    <Kotak testId={keadaan} ikon={Route} judul="Jejak retur" kelasIsi="space-y-3"
      kanan={!loading && !err && <StatusBadge testId="return-chain-complete" status={data?.complete ? "completed" : "pending"}
        tone={data?.complete ? "success" : "warning"} label={data?.complete ? "Rantai lengkap" : "Rantai belum tuntas"} />}>
      {loading ? <Pesan>Menyusun rantai retur…</Pesan> : err ? <ErrorNotice message={err} onRetry={load} /> : (
        <>
          <p className="text-fs-13 text-kn-text-2" data-testid="return-chain-summary">{data?.summary || "Belum ada jejak."}</p>
          {steps.length === 0 && (
            <p className="text-fs-13 text-kn-text-2" data-testid="return-chain-empty">
              Belum ada dokumen lanjutan. Barang dari pembelian antar-PT dikembalikan lewat <b>Retur antar-PT</b>, barang dari pemasok lewat <b>Retur ke supplier</b>.
            </p>
          )}
          <ReturnChainMap steps={steps} rolls={rolls} currentId={docId} />
          {steps.length > 0 && (
            <ol className="divide-y divide-kn-divider">
              {steps.map((s, i) => (
                <li key={`${s.stage}-${s.doc_id || i}`} data-testid={`return-chain-step-${s.stage}-${s.doc_id || i}`} className="py-2 text-fs-13 first:pt-0 last:pb-0">
                  <div className="flex flex-wrap items-center justify-between gap-x-3 gap-y-1">
                    <span>{i + 1}. {s.stage_label} {s.number ? <b>{s.number}</b> : null}</span>
                    <span className="inline-flex items-center gap-2 text-fs-12 text-kn-text-2">
                      {s.redacted && <span data-testid={`return-chain-redacted-${s.doc_id || i}`} title="Dokumen milik PT lain, hanya ringkasannya yang boleh tampil">ringkasan</span>}
                      {s.date ? formatDate(s.date) : ""}
                      <StatusBadge status={s.status} label={docStatusLabel(s.status)} />
                    </span>
                  </div>
                  <p className="text-fs-12 text-kn-text-2">
                    {[s.entity_name && s.party ? `${s.entity_name} ke ${s.party}` : s.entity_name || s.party, s.note,
                      s.counterpart_number && `dokumen pasangan ${s.counterpart_number}`,
                      s.warehouse_transfer_code && `tugas gudang ${s.warehouse_transfer_code}${s.warehouse_transfer_status ? ` (${docStatusLabel(s.warehouse_transfer_status)})` : ""}`,
                    ].filter(Boolean).join(" · ")}
                  </p>
                </li>
              ))}
            </ol>
          )}
          {rolls.length > 0 && (
            <div>
              <h4 className="mb-1.5 text-fs-13 font-semibold">Barangnya sekarang</h4>
              <ResponsiveTable testId="return-chain-rolls" columns={KOLOM_ROLL} rows={rolls} rowKey="roll_id" rowTestId={(r) => `return-chain-roll-${r.roll_id}`} what="roll" />
            </div>
          )}
        </>
      )}
    </Kotak>
  );
}
