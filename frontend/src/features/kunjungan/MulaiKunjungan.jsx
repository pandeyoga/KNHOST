/**
 * MulaiKunjungan: pilih toko (atau prospek, atau tulis nama toko yang belum terdaftar), tujuan, dan catatan, lalu masuk.
 * Lokasi HP dibaca saat form dibuka; tidak didapat = kunjungan tetap bisa dimulai. Dari rencana: tokonya sudah terisi.
 */
import { useCallback, useEffect, useState } from "react";
import { LocateFixed, MapPin } from "lucide-react";
import Button from "../../components/Button";
import ErrorNotice from "../../components/ErrorNotice";
import FormModal from "../../components/FormModal";
import KNSelect from "../../components/KNSelect";
import useDomainEnums from "../../hooks/useDomainEnums";
import TokoPicker from "../crm/picker/TokoPicker";
import { apiErrorText } from "../../utils/apiError";
import { ambilProspekAktif, lokasiSekarang } from "./kunjunganApi";

const JENIS = [{ value: "toko", label: "Pelanggan" }, { value: "prospek", label: "Prospek" }, { value: "baru", label: "Toko belum terdaftar" }];
export const namaProspek = (l) => (l.company ? `${l.company} (${l.name})` : l.name);

/** Pemilih pelanggan / prospek / nama bebas. `value` = { jenis, toko, lead_id, nama }. */
export function PilihTujuan({ value, onChange, entityId, testId, bebas = false }) {
  const [prospek, setProspek] = useState(null);
  const [galat, setGalat] = useState("");
  const muat = useCallback(() => {
    setGalat("");
    ambilProspekAktif().then(setProspek).catch((e) => setGalat(apiErrorText(e, "Daftar prospek gagal dimuat.")));
  }, []);
  useEffect(() => { if (value.jenis === "prospek") muat(); }, [value.jenis, muat]);
  return (
    <div className="grid gap-3">
      <label className="grid gap-1">
        <span className="field-label">Yang dikunjungi</span>
        <KNSelect className="field" value={value.jenis} aria-label="Yang dikunjungi" data-testid={`${testId}-jenis`}
          onValueChange={(jenis) => onChange({ jenis, toko: null, lead_id: "", nama: "" })} options={bebas ? JENIS : JENIS.slice(0, 2)} />
      </label>
      {value.jenis === "toko" && (
        <TokoPicker testId={`${testId}-toko`} entityId={entityId} value={value.toko} onPick={(toko) => onChange({ ...value, toko })} onClear={() => onChange({ ...value, toko: null })} />
      )}
      {value.jenis === "prospek" && <ErrorNotice message={galat} onRetry={muat} testId={`${testId}-prospek-galat`} />}
      {value.jenis === "prospek" && !galat && (
        <KNSelect className="field" searchable aria-label="Prospek" data-testid={`${testId}-prospek`} value={value.lead_id}
          placeholder={prospek ? "Pilih prospek" : "Memuat prospek…"} emptyText="Belum ada prospek aktif"
          onValueChange={(lead_id) => onChange({ ...value, lead_id, nama: namaProspek((prospek || []).find((l) => l.id === lead_id) || { name: "" }) })}
          options={(prospek || []).map((l) => ({ value: l.id, label: namaProspek(l) }))} />
      )}
      {value.jenis === "baru" && (
        <label className="grid gap-1">
          <span className="field-label">Nama toko</span>
          <input className="field" value={value.nama} maxLength={120} onChange={(e) => onChange({ ...value, nama: e.target.value })} data-testid={`${testId}-nama`} />
        </label>
      )}
    </div>
  );
}
export const TUJUAN_KOSONG = { jenis: "toko", toko: null, lead_id: "", nama: "" };
export const tujuanTerisi = (t) => Boolean(t.lead_id || t.toko || (t.jenis === "baru" && t.nama.trim()));

export default function MulaiKunjungan({ rencana, entityId, sibuk, galat, onClose, onMulai }) {
  const [tujuan, setTujuan] = useState(TUJUAN_KOSONG);
  const [f, setF] = useState({ purpose: rencana?.purpose || "", notes: rencana?.note || "" });
  const [lokasi, setLokasi] = useState(null);     // null = sedang dibaca · {} = tidak didapat
  const { options } = useDomainEnums();
  const baca = useCallback(() => { setLokasi(null); lokasiSekarang().then(setLokasi); }, []);
  useEffect(() => { baca(); }, [baca]);
  const dituju = rencana || { customer_id: tujuan.toko?.id, lead_id: tujuan.lead_id, customer_name: tujuan.toko?.name || tujuan.nama.trim() };
  const mulai = () => onMulai({
    customer_id: dituju.customer_id || "", lead_id: dituju.lead_id || "", customer_name: dituju.customer_name, purpose: f.purpose, notes: f.notes.trim(), ...(lokasi || {}),
  });
  return (
    <FormModal open size="sm" icon={MapPin} title={rencana ? `Kunjungi ${rencana.customer_name}` : "Mulai kunjungan"} testId="kunjungan-mulai" onClose={onClose}
      onSubmit={mulai} submitLabel="Mulai kunjungan" submitTestId="kunjungan-mulai-kirim" busy={sibuk} error={galat} submitDisabled={!rencana && !tujuanTerisi(tujuan)}
      dirty={tujuanTerisi(tujuan) || f.purpose !== (rencana?.purpose || "") || f.notes !== (rencana?.note || "")}>
      <div className="grid gap-3">
        {!rencana && <PilihTujuan bebas value={tujuan} onChange={setTujuan} entityId={entityId} testId="kunjungan-mulai" />}
        <label className="grid gap-1">
          <span className="field-label">Tujuan kunjungan</span>
          <KNSelect className="field" value={f.purpose} aria-label="Tujuan kunjungan" placeholder="Pilih tujuan" data-testid="kunjungan-mulai-tujuan"
            onValueChange={(purpose) => setF((s) => ({ ...s, purpose }))} options={options("visit_purpose", [{ value: "", label: "Tidak disebutkan" }])} />
        </label>
        <label className="grid gap-1">
          <span className="field-label">Catatan</span>
          <textarea className="textarea" rows={2} value={f.notes} maxLength={500} data-testid="kunjungan-mulai-catatan" onChange={(e) => setF((s) => ({ ...s, notes: e.target.value }))} />
        </label>
        <div className="flex flex-wrap items-center gap-2 text-fs-13 text-kn-text-2" role="status" data-testid="kunjungan-mulai-lokasi">
          <LocateFixed size={16} aria-hidden="true" />
          {lokasi === null ? "Membaca lokasi…" : lokasi.lat == null ? "Lokasi belum terbaca. Kunjungan tetap bisa dimulai, tetapi jaraknya tidak tercatat."
            : `Lokasi terbaca${lokasi.accuracy ? `, ketelitian ${Math.round(lokasi.accuracy)} m` : ""}.`}
          {lokasi && lokasi.lat == null && <Button kecil onClick={baca} testId="kunjungan-mulai-lokasi-ulang">Coba lagi</Button>}
        </div>
      </div>
    </FormModal>
  );
}
