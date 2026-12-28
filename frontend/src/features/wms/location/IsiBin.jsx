/**
 * Roll di satu kotak, atau roll yang belum punya rak (`bin` kosong). Beberapa roll dicentang, atau satu kedatangan dipilih sekaligus, lalu ditaruh sekali
 * jalan; satu pintu dengan HP (`PutawayPopup`). Semua PT di gudang itu tampil dengan PT pemiliknya.
 */
import { useEffect, useMemo, useState } from "react";
import { ArrowRightLeft, MapPin } from "lucide-react";
import Button from "../../../components/Button";
import ErrorNotice from "../../../components/ErrorNotice";
import FilterSelect from "../../../components/FilterSelect";
import ListToolbar from "../../../components/ListToolbar";
import PaginationBar from "../../../components/PaginationBar";
import ResponsiveTable from "../../../components/ResponsiveTable";
import RollCheckChips from "../../../components/RollCheckChips";
import SearchInput from "../../../components/SearchInput";
import StatusBadge from "../../../components/StatusBadge";
import usePagedList from "../../../hooks/usePagedList";
import axios, { API } from "../../../services/apiClient";
import { formatDateShort, formatQty } from "../../../utils/formatters";
import RollJourneyPopup from "../RollJourneyPopup";
import { q } from "./locUtils";
import PutawayPopup from "./PutawayPopup";

/** Roll yang belum bisa ditaruh sekarang, dengan sebabnya (sama dengan antrean di server, yang memeriksa lagi saat disimpan). */
function halangan(r) {
  if (r.active_movement?.id) return `Sedang dalam perpindahan ${r.active_movement.number || ""}`.trim();
  if (!r.bin_id && Number(r.length_reserved) > 0) return "Ada potongan yang belum dikonfirmasi";
  return "";
}
const SEKALI = 200;   // roll paling banyak untuk sekali taruh; ditaruh satu per satu lewat pintu yang sama
const TAHAN = new Set(["quarantine", "hold", "blocked", "damaged"]);
const ditahan = (r) => Boolean(r.inspection?.hold?.held) || TAHAN.has(r.status);

