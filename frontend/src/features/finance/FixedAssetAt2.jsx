/**
 * FixedAssetAt2 (G6-C, AT-2) — aksi siklus aset di daftar Aset Tetap: Pindah lokasi (lokasi kerja + pemegang, tanpa
 * jurnal, berriwayat), Selesaikan aset dalam penyelesaian (jurnal Dr aset / Cr aset dalam penyelesaian), dan Terima
 * pelunasan piutang pelepasan (kas masuk berekening). Pola `useAssetMethodActions`: hook mengembalikan tombol per baris
 * dan pop-up-nya, supaya FixedAssetsView tetap ringkas. Wewenang dari izin (`fixed_asset.update` / `.dispose`).
 */
import { useState } from "react";
import { CheckCircle2, MapPin, Wallet } from "lucide-react";
import FormModal from "../../components/FormModal";
import KNSelect from "../../components/KNSelect";
import KNDatePicker from "@/components/KNDatePicker";
import MoneyInput from "../../components/MoneyInput";
import CashAccountField, { cashAccountBlocked } from "../../components/CashAccountField";
import { API } from "../../services/apiClient";
import useIntentKey from "../../hooks/useIntentKey";
import { moneyPost } from "../../utils/moneyRequest";
import { apiErrorText } from "../../utils/apiError";
import { parseDecimal } from "../../utils/decimalInput";
import { formatCurrency, todayWib } from "../../utils/formatters";

/** Nama lokasi kerja dari daftar meta (`meta.lokasi`); kosong = "—". */
export const namaLokasi = (lokasi, id) => (lokasi || []).find((x) => x.id === id)?.name || (id ? id : "—");

/** Sisa piutang pelepasan yang bisa diterima (0 bila tidak dilepas secara piutang). */
export const sisaPiutang = (a) => (a?.status === "disposed" && a?.disposal?.payment === "piutang"
  ? Number(a.disposal.receivable_outstanding || 0) : 0);

function PindahLokasiDialog({ asset, lokasi, busy, error, onCancel, onSubmit }) {
  const [isi, setIsi] = useState({ location_id: asset.location_id || "", holder_name: asset.holder_name || "",
    date: todayWib(), note: "" });
  const set = (p) => setIsi((c) => ({ ...c, ...p }));
  const sama = isi.location_id === (asset.location_id || "") && isi.holder_name === (asset.holder_name || "");
  return (
    <FormModal open onClose={onCancel} title={`Pindah lokasi · ${asset.number}`} icon={MapPin} size="sm"
      subtitle={`${asset.name} · sekarang di ${namaLokasi(lokasi, asset.location_id)}`} testId="asset-move-dialog"
      busy={busy} error={error} submitDisabled={sama} submitLabel="Pindahkan" submitTestId="asset-move-submit"
      onSubmit={() => onSubmit(isi)}>
      <div className="grid gap-3">
        <label className="grid gap-1">
          <span className="field-label">Lokasi kerja</span>
          <KNSelect data-testid="asset-move-lokasi" value={isi.location_id} className="field" placeholder="Pilih lokasi"
            onValueChange={(v) => set({ location_id: v || "" })}
            options={[{ value: "", label: "— Tanpa lokasi —" }, ...(lokasi || []).map((x) => ({ value: x.id, label: x.name }))]} />
        </label>
        <label className="grid gap-1">
          <span className="field-label">Pemegang</span>
          <input className="field" data-testid="asset-move-pemegang" maxLength={80} value={isi.holder_name}
            onChange={(e) => set({ holder_name: e.target.value })} />
        </label>
        <label className="grid gap-1">
          <span className="field-label">Tanggal pindah</span>
          <KNDatePicker data-testid="asset-move-date" value={isi.date} onChange={(v) => set({ date: v })} clearable={false} />
        </label>
        <label className="grid gap-1">
          <span className="field-label">Catatan</span>
          <input className="field" data-testid="asset-move-note" maxLength={300} value={isi.note}
            onChange={(e) => set({ note: e.target.value })} placeholder="opsional" />
        </label>
        <p className="text-fs-12 text-kn-text-2">Pindah lokasi tidak membuat jurnal; riwayatnya tercatat di aset.</p>
      </div>
    </FormModal>
  );
}

function SelesaikanDialog({ asset, busy, error, onCancel, onSubmit }) {
  const [date, setDate] = useState(todayWib());
  return (
    <FormModal open onClose={onCancel} title={`Selesaikan aset · ${asset.number}`} icon={CheckCircle2} size="sm"
      subtitle={`${asset.name} · biaya terkumpul ${formatCurrency(asset.acquisition_cost)}`} testId="asset-adp-dialog"
      busy={busy} error={error} submitLabel="Selesaikan jadi aset" submitTestId="asset-adp-submit"
      onSubmit={() => onSubmit({ date })}>
      <div className="grid gap-3">
        <label className="grid gap-1">
          <span className="field-label">Tanggal selesai (mulai dipakai)</span>
          <KNDatePicker data-testid="asset-adp-date" value={date} onChange={setDate} clearable={false} />
        </label>
        <p className="text-fs-12 text-kn-text-2">
          Biaya dipindah dari aset dalam penyelesaian ke akun aset kategorinya, lalu mulai disusutkan menurut kebijakan
          kategori (masa manfaat, metode, nilai sisa).
        </p>
      </div>
    </FormModal>
  );
}

