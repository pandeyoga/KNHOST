/** Riwayat lintasan gerbang: rombongan yang lewat, hasilnya, dan siapa yang sudah menindaklanjuti alarmnya. */
import { useEffect, useRef, useState } from "react";
import Button from "../../components/Button";
import DetailPopup from "../../components/DetailPopup";
import ErrorNotice from "../../components/ErrorNotice";
import ExportMenu from "../../components/ExportMenu";   // FIX-4: tombol baku Unduh (Excel/CSV, Pusat Export)
import ListToolbar from "../../components/ListToolbar";
import ResponsiveTable from "../../components/ResponsiveTable";
import { useLoadTurn } from "../../hooks/useLiveList";
import axios, { API } from "../../services/apiClient";
import { apiErrorText } from "../../utils/apiError";
import { Pill, fmtTime } from "./rfidShared";
import { RFID_TOPICS, useRfidLive } from "./useRfidLive";   // DS-T17: data seketika

const VERDICT = { red: ["red", "Ditahan"], green: ["green", "Lolos"], yellow: ["orange", "Perlu diperiksa"], info: ["gray", "Info"] };
const HASIL = { red: "Ditahan", green: "Lolos", yellow: "Perlu diperiksa" };

export default function GatePassageHistory({ gateId, whId, refreshKey }) {
  const [rows, setRows] = useState([]);
  const [next, setNext] = useState(null);
  const [open, setOpen] = useState(null);
  const [err, setErr] = useState("");
  // FIX-8 (B1b UI-49/UI-50) — keadaan muat: "Memuat…" sebelum data datang; 403 = tanpa akses (bukan "belum ada").
  const [st, setSt] = useState({ loading: true, error: null });
  // DS-T17 — `quiet` (sinyal `rfid`): halaman pertama dimuat ulang diam dan DIGABUNG ke baris yang sudah dimuat
  // ("Muat lebih lama" tetap); tanpa spinner, galat tidak mengosongkan riwayat.
  // Fix ronde 1 — jawaban telat tidak boleh masuk daftar gerbang/gudang lain: halaman pertama memakai giliran muat
  // (`useLoadTurn`), "Muat lebih lama" memakai kunci gerbang+gudang saat berangkat.
  const loadTurn = useLoadTurn();
  const kunciRef = useRef("");
  kunciRef.current = `${gateId || ""}|${whId || ""}`;
  const load = async (before, quiet = false) => {
    const kunci = kunciRef.current;
    const turn = before ? null : loadTurn({ quiet });
    const diam = turn ? turn.quiet : quiet;
    if (!before && !diam) setSt((x) => ({ ...x, loading: true }));
    try {
      const r = await axios.get(`${API}/rfid/passages`, {
        params: { ...(gateId ? { device_id: gateId } : { warehouse_id: whId || undefined }), limit: 15, before } });
      if (kunciRef.current !== kunci || (turn && !turn.current())) return;
      quiet = diam; // eslint-disable-line no-param-reassign
      setRows((prev) => {
        if (before) return [...prev, ...r.data.passages];
        if (!quiet) return r.data.passages;
        const baru = new Set(r.data.passages.map((p) => p.id));
        return [...r.data.passages, ...prev.filter((p) => !baru.has(p.id))];
      });
      if (!quiet || rows.length <= r.data.passages.length) setNext(r.data.next_before);
      setErr("");
      setSt({ loading: false, error: null });
    } catch (e) {
      if (diam || kunciRef.current !== kunci || (turn && !turn.current())) return;
      setErr(apiErrorText(e, "Gagal memuat riwayat lintasan")); setSt({ loading: false, error: e });
    } finally { if (turn) turn.end(); }
  };
  useEffect(() => { load(); }, [gateId, whId, refreshKey]); // eslint-disable-line
  useRfidLive(RFID_TOPICS.gate, () => load(undefined, true));
  const terbuka = rows.find((p) => p.id === open);
  const Hasil = ({ p }) => { const [c, l] = VERDICT[p.verdict] || VERDICT.info; return <Pill color={c}>{l}</Pill>; };
  const tindak = (p) => (p.acknowledged_at ? <span className="text-kn-success-text">{p.acknowledged_by}, {fmtTime(p.acknowledged_at)}</span>
    : p.verdict === "red" ? <span className="text-kn-danger-text">Belum ditindaklanjuti</span> : null);
  return (
    <section className="space-y-2" data-testid="rfid-passage-history">
      <ListToolbar testId="rfid-passage-toolbar" actions={(
        <ExportMenu dataset="rfid_passages" label="lintasan-gerbang" testId="rfid-passage-export"
          filters={[gateId ? ["device_id", "eq", gateId] : whId && ["warehouse_id", "eq", whId]]} sort={[{ key: "started_at", dir: "desc" }]} />
      )}><h3 className="text-fs-14 font-bold">Rombongan yang lewat</h3></ListToolbar>
      {err && rows.length > 0 && <ErrorNotice message={err} onRetry={() => load()} />}
      <ResponsiveTable testId="rfid-passage" rows={rows} rowKey="id" rowTestId={(p) => `rfid-passage-row-${p.id}`} what="riwayat lintasan" loading={st.loading && !rows.length} error={rows.length ? null : st.error} onRetry={() => load()}
        empty="Belum ada rombongan yang lewat gerbang ini." onRowClick={(p) => setOpen(p.id)} activeKey={open} columns={[
          { key: "started_at", header: "Waktu", render: (p) => <b>{fmtTime(p.started_at)}</b> },
          { key: "device_name", header: "Gerbang", mobile: "subtitle", render: (p) => p.device_name || "Alat tanpa nama" },
          { key: "verdict", header: "Hasil", mobile: "badge", render: (p) => <Hasil p={p} /> },
          { key: "n", header: "Roll", align: "right", mobile: "amount", render: (p) => p.reads?.length || 0 },
          { key: "red_count", header: "Ditahan", align: "right", render: (p) => p.red_count || 0 },
          { key: "green_count", header: "Lolos", align: "right", render: (p) => p.green_count || 0 },
          { key: "ack", header: "Tindak lanjut", lebar: 260, render: (p) => { const t = tindak(p); return t && <span data-testid={`rfid-passage-ack-info-${p.id}`}>{t}</span>; } },
        ]} />
      {next && <Button testId="rfid-passage-more" onClick={() => load(next)}>Muat lebih lama</Button>}
      {terbuka && (
        <DetailPopup open onClose={() => setOpen(null)} title={`Lintasan ${fmtTime(terbuka.started_at)}`} subtitle={terbuka.device_name || ""} badges={<Hasil p={terbuka} />} testId="rfid-passage-detail">
          {tindak(terbuka) && <p className="mb-2 text-fs-13">Tindak lanjut: {tindak(terbuka)}</p>}
          {terbuka.acknowledge_note && <p className="mb-2 text-fs-13" data-testid={`rfid-passage-note-${terbuka.id}`}>Catatan: {terbuka.acknowledge_note}</p>}
          <ResponsiveTable testId="rfid-passage-rolls" rows={terbuka.reads || []} rowKey="id" what="roll" empty="Tidak ada roll terbaca." columns={[
            { key: "roll_no", header: "Roll", render: (r) => <b>{r.roll_no || r.epc}</b> },
            { key: "result", header: "Hasil", mobile: "badge", render: (r) => <Pill color={(VERDICT[r.result] || VERDICT.info)[0]}>{HASIL[r.result] || "Info"}</Pill> },
            { key: "reason", header: "Keterangan", wrap: true, mobileWrap: true, lebar: 380, render: (r) => r.action || r.reason },
          ]} />
        </DetailPopup>
      )}
    </section>
  );
}
