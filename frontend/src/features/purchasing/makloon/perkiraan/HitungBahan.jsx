/**
 * Hitung bahan dua arah (T-37): "mau 1.000 yard butuh greige atau benang berapa", dan "punya bahan sekian jadi berapa". Satuannya dari master barang, dan
 * angkanya dari mesin yang sama dengan SPK. Barang tanpa rute memakai urutan order terakhirnya; belum pernah dibuat = bahannya boleh dipilih sendiri.
 */
import { useEffect, useRef, useState } from "react";
import { ArrowDown, Package } from "lucide-react";
import Button from "../../../../components/Button";
import DecimalInput from "../../../../components/DecimalInput";
import ErrorNotice from "../../../../components/ErrorNotice";
import { Kotak } from "../../../../components/Kotak";
import LoadingLine from "../../../../components/LoadingLine";
import PageTabs from "../../../../components/PageTabs";
import ProductSelect from "../../../../components/ProductSelect";
import { apiErrorText } from "../../../../utils/apiError";
import { formatPct, formatQty } from "../../../../utils/formatters";
import { fetchEstimateFromMaterial, fetchKebutuhan } from "../makloonApi";

const BAHAN = "yarn,grey,pfd,pfp";
const ASAL_SUSUT = { kontrak: "menurut kontrak", aturan: "menurut aturan hasil", kebijakan: "standar PT", resep: "menurut resep", mitra: "menurut aturan mitra" };
const asalSusut = (t) => ASAL_SUSUT[String(t || "").split(" ")[0].toLowerCase()] || "";

function BarisBarang({ x, pertama, terakhir }) {
  return (
    <li className="flex items-start gap-2.5" data-testid={`hitung-barang-${x.product_id}`}>
      <span className="kn-modal-icon shrink-0"><Package size={16} aria-hidden="true" /></span>
      <span className="min-w-0 flex-1"><b className="block break-words text-fs-13 leading-snug text-kn-text">{x.name || x.sku}</b><span className="text-fs-12 text-kn-text-2">{x.tahap}</span></span>
      <span className="shrink-0 text-right">
        <b className={`block tabular-nums ${pertama || terakhir ? "text-fs-16" : "text-fs-14"}`}>{formatQty(x.butuh)} {x.satuan}</b>
        <span className="text-fs-12 tabular-nums text-kn-text-2">stok {formatQty(x.ada)}</span>
      </span>
    </li>
  );
}
function BarisProses({ x }) {
  return (
    <li className="flex items-start gap-2.5 text-fs-12 text-kn-text-2" title={x.sumber_susut || undefined}>
      <span className="flex w-8 shrink-0 justify-center pt-0.5"><ArrowDown size={14} className="rotate-180" aria-hidden="true" /></span>
      <span className="min-w-0 flex-1">{x.tahap}{x.mitra ? ` di ${x.mitra}` : ""}, susut {formatPct(x.susut_pct || 0, 1, { trim: true })} {asalSusut(x.sumber_susut)}</span>
    </li>
  );
}

function HasilButuh({ d, onRinci, rinci }) {
  const b = d.bahan;
  return (
    <div className="space-y-2.5" data-testid="hitung-hasil">
      <ol className="space-y-2">{d.rantai.map((x, i) => (x.jenis === "barang" ? <BarisBarang key={i} x={x} pertama={i === 0} terakhir={i === d.rantai.length - 1} /> : <BarisProses key={i} x={x} />))}</ol>
      <p className={`notice-bar ${b.kurang > 0 ? "warning" : "info"} !m-0 !block`} data-testid="hitung-kesimpulan">
        Siapkan <b>{formatQty(b.butuh)} {b.satuan}</b> {b.name}. {b.kurang > 0 ? <>Stoknya {formatQty(b.ada)} {b.satuan}, masih kurang <b>{formatQty(b.kurang)} {b.satuan}</b>.</> : "Stoknya cukup."}
      </p>
      {d.asal?.jenis === "order" && <p className="text-fs-12 text-kn-text-2">Urutan prosesnya mengikuti {d.asal.nama}, karena rute barang ini belum dibuat.</p>}
      {d.asal?.jenis === "pilihan" && <p className="text-fs-12 text-kn-text-2">Dihitung satu proses dari bahan yang Anda pilih, dengan susut standar.</p>}
      <Button kecil testId="hitung-rinci" aria-expanded={rinci} onClick={onRinci}>{rinci ? "Tutup rinciannya" : "Bahan yang ada, di mitra, dan yang dipesan"}</Button>
    </div>
  );
}

