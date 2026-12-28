/**
 * RollGradePanel (Fase A · PS-09 · D-01/D-23) — tata kelola grade satu roll.
 *
 * Menampilkan grade aktif + RIWAYAT perubahan (before → after, sumber, alasan,
 * aktor) dan menyediakan **override** grade tanpa inspeksi yang:
 *   • hanya untuk admin/manager,
 *   • WAJIB menyertakan alasan,
 *   • selalu tercatat di `grade_history` + audit log.
 *
 * Props: rollId, rollNo, currentUser, onClose, onChanged
 *
 * Fase 4 · R3 (L-03) — `.modal-card` buatan sendiri → FormModal (layar penuh di HP, Esc berlapis: menutup panel ini
 * saja bila dibuka di atas Inspeksi 4-Point). Testid `roll-grade-panel`, `roll-grade-done`, `roll-grade-error` tetap.
 */
import { useCallback, useEffect, useState } from "react";
import { AlertTriangle, Coins, History, ShieldCheck } from "lucide-react";
import axios, { API } from "../../services/apiClient";
import KNSelect from "../../components/KNSelect";
import FormModal from "../../components/FormModal";
import ErrorNotice from "../../components/ErrorNotice";
import StatusBadge from "../../components/StatusBadge";   // FIX-8 — lencana baku
import { LEGACY_TONE } from "../../utils/statusVocab";
import { formatDateTime } from "../../utils/formatters";   // FIX-8 (G-OUT-01) — waktu WIB
import useDomainEnums from "../../hooks/useDomainEnums";
import { useEntityScope } from "../../context/EntityScopeContext";
import { can } from "../../config/roles";
import { apiErrorText } from "../../utils/apiError";

