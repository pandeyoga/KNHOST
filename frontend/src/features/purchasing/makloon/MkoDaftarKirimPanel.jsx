/**
 * MkoDaftarKirimPanel — status daftar kirim roll utuh di kartu langkah SPK (GRG-T6, spec §10).
 *
 * Isi: nomor daftar, status (progres sesi C5 saat dicek), target & batas toleransi, qty yang AKAN dikirim (hasil cek
 * bila sudah dicek), hasil cek muat (bersih/tidak, roll yang harus dikembalikan, roll yang tidak dimuat), dan
 * persetujuan selisih. Tombol menurut status dan izin (`can(perms, "makloon_order", …)`):
 * kirim sesuai cek muat / sesuai daftar, Setujui selisih, Batalkan cek muat, Ubah daftar, Batalkan daftar. Gudang yang wajib cek muat:
 * pemegang izin `wms.approve` bisa mengizinkan bahan yang belum bertag berangkat tanpa cek, sama dengan pesanan (PP-03).
 *
 * Setiap aksi membawa `rev` yang ditampilkan (bila server menerimanya). Galat 404/409 = keadaan di server sudah lain →
 * daftar dan SPK dimuat ulang supaya pengguna melihat keadaan nyata, bukan hanya pesan galat.
 */
import { useState } from "react";
import { Ban, Pencil, Send, ShieldCheck, XCircle } from "lucide-react";
import ConfirmModal from "../../../components/ConfirmModal";
import StatusBadge from "../../../components/StatusBadge";
import useIntentKey from "../../../hooks/useIntentKey";
import { can } from "../../../config/roles";
import { apiErrorText } from "../../../utils/apiError";
import { formatDateTime, formatQty } from "../../../utils/formatters";
import { approveIssuePlan, cancelIssueCheck, cancelIssuePlan, issueFromPlan, izinkanTanpaCek } from "./makloonApi";
import {
  LABEL_HASIL_CEK, LABEL_STATUS_TOLERANSI, NADA_STATUS_DAFTAR, labelStatusDaftar, perluMuatUlang, teksSelisih,
  teksTarget,
} from "./daftarKirim";

const AKTIF = ["draft", "loading", "checked"];
const NADA_HASIL = { clean: ["success", "check"], with_issues: ["danger", "alert"], simulated: ["warning", "alert"] };

/** Alasan tombol kirim mati untuk hasil cek yang tidak sah (urutan sama dengan server, spec §7.3). */
function alasanCekTidakSah(cek) {
  if (!cek) return "";
  if ((cek.kembalikan || []).length) {
    return "Cek muat TIDAK BERSIH: kembalikan roll merah ke rak, keluarkan dengan alasan di handheld, lalu ulangi cek muat.";
  }
  if (!Number(cek.shipped_count)) return "Tidak ada roll daftar yang terbaca di cek muat — ulangi cek muat.";
  if (cek.result === "with_issues") return "Cek muat TIDAK BERSIH: pindaian tidak lengkap — ulangi cek muat.";
  return "";
}

