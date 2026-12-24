/**
 * KeuanganHariIni (G7-L4) — tab pertama akun Keuangan di HP (`finance-desk`, lebar ≤ 640 px).
 *
 * Isinya kelompok yang sama dengan Meja Keuangan di komputer (`groups` dari `FinanceDesk`: sudah tersaring izin), digambar
 * sebagai baris: ikon, nama pekerjaan, jumlah dokumen, nilai. Ketuk baris = kartu kelompok itu terbuka penuh dengan semua
 * tombolnya. Dua tambahan untuk HP:
 *   · "Setoran sales" — setoran tunai sales yang menunggu diterima (`GET /cash-deposits`, izin `cash_holding.view`);
 *   · "Pembayaran masuk, belum dicocokkan" — laporan bayar dari sales dan mutasi bank yang tinggal dicocokkan.
 * Tidak ada hitungan baru di sini: angkanya dari server / dari kelompok yang sama.
 */
import {
  AlertTriangle, CalendarClock, ChevronLeft, ChevronRight, ClipboardList, FileText, HandCoins, Wallet,
} from "lucide-react";
import Button from "../../components/Button";
import { formatCurrency, isMasked, NOMINAL_MASK } from "../../utils/formatters";

const IKON = { piutang_lewat_tempo: AlertTriangle, hutang_jatuh_tempo: CalendarClock, faktur_pajak: FileText, uang_masuk: Wallet,
  belum_dibayar: Wallet, setoran: HandCoins };
/** Empat pekerjaan harian di atas, urut rancangan; kelompok lain menyusul menurut urutan Meja Keuangan. */
const DEPAN = ["setoran", "piutang_lewat_tempo", "hutang_jatuh_tempo", "faktur_pajak"];
const kunci = ({ row_key: k, ref_id: ref }) => k || ref;
const uang = (v) => (isMasked(v) ? NOMINAL_MASK : formatCurrency(v || 0));

/** Baris yang tinggal dicocokkan: laporan bayar sales & mutasi bank berkode. */
export const belumDicocokkan = (groups) => (groups.find((g) => g.id === "uang_masuk")?.rows || [])
  .filter((r) => r._queue === "lapor_bayar" || r._queue === "mutasi_berkode");

/** Keterangan setoran sales: "2 setoran dari Ayu, Budi". */
export function ketSetoran(setoran) {
  const nama = [...new Set((setoran.items || []).map((d) => d.holder_name).filter(Boolean))];
  const lain = nama.length > 2 ? ` dan ${nama.length - 2} lainnya` : "";
  return `${setoran.total} setoran${nama.length ? ` dari ${nama.slice(0, 2).join(", ")}${lain}` : ""}`;
}

/** Kelompok + setoran → baris daftar, empat pekerjaan harian dulu. */
export function barisHariIni(groups, setoran) {
  const baris = groups.map((g) => ({
    id: g.id, judul: g.label, ket: [`${g.count} dokumen`, g.oldest_age_days > 0 ? `paling lama ${g.oldest_age_days} hari` : ""].filter(Boolean).join(", "),
    // Faktur pajak: yang dikerjakan jumlah dokumennya, bukan rupiahnya.
    nilai: g.id === "faktur_pajak" ? String(g.count) : uang(g.total_value),
  }));
  if (setoran?.total > 0) {
    baris.push({ id: "setoran", judul: "Setoran sales", ket: ketSetoran(setoran), nilai: uang(setoran.amount_total) });
  }
  const urut = (b) => { const i = DEPAN.indexOf(b.id); return i < 0 ? DEPAN.length : i; };
  return baris.map((b, i) => ({ b, i })).sort((x, y) => urut(x.b) - urut(y.b) || x.i - y.i).map((x) => x.b);
}

const KEPALA = "border-b border-kn-divider pb-2 text-fs-14 font-semibold text-kn-text-2";

/** Satu pekerjaan: ikon, nama, keterangan, nilai; seluruh baris bisa diketuk. */
export function BarisHp({ icon: Icon = ClipboardList, judul, ket, nilai, testId, onClick }) {
  return (
    <button type="button" data-testid={testId} onClick={onClick} className="kn-row-button">
      <span className="flex min-h-[64px] items-center gap-3 border-b border-kn-divider py-3">
        <span className="grid h-10 w-10 shrink-0 place-items-center rounded-lg bg-kn-action-soft text-kn-action"><Icon size={20} aria-hidden="true" /></span>
        <span className="min-w-0 flex-1">
          <span className="flex flex-wrap items-baseline justify-between gap-x-3">
            <span className="text-fs-14 font-semibold">{judul}</span>
            <span className="whitespace-nowrap text-fs-14 font-semibold tabular-nums">{nilai}</span>
          </span>
          <span className="block text-fs-14 text-kn-text-2">{ket}</span>
        </span>
        <ChevronRight size={16} className="shrink-0 text-kn-text-2" aria-hidden="true" />
      </span>
    </button>
  );
}

export default function KeuanganHariIni({ groups = [], setoran = null, kosong = "", onBuka, onCocokkan }) {
  const baris = barisHariIni(groups, setoran);
  const masuk = belumDicocokkan(groups);
  return (
    <div className="grid gap-5" data-testid="fin-hp">
      <h1 className="sr-only">Keuangan hari ini</h1>
      <section>
        <h2 className={KEPALA}>Perlu Anda kerjakan</h2>
        {baris.length === 0 && <p className="py-6 text-center text-fs-14 text-kn-text-2" data-testid="fin-hp-kosong">{kosong}</p>}
        {baris.map((b) => (
          <BarisHp key={b.id} icon={IKON[b.id]} judul={b.judul} ket={b.ket} nilai={b.nilai} testId={`fin-hp-${b.id}`} onClick={() => onBuka(b.id)} />
        ))}
      </section>
      {masuk.length > 0 && (
        <section data-testid="fin-hp-masuk">
          <h2 className={KEPALA}>Pembayaran masuk, belum dicocokkan</h2>
          {masuk.map((r) => (
            <div key={kunci(r)} className="flex items-center gap-3 border-b border-kn-divider py-3" data-testid={`fin-hp-masuk-${kunci(r)}`}>
              <span className="min-w-0 flex-1">
                <span className="block text-fs-14 font-semibold">{r.title || "Pengirim belum dikenali"}</span>
                <span className="block text-fs-14 text-kn-text-2">{r._queue === "mutasi_berkode" ? "Mutasi bank" : "Laporan bayar"}{r.order_number || r.number ? `, ${r.order_number || r.number}` : ""}</span>
              </span>
              <span className="grid shrink-0 justify-items-end">
                <span className="whitespace-nowrap text-fs-14 font-semibold tabular-nums">{uang(r.value)}</span>
                <Button jenis="teks" testId={`fin-hp-cocokkan-${kunci(r)}`} onClick={() => onCocokkan(r)}>Cocokkan</Button>
              </span>
            </div>
          ))}
        </section>
      )}
    </div>
  );
}

/** Kelompok yang dibuka dari daftar: tombol kembali + kartu kelompoknya (`children`). */
export function KelompokHp({ onKembali, children }) {
  return (
    <div className="grid grid-cols-[minmax(0,1fr)] gap-2" data-testid="fin-hp-kelompok">
      <div><Button jenis="teks" icon={ChevronLeft} testId="fin-hp-kembali" onClick={onKembali}>Hari ini</Button></div>
      {children}
    </div>
  );
}
