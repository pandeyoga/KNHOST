/**
 * SagaLocksPanel — kunci saga (`saga_lock`) yang MENGGANTUNG (T-01 Opsi B, INV-ATOMIC-01).
 * Sebuah aksi multi-koleksi diklaim lalu mati di tengah → dokumennya terkunci: aksi ulang
 * ditolak 409 supaya tidak menulis dua kali. Admin memeriksa data hilir lalu melepas kunci.
 */
import { useCallback, useEffect, useState } from "react";
import { Lock, LockOpen, Loader2, Play, RefreshCw, ShieldCheck } from "lucide-react";
import axios, { API } from "../../../services/apiClient";
import ErrorNotice from "../../../components/ErrorNotice";
import { notifySuccess } from "../../../utils/feedback";
import { askConfirm, askReason } from "../../../services/confirmService";
import { errMsg } from "./configApi";

const COLL_LABEL = {
  wms_tasks: "Tugas gudang", sales_orders: "Pesanan penjualan", warehouse_transfers: "Transfer gudang",
  cycle_count_sessions: "Stock opname", purchase_returns: "Retur Pembelian", sales_returns: "Retur Penjualan",
  putaway_orders: "Perintah putaway", vendor_bills: "Tagihan supplier",
  payment_variance_decisions: "Keputusan selisih bayar", ar_receipts: "Kwitansi pembayaran", sample_requests: "Permintaan sample", crm_leads: "Prospek (lead)", period_closings: "Tutup buku periode",
  product_categories: "Kategori produk", special_orders: "Pesanan khusus", esign_requests: "Permintaan tanda tangan", tax_invoices_in: "Faktur pajak masukan", landed_cost_vouchers: "Voucher landed cost",
  makloon_orders: "Order makloon", rfid_verify_sessions: "Sesi verifikasi RFID", product_templates: "Template produk", rfqs: "RFQ", products: "Produk", business_entities: "Badan usaha",
  // Kas & Bank 2 (perbaikan akhir) — koleksi yang diklaim lewat konstanta modul, kini terdaftar di Kunci Saga.
  cash_out_requests: "Pengajuan kas keluar", fund_transfers: "Pindah Dana", cash_account_cutovers: "Pindah saldo kas per rekening",
  cash_deposits: "Setoran titipan tunai", cash_advances: "Pengajuan Dana (PD)", cash_advance_settlements: "Pertanggungjawaban Dana (LPJ)",
  interco_transactions: "Transaksi antar-PT", interco_returns: "Retur antar-PT", contra_bons: "Kontrabon",
  master_cleanup_batches: "Pembersihan data master", md_samples: "Permintaan sample R&D",
  bank_accounts: "Rekening kas/bank",
  cash_counts: "Opname kas",   // Kas & Bank 3 — opname kas (diklaim saat selisih disetujui/ditolak)
  goods_receipts: "Penerimaan barang", purchase_orders: "Pesanan pembelian", purchase_requisitions: "Permintaan pembelian",
  internal_requests: "Permintaan internal", customers: "Pelanggan", bank_statement_lines: "Baris rekening koran",
  petty_expenses: "Pengeluaran kas kecil", reimbursement_claims: "Klaim ganti uang", supplier_prepayments: "Uang muka pemasok",
  return_supplier_claims: "Klaim ke pemasok", return_manifests: "Surat jalan retur", hr_employees: "Karyawan",
  finance_cases: "Kasus keuangan", mkt_campaign_costs: "Biaya kampanye", md_specs: "Spesifikasi kain", mfg_work_orders: "Perintah produksi",
  doc_amendments: "Permintaan perubahan pesanan",
  supplier_advance_cutovers: "Pindah saldo uang muka pemasok",   // Kas & Bank 4 — usulan per PT (diklaim saat disetujui)
};

