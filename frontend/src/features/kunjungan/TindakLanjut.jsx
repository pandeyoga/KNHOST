/**
 * Tindak lanjut bertanggal dari kunjungan, prospek, dan catatan interaksi: terlambat, hari ini, nanti. Klik baris = selesaikan
 * atau undur. Pemiliknya diingatkan lewat lonceng pada harinya.
 */
import { useCallback, useEffect, useState } from "react";
import { CalendarClock, Check, Plus } from "lucide-react";
import Button from "../../components/Button";
import FormModal from "../../components/FormModal";
import ListToolbar from "../../components/ListToolbar";
import MetricRow from "../../components/MetricRow";
import ResponsiveTable from "../../components/ResponsiveTable";
import StatusBadge from "../../components/StatusBadge";
import { apiErrorText } from "../../utils/apiError";
import { formatDate } from "../../utils/formatters";
import { notifySuccess } from "../../utils/feedback";
import { PilihTujuan, TUJUAN_KOSONG, tujuanTerisi } from "./MulaiKunjungan";
import { ambilTindakLanjut, catatTindakLanjut, selesaikanTindakLanjut, undurTindakLanjut } from "./kunjunganApi";
import TanggalCepat from "./TanggalCepat";

const NADA = { terlambat: "danger", hari_ini: "warning", nanti: "neutral", selesai: "success" };
export function KeadaanTindakLanjut({ f }) {
  const label = f.state === "terlambat" ? `Terlambat ${f.days_late} hari` : { hari_ini: "Hari ini", nanti: "Akan datang", selesai: "Selesai" }[f.state];
  return <StatusBadge tone={NADA[f.state]} label={label} />;
}

/** Selesaikan atau undur satu tindak lanjut. */
export function TindakLanjutDialog({ f, onClose, onSaved }) {
  const [undur, setUndur] = useState(false);
  const [catatan, setCatatan] = useState("");
  const [tanggal, setTanggal] = useState("");
  const [sibuk, setSibuk] = useState(false);
  const [galat, setGalat] = useState("");
  const simpan = async () => {
    setSibuk(true); setGalat("");
    try {
      if (undur) await undurTindakLanjut(f.id, tanggal, catatan.trim()); else await selesaikanTindakLanjut(f.id, catatan.trim());
      notifySuccess(undur ? `Diundur ke ${formatDate(tanggal)}.` : "Tindak lanjut selesai.");
      onSaved();
    } catch (e) { setGalat(apiErrorText(e, "Perubahan belum tersimpan.")); setSibuk(false); }
  };
  return (
    <FormModal open size="sm" icon={CalendarClock} title={f.customer_name || "Tindak lanjut"} subtitle={`${formatDate(f.date)}${f.owner_name ? `, ${f.owner_name}` : ""}`} testId="tindak-lanjut"
      onClose={onClose} busy={sibuk} error={galat} dirty={Boolean(catatan || tanggal)} onSubmit={simpan} submitDisabled={undur && !tanggal}
      submitLabel={undur ? "Simpan tanggal baru" : "Tandai selesai"} submitTestId="tindak-lanjut-simpan">
      <div className="grid gap-3">
        <p className="whitespace-pre-line text-fs-14">{f.note || "Hubungi lagi"}</p>
        {undur && <TanggalCepat value={tanggal} onChange={setTanggal} label="Diundur ke" testId="tindak-lanjut-tanggal" />}
        <label className="grid gap-1">
          <span className="field-label">{undur ? "Yang harus dilakukan (kosong = tetap)" : "Hasilnya (boleh kosong)"}</span>
          <textarea className="textarea" rows={2} maxLength={500} value={catatan} onChange={(e) => setCatatan(e.target.value)} data-testid="tindak-lanjut-catatan" />
        </label>
        <div><Button jenis="teks" onClick={() => { setUndur((u) => !u); setTanggal(""); }} testId="tindak-lanjut-undur">{undur ? "Batal mengundur" : "Undur ke tanggal lain"}</Button></div>
      </div>
    </FormModal>
  );
}

