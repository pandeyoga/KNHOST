/** Alamat belum terverifikasi — lengkapi satu per satu dari layar Kebersihan Data (2026-09). */
import { useCallback, useEffect, useState } from "react";
import { MapPin, RefreshCw, Save } from "lucide-react";
import axios, { API } from "../../../services/apiClient";
import ErrorNotice from "../../../components/ErrorNotice";
import KNSelect from "../../../components/KNSelect";
import LocationFields, { locationIncomplete, locationSummary } from "../../../components/LocationFields";
import { notifySuccess } from "../../../utils/feedback";
import { errMsg } from "./configApi";
import Button from "../../../components/Button";
import ListToolbar from "../../../components/ListToolbar";
import ResponsiveTable from "../../../components/ResponsiveTable";
import StatusBadge from "../../../components/StatusBadge";

const STATUS_LABEL = { partial: "Sebagian", unverified: "Belum terverifikasi" };

const kunci = (r) => `${r.collection}/${r.doc_id}`;

export default function LocationBacklogPanel({ canEdit = true }) {
  const [data, setData] = useState(null);
  const [coll, setColl] = useState("");
  const [busy, setBusy] = useState(false);
  const [editing, setEditing] = useState(null);   // row key
  const [draft, setDraft] = useState({});
  const [saving, setSaving] = useState(false);
  const [err, setErr] = useState("");

  const load = useCallback(async () => {
    setBusy(true); setErr("");
    try { const { data: d } = await axios.get(`${API}/data-hygiene/unverified-locations`, { params: { collection: coll || undefined } }); setData(d); }
    catch (e) { setErr(errMsg(e, "Gagal memuat alamat belum terverifikasi.")); }
    finally { setBusy(false); }
  }, [coll]);
  useEffect(() => { load(); }, [load]);

  // UAT 24 Okt (audit UI tahap 2, catatan G0) — galat kelengkapan di blok alamat tampil setelah Simpan gagal validasi.
  const [tried, setTried] = useState(false);
  const startEdit = (r) => { setEditing(`${r.collection}/${r.doc_id}`); setDraft({ ...r, country_code: r.country_code || "ID" }); setErr(""); setTried(false); };
  const save = async (r) => {
    const miss = locationIncomplete(draft, { kodePosOpsional: r.collection === "customers" });   // G2-A — pelanggan cukup sampai kota
    if (miss) { setErr(`Alamat: ${miss}`); setTried(true); return; }
    setSaving(true); setErr("");
    try {
      await axios.post(`${API}/data-hygiene/location/${r.collection}/${r.doc_id}`, draft);
      notifySuccess("Alamat dilengkapi", `${r.doc_label}: ${locationSummary(draft)}`);
      setEditing(null); load();
    } catch (e) { setErr(errMsg(e, "Gagal menyimpan alamat.")); }
    finally { setSaving(false); }
  };

  const labels = data?.labels || {};
  const options = [{ value: "", label: "Semua" }, ...Object.entries(labels).map(([k, v]) => ({ value: k, label: `${v} (${data?.counts?.[k] ?? 0})` }))];

  return (
    <section className="cfg-health" data-testid="location-backlog-panel" style={{ marginTop: 18 }}>
      <ErrorNotice message={err} onRetry={() => setErr("")} />
      <div className="cfg-health-verdict" data-testid="location-backlog-verdict">
        <MapPin size={20} />
        <div>
          <h3 data-testid="location-backlog-headline">{data ? `${data.total} alamat belum terverifikasi` : "Memuat…"}</h3>
          <p>Data lama yang belum punya provinsi, kota/kabupaten, dan kode pos yang sah menurut registry Kemendagri 2025.
            Lengkapi satu per satu: pilih dari daftar atau ketik kode pos untuk isi otomatis. Pelanggan cukup sampai kota; alamat utama di kota yang sama ikut dilengkapi.</p>
        </div>
        <Button kecil icon={RefreshCw} sibuk={busy} testId="location-backlog-refresh" onClick={load}>Muat ulang</Button>
      </div>
      <ListToolbar testId="location-backlog-toolbar" judul="Alamat yang belum lengkap" count={data ? `${data.total} alamat` : null}>
        <div className="w-60 max-w-full"><KNSelect data-testid="location-backlog-collection" aria-label="Jenis data" value={coll} onValueChange={setColl} options={options} className="field" /></div>
      </ListToolbar>
      {data ? (
        <ResponsiveTable testId="location-backlog-table" rows={data.items} empty={<span data-testid="location-backlog-empty">Semua alamat sudah terverifikasi.</span>} rowKey={kunci} rowTestId={(r) => `location-backlog-row-${r.doc_id}`} what="alamat" columns={[
          { key: "doc_label", header: "Data", mobile: "title", render: (r) => <><b>{r.doc_label}</b><span className="block text-fs-12 text-kn-text-2">{r.label}</span></> },
          { key: "alamat", header: "Alamat tersimpan", mobile: "subtitle", wrap: true, mobileWrap: true, lebar: 460, render: (r) => (
            <span data-testid={`location-backlog-current-${r.doc_id}`}>{[r.address, r.city, r.province, r.postal_code].filter(Boolean).join(", ") || "—"}</span>) },
          { key: "status", header: "Status", mobile: "badge", render: (r) => <StatusBadge tone="warning" label={STATUS_LABEL[r.status] || r.status} testId={`location-backlog-status-${r.doc_id}`} /> },
        ]}
        actions={canEdit ? (r) => (editing === kunci(r) ? null
          : <Button kecil icon={MapPin} testId={`location-backlog-edit-${r.doc_id}`} onClick={() => startEdit(r)}>Lengkapi</Button>) : undefined}
        below={(r) => editing === kunci(r) && (
          <div className="grid max-w-[640px] gap-3">
            <LocationFields testId={`locfix-${r.doc_id}`} compact showErrors={tried} kodePosOpsional={r.collection === "customers"} value={draft} onChange={(p) => setDraft((d) => ({ ...d, ...p }))} />
            <div className="flex gap-2">
              <Button kecil jenis="utama" icon={Save} sibuk={saving} testId={`location-backlog-save-${r.doc_id}`} onClick={() => save(r)}>Simpan</Button>
              <Button kecil testId={`location-backlog-cancel-${r.doc_id}`} onClick={() => setEditing(null)}>Batal</Button>
            </div>
          </div>)} />
      ) : null}
    </section>
  );
}