export default function SagaLocksPanel() {
  const [rows, setRows] = useState(null);
  const [busy, setBusy] = useState(false);
  const [releasing, setReleasing] = useState("");
  const [err, setErr] = useState("");

  const load = useCallback(async () => {
    setBusy(true); setErr("");
    try {
      const { data } = await axios.get(`${API}/saga-locks`);
      setRows(Array.isArray(data) ? data : []);
    } catch (e) { setErr(errMsg(e, "Gagal memuat kunci proses.")); }
    finally { setBusy(false); }
  }, []);

  useEffect(() => { load(); }, [load]);

  // G7-T — proses yang menyimpan niatnya bisa diteruskan dari langkah terakhir, tanpa melepas kunci.
  const resume = async (r) => {
    const key = `${r.collection}/${r.id}`;
    const nama = r.number || COLL_LABEL[r.collection] || "ini";
    if (!(await askConfirm({
      title: `Lanjutkan proses ${nama}?`,
      message: (r.saga_lock?.dobel_dengan ? `${r.saga_lock.error} ` : "")
        + "Langkah yang belum sempat berjalan akan dituntaskan. Yang sudah tercatat tidak dicatat dua kali.",
      confirmLabel: "Lanjutkan",
    }))) return;
    setReleasing(key); setErr("");
    try {
      await axios.post(`${API}/saga-locks/${r.collection}/${r.id}/resume`);
      notifySuccess("Proses dilanjutkan", `${nama} sudah tuntas.`);
      load();
    } catch (e) { setErr(errMsg(e, "Proses belum bisa dilanjutkan.")); }
    finally { setReleasing(""); }
  };

  const release = async (r) => {
    const key = `${r.collection}/${r.id}`;
    setReleasing(key); setErr("");
    try {
      // GN-11 — periksa dulu: kunci masih aktif? efek apa yang sudah terposting?
      const { data: ins } = await axios.get(`${API}/saga-locks/${r.collection}/${r.id}/inspect`);
      if (ins.active) { setErr("Kunci masih aktif (proses mungkin masih berjalan) — tunggu 5 menit atau sampai tercatat gagal."); return; }
      const fx = ins.effects || [];
      // Tinjauan akhir G6 I-2 — kiriman makloon per kiriman yang gagal di tengah: dituntaskan dengan menutup ulang
      // penerimaannya (melanjutkan catatannya), bukan dengan penerimaan lain.
      const kir = ins.kiriman_tertunda || [];
      const fxLain = fx.filter((e) => e.collection !== "kiriman_setengah_jalan" && e.collection !== "langkah");
      const langkah = fx.find((e) => e.collection === "langkah");
      const pesanLangkah = langkah ? `Langkah yang sudah jalan: ${langkah.samples.join(", ")}. ` : "";
      const pesanKir = kir.length
        ? `KIRIMAN SETENGAH JALAN: ${kir.map((k) => `langkah ${k.seq} lewat penerimaan ${k.grn_number}`).join(", ")} — bahan di mitra mungkin sudah terpotong. Sesudah kunci dilepas, tutup ulang penerimaan itu untuk menuntaskannya. Kiriman lain, penerimaan akhir, tutup langkah, dan pembatalan langkah itu ditolak sampai tuntas. `
        : "";
      const reason = await askReason({
        title: `Lepas kunci "${r.saga_lock?.action}" pada ${r.id}?`,
        message: pesanLangkah + pesanKir + (fxLain.length
          ? `EFEK SUDAH TERPOSTING: ${fxLain.map((e) => `${e.count} ${e.collection} (${e.samples.join(", ")})`).join(" · ")}. Aksi ulang bisa menggandakan — lanjut hanya bila sudah dikompensasi/diperiksa.`
          : kir.length || langkah ? "" : "Tidak ditemukan efek hilir sesudah kunci diklaim. Aksi dapat dijalankan ulang sesudah kunci dilepas."),
        reasonLabel: "Alasan pelepasan (min. 10 karakter)", reasonRequired: true, reasonMinLength: 10,
        confirmLabel: fx.length ? "Saya sudah memeriksa — lepas" : "Lepas kunci", danger: fx.length > 0,
        testId: "saga-lock-release-confirm",
      });
      if (reason === null) return;
      await axios.post(`${API}/saga-locks/${r.collection}/${r.id}/release`,
        { reason, acknowledge_effects: fx.length > 0, lock_token: ins.lock?.token });
      notifySuccess("Kunci dilepas", `${r.id} dapat diproses ulang.`);
      load();
    } catch (e) { setErr(errMsg(e, "Gagal melepas kunci.")); }
    finally { setReleasing(""); }
  };

  const n = rows?.length || 0;
  return (
    <section className="cfg-health" data-testid="saga-locks-panel">
      <ErrorNotice message={err} onRetry={load} />
      <div className={`cfg-health-verdict ${n ? "bad" : "good"}`} data-testid="saga-locks-verdict">
        {n ? <Lock size={20} /> : <ShieldCheck size={20} />}
        <div>
          <h3>{n ? `${n} kunci proses menggantung` : "Tidak ada kunci proses yang menggantung"}</h3>
          <p>
            Aksi multi-koleksi (selesaikan GR, batalkan SO, setujui transfer, reversal retur, …) diklaim
            dulu lalu dicabut saat selesai. Kunci yang tersisa berarti prosesnya mati di tengah: aksi ulang
            ditolak agar tidak tercatat dua kali. Tekan Lanjutkan bila tombolnya ada. Bila tidak ada, periksa
            dokumen lanjutannya, lalu lepas kunci bila aman.
          </p>
        </div>
        <button className="btn-secondary btn-sm" onClick={load} disabled={busy} data-testid="saga-locks-refresh">
          {busy ? <Loader2 size={13} className="spin" /> : <RefreshCw size={13} />} Periksa ulang
        </button>
      </div>

      {rows && n > 0 ? (
        <table className="data-table cfg-health-table" data-testid="saga-locks-table">
          <thead>
            <tr><th>Dokumen</th><th>Aksi</th><th>Diklaim</th><th>Status dokumen</th><th> </th></tr>
          </thead>
          <tbody>
            {rows.map((r) => {
              const key = `${r.collection}/${r.id}`;
              const lk = r.saga_lock || {};
              return (
                <tr key={key} data-testid={`saga-lock-row-${r.id}`}>
                  <td>
                    <b>{COLL_LABEL[r.collection] || r.collection}</b>
                    {r.number ? <span data-testid={`saga-lock-number-${r.id}`}> {r.number}</span> : null}
                    <br /><code className="cfg-key">{r.id}</code>
                  </td>
                  <td>
                    <code className="cfg-key">{lk.action}</code>
                    {lk.error ? <p className="cfg-hint-sm" data-testid={`saga-lock-error-${r.id}`}>Gagal: {lk.error}</p> : null}
                  </td>
                  <td>
                    {lk.started_at ? new Date(lk.sejak || lk.started_at).toLocaleString("id-ID") : "—"}
                    {lk.by ? <><br /><span className="cfg-hint-sm">oleh {lk.by}</span></> : null}
                  </td>
                  <td><span className="badge-orange">{r.status || "—"}</span></td>
                  <td>
                    {r.bisa_dilanjutkan ? (
                      <button className="btn-primary btn-sm" onClick={() => resume(r)}
                        disabled={releasing === key} data-testid={`saga-lock-resume-${r.id}`}>
                        <Play size={13} /> Lanjutkan
                      </button>
                    ) : null}{" "}
                    <button className="btn-secondary btn-sm" onClick={() => release(r)}
                      disabled={releasing === key} data-testid={`saga-lock-release-${r.id}`}>
                      {releasing === key ? <Loader2 size={13} className="spin" /> : <LockOpen size={13} />} Lepas kunci
                    </button>
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      ) : null}
    </section>
  );
}
