/**
 * Rak — menaruh roll di rak: pindai roll, pindai rak, selesai. Untuk banyak roll ke satu rak: pindai raknya dulu, lalu rollnya
 * satu per satu. Kode rak dicocokkan di HP, jadi tetap jalan tanpa sinyal (kirimannya menunggu di antrean).
 */
import { useEffect, useMemo, useRef, useState } from "react";
import { ChevronRight, Map as Peta, MapPin, PackageCheck } from "lucide-react";
import axios, { API } from "../../../services/apiClient";
import { askConfirm, askReason } from "../../../services/confirmService";
import Button from "../../../components/Button";
import EntityBadge from "../../../components/EntityBadge";
import { apiErrorText } from "../../../utils/apiError";
import { formatQty } from "../../../utils/formatters";
import { LIVE_TOPICS_WMS } from "../../wms/liveWmsTopics";
import KotakPindai from "../pindai/KotakPindai";
import usePindai, { samaKode } from "../pindai/usePindai";
import PilihGudang, { useGudangKerja } from "./PilihGudang";
import { Judul, Keadaan, useMuat } from "./bagian";

const HALAMAN = 30;

export default function Rak({ muatan, selesaiMuatan, bukaLengkap, pilihLokasi }) {
  const kerja = useGudangKerja();
  const [roll, setRoll] = useState(null);           // roll yang menunggu raknya dipindai
  const [rakTetap, setRakTetap] = useState(null);   // rak dipindai lebih dulu: semua roll berikutnya masuk ke sini
  const [saran, setSaran] = useState([]);
  const [batas, setBatas] = useState(HALAMAN);
  const [titipan, setTitipan] = useState(null);     // roll yang baru diterima / dikirim dari kartu roll
  const [sudah, setSudah] = useState([]);
  const antre = useMuat(kerja.id ? "/inventory/putaway/queue" : "", { params: { warehouse_id: kerja.id, skip: 0, limit: batas }, topik: LIVE_TOPICS_WMS.putaway });
  const lokasi = useMuat(kerja.id ? `/warehouses/${kerja.id}/locations` : "");
  const rak = useMemo(() => new Map((lokasi.data?.bins || []).map((b) => [String(b.code).toUpperCase(), b])), [lokasi.data]);

  useEffect(() => {
    if (!muatan) return;
    const rolls = muatan.rolls || (muatan.roll ? [muatan.roll] : []);
    if (rolls.length) {
      if (rolls[0].warehouse_id) kerja.pilih(rolls[0].warehouse_id);
      if (rolls.length === 1) pilihRoll(rolls[0]); else setTitipan({ dari: muatan.dari, rolls });
    }
    selesaiMuatan?.();
  }, [muatan]);   // eslint-disable-line react-hooks/exhaustive-deps

  const pilihRoll = (r) => {
    setRoll(r); setSaran([]);
    axios.get(`${API}/inventory/putaway/suggest`, { params: { roll_id: r.id, limit: 4 } }).then((d) => setSaran(d.data.suggestions || [])).catch(() => {});
  };
  // Rak roll menurut layar ini, ikut dikirim: taruhan yang lama tersimpan di HP tidak memindahkan roll yang sudah ditaruh orang lain.
  // Taruhan dari layar ini sendiri lebih baru daripada daftarnya, yang bisa belum dimuat ulang; kartu roll yang baru dibaca lebih baru lagi.
  const taruhan = useRef(new Map());
  const terkirim = useRef(new Set());               // taruhan yang sudah diterima server (bukan yang menunggu sinyal)
  const rakDilihat = (r) => (taruhan.current.has(r.id) ? taruhan.current.get(r.id) : "bin_id" in r ? r.bin_id || "" : antre.baris.some((x) => x.id === r.id) ? "" : undefined);
  const ditolak = useRef(null);                     // penolakan yang bisa dijawab petugas: rak penuh, atau roll tercatat di rak lain
  const pindai = usePindai({
    cocokAntre: (it) => (String(it.url).endsWith("/inventory/putaway") ? it.data?.roll_id : ""),
    nama: (_k, t) => t.roll.roll_no,
    sudah: (_k, t) => (sudah.some((x) => x.id === t.roll.id && x.rak === t.rak.code) ? `${t.roll.roll_no} sudah di rak ${t.rak.code}` : ""),
    kirim: (_k, t) => ({ url: `${API}/inventory/putaway`, data: { roll_id: t.roll.id, bin_id: t.rak.bin_id, seen_bin_id: t.dilihat ?? rakDilihat(t.roll), ...(t.alasan ? { override_reason: t.alasan } : {}) }, label: `Taruh ${t.roll.roll_no} di rak ${t.rak.code}` }),
    berhasil: (_d, _k, t) => { antre.muat({ quiet: true }); return { teks: `${t.roll.roll_no} di rak ${t.rak.code}` }; },
    gagal: (e) => {
      const d = e.response?.data?.detail || {};
      ditolak.current = ["BIN_CAPACITY_FULL", "RAK_BERUBAH"].includes(d.code) ? d : null;
      return { jenis: "gagal", teks: d.code === "BIN_CAPACITY_FULL" ? "Rak ini sudah penuh" : d.code === "RAK_BERUBAH" ? "Roll ini tercatat di tempat lain" : apiErrorText(e, "Belum berhasil. Coba lagi.") };
    },
  });
  const taruh = async (r, b) => {
    const jawab = {};
    const kirim = () => { ditolak.current = null; return pindai.terima(r.id, { roll: r, rak: b, ...jawab }); };
    let hasil = await kirim();
    while (!hasil && ditolak.current) {
      const d = ditolak.current;
      if (d.code === "RAK_BERUBAH") {
        if (!await askConfirm({ title: `Tetap taruh ${r.roll_no} di rak ${b.code}?`, message: d.message, confirmLabel: "Tetap taruh", cancelLabel: "Jangan dipindah" })) break;
        jawab.dilihat = d.bin_id || "";
      } else {
        jawab.alasan = await askReason({ title: `Rak ${b.code} sudah penuh`, message: "Roll tetap bisa ditaruh dengan alasan.", reasonLabel: "Kenapa tetap di rak ini?", confirmLabel: "Tetap taruh" });
        if (!jawab.alasan) break;
      }
      hasil = await kirim();
    }
    if (!hasil) return;
    taruhan.current.set(r.id, b.bin_id);
    if (!hasil.queued) terkirim.current.add(r.id); else terkirim.current.delete(r.id);
    setSudah((x) => [{ id: r.id, roll_no: r.roll_no, rak: b.code, antre: Boolean(hasil.queued) }, ...x.filter((y) => y.id !== r.id)].slice(0, 20));
    setTitipan((x) => (x ? { ...x, rolls: x.rolls.filter((y) => y.id !== r.id) } : x));
    setRoll(null); setSaran([]);
  };
  const cariRoll = async (kode) => {
    const dekat = [...(titipan?.rolls || []), ...antre.baris].find((r) => samaKode(r.roll_no, kode));
    if (dekat) return { ...dekat, warehouse_id: dekat.warehouse_id || kerja.id };
    const { data } = await axios.get(`${API}/wms/hp/kartu-roll`, { params: { code: kode, record: true } });
    if (terkirim.current.has(data.roll.id)) taruhan.current.delete(data.roll.id);
    return { ...data.roll, bin_id: data.roll.bin_id || "", product_name: data.product_name, rak: data.rak };
  };
  const baca = async (kode) => {
    const b = rak.get(kode.trim().toUpperCase());
    if (b) {
      if (roll) { await taruh(roll, b); return; }
      setRakTetap(b); pindai.kabar("cocok", `Rak ${b.code} dipakai`, "Sekarang pindai roll satu per satu."); return;
    }
    let r;
    try { r = await cariRoll(kode); } catch (e) {
      pindai.kabar("gagal", e.response?.status === 404 ? `${kode} bukan roll atau rak di gudang ini` : apiErrorText(e, "Belum terbaca."), roll ? "Pindai kode rak untuk roll ini." : ""); return;
    }
    if (r.warehouse_id && !kerja.boleh(r.warehouse_id)) { pindai.kabar("gagal", `${r.roll_no} ada di ${kerja.nama(r.warehouse_id)}`, "Itu di luar gudang tugas Anda."); return; }
    if (r.warehouse_id && r.warehouse_id !== kerja.id) { kerja.pilih(r.warehouse_id); setRakTetap(null); pilihRoll(r); pindai.kabar("cocok", r.roll_no, `Ada di ${kerja.nama(r.warehouse_id)}. Pindai raknya.`); return; }
    if (rakTetap) { await taruh(r, rakTetap); return; }
    pilihRoll(r); pindai.kabar("cocok", `${r.roll_no} dipilih`, "Sekarang pindai raknya.");
  };
  const tertanda = new Set(sudah.map((x) => x.id));
  const daftar = (titipan?.rolls.length ? titipan.rolls : antre.baris).filter((r) => !tertanda.has(r.id));
  const total = antre.data?.total || 0;
  // Gudangnya belum terpilih: masih dicari, atau akun ini memang belum punya gudang. Dulu keduanya tertulis "Semua roll sudah punya rak".
  const mencari = !kerja.id && !(kerja.siap && !kerja.gudang.length);

  return (
    <div className="space-y-3" data-testid="hp-rak">
      <KotakPindai testId="hp-rak-pindai" terus onKode={baca} sibuk={pindai.sibuk} hasil={pindai.hasil}
        label={roll ? "Pindai rak" : "Pindai roll atau rak"} placeholder={roll ? "Kode rak" : rakTetap ? "Nomor roll" : "Nomor roll atau rak"} />
      {rakTetap && (
        <div className="m-card flex items-center gap-3 p-3" data-testid="hp-rak-tetap"><MapPin size={22} className="shrink-0 text-kn-action" aria-hidden="true" />
          <span className="min-w-0 flex-1"><b className="block kn-hp-title">Rak {rakTetap.code}</b><span className="kn-hp-support">Semua roll yang dipindai masuk ke rak ini.</span></span>
          <Button className="btn-touch shrink-0" onClick={() => setRakTetap(null)} testId="hp-rak-ganti">Ganti</Button></div>
      )}
      {roll && (
        <div className="m-card space-y-3 p-3" data-testid="hp-rak-roll">
          <div><p className="kn-hp-title">{roll.roll_no}</p><p className="kn-hp-support">{[roll.product_name, roll.lot && `lot ${roll.lot}`, `${formatQty(roll.length_remaining ?? roll.length_initial)} ${roll.unit || ""}`].filter(Boolean).join(" · ")}</p></div>
          <p className="kn-hp-info font-semibold">Pindai kode raknya{saran.length ? ", atau pilih yang disarankan:" : "."}</p>
          {saran.map((s) => (
            <button key={s.bin_id} type="button" className="m-press flex min-h-touch w-full items-center gap-3 rounded-lg border border-kn-divider px-3 py-2 text-left" onClick={() => taruh(roll, { ...s, code: s.bin_code })} data-testid={`hp-rak-saran-${s.bin_code}`}>
              <span className="min-w-0 flex-1"><span className="block break-words kn-hp-info font-semibold">Rak {s.bin_code}</span><span className="block break-words kn-hp-support">{s.reason.replace(/^Bin/, "Rak").replace(/SKU/g, "barang").replace(/&/g, "dan")}</span></span>
              <ChevronRight size={18} className="shrink-0 text-kn-text-2" aria-hidden="true" /></button>))}
          <Button jenis="teks" className="btn-touch w-full" onClick={() => { setRoll(null); setSaran([]); }} testId="hp-rak-batal">Batal</Button>
        </div>
      )}
      {sudah.length > 0 && (
        <div className="m-card px-3" data-testid="hp-rak-sudah"><Judul><span className="block pt-3">Baru ditaruh</span></Judul>
          {sudah.slice(0, 5).map((x) => <p key={x.id} className="m-list-row min-h-touch kn-hp-info"><PackageCheck size={20} className={x.antre ? "text-kn-warning-text" : "text-kn-success-text"} aria-hidden="true" /><span className="flex-1">{x.roll_no}</span><span>Rak {x.rak}{x.antre ? " (belum terkirim)" : ""}</span></p>)}</div>
      )}
      {kerja.gudang.length > 1 && <PilihGudang nilai={kerja.id} onPilih={(v) => { kerja.pilih(v); setRakTetap(null); setRoll(null); setTitipan(null); }} gudang={kerja.gudang} testId="hp-rak-gudang" />}
      {bukaLengkap && <Button icon={Peta} className="btn-touch w-full" onClick={() => { if (kerja.id) pilihLokasi?.(`wh:${kerja.id}`); bukaLengkap("wms-locations"); }} testId="hp-rak-denah">Lihat denah gudang</Button>}
      <Keadaan muat={mencari ? { ...antre, memuat: true } : antre} apa="roll yang belum punya rak" jumlah={titipan?.rolls.length ? 1 : antre.baris.length} kosong={!kerja.id ? "Belum ada gudang tugas untuk akun ini. Minta admin mengaturnya." : lokasi.data?.total_rolls === 0 ? "Gudang ini belum berisi roll." : "Semua roll di gudang ini sudah punya rak."} testId="hp-rak-antre">
        <Judul>{titipan?.rolls.length ? `Baru diterima${titipan.dari ? ` dari ${titipan.dari}` : ""}: ${titipan.rolls.length} roll` : `Belum punya rak: ${formatQty(total)} roll`}</Judul>
        <div className="m-card px-3" data-testid="hp-rak-daftar">
          {daftar.map((r) => (
            <button key={r.id} type="button" className="m-list-row m-press min-h-touch w-full text-left" onClick={() => (rakTetap ? taruh(r, rakTetap) : pilihRoll({ ...r, warehouse_id: r.warehouse_id || kerja.id }))} data-testid={`hp-rak-roll-${r.roll_no}`}>
              <span className="min-w-0 flex-1"><span className="block kn-hp-info font-semibold">{r.roll_no}</span><span className="block kn-hp-support">{r.product_name}{r.lot ? ` · lot ${r.lot}` : ""}</span>
                {r.blocked_reason && <span className="block kn-hp-support text-kn-warning-text">{r.blocked_reason}</span>}
                {r.owner_entity_id && <span className="mt-1 flex"><EntityBadge entityId={r.owner_entity_id} /></span>}</span>
              <span className="shrink-0 tabular-nums kn-hp-info">{formatQty(r.length_remaining ?? r.length_initial)} {r.unit}</span><ChevronRight size={18} className="shrink-0 text-kn-text-2" aria-hidden="true" />
            </button>))}
        </div>
        {!titipan?.rolls.length && total > antre.baris.length && <Button className="btn-touch w-full" onClick={() => setBatas((n) => n + HALAMAN)} testId="hp-rak-lagi">Tampilkan {HALAMAN} lagi</Button>}
        {titipan?.rolls.length > 0 && <Button jenis="teks" className="btn-touch w-full" onClick={() => setTitipan(null)} testId="hp-rak-semua">Lihat semua yang belum punya rak</Button>}
      </Keadaan>
    </div>
  );
}
