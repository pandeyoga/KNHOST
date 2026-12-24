/**
 * G1-B (keputusan pemilik 23 Des) — **Cetak ulang label**: centang satu atau beberapa roll, pilih printer tujuan, pilih
 * alasan, cetak. Dialog yang sama dipakai di komputer dan HP gudang, dari daftar label satu dokumen maupun rincian roll.
 *
 * Yang dijaga server (`POST /rfid/print-jobs/ulang`): roll tanpa tag RFID tidak ditolak, printer mati = label menunggu,
 * tag lama tetap berlaku sampai label barunya tercetak, dan roll yang labelnya masih menunggu tidak dicetak dua kali.
 *
 * Roll datang dari `rolls` ([{id, roll_no, …}]) atau dari `source` satu dokumen (`grn:`, `cut:`, `reg:`, `lot:`, `po:`,
 * `manual_receipt:` — dimuat dari `/rfid/label-dokumen`). Satu roll langsung tercentang; banyak roll dicentang sendiri.
 */
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { Printer } from "lucide-react";
import EmptyState from "../../components/EmptyState";
import ErrorNotice from "../../components/ErrorNotice";
import FormModal from "../../components/FormModal";
import KNSelect from "../../components/KNSelect";
import { SearchInput } from "../../components/ListPageParts";
import OkNotice from "../../components/OkNotice";
import axios, { API } from "../../services/apiClient";
import { canCurrent } from "../../config/roles";
import useIntentKey from "../../hooks/useIntentKey";
import { apiErrorText } from "../../utils/apiError";
import { formatQty } from "../../utils/formatters";
import { sebutPrinter } from "../../utils/labelQueue";
import PilihPrinter, { usePrinterTujuan } from "./PilihPrinter";
import { PrintJobModal } from "./PrinterQueuePanel";

/** Alasan cetak ulang (sama dengan `rfid_print_ulang.ALASAN`). */
export const ALASAN_CETAK_ULANG = [
  { value: "damaged", label: "Label rusak" }, { value: "lost", label: "Label hilang" },
  { value: "wrong_roll", label: "Salah tempel" }, { value: "other", label: "Lainnya" },
];
const CARI_MULAI = 8;   // daftar sepanjang ini mendapat kotak cari

/** Keterangan satu roll di daftar centang. */
export const ketRoll = (r) => [r.product_name, r.lot ? `Lot ${r.lot}` : "",
  (r.qty ?? r.length_remaining) != null ? `${formatQty(r.qty ?? r.length_remaining)} ${r.unit || ""}`.trim() : "",
  r.epc_tail ? `tag …${r.epc_tail}` : ""].filter(Boolean).join(" · ");

/** Ringkasan pratinjau server → kalimat "apa yang akan keluar". Murni (teruji). */
export function ringkasUlang(pv) {
  const n = (a) => (pv?.rows || []).filter((r) => r.aksi === a).length;
  const out = [];
  const rfid = n("ganti") + n("tag_baru") + n("tag_ada");
  if (rfid) out.push(`${rfid} label RFID akan dicetak.`);
  if (n("ganti")) out.push("Tag lama tetap berlaku sampai label barunya keluar, jadi cabut label lama sesudah yang baru ditempel.");
  if (n("qr")) out.push(`${n("qr")} label QR akan dicetak (tanpa tag RFID).`);
  return out.join(" ");
}

/** Kalimat hasil sesudah label masuk antrean. */
export function hasilUlang(data) {
  const jobs = data?.jobs || [];
  const nomor = jobs.map((j) => j.job_number).filter(Boolean).join(", ");
  const ke = jobs[0]?.target_device_name ? ` di ${sebutPrinter(jobs[0].target_device_name)}` : "";
  return `${data?.jumlah || 0} label masuk antrean${ke}${nomor ? ` (${nomor})` : ""}.`;
}

