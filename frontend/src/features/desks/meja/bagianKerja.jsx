/** Potongan isi panel pekerjaan Meja Peran: bagian bergaris selebar panel dan pasangan nama–nilai. */
export function Blok({ judul, kanan, testId, className = "", children }) {
  return (
    <section data-testid={testId} className={`border-t border-kn-divider px-3.5 pb-3 pt-2.5 first:border-t-0 ${className}`}>
      {(judul || kanan) && (
        <div className="mb-2 flex min-h-6 flex-wrap items-center justify-between gap-x-3 gap-y-0.5">
          <h4 className="text-fs-14 font-bold text-kn-text">{judul}</h4>
          {kanan}
        </div>
      )}
      {children}
    </section>
  );
}

/** `isi` = [{ nama, nilai, testId?, kurang? }]; yang nilainya kosong dilewati. `kurang` = belum diisi (merah). */
export function Pasangan({ isi, testId }) {
  return (
    <dl data-testid={testId} className="grid gap-x-5 gap-y-1 text-fs-13 min-[1560px]:grid-cols-2 min-[1560px]:gap-y-2">
      {isi.filter((x) => x && x.nilai !== undefined && x.nilai !== null && x.nilai !== "" && x.nilai !== false).map((x) => (
        <div key={x.nama} data-testid={x.testId} className="grid min-w-0 grid-cols-[112px_minmax(0,1fr)] items-baseline gap-2">
          <dt className="text-kn-text-2">{x.nama}</dt>
          <dd className={`min-w-0 break-words font-medium ${x.kurang ? "text-kn-danger-text" : "text-kn-text"}`}>{x.nilai}</dd>
        </div>
      ))}
    </dl>
  );
}
