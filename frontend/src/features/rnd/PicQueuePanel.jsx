/** L03 LN-034 — uji ulang GAGAL yang belum diputus tindak lanjutnya. Tidak ada antrean = tidak ada yang ditampilkan. */
import { useEffect, useState } from "react";
import Button from "../../components/Button";
import { picQueue } from "./rndRevalidationApi";

export default function PicQueuePanel({ refreshKey, onOpen }) {
  const [items, setItems] = useState([]);
  useEffect(() => {
    picQueue().then((r) => setItems(r?.items || [])).catch(() => setItems([]));
  }, [refreshKey]);
  if (!items.length) return null;
  return (
    <section className="rounded-lg border border-kn-divider bg-white px-4 py-3" data-testid="pic-queue-panel">
      <h3 className="text-fs-14 font-semibold">Uji ulang gagal, menunggu keputusan PIC (<span data-testid="pic-queue-count">{items.length}</span>)</h3>
      <ul className="mt-1 divide-y divide-kn-row">
        {items.map((s) => (
          <li key={s.id} className="flex min-w-0 items-center justify-between gap-3 py-2 text-fs-14" data-testid={`pic-queue-row-${s.id}`}>
            <span className="min-w-0 truncate" title={s.decision?.note}>
              <b>{s.number}</b> {s.product_name || s.product_sku}
              <span className="text-kn-text-2"> {[s.revalidation?.supplier_name, s.revalidation?.cycle_no && `uji ke-${s.revalidation.cycle_no}`, s.decision?.note].filter(Boolean).join(", ")}</span>
            </span>
            <Button kecil testId={`pic-queue-open-${s.id}`} onClick={() => onOpen(s.id)}>Buka</Button>
          </li>
        ))}
      </ul>
    </section>
  );
}
