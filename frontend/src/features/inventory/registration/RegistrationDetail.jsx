/**
 * PREP-B — rincian sesi pendaftaran awal (jendela di atas daftar sesi): status & pembekuan, progres per rak,
 * rekonsiliasi per produk×PT (data lama vs fisik, nilai biaya rata-rata K-OPN-02), pemetaan "produk belum dikenali",
 * dan persetujuan massal (per produk / seluruh sesi) oleh pemegang `inventory.approve_count`.
 */
import { useEffect, useState } from "react";
import Button from "../../../components/Button";
import DetailPopup from "../../../components/DetailPopup";
import ErrorNotice from "../../../components/ErrorNotice";
import LoadingLine from "../../../components/LoadingLine";
import ProductSelect from "../../../components/ProductSelect";
import QtyDual from "../../../components/QtyDual";
import ResponsiveTable from "../../../components/ResponsiveTable";
import { canCurrent } from "../../../config/roles";
import { askConfirm, askReason } from "../../../services/confirmService";
import { apiErrorText } from "../../../utils/apiError";
import { GROUP_RESULT, STATUS_LABEL, regApi } from "./registrationApi";
import StatusBadge from "../../../components/StatusBadge";   // FIX-8 — lencana baku
import { formatCurrency, formatDateTime, formatQty } from "../../../utils/formatters";   // FIX-8 (G-OUT-01) — waktu WIB
import { entityShortFromCtx } from "../../../utils/entityLabel";   // FIX-8 (UI-33) — PT pemilik, bukan id
import { useLive, useLoadTurn } from "../../../hooks/useLiveList";   // DS-T9 — data seketika
import { LIVE_TOPICS_REGISTRATION } from "../../wms/liveWmsTopics";
import { PrintRfidButton } from "../../rfid/PrintRfidDialog";   // Paket B — label RFID tag opname yang belum ditulis
import { CetakUlangButton } from "../../rfid/CetakUlangDialog";   // G1-B — centang roll lalu cetak ulang

