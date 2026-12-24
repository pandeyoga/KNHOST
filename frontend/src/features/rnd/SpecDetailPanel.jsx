/**
 * SpecDetailPanel (FASE F · PS-12) — detail spesifikasi + aksi alur:
 * ajukan → ACC (produk lahir) → rilis ke produksi (barang boleh dijual) — atau tolak.
 * Menampilkan permintaan sample turunannya supaya rantai R&D terlihat utuh.
 */
import { useCallback, useEffect, useState } from "react";
import MoneyInput from "@/components/MoneyInput";
import { colorText } from "../../components/OrderBrief";   // G1-A
import { CheckCircle2, FlaskConical, Rocket, Send, X, XCircle } from "lucide-react";
import { REASON_MIN_LENGTH } from "../../services/confirmService";
import { formatCurrency, formatQty, formatDateTime } from "../../utils/formatters";
import { approveSpec, getSpec, rejectSpec, releaseProduct, submitSpec } from "./rndApi";
import { specOverride } from "./requiredTests";
import { errMsg, fabricLabel, lifecycleMeta, SAMPLE_STATUS_META, SPEC_STATUS_META } from "./rndMeta";
import { sampleTypesOf, typeLabel } from "./sampleTypeMeta";
import KodeSkuAcc, { bolehAccSku, skuKirimAcc } from "./KodeSkuAcc";
import { useEntityScope } from "../../context/EntityScopeContext";
import useDomainEnums from "../../hooks/useDomainEnums";

