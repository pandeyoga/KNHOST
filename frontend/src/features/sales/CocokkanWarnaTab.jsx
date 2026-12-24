/**
 * CocokkanWarnaTab (G5-B, S16) — Pustaka Warna › Cocokkan Warna: nama warna di barang yang belum punya warna, dengan saran dari
 * pustaka. Menerima saran atau memilih warna lain mencatat namanya di warna pustaka itu; semua barang bernama sama langsung
 * punya titik warna. Nama yang hanya nomor ("14") dicocokkan per artikel, karena nomor yang sama di artikel lain adalah
 * warna lain. Data barang sendiri tidak diubah, jadi pilihan ini bisa dilepas kapan saja.
 */
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import Button from "../../components/Button";
import ListToolbar from "../../components/ListToolbar";
import ErrorNotice from "../../components/ErrorNotice";
import FilterSelect from "../../components/FilterSelect";
import PantoneFinder from "../../components/PantoneFinder";
import ResponsiveTable from "../../components/ResponsiveTable";
import SearchInput from "../../components/SearchInput";
import TitikWarna from "../../components/TitikWarna";
import axios, { API } from "../../services/apiClient";
import usePagedRows from "../../hooks/usePagedRows";
import { apiErrorText } from "../../utils/apiError";
import { notifySuccess } from "../../utils/feedback";

const TAMPIL = [{ key: "belum", label: "Belum cocok" }, { key: "cocok", label: "Sudah cocok" }];
const SUMBER = { barang: "Diisi di barangnya", pustaka: "Kode warna barang", dicocokkan: "Dicocokkan", nama: "Nama sama dengan pustaka" };

export default function CocokkanWarnaTab({ bolehUbah = false, onRingkas }) {
  const [tampil, setTampil] = useState("belum");
  const [data, setData] = useState({ items: [], ringkas: null });
  const [memuat, setMemuat] = useState(true);
  const [galat, setGalat] = useState("");
  const [cari, setCari] = useState("");
  const [sibuk, setSibuk] = useState("");
  const [gagal, setGagal] = useState("");

  const lapor = useRef(onRingkas);
  lapor.current = onRingkas;

  const muat = useCallback(() => {
    setMemuat(true); setGalat("");
    return axios.get(`${API}/color-library/pencocokan`, { params: { tampil } }).then((r) => { setData(r.data); lapor.current?.(r.data.ringkas); })
      .catch((e) => setGalat(apiErrorText(e, "Daftar warna tidak bisa dimuat."))).finally(() => setMemuat(false));
  }, [tampil]);
  useEffect(() => { muat(); }, [muat]);

  const rows = useMemo(() => {
    const s = cari.trim().toLowerCase();
    return s ? data.items.filter((x) => `${x.nama} ${x.artikel_nama || ""} ${x.contoh.join(" ")}`.toLowerCase().includes(s)) : data.items;
  }, [data.items, cari]);
  const { pageRows, pager } = usePagedRows(rows, { pageSize: 25, testId: "cocok-halaman" });

  const simpan = async (x, warna) => {
    setSibuk(x.kunci); setGagal("");
    const sebutan = [x.artikel_nama, x.nama].filter(Boolean).join(" ");
    try {
      await axios.post(`${API}/color-library/pencocokan`, { nama: x.nama, artikel: x.artikel || "", color_id: warna?.id || "" });
      notifySuccess(warna ? `${sebutan} memakai warna ${warna.nama || warna.name}.` : `Pilihan warna untuk ${sebutan} dilepas.`);
      await muat();
    } catch (e) { setGagal(apiErrorText(e, "Tidak tersimpan. Coba lagi.")); }
    setSibuk("");
  };
  const lain = (x) => <PantoneFinder compact label="Pilih warna" allowCreate={false} disabled={sibuk === x.kunci} onSelect={(c) => simpan(x, c)} triggerTestId={`cocok-pilih-${x.kunci}`} />;

  const kolom = [
    { key: "nama", header: "Warna di barang", mobile: "title", render: (x) => <span className="inline-flex items-center gap-2"><TitikWarna hex={x.hex} nama={x.nama} ukuran={18} />
      <span>{x.nama}{x.artikel_nama && <span className="font-normal text-kn-text-2">, {x.artikel_nama}</span>}</span></span> },
    { key: "jumlah_barang", header: "Dipakai", mobile: "amount", render: (x) => <span title={x.contoh.join(", ")}>{x.jumlah_barang} barang</span> },
    tampil === "belum"
      ? { key: "saran", header: "Saran dari pustaka", mobile: "field", wrap: true, lebar: 420, render: (x) => (!x.saran[0] ? "Tanpa saran" : (
        <span className="flex flex-wrap gap-1.5">
          {x.saran.map((s) => (bolehUbah
            ? <Button key={s.id} kecil disabled={sibuk === x.kunci} onClick={() => simpan(x, s)} testId={`cocok-saran-${x.kunci}-${s.id}`}><TitikWarna hex={s.hex} nama={s.nama} />Pakai {s.nama}</Button>
            : <span key={s.id} className="inline-flex items-center gap-1"><TitikWarna hex={s.hex} nama={s.nama} />{s.nama}</span>))}
        </span>)) }
      : { key: "warna", header: "Warna pustaka", mobile: "subtitle", render: (x) => [x.warna?.nama || x.warna?.name, SUMBER[x.sumber]].filter(Boolean).join(", ") },
  ];

  return (
    <div className="space-y-3 p-3" data-testid="cocokkan-warna">
      <ListToolbar testId="cocok-bilah" count={data.ringkas ? `${data.ringkas.belum} belum cocok, ${data.ringkas.cocok} sudah` : ""}>
        <SearchInput value={cari} onChange={setCari} placeholder="Cari nama warna atau barang" testId="cocok-cari" />
        <FilterSelect value={tampil} onChange={setTampil} ariaLabel="Tampilkan" options={TAMPIL} testId="cocok-tampil" />
      </ListToolbar>
      <ErrorNotice message={gagal} onDismiss={() => setGagal("")} testId="cocok-gagal" />
      <ResponsiveTable testId="cocok" columns={kolom} rows={pageRows} footer={pager} rowKey="kunci" what="warna" loading={memuat} error={galat} onRetry={muat}
        filtered={Boolean(cari)} onReset={() => setCari("")}
        empty={cari ? "Tidak ada nama warna yang sesuai pencarian." : tampil === "belum" ? "Semua warna barang sudah punya padanan di Pustaka Warna." : "Belum ada warna yang cocok."}
        actions={bolehUbah ? (x) => (tampil === "belum" ? lain(x) : x.sumber === "dicocokkan"
          ? <Button jenis="teks" kecil disabled={sibuk === x.kunci} onClick={() => simpan(x, null)} testId={`cocok-lepas-${x.kunci}`}>Lepas</Button> : null) : undefined} />
    </div>
  );
}
