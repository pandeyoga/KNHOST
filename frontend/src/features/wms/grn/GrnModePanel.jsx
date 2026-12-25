/**
 * GrnModePanel (GRN Fase 7) — tab "Cara mencatat barang datang": tiap PT memilih Kedatangan Barang atau cara lama
 * (`PUT /goods-receipts/mode`, wajib alasan). G7-L6 — satu baris per PT; angka & tugas yang berjalan di jendela rincian.
 */
import { useState } from "react";
import { ArrowRightLeft } from "lucide-react";
import axios, { API } from "../../../services/apiClient";
import { askReason } from "../../../services/confirmService";
import Button from "../../../components/Button";
import DetailPopup from "../../../components/DetailPopup";
import ErrorNotice from "../../../components/ErrorNotice";
import { HelpTip } from "../../../components/ListPageParts";
import ListToolbar from "../../../components/ListToolbar";
import OkNotice from "../../../components/OkNotice";
import ResponsiveTable from "../../../components/ResponsiveTable";
import StatusBadge from "../../../components/StatusBadge";
import { docStatusLabel } from "../../../utils/docStatus";
import useReceivingMode, { notifyReceivingModeChanged } from "../../../hooks/useReceivingMode";
import Rincian from "../../settings/Rincian";
import { errText } from "./grnApi";
import { formatQty } from "../../../utils/formatters";

const BANTUAN = "Kedatangan Barang: setiap kiriman pemasok atau makloon dicatat dengan surat jalan, dihitung, dan dicocokkan sebelum "
  + "menambah stok. Cara lama: diterima per tugas di Barang Masuk.";
const mulaiLama = (e) => e.started_legacy + e.legacy_in_flight.length;
const Mode = ({ e }) => (
  <StatusBadge testId={`grn-mode-pill-${e.entity_id}`} tone={e.mode === "grn" ? "success" : "neutral"} label={e.mode === "grn" ? "Kedatangan Barang" : "Cara lama, per tugas"} />
);

