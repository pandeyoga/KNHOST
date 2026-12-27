/**
 * SpecDetailPanel (FASE F · PS-12) — isi jendela spesifikasi dan langkahnya: ajukan, setujui (barang baru dibuat), lalu rilis
 * supaya boleh dijual, atau tolak. Dirender di dalam `DetailModal framed` (RndSpecsView).
 */
import { useCallback, useEffect, useState } from "react";
import MoneyInput from "@/components/MoneyInput";
import { colorText } from "../../components/OrderBrief";   // G1-A
import Button from "../../components/Button";
import ErrorNotice from "../../components/ErrorNotice";
import ResponsiveTable from "../../components/ResponsiveTable";
import StatusBadge from "../../components/StatusBadge";
import { askReason, REASON_MIN_LENGTH } from "../../services/confirmService";
import { formatCurrency, formatQty, formatDateTime } from "../../utils/formatters";
import { approveSpec, getSpec, rejectSpec, releaseProduct, submitSpec } from "./rndApi";
import { specOverride } from "./requiredTests";
import { Bagian, DaftarNilai, Isian, KakiPanel, RiwayatDaftar } from "../purchasing/daftarBagian";
import { errMsg, fabricLabel, lifecycleMeta, nadaPil, SAMPLE_STATUS_META, SPEC_STATUS_META } from "./rndMeta";
import { sampleTypesOf, typeLabel } from "./sampleTypeMeta";
import SpecFormModal from "./SpecFormModal";
import KodeSkuAcc, { bolehAccSku, skuKirimAcc } from "./KodeSkuAcc";
import { useEntityScope } from "../../context/EntityScopeContext";
import useDomainEnums from "../../hooks/useDomainEnums";
import { teksBaku } from "../../utils/decimalInput";

