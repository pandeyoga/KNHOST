/**
 * RekeningTujuan (PP-14, PG-806) — rekening pemasok yang akan ditransfer, dibaca sebelum uangnya dikirim. Rekening yang baru diganti ditandai
 * bersama siapa yang menggantinya, supaya permintaan "ganti rekening" palsu ketahuan sebelum uangnya terkirim. Dipakai semua form bayar pemasok.
 */
import { useEffect, useState } from "react";
import { AlertTriangle } from "lucide-react";
import axios, { API } from "../../../services/apiClient";
import { formatDate } from "../../../utils/formatters";

/** Kalimat tandanya; dipakai juga untuk rekening gaji. `kini` kosong = rekeningnya dikosongkan dan belum diisi lagi. */
export const teksBaruDiganti = (t, siapa = "pemasoknya") => (!t ? ""
  : `Baru ${t.kini === "" ? "dikosongkan" : "diganti"} ${formatDate(t.at)}${t.oleh ? ` oleh ${t.oleh}` : ""}${t.dulu ? ` (dulu ${t.dulu})` : ""}. Pastikan ke ${siapa} lewat nomor telepon yang sudah Anda kenal.`);

export default function RekeningTujuan({ supplierId, testId = "rekening-tujuan" }) {
  const [rek, setRek] = useState(null);
  useEffect(() => {
    setRek(null);
    if (!supplierId) return undefined;
    let hidup = true;
    Promise.resolve(axios.get(`${API}/suppliers/${supplierId}/rekening-tujuan`)).then((r) => { if (hidup) setRek(r?.data || null); }).catch(() => {});
    return () => { hidup = false; };
  }, [supplierId]);
  if (!rek) return null;
  const isi = [rek.bank_name, rek.account_no].filter(Boolean).join(" ");
  return (
    <div className="text-fs-13" data-testid={testId}>
      <p><span className="text-kn-text-2">Rekening tujuan: </span>
        {isi ? <b>{isi}{rek.account_holder ? ` a.n. ${rek.account_holder}` : ""}</b> : <span className="text-kn-text-2">belum diisi di data pemasok</span>}</p>
      {rek.baru_diganti && (
        <p className="notice-bar warning !mb-0 mt-1 text-fs-12" data-testid={`${testId}-baru`}>
          <AlertTriangle size={13} aria-hidden="true" className="shrink-0" />{teksBaruDiganti(rek.baru_diganti)}</p>
      )}
    </div>
  );
}
