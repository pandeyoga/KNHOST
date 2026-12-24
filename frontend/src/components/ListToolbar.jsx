/**
 * ListToolbar — bilah daftar SATU BARIS (pola UI §2.A; docs/gelombang-besar/KOMPONEN.md §5):
 * cari + dropdown saringan + jumlah di kiri, aksi (Unduh, + Buat …) di kanan. Di HP turun baris dengan urutan yang sama.
 *
 *   <ListToolbar testId="so-bilah" count={`${total} pesanan, ${formatCurrency(nilai)}`}
 *     actions={<Button jenis="utama" icon={Plus} onClick={buat}>Buat pesanan</Button>}>
 *     <SearchInput … /> <FilterSelect … />
 *   </ListToolbar>
 */
export default function ListToolbar({ children, actions, count, testId, className = "" }) {
  return (
    <div className={`kn-toolbar${className ? ` ${className}` : ""}`} data-testid={testId}>
      {children}
      {count != null && count !== "" && (
        <span className="kn-toolbar-count" data-testid={testId ? `${testId}-count` : undefined}>{count}</span>
      )}
      {actions && <div className="kn-toolbar-actions">{actions}</div>}
    </div>
  );
}
export { ListToolbar };