export default function SpecDetailPanel({ specId, currentUser, types = [], onClose,
                                         onChanged }) {
  const [spec, setSpec] = useState(null);
  const [err, setErr] = useState("");
  const { labelOf } = useDomainEnums();
  const [busy, setBusy] = useState(false);
  const [sku, setSku] = useState("");
  const [warnaSama, setWarnaSama] = useState(false);   // T-31 — ditegaskan orangnya
  const [name, setName] = useState("");
  const [price, setPrice] = useState("");
  const [ubah, setUbah] = useState(false);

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
      setPrice(teksBaku(d.target_price || ""));
      setErr("");
    } catch (e) { setErr(errMsg(e, "Spesifikasi belum bisa dimuat.")); }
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
    } catch (e) { setErr(errMsg(e, "Belum berhasil. Coba lagi.")); } finally { setBusy(false); }
  };

  if (!spec) {
    return (
      <div data-testid="spec-detail-panel" className="grid gap-2 p-2">
        {err ? <ErrorNotice message={err} onRetry={load} testId="spec-detail-error" /> : [0, 1, 2].map((i) => <div key={i} className="h-9 animate-pulse rounded-md bg-kn-neutral-soft" />)}
      </div>
    );
  }
  const meta = SPEC_STATUS_META[spec.status] || SPEC_STATUS_META.draft;
  const t = spec.target || {};
  const lahir = spec.product && lifecycleMeta(spec.product.lifecycle);
  const bisaAjukan = spec.status === "draft" && canSubmit;
  const bisaUbah = ["draft", "review"].includes(spec.status) && canSubmit;
  // Ronde sample yang sudah berjalan memakai warna dan desain ini, jadi keduanya tidak diubah lagi.
  const sampleBerjalan = (spec.samples || []).some((s) => !["draft", "cancelled"].includes(s.status));
  const bisaPutus = spec.status === "review" && canApprove;
  const bisaRilis = spec.status === "approved" && spec.lifecycle !== "produksi" && canRelease;

  async function tolak() {
    const alasan = await askReason({ title: `Tolak ${spec.number}?`, message: "Tulis yang perlu diperbaiki. Pembuatnya bisa membacanya.", confirmLabel: "Tolak spesifikasi", danger: true, reasonMinLength: REASON_MIN_LENGTH });
    if (alasan) act(() => rejectSpec(spec.id, alasan));
  }
  async function setujui() {
    const ov = await specOverride(spec.id, "Setujui spesifikasi");
    if (ov !== null) act(() => approveSpec(spec.id, { sku: skuKirimAcc(spec.kode_sku, sku), name, price: price || 0, note: "", override_reason: ov, warna_sama: warnaSama }));
  }
  async function rilis() {
    const ov = await specOverride(spec.id, "Rilis barang");
    if (ov !== null) act(() => releaseProduct(spec.id, "Sample sudah ACC & kontrak harga siap", "", ov));
  }

  return (
    <div data-testid="spec-detail-panel" className="grid gap-5 px-0.5">
      <header className="pr-12">
        <h3 className="flex flex-wrap items-center gap-2 text-fs-16 font-semibold">
          <span data-testid="spec-detail-number">{spec.number}</span>
          <span data-testid="spec-detail-status"><StatusBadge status={spec.status} tone={nadaPil(meta.cls)} label={meta.label} /></span>
        </h3>
        <p className="mt-0.5 text-fs-14 text-kn-text-2">{spec.title}</p>
      </header>
      {err && <ErrorNotice message={err} onDismiss={() => setErr("")} testId="spec-detail-error" />}

      <Bagian judul="Yang dituju">
        <DaftarNilai isi={[
          ["Jenis kain", fabricLabel(t.fabric_type)],
          ["Tahap bahan", t.stage && labelOf("stage", t.stage)],
          ["Gramasi", Number(t.gramasi) > 0 && `${formatQty(t.gramasi)} gsm`],
          ["Lebar", Number(t.lebar) > 0 && `${formatQty(t.lebar)} cm`],
          ["Warna", spec.color_target && <span className="inline-flex items-center gap-1.5">{spec.color_target.hex && <span className="inline-block h-3.5 w-3.5 rounded-full border border-kn-divider" style={{ background: spec.color_target.hex }} />}{colorText(spec.color_target)}</span>],
          ["Desain", spec.design_code && `${spec.design_code} v${spec.design_version || 1}`],
          ["Kain dasar", spec.base_fabric_name || "Tidak ada", "spec-detail-base-fabric"],
          ["Rencana sample", spec.sample_type_hint && typeLabel(spec.sample_type_hint, types)],
          ["Harga yang dituju", Number(spec.target_price) > 0 && formatCurrency(spec.target_price)],
          ["Tahap barang", lifecycleMeta(spec.lifecycle).label, "spec-detail-lifecycle"],
        ]} />
      </Bagian>

      {spec.product && (
        <Bagian judul="Barang yang dibuat" testId="spec-detail-product" kanan={spec.template_id && (
          <Button kecil testId="spec-open-catalog" onClick={() => { window.dispatchEvent(new CustomEvent("kn-open-catalog", { detail: { templateId: spec.template_id, productId: spec.product.id } })); onClose(); }}>Buka di katalog</Button>)}>
          <p className="text-fs-14"><b>{spec.product.sku}</b>, {spec.product.name}</p>
          <p className="text-fs-14 text-kn-text-2">{lahir.label}{lahir.sellable ? "" : ", belum boleh dipesan atau dijual"}</p>
        </Bagian>
      )}

      {(spec.samples || []).length > 0 && (
        <Bagian judul="Permintaan sample" testId="spec-detail-samples">
          <ResponsiveTable testId="spec-samples" what="sample" rows={spec.samples} rowKey="id" columns={[
            { key: "number", header: "Nomor", mobile: "title", render: (s) => <b>{s.number}</b> },
            { key: "jenis", header: "Jenis", mobile: "subtitle", render: (s) => sampleTypesOf(s).map((c) => typeLabel(c, types).split(" (")[0]).join(", ") },
            { key: "participants", header: "Pemasok", align: "right", render: (s) => (s.participants || []).length },
            { key: "rounds", header: "Ronde", align: "right", render: (s) => (s.rounds || []).length },
            { key: "status", header: "Status", mobile: "badge", render: (s) => { const sm = SAMPLE_STATUS_META[s.status] || SAMPLE_STATUS_META.draft; return <StatusBadge status={s.status} tone={nadaPil(sm.cls)} label={sm.label} />; } },
          ]} />
        </Bagian>
      )}

      {bisaPutus && canWrite && (
        <Bagian judul="Barang yang akan dibuat bila disetujui" testId="spec-approve-form">
          <div className="grid grid-cols-1 items-start gap-3 sm:grid-cols-3">
            {/* KODE (R-12) — induk berkode baru: kode otomatis; induk format lama: wajib diketik; tanpa induk: arahan */}
            <KodeSkuAcc kodeSku={spec.kode_sku} warnaSama={warnaSama} onWarnaSama={setWarnaSama} sku={sku} onSku={setSku} inputTestId="spec-approve-sku" testId="spec-approve-kode-sku" />
            <Isian label="Nama barang"><input className="field" data-testid="spec-approve-name" value={name} onChange={(e) => setName(e.target.value)} /></Isian>
            <Isian label="Harga jual"><MoneyInput className="field" testId="spec-approve-price" value={price} onChange={(v) => setPrice(v)} /></Isian>
          </div>
        </Bagian>
      )}

      <Bagian judul="Riwayat">
        <RiwayatDaftar testId="spec-detail-timeline" isi={(spec.timeline || []).slice().reverse().map((x) => ({ judul: x.label, catatan: x.note, oleh: x.actor, kapan: formatDateTime(x.at) }))} />
      </Bagian>

      {(bisaUbah || bisaPutus || bisaRilis) && (
        <KakiPanel>
          {bisaUbah && <Button testId="spec-edit-button" disabled={busy || !canWrite} title={writeBlockHint || undefined} onClick={() => setUbah(true)}>Ubah</Button>}
          {bisaPutus && <Button testId="spec-reject-button" disabled={busy || !canWrite} title={writeBlockHint || undefined} onClick={tolak}>Tolak</Button>}
          {bisaPutus && <Button jenis="utama" testId="spec-approve-button" disabled={busy || !canWrite || !bolehAccSku(spec.kode_sku, sku, warnaSama)} title={writeBlockHint || undefined} onClick={setujui}>Setujui dan buat barang</Button>}
          {bisaAjukan && <Button jenis="utama" testId="spec-submit-button" disabled={busy || !canWrite} title={writeBlockHint || undefined} onClick={() => act(() => submitSpec(spec.id))}>Ajukan persetujuan</Button>}
          {bisaRilis && <Button jenis="utama" testId="spec-release-button" disabled={busy || !canWrite} title={writeBlockHint || undefined} onClick={rilis}>Rilis supaya boleh dijual</Button>}
        </KakiPanel>
      )}
      {ubah && <SpecFormModal spec={spec} types={types} gantiVarian={spec.kode_sku?.warna_beda || spec.kode_sku?.warna_ragu} lockLinks={sampleBerjalan} templateName={spec.kode_sku?.induk_nama || ""}
        onClose={() => setUbah(false)} onSaved={() => { setUbah(false); load(); onChanged?.(); }} />}
    </div>
  );
}
