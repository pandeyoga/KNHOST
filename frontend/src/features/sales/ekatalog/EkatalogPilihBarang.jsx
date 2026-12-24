/**
 * EkatalogPilihBarang (G8-A) — memilih barang satu per satu di form katalog: cari + kategori, centang artikel, lalu bila perlu
 * batasi warnanya. Bawaan: semua warna. Daftar dan ketersediaannya dari server; angka stok tidak ditampilkan.
 */
import { useMemo, useState } from "react";
import { X } from "lucide-react";
import Button, { IconButton } from "../../../components/Button";
import EmptyState from "../../../components/EmptyState";
import ErrorNotice from "../../../components/ErrorNotice";
import FilterSelect from "../../../components/FilterSelect";
import SearchInput from "../../../components/SearchInput";
import { usePagedList } from "../../../hooks/usePagedList";
import { teksWarna } from "./ekatalogApi";

export default function EkatalogPilihBarang({ customerId, kategori, dipilih, onUbah }) {
  const [cari, setCari] = useState("");
  const [kat, setKat] = useState("");
  const [warnaBuka, setWarnaBuka] = useState("");
  const params = useMemo(() => ({ ...(customerId ? { customer_id: customerId } : {}), ...(kat ? { kategori: kat } : {}) }), [customerId, kat]);
  const h = usePagedList("/ekatalog/barang", { params, search: cari, pageSize: 8 });
  const punya = (a) => dipilih.find((b) => b.artikel === a);

  const centang = (r) => onUbah(punya(r.artikel) ? dipilih.filter((b) => b.artikel !== r.artikel)
    : [...dipilih, { artikel: r.artikel, nama: r.nama, jumlah: r.jumlah_warna, warna: [] }]);
  const centangWarna = (r, id) => {
    const semua = r.warna.map((w) => w.id);
    const kini = punya(r.artikel).warna.length ? punya(r.artikel).warna : semua;
    const baru = kini.includes(id) ? kini.filter((x) => x !== id) : [...kini, id];
    if (!baru.length) return;   // minimal satu warna; membuang artikel = hilangkan centangnya
    onUbah(dipilih.map((b) => (b.artikel === r.artikel ? { ...b, warna: baru.length === semua.length ? [] : baru } : b)));
  };

  return (
    <div className="mt-3" data-testid="ekatalog-barang">
      <p className="field-label">Barang satu per satu{dipilih.length ? ` (${dipilih.length} dipilih)` : ""}</p>
      {dipilih.length > 0 && (
        <ul className="mb-2 flex max-h-28 flex-wrap gap-1.5 overflow-y-auto" data-testid="ekatalog-terpilih">
          {dipilih.map((b) => (
            <li key={b.artikel} className="inline-flex max-w-full items-center gap-1 rounded-md bg-kn-action-soft pl-2 text-fs-12">
              <span className="truncate">{b.nama}, {teksWarna(b.warna, b.jumlah).toLowerCase()}</span>
              <IconButton icon={X} kecil label={`Hapus ${b.nama}`} testId={`ekatalog-hapus-${b.artikel}`}
                onClick={() => onUbah(dipilih.filter((x) => x.artikel !== b.artikel))} />
            </li>
          ))}
        </ul>
      )}
      <div className="flex flex-wrap gap-2">
        <SearchInput value={cari} onChange={setCari} placeholder="Cari kain atau warna" testId="ekatalog-barang-cari" />
        <FilterSelect value={kat} onChange={setKat} ariaLabel="Kategori barang" testId="ekatalog-barang-kategori"
          options={[{ key: "", label: "Semua kategori" }, ...kategori.map((k) => ({ key: k.kode, label: k.label }))]} />
      </div>
      <ErrorNotice message={h.error} onRetry={h.refresh} testId="ekatalog-barang-galat" />
      {!h.loading && !h.error && h.items.length === 0
        ? <EmptyState title="Tidak ada kain yang cocok." text="Coba kata lain atau kategori lain." />
        : (
          <ul className={`mt-2 divide-y divide-kn-divider ${h.loading ? "opacity-60" : ""}`} aria-busy={h.loading}>
            {h.items.map((r) => {
              const b = punya(r.artikel);
              return (
                <li key={r.artikel} data-testid={`ekatalog-artikel-${r.artikel}`}>
                  <div className="flex items-center gap-2">
                    <label className="flex min-h-[48px] min-w-0 flex-1 items-center gap-3 py-1">
                      <input type="checkbox" className="h-5 w-5 shrink-0 sm:h-4 sm:w-4" checked={Boolean(b)} onChange={() => centang(r)}
                        data-testid={`ekatalog-centang-${r.artikel}`} />
                      <span className="min-w-0">
                        <span className="block truncate text-fs-13">{r.nama}</span>
                        <span className="block text-fs-12 text-kn-text-2">{r.kategori}, {r.tersedia ? `${r.tersedia} dari ${r.jumlah_warna} warna tersedia` : "belum ada yang tersedia"}</span>
                      </span>
                    </label>
                    {b && r.jumlah_warna > 1 && (
                      <Button jenis="teks" kecil testId={`ekatalog-warna-${r.artikel}`} aria-expanded={warnaBuka === r.artikel}
                        onClick={() => setWarnaBuka(warnaBuka === r.artikel ? "" : r.artikel)}>{teksWarna(b.warna, r.jumlah_warna)}</Button>
                    )}
                  </div>
                  {b && warnaBuka === r.artikel && (
                    <div className="grid grid-cols-1 gap-x-4 pb-2 pl-8 sm:grid-cols-2">
                      {r.warna.map((w) => (
                        <label key={w.id} className="flex min-h-[44px] items-center gap-2.5 text-fs-13 sm:min-h-[30px]">
                          <input type="checkbox" className="h-5 w-5 shrink-0 sm:h-4 sm:w-4" checked={!b.warna.length || b.warna.includes(w.id)}
                            onChange={() => centangWarna(r, w.id)} data-testid={`ekatalog-warna-pilih-${w.id}`} />
                          <span className="min-w-0 truncate">{w.nama}</span>
                          <span className="ml-auto shrink-0 text-fs-12 text-kn-text-2">{w.stok}</span>
                        </label>
                      ))}
                    </div>
                  )}
                </li>
              );
            })}
          </ul>
        )}
      {h.total > h.pageSize && (
        <div className="mt-2 flex items-center justify-between gap-2 text-fs-12 text-kn-text-2" data-testid="ekatalog-barang-halaman">
          <Button kecil disabled={h.page <= 1 || h.loading} onClick={h.prev}>Sebelumnya</Button>
          <span>Halaman {h.page} dari {Math.ceil(h.total / h.pageSize)}, {h.total} artikel</span>
          <Button kecil disabled={!h.hasMore || h.loading} onClick={h.next}>Berikutnya</Button>
        </div>
      )}
    </div>
  );
}