export default function GrnModePanel() {
  const { data } = useReceivingMode();
  const [msg, setMsg] = useState("");
  const [err, setErr] = useState("");
  const [busy, setBusy] = useState("");
  const [bukaId, setBukaId] = useState("");
  const rows = data?.entities || [];
  const buka = rows.find((e) => e.entity_id === bukaId);

  // UAT 24 Okt (audit UI tahap 2) — dialog alasan standar yang menyebut PT & cara tujuan.
  const ganti = async (e) => {
    const target = e.mode === "grn" ? "legacy" : "grn";
    const message = target === "grn"
      ? "Barang dari pemasok dan makloon hanya masuk stok lewat Kedatangan Barang yang ditutup (surat jalan, hitung fisik, cocokkan). "
        + "Tombol terima di layar lama (Barang Masuk, \"Terima Hasil\" order makloon, aplikasi gudang) disembunyikan dan ditolak. "
        + `${e.started_legacy} tugas yang sudah mulai diterima tetap boleh diselesaikan di layar lama.`
        + (!e.closed_grns ? " Belum ada Kedatangan yang ditutup di PT ini; sebaiknya coba dulu." : "")
      : "Layar Barang Masuk lama aktif kembali untuk semua tugas. Kedatangan yang sedang berjalan tetap bisa diselesaikan.";
    const reason = await askReason({
      title: target === "grn" ? `Pakai Kedatangan Barang di ${e.entity_name}?` : `Kembali ke cara lama di ${e.entity_name}?`,
      message, reasonLabel: "Alasan perubahan (tercatat di riwayat)", reasonMinLength: 5,
      confirmLabel: target === "grn" ? "Pakai Kedatangan Barang" : "Kembali ke cara lama",
    });
    if (reason === null) return;
    setBusy(e.entity_id); setErr("");
    try {
      const r = (await axios.put(`${API}/goods-receipts/mode`, { entity_id: e.entity_id, mode: target, reason: reason.trim() })).data;
      setMsg(r.mode === "grn" ? `${r.entity_name} kini memakai Kedatangan Barang.${r.legacy_in_flight_marked ? ` ${r.legacy_in_flight_marked} tugas lama tetap boleh diselesaikan di layar lama.` : ""}`
        : `${r.entity_name} kembali ke cara lama.`);
      notifyReceivingModeChanged();
    } catch (x) { setBukaId(""); setErr(errText(x)); } finally { setBusy(""); }
  };
  const tombol = (e, di = "") => (
    <Button kecil={!di} icon={ArrowRightLeft} testId={`grn-mode-switch-${e.entity_id}${di}`} sibuk={busy === e.entity_id} onClick={() => ganti(e)}>
      {e.mode === "grn" ? "Kembali ke cara lama" : "Pakai Kedatangan Barang"}
    </Button>
  );
  const angka = (nama, ambil) => (e) => <span data-testid={`grn-mode-${nama}-${e.entity_id}`}>{ambil(e)}</span>;
  const kolom = [
    { key: "entity_name", header: "PT", mobile: "title", render: (e) => <span className="font-semibold">{e.entity_name}</span> },
    { key: "mode", header: "Cara sekarang", mobile: "badge", render: (e) => <Mode e={e} /> },
    { key: "waiting_tasks", header: "Tugas menunggu barang", align: "right", mobile: "field", render: angka("waiting", (e) => e.waiting_tasks) },
    { key: "started_legacy", header: "Berjalan di layar lama", align: "right", mobile: "field", render: angka("started", mulaiLama) },
    { key: "open_grns", header: "Kedatangan terbuka", align: "right", mobile: "field", render: angka("open", (e) => e.open_grns) },
    { key: "closed_grns", header: "Kedatangan ditutup", align: "right", mobile: "field", render: angka("closed", (e) => e.closed_grns) },
  ];
  return (
    <div data-testid="grn-mode-panel">
      <OkNotice message={msg} onDismiss={() => setMsg("")} testId="grn-mode-msg" />
      <ErrorNotice message={err} onDismiss={() => setErr("")} testId="grn-mode-error" />
      <ListToolbar testId="grn-mode-bilah" count={data ? `${rows.length} PT` : ""}>
        <HelpTip text={BANTUAN} testId="grn-mode-help" label="Tentang cara mencatat barang datang" />
      </ListToolbar>
      <ResponsiveTable testId="grn-mode" rows={rows} rowKey="entity_id" columns={kolom} loading={!data} what="PT"
        rowTestId={(e) => `grn-mode-card-${e.entity_id}`} onRowClick={(e) => setBukaId(e.entity_id)} activeKey={bukaId} actions={(e) => tombol(e)}
        empty="Belum ada PT aktif." />
      <DetailPopup open={!!buka} onClose={() => setBukaId("")} title={buka?.entity_name || ""} testId="grn-mode-rincian" maxWidth="max-w-xl"
        badges={buka ? <Mode e={buka} /> : null} footer={buka ? tombol(buka, "-rincian") : null}>
        {buka ? (
          <>
            <Rincian isi={[["Tugas menunggu barang", buka.waiting_tasks], ["Berjalan di layar lama", mulaiLama(buka)],
              ["Kedatangan terbuka", buka.open_grns], ["Kedatangan ditutup", buka.closed_grns]]} />
            {buka.mode === "grn" && buka.legacy_in_flight.length > 0 ? (
              <div data-testid={`grn-mode-inflight-${buka.entity_id}`} className="mt-3 text-fs-13">
                <h4 className="cfg-section-title">Tugas lama yang masih boleh diselesaikan</h4>
                <ul className="grid gap-1">
                  {buka.legacy_in_flight.map((t) => <li key={t.id}>{t.po_number}, {t.product_name}: {formatQty(t.received_qty || 0)} dari {formatQty(t.expected_qty)} {t.unit} ({docStatusLabel(t.status)})</li>)}
                </ul>
                <p className="mt-1 text-kn-text-2">Buka Operasi WMS, lalu Terima Cepat.</p>
              </div>
            ) : null}
          </>
        ) : null}
      </DetailPopup>
    </div>
  );
}
