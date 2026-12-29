/**
 * CatatMutasiModal (G3-E1, RB-1) — Rekonsiliasi Bank › baris mutasi belum cocok › "Catat dari mutasi".
 *
 * Permintaan pemilik N6 + tambahan 29 Nov butir 2: jurnal dan akunnya langsung terbuat dari baris mutasi tanpa pindah
 * halaman. Pop-up ini memilih JENIS (dari server: `GET /bank-reconciliation/lines/{id}/catat-pilihan`, sesuai arah, izin,
 * dan pengaturan PT) lalu mengirim satu permintaan `POST …/catat` — dokumen terbuat, terposting, dan baris tercocokkan
 * dalam satu aksi. Nominal, tanggal, rekening, dan PT diambil server dari baris mutasi.
 *
 * Jenis yang tidak tersedia tampil mati dengan alasannya (izin, akun belum dipetakan, daftar akun kosong, tagihan biaya
 * belum dipakai PT). Di atas batas orang kedua pencatatan menjadi PENGAJUAN (tombol "Ajukan"); bukti wajib ditandai dan
 * diunggah di sini (`POST …/lampiran`).
 *
 * Perbaikan tinjauan akhir G4 (I-3) — jenis ber-golongan `arahan` (Tagihan biaya) TIDAK dicatat di sini: tombolnya
 * membuka pemilih Bayar pemasok berisi tagihan biaya (`onBayarPemasok(line, ledger)`), lalu dibayar dari mutasi ini.
 *
 * G6-C (RB-2) — jenis `tagihan_biaya_baru` (golongan dokumen): isian tagihan biaya (`TagihanDariMutasiForm`) dikirim
 * bersama lampiran baris; tagihan dibuat lalu dibayar dari mutasi ini sekaligus (atau diajukan ke orang kedua di atas
 * batas, lalu dibayar dari mutasi ini sesudah disetujui). Konfirmasi menyebut nominal dan PT (N5).
 */
import { useCallback, useEffect, useMemo, useState } from "react";
import { FilePlus2, Paperclip, Trash2 } from "lucide-react";
import axios, { API } from "../../../services/apiClient";
import { formatCurrency, formatDate } from "../../../utils/formatters";
import FormModal from "../../../components/FormModal";
import ErrorNotice from "../../../components/ErrorNotice";
import StatusBadge from "../../../components/StatusBadge";
import { KNSelect } from "../../../components/KNSelect";
import { apiErrorText } from "../../../utils/apiError";
import { moneyDelete, moneyPost } from "../../../utils/moneyRequest";
import useIntentKey from "../../../hooks/useIntentKey";
import { askReason } from "../../../services/confirmService";
import { downloadFile } from "../../../hooks/useBlobUrl";   // berkas terlindung: Authorization + X-Entity-Id
import { confirmMoney } from "../../../utils/moneyConfirm";
import { useTerbaru } from "../../../hooks/useSaatBuka";
import { useEntityScope } from "../../../context/EntityScopeContext";
import { kodeGalat } from "../../../utils/intentKeys";
import { KEPALA_TETAP } from "../../../services/tanyaKembar";
import TagihanMungkinDibayar from "./TagihanMungkinDibayar";
import TagihanDariMutasiForm, { cekTagihan, kirimTagihan, perluOrangKedua, tagihanAwal } from "./TagihanDariMutasiForm";

/** Masa bawaan = bulan sebelum tanggal mutasi (setoran pajak/gaji biasanya untuk masa lalu). */
export function masaSebelum(tanggal) {
  const m = /^(\d{4})-(\d{2})/.exec(String(tanggal || ""));
  if (!m) return "";
  let y = Number(m[1]);
  let b = Number(m[2]) - 1;
  if (b < 1) { b = 12; y -= 1; }
  return `${y}-${String(b).padStart(2, "0")}`;
}

const akunLabel = (a) => `${a.code}${a.name ? ` · ${a.name}` : ""}`;
/** Jenis yang terkena kontrol orang kedua & bukti (`bank_line_booking_service.JENIS[..].dua_orang`). */
const BERBUKTI = ["biaya_bank", "biaya", "prive", "tagihan_biaya_baru"];   // G6-C — + bukti tagihan biaya

