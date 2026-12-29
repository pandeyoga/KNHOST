/**
 * Kotak — bagian bersama layar ringkasan (beranda, profil saya, analitik): kotak berjudul, baris pekerjaan yang bisa diklik,
 * pasangan nama–nilai, bilah kemajuan, dan pengganti angka selama memuat. Satu tempat supaya susunannya sama di semua layar.
 */
import { ChevronRight } from "lucide-react";
import Button from "./Button";
import HelpTip from "./HelpTip";
import { isZeroMetric } from "./MetricRow";

/** Nilai kartu angka: selama memuat pertama kali tampil bilah berdenyut, bukan kartu kosong; muat ulang memakai angka lama. */
export const angka = (memuat, nilai) => (memuat
  ? <span role="status" aria-label="Memuat angka" className="inline-block h-6 w-24 max-w-full animate-pulse rounded bg-kn-neutral-soft" />
  : nilai);

/** Kotak berjudul. `buka` = { label, onClick, testId } → tombol teks di kanan judul; `kanan` = isi lain (mis. pilihan bulan).
 *  `ikon` = ikon lucide di kiri judul; `tepi` = isi menempel tepi (daftar baris, tabel); `kelasIsi` = susunan isi.
 *  Tanpa `judul` dan `kanan`, kotak tampil tanpa kepala. */
export function Kotak({ judul, ikon: Ikon = null, bantuan, jumlah, buka, kanan, tepi = false, kelasIsi = "", testId, className = "", children, ...sisa }) {
  return (
    <section data-testid={testId} className={`section-card min-w-0 ${className}`.trim()} {...sisa}>
      {/* Di HP judul panjang memakai baris sendiri dan tombolnya turun, supaya jumlah dan tombol tidak saling menimpa. */}
      {(judul || kanan || buka) && <div className="section-head max-sm:flex-wrap max-sm:!gap-y-1">
        <h2 className="flex min-w-0 items-center gap-1.5 max-sm:flex-[1_1_180px]">
          {Ikon && <Ikon size={15} className="shrink-0 text-kn-action" aria-hidden="true" />}
          <span className="min-w-0">{judul}</span>
          {jumlah !== undefined && <span className="shrink-0 font-normal tabular-nums text-kn-text-2">({jumlah})</span>}
          {bantuan && <HelpTip text={bantuan} label={`Tentang ${typeof judul === "string" ? judul : "kotak ini"}`} />}
        </h2>
        {buka && <Button jenis="teks" kecil testId={buka.testId} onClick={buka.onClick}>{buka.label}</Button>}
        {kanan || null}
      </div>}
      <div className={[tepi ? "" : "section-body", kelasIsi].filter(Boolean).join(" ") || undefined}>{children}</div>
    </section>
  );
}

/**
 * Bagian berjudul untuk layar dan jendela yang berisi beberapa daftar atau kelompok isian. Bentuknya mengikuti tempatnya
 * (`.kn-bagian` di styles/components.css): di halaman = kartu, di jendela = kotak tipis, di dalam kartu lain = judul saja supaya tidak
 * ada kotak di dalam kotak. `ket` = keterangan kecil di samping judul, `kanan` = tombol kecil atau isian di ujung kanan, `garis` =
 * garis pemisah di atasnya bila tampil tanpa kotak.
 */
export function Bagian({ judul, ket, bantuan, kanan, testId, garis = false, className = "", children }) {
  return (
    <section data-testid={testId} className={`kn-bagian min-w-0${garis ? " kn-bagian-garis" : ""} ${className}`.trim()}>
      {(judul || kanan) && (
        <div className="kn-bagian-kepala">
          <h4 className="flex min-w-0 flex-wrap items-center gap-x-2 text-fs-14 font-semibold text-kn-text">
            {judul}{ket && <span className="text-fs-13 font-normal text-kn-text-2">{ket}</span>}
            {bantuan && <HelpTip text={bantuan} label={`Tentang ${typeof judul === "string" ? judul : "bagian ini"}`} />}
          </h4>
          {kanan || null}
        </div>
      )}
      {children}
    </section>
  );
}