function TerimaDialog({ asset, busy, error, onCancel, onSubmit }) {
  const sisa = sisaPiutang(asset);
  const [amount, setAmount] = useState(String(sisa || ""));
  const [acc, setAcc] = useState("");
  const [accState, setAccState] = useState("");
  const [date, setDate] = useState(todayWib());
  const nilai = parseDecimal(amount);
  const salah = !(nilai > 0) ? "Isi nominal pelunasan." : nilai > sisa + 0.004 ? `Paling banyak ${formatCurrency(sisa)}.` : "";
  return (
    <FormModal open onClose={onCancel} title={`Terima pelunasan · ${asset.number}`} icon={Wallet} size="sm"
      subtitle={`${asset.disposal?.buyer_name || ""} · sisa piutang ${formatCurrency(sisa)}`} testId="asset-receipt-dialog"
      busy={busy} error={error || salah} submitDisabled={!!salah || cashAccountBlocked(accState, acc)}
      submitLabel={`Terima ${formatCurrency(Number.isFinite(nilai) ? nilai : 0)}`} submitTestId="asset-receipt-submit"
      onSubmit={() => onSubmit({ amount: nilai, bank_account_id: acc, date })}>
      <div className="grid gap-3">
        <label className="grid gap-1">
          <span className="field-label">Nominal diterima</span>
          <MoneyInput testId="asset-receipt-amount" className="field tabular-nums" value={amount} onChange={setAmount} />
        </label>
        <CashAccountField entityId={asset.entity_id} value={acc} onChange={setAcc} onState={setAccState}
          testId="asset-receipt-account" />
        <label className="grid gap-1">
          <span className="field-label">Tanggal terima</span>
          <KNDatePicker data-testid="asset-receipt-date" value={date} onChange={setDate} clearable={false} />
        </label>
      </div>
    </FormModal>
  );
}

/** Tombol & pop-up AT-2 untuk satu daftar aset. `izin` = {ubah, lepas}. */
export function useAssetAt2Actions({ lokasi, reload, notify, izin }) {
  const [aksi, setAksi] = useState(null);   // {jenis: pindah|selesai|terima, asset}
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const niat = { pindah: useIntentKey("famov"), selesai: useIntentKey("faadp"), terima: useIntentKey("farcv") };
  const JALUR = { pindah: "pindah-lokasi", selesai: "selesaikan", terima: "disposal/terima" };
  const PESAN = { pindah: "dipindah lokasinya", selesai: "diselesaikan menjadi aset", terima: "menerima pelunasan" };
  const buka = (jenis, asset) => { setError(""); setAksi({ jenis, asset }); };
  async function kirim(body) {
    const { jenis, asset } = aksi;
    setBusy(true); setError("");
    try {
      await niat[jenis].send({ id: asset.id, ...body },
        (k) => moneyPost(`${API}/fixed-assets/${asset.id}/${JALUR[jenis]}`, body, k));
      notify(`${asset.number} ${PESAN[jenis]}.`);
      setAksi(null);
      await reload();
    } catch (e) { setError(apiErrorText(e, "Aksi aset gagal.")); }
    finally { setBusy(false); }
  }
  function tombol(a) {
    const out = [];
    if (izin.ubah && ["active", "fully_depreciated", "in_progress"].includes(a.status)) {
      out.push(<button key="pindah" type="button" data-testid={`asset-move-btn-${a.id}`} className="secondary-button btn-sm whitespace-nowrap"
        onClick={() => buka("pindah", a)}><MapPin size={12} aria-hidden="true" /> Pindah lokasi</button>);
    }
    if (izin.ubah && a.status === "in_progress") {
      out.push(<button key="selesai" type="button" data-testid={`asset-adp-btn-${a.id}`} className="primary-button btn-sm whitespace-nowrap"
        onClick={() => buka("selesai", a)}><CheckCircle2 size={12} aria-hidden="true" /> Selesaikan</button>);
    }
    if (izin.lepas && sisaPiutang(a) > 0) {
      out.push(<button key="terima" type="button" data-testid={`asset-receipt-btn-${a.id}`} className="primary-button btn-sm whitespace-nowrap"
        onClick={() => buka("terima", a)}><Wallet size={12} aria-hidden="true" /> Terima pelunasan</button>);
    }
    return out;
  }
  const tutup = () => setAksi(null);
  const dialogs = !aksi ? null : aksi.jenis === "pindah"
    ? <PindahLokasiDialog asset={aksi.asset} lokasi={lokasi} busy={busy} error={error} onCancel={tutup} onSubmit={kirim} />
    : aksi.jenis === "selesai"
      ? <SelesaikanDialog asset={aksi.asset} busy={busy} error={error} onCancel={tutup} onSubmit={kirim} />
      : <TerimaDialog asset={aksi.asset} busy={busy} error={error} onCancel={tutup} onSubmit={kirim} />;
  return { tombol, dialogs };
}