export default function MkoDaftarKirimPanel({ mkoId, seq, plan, perms, onEdit, onReload, onChanged, onGalat }) {
  // Potret saat dialog DIBUKA: {aksi: kirim|setujui|batal|batal_cek, rev, title, message, …}. Sinyal seketika boleh
  // mengganti `plan` selama dialog terbuka; yang dikirim & ditampilkan tetap `rev` dan angka yang dilihat pengguna,
  // jadi daftar yang diubah orang lain di sela itu → server 409 `DAFTAR_KIRIM_BERUBAH` (bukan menyetujui angka baru).
  const [dialog, setDialog] = useState(null);
  const [errKonf, setErrKonf] = useState("");
  const [tolakToleransi, setTolakToleransi] = useState(false);   // server menjawab DI_LUAR_TOLERANSI saat kirim
  const intent = useIntentKey("mkoplan");
  const canIssue = can(perms, "makloon_order", "issue");
  const canApprove = can(perms, "makloon_order", "approve_issue_deviation");
  const bolehIzin = can(perms, "wms", "approve");

  const st = plan.status;
  const aktif = AKTIF.includes(st);
  const unit = plan.unit || "";
  const cek = st === "checked" ? plan.check : null;
  const kirim = plan.kirim || { roll_count: plan.roll_count, qty: plan.total_qty };
  const cekTidakSah = alasanCekTidakSah(cek);
  const butuhSetuju = Boolean(plan.perlu_persetujuan);
  const bisaDikirim = st === "draft" || st === "checked";
  const bolehKirim = canIssue && bisaDikirim && !cekTidakSah && !plan.wajib_cek && (!butuhSetuju || canApprove);
  const tampilIzin = bolehIzin && (Boolean(plan.wajib_cek) || Boolean(cekTidakSah) || (cek?.tidak_dimuat || []).some((t) => t.alasan === "tanpa_tag"));
  const tampilSetujui = canApprove && butuhSetuju && bisaDikirim && !cekTidakSah;
  const [nadaSt, ikonSt] = NADA_STATUS_DAFTAR[st] || ["neutral", "circle"];
  const qtyKirim = `${kirim.roll_count} roll · ${formatQty(kirim.qty)} ${unit}`;

  let petunjuk = "";
  if (st === "draft") petunjuk = plan.wajib_cek ? `Gudang ini mewajibkan cek muat. Cek di handheld: Keluar · Makloon › ${plan.nomor}.${bolehIzin ? "" : " Rollnya belum bertag? Minta izin Kepala Gudang."}`
    : plan.izin_muat ? "" : `Cek muat di handheld: Keluar · Makloon › ${plan.nomor}. Bisa juga dikirim tanpa cek muat.`;
  if (st === "loading") petunjuk = "Cek muat sedang berjalan di handheld — selesaikan di handheld atau batalkan cek muat.";
  if (cekTidakSah) petunjuk = cekTidakSah;
  else if (bisaDikirim && butuhSetuju && !canApprove) {
    petunjuk = "Kiriman di luar toleransi — tunggu persetujuan pemegang izin “Setujui kirim bahan di luar toleransi”.";
  }

  /** Isi dialog dari daftar SAAT INI — dipanggil sekali, saat dialog dibuka (`buka`). */
  function potret(aksi) {
    const dasar = { aksi, rev: plan.rev };
    if (aksi === "kirim") {
      return { ...dasar, title: st === "checked" ? "Kirim bahan sesuai cek muat?" : "Kirim bahan sesuai daftar?",
        message: `Kirim ${qtyKirim} ${plan.product_name || "bahan"} ke ${plan.makloon_name || "mitra"}.`
          + (st === "checked" ? " Hanya roll daftar yang terbaca di cek muat yang dicatat keluar." : ""),
        confirmLabel: "Kirim bahan", withReason: canApprove && butuhSetuju,
        reasonLabel: "Alasan selisih (wajib bila kiriman di luar toleransi)" };
    }
    if (aksi === "setujui") {
      return { ...dasar, title: "Setujui selisih kirim bahan?",
        message: `Kiriman ${qtyKirim} ${teksSelisih(plan.selisih_qty, plan.selisih_pct, unit)} di luar batas `
          + `${formatQty(plan.bawah)}–${formatQty(plan.atas)} ${unit} (${formatQty(plan.toleransi_pct)}%). `
          + "Persetujuan berlaku untuk roll dan jumlah ini saja.",
        confirmLabel: "Setujui selisih", withReason: true, reasonLabel: "Alasan menyetujui selisih" };
    }
    if (aksi === "izin") {
      return { ...dasar, title: "Izinkan kirim tanpa cek muat?", message: `Izin ini hanya untuk ${plan.roll_count} roll di daftar ${plan.nomor || "ini"}. Daftar yang diubah sesudahnya perlu izin baru.`,
        confirmLabel: "Izinkan", withReason: true, reasonLabel: "Kenapa tanpa cek muat?" };
    }
    if (aksi === "batal") {
      return { ...dasar, title: `Batalkan daftar kirim ${plan.nomor || ""}?`,
        message: "Roll tidak berpindah. Sesi cek muat yang masih terbuka di handheld ikut dibatalkan.",
        confirmLabel: "Batalkan daftar", danger: true, withReason: true, reasonLabel: "Alasan membatalkan daftar" };
    }
    return { ...dasar, title: "Batalkan cek muat yang berjalan?",
      message: "Sesi cek muat di handheld ditutup; daftar kembali siap dicek ulang.",
      confirmLabel: "Batalkan cek muat", danger: true, withReason: true, reasonLabel: "Alasan membatalkan cek muat" };
  }

  const buka = (a) => { setErrKonf(""); setTolakToleransi(false); onGalat?.(""); setDialog(potret(a)); };
  const tutup = () => { setDialog(null); setTolakToleransi(false); };

  async function jalankan(alasan) {
    if (!dialog) return;
    const { aksi, rev } = dialog;                    // rev yang DILIHAT saat dialog dibuka, bukan `plan.rev` terkini
    setErrKonf("");
    try {
      let d;
      if (aksi === "kirim") {
        const body = { alasan_selisih: alasan || "", rev };
        d = await intent.send({ mkoId, seq, ...body }, (k) => issueFromPlan(mkoId, seq, body, k));
      } else if (aksi === "setujui") d = await approveIssuePlan(mkoId, seq, alasan, rev);
      else if (aksi === "izin") d = await izinkanTanpaCek(mkoId, seq, alasan, rev);
      else if (aksi === "batal") d = await cancelIssuePlan(mkoId, seq, alasan);
      else if (aksi === "batal_cek") d = await cancelIssueCheck(mkoId, seq, alasan);
      tutup();
      onReload?.(d?.plan);
      if (aksi === "kirim") onChanged?.();
    } catch (e) {
      const teks = apiErrorText(e, "Aksi daftar kirim gagal.");
      if (!perluMuatUlang(e)) { setErrKonf(teks); return; }
      onReload?.(); onChanged?.();
      // Di luar toleransi: dialog tetap terbuka — pemegang izin bisa mengisi alasan selisih lalu kirim lagi.
      if (e?.response?.data?.detail?.code === "DI_LUAR_TOLERANSI") { setTolakToleransi(true); setErrKonf(teks); return; }
      tutup(); onGalat?.(teks);
    }
  }
  const konf = dialog || {};
  const minta = Boolean(konf.withReason) || (konf.aksi === "kirim" && canApprove && tolakToleransi);

  const ap = plan.approval;
  return (
    <div className="rounded-lg border border-kn-divider bg-kn-neutral-soft p-2.5 text-fs-12" data-testid={`mko-dk-panel-${seq}`}>
      <div className="flex flex-wrap items-center justify-between gap-2">
        <p className="font-semibold">Daftar kirim {plan.nomor}</p>
        <StatusBadge testId="mko-dk-status-daftar" tone={nadaSt} icon={ikonSt} label={labelStatusDaftar(plan)} />
      </div>
      {aktif && (
        <div className="mt-1.5 space-y-1">
          <p className="text-kn-text-2" data-testid="mko-dk-target">
            {teksTarget({ target: plan.target_qty, bawah: plan.bawah, atas: plan.atas, pct: plan.toleransi_pct, unit })}
          </p>
          <p data-testid="mko-dk-jumlah">
            Daftar {plan.roll_count} roll = {formatQty(plan.total_qty)} {unit}
            {st === "checked" && ` · terbaca & akan dikirim ${qtyKirim}`}
            {" "}{teksSelisih(plan.selisih_qty, plan.selisih_pct, unit)}
          </p>
          <StatusBadge testId="mko-dk-toleransi" tone={plan.dalam_toleransi ? "success" : "warning"}
            icon={plan.dalam_toleransi ? "check" : "alert"}
            label={plan.dalam_toleransi ? LABEL_STATUS_TOLERANSI.pas
              : butuhSetuju ? LABEL_STATUS_TOLERANSI.di_luar : "Di luar toleransi — sudah disetujui"} />
        </div>
      )}
      {cek && (
        <div className="mt-2 rounded-md border border-kn-divider bg-white px-2.5 py-2" data-testid="mko-dk-cek">
          <div className="flex flex-wrap items-center gap-2">
            <StatusBadge tone={(NADA_HASIL[cek.result] || ["neutral"])[0]} icon={(NADA_HASIL[cek.result] || [])[1]}
              label={`Cek muat ${LABEL_HASIL_CEK[cek.result] || cek.result}`} />
            <span>{cek.shipped_count} roll · {formatQty(cek.shipped_qty)} {unit} terbaca</span>
          </div>
          <p className="mt-0.5 text-kn-text-2">
            {cek.checked_by || "—"}{cek.checked_at ? ` · ${formatDateTime(cek.checked_at)}` : ""}
            {cek.device ? ` · ${cek.device}` : ""}
          </p>
          {(cek.kembalikan || []).length > 0 && (
            <p className="mt-1 font-semibold text-kn-danger-text" data-testid="mko-dk-kembalikan">
              Kembalikan ke rak ({cek.kembalikan.length}):{" "}
              {cek.kembalikan.map((k) => `${k.roll_no || k.epc}${k.sumber === "ditolak" ? " (pengecualian ditolak ERP)" : ""}`)
                .join(", ")}
            </p>
          )}
          {(cek.tidak_dimuat || []).length > 0 && (
            <p className="mt-1" data-testid="mko-dk-tidak-dimuat">
              Tidak dimuat ({cek.tidak_dimuat.length}):{" "}
              {cek.tidak_dimuat.map((t) => `${t.roll_no || "—"} (${formatQty(t.length)} ${unit})`).join(", ")}
              {" "}— tidak ikut terkirim.
            </p>
          )}
        </div>
      )}
      {ap && aktif && (
        <p className="mt-1.5 text-kn-success-text" data-testid="mko-dk-persetujuan">
          Selisih disetujui {ap.by || "—"}{ap.at ? ` · ${formatDateTime(ap.at)}` : ""}{ap.alasan ? ` — ${ap.alasan}` : ""}
        </p>
      )}
      {plan.izin_muat && aktif && (
        <p className="mt-1.5 text-kn-success-text" data-testid="mko-dk-izin-muat">Boleh dikirim tanpa cek muat, diizinkan {plan.izin_muat.by}: {plan.izin_muat.alasan}</p>
      )}
      {st === "issued" && (
        <p className="mt-1.5" data-testid="mko-dk-terkirim">
          Terkirim {formatQty(plan.issued?.qty)} {unit}{plan.issued?.by ? ` oleh ${plan.issued.by}` : ""}.
        </p>
      )}
      {st === "cancelled" && (
        <p className="mt-1.5 text-kn-text-2" data-testid="mko-dk-dibatalkan">
          Daftar dibatalkan{plan.cancel?.alasan ? `: ${plan.cancel.alasan}` : ""}.
        </p>
      )}
      {aktif && (canIssue || bolehIzin) && petunjuk && <p className="mt-1.5 text-kn-text-2" data-testid="mko-dk-petunjuk">{petunjuk}</p>}
      {aktif && (canIssue || tampilSetujui || tampilIzin) && (
        <div className="mt-2 flex flex-wrap gap-2">
          {canIssue && bisaDikirim && (
            <button type="button" className="primary-button btn-sm" data-testid="mko-dk-kirim-plan" disabled={!bolehKirim}
              onClick={() => buka("kirim")}>
              <Send size={12} /> {st === "checked" ? "Kirim bahan sesuai cek muat" : "Kirim bahan sesuai daftar"}
            </button>
          )}
          {tampilSetujui && (
            <button type="button" className="secondary-button btn-sm" data-testid="mko-dk-setujui"
              onClick={() => buka("setujui")}><ShieldCheck size={12} /> Setujui selisih</button>
          )}
          {tampilIzin && (
            <button type="button" className="secondary-button btn-sm" data-testid="mko-dk-izinkan"
              onClick={() => buka("izin")}><ShieldCheck size={12} /> Izinkan tanpa cek muat</button>
          )}
          {canIssue && st === "loading" && (
            <button type="button" className="secondary-button btn-sm" data-testid="mko-dk-batal-cek"
              onClick={() => buka("batal_cek")}><Ban size={12} /> Batalkan cek muat</button>
          )}
          {canIssue && (
            <button type="button" className="secondary-button btn-sm" data-testid="mko-dk-ubah"
              onClick={() => { onGalat?.(""); onEdit?.(); }}><Pencil size={12} /> Ubah daftar</button>
          )}
          {canIssue && (
            <button type="button" className="secondary-button btn-sm" data-testid="mko-dk-batal"
              onClick={() => buka("batal")}><XCircle size={12} /> Batalkan daftar</button>
          )}
        </div>
      )}
      <ConfirmModal open={Boolean(dialog)} testId="mko-dk-konfirmasi" title={konf.title || ""} message={konf.message}
        confirmLabel={konf.confirmLabel} danger={Boolean(konf.danger)} withReason={minta}
        reasonMinLength={5} reasonLabel={konf.reasonLabel} error={errKonf}
        onConfirm={jalankan} onCancel={tutup} />
    </div>
  );
}