/** Bagian bergaris selebar kartu atau panel rincian (kartu varian, panel Meja Peran): judul tebal, isian kecil di kanan, garis di atasnya. */
export function Blok({ judul, kanan, testId, className = "", children }) {
  return (
    <section data-testid={testId} className={`border-t border-kn-divider px-3.5 pb-3 pt-2.5 first:border-t-0 ${className}`}>
      {(judul || kanan) && (
        <div className="mb-1.5 flex min-h-7 flex-wrap items-center justify-between gap-x-3 gap-y-0.5">
          <h4 className="text-fs-14 font-bold text-kn-text">{judul}</h4>
          {kanan}
        </div>
      )}
      {children}
    </section>
  );
}

/** Pasangan nama dan nilai. `isi` = [{ nama, nilai, testId?, kurang? }]; yang nilainya kosong dilewati. `kurang` = belum diisi (merah).
 *  `kelas` = susunan kolom lain (bawaan: satu kolom, dua di layar lebar). */
export function Pasangan({ isi, testId, kelas = "min-[1560px]:grid-cols-2 min-[1560px]:gap-y-2" }) {
  return (
    <dl data-testid={testId} className={`grid gap-x-5 gap-y-1 text-fs-13 ${kelas}`}>
      {isi.filter((x) => x && x.nilai !== undefined && x.nilai !== null && x.nilai !== "" && x.nilai !== false).map((x) => (
        <div key={x.nama} data-testid={x.testId} className="grid min-w-0 grid-cols-[112px_minmax(0,1fr)] items-baseline gap-2">
          <dt className="text-kn-text-2">{x.nama}</dt>
          <dd className={`min-w-0 break-words font-medium ${x.kurang ? "text-kn-danger-text" : "text-kn-text"}`}>{x.nilai}</dd>
        </div>
      ))}
    </dl>
  );
}

/**
 * Beberapa angka sebaris yang dipisah garis tegak, di DALAM satu kartu (kepala rincian, stok per pemilik). Bukan kartu dan bukan
 * saringan; untuk itu `MetricRow`. Butir: nama · nilai · ket? · awas? (keterangan kuning) · testId?. Angka nol tampil abu.
 */
export function AngkaSebaris({ items, testId, className = "" }) {
  return (
    <dl data-testid={testId} className={`kn-angka-sebaris ${className}`.trim()}>
      {items.filter(Boolean).map((x) => (
        <div key={x.nama} data-testid={x.testId} title={x.title}>
          <dt className="metric-label">{x.nama}</dt>
          <dd className={`metric-value${isZeroMetric(x.nilai) ? " !text-kn-text-2" : ""}`}>{x.nilai}</dd>
          {x.ket && <dd className={`metric-hint${x.awas ? " !text-kn-warning-text" : ""}`}>{x.ket}</dd>}
        </div>
      ))}
    </dl>
  );
}

/**
 * Kelompok pasangan nama dan nilai yang berdampingan dalam satu kartu dan barisnya sejajar (T-15: bukan empat kartu yang tingginya berbeda).
 * `kolom` = [{ judul, ikon, isi: [{ nama, nilai, testId? }] }]; nilai yang tidak ada (undefined, null, false) dilewati. Bertumpuk di layar sempit.
 */
export function KolomPasangan({ kolom, testId, children }) {
  const isi = kolom.filter(Boolean).map((k) => ({ ...k, isi: k.isi.filter((x) => x && x.nilai !== undefined && x.nilai !== null && x.nilai !== false) }));
  return (
    <section className="section-card" data-testid={testId}>
      <div className="kn-kolom-pasangan" style={{ "--kolom": isi.length, "--baris": 1 + Math.max(...isi.map((k) => k.isi.length)) }}>
        {isi.map(({ judul, ikon: Ikon, isi: baris }) => (
          <section key={judul} aria-label={judul}>
            <div className="section-head">
              <h2 className="flex items-center gap-1.5">{Ikon && <Ikon size={15} className="shrink-0 text-kn-action" aria-hidden="true" />}{judul}</h2>
            </div>
            <dl>
              {baris.map((x) => (
                <div key={x.nama} data-testid={x.testId}>
                  <dt className="text-kn-text-2">{x.nama}</dt>
                  <dd className="min-w-0 break-words font-medium text-kn-text">{x.nilai}</dd>
                </div>
              ))}
            </dl>
          </section>
        ))}
      </div>
      {children && <div className="rt-foot !px-3.5">{children}</div>}
    </section>
  );
}

