/** bagianMutu — potongan layar yang dipakai beberapa layar aplikasi HP mutu: kartu SPK, pilihan besar, hitung cacat, deret foto. */
import { useState } from "react";
import { Check, Minus, Plus, X } from "lucide-react";
import { API } from "../../../services/apiClient";
import { AttachmentThumb } from "../../../components/AttachmentThumb";
import { IconButton } from "../../../components/Button";
import MediaLightbox from "../../../components/MediaLightbox";
import StatusBadge from "../../../components/StatusBadge";
import { formatDate } from "../../../utils/formatters";
import { INS_DECISION_LABEL, INS_KIND_LABEL } from "../../inspections/inspectionsApi";
import { SPK_TERBUKA } from "../../inspections/aturanSpk";
import TombolFoto from "../bersama/TombolFoto";
import { KartuKerja, useMuat } from "../bersama/bagian";

/** Nama jenis SPK yang muat di kartu HP; jenis lain memakai nama lengkapnya. */
const JENIS = { po_receipt: "Penerimaan PO", makloon_output: "Hasil makloon", return_customer: "Retur pelanggan", return_supplier: "Retur ke pemasok",
  replacement: "Barang pengganti", random_check: "Periksa acak", sales_order: "Permintaan pesanan", qc_4point: "Cacat 4 poin" };
export const jenisSpk = (d) => JENIS[d.kind] || INS_KIND_LABEL[d.kind] || d.kind;
/** Judul kartu: pihaknya; pemeriksaan cacat dan periksa acak tidak punya pihak, jadi barangnya. */
export const pihakSpk = (d) => d.customer_name || d.supplier_name || (["qc_4point", "random_check"].includes(d.kind) && (d.lines || [])[0]?.article) || d.ref_doc_number || jenisSpk(d);
export const jumlahRoll = (d) => `${d.summary?.lines || (d.lines || []).length} roll`;

/** Kosakata, aturan, dan hak akun ini untuk SPK satu badan usaha (`.data`). */
export const useMeta = (pt) => useMuat(pt ? "/inspections/meta" : "", { params: { entity_id: pt } });

function Lencana({ d }) {
  if (d.summary?.hold) return <StatusBadge status="hold" tone="danger" icon="lock">{d.summary.hold} ditahan</StatusBadge>;
  if (d.status === "draft") return <StatusBadge tone="warning" icon="clock">Belum ditugaskan</StatusBadge>;
  if (!SPK_TERBUKA.includes(d.status)) return <StatusBadge status={d.decision === "tolak" ? "rejected" : "done"} tone={d.decision === "tolak" ? "danger" : "success"}>{INS_DECISION_LABEL[d.decision] || "Selesai"}</StatusBadge>;
  return null;
}

export function KartuSpk({ d, onBuka, aksi, segar = "", testId = "hp-spk" }) {
  const s = d.summary || {};
  const terbuka = SPK_TERBUKA.includes(d.status);
  return (
    <KartuKerja testId={`${testId}-${d.number}`} className={segar} judul={pihakSpk(d)} pt={d.entity_id} onBuka={onBuka} aksi={aksi} lencana={<Lencana d={d} />}
      keterangan={[[d.number, jenisSpk(d)].join(" · "), pihakSpk(d) !== d.ref_doc_number && d.ref_doc_number,
        [jumlahRoll(d), terbuka ? (s.inspected ? `${s.inspected} sudah diperiksa` : "belum mulai") : "", d.assigned_name, d.spk_date && formatDate(d.spk_date)].filter(Boolean).join(" · ")]} />
  );
}

/** Pilihan selebar layar: `[{ value, label }]`. Dipakai saat jawabannya satu dan harus terbaca jelas. */
export function PilihanBesar({ judul, pilihan, nilai, onPilih, testId }) {
  return (
    <div role="group" aria-label={judul} data-testid={testId}>
      <p className="field-label">{judul}</p>
      <div className="grid gap-2">
        {pilihan.map((p) => (
          <button key={p.value} type="button" className="kn-chip-touch w-full !justify-between !rounded-xl text-left" aria-pressed={nilai === p.value}
            onClick={() => onPilih(p.value)} data-testid={`${testId}-${p.value}`}><span className="kn-hp-info">{p.label}</span>{nilai === p.value && <Check size={20} aria-hidden="true" />}</button>))}
      </div>
    </div>
  );
}