/** Catat tindak lanjut baru; `untuk` = {customer_id|lead_id, nama} bila sudah pasti untuk siapa. */
export function TindakLanjutBaru({ untuk, entityId, onClose, onSaved }) {
  const [tujuan, setTujuan] = useState(TUJUAN_KOSONG);
  const [tanggal, setTanggal] = useState("");
  const [isi, setIsi] = useState("");
  const [sibuk, setSibuk] = useState(false);
  const [galat, setGalat] = useState("");
  const simpan = async () => {
    setSibuk(true); setGalat("");
    try {
      await catatTindakLanjut({ date: tanggal, note: isi.trim(), customer_id: untuk?.customer_id || tujuan.toko?.id || "", lead_id: untuk?.lead_id || tujuan.lead_id || "" });
      notifySuccess(`Dicatat untuk ${formatDate(tanggal)}.`);
      onSaved();
    } catch (e) { setGalat(apiErrorText(e, "Tindak lanjut belum tersimpan.")); setSibuk(false); }
  };
  return (
    <FormModal open size="sm" icon={CalendarClock} title="Catat tindak lanjut" subtitle={untuk?.nama || ""} testId="tindak-lanjut-baru" onClose={onClose} busy={sibuk} error={galat}
      dirty={Boolean(tanggal || isi || tujuanTerisi(tujuan))} submitDisabled={!tanggal || !isi.trim() || (!untuk && !tujuanTerisi(tujuan))} onSubmit={simpan} submitLabel="Simpan"
      submitTestId="tindak-lanjut-baru-simpan">
      <div className="grid gap-3">
        {!untuk && <PilihTujuan value={tujuan} onChange={setTujuan} entityId={entityId} testId="tindak-lanjut-baru" />}
        <TanggalCepat value={tanggal} onChange={setTanggal} label="Tanggal" testId="tindak-lanjut-baru-tanggal" />
        <label className="grid gap-1">
          <span className="field-label">Yang harus dilakukan</span>
          <input className="field" maxLength={500} value={isi} onChange={(e) => setIsi(e.target.value)} data-testid="tindak-lanjut-baru-isi" placeholder="cth: tanyakan hasil contoh kain" />
        </label>
      </div>
    </FormModal>
  );
}

export default function TindakLanjut({ salesId, pilihSales, tampilSales, entityId, bolehTulis = true, awalan, versi, onHitung }) {
  const [d, setD] = useState(null);
  const [galat, setGalat] = useState("");
  const [saring, setSaring] = useState("");
  const [buka, setBuka] = useState(null);
  const [baru, setBaru] = useState(false);
  const muat = useCallback(async () => {
    setGalat("");
    try {
      const r = await ambilTindakLanjut({ ...(salesId ? { sales_id: salesId } : {}), ...(entityId ? { entity_id: entityId } : {}) });
      setD(r || {}); onHitung?.(r?.counts);
    } catch (e) { setGalat(apiErrorText(e, "Tindak lanjut gagal dimuat.")); setD((x) => x || {}); }
  }, [salesId, entityId, onHitung]);
  useEffect(() => { muat(); }, [muat, versi]);
  const n = d?.counts || {};
  const kartu = (kunci, label) => ({ label, value: n[kunci] || 0, active: saring === kunci, onClick: () => setSaring((s) => (s === kunci ? "" : kunci)), testId: `${awalan}-lanjut-${kunci}` });
  const kolom = [
    { key: "date", header: "Tanggal", render: (f) => formatDate(f.date), mobile: "subtitle" },
    { key: "customer_name", header: "Toko atau prospek", mobile: "title", render: (f) => f.customer_name || "Tanpa nama toko" },
    { key: "note", header: "Yang harus dilakukan", wrap: true, lebar: 420, priority: 0 },
    ...(tampilSales ? [{ key: "owner_name", header: "Sales", priority: 1 }] : []),
    { key: "state", header: "Keadaan", mobile: "badge", render: (f) => <KeadaanTindakLanjut f={f} /> },
  ];
  return (
    <>
      <div className="space-y-3">
        <MetricRow testId={`${awalan}-lanjut-angka`} items={[kartu("terlambat", "Terlambat"), kartu("hari_ini", "Hari ini"), kartu("nanti", "Akan datang")]} />
        <ListToolbar testId={`${awalan}-lanjut-bilah`} count={`${(n.terlambat || 0) + (n.hari_ini || 0) + (n.nanti || 0)} tindak lanjut`}
          actions={bolehTulis && <Button icon={Plus} onClick={() => setBaru(true)} testId={`${awalan}-lanjut-baru`}>Catat tindak lanjut</Button>}>{pilihSales}</ListToolbar>
        <ResponsiveTable testId={`${awalan}-lanjut`} columns={kolom} rows={(d?.rows || []).filter((f) => !saring || f.state === saring)} rowKey="id" what="tindak lanjut"
          loading={!d} error={galat} onRetry={muat} filtered={Boolean(saring)} onReset={() => setSaring("")} onRowClick={bolehTulis ? setBuka : undefined}
          empty="Tidak ada tindak lanjut yang menunggu."
          actions={bolehTulis ? (f) => <Button kecil icon={Check} onClick={(e) => { e.stopPropagation(); setBuka(f); }} testId={`${awalan}-lanjut-beres-${f.id}`}>Selesaikan</Button> : undefined} />
      </div>
      {buka && <TindakLanjutDialog f={buka} onClose={() => setBuka(null)} onSaved={() => { setBuka(null); muat(); }} />}
      {baru && <TindakLanjutBaru entityId={entityId} onClose={() => setBaru(false)} onSaved={() => { setBaru(false); muat(); }} />}
    </>
  );
}
