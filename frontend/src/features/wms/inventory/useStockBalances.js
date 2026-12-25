// DS-T9 + ulasan akhir B3 — data ringkasan layar stok (saldo ≤ 2000 baris + stok rendah; roll di-peg) beserta muat ulang
// "data seketika"-nya, dipisah dari InventoryStockView (berkas > 500 baris).
// * Muat biasa `fetchBalances()` (buka layar, ganti PT, tombol muat ulang, sesudah aksi) memuat SEMUA bagian, dengan
//   pemuat; galatnya tampil.
// * Muat ulang diam dari sinyal hanya memuat bagian tab yang TAMPIL (`BAGIAN_TAB`): tab Stok → saldo + stok rendah, tab
//   Roll → roll di-peg (bilah & daftar pegging), tab Mutasi → tidak ada (mutasi dimuat `usePagedList`-nya sendiri).
//   Bagian tab lain ditandai basi dan dimuat diam sekali saat tabnya dibuka.
// * Pemuat berat: jarak minimum `LIVE_HEAVY_MIN_MS` antar-muat ulang dari sinyal (sinyal di dalam jarak dimuat sekali di
//   ujung jarak, tidak dibuang). Topik tetap `LIVE_TOPICS_WMS.stock`; baris lintas PT → `anyEntity`.
// * `{quiet}`: tanpa pemuat, gagal tidak menghapus; saldo sama → identitas tetap (tanpa render ulang & tanpa muat ulang
//   OpeningCostAlert yang ber-kunci `balances`).
import { useEffect, useRef, useState } from "react";
import axios, { API } from "../../../services/apiClient";
import { LIVE_HEAVY_MIN_MS } from "../../../hooks/useLive";
import { useLive, useLoadTurn } from "../../../hooks/useLiveList";
import { LIVE_TOPICS_WMS } from "../liveWmsTopics";

const SEMUA = ["saldo", "peg"];
/** Bagian data ringkasan yang tampil per tab layar stok. */
export const BAGIAN_TAB = { balances: ["saldo"], rolls: ["peg"], ledger: [] };

export default function useStockBalances({ ownerParams, selectedEntity, tab }) {
  const [balances, setBalances] = useState([]);
  const [balancesTotal, setBalancesTotal] = useState({ truncated: false, total: 0 });
  // K-04 (keputusan pemilik 26 Okt) — "Stok rendah" dari definisi tunggal server (per produk per badan usaha).
  const [lowSummary, setLowSummary] = useState(null);
  const [peggedRolls, setPeggedRolls] = useState([]);
  const [loading, setLoading] = useState(true);   // render pertama = memuat, bukan "kosong" (UI-50)
  const [error, setError] = useState("");
  const loadTurn = useLoadTurn();
  const basi = useRef(new Set());   // bagian tab tersembunyi yang terlewat sinyal
  const berjalan = useRef([]);      // bagian milik giliran muat terbaru yang masih berjalan
  const tabRef = useRef(tab);
  tabRef.current = tab;

  const fetchBalances = async (opts, bagian = SEMUA) => {
    // Giliran baru membuang jawaban giliran lama: bagian lama yang tidak ikut dimuat di sini ditandai basi.
    berjalan.current.filter((b) => !bagian.includes(b)).forEach((b) => basi.current.add(b));
    bagian.forEach((b) => basi.current.delete(b));
    berjalan.current = bagian;
    const turn = loadTurn(opts);
    if (!turn.quiet) setLoading(true);
    try {
      const [b, pg] = await Promise.all([
        bagian.includes("saldo") ? axios.get(`${API}/inventory/balances`, { params: { ...ownerParams, ringkas: 1 } }) : null,
        bagian.includes("peg") ? axios.get(`${API}/pegging/rolls`) : null,
      ]);
      if (!turn.current()) return;
      if (b) {
        const next = Array.isArray(b.data) ? b.data : [];
        setBalances((cur) => (turn.quiet && JSON.stringify(cur) === JSON.stringify(next) ? cur : next));
        // KN-D25 — server menandai daftar yang terpotong (X-Truncated/X-Total-Count).
        setBalancesTotal({ truncated: String(b.headers?.["x-truncated"] || "0") === "1",
                           total: Number(b.headers?.["x-total-count"] || 0) });
      }
      if (pg) setPeggedRolls(Array.isArray(pg.data) ? pg.data : []);
      if (!turn.quiet) setError("");   // diam: galat aksi (lepas pegging) yang sedang dibaca tidak dihapus
      if (b) {
        axios.get(`${API}/inventory/low-stock-summary`, { params: { ...ownerParams, limit: 0 } })
          .then((r) => { if (turn.current()) setLowSummary(r.data || null); })
          .catch(() => { if (turn.current() && !turn.quiet) setLowSummary(null); });
      }
    } catch (e) { if (turn.current() && !turn.quiet) setError(e.response?.data?.detail || "Gagal memuat data stok & inventori."); }
    finally {
      if (turn.end()) {
        berjalan.current = [];
        setLoading(false);
      }
    }
  };

  useEffect(() => { fetchBalances(); /* eslint-disable-next-line */ }, [selectedEntity]);

  // Sinyal → hanya bagian tab yang tampil; bagian lain basi.
  const muatSinyal = (o) => {
    const tampil = BAGIAN_TAB[tabRef.current] || [];
    SEMUA.filter((b) => !tampil.includes(b)).forEach((b) => basi.current.add(b));
    return tampil.length ? fetchBalances(o, tampil) : undefined;
  };
  useLive(LIVE_TOPICS_WMS.stock, muatSinyal, { anyEntity: true, minIntervalMs: LIVE_HEAVY_MIN_MS });

  // Tab dibuka → bagiannya yang basi dimuat diam sekali (aksi pengguna: tidak menunggu jarak pemuat berat).
  useEffect(() => {
    const perlu = (BAGIAN_TAB[tab] || []).filter((b) => basi.current.has(b));
    if (perlu.length) fetchBalances({ quiet: true }, perlu);
  }, [tab]); // eslint-disable-line react-hooks/exhaustive-deps

  return { balances, balancesTotal, lowSummary, peggedRolls, loading, error, setError, fetchBalances };
}
