import KNSelect from "../../components/KNSelect";
import { HURUF_ALASAN_PPN, jumlahHuruf } from "../../hooks/useSyaratPesanan";

/** PP-10 — termin pesanan: terisi dari tokonya, sumbernya ditulis, dan peringatannya tampil bila di luar kartu toko. `s` = `useSyaratPesanan`. */
export function TerminPesanan({ s, testId = "payment-term-select", options }) {
  const pilihan = options || s.pilihan.map((t) => ({ value: t.code, label: t.name }));
  const ket = s.dipilih ? s.terpilih?.peringatan : s.bawaan?.catatan;
  return (
    <label className="block">
      <span className="field-label">Termin pembayaran</span>
      <KNSelect data-testid={testId} className="field" value={s.kode} onValueChange={s.setKode} options={pilihan.length ? pilihan : [{ value: "", label: "Bawaan" }]} />
      {s.bawaan && !s.dipilih && <span className="mt-0.5 block text-fs-12 text-kn-text-2" data-testid={`${testId}-asal`}>Dari {s.bawaan.sumber_label}.</span>}
      {ket && <span className="mt-0.5 block text-fs-12 text-kn-warning-text" data-testid={`${testId}-catatan`}>{ket}</span>}
      {s.uangMuka > 0 && <span className="mt-0.5 block text-fs-12 text-kn-text-2" data-testid={`${testId}-uang-muka`}>Pesanan khusus toko ini wajib uang muka {s.uangMuka}%.</span>}
    </label>
  );
}

/**
 * PPN pesanan (TX-T1 K-33, PP-10): tanda "tanpa PPN" di kartu toko ikut ke semua pesanannya. Yang berizin `order.tax_override` boleh memutus lain
 * untuk satu pesanan; tanpa PPN atas pilihan sendiri wajib beralasan, sama dengan server.
 */
export function PajakPesanan({ s, testId = "checkout-non-ppn" }) {
  if (!s.ppnToko.pkp || (!s.bolehPpn && !s.tanpaPpn)) return null;
  const huruf = jumlahHuruf(s.alasan);
  return (
    <div data-testid={testId} className="space-y-2">
      <label className="flex items-start gap-2 text-fs-13 text-kn-text">
        <input type="checkbox" className="mt-0.5" data-testid={`${testId}-toggle`} checked={s.tanpaPpn} disabled={!s.bolehPpn} onChange={(e) => s.setTanpaPpn(e.target.checked)} />
        <span>
          <span className="block font-semibold">Pesanan tanpa PPN</span>
          <span className="block text-fs-12 text-kn-text-2" data-testid={`${testId}-ket`}>{s.ppnToko.tanpa_ppn
            ? `Kartu toko ini bertanda tanpa PPN: ${s.ppnToko.alasan}.${s.tanpaPpn ? "" : " Pesanan ini tetap memakai PPN."}`
            : "Contoh: pelanggan di kawasan berikat. Pesanan dibuat tanpa PPN dan tanpa faktur pajak; alasan dan nama Anda tercatat di pesanan."}</span>
        </span>
      </label>
      {s.perluAlasan && (
        <div>
          <label className="field-label" htmlFor={`${testId}-reason`}>Alasan tanpa PPN <span className="text-kn-danger-text">*</span></label>
          <input id={`${testId}-reason`} data-testid={`${testId}-reason`} className="field w-full" value={s.alasan} onChange={(e) => s.setAlasan(e.target.value)} placeholder="Contoh: pelanggan kawasan berikat" />
          <p className={`mt-0.5 text-fs-12 ${s.alasanKurang ? "text-kn-warning-text" : "text-kn-text-2"}`} data-testid={`${testId}-hint`}>
            {s.alasanKurang ? `Alasan wajib diisi, minimal ${HURUF_ALASAN_PPN} huruf (sekarang ${huruf}).` : "Alasan tercatat bersama pesanan."}
          </p>
        </div>
      )}
    </div>
  );
}
