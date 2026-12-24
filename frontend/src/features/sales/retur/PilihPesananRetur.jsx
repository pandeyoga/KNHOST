/**
 * PilihPesananRetur — satu kotak cari untuk nomor pesanan, nama toko, atau nomor roll (G6-C). Pesanan dicari di server dan hanya
 * yang masih punya barang terkirim untuk diretur; tidak ketemu → dicoba sebagai nomor roll. HP: kamera pemindai QR roll.
 * `onPilih(pesanan, roll?)` — `roll` = hasil cari/pindai roll: `{roll_id, cara}`.
 */
import { useEffect, useRef, useState } from "react";
import Button from "../../../components/Button";
import ErrorNotice from "../../../components/ErrorNotice";
import LoadingLine from "../../../components/LoadingLine";
import SearchInput from "../../../components/SearchInput";
import axios, { API } from "../../../services/apiClient";
import { apiErrorText } from "../../../utils/apiError";
import { formatDate } from "../../../utils/formatters";
import QrCameraScan from "../mobile/returns/QrCameraScan";

const cariRoll = (code) => axios.get(`${API}/sales-returns-form/roll`, { params: { code } }).then((r) => r.data);

export default function PilihPesananRetur({ hp = false, onPilih }) {
  const [cari, setCari] = useState("");
  const [d, setD] = useState({ rows: [], total: 0, page: 1, lagi: false, memuat: true, galat: "", roll: null, kosong: "" });
  const urut = useRef(0);

  const muat = async (q, page = 1) => {
    const ke = ++urut.current;
    setD((s) => ({ ...s, memuat: true, galat: "", roll: null, kosong: "" }));
    try {
      const { data } = await axios.get(`${API}/sales-returns/eligible-orders`, { params: { q, page, page_size: 10 } });
      const rows = data?.items || [];
      let roll = null; let kosong = "";
      if (!rows.length && page === 1) {
        kosong = q ? "Tidak ada pesanan, toko, atau roll yang cocok." : "Belum ada pesanan dengan barang terkirim yang bisa diretur.";
        if (q.length >= 3) await cariRoll(q).then((x) => { roll = x; }).catch((e) => { if (e?.response) kosong = apiErrorText(e, kosong); });
      }
      if (ke !== urut.current) return;   // hasil pencarian lama
      setD((s) => ({ rows: page === 1 ? rows : [...s.rows, ...rows], total: data?.total || 0, page, lagi: !!data?.has_more, memuat: false, galat: "", roll, kosong }));
    } catch (e) {
      if (ke === urut.current) setD((s) => ({ ...s, memuat: false, galat: apiErrorText(e, "Daftar pesanan gagal dimuat.") }));
    }
  };
  useEffect(() => {
    const t = setTimeout(() => muat(cari.trim()), 300);
    return () => { clearTimeout(t); urut.current += 1; };
  }, [cari]); // eslint-disable-line react-hooks/exhaustive-deps

  const pindai = async (kode) => {
    try { const x = await cariRoll(kode); onPilih({ id: x.order_id, number: x.order_number }, { roll_id: x.roll_id, cara: "qr" }); }
    catch (e) { setD((s) => ({ ...s, galat: apiErrorText(e, "Roll tidak bisa dicari.") })); }
  };
  return (
    <div className="grid gap-2">
      <SearchInput value={cari} onChange={setCari} placeholder="Cari nomor pesanan, toko, atau nomor roll" testId="retur-cari" />
      {hp && <QrCameraScan onCode={pindai} ketik={false} testId="retur-pindai" />}
      <ErrorNotice message={d.galat} onRetry={() => muat(cari.trim())} testId="retur-cari-galat" />
      {d.roll && (
        <button type="button" className="kn-row-button border border-kn-divider px-3 py-2" data-testid="retur-hasil-roll"
          onClick={() => onPilih({ id: d.roll.order_id, number: d.roll.order_number }, { roll_id: d.roll.roll_id, cara: "ketik" })}>
          <span className="block text-fs-14 font-semibold">Roll {d.roll.roll_no}</span>
          <span className="block text-fs-12 text-kn-text-2">Pesanan {d.roll.order_number}</span>
        </button>)}
      {!d.memuat && !d.galat && !d.roll && d.kosong && <p className="py-3 text-fs-13 text-kn-text-2" data-testid="retur-cari-kosong">{d.kosong}</p>}
      {d.rows.length > 0 && (
        <div className="divide-y divide-kn-divider rounded-md border border-kn-divider">
          {d.rows.map((o) => (
            <button key={o.id} type="button" className="kn-row-button !rounded-none px-3 py-2" data-testid={`retur-pesanan-${o.id}`} onClick={() => onPilih(o)}>
              <span className="flex items-baseline justify-between gap-3">
                <span className="min-w-0 truncate text-fs-14 font-semibold">{o.customer_name}</span>
                <span className="shrink-0 text-fs-12 text-kn-text-2">{formatDate(o.created_at)}</span>
              </span>
              <span className="block text-fs-12 text-kn-text-2">{o.number}</span>
            </button>))}
        </div>)}
      {d.memuat && <LoadingLine text="Mencari pesanan…" />}
      {d.lagi && !d.memuat && <Button jenis="teks" onClick={() => muat(cari.trim(), d.page + 1)} testId="retur-cari-lagi">Tampilkan lebih banyak</Button>}
    </div>
  );
}