const BESAR = "btn-touch !h-14 !w-14 [&>svg]:!h-6 [&>svg]:!w-6";
/** Satu angka dengan tombol kurang dan tambah besar, dipakai dengan satu tangan. */
export function Penghitung({ judul, rinci, nilai, onUbah, min = 0, maks = Infinity, testId }) {
  return (
    <div className="m-card flex items-center gap-2 py-2 pl-3 pr-2" data-testid={testId}>
      <div className="min-w-0 flex-1"><p className="kn-hp-title">{judul}</p>{rinci && <p className="kn-hp-support">{rinci}</p>}</div>
      <IconButton icon={Minus} label={`Kurangi ${judul}`} className={BESAR} disabled={nilai <= min} onClick={() => onUbah(-1)} testId={`${testId}-kurang`} />
      <b className="w-9 shrink-0 text-center text-fs-24 tabular-nums" aria-live="polite" data-testid={`${testId}-angka`}>{nilai}</b>
      <IconButton icon={Plus} label={`Tambah ${judul}`} className={`${BESAR} !bg-kn-action-soft !text-kn-action`} disabled={nilai >= maks} onClick={() => onUbah(1)} testId={`${testId}-tambah`} />
    </div>
  );
}

export const urlFoto = (doc, line, f) => `${API}/inspections/${doc.id}/lines/${line.id}/photos/${f.server}`;
/** Satu foto pemeriksaan: dari server, atau dari HP bila belum terkirim. Mengisi kotaknya. */
export function Foto({ doc, line, foto, onBuka, testId }) {
  if (foto.server) return <AttachmentThumb item={{ url: urlFoto(doc, line, foto), filename: foto.name, content_type: foto.type }} fill onOpen={onBuka} testId={testId} />;
  return foto.data ? <img src={`data:${foto.type};base64,${foto.data}`} alt={foto.name} className="h-full w-full object-cover" data-testid={testId} />
    : <span className="grid h-full place-items-center kn-hp-support">Memuat foto</span>;
}

/** Tombol foto dan deret foto yang sudah diambil. `maks` dari server. */
export function DeretFoto({ judul, doc, line, foto, maks, onTambah, onHapus, onGalat, testId = "hp-foto" }) {
  const [buka, setBuka] = useState(-1);
  const [sibuk, setSibuk] = useState(false);
  const server = foto.filter((f) => f.server);
  const tambah = async (berkas) => {
    setSibuk(true); onGalat("");
    try { await onTambah(berkas.slice(0, Math.max(0, maks - foto.length))); } catch (e) { onGalat(e.message || "Foto tidak terbaca. Ambil ulang fotonya."); } finally { setSibuk(false); }
  };
  return (
    <div className="space-y-2" data-testid={testId}>
      {foto.length < maks && <div className="flex [&>label]:flex-1"><TombolFoto jenis="biasa" onFoto={tambah} testId={`${testId}-ambil`}>{sibuk ? "Menyiapkan foto" : `${judul}${foto.length ? ` (${foto.length})` : ""}`}</TombolFoto></div>}
      {foto.length > 0 && (
        <div className="grid grid-cols-3 gap-2">
          {foto.map((f) => (
            <div key={f.id} className="relative aspect-square overflow-hidden rounded-xl border border-kn-divider" data-testid={`${testId}-isi`}>
              <Foto doc={doc} line={line} foto={f} onBuka={() => setBuka(server.indexOf(f))} />
              <IconButton icon={X} label="Hapus foto ini" className="btn-touch absolute right-0 top-0 !border-0 !bg-transparent [&>svg]:!h-7 [&>svg]:!w-7 [&>svg]:rounded-full [&>svg]:bg-white [&>svg]:p-1.5" onClick={() => onHapus(f.id)} testId={`${testId}-hapus`} />
            </div>))}
        </div>
      )}
      {buka >= 0 && <MediaLightbox items={server.map((f) => ({ url: urlFoto(doc, line, f), filename: f.name, content_type: f.type }))} index={buka} onClose={() => setBuka(-1)} testId={`${testId}-besar`} />}
    </div>
  );
}
