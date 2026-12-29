/**
 * "Taruh roll di sini": raknya sudah dipilih di denah, tinggal rollnya. Tanpa kata cari tampil roll yang belum punya rak; mengetik atau memindai nomor
 * mencari semua roll di gudang itu beserta letaknya sekarang. Pindai lalu Enter = langsung tercentang, jadi bisa memindai berturut-turut.
 */
import { useMemo, useRef, useState } from "react";
import { MapPin } from "lucide-react";
import Button from "../../../components/Button";
import DetailPopup from "../../../components/DetailPopup";
import ErrorNotice from "../../../components/ErrorNotice";
import KNPager from "../../../components/KNPager";
import ResponsiveTable from "../../../components/ResponsiveTable";
import SearchInput from "../../../components/SearchInput";
import usePagedList from "../../../hooks/usePagedList";
import axios, { API } from "../../../services/apiClient";
import { askReason } from "../../../services/confirmService";
import { notifySuccess } from "../../../utils/feedback";
import { formatQty } from "../../../utils/formatters";
import { q } from "./locUtils";
import { bagianDi, teksSisa } from "./susunan";
import { dilihatSekarang, rakBerubah, taruhRoll } from "./taruhRoll";
import useHasilTaruh from "./useHasilTaruh";

export default function TaruhKeBin({ whId, bin, canOverride, onClose, onDone }) {
  const [cari, setCari] = useState("");
  const [pilih, setPilih] = useState({});
  const [sibuk, setSibuk] = useState(false);
  const [galat, setGalat] = useState("");
  const [gagal, setGagal] = useState([]);
  const [maju, setMaju] = useState(0);
  const hilang = useHasilTaruh();
  const berubah = useRef(false);
  const teks = cari.trim();
  const params = useMemo(() => ({ warehouse_id: whId, scope: "physical", ...(teks ? {} : { bin_id: "" }) }), [whId, teks === ""]);
  const daftar = usePagedList("/inventory/rolls", { pageSize: 10, params, search: teks });
  const terpilih = Object.values(pilih);
  const centang = (r, ya) => setPilih((s) => { const n = { ...s }; if (ya) n[r.id] = r; else delete n[r.id]; return n; });

  const pindai = async () => {   // Enter dari alat pindai: nomor atau tag yang persis sama langsung tercentang
    if (!teks) return;
    setGalat("");
    try {
      const { data } = await axios.get(`${API}/inventory/rolls`, { params: { warehouse_id: whId, scope: "physical", page: 1, page_size: 10, q: /^[0-9a-f]{16,}$/i.test(teks) ? teks : `"${teks}"` } });
      const r = data.items?.find((x) => String(x.roll_no).toLowerCase() === teks.toLowerCase()) || (data.total === 1 ? data.items[0] : null);
      if (!r) { setGalat(`Roll ${teks} tidak ada di gudang ini. Cocokkan dengan nomor di labelnya.`); return; }
      setCari("");
      if (r.bin_id === bin.id) setGalat(`${r.roll_no} memang sudah di rak ${bin.kode}.`); else centang(r, true);
    } catch (e) { setGalat("Nomornya belum bisa dicari. Coba lagi."); }
  };
  const taruh = async (rolls = terpilih, alasan = "", { dilihat, tetapGagal = [] } = {}) => {
    setSibuk(true); setGalat(""); setGagal([]); setMaju(0);
    const hasil = await taruhRoll(rolls, bin.id, { alasan, dilihat, kabar: setMaju });
    const h = { berhasil: hasil.berhasil, gagal: [...hasil.gagal, ...tetapGagal] };
    if (hilang(h.berhasil.length, h.gagal, `rak ${bin.kode}`)) return;
    setSibuk(false);
    if (h.berhasil.length) berubah.current = true;
    if (!h.gagal.length) { notifySuccess(`${rolls.length} roll ditaruh`, `Sudah tercatat di rak ${bin.kode}.`); onDone(); return; }
    const belum = h.gagal.map((g) => g.roll);
    setPilih(Object.fromEntries(belum.map((r) => [r.id, r])));
    if (h.gagal[0].kode === "BIN_CAPACITY_FULL" && canOverride && !alasan) {
      const a = await askReason({ title: `Rak ${bin.kode} sudah penuh`, message: `${belum.length} roll belum ditaruh. Tetap bisa ditaruh dengan alasan.`, reasonLabel: "Kenapa tetap di rak ini?", confirmLabel: "Tetap taruh" });
      if (a) { await taruh(belum, a); return; }
    }
    setGalat(h.berhasil.length ? `${h.berhasil.length} roll sudah ditaruh, ${belum.length} belum. ${h.gagal[0].pesan}` : h.gagal[0].pesan);
    setGagal(h.gagal[0].kode === "BIN_CAPACITY_FULL" ? [] : h.gagal);
  };
  const pindah = rakBerubah(gagal);
  const tutup = () => (berubah.current ? onDone() : onClose());
  return (
    <DetailPopup open onClose={tutup} testId="lp-taruh" maxWidth="max-w-2xl" busy={sibuk} dirty={terpilih.length > 0} title={`Taruh roll di rak ${bin.kode}`}
      subtitle={bagianDi([...bin.path, `${formatQty(bin.roll)} roll`, teksSisa(bin)])}
      footer={({ tutup: batal }) => (
        <>
          {sibuk && terpilih.length > 1 && <span className="mr-auto text-fs-13 text-kn-text-2" role="status" data-testid="lp-taruh-maju">{formatQty(maju)} dari {formatQty(terpilih.length)} roll ditaruh</span>}
          <Button onClick={berubah.current ? tutup : batal} disabled={sibuk}>{berubah.current ? "Tutup" : "Batal"}</Button>
          <Button jenis="utama" icon={MapPin} testId="lp-taruh-simpan" disabled={!terpilih.length} sibuk={sibuk} onClick={() => taruh()}>{terpilih.length ? `Taruh ${terpilih.length} roll` : "Taruh roll"}</Button>
        </>
      )}>
      <div className="space-y-2.5 text-fs-13">
        <SearchInput value={cari} onChange={setCari} autoFocus placeholder="Pindai atau ketik nomor roll, atau nama barang" testId="lp-taruh-cari"
          onKeyDown={(e) => { if (e.key === "Enter") { e.preventDefault(); pindai(); } }} />
        {galat && <ErrorNotice message={galat} testId="lp-taruh-galat" onDismiss={() => setGalat("")} />}
        {pindah.length > 0 && !sibuk && <Button testId="lp-taruh-tetap" onClick={() => taruh(pindah.map((g) => g.roll), "", { dilihat: dilihatSekarang(pindah), tetapGagal: gagal.filter((g) => g.kode !== "RAK_BERUBAH") })}>Tetap taruh {formatQty(pindah.length)} roll yang tercatat di tempat lain</Button>}
        {gagal.length > 1 && <ul className="space-y-1 text-kn-danger-text" data-testid="lp-taruh-gagal">{gagal.slice(0, 8).map((g) => <li key={g.roll.id}><b>{g.roll.roll_no}</b>: {g.pesan}</li>)}</ul>}
        {terpilih.length > 0 && <p data-testid="lp-taruh-terpilih"><b>{terpilih.length} roll dipilih:</b> {terpilih.slice(0, 12).map((r) => r.roll_no).join(", ")}{terpilih.length > 12 ? `, dan ${terpilih.length - 12} lagi` : ""}</p>}
        <ResponsiveTable testId="lp-taruh-tabel" rows={daftar.items} rowTestId={(r) => `lp-taruh-${r.id}`} what="roll" aksiKosong={false} loading={daftar.loading && !daftar.items.length}
          error={daftar.error || null} onRetry={daftar.refresh} filtered={Boolean(teks)} onReset={() => setCari("")} empty="Semua roll di gudang ini sudah punya rak. Pindai atau ketik nomornya untuk memindahkan roll."
          onRowClick={(r) => (r.bin_id === bin.id ? undefined : centang(r, !pilih[r.id]))} activeKey={undefined}
          footer={<KNPager testId="lp-taruh-pager" label="roll" page={daftar.page} pageSize={daftar.pageSize} total={daftar.total} onChange={daftar.setPage} loading={daftar.loading} />}
          columns={[
            { key: "pilih", header: "", mobile: "badge", tetap: true, render: (r) => <input type="checkbox" className="max-sm:h-6 max-sm:w-6" aria-label={`Pilih ${r.roll_no}`} data-testid={`lp-taruh-pilih-${r.id}`} checked={Boolean(pilih[r.id])} disabled={r.bin_id === bin.id}
              onClick={(e) => e.stopPropagation()} onChange={(e) => centang(r, e.target.checked)} /> },
            { key: "roll_no", header: "Roll", mobile: "title", tetap: true, render: (r) => <b>{r.roll_no}</b> },
            { key: "product_name", header: "Barang", mobile: "subtitle", lebar: 230, tetap: true, render: (r) => r.product_name || r.sku },
            { key: "qty", header: "Jumlah", align: "right", mobile: "field", priority: 0, render: (r) => `${q(r.length_remaining)} ${r.unit || ""}` },
            ...(teks ? [{ key: "letak", header: "Letak sekarang", priority: 0, tetap: true, render: (r) => (r.bin_id === bin.id ? "di sini" : r.bin_code || (r.bin_id ? "alamat tak terdaftar" : "belum punya rak")) }] : []),
          ]} />
      </div>
    </DetailPopup>
  );
}
