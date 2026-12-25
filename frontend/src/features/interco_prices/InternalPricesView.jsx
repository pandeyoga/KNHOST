/**
 * InternalPricesView — Harga Internal Antar-PT: harga saat barang dipindah antar-PT, berlaku per arah PT penjual → pembeli.
 * Arah dipilih lewat SATU kotak pilihan; tiap pilihan menulis berapa barang ber-stok yang belum punya harga (server memakai
 * himpunan yang sama dengan daftar di bawahnya, G4-08).
 */
import { useCallback, useEffect, useMemo, useState } from "react";
import ErrorNotice from "../../components/ErrorNotice";
import FilterSelect from "../../components/FilterSelect";
import HelpTip from "../../components/HelpTip";
import { apiErrorText } from "../../utils/apiError";
import InternalPriceBulkPanel from "./InternalPriceBulkPanel";
import { internalPriceAccess, internalPriceSummary } from "./internalPriceApi";

const kunci = (p) => `${p.seller_entity_id}|${p.buyer_entity_id}`;
const keadaan = (p) => (!p.stocked ? "tidak ada barang ber-stok" : p.missing ? `${p.missing} dari ${p.stocked} belum ada harga` : "lengkap");

function dariAlamat() {
  const sp = new URLSearchParams(window.location.search);
  return { arah: sp.get("seller") && sp.get("buyer") ? `${sp.get("seller")}|${sp.get("buyer")}` : "", q: sp.get("q") || "" };
}

export default function InternalPricesView() {
  const [awal] = useState(dariAlamat);
  const [summary, setSummary] = useState(null);
  const [access, setAccess] = useState({});
  const [arah, setArah] = useState(awal.arah);
  const [error, setError] = useState("");
  const pasangan = useMemo(() => summary?.pairs || [], [summary]);
  const dipilih = pasangan.find((p) => kunci(p) === arah) || pasangan[0];

  const load = useCallback(async () => {
    try {
      const [s, a] = await Promise.all([internalPriceSummary(), internalPriceAccess()]);
      setSummary(s); setAccess(a); setError("");
      // Bawaan: arah pertama yang masih punya barang tanpa harga. Sekali saja, supaya sesudah menyimpan pilihannya tidak pindah.
      setArah((kini) => kini || (s?.pairs || []).filter((p) => p.missing).map(kunci)[0] || "");
    } catch (e) { setError(apiErrorText(e, "Gagal memuat harga internal.")); }
  }, []);
  useEffect(() => { load(); }, [load]);

  const pilihArah = dipilih && (
    <>
      <FilterSelect value={kunci(dipilih)} onChange={setArah} ariaLabel="Arah PT" testId="ic-price-arah"
        options={pasangan.map((p) => ({ key: kunci(p), label: `${p.seller_name} ke ${p.buyer_name}: ${keadaan(p)}` }))} />
      <HelpTip text="Harga yang dipakai saat barang dipindah antar-PT (transfer pemenuhan pesanan). Berlaku per arah: PT penjual ke PT pembeli." />
    </>
  );
  return (
    <div data-testid="internal-prices-view" className="space-y-3">
      <ErrorNotice message={error} onRetry={load} onDismiss={() => setError("")} testId="internal-prices-error" />
      {summary && !dipilih && <p className="text-fs-14 text-kn-text-2">Belum ada pasangan PT untuk diatur harganya.</p>}
      {dipilih && (
        <InternalPriceBulkPanel key={kunci(dipilih)} seller={dipilih.seller_entity_id} buyer={dipilih.buyer_entity_id} cariAwal={awal.q}
          canSet={!!access.can_set} onSaved={load} saringan={pilihArah} />
      )}
    </div>
  );
}
