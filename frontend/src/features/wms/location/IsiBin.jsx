/**
 * Roll di satu rak, atau roll yang belum punya rak (`bin` kosong). Yang belum punya rak dimulai dari dokumen kedatangannya: menekan satu kedatangan memilih
 * semua rollnya, lalu ditaruh sekali jalan ke satu atau beberapa rak; satu pintu dengan HP (`PutawayPopup`). Semua PT di gudang itu tampil dengan PT pemiliknya.
 */
import { useEffect, useMemo, useRef, useState } from "react";
import { ArrowRightLeft, MapPin, Truck } from "lucide-react";
import Button from "../../../components/Button";
import ErrorNotice from "../../../components/ErrorNotice";
import ListToolbar from "../../../components/ListToolbar";
import PaginationBar from "../../../components/PaginationBar";
import ResponsiveTable from "../../../components/ResponsiveTable";
import RollCheckChips from "../../../components/RollCheckChips";
import SearchInput from "../../../components/SearchInput";
import StatusBadge from "../../../components/StatusBadge";
import { useEntityScope } from "../../../context/EntityScopeContext";
import usePagedList from "../../../hooks/usePagedList";
import { entityShortById } from "../../../utils/entityLabel";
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
const TAMPIL_DATANG = 5;
const SEKALI = 200;   // roll paling banyak untuk sekali taruh; ditaruh satu per satu lewat pintu yang sama
const TAHAN = new Set(["quarantine", "hold", "blocked", "damaged"]);
const ditahan = (r) => Boolean(r.inspection?.hold?.held) || TAHAN.has(r.status);

