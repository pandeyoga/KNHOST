/**
 * LocationRulesPanel — G3-B (4e, keputusan M13 c): nilai satu pengaturan per LOKASI di dalam PT (global → PT → lokasi).
 *
 * Tampil di kartu Pusat Pengaturan (`SettingCard.jsx`) untuk kunci yang `scopes`-nya memuat `location` (mis. jarak
 * opname kas kasir / kas kecil). Nilai lokasi milik pasangan PT + lokasi kerja (`warehouse_sites`): satu lokasi bisa
 * dipakai beberapa PT, jadi PT dipilih lebih dulu di bilah "Berlaku untuk" (Satu PT).
 *   · data   — `configApi.effective({ scope: "location", entity_id, location_id, q: key })` → `layer_value` (nilai
 *              lokasi itu, atau null) dan `inherited_value` (aturan PT);
 *   · simpan / kembali ikut aturan PT — kartu baku `ScopedRuleCard` (lapisan `location`, `scope_id` = "PT|lokasi").
 * Daftar lokasi yang sudah diatur khusus tampil di ringkasan kartu (`ScopedRulesSummary`).
 */
import { useCallback, useEffect, useState } from "react";
import { MapPin } from "lucide-react";
import ErrorNotice from "../../../components/ErrorNotice";
import KNSelect from "../../../components/KNSelect";
import LoadingLine from "../../../components/LoadingLine";
import OkNotice from "../../../components/OkNotice";
import { useSites } from "../../../components/SiteSelect";
import { ScopedRuleCard } from "./ScopedRulesSection";
import { configApi } from "./configApi";

/** `scope_id` lapisan lokasi — sama dengan `config_resolver.lokasi_scope_id` di server. */
export const lokasiScopeId = (entityId, locationId) => (entityId && entityId !== "all" && locationId
  ? `${entityId}|${locationId}` : "");

export default function LocationRulesPanel({ item, entityId = "", entityLabel = "" }) {
  const sites = useSites();
  const [open, setOpen] = useState(false);
  const [lokasi, setLokasi] = useState("");
  const [row, setRow] = useState(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState(null);
  const [ok, setOk] = useState("");
  const tid = `cfg-loc-${item.key}`;
  const sid = lokasiScopeId(entityId, lokasi);

  const load = useCallback(async () => {
    if (!sid) { setRow(null); return; }
    setLoading(true);
    setError(null);
    try {
      const d = await configApi.effective({ scope: "location", entity_id: entityId, location_id: lokasi, q: item.key });
      setRow((d?.items || []).find((x) => x.key === item.key) || null);
    } catch (e) {
      setError(e);
    } finally {
      setLoading(false);
    }
  }, [sid, entityId, lokasi, item.key]);

  useEffect(() => { setOk(""); if (open) load(); }, [open, load]);
  useEffect(() => { setLokasi(""); setRow(null); }, [entityId]);

  if (!open) {
    return (
      <p className="cfg-hint-sm" data-testid={`${tid}-closed`}>
        <MapPin size={12} className="mr-1 inline align-[-2px]" aria-hidden="true" />
        Bisa dibedakan per lokasi di dalam satu PT.{" "}
        <button type="button" className="cfg-link-btn" onClick={() => setOpen(true)} data-testid={`${tid}-open`}>
          Atur per lokasi
        </button>
      </p>
    );
  }
  const nama = (sites.find((s) => s.id === lokasi) || {}).name || "";
  const selesai = async (pesan) => { setOk(pesan); await load(); };
  return (
    <div className="cfg-edit-zone" data-testid={tid}>
      <div className="cfg-edit-row">
        <span className="cfg-value-label"><MapPin size={12} /> Nilai per lokasi</span>
        {entityId && entityId !== "all" ? (
          <KNSelect value={lokasi} placeholder="Pilih lokasi…" className="field cfg-select-sm"
            data-testid={`${tid}-site`} onValueChange={(v) => { setOk(""); setLokasi(v || ""); }}
            options={sites.map((s) => ({ value: s.id, label: s.name }))} />
        ) : null}
        <button type="button" className="btn-secondary btn-sm" onClick={() => setOpen(false)}
          data-testid={`${tid}-close`}>Tutup</button>
      </div>
      {!entityId || entityId === "all" ? (
        <p className="cfg-hint-sm" data-testid={`${tid}-need-entity`}>
          Pilih “Satu PT” di bilah “Berlaku untuk” dulu — nilai lokasi berlaku untuk lokasi itu di PT yang dipilih.
        </p>
      ) : null}
      {loading && !row ? <LoadingLine text="Memuat nilai lokasi…" testId={`${tid}-loading`} /> : null}
      {error ? <ErrorNotice message={error} onRetry={load} testId={`${tid}-error`} /> : null}
      {ok ? <OkNotice message={ok} onDismiss={() => setOk("")} testId={`${tid}-ok`} /> : null}
      {row && sid ? (
        <ScopedRuleCard item={row} scopeType="location" scopeId={sid}
          scopeLabel={`${nama || "Lokasi ini"}${entityLabel ? ` · ${entityLabel}` : ""}`}
          induk={entityLabel ? `aturan ${entityLabel}` : "aturan PT"} onDone={selesai} />
      ) : null}
    </div>
  );
}
