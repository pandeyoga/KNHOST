// G4-D (N10-05, O10-3, O11-1) — rantai artikel benang → greige → PFD/PFP → jadi dengan POSISI tiap mata rantai: stok di
// gudang · di mitra (berapa, sejak SPK mana, lewat tenggat) · menuju (hasil SPK yang sedang di mitra). Keluarga ditelusuri
// server dari isian kain dasar di master (bukan tebakan nama). Angka gudang hanya untuk pemegang izin lihat stok, nilai
// hanya untuk izin lihat HPP — selain itu server tidak mengirimnya.
import { useEffect, useState } from "react";
import { ArrowDown, Loader2 } from "lucide-react";
import DetailPopup from "../../../components/DetailPopup";
import StatusBadge from "../../../components/StatusBadge";
import { fetchArticleChain } from "./makloonApi";
import { formatCurrency, formatQty } from "../../../utils/formatters";

const NADA_TAHAP = { yarn: "neutral", grey: "info", pfd: "warning", pfp: "warning", finished: "success" };
const qtyTeks = (list) => (list && list.length ? list.map((x) => `${formatQty(x.qty)} ${x.unit}`).join(" + ") : "0");

export default function MkoArticleChainPopup({ productId, productLabel, entityId, onClose }) {
  const [data, setData] = useState(null);
  const [err, setErr] = useState("");
  useEffect(() => {
    let hidup = true;
    fetchArticleChain(productId, entityId ? { entity_id: entityId } : {})
      .then((j) => { if (hidup) setData(j); })
      .catch((e) => { if (hidup) setErr(e.response?.data?.detail || "Rantai artikel gagal dimuat."); });
    return () => { hidup = false; };
  }, [productId, entityId]);
  return (
    <DetailPopup open onClose={onClose} testId="mko-article-chain" title={`Rantai artikel — ${productLabel || ""}`}
      subtitle="Dari benang sampai kain jadi: berapa di gudang, berapa sedang di mitra, dan berapa yang menuju tiap mata rantai.">
      {err ? <p className="text-fs-12 text-kn-danger-text" data-testid="mko-article-chain-error">{err}</p>
        : !data ? <p className="flex items-center gap-2 text-fs-12 text-kn-text-2"><Loader2 size={14} className="spin" /> Memuat rantai…</p>
        : (
          <div className="grid gap-1.5" data-testid="mko-article-chain-nodes">
            {!data.lengkap && (
              <p className="rounded-lg bg-kn-warning-soft p-2 text-fs-12 text-kn-warning-text" data-testid="mko-article-chain-incomplete">
                Rantai belum lengkap: kain dasar artikel ini belum diisi di master produk, jadi hulu atau hilirnya mungkin
                belum tampil. Lengkapi di Data rantai artikel.
              </p>
            )}
            {data.nodes.map((n, i) => (
              <div key={n.template_id || n.produk[0]?.id || i}>
                {i > 0 && <p className="flex justify-center text-kn-text-2"><ArrowDown size={14} /></p>}
                <div className={`rounded-lg border p-2.5 ${n.titik ? "border-kn-action" : "border-kn-divider"}`}
                  data-testid={`mko-article-node-${n.template_id || "lepas"}`}>
                  <p className="flex flex-wrap items-center gap-1.5 text-fs-13 font-semibold">
                    <StatusBadge tone={NADA_TAHAP[n.tahap] || "neutral"} icon="tag" label={n.tahap_label} />
                    {n.nama}{n.titik && <span className="text-fs-12 font-normal text-kn-text-2">(artikel ini)</span>}
                  </p>
                  <p className="mt-0.5 text-fs-12 text-kn-text-2">{n.produk.map((p) => p.sku || p.name).join(", ") || "Belum ada produk"}</p>
                  <dl className="mt-1.5 grid gap-x-4 gap-y-0.5 text-fs-12 sm:grid-cols-3">
                    <div data-testid={`mko-article-gudang-${n.template_id || "lepas"}`}>
                      <dt className="text-kn-text-2">Di gudang</dt>
                      <dd className="font-semibold tabular-nums">
                        {n.gudang ? `${qtyTeks(n.gudang.qty)} · ${n.gudang.roll} roll` : "—"}</dd>
                    </div>
                    <div data-testid={`mko-article-mitra-${n.template_id || "lepas"}`}>
                      <dt className="text-kn-text-2">Di mitra</dt>
                      <dd className="font-semibold tabular-nums">
                        {n.di_mitra.spk > 0 ? `${qtyTeks(n.di_mitra.qty)} · ${n.di_mitra.roll} roll · ${n.di_mitra.spk} SPK` : "0"}
                        {n.di_mitra.lewat > 0 ? ` · ${n.di_mitra.lewat} lewat tenggat` : ""}
                      </dd>
                      {n.di_mitra.nilai_di_mitra != null && n.di_mitra.spk > 0 && (
                        <dd className="text-kn-text-2" data-testid={`mko-article-nilai-${n.template_id || "lepas"}`}>
                          nilai {formatCurrency(n.di_mitra.nilai_di_mitra)}</dd>
                      )}
                    </div>
                    <div data-testid={`mko-article-menuju-${n.template_id || "lepas"}`}>
                      <dt className="text-kn-text-2">Menuju (hasil di mitra)</dt>
                      <dd className="font-semibold tabular-nums">{n.menuju.spk > 0 ? `${qtyTeks(n.menuju.qty)} · ${n.menuju.spk} SPK` : "0"}</dd>
                    </div>
                  </dl>
                </div>
              </div>
            ))}
          </div>
        )}
    </DetailPopup>
  );
}