export default function HitungBahan({ awal, dikunci, rinciId, onRinci, className = "" }) {
  const [arah, setArah] = useState("butuh");
  const [barang, setBarang] = useState(null);
  const [jumlah, setJumlah] = useState("1000");
  const [bahan, setBahan] = useState(null);
  const [asal, setAsal] = useState(null);            // bahan pilihan sendiri untuk barang yang belum punya rute
  const [jumlahBahan, setJumlahBahan] = useState("");
  const [d, setD] = useState(null);
  const [galat, setGalat] = useState("");
  const [sibuk, setSibuk] = useState(false);
  const disentuh = useRef(false);
  const giliran = useRef(0);

  // Pertama dibuka: barang dari order yang sedang berjalan, supaya terlihat cara membacanya. Sesudah disentuh tidak diganti lagi.
  useEffect(() => { if (awal?.id && !disentuh.current && !barang) setBarang(awal); }, [awal, barang]);
  const sasaran = arah === "butuh" ? barang : bahan;
  const angka = arah === "butuh" ? jumlah : jumlahBahan;
  useEffect(() => {
    const id = sasaran?.id, n = Number(angka);
    giliran.current += 1;
    const saya = giliran.current;
    setGalat("");
    if (dikunci || !id || (arah === "butuh" ? !(n > 0) : String(angka) !== "" && !(n > 0))) { setD(null); setSibuk(false); return undefined; }
    setSibuk(true);
    const t = setTimeout(async () => {
      try {
        const j = arah === "butuh" ? await fetchKebutuhan(id, n, asal?.id) : await fetchEstimateFromMaterial(id, String(angka) === "" ? null : n);
        if (saya === giliran.current) setD({ arah, ...j });
      } catch (e) { if (saya === giliran.current) { setD(null); setGalat(apiErrorText(e, "Belum bisa dihitung. Coba lagi.")); } }
      finally { if (saya === giliran.current) setSibuk(false); }
    }, 350);
    return () => clearTimeout(t);
  }, [arah, sasaran?.id, angka, asal?.id, dikunci]);

  const pilihBarang = (p) => { disentuh.current = true; setBarang(p); setAsal(null); };
  const satuan = (arah === "butuh" ? d?.produk?.satuan : d?.bahan?.base_unit) || sasaran?.base_unit || sasaran?.unit || "";
  const hasil = d && d.arah === arah ? d : null;
  return (
    <Kotak judul="Hitung bahan" testId="hitung-bahan" className={className} kelasIsi="space-y-3">
      <PageTabs testId="hitung-arah" ariaLabel="Arah hitungan" value={arah} onChange={setArah} tabs={[{ key: "butuh", label: "Butuh bahan berapa" }, { key: "jadi", label: "Jadinya berapa" }]} />
      {dikunci ? <p className="text-fs-13 text-kn-text-2">Pilih satu PT di bilah atas. Stok dan kontraknya dihitung per PT.</p> : (
        <div className="grid grid-cols-1 gap-2.5 text-fs-13 sm:max-[1339px]:grid-cols-[minmax(0,1fr)_200px]">
          <label className="block min-w-0"><span className="field-label">{arah === "butuh" ? "Barang yang mau dibuat" : "Bahan yang dipunyai"}</span>
            {arah === "butuh"
              ? <ProductSelect key="jadi" value={barang?.id || ""} valueName={barang?.name || ""} stage="finished,grey,pfd,pfp" triggerTestId="estimate-product" label="Pilih barang" onSelect={pilihBarang} />
              : <ProductSelect key="bahan" value={bahan?.id || ""} valueName={bahan?.name || ""} stage={BAHAN} triggerTestId="estimate-bahan" label="Pilih benang, greige, atau kain siap celup" onSelect={(p) => { disentuh.current = true; setBahan(p); }} />}
          </label>
          <label className="block"><span className="field-label">{arah === "butuh" ? "Mau berapa" : "Punya berapa"}</span>
            {arah === "butuh"
              ? <DecimalInput key="jadi" className="field w-full" data-testid="estimate-mau" value={jumlah} suffix={satuan} onChange={(v) => { disentuh.current = true; setJumlah(v); }} />
              : <DecimalInput key="bahan" className="field w-full" data-testid="estimate-qty" value={jumlahBahan} suffix={satuan} placeholder="kosong = semua stok" onChange={setJumlahBahan} />}
          </label>
        </div>
      )}
      {galat && <ErrorNotice message={galat} testId="hitung-galat" />}
      {sibuk && !hasil && <LoadingLine text="Menghitung" testId="hitung-memuat" />}
      {hasil && arah === "butuh" && (hasil.ready
        ? <div className={sibuk ? "opacity-60" : undefined}><HasilButuh d={hasil} rinci={rinciId === hasil.produk.product_id} onRinci={() => onRinci(rinciId === hasil.produk.product_id ? "" : hasil.produk.product_id)} /></div>
        : (
          <div className="space-y-2.5 text-fs-13" data-testid="hitung-belum">
            <p className="text-kn-warning-text">{hasil.reason}</p>
            {(hasil.rincian || []).slice(0, 3).map((t) => <p key={t} className="text-kn-text-2">{t}</p>)}
            {hasil.bisa_pilih && (
              <label className="block"><span className="field-label">Atau pilih bahannya, satu proses sebelumnya</span>
                <ProductSelect value={asal?.id || ""} valueName={asal?.name || ""} stage={BAHAN} triggerTestId="estimate-asal" label="Pilih bahan" onSelect={setAsal} onClear={() => setAsal(null)} />
              </label>
            )}
          </div>
        ))}
      {hasil && arah === "jadi" && (hasil.items?.length ? (
        <div data-testid="hitung-jadi">
          <p className="mb-1.5 text-fs-13 text-kn-text-2">Dari <b className="text-kn-text">{formatQty(hasil.qty_bahan)} {hasil.bahan?.base_unit}</b> bisa menjadi salah satu dari ini:</p>
          <ul className="divide-y divide-kn-divider">
            {hasil.items.slice(0, 12).map((x) => (
              <li key={x.product_id} className="flex items-start gap-3 py-2 text-fs-13" data-testid={`estimate-bahan-row-${x.product_id}`}>
                <span className="min-w-0 flex-1"><b className="block break-words">{x.name || x.sku}</b><span className="text-fs-12 text-kn-text-2">{x.langkah} proses, {x.rute}</span></span>
                <b className="shrink-0 text-fs-14 tabular-nums">{x.estimasi_jadi == null ? <span className="font-normal text-kn-warning-text">{x.sebab || "gramasinya kosong"}</span> : `${formatQty(x.estimasi_jadi)} ${x.satuan}`}</b>
              </li>
            ))}
          </ul>
          {hasil.items.length > 12 && <p className="pt-1.5 text-fs-12 text-kn-text-2">dan {hasil.items.length - 12} barang lagi.</p>}
        </div>
      ) : <p className="text-fs-13 text-kn-text-2" data-testid="hitung-jadi-kosong">{hasil.reason}</p>)}
      {!sasaran && !dikunci && <p className="text-fs-13 text-kn-text-2">{arah === "butuh" ? "Pilih barangnya, lalu isi mau berapa. Kebutuhan tiap bahannya langsung terhitung." : "Pilih bahannya. Jumlah yang dikosongkan memakai semua stok yang ada."}</p>}
    </Kotak>
  );
}
