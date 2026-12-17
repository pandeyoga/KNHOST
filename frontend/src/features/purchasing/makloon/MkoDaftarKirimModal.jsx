/**
 * MkoDaftarKirimModal — pop-up "Daftar kirim roll utuh" (GRG-T6, spec 2026-12-16-greige-keluar-per-yard §10).
 *
 * Server menyarankan roll UTUH yang jumlahnya paling dekat jumlah SPK (greige tidak dipotong). Petugas boleh mengubah
 * centang atau menambah roll lain lewat pemilih roll Issue (`MkoIssueRollPicker`); total, selisih, dan status toleransi
 * dihitung ulang di layar setiap centang. Target dan batas selalu dari server — layar tidak bisa mengetik target (KP-1).
 *
 * Dua jalan keluar:
 *  · "Simpan daftar (cek muat di handheld)" → dokumen daftar kirim; C5 mengecek muatan truk terhadap daftar ini.
 *  · "Kirim sekarang tanpa cek muat" → simpan (bila berubah) lalu kirim dari daftar, sesudah konfirmasi yang menyebut
 *    jumlah roll, qty, bahan, dan mitra. Di luar toleransi: hanya pemegang izin, dengan alasan selisih.
 *
 * Mengubah daftar yang sudah ada membawa `rev` yang dilihat saat pop-up dibuka; daftar yang berubah di tempat lain →
 * 409 "muat ulang", dan layar induk memuat ulang daftar & SPK (`onStale`).
 *
 * GRG-BSK-FIX (review akhir, I1) — kolom Grade: roll BS (barang sortir) tampil dengan lencana "BS". Bila pengaturan PT
 * "Roll BS ikut ke langkah makloon berikutnya" mati, server tidak menyarankan roll BS (kotak "Tidak
 * disarankan", alasan GRADE_BS); roll BS tetap bisa ditambah manual (lencana "tambahan").
 */
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { ListChecks, ScanLine, Send } from "lucide-react";
import FormModal from "../../../components/FormModal";
import ConfirmModal from "../../../components/ConfirmModal";
import ErrorNotice from "../../../components/ErrorNotice";
import KNSelect from "../../../components/KNSelect";
import StatusBadge from "../../../components/StatusBadge";
import useIntentKey from "../../../hooks/useIntentKey";
import { apiErrorText } from "../../../utils/apiError";
import { formatQty } from "../../../utils/formatters";
import MkoIssueRollPicker from "./MkoIssueRollPicker";
import { fetchIssueRolls, fetchRollSuggestion, issueFromPlan, saveIssuePlan } from "./makloonApi";
import {
  LABEL_STATUS_TOLERANSI, NADA_STATUS_TOLERANSI, perluMuatUlang, ringkasan, statusCip, teksRingkasan,
} from "./daftarKirim";

const idDaftar = (plan) => (plan?.rolls || []).map((r) => r.roll_id);
const urutRak = (a, b) => String(a.bin_code || "").localeCompare(String(b.bin_code || ""))
  || String(a.roll_no || "").localeCompare(String(b.roll_no || ""));
const himpunanSama = (a, b) => a.length === b.length && a.every((x) => b.includes(x));