export default function RegistrationDetailModal({ sessionId, onChanged, onClose = () => {} }) {
  const [s, setS] = useState(null);
  const [rec, setRec] = useState(null);
  const [err, setErr] = useState("");
  const [msg, setMsg] = useState("");
  const [busy, setBusy] = useState(false);
  const approver = canCurrent("inventory", "approve_count");
  // FIX-3a (keputusan koordinator) — persetujuan dua langkah: gudang menyetujui HITUNGAN, Finance menyetujui NILAI &
  // JURNAL (izin `inventory.approve_value`, orang berbeda). `approval_step` dari server: count | finance | single.
  const valueApprover = canCurrent("inventory", "approve_value");

  // DS-T9 — `{quiet}` (sinyal seketika sesi INI: HP web /api/registration, C5 /api/handheld, disaring `ids`): progres
  // rak & rekonsiliasi diganti diam; galat/pesan aksi yang tampil tidak dihapus, gagal diam tidak menampilkan galat.
  // Pemilih produk baris "belum dikenali" ber-kunci id baris → isiannya tidak ter-reset. Aksi selalu memuat ulang
  // sesudahnya (giliran baru membuang jawaban diam yang lebih lama).
  const loadTurn = useLoadTurn();
  const load = async (opts) => {
    const turn = loadTurn(opts);
    try {
      const d = await regApi.get(sessionId);
      if (!turn.current()) return;
      setS(d);
      const r = ["pending_approval", "approved", "approved_with_exceptions"].includes(d.status) ? await regApi.reconcile(sessionId) : null;
      if (!turn.current()) return;
      setRec(r);
      if (!turn.quiet) setErr("");
    } catch (e) { if (turn.current() && !turn.quiet) setErr(apiErrorText(e, "Sesi ini gagal dimuat.")); } finally { turn.end(); }
  };
  useEffect(() => { load(); }, [sessionId]);   // eslint-disable-line react-hooks/exhaustive-deps
  useLive(LIVE_TOPICS_REGISTRATION.detail, (o) => load(o), { ids: [sessionId], anyEntity: true });

  const act = async (fn, ok) => {
    setBusy(true); setMsg("");
    try { const out = await fn(); setMsg(typeof ok === "function" ? ok(out) : ok); await load(); onChanged?.(); } catch (e) { setErr(apiErrorText(e, "Belum berhasil. Coba lagi.")); }
    setBusy(false);
  };

  const start = async () => {
    if (await askConfirm({ title: "Mulai dan bekukan area ini?", message: `Roll yang keluar dari atau masuk ke ${s.freeze?.label || "cakupan"} ditolak sampai sesi ini disetujui atau ditolak (${s.freeze_mode_label}).`, confirmLabel: "Mulai" }))
      act(() => regApi.start(sessionId), "Sesi berjalan dan areanya dibekukan. Tim gudang bisa mulai mendaftar di HP.");
  };
  const submit = async () => {
    const p = s.progress || {};
    const warn = p.racks_done < p.racks_total ? ` ${p.racks_total - p.racks_done} rak belum ditandai selesai.` : "";
    if (await askConfirm({ title: "Ajukan persetujuan?", message: `${p.lines} roll terdaftar.${warn} Biaya rata-rata dibekukan saat diajukan.`, confirmLabel: "Ajukan" }))
      act(() => regApi.submit(sessionId), "Sesi diajukan dan menunggu persetujuan.");
  };
  const approveCount = async () => {
    const reason = await askReason({ title: "Setujui hitungan sesi ini?", confirmLabel: "Setujui hitungan", reasonMinLength: 5,
      message: "Langkah 1 dari 2: hitungannya dikunci dan diteruskan ke Finance. Stok dan jurnal belum berubah." });
    if (!reason) return;
    act(() => regApi.approveCount(sessionId, reason.trim()), "Hitungan disetujui. Menunggu Finance menyetujui nilai dan jurnalnya.");
  };
  const approve = async (groupKeys, acceptExceptions = false) => {
    const groups = (rec?.groups || []).filter((g) => !groupKeys.length || groupKeys.includes(g.key));
    const noCost = groups.filter((g) => g.new > 0 && g.unit_cost !== undefined && !(g.unit_cost > 0) && !g.result);
    const reason = await askReason({ title: groupKeys.length ? "Setujui barang ini?" : "Setujui seluruh sesi?", confirmLabel: "Setujui",
      message: "Roll baru dan labelnya dibuat, roll lama yang cocok dipakai lagi, roll lama yang tidak terdaftar dihapus, dan selisihnya dijurnal per barang." });
    if (!reason) return;
    let zero = "";
    if (noCost.length) {
      zero = await askReason({ title: "Alasan biaya nol", message: `${noCost.map((g) => g.sku).join(", ")}: belum ada biaya rata-ratanya.` });
      if (!zero) return;
    }
    act(() => regApi.approve(sessionId, { group_keys: groupKeys, reason, zero_cost_reason: zero, accept_exceptions: acceptExceptions }),
      (out) => (out.complete ? "Sesi selesai dan pembekuannya dilepas." : "Sebagian sudah diterapkan. Lihat catatan per barang."));
  };
  const giveBack = async () => {
    const r = await askReason({ title: "Kembalikan ke petugas?", message: "Sesi berjalan lagi untuk diperbaiki. Areanya tetap dibekukan." });
    if (r) act(() => regApi.giveBack(sessionId, r), "Sesi dikembalikan ke petugas.");
  };
  const reject = async () => {
    const r = await askReason({ title: "Tolak sesi?", message: "Stok tidak berubah, semua roll yang didaftarkan dibatalkan, dan pembekuannya dilepas.", danger: true, confirmLabel: "Tolak" });
    if (r) act(() => regApi.reject(sessionId, r), "Sesi ditolak dan pembekuannya dilepas.");
  };
  const mapLine = (lid, product) => act(() => regApi.patchLine(sessionId, lid, { product_id: product.id }), `Barangnya dicatat sebagai ${product.name || product.sku}.`);
  const toggleRack = (rackId, done) => act(() => regApi.rack(sessionId, rackId, done), done ? "Rak ditandai selesai." : "Tanda selesai dicabut.");

  if (!s) {
    return (
      <DetailPopup open onClose={onClose} title="Pendaftaran awal" testId="reg-jendela" maxWidth="max-w-5xl">
        {err ? <ErrorNotice message={err} onRetry={load} testId="reg-detail-error" /> : <LoadingLine text="Memuat sesi…" />}
      </DetailPopup>
    );
  }
  const p = s.progress || {};
  const hasException = (rec?.groups || []).some((g) => g.result?.status === "exception");
  // FIX-3a — langkah persetujuan dari server; sesi lama / setelan mati → satu langkah (perilaku lama).
  const step = s.status === "pending_approval" ? (s.approval_step || "single") : "";
  const canApplyNow = s.status === "pending_approval" && ((step === "single" && approver) || (step === "finance" && valueApprover));
  const selesai = ["approved", "approved_with_exceptions"].includes(s.status);
  const tombol = [
    approver && ["draft", "running", "pending_approval"].includes(s.status) && !Object.keys(s.registration?.groups || {}).length
      && <Button key="tolak" jenis="bahaya" disabled={busy} onClick={reject} testId="reg-reject">Tolak</Button>,
    (approver || (valueApprover && step === "finance")) && s.status === "pending_approval"
      && <Button key="kembali" disabled={busy} onClick={giveBack} testId="reg-return">Kembalikan ke petugas</Button>,
    canApplyNow && hasException && <Button key="exc" disabled={busy} onClick={() => approve([], true)} testId="reg-accept-exc">Terima apa adanya dan selesaikan</Button>,
    s.status === "draft" && <Button key="mulai" jenis="utama" sibuk={busy} onClick={start} testId="reg-start">Mulai dan bekukan</Button>,
    s.status === "running" && <Button key="ajukan" jenis="utama" sibuk={busy} onClick={submit} testId="reg-submit">Ajukan persetujuan</Button>,
    approver && step === "count" && <Button key="hitungan" jenis="utama" sibuk={busy} onClick={approveCount} testId="reg-approve-count">Setujui hitungan</Button>,
    canApplyNow && <Button key="semua" jenis="utama" sibuk={busy} onClick={() => approve([])} testId="reg-approve-all">{step === "finance" ? "Setujui nilai dan jurnal" : "Setujui semua"}</Button>,
  ].filter(Boolean);
  return (
    <DetailPopup open onClose={onClose} testId="reg-jendela" maxWidth="max-w-5xl" title={s.number || s.name}
      subtitle={[s.number && s.name, s.warehouse_name, (s.registration?.node_labels || []).join(", ")].filter(Boolean).join(", ")}
      badges={<StatusBadge status={s.status} domain="registration" label={STATUS_LABEL[s.status] || s.status_label} testId="reg-detail-status" />}
      footer={tombol.length ? tombol : null}>
      <div className="grid gap-5 text-fs-14" data-testid="reg-detail">
        <ErrorNotice message={err} onDismiss={() => setErr("")} testId="reg-detail-error" />
        {msg && <p className="font-semibold text-kn-success-text" data-testid="reg-msg">{msg}</p>}
        <div className="grid gap-1">
          <p className={s.freeze?.active ? "text-kn-danger-text" : "text-kn-text-2"} data-testid="reg-freeze">
            {s.freeze?.active ? `Barang di ${s.freeze.label} tidak bisa dipindah atau dikirim sejak ${formatDateTime(s.freeze.since)}.` : "Barang di area ini tetap bisa dipindah dan dikirim."}</p>
          {s.registration?.verified_at && <p className="text-kn-success-text" data-testid="reg-verified">Area ini selesai didaftarkan {formatDateTime(s.registration.verified_at)}.</p>}
          {step === "count" && <p data-testid="reg-step-count">Langkah 1 dari 2: gudang menyetujui hitungannya. Sesudah itu Finance menyetujui nilai dan jurnalnya.</p>}
          {step === "finance" && <p data-testid="reg-step-finance">Langkah 2 dari 2: hitungan sudah disetujui {s.registration?.count_approval?.by || "gudang"}. Finance menyetujui nilai dan jurnalnya, oleh orang yang berbeda.</p>}
        </div>

        <section className="grid gap-2" data-testid="reg-progress">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h4 className="font-bold">Kemajuan per rak</h4>
            <span className="flex flex-wrap items-center gap-2">
              {selesai && p.pending_write > 0 && (
                <PrintRfidButton source={`reg:${s.id}`} label={`Cetak label RFID (${p.pending_write} belum ditulis)`}
                  testId="reg-print-rfid" title={`Cetak label RFID opname ${s.number || ""}`.trim()} />)}
              {selesai && <CetakUlangButton source={`reg:${s.id}`} testId="reg-cetak-ulang" />}
            </span>
          </div>
          <p className="text-kn-text-2">{[`${p.racks_done} dari ${p.racks_total} rak selesai`, `${formatQty(p.lines)} roll terdaftar`, p.unmapped > 0 && `${p.unmapped} belum dikenali`,
            p.unverified_length > 0 && `${p.unverified_length} panjangnya belum pasti`].filter(Boolean).join(", ")}</p>
          <ResponsiveTable testId="reg-racks" rows={p.racks || []} rowKey="rack_id" rowTestId={(r) => `reg-rack-${r.rack_id}`} empty="Belum ada rak di cakupan ini."
            columns={[
              { key: "rack", header: "Rak", mobile: "title", render: (r) => <b>{r.rack}</b> },
              { key: "zone", header: "Zona", mobile: "subtitle" },
              { key: "bins", header: "Tempat", align: "right" },
              { key: "lines", header: "Roll terdaftar", align: "right", mobile: "amount" },
              { key: "done", header: "Selesai", render: (r) => (s.status === "running"
                ? <label className="inline-flex min-h-[32px] items-center gap-2"><input type="checkbox" aria-label={`Rak ${r.rack} selesai`} checked={r.done} disabled={busy}
                  onChange={(e) => toggleRack(r.rack_id, e.target.checked)} data-testid={`reg-rack-done-${r.rack_id}`} />{r.done ? "Selesai" : "Belum"}</label>
                : r.done ? "Selesai" : "Belum") },
            ]} />
        </section>

        {rec && (
          <section className="grid gap-2" data-testid="reg-reconcile">
            <h4 className="font-bold">Data lama dibanding barang yang ada</h4>
            <p className="text-kn-text-2">{[`${formatQty(rec.totals.reused_rolls)} roll lama dipakai lagi`, `${formatQty(rec.totals.new_rolls)} roll baru`, `${formatQty(rec.totals.missing_rolls)} hilang`,
              `selisih nilai ${formatCurrency(rec.totals.value_net)}`].join(", ")}</p>
            <ResponsiveTable testId="reg-groups" rows={rec.groups} rowKey="key" rowTestId={(g) => `reg-group-${g.product_id}`} cardFields={8}
              actions={canApplyNow || rec.groups.some((g) => g.result) ? (g) => (g.result
                ? <span className="font-semibold" data-testid={`reg-group-result-${g.product_id}`}>{GROUP_RESULT[g.result.status] || "Sudah diputus"}</span>
                : canApplyNow ? <Button kecil disabled={busy} onClick={() => approve([g.key])} testId={`reg-approve-${g.product_id}`}>Setujui</Button> : null) : undefined}
              columns={[
                { key: "product_name", header: "Barang", mobile: "title", wrap: true, lebar: 240, render: (g) => (
                  <span title={g.sku}>{g.product_name || g.sku}<span className="block text-fs-12 text-kn-text-2">{[g.sku, g.owner_entity_id && entityShortFromCtx(g.owner_entity_id)].filter(Boolean).join(", ")}</span>
                    {(g.notes || []).map((n) => <span key={n} className="block text-fs-12 text-kn-warning-text">{n}</span>)}
                    {(g.result?.exceptions || []).map((x) => <span key={x.line_id || x.roll_id} className="block text-fs-12 text-kn-danger-text">{x.epc || x.roll_no}: {x.message}</span>)}</span>) },
                { key: "old", header: "Data lama", align: "right", render: (g) => <QtyDual rolls={g.old_rolls} measure={g.old_qty} unit={g.unit} /> },
                { key: "registered", header: "Terdaftar", align: "right", render: (g) => <><QtyDual rolls={g.registered_rolls} measure={g.registered_qty} unit={g.unit} />
                  {g.unverified_length ? <span className="block text-fs-12 text-kn-warning-text">{g.unverified_length} panjangnya belum pasti</span> : null}</> },
                { key: "reuse", header: "Cocok", align: "right" },
                { key: "new", header: "Baru", align: "right" },
                { key: "missing_rolls", header: "Hilang", align: "right" },
                { key: "value_net", header: "Selisih nilai", align: "right", mobile: "amount", render: (g) => <span title={g.unit_cost !== undefined ? `Biaya rata-rata ${formatCurrency(g.unit_cost)}` : undefined}>{formatCurrency(g.value_net)}</span> },
              ]} />
            {rec.unmapped.length > 0 && (
              <div className="grid gap-2" data-testid="reg-unmapped">
                <h4 className="font-bold text-kn-warning-text">{rec.unmapped.length} roll barangnya belum dikenali. Pilih barangnya sebelum seluruh sesi disetujui.</h4>
                {rec.unmapped.map((u) => (
                  <div key={u.id} className="grid grid-cols-1 gap-2 border-b border-kn-divider pb-2 sm:grid-cols-[1fr_260px] sm:items-center" data-testid={`reg-unmapped-${u.id}`}>
                    <span>Rak {u.bin_code}, <QtyDual measure={u.qty} unit={u.unit} />, {u.note}{u.has_photo ? ", ada foto" : ""}</span>
                    {approver && s.status === "pending_approval" && step !== "finance"
                      ? <ProductSelect onSelect={(prod) => mapLine(u.id, prod)} label="Pilih barangnya" triggerTestId={`reg-map-${u.id}`} />
                      : <span className="text-kn-text-2">Dipilih oleh penyetuju</span>}
                  </div>
                ))}
              </div>
            )}
          </section>
        )}
      </div>
    </DetailPopup>
  );
}