export default function CetakUlangDialog({ rolls = null, source = "", judulDokumen = "", alasanAwal = "damaged", onClose, onDone }) {
  const [dok, setDok] = useState({ rolls, memuat: !rolls, err: null, label: judulDokumen, terpotong: 0 });
  const [pilih, setPilih] = useState(() => (rolls && rolls.length === 1 ? [rolls[0].id] : []));
  const [cari, setCari] = useState("");
  const [alasan, setAlasan] = useState(alasanAwal);
  const [catatan, setCatatan] = useState("");
  const [pv, setPv] = useState(null);
  const [err, setErr] = useState("");
  const [sibuk, setSibuk] = useState(false);
  const [hasil, setHasil] = useState(null);
  const [lihatJob, setLihatJob] = useState("");
  const niat = useIntentKey("cetak-ulang");
  const jalan = useRef(false);   // tekan dobel = satu permintaan
  const muat = useCallback(async () => {
    if (rolls || !source) return;
    setDok((d) => ({ ...d, memuat: true, err: null }));
    try {
      const { data } = await axios.get(`${API}/rfid/label-dokumen`, { params: { source } });
      const got = data.rolls || [];
      setDok({ rolls: got, memuat: false, err: null, label: judulDokumen || data.source_label || "", terpotong: data.terpotong ? data.batas : 0 });
      if (got.length === 1) setPilih([got[0].id]);
    } catch (e) { setDok((d) => ({ ...d, memuat: false, err: e })); }
  }, [rolls, source, judulDokumen]);
  useEffect(() => { muat(); }, [muat]);

  const semua = useMemo(() => dok.rolls || [], [dok.rolls]);
  const gudang = semua.find((r) => pilih.includes(r.id))?.warehouse_id || semua[0]?.warehouse_id || "";
  const tujuan = usePrinterTujuan({ warehouseId: gudang });
  const terpilih = useMemo(() => semua.filter((r) => pilih.includes(r.id)).map((r) => r.id), [semua, pilih]);   // urutan dokumen
  const kunci = terpilih.join(",");
  const { siap: printerSiap, printerId } = tujuan;
  useEffect(() => {   // apa yang akan terjadi per roll — tanpa mengubah apa pun
    setPv(null);
    if (!kunci || !printerSiap || hasil) return undefined;
    let aktif = true;
    const t = setTimeout(() => {
      axios.post(`${API}/rfid/print-jobs/ulang/preview`, { roll_ids: kunci.split(","), printer_id: printerId })
        .then((r) => { if (aktif) setPv(r.data); }).catch((e) => { if (aktif) setErr(apiErrorText(e, "Roll belum bisa diperiksa.")); });
    }, 250);
    return () => { aktif = false; clearTimeout(t); };
  }, [kunci, printerSiap, printerId, hasil]);

  const term = cari.trim().toLowerCase();
  const tampil = term ? semua.filter((r) => [r.roll_no, r.product_name, r.sku, r.lot].some((v) => String(v || "").toLowerCase().includes(term))) : semua;
  const semuaTampil = tampil.length > 0 && tampil.every((r) => pilih.includes(r.id));
  const tekan = (id) => { setErr(""); setPilih((p) => (p.includes(id) ? p.filter((x) => x !== id) : [...p, id])); };
  const tekanSemua = () => { setErr(""); setPilih((p) => (semuaTampil ? p.filter((id) => !tampil.some((r) => r.id === id))
    : [...new Set([...p, ...tampil.map((r) => r.id)])])); };
  const lewat = new Map((pv?.rows || []).filter((r) => r.aksi === "lewati").map((r) => [r.roll_id, r.keterangan]));
  const jumlah = pv ? pv.jumlah : terpilih.length;
  const perluCatatan = alasan === "other" && catatan.trim().length < 5;

  const kirim = async () => {
    if (jalan.current) return;
    jalan.current = true;
    setSibuk(true); setErr("");
    const isi = { roll_ids: terpilih, printer_id: printerId, reason_code: alasan, note: catatan.trim() };
    try {
      const { data } = await niat.send(isi, (key) => axios.post(`${API}/rfid/print-jobs/ulang`, isi, { headers: { "Idempotency-Key": key } }));
      setHasil(data);
      onDone?.(data);
    } catch (e) { setErr(apiErrorText(e, "Label belum bisa dicetak ulang.")); } finally { jalan.current = false; setSibuk(false); }
  };

  if (lihatJob) return <PrintJobModal jobId={lihatJob} onClose={onClose} />;
  if (hasil) {
    return (
      <FormModal open onClose={onClose} title="Cetak ulang label" subtitle={dok.label} icon={Printer} testId="cetak-ulang" footer={
        <div className="flex items-center justify-end gap-2">
          <button type="button" className="secondary-button" onClick={() => setLihatJob(hasil.jobs[0].id)}
            data-testid="cetak-ulang-lihat">Lihat antrean</button>
          <button type="button" className="primary-button" onClick={onClose} data-testid="cetak-ulang-selesai">Selesai</button>
        </div>}>
        <div className="space-y-2">
          <OkNotice message={hasilUlang(hasil)} testId="cetak-ulang-hasil" />
          {hasil.printer_warning && <div className="notice-bar warning" data-testid="cetak-ulang-menunggu">{hasil.printer_warning}</div>}
          {(hasil.dilewati || []).map((d) => (
            <p key={d.roll_id} className="text-fs-13 text-kn-warning-text" data-testid={`cetak-ulang-lewat-${d.roll_id}`}>{d.roll_no || "Roll"} dilewati: {d.reason}</p>))}
        </div>
      </FormModal>
    );
  }
  return (
    <FormModal open onClose={onClose} title="Cetak ulang label" subtitle={dok.label} icon={Printer} testId="cetak-ulang"
      onSubmit={kirim} busy={sibuk} error={err} submitTestId="cetak-ulang-kirim"
      submitLabel={jumlah ? `Cetak ulang ${jumlah} label` : "Cetak ulang"}
      submitDisabled={!terpilih.length || !printerSiap || (pv && !pv.bisa_cetak) || perluCatatan}>
      <div className="space-y-3">
        {dok.memuat && <p className="text-fs-13 text-kn-text-2" role="status" data-testid="cetak-ulang-memuat">Memuat daftar roll…</p>}
        {dok.err && <ErrorNotice message={dok.err} onRetry={muat} testId="cetak-ulang-muat-error" />}
        {!dok.memuat && !dok.err && semua.length === 0 && <EmptyState kind="empty" what="roll dokumen ini di gudang" compact testId="cetak-ulang-kosong" />}
        {semua.length > 0 && (
          <div>
            <div className="mb-1 flex items-center justify-between gap-2">
              <span className="field-label !mb-0">Roll yang dicetak ulang ({terpilih.length} dari {semua.length})</span>
              {semua.length > 1 && <button type="button" className="link-button min-h-touch text-fs-13 sm:min-h-0" onClick={tekanSemua}
                data-testid="cetak-ulang-semua">{semuaTampil ? "Kosongkan" : "Pilih semua"}</button>}
            </div>
            {semua.length >= CARI_MULAI && <SearchInput value={cari} onChange={setCari} testId="cetak-ulang-cari" className="mb-1.5 w-full"
              placeholder="Cari nomor roll, produk, lot" />}
            {dok.terpotong > 0 && <p className="mb-1 text-fs-12 text-kn-warning-text" data-testid="cetak-ulang-terpotong">
              Baru {dok.terpotong} roll pertama yang ditampilkan. Roll lain dicetak ulang dari rincian rollnya.</p>}
            <ul className="max-h-60 divide-y divide-kn-divider overflow-y-auto rounded-lg border border-kn-divider" data-testid="cetak-ulang-daftar">
              {tampil.map((r) => (
                <li key={r.id}>
                  <label className="flex min-h-touch cursor-pointer items-center gap-2.5 px-2.5 py-1.5" data-testid={`cetak-ulang-roll-${r.id}`}>
                    <input type="checkbox" className="h-5 w-5 shrink-0" checked={pilih.includes(r.id)} onChange={() => tekan(r.id)}
                      data-testid={`cetak-ulang-pilih-${r.id}`} />
                    <span className="min-w-0 flex-1">
                      <span className="block text-fs-14 font-semibold">{r.roll_no || "Roll tanpa nomor"}</span>
                      <span className="block truncate text-fs-12 text-kn-text-2">{ketRoll(r)}</span>
                      {lewat.has(r.id) && <span className="block text-fs-12 text-kn-warning-text"
                        data-testid={`cetak-ulang-sebab-${r.id}`}>Dilewati: {lewat.get(r.id)}</span>}
                    </span>
                  </label>
                </li>))}
              {tampil.length === 0 && <li><EmptyState kind="filtered" what="roll" compact testId="cetak-ulang-tidak-cocok" onReset={() => setCari("")} /></li>}
            </ul>
          </div>)}
        <PilihPrinter tujuan={tujuan} testId="cetak-ulang-printer" disabled={sibuk}
          kosong="Belum ada printer yang terdaftar. Label tetap masuk antrean dan bisa dipindah begitu ada printer." />
        <div>
          <span className="field-label">Alasan</span>
          <KNSelect data-testid="cetak-ulang-alasan" aria-label="Alasan cetak ulang" className="field field-touch w-full" value={alasan}
            onValueChange={setAlasan} options={ALASAN_CETAK_ULANG} />
        </div>
        {alasan === "other" && (
          <label className="block">
            <span className="field-label">Tulis alasannya</span>
            <input className="field field-touch w-full" value={catatan} maxLength={300} onChange={(e) => setCatatan(e.target.value)}
              placeholder="mis. tulisan label pudar" data-testid="cetak-ulang-catatan" />
          </label>)}
        {pv && ringkasUlang(pv) && <p className="rounded-lg bg-kn-neutral-soft px-3 py-2 text-fs-13 text-kn-text"
          data-testid="cetak-ulang-ringkas">{ringkasUlang(pv)}</p>}
      </div>
    </FormModal>
  );
}

/** Tombol pembuka dialog. Tampil hanya untuk pengguna yang boleh mencetak label gudang. */
export function CetakUlangButton({ rolls = null, source = "", judulDokumen = "", alasanAwal, label = "Cetak ulang label",
  testId = "cetak-ulang-buka", className = "secondary-button btn-sm btn-hp", ikon = 13, disabled = false, onDone }) {
  const [buka, setBuka] = useState(false);
  if (!canCurrent("wms", "print") || (!source && !(rolls || []).length)) return null;
  return (
    <>
      <button type="button" className={className} disabled={disabled} data-testid={testId}
        onClick={(e) => { e.stopPropagation(); setBuka(true); }}><Printer size={ikon} aria-hidden="true" /> {label}</button>
      {buka && (
        <span onClick={(e) => e.stopPropagation()}>
          <CetakUlangDialog rolls={rolls} source={source} judulDokumen={judulDokumen} alasanAwal={alasanAwal}
            onClose={() => setBuka(false)} onDone={onDone} />
        </span>)}
    </>
  );
}