export default function SpecDetailPanel({ specId, currentUser, types = [], onClose,
                                         onChanged }) {
  const [spec, setSpec] = useState(null);
  const [err, setErr] = useState("");
  const { labelOf } = useDomainEnums();
  const [busy, setBusy] = useState(false);
  const [sku, setSku] = useState("");
  const [name, setName] = useState("");
  const [price, setPrice] = useState("");
  const [reason, setReason] = useState("");

  const { canWrite, writeBlockHint } = useEntityScope();
  const canSubmit = (currentUser?.permissions?.rnd || []).includes('create');
  const canApprove = (currentUser?.permissions?.rnd || []).includes('assess');
  const canRelease = (currentUser?.permissions?.rnd || []).includes('decide');

  const load = useCallback(async () => {
    try {
      const d = await getSpec(specId);
      setSpec(d);
      setSku(d.sku_hint || "");
      setName(d.title || "");
      setPrice(String(d.target_price || ""));
      setErr("");
    } catch (e) { setErr(errMsg(e, "Gagal memuat spesifikasi.")); }
  }, [specId]);
  useEffect(() => { load(); }, [load]);

  const act = async (fn, okMsg) => {
    if (!canWrite) { setErr(writeBlockHint); return; }
    setBusy(true); setErr("");
    try {
      await fn();
      await load();
      onChanged?.();
      if (okMsg) setErr("");
    } catch (e) { setErr(errMsg(e, "Aksi gagal dijalankan.")); } finally { setBusy(false); }
  };

  const meta = SPEC_STATUS_META[spec?.status] || SPEC_STATUS_META.draft;
  const life = lifecycleMeta(spec?.lifecycle);

  return (
    // Fase 3 · P6 (L-03) — dulu panel ini memasang lapisan gelapnya sendiri DI DALAM `DetailModal` (dua lapisan,
    // dua jalur tutup). Kini hanya kartu; lapisan, Esc & klik latar milik `DetailModal` (RndSpecsView).
    <div data-testid="spec-detail-panel"
      className="mx-auto flex max-h-[94vh] w-full max-w-[880px] flex-col overflow-hidden rounded-xl bg-white shadow-2xl">
      <div className="flex min-h-0 flex-1 flex-col">
        <div className="flex items-center justify-between border-b border-kn-divider px-4 py-3">
          <div className="min-w-0">
            <h2 className="flex items-center gap-2 text-fs-14 font-bold">
              <FlaskConical size={16} className="text-kn-action" />
              <span data-testid="spec-detail-number">{spec?.number || "…"}</span>
              <span className={`status-pill ${meta.cls}`}
                data-testid="spec-detail-status">{meta.label}</span>
            </h2>
            <p className="truncate text-fs-12 text-kn-text-2">{spec?.title}</p>
          </div>
          <button className="icon-button" onClick={onClose} data-testid="spec-detail-close">
            <X size={18} />
          </button>
        </div>

        <div className="flex-1 space-y-3 overflow-y-auto p-4">
          {err && (
            <div className="rounded-lg bg-kn-danger-soft px-3 py-2 text-fs-12 text-kn-danger-text"
              data-testid="spec-detail-error">{err}</div>
          )}

          <div className="grid grid-cols-1 gap-2 md:grid-cols-4">
            <Box label="Tahap produk" value={life.label} tone={life.tone}
              testId="spec-detail-lifecycle" />
            {/* UAT 24 Okt (audit UI tahap 2) — G5-49: tahap bahan berlabel registri (dulu "finished" mentah); nilai
                kosong "—" (dulu "0 gsm · 0 cm" & "Rp 0"). */}
            <Box label="Jenis kain / tahap bahan"
              value={`${fabricLabel(spec?.target?.fabric_type) || "—"} · ${spec?.target?.stage ? labelOf("stage", spec.target.stage) : "—"}`} />
            <Box label="Gramasi / lebar"
              value={!(Number(spec?.target?.gramasi) > 0) && !(Number(spec?.target?.lebar) > 0) ? "—"
                : `${Number(spec?.target?.gramasi) > 0 ? `${formatQty(spec.target.gramasi)} gsm` : "gramasi —"} · ${Number(spec?.target?.lebar) > 0 ? `${formatQty(spec.target.lebar)} cm` : "lebar —"}`} />
            <Box label="Target harga" value={Number(spec?.target_price) > 0 ? formatCurrency(spec.target_price) : "—"} />
          </div>

          <div className="grid grid-cols-1 gap-2 md:grid-cols-4">
            <Box label="Warna target"
              value={colorText(spec?.color_target)}
              swatch={spec?.color_target?.hex} />
            <Box label="Desain / pattern"
              value={spec?.design_code ? `${spec.design_code} v${spec.design_version || 1}` : "—"} />
            <Box label="Rencana sample"
              value={spec?.sample_type_hint ? typeLabel(spec.sample_type_hint, types) : "—"} />
            <Box label="Kain dasar (master data)" testId="spec-detail-base-fabric"
              value={spec?.base_fabric_name || "Tidak ada"} />
          </div>

          {spec?.product && (
            <div className="rounded-lg border border-kn-divider p-3" data-testid="spec-detail-product">
              <p className="mb-1 text-fs-12 font-bold text-kn-text-2">
                Produk hasil persetujuan
              </p>
              <p className="text-fs-13 font-semibold">
                {spec.product.sku} — {spec.product.name}
              </p>
              <p className="text-fs-12" style={{ color: lifecycleMeta(spec.product.lifecycle).tone }}>
                Tahap: <b>{lifecycleMeta(spec.product.lifecycle).label}</b>
                {lifecycleMeta(spec.product.lifecycle).sellable
                  ? " — sudah boleh dipesan & dijual"
                  : " — BELUM boleh dipesan/dijual"}
              </p>
              {spec.template_id && <button data-testid="spec-open-catalog" className="secondary-button mt-3" onClick={() => { window.dispatchEvent(new CustomEvent('kn-open-catalog', { detail: { templateId: spec.template_id, productId: spec.product.id } })); onClose(); }}>Buka induk, varian & foto</button>}
            </div>
          )}

          {(spec?.samples || []).length > 0 && (
            <div className="rounded-lg border border-kn-divider" data-testid="spec-detail-samples">
              <p className="border-b border-kn-divider px-3 py-1.5 text-fs-12 font-bold text-kn-text-2">
                Permintaan sample dari spesifikasi ini
              </p>
              <div className="divide-y divide-kn-divider">
                {spec.samples.map((s) => {
                  const sm = SAMPLE_STATUS_META[s.status] || SAMPLE_STATUS_META.draft;
                  return (
                    <div key={s.id} className="flex items-center justify-between px-3 py-2">
                      <span className="text-fs-12 font-semibold">{s.number}</span>
                      <span className="text-fs-12 text-kn-text-2">
                        {/* FASE S — satu permintaan bisa menempuh beberapa jenis;
                            namanya dibaca dari master, bukan peta di layar. */}
                        {sampleTypesOf(s).map((c) => typeLabel(c, types)).join(" + ")
                          || "—"} ·
                        {" "}{(s.participants || []).length} supplier ·
                        {" "}{(s.rounds || []).length} round
                      </span>
                      <span className={`status-pill ${sm.cls}`}>{sm.label}</span>
                    </div>
                  );
                })}
              </div>
            </div>
          )}

          {spec?.status === "review" && canApprove && canWrite && (
            <div className="rounded-lg border border-kn-action bg-kn-action-soft p-3"
              data-testid="spec-approve-form">
              <p className="mb-2 text-fs-12 font-semibold text-kn-action">
                Setujui spesifikasi → produk baru akan lahir (belum boleh dijual)
              </p>
              <div className="grid grid-cols-1 gap-2 md:grid-cols-3">
                <div className="block">
                  {/* KODE (R-12) — induk berkode baru: kode otomatis; induk format lama: wajib diketik; tanpa induk: arahan */}
                  <KodeSkuAcc kodeSku={spec.kode_sku} sku={sku} onSku={setSku} inputTestId="spec-approve-sku" testId="spec-approve-kode-sku" />
                </div>
                <label className="block">
                  <span className="mb-1 block text-fs-12 font-semibold text-kn-text-2">Nama produk</span>
                  <input className="field" data-testid="spec-approve-name" value={name}
                    onChange={(e) => setName(e.target.value)} />
                </label>
                <label className="block">
                  <span className="mb-1 block text-fs-12 font-semibold text-kn-text-2">Harga jual (Rp)</span>
                  <MoneyInput className="field" testId="spec-approve-price" value={price}
                    onChange={(v) => setPrice(v)} />
                </label>
              </div>
            </div>
          )}

          {(spec?.timeline || []).length > 0 && (
            <div className="rounded-lg border border-kn-divider p-3" data-testid="spec-detail-timeline">
              <p className="mb-1.5 text-fs-12 font-bold text-kn-text-2">Riwayat</p>
              <ul className="space-y-1">
                {spec.timeline.slice().reverse().map((t, i) => (
                  <li key={i} className="text-fs-12 text-kn-neutral">
                    <b>{t.label}</b>
                    {t.actor ? ` · ${t.actor}` : ""}
                    {t.note ? ` — ${t.note}` : ""}
                    <span className="text-kn-text-2"> · {formatDateTime(t.at)}</span>
                  </li>
                ))}
              </ul>
            </div>
          )}
        </div>

        <div className="flex flex-wrap items-center justify-end gap-2 border-t border-kn-divider px-4 py-3">
          {spec?.status === "draft" && canSubmit && (
            <button className="primary-button" disabled={busy || !canWrite} title={writeBlockHint || undefined} data-testid="spec-submit-button"
              onClick={() => act(() => submitSpec(spec.id))}>
              <Send size={13} /> Ajukan untuk ACC
            </button>
          )}
          {spec?.status === "review" && canApprove && (
            <>
              <input className="field max-w-[220px]" placeholder="Alasan penolakan…" disabled={!canWrite || busy}
                data-testid="spec-reject-reason" value={reason}
                onChange={(e) => setReason(e.target.value)} />
              <button className="secondary-button" disabled={busy || !canWrite || reason.trim().length < REASON_MIN_LENGTH}
                title={writeBlockHint || (reason.trim().length < REASON_MIN_LENGTH ? `Alasan penolakan minimal ${REASON_MIN_LENGTH} huruf` : undefined)}
                data-testid="spec-reject-button"
                onClick={() => act(() => rejectSpec(spec.id, reason))}>
                <XCircle size={13} /> Tolak
              </button>
              <button className="primary-button" disabled={busy || !canWrite || !bolehAccSku(spec.kode_sku, sku)} title={writeBlockHint || undefined} data-testid="spec-approve-button"
                onClick={async () => {
                  const ov = await specOverride(spec.id, "ACC spesifikasi");
                  if (ov !== null) act(() => approveSpec(spec.id, { sku: skuKirimAcc(spec.kode_sku, sku), name, price: price || 0, note: "", override_reason: ov }));
                }}>
                <CheckCircle2 size={13} /> Setujui & buat produk
              </button>
            </>
          )}
          {spec?.status === "approved" && spec?.lifecycle !== "produksi" && canRelease && (
            <button className="primary-button" disabled={busy || !canWrite} title={writeBlockHint || undefined} data-testid="spec-release-button"
              onClick={async () => {
                const ov = await specOverride(spec.id, "Rilis produk");
                if (ov !== null) act(() => releaseProduct(spec.id, "Sample sudah ACC & kontrak harga siap", "", ov));
              }}>
              <Rocket size={13} /> Rilis ke produksi (boleh dijual)
            </button>
          )}
          <button className="secondary-button" data-testid="spec-detail-dismiss" onClick={onClose}>Tutup</button>
        </div>
      </div>
    </div>
  );
}

function Box({ label, value, tone = "#1C1C1E", swatch, testId }) {
  return (
    <div className="rounded-lg border border-kn-divider bg-kn-neutral-soft p-2" data-testid={testId}>
      <p className="text-fs-12 font-bold text-kn-text-2">{label}</p>
      <p className="flex items-center gap-1.5 text-fs-12 font-bold leading-tight"
        style={{ color: tone }}>
        {swatch && (
          <span className="inline-block h-3.5 w-3.5 rounded-full border border-kn-divider"
            style={{ background: swatch }} />
        )}
        {value}
      </p>
    </div>
  );
}
