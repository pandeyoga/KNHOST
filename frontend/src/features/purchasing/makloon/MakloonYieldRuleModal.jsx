// G5-D (MK-5; tambahan pemilik 3, O12-1) — versi baru satu Aturan Hasil makloon: tahap (wajib), artikel hasil dan/atau
// mitra (opsional = semua), susut %, barang sisa % (opsional), hasil per satuan bahan (opsional, wajib alasan), tanggal
// mulai berlaku (paling cepat hari ini — tidak bisa berlaku mundur). "Akhiri aturan" = versi tidak aktif sejak tanggal itu.
// Izin server: `makloon.configure` (tombol pembukanya disembunyikan bila tidak dipegang).
import { useEffect, useMemo, useState } from "react";
import { Scale } from "lucide-react";
import FormModal from "../../../components/FormModal";
import KNDatePicker from "../../../components/KNDatePicker";
import KNSelect from "../../../components/KNSelect";
import MakloonSelect from "../../../components/MakloonSelect";
import BaseFabricPicker from "../../../components/BaseFabricPicker";
import { fetchStages, saveYieldRule } from "./makloonApi";
import DecimalInput from "../../../components/DecimalInput";
import { parseDecimal } from "../../../utils/decimalInput";

const TEKS_ARTIKEL = {
  judul: "Pilih artikel hasil", keterangan: "Aturan ini hanya berlaku untuk artikel yang dipilih.",
  kosong: "Semua artikel", ketKosong: "Aturan berlaku untuk semua artikel di tahap ini",
};
const angka = (v) => (String(v ?? "").trim() === "" ? null : parseDecimal(v));

