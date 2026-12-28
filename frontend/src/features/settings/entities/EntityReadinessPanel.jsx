/**
 * EntityReadinessPanel (FASE E-3 / E1.9) — "apa lagi yang kurang?" per PT.
 *
 * PT baru sering lahir setengah jadi: ada di daftar tetapi belum punya pengguna, rekening, atau harga, lalu orang
 * menyimpulkan aplikasinya rusak karena layarnya kosong. Panel ini menjawabnya dengan angka terhitung dan tombol yang
 * mengantar ke layar penyelesaiannya.
 *
 * KP-T2 — daftar butir memakai `EntityCompletionSteps` (sumber tautan & teks yang sama dengan langkah "Lengkapi PT" di
 * wizard dan rincian PT). Pilihan awal = PT aktif bila ada. G7-L6 — PT dipilih dari satu kotak pilihan.
 */
import { useCallback, useEffect, useState } from "react";
import { RefreshCw } from "lucide-react";

import { IconButton } from "../../../components/Button";
import FilterSelect from "../../../components/FilterSelect";
import ListToolbar from "../../../components/ListToolbar";
import { Kotak } from "../../../components/Kotak";
import EntityCompletionSteps from "./EntityCompletionSteps";
import { getReadiness, errText } from "./entityApi";
import { formatDecimal } from "../../../utils/formatters";

export default function EntityReadinessPanel({ entities = [], selectedEntity = "", canManage = false, onError, bantuan = null, muatUlang = null, versi = 0 }) {
  const active = entities.filter((e) => e.status === "active");
  const pickDefault = () => (active.find((e) => e.id === selectedEntity) || active[0])?.id || "";
  const [entityId, setEntityId] = useState(pickDefault);
  const [data, setData] = useState(null);
  const [loading, setLoading] = useState(false);

  useEffect(() => {
    if (!entityId && active.length) setEntityId(pickDefault());
  }, [active, entityId]);

  const load = useCallback(async () => {
    if (!entityId) return;
    setLoading(true);
    try {
      setData(await getReadiness(entityId));
    } catch (e) {
      onError?.(errText(e, "Gagal memuat daftar kesiapan."));
    } finally {
      setLoading(false);
    }
  }, [entityId, onError]);

  useEffect(() => { load(); }, [load, versi]);

  const pct = data?.percent ?? 0;
  return (
    <div data-testid="entity-readiness-panel">
      <ListToolbar testId="readiness-bilah"
        actions={muatUlang || <IconButton icon={RefreshCw} label="Muat ulang" testId="readiness-refresh" onClick={load} disabled={loading} />}>
        <FilterSelect testId="readiness-pick" ariaLabel="Pilih PT" value={entityId} onChange={setEntityId}
          options={active.map((e) => ({ key: e.id, label: e.short_name || e.legal_name }))} />
        {data ? (
          <span className="kn-toolbar-count" data-testid="readiness-summary"
            title={pct === 100 ? "PT ini sudah lengkap dan siap dipakai transaksi sehari-hari."
              : "Selama belum lengkap, sebagian layar bisa terlihat kosong karena datanya memang belum ada."}>
            <b>{data.ready} dari {data.total} hal sudah siap</b> ({formatDecimal(pct)}%)
          </span>
        ) : null}
        {bantuan}
      </ListToolbar>
      <Kotak><EntityCompletionSteps
        entityId={entityId}
        data={data}
        loading={loading}
        canRetry={canManage}
        onUpdated={(r) => (r ? setData(r) : load())}
        testId="readiness-steps"
        tanpaKepala
      /></Kotak>
    </div>
  );
}