export default function MkoDaftarKirimModal({
  mkoId, step, warehouses, defaultWh, plan = null, canApprove = false, onClose, onSaved, onIssued, onStale,
}) {
  const unitLangkah = step.input_unit || "";
  const stokGudang = Object.fromEntries((step.source_stock || []).map((r) => [r.warehouse_id, Number(r.available_qty) || 0]));
  const gudangBerstok = (step.source_stock || []).find((r) => Number(r.available_qty) > 0)?.warehouse_id;
  const [wh, setWh] = useState(plan?.warehouse_id || defaultWh || gudangBerstok || warehouses[0]?.id || "");
  // Daftar yang dilihat pop-up ini: `rev`-nya tetap sejak dibuka, diganti hanya oleh simpan dari pop-up ini sendiri.
  const [daftar, setDaftar] = useState(plan);
  const [saran, setSaran] = useState(null);
  const [muat, setMuat] = useState(false);
  const [errMuat, setErrMuat] = useState("");
  const [sel, setSel] = useState(() => idDaftar(plan));
  const selUntuk = useRef(plan?.warehouse_id || "");   // gudang yang centangnya sudah diisi (daftar / saran)
  const minta = useRef(0);
  const [tambah, setTambah] = useState(false);
  const [pool, setPool] = useState([]);                // roll gudang dari pemilih — panjang roll tambahan
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  const [konfirmasi, setKonfirmasi] = useState(false);
  const [errKonf, setErrKonf] = useState("");
  const intent = useIntentKey("mkoplan");

  const muatSaran = useCallback(async () => {
    if (!wh) return;
    const no = ++minta.current;
    setMuat(true); setErrMuat("");
    try {
      const d = await fetchRollSuggestion(mkoId, step.seq, wh);
      if (no !== minta.current) return;               // jawaban gudang lama yang datang terlambat
      setSaran(d);
      if (selUntuk.current !== wh) { selUntuk.current = wh; setSel((d.rolls || []).map((r) => r.id)); }
    } catch (e) {
      if (no !== minta.current) return;
      setSaran(null); setErrMuat(apiErrorText(e, "Saran roll gagal dimuat."));
    } finally { if (no === minta.current) setMuat(false); }
  }, [mkoId, step.seq, wh]);
  useEffect(() => { muatSaran(); }, [muatSaran]);

  // Panjang roll tambahan: pemilih roll menyimpan datanya sendiri, jadi daftar roll gudang dibaca sekali lagi di sini
  // (hanya saat "Tambah roll lain" dibuka). Galatnya sudah tampil di pemilih (permintaan yang sama).
  useEffect(() => {
    if (!tambah || !wh) return undefined;
    let hidup = true;
    fetchIssueRolls(mkoId, step.seq, wh).then((d) => { if (hidup) setPool(d?.rolls || []); }).catch(() => {});
    return () => { hidup = false; };
  }, [tambah, wh, mkoId, step.seq]);

  const gantiGudang = (v) => {
    const milikDaftar = Boolean(daftar) && v === daftar.warehouse_id;
    setWh(v); setSaran(null); setPool([]); setTambah(false); setErr("");
    setSel(milikDaftar ? idDaftar(daftar) : []);
    selUntuk.current = milikDaftar ? v : "";
  };

  // Roll yang dikenal layar: daftar tersimpan (gudangnya), roll gudang dari pemilih, saran. Panjang terbaru menang
  // (saran > pemilih > potret daftar); `tetap` = selalu tampil di tabel (roll daftar & saran).
  const dikenal = useMemo(() => {
    const m = new Map();
    const isi = (r) => m.set(r.id, { ...m.get(r.id), ...r });
    if (daftar && daftar.warehouse_id === wh) {
      (daftar.rolls || []).forEach((r) => isi({ id: r.roll_id, roll_no: r.roll_no, length: Number(r.length) || 0,
        lot: r.lot, bin_code: r.bin_code, grade: r.grade, tetap: true }));
    }
    pool.forEach((r) => isi({ id: r.id, roll_no: r.roll_no, length: Number(r.length_remaining) || 0, lot: r.lot,
      grade: r.grade }));
    (saran?.rolls || []).forEach((r) => isi({ id: r.id, roll_no: r.roll_no, length: Number(r.length) || 0, lot: r.lot,
      bin_code: r.bin_code, grade: r.grade, tetap: true }));
    return m;
  }, [daftar, wh, pool, saran]);
  const selSet = new Set(sel);
  const baris = [...dikenal.values()].filter((b) => b.tetap || selSet.has(b.id)).sort(urutRak);
  const idsKirim = [...baris.filter((b) => selSet.has(b.id)).map((b) => b.id), ...sel.filter((id) => !dikenal.has(id))];
  const toggle = (id) => setSel((cur) => (cur.includes(id) ? cur.filter((x) => x !== id) : [...cur, id]));

  const sumber = saran || daftar;
  const dasar = sumber ? { target: Number(sumber.target_qty) || 0, bawah: Number(sumber.bawah) || 0,
    atas: Number(sumber.atas) || 0, pct: Number(sumber.toleransi_pct) || 0, unit: sumber.unit || unitLangkah } : null;
  const r = ringkasan([...dikenal.values()], sel, dasar || { target: 0, bawah: 0, atas: 0 });
  const cip = dasar ? statusCip(r, saran?.status, dikenal.size > 0, dasar.bawah) : "";
  const diLuar = r.status === "di_luar";
  // Kirim langsung hanya untuk daftar baru / draf: daftar yang sudah dicek dikirim dari panel sesuai hasil ceknya.
  const bolehKirimLangsung = !daftar || daftar.status === "draft";
  const bisaKirim = Boolean(wh) && idsKirim.length > 0 && (!diLuar || canApprove);
  const unit = dasar?.unit || unitLangkah;

  async function simpan() {
    if (busy || !idsKirim.length) return;
    setBusy(true); setErr("");
    try {
      const d = await saveIssuePlan(mkoId, step.seq, { warehouse_id: wh, roll_ids: idsKirim, rev: daftar?.rev });
      onSaved?.(d.plan);
    } catch (e) {
      setErr(apiErrorText(e, "Daftar kirim gagal disimpan."));
      if (perluMuatUlang(e)) onStale?.();
    } finally { setBusy(false); }
  }

  async function kirimSekarang(alasan) {
    setErrKonf("");
    try {
      let p = daftar;
      if (!p || p.warehouse_id !== wh || !himpunanSama(idDaftar(p), idsKirim)) {
        p = (await saveIssuePlan(mkoId, step.seq, { warehouse_id: wh, roll_ids: idsKirim, rev: daftar?.rev })).plan;
        setDaftar(p);
        onSaved?.(p, { tetapBuka: true });
      }
      const body = { alasan_selisih: alasan || "", rev: p.rev };
      await intent.send({ mkoId, seq: step.seq, ...body }, (k) => issueFromPlan(mkoId, step.seq, body, k));
      setKonfirmasi(false);
      onIssued?.();
    } catch (e) {
      setErrKonf(apiErrorText(e, "Bahan gagal dikirim."));
      if (perluMuatUlang(e)) onStale?.();
    }
  }

  const opsiGudang = warehouses.map((w) => ({
    value: w.id,
    label: `${w.name}${w.code ? ` (${w.code})` : ""} · tersedia ${formatQty(stokGudang[w.id] || 0)} ${unitLangkah}`,
  }));
  const [nada, ikon] = NADA_STATUS_TOLERANSI[cip] || ["neutral", "circle"];
  const td = saran?.tidak_disarankan || [];
  const tdTotal = Number(saran?.tidak_disarankan_total) || 0;

  const kaki = (
    <div className="flex flex-wrap items-center justify-end gap-2">
      <button type="button" className="secondary-button" data-testid="mko-dk-tutup" disabled={busy} onClick={onClose}>
        Batal
      </button>
      {bolehKirimLangsung && (
        <button type="button" className="secondary-button" data-testid="mko-dk-kirim" disabled={busy || !bisaKirim}
          onClick={() => { setErrKonf(""); setKonfirmasi(true); }}>
          <Send size={13} /> Kirim sekarang tanpa cek muat
        </button>
      )}
      <button type="submit" className="primary-button" data-testid="mko-dk-simpan" disabled={busy || !wh || !idsKirim.length}>
        <ListChecks size={13} /> {busy ? "Menyimpan…" : "Simpan daftar (cek muat di handheld)"}
      </button>
    </div>
  );

  return (
    <>
      <FormModal open onClose={onClose} size="md" icon={ListChecks} title="Daftar kirim roll utuh" testId="mko-dk-modal"
        subtitle={`${step.input_name || "Bahan"} → ${step.makloon_name || "mitra"} · langkah ${step.seq}`}
        onSubmit={simpan} busy={busy} error={err} submitDisabled={!wh || !idsKirim.length} footer={kaki}>
        <div className="space-y-3 text-fs-12">
          <label className="block">
            <span className="mb-1 block font-semibold text-kn-text-2">Gudang sumber bahan</span>
            <KNSelect data-testid="mko-dk-warehouse" className="field" value={wh} onValueChange={gantiGudang}
              options={opsiGudang} />
          </label>
          {daftar && daftar.status !== "draft" && (
            <p className="rounded-md bg-kn-warning-soft px-2.5 py-1.5 text-kn-warning-text" data-testid="mko-dk-ubah-catatan">
              {daftar.status === "loading"
                ? "Cek muat daftar ini sedang berjalan — perubahan dipakai handheld sesudah daftarnya dimuat ulang di sana."
                : "Daftar ini sudah dicek di handheld — menyimpan perubahan menggugurkan hasil cek muat; cek ulang sebelum kirim."}
            </p>
          )}
          {errMuat && <ErrorNotice message={errMuat} onRetry={muatSaran} testId="mko-dk-saran-error" />}
          {muat && <p className="text-kn-text-2" data-testid="mko-dk-memuat">Memuat saran roll…</p>}
          {dasar && (
            <div className="rounded-lg border border-kn-divider bg-kn-neutral-soft px-3 py-2">
              <p data-testid="mko-dk-ringkasan">{teksRingkasan(dasar, r)}</p>
              <div className="mt-1.5 flex flex-wrap items-center gap-2">
                <StatusBadge testId="mko-dk-status" tone={nada} icon={ikon} label={LABEL_STATUS_TOLERANSI[cip]} />
                {diLuar && (
                  <span className="text-kn-warning-text" data-testid="mko-dk-perlu-setuju">
                    {canApprove
                      ? "Anda memegang izin menyetujui selisih: kirim langsung meminta alasan selisih."
                      : "Simpan daftar, lalu minta pemegang izin “Setujui kirim bahan di luar toleransi” menyetujui selisihnya."}
                  </span>
                )}
              </div>
            </div>
          )}
          <div className="overflow-x-auto rounded-lg border border-kn-divider">
            <table className="w-full" data-testid="mko-dk-rolls">
              <thead>
                <tr className="text-left text-kn-text-2">
                  <th className="px-2 py-1"><span className="sr-only">Pilih</span></th>
                  <th className="px-2 py-1">No. roll</th>
                  <th className="px-2 py-1">Grade</th>
                  <th className="px-2 py-1 text-right">Panjang</th>
                  <th className="px-2 py-1">Lot</th>
                  <th className="px-2 py-1">Rak</th>
                </tr>
              </thead>
              <tbody>
                {baris.map((b) => (
                  <tr key={b.id} data-testid={`mko-dk-row-${b.id}`} className="border-t border-kn-divider">
                    <td className="px-2 py-1">
                      <input type="checkbox" data-testid={`mko-dk-roll-${b.id}`} checked={selSet.has(b.id)}
                        aria-label={`Pilih roll ${b.roll_no || ""}`} onChange={() => toggle(b.id)} />
                    </td>
                    <td className="px-2 py-1 font-semibold">
                      {b.roll_no || "—"}
                      {!b.tetap && <StatusBadge className="ml-1" tone="info" icon="tag" label="tambahan" />}
                    </td>
                    <td className="px-2 py-1" data-testid={`mko-dk-grade-${b.id}`}>
                      {String(b.grade || "").toUpperCase() === "BS"
                        ? <StatusBadge tone="warning" icon="alert" label="BS" title="Barang sortir — biasanya dijual lewat Pesanan BS" />
                        : (b.grade || "—")}
                    </td>
                    <td className="px-2 py-1 text-right tabular-nums">{formatQty(b.length)} {unit}</td>
                    <td className="px-2 py-1">{b.lot || "—"}</td>
                    <td className="px-2 py-1">{b.bin_code || "—"}</td>
                  </tr>
                ))}
              </tbody>
            </table>
            {!baris.length && !muat && !errMuat && (
              <p className="px-2 py-2 text-kn-text-2" data-testid="mko-dk-kosong">
                Belum ada roll layak di gudang ini — pilih gudang lain atau tambah roll lewat pemindai.
              </p>
            )}
          </div>
          {saran?.kandidat_dibatasi && (
            <p className="text-kn-text-2" data-testid="mko-dk-dibatasi">
              Saran dihitung dari {formatQty(saran.kandidat_dipakai)} roll tertua yang layak — roll lain bisa ditambah
              lewat pemindai.
            </p>
          )}
          <div>
            <button type="button" className="secondary-button" data-testid="mko-dk-tambah" aria-expanded={tambah}
              disabled={!wh} onClick={() => setTambah((v) => !v)}>
              <ScanLine size={13} /> {tambah ? "Tutup pemilih roll" : "Tambah roll lain (pindai/centang)"}
            </button>
            {tambah && wh && (
              <div className="mt-2">
                <MkoIssueRollPicker mkoId={mkoId} step={step} warehouseId={wh} picked={sel} onChange={setSel} />
              </div>
            )}
          </div>
          {tdTotal > 0 && (
            <div className="rounded-lg border border-kn-divider bg-kn-warning-soft px-3 py-2 text-kn-warning-text"
              data-testid="mko-dk-tidak-disarankan">
              <p className="font-semibold">Tidak disarankan ({tdTotal})</p>
              <ul className="mt-1 space-y-0.5">
                {td.map((x) => (
                  <li key={x.roll_id}>{x.roll_no || "—"} · {formatQty(x.length)} {unit} — {x.alasan}</li>
                ))}
              </ul>
              {tdTotal > td.length && <p className="mt-1">…dan {tdTotal - td.length} roll lain.</p>}
            </div>
          )}
        </div>
      </FormModal>
      {/* Di luar FormModal: tombol dialog ini tidak boleh ikut men-submit form pop-up di belakangnya. */}
      <ConfirmModal open={konfirmasi} testId="mko-dk-konfirmasi" title="Kirim bahan tanpa cek muat?"
        message={`Kirim ${r.n} roll · ${formatQty(r.total)} ${unit} ${step.input_name || "bahan"} ke `
          + `${step.makloon_name || "mitra"}. Bahan langsung tercatat keluar ke mitra tanpa cek muat di handheld.`}
        confirmLabel="Kirim bahan" withReason={diLuar && canApprove} reasonMinLength={5}
        reasonLabel="Alasan selisih (wajib bila kiriman di luar toleransi)" error={errKonf}
        onConfirm={kirimSekarang} onCancel={() => setKonfirmasi(false)} />
    </>
  );
}