export default function RollGradePanel({ rollId, rollNo = "", currentUser, onClose, onChanged }) {
  const { options, labelOf } = useDomainEnums();
  const { menuGudang } = useEntityScope() || {};
  // G2-C1 Fase 0 (F4) — izin sendiri `inventory.override_grade` (dulu `wms.approve` + nama peran di server).
  const canOverride = can(currentUser?.permissions, "inventory", "override_grade");   // Sisir lanjutan gerbang peran (2026-10-21) — POST /inventory/rolls/{id}/grade-override
  const fmtCur = (v) => `Rp ${new Intl.NumberFormat("id-ID").format(Math.round(v || 0))}`;

  const [data, setData] = useState(null);
  const [costs, setCosts] = useState(null);   // riwayat NILAI (HPP) roll — 2026-06
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [grade, setGrade] = useState("");
  const [reason, setReason] = useState("");
  const [busy, setBusy] = useState(false);
  const [okMsg, setOkMsg] = useState("");

  const load = useCallback(async () => {
    setLoading(true); setError("");
    try {
      const [g, c] = await Promise.all([
        axios.get(`${API}/inventory/rolls/${rollId}/grade-history`),
        axios.get(`${API}/inventory/rolls/${rollId}/cost-history`).catch(() => ({ data: null })),
      ]);
      setData(g.data || null);
      setGrade(g.data?.grade || "");
      setCosts(c.data || null);
    } catch (e) {
      setError(e.response?.data?.detail || "Gagal memuat riwayat grade roll.");
    } finally { setLoading(false); }
  }, [rollId]);

  useEffect(() => { load(); }, [load]);

  async function submitOverride() {
    setBusy(true); setError(""); setOkMsg("");
    try {
      const res = await axios.post(`${API}/inventory/rolls/${rollId}/grade-override`,
        { grade, reason });
      // KODE Task 7 (P-13) — grade memindah varian: pesan server menyebut kode varian baru & label cetak ulang
      const varian = res.data?.varian?.pesan ? ` ${res.data.varian.pesan}` : "";
      setOkMsg(`Grade diubah ${res.data?.grade_before || "—"} → ${res.data?.grade_after}.${varian}`);
      setReason("");
      await load();
      if (onChanged) onChanged(res.data);
    } catch (e) {
      // detail objek (409 roll dicadangkan / varian nonaktif) → kalimat; dulu objek mentah diberikan ke ErrorNotice
      setError(apiErrorText(e, "Gagal mengubah grade roll."));
    } finally { setBusy(false); }
  }

  const history = Array.isArray(data?.history) ? data.history : [];
  const tone = (dir) => (dir === "turun" ? "pill-danger" : dir === "naik" ? "pill-success" : "pill-muted");

  return (
    <FormModal open onClose={onClose} size="md" icon={History} testId="roll-grade-panel"
      title={`Grade Roll ${rollNo || data?.roll_no || ""}`.trim()}
      subtitle={(
        <>
          Grade aktif:{" "}
          <b data-testid="roll-grade-current">{data?.grade || "—"}</b>
          {data?.grade ? ` · ${labelOf("grade", data.grade)}` : ""}
          {data?.grade_source ? ` · sumber: ${labelOf("grade_change_source", data.grade_source)}` : ""}
        </>
      )}
      footer={(
        <div className="flex justify-end">
          <button type="button" data-testid="roll-grade-done" className="secondary-button" onClick={onClose}>Tutup</button>
        </div>
      )}>
      {error && <ErrorNotice message={error} onDismiss={() => setError("")} testId="roll-grade-error" />}
      {okMsg && (
        <div className="notice-bar" data-testid="roll-grade-success">
          <span>{okMsg}</span><button type="button" onClick={() => setOkMsg("")}>×</button>
        </div>
      )}

      <div className="mt-2 grid gap-3">
        {/* RIWAYAT NILAI (2026-06) — HPP roll bisa berubah dari beberapa arah
            (migrasi startup · revaluasi retur/pembelian antar-PT · biaya masuk).
            Selama perubahan itu tak berjejak, kenaikan nilai persediaan bisa
            terjadi diam-diam — itulah yang membuat selisih Rp 900.000 di buku
            CV Kanda Suka bertahan berbulan-bulan. */}
        {/* G1-E — tanpa izin lihat harga pokok server tidak mengirim nilainya: kotak ini tidak tampil (bukan "Rp 0"). */}
        {/* GUDANG-1 (U08) — di menu gudang tidak ada harga pokok sama sekali. */}
        {!menuGudang && !(costs && costs.unit_cost === undefined) && (
        <div className="rounded-md border border-kn-divider bg-kn-action-soft p-2.5"
          data-testid="roll-cost-history">
          <p className="mb-1.5 flex items-center gap-1 text-fs-12 font-bold text-kn-action">
            <Coins size={12} /> Riwayat Nilai (HPP)
          </p>
          <p className="mb-1.5 text-fs-12 text-kn-neutral">
            HPP kini <b data-testid="roll-cost-current">{fmtCur(costs?.unit_cost)}</b>/unit ·
            sisa {costs?.length_remaining ?? "—"} unit ·
            nilai <b>{fmtCur((costs?.unit_cost || 0) * (costs?.length_remaining || 0))}</b>
          </p>
          {(costs?.history || []).length === 0 ? (
            <p className="text-fs-12 text-kn-text-2" data-testid="roll-cost-history-empty">
              Belum ada perubahan HPP tercatat untuk roll ini.
            </p>
          ) : (
            <div className="grid gap-1.5">
              {(costs.history || []).map((h, i) => (
                <div key={h.id || i} data-testid={`roll-cost-history-${i}`}
                  className="rounded-md border border-kn-divider bg-white px-2 py-1.5 text-fs-12">
                  <div className="flex flex-wrap items-center gap-1.5">
                    <span className="font-mono font-semibold">
                      {fmtCur(h.old_unit_cost)} → {fmtCur(h.new_unit_cost)}
                    </span>
                    <StatusBadge tone={h.direction === "turun" ? "danger" : "success"} icon={h.direction === "turun" ? "x" : "check"}>
                      {h.direction} {fmtCur(Math.abs(h.delta_value))}
                    </StatusBadge>
                    <span className="ml-auto text-fs-12 text-kn-text-2">
                      {h.at ? formatDateTime(h.at) : ""}
                    </span>
                  </div>
                  <p className="mt-0.5 text-fs-12 text-kn-neutral">
                    {h.reason_label || h.reason} · oleh <b>{h.actor || "sistem"}</b>
                    {h.ref_number ? ` · dokumen ${h.ref_number}` : ""}
                    {h.note ? ` · ${h.note}` : ""}
                  </p>
                </div>
              ))}
            </div>
          )}
        </div>
        )}

        <div className="rounded-md border border-kn-divider bg-kn-neutral-soft p-2.5">
          <p className="mb-1.5 flex items-center gap-1 text-fs-12 font-bold text-kn-text-2">
            <History size={12} /> Riwayat Perubahan Grade
          </p>
          {loading ? (
            <p data-testid="roll-grade-loading" className="text-fs-12 text-kn-text-2">Memuat riwayat…</p>
          ) : history.length === 0 ? (
            <p data-testid="roll-grade-history-empty" className="text-fs-12 text-kn-text-2">
              Belum ada perubahan grade tercatat untuk roll ini.
            </p>
          ) : (
            <div className="grid gap-1.5">
              {history.slice().reverse().map((h, i) => (
                <div key={i} data-testid={`roll-grade-history-${i}`}
                  className="rounded-md border border-kn-divider bg-white px-2 py-1.5 text-fs-12">
                  <div className="flex flex-wrap items-center gap-1.5">
                    <span className="font-mono font-semibold">{h.grade_before || "—"} → {h.grade_after}</span>
                    <StatusBadge tone={LEGACY_TONE[tone(h.direction)]}>{h.direction}</StatusBadge>
                    <StatusBadge tone="neutral" icon="tag">{h.source_label || h.source}</StatusBadge>
                    <span className="ml-auto text-fs-12 text-kn-text-2">
                      {h.changed_at ? formatDateTime(h.changed_at) : ""}
                    </span>
                  </div>
                  <p className="mt-0.5 text-fs-12 text-kn-neutral">
                    {h.reason || "—"} · oleh <b>{h.changed_by || "sistem"}</b>
                    {h.changed_by_role ? ` (${h.changed_by_role})` : ""}
                  </p>
                </div>
              ))}
            </div>
          )}
        </div>

        <div className="rounded-md border border-kn-divider bg-kn-warning-soft p-2.5">
          <p className="mb-1.5 flex items-center gap-1 text-fs-12 font-bold text-kn-warning-text">
            <ShieldCheck size={12} /> Override Grade tanpa Inspeksi (D-23)
          </p>
          {!canOverride ? (
            <p data-testid="roll-grade-no-permission" className="flex items-start gap-1 text-fs-12 text-kn-warning-text">
              <AlertTriangle size={12} className="mt-0.5 shrink-0" />
              Hanya <b>manager/admin</b> yang boleh mengubah grade tanpa inspeksi. Jalur normal:
              inspeksi QC 4-point.
            </p>
          ) : (
            <div className="grid gap-2">
              <p className="text-fs-12 text-kn-warning-text">
                Jalur normal perubahan grade adalah <b>inspeksi QC</b>. Override hanya untuk koreksi
                salah input / kasus darurat — alasan WAJIB dan tercatat permanen.
              </p>
              <div className="grid grid-cols-1 gap-2 md:grid-cols-[160px_1fr_auto]">
                <KNSelect data-testid="roll-grade-select" className="field" value={grade}
                  placeholder="Grade baru" onValueChange={setGrade} options={options("grade")} />
                <input data-testid="roll-grade-reason-input" className="field"
                  placeholder="Alasan (wajib) — mis. salah input grade saat inspeksi awal"
                  value={reason} onChange={(e) => setReason(e.target.value)} />
                <button type="button" data-testid="roll-grade-submit" className="primary-button"
                  disabled={busy || !grade || !reason.trim()} onClick={submitOverride}>
                  {busy ? "Menyimpan…" : "Simpan Grade"}
                </button>
              </div>
            </div>
          )}
        </div>
      </div>

    </FormModal>
  );
}
