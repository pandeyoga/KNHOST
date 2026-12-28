/**
 * ListToolbar — bilah daftar SATU BARIS (pola UI §2.A; docs/gelombang-besar/KOMPONEN.md §5):
 * cari + dropdown saringan + jumlah di kiri, aksi (Unduh, + Buat …) di kanan. Di HP turun baris dengan urutan yang sama.
 *
 *   <ListToolbar testId="so-bilah" count={`${total} pesanan, ${formatCurrency(nilai)}`}
 *     actions={<Button jenis="utama" icon={Plus} onClick={buat}>Buat pesanan</Button>}>
 *     <SearchInput … /> <FilterSelect … />
 *   </ListToolbar>
 *
 * `judul` = nama daftarnya, untuk layar yang memuat lebih dari satu daftar: judul, saringan, dan tabelnya menjadi satu kartu
 * (jangan menulis judul melayang di atas tabel).
 */
export default function ListToolbar({ judul, children, actions, count, testId, className = "" }) {
  return (
    <div className={`kn-toolbar${className ? ` ${className}` : ""}`} data-testid={testId}>
      {judul && <h2 className="text-fs-14 font-bold text-kn-text">{judul}</h2>}
      {children}
      {count != null && count !== "" && (
        <span className="kn-toolbar-count" data-testid={testId ? `${testId}-count` : undefined}>{count}</span>
      )}
      {actions && <div className="kn-toolbar-actions">{actions}</div>}
    </div>
  );
}
export { ListToolbar };