export default function CatatMutasiModal({ line, onClose, onDone, onError, onBayarPemasok = null }) {
  const [data, setData] = useState(null);
  const [err, setErr] = useState("");
  const [busy, setBusy] = useState(false);
  const [jenis, setJenis] = useState("");
  const [isi, setIsi] = useState({ account_code: "", rekening_lawan_id: "", pajak_jenis: "", gaji_jenis: "",
    masa: masaSebelum(line?.stmt_date), note: "", referensi: "" });
  const [tagihan, setTagihan] = useState(() => tagihanAwal(line));   // G6-C (RB-2)
  const [mirip, setMirip] = useState(null);   // PP-15 — tagihan terbuka yang mungkin dibayar mutasi ini
  const { entities } = useEntityScope();
  const intent = useIntentKey("brcatat");
  const batalIntent = useIntentKey("brcatatbatal");
  const cocokIntent = useIntentKey("brcatatcocok");
  const set = (p) => setIsi((cur) => ({ ...cur, ...p }));

  const galatInduk = useTerbaru(onError);
  const load = useCallback(async () => {
    setErr("");
    try {
      const r = await axios.get(`${API}/bank-reconciliation/lines/${line.id}/catat-pilihan`);
      setData(r.data);
      setJenis((cur) => cur || (r.data?.jenis || []).find((j) => j.tersedia)?.id || "");
    } catch (e) { setErr(apiErrorText(e)); setData({ jenis: [], lampiran: [] }); galatInduk.current?.(e); }
  }, [line.id, galatInduk]);
  useEffect(() => { load(); }, [load]);

  const pilih = useMemo(() => (data?.jenis || []).find((j) => j.id === jenis) || null, [data, jenis]);
  const berakunPilihan = pilih && ["biaya", "pendapatan"].includes(pilih.id);
  const arahan = pilih?.golongan === "arahan" ? pilih.arahan || null : null;   // G4 (I-3) — bukan dicatat di sini
  const lampiran = data?.lampiran || [];
  const tb = pilih?.id === "tagihan_biaya_baru";   // G6-C (RB-2) — buat tagihan biaya dari mutasi ini
  const tarifTb = pilih?.ppn_efektif ?? pilih?.ppn_rate;
  // G6-C putaran perbaikan 1 — tagihan dari baris ini sudah ada tetapi belum dibayar (disetujui, menunggu pemegang izin
  // bayar; atau kait bayar gagal): lanjutkan "bayar dari mutasi ini" tanpa mengisi ulang (server memakai tagihan itu).
  const dmBaris = (data?.line || line)?.dari_mutasi || {};
  const lanjutTb = tb && dmBaris.jenis === "tagihan_biaya_baru" && Boolean(dmBaris.doc_id) && dmBaris.status === "proses";
  const salahTb = tb && !lanjutTb ? cekTagihan(tagihan, data?.line || line, tarifTb) : "";
  // Perbaikan putaran 1 (I-3) — Pindah Dana yang sudah ada untuk sisi rekening ini: baris menaut ke kasnya.
  const pdnAda = pilih?.id === "pindah_dana" && (pilih.pdn_terbuka || []).length === 1 ? pilih.pdn_terbuka[0] : null;
  const kurang = !pilih || !pilih.tersedia
    || (arahan && !onBayarPemasok)
    || (berakunPilihan && !isi.account_code)
    || (pilih.id === "pindah_dana" && !pdnAda && !isi.rekening_lawan_id)
    || (pilih.id === "setor_pajak" && (!isi.pajak_jenis || !isi.masa))
    || (pilih.id === "setor_gaji" && (!isi.gaji_jenis || !isi.masa))
    || Boolean(salahTb)
    || ((pilih.lampiran_wajib || (tb && !lanjutTb && pilih.wajib_lampiran)) && lampiran.length === 0);

  async function unggah(file) {
    if (!file) return;
    setErr("");
    const fd = new FormData();
    fd.append("file", file);
    try {
      await moneyPost(`${API}/bank-reconciliation/lines/${line.id}/lampiran`, fd, "");
      await load();
    } catch (e) { setErr(apiErrorText(e)); }
  }

  async function hapus(a) {
    setErr("");
    try { await moneyDelete(`${API}/bank-reconciliation/lines/${line.id}/lampiran/${a.id}`, ""); await load(); }
    catch (e) { setErr(apiErrorText(e)); }
  }

  /** Perbaikan putaran 1 (I-1) — kas catat-langsung yang tertinggal (jurnal gagal) dibatalkan dulu sebelum jenis lain. */
  async function batalTertinggal() {
    const kt = data?.kas_tertinggal || {};
    const reason = await askReason({ title: `Batalkan kas ${kt.number || ""}?`, danger: true, reasonLabel: "Alasan membatalkan",
      message: "Kas yang sudah tercatat dari mutasi ini dibatalkan (jurnalnya dibalik); sesudah itu mutasi bisa dicatat dengan "
        + "jenis lain.", reasonRequired: true, reasonMinLength: 5, confirmLabel: "Batalkan kas",
      testId: "recon-catat-tertinggal-reason" });
    if (reason === null || reason === undefined) return;
    setErr("");
    try {
      await batalIntent.send({ id: line.id, reason },
        (k) => moneyPost(`${API}/bank-reconciliation/lines/${line.id}/catat/batal`, { reason }, k));
      setJenis("");
      await load();
    } catch (e) { setErr(apiErrorText(e)); }
  }

  /** `tetap` = tagihan terbuka yang mirip sudah dilihat, dan jawabannya "Tetap catat baru". */
  async function kirim(tetap = false) {
    if (kurang) return;
    if (arahan) { onBayarPemasok(data?.line || line, arahan.ledger || ""); return; }
    const body = { jenis: pilih.id, note: isi.note };
    if (berakunPilihan) body.account_code = isi.account_code;
    if (pilih.id === "pindah_dana" && !pdnAda) body.rekening_lawan_id = isi.rekening_lawan_id;
    if (pilih.id === "setor_pajak") Object.assign(body, { pajak_jenis: isi.pajak_jenis, masa: isi.masa, referensi: isi.referensi });
    if (pilih.id === "setor_gaji") Object.assign(body, { gaji_jenis: isi.gaji_jenis, masa: isi.masa, referensi: isi.referensi });
    if (lanjutTb) {
      const lnx = data?.line || line;
      const ok = await confirmMoney({ title: `Bayar tagihan ${dmBaris.doc_number || ""} dari mutasi ini?`,
        effect: "Tagihan biaya yang sudah terposting dibayar dari mutasi ini atas nama Anda; mutasi ini tertaut.",
        amount: lnx.amount, entityId: lnx.entity_id, entities, confirmLabel: "Bayar tagihan", testId: "recon-tb-confirm" });
      if (!ok) return;
    } else if (tb) {
      const lnx = data?.line || line;
      const ok = tetap || await confirmMoney({
        title: ajukanTb ? "Ajukan tagihan biaya dari mutasi ini?" : "Buat dan bayar tagihan biaya dari mutasi ini?",
        effect: ajukanTb ? "Tagihan biaya diajukan ke orang kedua; sesudah disetujui, tagihan dibayar dari mutasi ini."
          : "Tagihan biaya dicatat sebagai hutang lalu langsung dibayar dari mutasi ini; mutasi ini tertaut.",
        amount: lnx.amount, entityId: lnx.entity_id, entities,
        confirmLabel: ajukanTb ? "Ajukan tagihan" : "Buat & bayar", testId: "recon-tb-confirm" });
      if (!ok) return;
      body.tagihan = { ...kirimTagihan(tagihan, tarifTb), notes: isi.note, lampiran_ids: lampiran.map((a) => a.id) };
    }
    setBusy(true); setErr("");
    try {
      const r = await intent.send({ id: line.id, ...body },
        (k) => moneyPost(`${API}/bank-reconciliation/lines/${line.id}/catat`, body, k, tetap ? { headers: { [KEPALA_TETAP]: "1" } } : undefined));
      onDone?.(r.data?.pesan || "Mutasi dicatat.");
    } catch (e) {
      if (kodeGalat(e) === "MUNGKIN_PEMBAYARAN") setMirip(e.response.data.detail);
      else { setMirip(null); setErr(apiErrorText(e)); onError?.(e); }
    }
    finally { setBusy(false); }
  }

  /** PP-15 — pembayarannya sudah tercatat: mutasi ini dicocokkan ke kas itu, tidak ada tagihan atau kas baru. */
  async function cocokkan(x) {
    setBusy(true); setErr("");
    try {
      await cocokIntent.send({ id: line.id, txn: x.kas_id }, (k) => moneyPost(`${API}/bank-reconciliation/lines/${line.id}/match`, { txn_id: x.kas_id }, k));
      onDone?.(`Mutasi dicocokkan dengan pembayaran ${x.nomor} (${x.kas_nomor}).`);
    } catch (e) { setErr(apiErrorText(e)); onError?.(e); }
    finally { setBusy(false); }
  }

  const ln = data?.line || line;
  const ajukanTb = tb && perluOrangKedua(pilih?.kontrol, ln.amount);
  const ajukan = Boolean(pilih?.dua_orang) || ajukanTb;
  const labelKirim = arahan ? "Pilih tagihan biaya"
    : lanjutTb ? `Bayar tagihan ${formatCurrency(ln.amount)}`
    : tb ? `${ajukanTb ? "Ajukan tagihan" : "Buat & bayar tagihan"} ${formatCurrency(ln.amount)}`
      : `${ajukan ? "Ajukan" : "Catat"} ${formatCurrency(ln.amount)}`;
  const opsi = (rows, fn) => (rows || []).map(fn);
  return (
    <FormModal open onClose={onClose} size="md" icon={FilePlus2} title="Catat dari mutasi" testId="recon-catat-modal"
      subtitle={`${formatDate(ln.stmt_date)} · ${ln.direction === "in" ? "dana masuk" : "dana keluar"} `
        + `${formatCurrency(ln.amount)} · ${ln.entity_name || ""} · ${ln.bank_account_name || ""}`}
      onSubmit={() => kirim()} busy={busy} submitDisabled={kurang} submitTestId="recon-catat-submit"
      submitLabel={labelKirim}>
      <ErrorNotice message={err} onDismiss={() => setErr("")} testId="recon-catat-error" />
      {data === null ? (
        <p className="text-fs-12 text-kn-text-2" data-testid="recon-catat-loading">Memuat jenis pencatatan…</p>
      ) : (
        <>
          {data.kas_tertinggal && (
            <div className="mb-2 rounded-md border border-kn-divider p-2" data-testid="recon-catat-tertinggal">
              <p className="text-fs-12 text-kn-warning-text">{data.kas_tertinggal.pesan}</p>
              <button type="button" className="secondary-button btn-sm mt-1" data-testid="recon-catat-tertinggal-batal"
                onClick={batalTertinggal}>Batalkan pencatatan sebelumnya</button>
            </div>
          )}
          {data.alasan_baris && (
            <p className="text-fs-12 text-kn-warning-text" data-testid="recon-catat-alasan-baris">{data.alasan_baris}</p>
          )}
          <fieldset className="mt-1" data-testid="recon-catat-jenis">
            <legend className="field-label">Jenis pencatatan</legend>
            {(data.jenis || []).map((j) => (
              <label key={j.id} data-testid={`recon-catat-jenis-${j.id}`}
                className={`flex items-start gap-2 border-b border-kn-divider py-2 last:border-0 ${j.tersedia ? "" : "opacity-60"}`}>
                <input type="radio" name="catat-jenis" value={j.id} checked={jenis === j.id} disabled={!j.tersedia}
                  data-testid={`recon-catat-pilih-${j.id}`} onChange={() => setJenis(j.id)} className="mt-1" />
                <span className="min-w-0">
                  <span className="text-fs-13 font-semibold text-kn-text">{j.label}</span>
                  <span className="block text-fs-12 text-kn-text-2">{j.keterangan}</span>
                  {!j.tersedia && j.alasan && (
                    <span className="block text-fs-12 text-kn-warning-text" data-testid={`recon-catat-alasan-${j.id}`}>{j.alasan}</span>
                  )}
                </span>
              </label>
            ))}
          </fieldset>

          {pilih?.tersedia && arahan && (
            <p className="mt-3 text-fs-12 text-kn-text" data-testid="recon-catat-arahan">
              Tagihan biaya tidak dicatat dari sini. Pilih tagihan biayanya (atau buat dulu di Keuangan › Hutang › Tagihan
              › Buat tagihan biaya), lalu bayar dari mutasi ini — nominal, tanggal, dan rekening mengikuti mutasi, dan kas
              pembayarannya langsung tertaut.
            </p>
          )}
          {pilih?.tersedia && !arahan && (
            <div className="mt-3 grid grid-cols-1 gap-3" data-testid="recon-catat-isian">
              {lanjutTb && (
                <p className="text-fs-12 text-kn-text" data-testid="recon-tb-lanjut">
                  {dmBaris.pesan || `Tagihan biaya ${dmBaris.doc_number || ""} dari mutasi ini sudah ada dan belum dibayar.`}{" "}
                  Tekan <b>Bayar tagihan</b> untuk membayarnya dari mutasi ini — isian tagihan tidak perlu diulang.
                </p>
              )}
              {tb && !lanjutTb && (
                <>
                  <TagihanDariMutasiForm pilih={pilih} line={ln} value={tagihan} onChange={(v) => { setMirip(null); setTagihan(v); }} />
                  {salahTb && <p className="text-fs-12 text-kn-warning-text" data-testid="recon-tb-salah">{salahTb}</p>}
                  {mirip && <TagihanMungkinDibayar mirip={mirip} busy={busy} onTetap={() => kirim(true)} onCocokkan={cocokkan}
                    onBayar={onBayarPemasok && ((x) => onBayarPemasok(ln, "", { type: "vendor_bill", id: x.id }))} />}
                </>
              )}
              {berakunPilihan && (
                <div>
                  <label className="field-label">Akun <span className="req">*</span></label>
                  <KNSelect data-testid="recon-catat-akun" className="field" value={isi.account_code} placeholder="Pilih akun"
                    options={opsi(pilih.akun, (a) => ({ value: a.code, label: akunLabel(a) }))}
                    onValueChange={(v) => set({ account_code: v || "" })} />
                </div>
              )}
              {!berakunPilihan && (pilih.akun || []).length > 0 && (
                <p className="text-fs-12 text-kn-text-2" data-testid="recon-catat-akun-tetap">
                  Akun: <b>{akunLabel(pilih.akun[0])}</b> (dari Pemetaan Akun PT ini)
                </p>
              )}
              {pdnAda && (
                <p className="text-fs-12 text-kn-text" data-testid="recon-catat-pdn-ada">
                  Ditautkan ke Pindah Dana <b>{pdnAda.number}</b> yang sudah ada (rekening {pdnAda.rekening_lawan}) —
                  tidak membuat Pindah Dana baru.
                </p>
              )}
              {pilih.id === "pindah_dana" && !pdnAda && (
                <div>
                  <label className="field-label">
                    {ln.direction === "in" ? "Rekening asal" : "Rekening tujuan"} <span className="req">*</span>
                  </label>
                  <KNSelect data-testid="recon-catat-rekening" className="field" value={isi.rekening_lawan_id}
                    placeholder="Pilih rekening" options={opsi(pilih.rekening, (r) => ({ value: r.id, label: r.name }))}
                    onValueChange={(v) => set({ rekening_lawan_id: v || "" })} />
                </div>
              )}
              {pilih.id === "setor_pajak" && (
                <div>
                  <label className="field-label">Jenis pajak <span className="req">*</span></label>
                  <KNSelect data-testid="recon-catat-pajak" className="field" value={isi.pajak_jenis} placeholder="Pilih jenis pajak"
                    options={opsi(pilih.pajak_jenis, (p) => ({ value: p.kode,
                      label: p.akun_siap === false ? `${p.nama} (akun hutang belum dipetakan)` : p.nama }))}
                    onValueChange={(v) => set({ pajak_jenis: v || "" })} />
                </div>
              )}
              {pilih.id === "setor_gaji" && (
                <div>
                  <label className="field-label">Jenis setoran <span className="req">*</span></label>
                  <KNSelect data-testid="recon-catat-gaji" className="field" value={isi.gaji_jenis} placeholder="Pilih jenis"
                    options={opsi(pilih.gaji_jenis, (g) => ({ value: g.kode, label: g.nama }))}
                    onValueChange={(v) => set({ gaji_jenis: v || "" })} />
                </div>
              )}
              {["setor_pajak", "setor_gaji"].includes(pilih.id) && (
                <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
                  <div>
                    <label className="field-label" htmlFor="recon-catat-masa">Masa <span className="req">*</span></label>
                    <input id="recon-catat-masa" type="month" className="field" data-testid="recon-catat-masa" value={isi.masa}
                      onChange={(e) => set({ masa: e.target.value })} />
                  </div>
                  <div>
                    <label className="field-label" htmlFor="recon-catat-ref">Nomor bukti setor</label>
                    <input id="recon-catat-ref" className="field" data-testid="recon-catat-referensi" value={isi.referensi}
                      maxLength={120} onChange={(e) => set({ referensi: e.target.value })} />
                  </div>
                </div>
              )}
              <div>
                <label className="field-label" htmlFor="recon-catat-note">Catatan</label>
                <textarea id="recon-catat-note" className="field" rows={2} maxLength={500} data-testid="recon-catat-note"
                  value={isi.note} onChange={(e) => set({ note: e.target.value })} />
              </div>
              {pilih.batas_f8 > 0 && (
                <p className="text-fs-12 text-kn-text-2" data-testid="recon-catat-f8">
                  Biaya di atas {formatCurrency(pilih.batas_f8)} dicatat sebagai tagihan biaya (pilihan Tagihan biaya di
                  atas: buat dari mutasi ini, atau bayar yang sudah ada), bukan dari sini.
                </p>
              )}
              {ajukan && !tb && (
                <StatusBadge tone="warning" icon="clock" testId="recon-catat-dua-orang"
                  label={`Di atas ${formatCurrency(data.batas?.orang_kedua || 0)}: diajukan, tercatat sesudah disetujui orang lain`} />
              )}
              {ajukanTb && (
                <StatusBadge tone="warning" icon="clock" testId="recon-tb-dua-orang"
                  label="Diajukan ke orang kedua; dibayar dari mutasi ini sesudah disetujui" />
              )}
              {BERBUKTI.includes(pilih.id) && (
                <div data-testid="recon-catat-lampiran">
                  <p className="field-label">
                    Bukti transfer / nota {(pilih.lampiran_wajib || (tb && pilih.wajib_lampiran))
                      ? <span className="req">*</span> : <span className="text-kn-text-2">(opsional)</span>}
                  </p>
                  {lampiran.map((a) => (
                    <div key={a.id} className="flex items-center justify-between gap-2 text-fs-12" data-testid={`recon-catat-lampiran-${a.id}`}>
                      <button type="button" className="link-button" data-testid={`recon-catat-lampiran-buka-${a.id}`}
                        onClick={() => downloadFile(`${API}/bank-reconciliation/lines/${line.id}/lampiran/${a.id}`, a.filename)
                          .catch((e) => setErr(apiErrorText(e)))}>
                        <Paperclip size={12} aria-hidden="true" /> {a.filename}
                      </button>
                      <button type="button" className="icon-button" aria-label={`Hapus ${a.filename}`}
                        data-testid={`recon-catat-lampiran-hapus-${a.id}`} onClick={() => hapus(a)}>
                        <Trash2 size={14} aria-hidden="true" />
                      </button>
                    </div>
                  ))}
                  <input type="file" accept="image/*,application/pdf" className="mt-1 text-fs-12"
                    data-testid="recon-catat-unggah" onChange={(e) => unggah(e.target.files?.[0])} />
                </div>
              )}
            </div>
          )}
        </>
      )}
    </FormModal>
  );
}
