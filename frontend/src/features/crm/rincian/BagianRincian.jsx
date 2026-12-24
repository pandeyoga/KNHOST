/**
 * BagianRincian (G5-C, S15) — satu daftar bagian rincian pelanggan untuk komputer (`Customer360Panel`) dan HP
 * (`MobileCustomerDetail`). Tiap bagian terlipat dan baru dimuat saat dibuka; bagian yang boleh dilihat ditentukan server
 * (`sections_allowed`). Urutannya sama di kedua layar; "Pesanan & Surat Jalan" pertama dan terbuka di komputer (keputusan
 * pemilik 29 Nov). `tambahan` = bagian pengelolaan milik layar pemanggil ({key, label, render}).
 */
import { useEffect, useRef, useState } from "react";
import { ChevronDown } from "lucide-react";
import { can } from "../../../config/roles";
import CustomerBillingTab from "../CustomerBillingTab";
import { CustomerCasesSection, CustomerPaymentsSection } from "../CustomerCardSections";
import CustomerOrdersShipments from "../CustomerOrdersShipments";
import CustomerStatementTab from "../CustomerStatementTab";
import {
  BagianAlamat, BagianBarang, BagianFaktur, BagianHarga, BagianKunjungan, BagianRetur, BagianRiwayat, BagianTindakLanjut,
} from "./DaftarBagian";

/** Bagian kartu (urutan tampil). `key` = kunci `sections_allowed` server; `ket` = isi singkat di kanan judulnya. */
export const CARD_SECTIONS = [
  { key: "pesanan_sj", label: "Pesanan & Surat Jalan", ket: "beserta barangnya" },
  { key: "barang", label: "Barang yang Sering Dibeli", ket: "seluruh barang yang pernah dibeli" },
  { key: "faktur", label: "Faktur", ket: "faktur komersial dan faktur pajak" },
  { key: "tagihan", label: "Tagihan & Jadwal", ket: "jatuh tempo per tagihan" },
  { key: "pembayaran", label: "Pembayaran", ket: "kwitansi, titipan, saldo kredit" },
  { key: "denda_kasus", label: "Denda & Kasus" },
  { key: "tindak_lanjut", label: "Tindak Lanjut", ket: "catatan penagihan dan janji bayar" },
  { key: "rekening_koran", label: "Rekening Koran", ket: "bisa dicetak" },
  { key: "harga", label: "Harga Khusus", ket: "harga langganan dan harga yang disetujui" },
  { key: "retur", label: "Retur" },
  { key: "kunjungan", label: "Kunjungan" },
  { key: "alamat", label: "Alamat & Kontak" },
  { key: "riwayat", label: "Riwayat Lain", ket: "dokumen dan sample" },
];

export default function BagianRincian({ customer, currentUser, selectedEntity, tambahan = [], tanpa = [], bukaAwal = true,
  minta = null, onPesanLagi, onTindakLanjut, onAlamat }) {
  const perms = currentUser?.permissions;
  const boleh = new Set(customer.sections_allowed || []);
  const daftar = [...CARD_SECTIONS.filter((s) => boleh.has(s.key) && !tanpa.includes(s.key)), ...tambahan];
  const pertama = bukaAwal ? daftar[0]?.key : "";
  const [buka, setBuka] = useState({});
  const terbuka = (k) => buka[k] ?? k === pertama;
  // `minta` = { key, n }: layar pemanggil membuka satu bagian (mis. kotak Posisi bersih → Rekening Koran) lalu menggulir ke sana.
  const wadah = useRef(null);
  useEffect(() => {
    if (!minta?.key) return;
    setBuka((b) => ({ ...b, [minta.key]: true }));
    wadah.current?.querySelector(`[data-bagian="${minta.key}"]`)?.scrollIntoView?.({ behavior: "smooth", block: "start" });
  }, [minta]);

  const isi = (k) => ({
    pesanan_sj: () => <CustomerOrdersShipments customer={customer} currentUser={currentUser} selectedEntity={selectedEntity} />,
    barang: () => <BagianBarang customerId={customer.id} selectedEntity={selectedEntity} onPesanLagi={onPesanLagi} />,
    faktur: () => <BagianFaktur customerId={customer.id} selectedEntity={selectedEntity} currentUser={currentUser} />,
    tagihan: () => <CustomerBillingTab customer={customer} currentUser={currentUser} selectedEntity={selectedEntity} show="schedule" />,
    pembayaran: () => <CustomerPaymentsSection customerId={customer.id} selectedEntity={selectedEntity} />,
    denda_kasus: () => (
      <div className="grid gap-3">
        {can(perms, "penalty", "view") && <CustomerBillingTab customer={customer} currentUser={currentUser} selectedEntity={selectedEntity} show="penalty" />}
        {can(perms, "finance_case", "view") && <CustomerCasesSection customerId={customer.id} selectedEntity={selectedEntity} />}
      </div>
    ),
    tindak_lanjut: () => <BagianTindakLanjut customer={customer} onTambah={onTindakLanjut} />,
    rekening_koran: () => <CustomerStatementTab customer={customer} currentUser={currentUser} selectedEntity={selectedEntity} bawaan="gabungan" />,
    harga: () => <BagianHarga customerId={customer.id} selectedEntity={selectedEntity} />,
    retur: () => <BagianRetur customerId={customer.id} selectedEntity={selectedEntity} currentUser={currentUser} />,
    kunjungan: () => <BagianKunjungan customerId={customer.id} selectedEntity={selectedEntity} />,
    alamat: () => <BagianAlamat customer={customer} onAlamat={onAlamat} />,
    riwayat: () => <BagianRiwayat customer={customer} />,
  }[k]?.() ?? tambahan.find((t) => t.key === k)?.render?.() ?? null);

  return (
    <div ref={wadah} className="section-card self-start" data-testid="customer-360-sections">
      {!daftar.length && <p className="section-body py-4 text-center text-fs-12 text-kn-text-2" data-testid="customer-360-no-sections">Anda belum punya akses ke bagian keuangan pelanggan ini.</p>}
      <div data-testid="customer-360-section">
        {daftar.map((s) => {
          const ya = terbuka(s.key);
          return (
            <section key={s.key} data-bagian={s.key} className="scroll-mt-20 border-b border-kn-divider last:border-b-0">
              {/* Seluruh baris kepala bisa ditekan; keterangan singkatnya di luar nama tombol. */}
              <div className="relative flex min-h-touch items-center gap-3 px-4 py-2 hover:bg-kn-neutral-soft">
                <h3 className="min-w-0 text-fs-14 font-semibold text-kn-text">
                  <button type="button" data-testid={`customer-360-tab-${s.key}`} aria-expanded={ya} aria-controls={`bagian-${customer.id}-${s.key}`}
                    onClick={() => setBuka((b) => ({ ...b, [s.key]: !ya }))}
                    className="text-left after:absolute after:inset-0 after:content-['']">{s.label}</button>
                </h3>
                {s.ket && <span className="min-w-0 flex-1 truncate text-right text-fs-12 text-kn-text-2 max-sm:hidden">{s.ket}</span>}
                <ChevronDown size={16} aria-hidden="true" className={`ml-auto shrink-0 text-kn-text-2 transition-transform ${ya ? "rotate-180" : ""}`} />
              </div>
              {ya && <div id={`bagian-${customer.id}-${s.key}`} className="px-4 pb-4 pt-1">{isi(s.key)}</div>}
            </section>
          );
        })}
      </div>
    </div>
  );
}