/** Satu pekerjaan: nama (+ keterangan) di kiri, jumlah atau nilainya di kanan; seluruh baris membuka layarnya. */
export function BarisKerja({ nama, ket, nilai, nada = "text-kn-text", onClick, testId, title }) {
  return (
    <button type="button" data-testid={testId} onClick={onClick} title={title}
      className="flex min-h-10 w-full min-w-0 items-center gap-2 border-b border-kn-divider py-1.5 text-left hover:bg-kn-neutral-soft max-sm:min-h-touch">
      <span className="min-w-0 flex-1">
        <span className="block truncate text-fs-13 text-kn-text">{nama}</span>
        {ket && <span className="block truncate text-fs-12 text-kn-text-2">{ket}</span>}
      </span>
      <span className={`shrink-0 text-right text-fs-13 font-semibold tabular-nums ${nada}`}>{nilai}</span>
      <ChevronRight size={14} className="shrink-0 text-kn-neutral" aria-hidden="true" />
    </button>
  );
}

/** Pesan satu baris di dalam kotak: kosong (biasa) atau data gagal dibaca (merah, tidak pernah berbunyi kabar baik). */
export function Pesan({ children, gagal = false, testId }) {
  return <p data-testid={testId} className={`py-4 text-center text-fs-13 ${gagal ? "text-kn-danger-text" : "text-kn-text-2"}`}>{children}</p>;
}

/** Bilah kemajuan 0–100%. `jalan` = pekerjaan yang sedang berlangsung: biru sampai penuh, lalu hijau. */
export function BilahMaju({ persen, baik = true, jalan = false, className = "h-2" }) {
  const lebar = Math.min(Math.max(Number(persen) || 0, 0), 100);
  return (
    <div className={`w-full overflow-hidden rounded-full bg-kn-neutral-soft ${className}`}>
      <div className={`h-full rounded-full ${jalan && lebar < 100 ? "bg-kn-action" : baik ? "bg-kn-success-text" : "bg-kn-warning-text"}`} style={{ width: `${lebar}%` }} />
    </div>
  );
}

/** Pasangan nama–nilai sebaris rapat (angka pendukung yang tidak perlu kartu sendiri). */
export function AngkaPendukung({ items, testId }) {
  return (
    <dl data-testid={testId} className="grid grid-cols-[repeat(auto-fit,minmax(135px,1fr))] gap-x-4 gap-y-3">
      {items.filter(Boolean).map((x) => (
        <div key={x.nama} data-testid={x.testId} className="min-w-0">
          <dt className="text-fs-12 text-kn-text-2">{x.nama}</dt>
          <dd className="text-fs-14 font-semibold tabular-nums text-kn-text">{x.nilai}</dd>
          {x.ket && <dd className="text-fs-12 text-kn-text-2">{x.ket}</dd>}
        </div>
      ))}
    </dl>
  );
}

/** Dua angka berdampingan dalam kotak abu (mis. Masuk / Keluar). Tiap sisi = [nama, nilai, testId?]. */
export function AngkaDua({ kiri, kanan }) {
  return (
    <dl className="grid grid-cols-2 gap-2">
      {[kiri, kanan].map(([nama, nilai, testId]) => (
        <div key={nama} className="rounded-lg bg-kn-neutral-soft p-2.5">
          <dt className="text-fs-12 text-kn-text-2">{nama}</dt>
          <dd className="text-fs-16 font-semibold tabular-nums text-kn-text" data-testid={testId}>{nilai}</dd>
        </div>
      ))}
    </dl>
  );
}
