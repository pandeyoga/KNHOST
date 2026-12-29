import { useState } from "react";
import { PackagePlus, PackageX } from "lucide-react";
import Button from "../../components/Button";
import ErrorNotice from "../../components/ErrorNotice";
import { can } from "../../config/roles";
import { apiErrorText } from "../../utils/apiError";
import { bisaDipesanUlang, kalimatDilepas, lepasSemuaRoll, memegangRoll, pesanUlang } from "./lepasRoll";

/** PP-28 (A15) — dua tombol roll di kaki rincian pesanan: Pesan ulang barangnya, dan Lepas semua roll (beralasan, izin pemenuhan). */
export default function TombolRoll({ order, perms, onDone }) {
  const [sibuk, setSibuk] = useState("");
  const [galat, setGalat] = useState("");
  const jalankan = async (apa, kerja, gagal) => {
    if (sibuk) return;
    setSibuk(apa); setGalat("");
    // Dimuat ulang juga sesudah ditolak: penolakan berarti keadaan di layar sudah lama.
    try { if (await kerja() !== null) await onDone?.(); } catch (e) { setGalat(apiErrorText(e, gagal)); await onDone?.(); }
    finally { setSibuk(""); }
  };
  return (
    <>
      {galat && <div className="w-full"><ErrorNotice message={galat} testId="tombol-roll-error" /></div>}
      {bisaDipesanUlang(order) && can(perms, "order", "update") && (
        <Button jenis={order.status === "draft" ? "utama" : "biasa"} icon={PackagePlus} sibuk={sibuk === "ulang"} testId={`pesan-ulang-tombol-${order.id}`}
          onClick={() => jalankan("ulang", () => pesanUlang(order), "Barangnya belum dipesan ulang.")}>Pesan ulang barangnya</Button>
      )}
      {memegangRoll(order) && can(perms, "inventory", "pegging") && (
        <Button icon={PackageX} sibuk={sibuk === "lepas"} testId={`lepas-semua-tombol-${order.id}`}
          onClick={() => jalankan("lepas", () => lepasSemuaRoll(order), "Rollnya belum dilepas.")}>Lepas semua roll</Button>
      )}
    </>
  );
}

/** Barangnya sudah dilepas: siapa, kapan, alasannya, dan cara menahannya lagi. */
export function CatatanDilepas({ order }) {
  if (!bisaDipesanUlang(order)) return null;
  return <p data-testid="order-barang-dilepas" className="rounded-md bg-kn-warning-soft p-2.5 text-fs-12 text-kn-warning-text">{kalimatDilepas(order)}</p>;
}