export default function MakloonYieldRuleModal({ awal = null, hariIni, onClose, onDone }) {
  const [tahap, setTahap] = useState([]);
  const [f, setF] = useState(() => ({
    stage_code: awal?.stage_code || "", artikel_id: awal?.artikel_id || "", artikel_nama: awal?.artikel_nama || "",
    makloon_id: awal?.makloon_id || "", makloon_name: awal?.makloon_name || "",
    susut_pct: awal?.susut_pct ?? "", sisa_pct: awal?.sisa_pct ?? "", yield_factor: awal?.yield_factor ?? "",
    alasan: "", aktif: true, berlaku_dari: hariIni || "",
  }));
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  const set = (k, v) => setF((p) => ({ ...p, [k]: v }));
  useEffect(() => {
    let hidup = true;
    fetchStages().then((rows) => {
      if (hidup) setTahap((rows || []).filter((s) => (s.kind || "makloon") === "makloon" && s.changes_stage !== false));
    }).catch(() => { if (hidup) setTahap([]); });
    return () => { hidup = false; };
  }, []);
  const pilihTahap = useMemo(() => [{ value: "", label: "— pilih tahap —" },
    ...tahap.map((s) => ({ value: s.value, label: s.label || s.value }))], [tahap]);
  const prosesTahap = tahap.find((s) => s.value === f.stage_code)?.process_type || "";
  const submit = async () => {
    setErr("");
    if (!f.stage_code) { setErr("Pilih tahap proses."); return; }
    const body = { stage_code: f.stage_code, artikel_id: f.artikel_id, makloon_id: f.makloon_id, aktif: f.aktif,
      berlaku_dari: f.berlaku_dari, alasan: f.alasan.trim() };
    if (f.aktif) {
      for (const [k, nama] of [["susut_pct", "Susut"], ["sisa_pct", "Barang sisa"], ["yield_factor", "Hasil per satuan"]]) {
        const v = angka(f[k]);
        if (v !== null && !(v >= 0)) { setErr(`${nama} harus angka 0 atau lebih.`); return; }
        body[k] = v;
      }
      if (body.susut_pct === null) { setErr("Isi susut (persen) — 0 bila tidak ada susut."); return; }
    }
    setBusy(true);
    try { await saveYieldRule(body); onDone?.(); }
    catch (e) {
      const d = e.response?.data?.detail;
      setErr(typeof d === "string" ? d : "Aturan hasil gagal disimpan.");
    } finally { setBusy(false); }
  };
  return (
    <FormModal open onClose={onClose} size="md" icon={Scale} testId="yield-rule-modal" busy={busy} error={err}
      title={awal ? "Versi baru aturan hasil" : "Aturan hasil baru"}
      subtitle="Berlaku untuk SPK yang dibuat sejak tanggal mulai; SPK yang sudah ada tidak berubah."
      onSubmit={submit} submitLabel={f.aktif ? "Simpan aturan" : "Akhiri aturan"} submitTestId="yield-rule-save">
      <div className="grid gap-3 sm:grid-cols-2">
        <label className="text-fs-12 font-semibold sm:col-span-2">Tahap proses
          <KNSelect data-testid="yield-rule-stage" className="field mt-1" value={f.stage_code} options={pilihTahap}
            disabled={!!awal} onValueChange={(v) => set("stage_code", v || "")} />
        </label>
        <div className="text-fs-12 font-semibold">Artikel hasil <span className="font-normal text-kn-text-2">(kosong = semua)</span>
          <div className="mt-1">
            <BaseFabricPicker testId="yield-rule-artikel" value={f.artikel_id} valueName={f.artikel_nama} disabled={!!awal} teks={TEKS_ARTIKEL}
              onChange={(tpl) => setF((p) => ({ ...p, artikel_id: tpl?.id || "", artikel_nama: tpl?.name || "" }))} />
            {f.artikel_id && !awal && (
              <button type="button" className="link-button mt-0.5" data-testid="yield-rule-artikel-clear"
                onClick={() => setF((p) => ({ ...p, artikel_id: "", artikel_nama: "" }))}>Semua artikel</button>
            )}
          </div>
        </div>
        <div className="text-fs-12 font-semibold">Mitra <span className="font-normal text-kn-text-2">(kosong = semua)</span>
          <div className="mt-1">
            <MakloonSelect value={f.makloon_id} valueName={f.makloon_name} processType={prosesTahap} allowCreate={false}
              disabled={!!awal} triggerTestId="yield-rule-mitra" label="Semua mitra"
              onSelect={(m) => setF((p) => ({ ...p, makloon_id: m?.id || "", makloon_name: m?.name || "" }))} />
            {f.makloon_id && !awal && (
              <button type="button" className="link-button mt-0.5" data-testid="yield-rule-mitra-clear"
                onClick={() => setF((p) => ({ ...p, makloon_id: "", makloon_name: "" }))}>Semua mitra</button>
            )}
          </div>
        </div>
        <label className="text-fs-12 font-semibold sm:col-span-2 flex items-center gap-2">
          <input type="checkbox" data-testid="yield-rule-akhiri" checked={!f.aktif} onChange={(e) => set("aktif", !e.target.checked)} />
          Akhiri aturan ini sejak tanggal mulai (tidak dipakai lagi)
        </label>
        {f.aktif && (
          <>
            <label className="text-fs-12 font-semibold">Susut (%)
              <DecimalInput className="field mt-1" data-testid="yield-rule-susut" value={f.susut_pct}
                onChange={(v) => set("susut_pct", v)} placeholder="mis. 3" />
            </label>
            <label className="text-fs-12 font-semibold">Barang sisa (%) <span className="font-normal text-kn-text-2">opsional</span>
              <DecimalInput className="field mt-1" data-testid="yield-rule-sisa" value={f.sisa_pct}
                onChange={(v) => set("sisa_pct", v)} placeholder="mis. 1,5" />
            </label>
            <label className="text-fs-12 font-semibold">Hasil per satuan bahan <span className="font-normal text-kn-text-2">opsional</span>
              <DecimalInput className="field mt-1" data-testid="yield-rule-yield" value={f.yield_factor}
                onChange={(v) => set("yield_factor", v)} placeholder="kosong = gramasi × lebar" />
            </label>
          </>
        )}
        <label className="text-fs-12 font-semibold">Berlaku mulai
          <KNDatePicker className="mt-1" data-testid="yield-rule-mulai" value={f.berlaku_dari} min={hariIni || undefined} onChange={(v) => set("berlaku_dari", v || "")} />
        </label>
        <label className="text-fs-12 font-semibold sm:col-span-2">Catatan / alasan
          <span className="font-normal text-kn-text-2"> (wajib bila hasil per satuan diisi)</span>
          <textarea className="field mt-1" rows={2} maxLength={300} data-testid="yield-rule-alasan" value={f.alasan}
            onChange={(e) => set("alasan", e.target.value)} placeholder="mis. angka penenun 6 bulan terakhir" />
        </label>
      </div>
    </FormModal>
  );
}