export default function IsiBin({ whId, bin, awalCari = "", judul, segar = 0, binOptions, bolehTaruh, canOverride, bolehRiwayat, kosong, aksi, onChanged }) {
  const [cari, setCari] = useState(awalCari);
  const [pilih, setPilih] = useState({});
  const [pindah, setPindah] = useState(null);
  const [rinci, setRinci] = useState("");
  const [asal, setAsal] = useState("");           // dokumen kedatangan yang dipilih
  const [datang, setDatang] = useState([]);
  const [mengumpul, setMengumpul] = useState(false);
  const [galat, setGalat] = useState("");
  const params = useMemo(() => ({ warehouse_id: whId, bin_id: bin?.id || "", scope: "physical", ...(asal && !bin ? { asal } : {}) }), [whId, bin?.id, asal]);
  const daftar = usePagedList("/inventory/rolls", { pageSize: 25, params, search: cari });
  const { refresh } = daftar;
  useEffect(() => { setCari(awalCari); }, [awalCari, bin?.id]);
  useEffect(() => { setPilih({}); setGalat(""); }, [bin?.id, cari, asal]);
  useEffect(() => { setAsal(""); }, [whId, bin?.id]);
  useEffect(() => {
    if (bin) { setDatang([]); return undefined; }
    let hidup = true;
    axios.get(`${API}/inventory/putaway/arrivals`, { params: { warehouse_id: whId } }).then((r) => { if (hidup) setDatang(r.data.items || []); }).catch(() => { if (hidup) setDatang([]); });
    return () => { hidup = false; };
  }, [whId, bin?.id, segar]);
  useEffect(() => { if (segar) refresh({ quiet: true }); }, [segar]);

  const terpilih = Object.values(pilih);
  const bisa = daftar.items.filter((r) => !halangan(r));
  const semua = bisa.length > 0 && bisa.every((r) => pilih[r.id]);
  const centang = (r, ya) => setPilih((s) => { const n = { ...s }; if (ya) n[r.id] = r; else delete n[r.id]; return n; });
  const kata = bin ? "Pindah" : "Taruh di rak";
  // Satu kedatangan atau hasil cari yang lebih dari satu halaman: dikumpulkan dari server, yang belum bisa ditaruh dilewati.
  const pilihSemua = async () => {
    setMengumpul(true); setGalat("");
    try {
      const { data } = await axios.get(`${API}/inventory/rolls`, { params: { ...params, q: cari.trim() || undefined, page: 1, page_size: SEKALI } });
      setPilih(Object.fromEntries((data.items || []).filter((r) => !halangan(r)).map((r) => [r.id, r])));
    } catch { setGalat("Rollnya belum bisa dikumpulkan. Coba lagi."); } finally { setMengumpul(false); }
  };
  const bisaSemua = bolehTaruh && !terpilih.length && daftar.total > 1 && (Boolean(asal) || (daftar.total <= SEKALI && (Boolean(cari) || daftar.total > daftar.items.length)));

  const kolom = [
    ...(bolehTaruh ? [{ key: "pilih", mobile: "badge", tetap: true, mobileLabel: "Pilih",
      header: <input type="checkbox" aria-label="Pilih semua roll di halaman ini" data-testid="lp-isi-semua" checked={semua} disabled={!bisa.length}
        onChange={(e) => setPilih(e.target.checked ? Object.fromEntries(bisa.map((r) => [r.id, r])) : {})} />,
      render: (r) => { const h = halangan(r); return (
        <input type="checkbox" aria-label={`Pilih ${r.roll_no}`} data-testid={`lp-isi-pilih-${r.id}`} checked={Boolean(pilih[r.id])} disabled={Boolean(h)} title={h || undefined}
          onClick={(e) => e.stopPropagation()} onChange={(e) => centang(r, e.target.checked)} />); } }] : []),
    { key: "roll_no", header: "Roll", mobile: "title", tetap: true, render: (r) => <b>{r.roll_no}</b> },
    { key: "product_name", header: "Barang", mobile: "subtitle", wrap: true, lebar: 260, tetap: true, render: (r) => (
      <>{r.product_name || r.sku}{r.lot && <span className="block text-fs-12 text-kn-text-2">Lot {r.lot}</span>}</>) },
    { key: "qty", header: "Jumlah", align: "right", mobile: "amount", render: (r) => <b>{q(r.length_remaining)} {r.unit || ""}</b> },
    { key: "status", header: "Keadaan", mobile: bolehTaruh ? "field" : "badge", render: (r) => <StatusBadge status={r.status} domain="roll" title={halangan(r) || undefined} /> },
    ...(bin ? [] : [
      { key: "cek", header: "Pemeriksaan", priority: 3, render: (r) => <RollCheckChips roll={r} sebaris testId={`putaway-check-${r.id}`} /> },
      { key: "ket", header: "Keterangan", priority: 2, wrap: true, mobileWrap: true, lebar: 190, render: (r) => (halangan(r) || ditahan(r)
        ? <span className="text-kn-warning-text">{halangan(r) || "Ditahan pemeriksa mutu, hanya ke rak pemeriksaan"}</span> : null) }]),
  ];
  return (
    <div data-testid="lp-isi-bin" className="min-w-0">
      <ListToolbar testId="lp-isi-bilah" judul={judul} count={daftar.loading && !daftar.items.length ? "" : `${formatQty(daftar.total)} roll`}
        actions={terpilih.length > 0
          ? (
            <>
              <Button jenis="teks" testId="lp-isi-lepas" onClick={() => setPilih({})}>Batal pilih</Button>
              <Button jenis="utama" icon={bin ? ArrowRightLeft : MapPin} testId="lp-isi-pindah" onClick={() => setPindah(terpilih)}>{bin ? `Pindah ${terpilih.length} roll` : `Taruh ${terpilih.length} roll di rak`}</Button>
            </>
          ) : bisaSemua ? <Button testId="lp-isi-pilih-semua" sibuk={mengumpul} onClick={pilihSemua}>{daftar.total > SEKALI ? `Pilih ${SEKALI} roll pertama` : `Pilih semua ${formatQty(daftar.total)} roll`}</Button> : aksi}>
        <SearchInput value={cari} onChange={setCari} placeholder="Cari roll, barang, atau lot" testId="lp-isi-cari" />
        {!bin && datang.length > 0 && (
          <FilterSelect value={asal} onChange={setAsal} ariaLabel="Kedatangan" testId="lp-isi-kedatangan" className="max-w-[300px]" options={[{ key: "", label: "Semua kedatangan" },
            ...datang.map((d) => ({ key: d.kunci, label: [d.nomor || d.jenis, d.tanggal && formatDateShort(d.tanggal)].filter(Boolean).join(", "), count: `${formatQty(d.roll)} roll` }))]} />)}
      </ListToolbar>
      {galat && <ErrorNotice message={galat} onDismiss={() => setGalat("")} testId="lp-isi-galat" />}
      <ResponsiveTable testId="lp-isi-tabel" rows={daftar.items} columns={kolom} rowTestId={(r) => `lp-isi-${r.id}`} what="roll" aksiKosong={false}
        loading={daftar.loading && !daftar.items.length} error={daftar.error || null} onRetry={refresh} filtered={Boolean(cari || asal)} onReset={() => { setCari(""); setAsal(""); }}
        empty={kosong || (bin ? `Kotak ${bin.kode} masih kosong.` : "Semua roll di gudang ini sudah punya rak.")}
        onRowClick={bolehRiwayat ? (r) => setRinci(r.id) : undefined}
        actions={bolehTaruh ? (r) => { const h = halangan(r); return (
          <Button kecil testId={`lp-isi-aksi-${r.id}`} disabled={Boolean(h)} title={h || undefined} onClick={() => setPindah([r])}>{kata}</Button>); } : undefined}
        footer={(
          <PaginationBar testId="lp-isi-pager" label="roll" page={daftar.page} pageSize={daftar.pageSize} total={daftar.total} hasMore={daftar.hasMore} loading={daftar.loading}
            onPrev={daftar.prev} onNext={daftar.next} onPageSize={daftar.setPageSize} pageSizeOptions={[25, 50, 100]}
            exportSpec={{ dataset: "inventory_rolls", label: bin ? `isi-kotak-${bin.kode}` : "belum-punya-rak",
              filters: [["warehouse_id", "eq", whId], bin ? ["bin_id", "eq", bin.id] : ["bin_id", "empty"], ["length_remaining", "gt", 0]] }} />)} />
      {pindah && (
        <PutawayPopup rolls={pindah} binOptions={binOptions} canOverride={canOverride} onClose={() => setPindah(null)}
          onDone={() => { setPindah(null); setPilih({}); refresh({ quiet: true }); onChanged?.(); }} />
      )}
      {rinci && <RollJourneyPopup rollId={rinci} onClose={() => setRinci("")} />}
    </div>
  );
}