export default function IsiBin({ whId, bin, awalCari = "", judul, segar = 0, binOptions, bolehTaruh, canOverride, bolehRiwayat, kosong, aksi, onChanged }) {
  const { entities } = useEntityScope() || {};
  const pemilik = (r) => ((entities || []).length > 1 && r.owner_entity_id ? entityShortById(entities, r.owner_entity_id, r.owner_entity_name || "") : "");
  const [cari, setCari] = useState(awalCari);
  const [pilih, setPilih] = useState({});
  const [pindah, setPindah] = useState(null);
  const [rinci, setRinci] = useState("");
  const [asal, setAsal] = useState("");           // dokumen kedatangan yang dipilih
  const [datang, setDatang] = useState([]);
  const [semuaDatang, setSemuaDatang] = useState(false);
  const [mengumpul, setMengumpul] = useState(false);
  const [galat, setGalat] = useState("");
  const params = useMemo(() => ({ warehouse_id: whId, bin_id: bin?.id || "", scope: "physical", ...(asal && !bin ? { asal } : {}) }), [whId, bin?.id, asal]);
  const daftar = usePagedList("/inventory/rolls", { pageSize: 25, params, search: cari });
  const { refresh } = daftar;
  useEffect(() => { setCari(awalCari); }, [awalCari, bin?.id]);
  const ambil = useRef("");                       // kedatangan yang baru ditekan: semua rollnya langsung dipilih
  useEffect(() => { setPilih({}); setGalat(""); if (ambil.current && ambil.current === asal) { ambil.current = ""; pilihSemua(); } }, [bin?.id, cari, asal]);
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
        <input type="checkbox" className="max-sm:h-6 max-sm:w-6" aria-label={`Pilih ${r.roll_no}`} data-testid={`lp-isi-pilih-${r.id}`} checked={Boolean(pilih[r.id])} disabled={Boolean(h)} title={h || undefined}
          onClick={(e) => e.stopPropagation()} onChange={(e) => centang(r, e.target.checked)} />); } }] : []),
    { key: "roll_no", header: "Roll", mobile: "title", tetap: true, render: (r) => <b>{r.roll_no}</b> },
    { key: "product_name", header: "Barang", mobile: "subtitle", wrap: true, lebar: 260, tetap: true, className: "rt-nama", render: (r) => (   // PT pemiliknya di sini, supaya tidak perlu kolom sendiri di kartu yang sempit
      <>{r.product_name || r.sku}{(r.lot || pemilik(r)) && <span className="block text-fs-12 text-kn-text-2">{[r.lot && `Lot ${r.lot}`, pemilik(r)].filter(Boolean).join(", ")}</span>}</>) },
    { key: "qty", header: "Jumlah", align: "right", mobile: "amount", render: (r) => <b>{q(r.length_remaining)} {r.unit || ""}</b> },
    { key: "kondisi", header: "Keadaan", mobile: "field", priority: 50, render: (r) => <StatusBadge status={r.status} domain="roll" title={halangan(r) || undefined} /> },
    { key: "grade", header: "Grade", priority: 4 },
    ...(bin ? [] : [
      { key: "cek", header: "Pemeriksaan", priority: 3, render: (r) => <RollCheckChips roll={r} sebaris testId={`putaway-check-${r.id}`} /> },
      ...(daftar.items.some((r) => halangan(r) || ditahan(r)) ? [{ key: "ket", header: "Keterangan", priority: 2, wrap: true, mobileWrap: true, lebar: 190, render: (r) => (halangan(r) || ditahan(r)
        ? <span className="text-kn-warning-text">{halangan(r) || "Ditahan pemeriksa mutu, hanya ke rak pemeriksaan"}</span> : null) }] : [])]),
  ];
  return (
    <div data-testid="lp-isi-bin" className="min-w-0">
      {!bin && datang.length > 0 && (
        <section aria-label="Kedatangan" data-testid="lp-isi-kedatangan">
          {(asal ? datang.filter((d) => d.kunci === asal) : semuaDatang ? datang : datang.slice(0, TAMPIL_DATANG)).map((d) => (
            <button key={d.kunci} type="button" className={`kn-baris-peta ${asal === d.kunci ? "row-focus" : ""}`} aria-pressed={asal === d.kunci} data-testid={`lp-datang-${d.kunci}`}
              onClick={() => { if (asal === d.kunci) { setAsal(""); return; } ambil.current = bolehTaruh ? d.kunci : ""; setCari(""); setAsal(d.kunci); }}>
              <Truck size={15} className="shrink-0 text-kn-text-2" aria-hidden="true" />
              <span className="min-w-0 flex-1"><b className="block truncate">{d.nomor || d.jenis}</b><span className="block text-fs-12 text-kn-text-2">{[d.po && d.po !== d.nomor && d.po, d.nomor && d.jenis, d.tanggal && formatDateShort(d.tanggal)].filter(Boolean).join(", ")}</span></span>
              <span className="shrink-0 font-semibold tabular-nums">{formatQty(d.roll)} roll</span>
            </button>
          ))}
          {asal ? <button type="button" className="link-button mx-3.5 my-2" data-testid="lp-datang-semua" onClick={() => setAsal("")}>Lihat semua kedatangan</button>
            : datang.length > TAMPIL_DATANG && <button type="button" className="link-button mx-3.5 my-2" data-testid="lp-datang-lagi" onClick={() => setSemuaDatang((v) => !v)}>{semuaDatang ? "Ringkas" : `${formatQty(datang.length - TAMPIL_DATANG)} kedatangan lagi`}</button>}
        </section>
      )}
      <ListToolbar testId="lp-isi-bilah" judul={judul} count={daftar.loading && !daftar.items.length ? "" : `${formatQty(daftar.total)} roll`}
        actions={terpilih.length > 0
          ? (
            <>
              <Button jenis="teks" testId="lp-isi-lepas" onClick={() => setPilih({})}>Batal pilih</Button>
              <Button jenis="utama" icon={bin ? ArrowRightLeft : MapPin} testId="lp-isi-pindah" onClick={() => setPindah(terpilih)}>{bin ? `Pindah ${terpilih.length} roll` : `Taruh ${terpilih.length} roll di rak`}</Button>
            </>
          ) : bisaSemua ? <Button testId="lp-isi-pilih-semua" sibuk={mengumpul} onClick={pilihSemua}>{daftar.total > SEKALI ? `Pilih ${SEKALI} roll pertama` : `Pilih semua ${formatQty(daftar.total)} roll`}</Button> : aksi}>
        <SearchInput value={cari} onChange={setCari} placeholder="Cari roll, barang, atau lot" testId="lp-isi-cari" />
      </ListToolbar>
      {galat && <ErrorNotice message={galat} onDismiss={() => setGalat("")} testId="lp-isi-galat" />}
      <ResponsiveTable testId="lp-isi-tabel" rows={daftar.items} columns={kolom} rowTestId={(r) => `lp-isi-${r.id}`} what="roll" aksiKosong={false} kolomPemilik={false}
        loading={daftar.loading && !daftar.items.length} error={daftar.error || null} onRetry={refresh} filtered={Boolean(cari || asal)} onReset={() => { setCari(""); setAsal(""); }}
        empty={kosong || (bin ? `Rak ${bin.kode} masih kosong.` : "Semua roll di gudang ini sudah punya rak.")}
        onRowClick={bolehRiwayat ? (r) => setRinci(r.id) : undefined}
        footer={(
          <PaginationBar testId="lp-isi-pager" label="roll" page={daftar.page} pageSize={daftar.pageSize} total={daftar.total} hasMore={daftar.hasMore} loading={daftar.loading}
            onPrev={daftar.prev} onNext={daftar.next} onPageSize={daftar.setPageSize} pageSizeOptions={[25, 50, 100]}
            exportSpec={{ dataset: "inventory_rolls", label: bin ? `isi-rak-${bin.kode}` : "belum-punya-rak", search: cari, screenFilter: `roll_di_gudang${asal && !bin ? `:${asal}` : ""}`,   // isi berkas = isi layar
              filters: [["warehouse_id", "eq", whId], bin ? ["bin_id", "eq", bin.id] : ["bin_id", "empty"]] }} />)} />
      {pindah && (
        <PutawayPopup rolls={pindah} binOptions={binOptions} canOverride={canOverride} onClose={() => setPindah(null)}
          onDone={() => { setPindah(null); setPilih({}); refresh({ quiet: true }); onChanged?.(); }} />
      )}
      {rinci && <RollJourneyPopup rollId={rinci} onClose={() => setRinci("")} />}
    </div>
  );
}
