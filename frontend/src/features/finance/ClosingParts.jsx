/**
 * ClosingParts — bagian layar Tutup Buku (`ClosingView`): (MN-T2) `ClosingSections` = SEKSI LIPAT
 * di bawah daftar periksa: "Persediaan vs buku besar" (`InventoryReconTab`), (G6-A) "WIP makloon & GR/IR"
 * (`MakloonWipReconPanel`), dan "Akun sementara"
 * (`SuspensePanel`) — dulu tab ke-4 & ke-5 layar Jurnal & Buku Besar.
 * Isi seksi dimuat hanya saat dibuka. Dibuka oleh tombol "Buka" daftar periksa (`stok_cocok` / `suspense_nol`,
 * `link = {view: "closing", preset: {seksi}}`) atau preset navigasi `{ seksi }` (termasuk preset lama Jurnal
 * `{tab: "recon" | "suspense"}` yang dialihkan GeneralLedger).
 *
 *   const seksi = useClosingSections(entityId);
 *   seksi.buka("akun-sementara");
 *   <ClosingSections ctl={seksi} entityId={entityId} entities={entities} onError={setError} onNotice={setNotice} />
 */
import { useCallback, useEffect, useRef, useState } from "react";
import { ChevronDown, ChevronRight } from "lucide-react";
import axios, { API } from "../../services/apiClient";
import ErrorNotice from "../../components/ErrorNotice";
import useViewPreset from "../../hooks/useViewPreset";
import { apiErrorText } from "../../utils/apiError";
import InventoryReconTab from "./InventoryReconTab";
import MakloonWipReconPanel from "./MakloonWipReconPanel";
import SuspensePanel from "./SuspensePanel";

/** Kunci seksi = `preset.seksi` daftar periksa. */
export const CLOSING_SECTIONS = [
  { key: "persediaan", label: "Persediaan vs buku besar", hint: "Nilai stok dibanding saldo akun persediaan" },
  // G6-A (MK-1) — rekonsiliasi akun 1-1350 & 2-1150 (butir `wip_makloon_cocok`).
  { key: "wip-makloon", label: "Barang di makloon dan barang belum ditagih", hint: "Dibanding saldo akunnya hari ini" },
  { key: "akun-sementara", label: "Akun sementara", hint: "Akun penampung 1-9999 harus nol sebelum tutup buku" },
];
const KEYS = CLOSING_SECTIONS.map((x) => x.key);

export function useClosingSections(entityId) {
  const [terbuka, setTerbuka] = useState({});
  const [accounts, setAccounts] = useState([]);
  const [akunGagal, setAkunGagal] = useState("");
  const [refreshKey, setRefreshKey] = useState(0);
  const refs = useRef({});
  const buka = useCallback((key) => {
    if (!KEYS.includes(key)) return;
    setTerbuka((s) => ({ ...s, [key]: true }));
    window.setTimeout(() => refs.current[key]?.scrollIntoView?.({ block: "start", behavior: "smooth" }), 50);
  }, []);
  const toggle = useCallback((key) => setTerbuka((s) => ({ ...s, [key]: !s[key] })), []);
  useViewPreset("closing", (p) => { if (p.seksi) buka(p.seksi); });   // navigasi ber-preset (juga saat layar dipasang)
  const akunTerbuka = !!terbuka["akun-sementara"];
  const muatAkun = useCallback(async () => {
    try {
      const r = await axios.get(`${API}/gl/accounts`, { params: { entity_id: entityId } });
      setAccounts(Array.isArray(r.data) ? r.data : []); setAkunGagal("");
    } catch (e) { setAccounts([]); setAkunGagal(`Pilihan akun tidak bisa dimuat. ${apiErrorText(e) || ""}`.trim()); }
  }, [entityId]);
  useEffect(() => { if (akunTerbuka && entityId) muatAkun(); }, [akunTerbuka, entityId, muatAkun]);
  return { terbuka, buka, toggle, accounts, akunGagal, muatAkun, refreshKey, bump: () => setRefreshKey((k) => k + 1), refs };
}

export default function ClosingSections({ ctl, entityId, entities = [], onError, onNotice }) {
  return (
    <div className="mt-3 divide-y divide-kn-divider rounded-lg border border-kn-divider" data-testid="closing-sections">
      {CLOSING_SECTIONS.map((sx) => {
        const buka = !!ctl.terbuka[sx.key];
        const Ikon = buka ? ChevronDown : ChevronRight;
        return (
          <section key={sx.key} ref={(el) => { ctl.refs.current[sx.key] = el; }} data-testid={`closing-section-${sx.key}`} data-open={buka ? "1" : "0"}>
            <button type="button" aria-expanded={buka} data-testid={`closing-section-${sx.key}-toggle`}
              className="kn-lipat-bagian" onClick={() => ctl.toggle(sx.key)}>
              <Ikon size={16} aria-hidden="true" className="shrink-0 text-kn-text-2" />
              <span className="min-w-0"><b>{sx.label}</b><span className="ml-2 text-kn-text-2">{sx.hint}</span></span>
            </button>
            {buka && (
              <div className="p-3" data-testid={`closing-section-${sx.key}-body`}>
                {sx.key === "persediaan" ? (
                  <InventoryReconTab refreshKey={ctl.refreshKey} onError={onError} onNotice={onNotice}
                    onChanged={ctl.bump} selectedEntity={entityId} entities={entities} />
                ) : sx.key === "wip-makloon" ? (
                  <MakloonWipReconPanel selectedEntity={entityId} refreshKey={ctl.refreshKey} />
                ) : (
                  <>
                    <ErrorNotice testId="closing-akun-error" message={ctl.akunGagal} onRetry={ctl.muatAkun} />
                    <SuspensePanel refreshKey={ctl.refreshKey} accounts={ctl.accounts} entities={entities}
                      selectedEntity={entityId} onNotice={onNotice} onChanged={ctl.bump} />
                  </>
                )}
              </div>
            )}
          </section>
        );
      })}
    </div>
  );
}
