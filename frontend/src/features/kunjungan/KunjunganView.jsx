/**
 * KunjunganView — Kunjungan Sales untuk komputer dan HP (G6-D). Tab: Tim (cakupan tim/semua) · Minggu ini · Tindak lanjut ·
 * Riwayat. Sales hanya miliknya; penyelia memilih sales dari orang dalam cakupannya (server yang menyaring).
 */
import { useCallback, useEffect, useMemo, useState } from "react";
import FilterSelect from "../../components/FilterSelect";
import PageTabs from "../../components/PageTabs";
import { can, dataScopeOf } from "../../config/roles";
import { apiErrorText } from "../../utils/apiError";
import KunjunganRincian from "./KunjunganRincian";
import { ambilTim, hariIni, seninDari } from "./kunjunganApi";
import PapanTim from "./PapanTim";
import RencanaMinggu from "./RencanaMinggu";
import RiwayatKunjungan from "./RiwayatKunjungan";
import TindakLanjut from "./TindakLanjut";

export default function KunjunganView({ currentUser, selectedEntity, hp = false }) {
  const izin = currentUser?.permissions;
  const bacaToko = !currentUser || can(izin, "customer", "view");
  const bolehTulis = !currentUser || can(izin, "customer", "update");
  const bacaSdm = can(izin, "hr", "view");
  const penyelia = Boolean(currentUser) && dataScopeOf(currentUser.role) !== "milik_sendiri" && (bacaToko || bacaSdm);
  const hanyaSdm = penyelia && !bacaToko;       // pemegang izin SDM tanpa data pelanggan: daftar kunjungan saja
  const awalan = hp ? "m-visit" : "visit";
  const entityId = selectedEntity && selectedEntity !== "all" ? selectedEntity : "";

  const [tab, setTab] = useState(hanyaSdm ? "riwayat" : penyelia ? "tim" : "minggu");
  const [week, setWeek] = useState(seninDari(hariIni()));
  const [salesId, setSalesId] = useState("");
  const [tim, setTim] = useState(null);
  const [galatTim, setGalatTim] = useState("");
  const [buka, setBuka] = useState("");
  const [versi, setVersi] = useState(0);
  const [lanjut, setLanjut] = useState(null);
  const muatTim = useCallback(async () => {
    if (!penyelia || hanyaSdm) return;
    setGalatTim("");
    try { setTim(await ambilTim(week, entityId)); } catch (e) { setGalatTim(apiErrorText(e, "Data tim gagal dimuat.")); }
  }, [penyelia, hanyaSdm, week, entityId]);
  useEffect(() => { muatTim(); }, [muatTim]);

  const orang = useMemo(() => (tim?.rows || []).filter((r) => r.sales_id !== currentUser?.id), [tim, currentUser?.id]);
  const nama = orang.find((r) => r.sales_id === salesId)?.sales_name || "";
  const pilih = (semua) => (penyelia && !hanyaSdm ? (
    <FilterSelect value={salesId} onChange={setSalesId} ariaLabel="Sales" testId={`${awalan}-sales`}
      options={[{ key: "", label: semua ? "Semua sales" : "Rencana saya" }, ...orang.map((r) => ({ key: r.sales_id, label: r.sales_name }))]} />
  ) : null);
  const bersama = { awalan, versi, entityId };
  return (
    <>
      <div className="space-y-3" data-testid={hp ? "m-visits" : penyelia ? "visits-view" : "my-visits-view"}>
        {!hanyaSdm && (
          <PageTabs testId={`${awalan}-tab`} value={tab} onChange={(t) => { setTab(t); if (t === "tim") muatTim(); }} tabs={[
            { key: "tim", label: "Tim", hidden: !penyelia },
            { key: "minggu", label: "Rencana mingguan" },
            { key: "lanjut", label: "Tindak lanjut", count: lanjut ? (lanjut.terlambat || 0) + (lanjut.hari_ini || 0) : undefined },
            { key: "riwayat", label: "Riwayat" },
          ]} />
        )}
        {tab === "tim" && <PapanTim d={tim} galat={galatTim} onRetry={muatTim} week={week} onWeek={setWeek} awalan={awalan}
          onPilih={(r) => { setSalesId(r.sales_id === currentUser?.id ? "" : r.sales_id); setTab("minggu"); }} />}
        {tab === "minggu" && (
          <>
            {pilih(false)}
            {/* <div> polos: dialog di dalamnya tidak boleh ikut jarak antar bagian (space-y) milik pembungkus luar. */}
            <div><RencanaMinggu key={salesId} {...bersama} hp={hp} week={week} onWeek={setWeek} bolehTulis={bolehTulis} sales={salesId ? { id: salesId, name: nama } : null}
              penyelia={penyelia} onBuka={setBuka} /></div>
          </>
        )}
        {tab === "lanjut" && <div><TindakLanjut {...bersama} salesId={salesId} pilihSales={pilih(true)} tampilSales={penyelia} bolehTulis={bolehTulis} onHitung={setLanjut} /></div>}
        {tab === "riwayat" && <RiwayatKunjungan awalan={awalan} entityId={entityId} sumber={hanyaSdm ? "/hr/visits" : "/sales-visits"} salesId={salesId} pilihSales={pilih(true)} tampilSales={penyelia} onBuka={setBuka} />}
      </div>
      {buka && <KunjunganRincian id={buka} userId={currentUser?.id} onClose={() => setBuka("")} onBerubah={() => setVersi((n) => n + 1)} />}
    </>
  );
}
