/** Rincian (G7-L6) — daftar isi satu baris data di jendela rincian: `<Rincian isi={[["Peran", "Sales"], …]} />`.
 *  Butir kosong ("" / null / undefined) tidak ditampilkan. */
export default function Rincian({ isi = [], testId }) {
  return (
    <dl className="cfg-rincian" data-testid={testId}>
      {isi.filter((x) => x && x[1] !== "" && x[1] !== null && x[1] !== undefined).map(([k, v]) => (
        <div key={k} className="contents"><dt>{k}</dt><dd>{v}</dd></div>
      ))}
    </dl>
  );
}
