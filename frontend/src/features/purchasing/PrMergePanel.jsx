/**
 * UAT 24 Okt (P15) — gabung beberapa PR (supplier & lokasi tujuan sama) menjadi SATU PO.
 *  · MergeSuggestions — saran kelompok PR dari server (supplier preferensi / supplier layak untuk semua barang).
 *  · MergeModal — form Buat PO berisi baris hasil lebur (SKU kembar = satu baris, alokasi per PR).
 */
import { useEffect, useState } from "react";
import { Merge } from "lucide-react";
import axios, { API } from "../../services/apiClient";
import Button from "../../components/Button";
import { formatCurrency, formatDate } from "../../utils/formatters";
import BuatPOModal from "../admin/po/BuatPOModal";
import { barisBeli, dariPermintaan } from "../admin/po/isiPO";

export const canMerge = (pr) => ["approved", "converted"].includes(pr.status) && barisBeli(pr).length > 0;

/** Saran kelompok yang memuat permintaan yang sedang dicentang (`untuk` = id-nya); satu tombol per kelompok. */
export function MergeSuggestions({ entityId, onPick, reloadKey, canAct = true, untuk = [] }) {
  const [groups, setGroups] = useState([]);
  useEffect(() => {
    axios.get(`${API}/purchase-requisitions/merge-suggestions`, { params: entityId && entityId !== "all" ? { entity_id: entityId } : {} })
      .then((r) => setGroups(r.data?.groups || [])).catch(() => setGroups([]));
  }, [entityId, reloadKey]);
  const cocok = groups.filter((g) => g.prs.some((p) => untuk.includes(p.pr_id)));
  if (!canAct || !cocok.length) return null;
  return (
    <div className="flex basis-full flex-wrap items-center gap-2" data-testid="pr-merge-suggestions">
      <span className="text-fs-14 text-kn-text-2">Saran gabung:</span>
      {cocok.slice(0, 6).map((g) => (
        // Kunci kelompok = pemasok + gudang tujuan (G4-10).
        <Button key={`${g.entity_id}-${g.supplier_id}-${g.warehouse_id}`} kecil icon={Merge} testId={`pr-merge-pick-${g.supplier_id}-${g.warehouse_id}`}
          title={`${g.prs.map((p) => p.number).join(", ")}${g.needed_from ? `. Dibutuhkan ${formatDate(g.needed_from)}` : ""}${g.shared_sku ? ". Barang yang sama dilebur satu baris" : ""}`}
          onClick={() => onPick?.(g)}>
          <span className="min-w-0 text-left max-sm:whitespace-normal">{g.supplier_name} ke {g.warehouse_name || g.site_name}: {g.pr_count} permintaan, {formatCurrency(g.est_value)}</span>
        </Button>
      ))}
    </div>
  );
}

/** Beberapa permintaan → satu PO: form Buat PO yang sama, sudah terisi gabungan barangnya (PP-07). */
export function MergeModal({ prs, presetSupplier = "", presetSupplierLabel = "", onClose, onDone }) {
  const isi = dariPermintaan(prs);
  const sites = [...new Set(prs.map((p) => p.ship_to_site_name || p.warehouse_name || "belum disebut"))];
  return (
    <BuatPOModal prs={prs} pemasokAwal={presetSupplier ? { id: presetSupplier, name: presetSupplierLabel } : null} judul={`Gabung ${prs.length} permintaan jadi 1 PO`}
      buyerSlot={(sites.length > 1 || isi.items.some((i) => i.satuanBeda)) ? (
        <div className="notice-bar warning" data-testid="pr-merge-site-warn"><span>{[sites.length > 1 && `Lokasi kirimnya berbeda (${sites.join(", ")}). Pilih satu lokasi untuk semuanya.`,
          isi.items.some((i) => i.satuanBeda) && "Ada barang yang satuannya beda antar permintaan. Buat PO-nya sendiri-sendiri."].filter(Boolean).join(" ")}</span></div>) : null}
      onClose={onClose} onSaved={(_po, hasil) => onDone?.(hasil)} />
  );
}
