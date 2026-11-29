// G2-E (MK-3, keputusan pemilik O11-4) — "Data rantai artikel": daftar yang perlu dilengkapi MD sebelum PT menyalakan
// pengaturan "SPK & rute wajib ikut rantai artikel" (makloon.rantai_artikel). Empat jenis: produk tanpa tahap, artikel
// makloon tanpa kain dasar, artikel makloon tanpa rute di PT ini, rute yang tidak sesuai kain dasar. Server:
// GET /api/product-routes/chain-gaps (izin lihat produk; satu PT). Baca saja — perbaikan di rincian artikel.
import { useCallback, useEffect, useState } from "react";
import { ArrowUpRight } from "lucide-react";
import axios, { API } from "../../services/apiClient";
import { apiErrorText } from "../../utils/apiError";
import KNSelect from "../../components/KNSelect";
import { HelpTip, ListToolbar, SearchInput } from "../../components/ListPageParts";

// Satu halaman server terbesar (500). Lebih dari itu → disebut terang-terangan + diminta mempersempit dengan cari (D4: tidak
// dipotong diam-diam). Bukan PaginationBar: daftar hitungan ini tidak punya set data Pusat Export untuk Unduh Excel.
const PAGE = 500;
const COMPACT = "!h-auto !w-auto min-w-[220px] rounded-lg border border-kn-field-border bg-white !px-2 !py-1.5 text-fs-13";
const MODE_TEXT = { off: "belum diperiksa", warn: "diperiksa, peringatan saja", block: "menyimpang wajib alasan dan izin" };
const STAGE_TEXT = { yarn: "Benang", grey: "Greige", pfd: "PFD", pfp: "PFP", finished: "Jadi" };

function Row({ kind, r, onOpen }) {
  const title = kind === "tanpa_tahap" ? `${r.sku || "—"} · ${r.name || ""}` : r.name;
  const sub = kind === "tanpa_tahap" ? (r.template_name ? `Induk: ${r.template_name}` : "Belum tertaut induk")
    : kind === "rute_tidak_sesuai" ? `Rute: ${r.route_name}${r.is_primary ? " (utama)" : ""}`
      : `${STAGE_TEXT[r.stage] || r.stage || "—"} · ${r.sku_prefix || "—"}${r.alasan ? ` · ${r.alasan}` : ""}`;
  const key = r.route_id || r.product_id || r.template_id;
  return (
    <li className="flex flex-wrap items-start gap-2 px-3 py-2" data-testid={`chain-gap-row-${key}`}>
      <div className="min-w-[200px] flex-1">
        <p className="text-fs-13 font-semibold">{title}</p>
        <p className="text-fs-12 text-kn-text-2">{sub}</p>
        {(r.messages || []).map((m) => <p key={m} className="text-fs-12 text-kn-warning-text">{m}</p>)}
      </div>
      {r.template_id && onOpen && (
        <button type="button" className="secondary-button btn-sm" data-testid={`chain-gap-open-${key}`}
          onClick={() => onOpen(r.template_id, kind === "rute_tidak_sesuai" || kind === "tanpa_rute" ? "routes" : "info")}>
          <ArrowUpRight size={12} /> Buka artikel
        </button>
      )}
    </li>
  );
}

export default function ChainGapsPanel({ onOpenFamily }) {
  const [kind, setKind] = useState("tanpa_tahap");
  const [q, setQ] = useState("");
  const [data, setData] = useState(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const load = useCallback(async () => {
    setLoading(true);
    try {
      const r = await axios.get(`${API}/product-routes/chain-gaps`, { params: { kind, q, limit: PAGE, offset: 0 } });
      setData(r.data); setError("");
    } catch (e) { setError(apiErrorText(e, "Gagal memuat data rantai artikel.")); setData(null); }
    finally { setLoading(false); }
  }, [kind, q]);
  useEffect(() => { const t = setTimeout(load, 250); return () => clearTimeout(t); }, [load]);
  const kinds = data?.kinds || [];
  return (
    <section className="section-card section-pad" data-testid="chain-gaps-panel">
      <ListToolbar testId="chain-gaps-toolbar">
        <SearchInput testId="chain-gaps-search" placeholder="Cari artikel atau SKU…" value={q}
          onChange={setQ} className="min-w-[200px] flex-1 sm:max-w-[280px]" />
        <KNSelect data-testid="chain-gaps-kind" aria-label="Jenis data belum lengkap" className={COMPACT} value={kind}
          onValueChange={(v) => { if (v) setKind(v); }}
          options={(kinds.length ? kinds : [{ kind, label: "Produk tanpa tahap", count: "…" }])
            .map((k) => ({ value: k.kind, label: `${k.label} (${k.count})` }))} />
        <span className="whitespace-nowrap text-fs-12 text-kn-text-2" data-testid="chain-gaps-count">
          {data ? `${data.total} baris · PT ini: ${MODE_TEXT[data.mode] || data.mode}` : ""}
        </span>
        <HelpTip testId="chain-gaps-help" text={"Lengkapi data ini sebelum PT menyalakan “SPK & rute wajib ikut rantai artikel” "
          + "di Pusat Pengaturan. Artikel makloon = punya rute makloon, pernah menjadi hasil SPK, atau bersumber restock makloon. "
          + "Kain dasar dan kain dasar pengganti diisi di Ubah induk › Deskripsi & kain dasar; rute di tab Rute."} />
      </ListToolbar>
      {error && <p className="py-1 text-fs-12 text-kn-danger-text" data-testid="chain-gaps-error">{error}</p>}
      {loading && !data && <p className="py-4 text-center text-fs-12 text-kn-text-2" data-testid="chain-gaps-loading">Memuat…</p>}
      <ul className="divide-y divide-kn-divider">
        {(data?.items || []).map((r) => <Row key={r.route_id || r.product_id || r.template_id} kind={data.kind} r={r} onOpen={onOpenFamily} />)}
        {data && !data.items.length && <li className="py-6 text-center text-fs-12 text-kn-text-2" data-testid="chain-gaps-empty">Tidak ada data yang perlu dilengkapi.</li>}
      </ul>
      {data && data.total > data.items.length && (
        <p className="pt-2 text-fs-12 text-kn-warning-text" data-testid="chain-gaps-more">
          Menampilkan {data.items.length} pertama dari {data.total} baris — persempit dengan pencarian.
        </p>
      )}
    </section>
  );
}
