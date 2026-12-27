/**
 * Papan — satu bentuk untuk semua layar papan (Sample R&D, Permintaan Desain): satu kolom per tahap, lebarnya dibagi rata.
 * Kolom SELALU tampil di layar lebar walau isinya nol (pemilik 26 Des, U-15 "papan jadi hilang"); di HP kolom bersusun ke bawah
 * dan yang kosong tidak ditampilkan.
 *
 *   <Papan testId="rnd-samples-board" kolomTestId={(k) => `rnd-samples-col-${k}`} kosong={pesan}
 *     kolom={[{ key: "draft", label: "Draf", isi: [<Kartu … />] }]} />
 *
 * `kosong` = pesan (dan tombol) yang tampil di bawah papan bila semua kolom nol.
 */
export default function Papan({ kolom, kosong = null, testId, kolomTestId = (k) => `${testId}-col-${k}`, jumlahTestId = (k) => `${testId}-col-count-${k}` }) {
  const nol = kolom.every((k) => k.isi.length === 0);
  return (
    <>
      <div data-testid={testId} style={{ "--kolom": kolom.length }} className={`kn-papan${nol ? " kn-papan-nol" : ""}`}>
        {kolom.map((k) => (
          <section key={k.key} data-testid={kolomTestId(k.key)} className={`kn-papan-kolom${k.isi.length ? "" : " kn-papan-sepi"}`}>
            <h3 className="kn-papan-kepala">
              <span className="min-w-0 truncate" title={k.label}>{k.label}</span>
              <span data-testid={jumlahTestId(k.key)} className="kn-papan-jumlah">{k.isi.length}</span>
            </h3>
            <div className="kn-papan-isi">{k.isi.length ? k.isi : <p className="kn-papan-slot">Belum ada</p>}</div>
          </section>
        ))}
      </div>
      {nol && kosong}
    </>
  );
}
