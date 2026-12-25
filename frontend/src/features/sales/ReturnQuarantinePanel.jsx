/** R2/R3/R4 — Panel karantina roll retur.
 *  R2: roll retur masuk karantina; manager release ke stok (available) atau scrap (damaged).
 *  R3: tampilkan KEPEMILIKAN (owner entity) vs LOKASI (warehouse) terpisah (SSOT);
 *      REGRADE grade final A/B/C saat release; dan aksi TRANSFER KEPEMILIKAN lintas-PT
 *      (GL-safe inter-entity) untuk roll yang sudah 'available'.
 *  R4: teruskan barang cacat ke SUPPLIER (buat Retur Beli tertaut) — hormati kebijakan impor. */
import { useState, useEffect, useCallback } from "react";
import axios, { API } from "../../services/apiClient";
import { canCurrent } from "../../config/roles";
import { ShieldAlert, ArrowLeftRight, Store, RotateCcw } from "lucide-react";
import Button from "../../components/Button";
import ErrorNotice from "../../components/ErrorNotice";
import OkNotice from "../../components/OkNotice";
import ResponsiveTable from "../../components/ResponsiveTable";
import StatusBadge from "../../components/StatusBadge";
import { Kotak } from "../../components/Kotak";
import { apiErrorText } from "../../utils/apiError";
import { fmtDateTime, fmtNum } from "./ReturnShared";
import KNSelect from "../../components/KNSelect";
import FormModal from "../../components/FormModal";
import useDomainEnums from "../../hooks/useDomainEnums";
import { isQc2 } from "./returns/qc2Labels";
import { formatCurrency, formatQty } from "../../utils/formatters";

// Fase A · PS-09/R7 — daftar grade DIAMBIL dari registry (`/api/enums`), bukan
// konstanta lokal; A/B/C lama sudah tidak sah (enum resmi: A|A1|A2|B|BS).

export default function ReturnQuarantinePanel({ ret, canApprove, onReleased, onNavigate }) {
  const { options: enumOptions } = useDomainEnums();
  const bisaLepas = canApprove && !isQc2(ret);   // G6-C — alur dua tahap: grade & nasib roll diputus di panel Nasib barang
  const gradeOptions = enumOptions("grade");
  const [rolls, setRolls] = useState([]);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [decisionMap, setDecisionMap] = useState({});   // roll_id -> {scrap, grade}
  const [entities, setEntities] = useState([]);
  const [xferRoll, setXferRoll] = useState(null);        // roll object being transferred
  const [xferDest, setXferDest] = useState("");
  const [xferBusy, setXferBusy] = useState(false);
  const [msg, setMsg] = useState(null);
  const [err, setErr] = useState(null);
  // R4 — teruskan ke supplier (retur beli)
  const [suppliers, setSuppliers] = useState([]);
  const [linkedPR, setLinkedPR] = useState(ret.linked_purchase_return_number || "");
  const [showSupRet, setShowSupRet] = useState(false);
  const [supRetSupplier, setSupRetSupplier] = useState("");
  const [supRetBusy, setSupRetBusy] = useState(false);
  // R5.4b — reversal write-off (un-scrap): kembalikan roll damaged ke stok
  const [unscrapRoll, setUnscrapRoll] = useState(null);
  const [unscrapReason, setUnscrapReason] = useState("");
  const [unscrapBusy, setUnscrapBusy] = useState(false);
  // Kaki perjalanan lama (sebelum L08 LN-081) tetap ditampilkan sebagai riwayat, tanpa tombol pindah.
  const legs = ret.relocation_legs || [];

  const load = useCallback(async () => {
    setLoading(true);
    try {
      const res = await axios.get(`${API}/sales-returns/${ret.id}/quarantine`);
      const list = Array.isArray(res.data) ? res.data : [];
      setRolls(list);
      // inisialisasi keputusan release: grade = grade roll saat ini, scrap=false
      setDecisionMap((prev) => {
        const next = { ...prev };
        list.forEach((r) => {
          if (r.status === "quarantine" && !r.intake_pending_valuation && !next[r.id]) next[r.id] = { scrap: false, grade: r.grade || "A" };
        });
        return next;
      });
    } catch { setRolls([]); } finally { setLoading(false); }
  }, [ret.id]);

  useEffect(() => { load(); }, [load]);

  // R3 — daftar entitas untuk transfer kepemilikan; R4 — daftar supplier untuk retur beli
  useEffect(() => {
    let active = true;
    (async () => {
      try {
        const [eRes, sRes] = await Promise.all([
          axios.get(`${API}/entities`).catch(() => ({ data: [] })),
          // Pelatihan 18 Nov (A3): daftar supplier hanya untuk pemegang `supplier.view` — Sales membuka panel ini dan dulu
          // mendapat 403 di setiap muat. Tanpa izin = pilihan "Otomatis per roll" saja (server tetap menegakkan).
          canCurrent("supplier", "view") ? axios.get(`${API}/suppliers`).catch(() => ({ data: [] })) : { data: [] },
        ]);
        if (!active) return;
        setEntities(Array.isArray(eRes.data) ? eRes.data : (eRes.data?.items || []));
        setSuppliers(Array.isArray(sRes.data) ? sRes.data : (sRes.data?.items || []));
      } catch { /* noop */ }
    })();
    return () => { active = false; };
  }, []);

  // FIX-6 (D5) — roll yang baru DIPINDAI diterima sudah masuk karantina retur, tetapi nilainya baru ditetapkan saat
  // penyelesaian: belum bisa di-release / diteruskan ke supplier.
  const pending = rolls.filter((r) => r.status === "quarantine" && !r.intake_pending_valuation);
  // R4 — roll kandidat untuk diteruskan ke supplier (masih dimiliki KN & belum diretur)
  const supplierCandidates = rolls.filter((r) => ["quarantine", "available"].includes(r.status) && !r.intake_pending_valuation);
  const setDec = (id, patch) => setDecisionMap((m) => ({ ...m, [id]: { ...m[id], ...patch } }));

  async function submitSupplierReturn() {
    setSupRetBusy(true); setErr(null);
    try {
      const body = { notes: "Barang cacat dari retur jual" };
      if (supRetSupplier) body.supplier_id = supRetSupplier;
      const res = await axios.post(`${API}/sales-returns/${ret.id}/create-purchase-return`, body);
      setLinkedPR(res.data?.number || "");
      const parts = (res.data?.split_purchase_returns || []).map((p) => `${p.number} ke ${p.supplier_name}${p.po_number ? ` (${p.po_number})` : ""}`);
      setMsg(`Retur beli dibuat sesuai asal roll: ${parts.join("; ") || res.data?.number || ""}. Lanjutkan di menu Retur Beli.`);
      setShowSupRet(false);
      await load();
      onReleased && onReleased();
    } catch (e) {
      setErr(apiErrorText(e, "Retur beli gagal dibuat."));
    } finally { setSupRetBusy(false); }
  }

  async function release() {
    setBusy(true); setErr(null);
    try {
      const decisions = pending.map((r) => {
        const d = decisionMap[r.id] || {};
        return { roll_id: r.id, action: d.scrap ? "scrap" : "release", grade: d.grade || r.grade || "A" };
      });
      const res = await axios.post(`${API}/sales-returns/${ret.id}/quarantine/release`, { decisions, notes: "" });
      const sum = res.data?._release_summary || {};
      const woTxt = sum.writeoff_total ? `, nilai yang dihapus ${formatCurrency(sum.writeoff_total)}` : "";
      setMsg(`Selesai: ${sum.released || 0} roll masuk stok, ${sum.scrapped || 0} roll rusak, ${sum.regraded || 0} roll ganti grade${woTxt}.`);
      await load();
      onReleased && onReleased();
    } catch (e) {
      setErr(apiErrorText(e, "Roll gagal dilepas dari karantina."));
    } finally { setBusy(false); }
  }

  function openTransfer(roll) {
    setXferRoll(roll);
    const other = entities.find((e) => e.id !== roll.owner_entity_id);
    setXferDest(other ? other.id : "");
    setErr(null);
  }

  async function submitTransfer() {
    if (!xferRoll || !xferDest) return;
    setXferBusy(true); setErr(null);
    try {
      const res = await axios.post(
        `${API}/sales-returns/${ret.id}/rolls/${xferRoll.id}/transfer-ownership`,
        { dest_entity_id: xferDest, notes: "Transfer kepemilikan roll retur" });
      const je = res.data?.je || {};
      const destName = entities.find((e) => e.id === xferDest)?.short_name || xferDest;
      setMsg(`Kepemilikan roll dipindah ke ${destName}.${je.posted ? " Jurnal antar-PT sudah tercatat." : ""}`);
      setXferRoll(null); setXferDest("");
      await load();
      onReleased && onReleased();
    } catch (e) {
      setErr(apiErrorText(e, "Kepemilikan roll gagal dipindah."));
    } finally { setXferBusy(false); }
  }

  // R5.4b — batalkan write-off (un-scrap): roll damaged → available + balik jurnal write-off.
  async function submitUnscrap() {
    if (!unscrapRoll || !unscrapReason.trim()) return;
    setUnscrapBusy(true); setErr(null);
    try {
      const res = await axios.post(`${API}/sales-returns/${ret.id}/reverse-writeoff`,
        { roll_ids: [unscrapRoll.id], reason: unscrapReason.trim() });
      const sum = res.data?._writeoff_reversal_summary || {};
      setMsg(`Penghapusan nilai dibatalkan. ${sum.rolls || 1} roll kembali ke stok dan jurnalnya dibalik.`);
      setUnscrapRoll(null); setUnscrapReason("");
      await load();
      onReleased && onReleased();
    } catch (e) {
      setErr(apiErrorText(e, "Penghapusan nilai gagal dibatalkan."));
    } finally { setUnscrapBusy(false); }
  }

  if (!loading && rolls.length === 0) return null;

  // E9.3 — barang yang berasal dari PEMBELIAN INTERNAL tidak boleh dikembalikan lewat
  // pindah kepemilikan harga pokok: jalur itu tidak memperbarui jumlah yang sudah
  // diretur pada transaksi asal, tidak membalik PPN, dan tidak memperbarui eliminasi
  // margin. Tombolnya diganti tuntunan ke Retur Antar-PT (satu jalan untuk satu peristiwa).
  const canTransfer = (r) => canApprove && r.status === "available"
    && entities.length > 1 && !r.ownership_transfer_blocked;

  const isQ = (r) => r.status === "quarantine" && !r.intake_pending_valuation;
  const bisaBatalHapus = (r) => canApprove && r.status === "damaged" && r.writeoff_je_number && !r.writeoff_reversed;
  const KOLOM = [
    { key: "roll", header: "Roll", mobile: "title", render: (r) => <b>{r.roll_no}</b> },
    { key: "produk", header: "Barang", mobile: "subtitle", render: (r) => (
      <span title={r.product_name || r.product_id}>{r.product_name || r.product_id}
        {r.landed_included && <span data-testid={`roll-cost-basis-${r.id}`} className="block text-fs-12 font-normal text-kn-text-2"
          title={r.unit_cost === undefined ? undefined : `Nilai ${formatCurrency(r.unit_cost)} per satuan: harga dasar ${formatCurrency(r.base_unit_cost)} ditambah biaya masuk ${formatCurrency(r.landed_per_unit)}.`}>nilai termasuk biaya masuk</span>}
      </span>
    ) },
    { key: "panjang", header: "Panjang", align: "right", mobile: "amount", render: (r) => `${fmtNum(r.length_remaining ?? r.length)} ${r.unit || "m"}` },
    { key: "pemilik", header: "Pemilik", render: (r) => <span data-testid={`roll-owner-${r.id}`}>{r.owner_entity_name || r.owner_entity_id || "-"}</span> },
    { key: "lokasi", header: "Lokasi", render: (r) => <span data-testid={`roll-location-${r.id}`}>{r.warehouse_name || r.warehouse_id || "-"}</span> },
    { key: "grade", header: "Grade", priority: 1, render: (r) => (isQ(r) && bisaLepas ? (
      <KNSelect data-testid={`regrade-${r.id}`} className="field" style={{ minWidth: 96 }} aria-label={`Grade roll ${r.roll_no}`}
        value={(decisionMap[r.id] || {}).grade || r.grade || "A"} onValueChange={(v) => setDec(r.id, { grade: v })} options={gradeOptions} />
    ) : <span data-testid={`roll-grade-${r.id}`}>{r.grade || "A"}{r.regraded_from ? ` (dari ${r.regraded_from})` : ""}</span>) },
    { key: "status", header: "Status", mobile: "badge", wrap: true, render: (r) => (
      <span>
        <StatusBadge status={r.status} domain="roll" />
        {r.intake_pending_valuation && <span className="mt-0.5 block text-fs-12 font-normal text-kn-warning-text" data-testid={`roll-intake-pending-${r.id}`}>diterima gudang, dinilai saat penyelesaian</span>}
        {r.writeoff_je_number && <span className="mt-0.5 block text-fs-12 font-normal text-kn-danger-text">
          <span data-testid={`writeoff-badge-${r.id}`}>nilai dihapus, jurnal {r.writeoff_je_number}</span>
          {r.writeoff_amount != null && <span data-testid={`writeoff-amt-${r.id}`}> {formatCurrency(r.writeoff_amount)}</span>}</span>}
        {r.writeoff_reversed && <span className="mt-0.5 block text-fs-12 font-normal text-kn-success-text" data-testid={`unscrap-badge-${r.id}`}>
          penghapusan dibatalkan{r.writeoff_reversal_je_number ? `, jurnal balik ${r.writeoff_reversal_je_number}` : ""}</span>}
      </span>
    ) },
  ];
  const aksiRoll = (r) => (
    <div className="flex flex-wrap items-center justify-end gap-2">
      {isQ(r) && bisaLepas && (
        <label className="inline-flex min-h-touch items-center gap-1.5 text-fs-13">
          <input type="checkbox" data-testid={`quarantine-scrap-${r.id}`} checked={!!(decisionMap[r.id] || {}).scrap}
            onChange={(e) => setDec(r.id, { scrap: e.target.checked })} /> Rusak
        </label>
      )}
      {canTransfer(r) && <Button jenis="teks" kecil testId={`transfer-ownership-${r.id}`} onClick={() => openTransfer(r)}>Pindah kepemilikan</Button>}
      {r.ownership_transfer_blocked && r.status === "available" && (
        <span data-testid={`interco-return-hint-${r.id}`} className="block max-w-[260px] whitespace-normal text-left text-fs-12 text-kn-text-2">
          Asal pembelian internal {r.interco_origin?.number || ""}{r.interco_origin?.seller_entity_name ? ` dari ${r.interco_origin.seller_entity_name}` : ""}.
          {" "}Kembalikan lewat Retur antar-PT supaya PPN, utang antar-PT, dan laba internalnya ikut dibalik.
          <Button jenis="teks" kecil testId={`goto-interco-return-${r.id}`} onClick={() => onNavigate?.("interco-transactions")}>Buka retur antar-PT</Button>
        </span>
      )}
      {bisaBatalHapus(r) && <Button jenis="teks" kecil testId={`unscrap-btn-${r.id}`}
        onClick={() => { setUnscrapReason(""); setErr(null); setUnscrapRoll(r); }}>Batalkan penghapusan nilai</Button>}
    </div>
  );
  const adaAksi = canApprove && rolls.some((r) => (isQ(r) && bisaLepas) || canTransfer(r) || (r.ownership_transfer_blocked && r.status === "available") || bisaBatalHapus(r));

  return (
    <Kotak testId="quarantine-panel" ikon={ShieldAlert} judul="Roll retur di karantina" kelasIsi="space-y-3"
      kanan={linkedPR ? <span data-testid="linked-purchase-return" className="text-fs-13">Retur beli: <b>{linkedPR}</b></span>
        : (canApprove && supplierCandidates.length > 0 && !isQc2(ret) && (   // RQC-FIX Minor 3 — qc2: Klaim Pemasok
          <Button kecil testId="create-supplier-return-btn" onClick={() => { setErr(null); setShowSupRet(true); }}>Teruskan ke supplier</Button>
        ))}>
      <OkNotice message={msg} onDismiss={() => setMsg(null)} testId="quarantine-msg" />
      <ErrorNotice message={err} onDismiss={() => setErr(null)} testId="quarantine-err" />

      {/* RETUR MULTI-LEG — kaki perjalanan fisik terjahit ke dokumen retur */}
      <div className="text-fs-13" data-testid="return-relocate-block">
        {legs.length > 0 && (
          <ul className="mb-1 divide-y divide-kn-divider" data-testid="return-legs">
            {legs.map((l, i) => (
              <li key={l.id || i} className="py-1" data-testid={`return-leg-${i}`}>
                {(l.from_warehouses || []).join(", ")} ke <b>{l.to_warehouse_name}</b>, {l.roll_count} roll ({formatQty(l.qty)})
                <span className="block text-fs-12 text-kn-text-2">{fmtDateTime(l.at)}, {l.by}{l.note ? `. ${l.note}` : ""}</span>
              </li>
            ))}
          </ul>
        )}
        <p className="text-kn-text-2" data-testid="return-relocate-note">
          Pindah gudang sebelum penyelesaian: pindai Kirim lalu Tiba di panel Perjalanan retur. Sesudah roll masuk stok: pakai Transfer Gudang.
        </p>
      </div>

      <ResponsiveTable testId="quarantine-table" columns={KOLOM} rows={rolls} rowKey="id" rowTestId={(r) => `quarantine-roll-${r.id}`} what="roll"
        loading={loading} actions={adaAksi ? aksiRoll : undefined} cardFields={6} />
      {!loading && (
        <>
          <p className="text-fs-12 text-kn-text-2" data-testid="quarantine-cost-basis-note">Nilai roll memakai harga pokok rata-rata, termasuk biaya masuk barang impor bila ada.</p>
          {pending.length > 0 && isQc2(ret) && (
            <p className="text-fs-13 text-kn-text-2" data-testid="quarantine-qc2-note">
              {pending.length} roll menunggu QC. Grade dan nasibnya ditentukan di panel Nasib barang (tab Ringkasan).
            </p>
          )}
          {bisaLepas && pending.length > 0 && (
            <Button jenis="utama" testId="release-quarantine-btn" sibuk={busy} onClick={release}>Lepas {pending.length} roll dari karantina</Button>
          )}
          {pending.length === 0 && rolls.length > 0 && <p className="text-fs-13 text-kn-success-text">Semua roll karantina sudah diproses.</p>}
        </>
      )}

      {/* R3 — kepemilikan lintas-PT */}
      <FormModal open={!!xferRoll} onClose={() => { setXferRoll(null); setErr(null); }} busy={xferBusy} error={xferRoll ? err : ""} size="sm"
        icon={ArrowLeftRight} title="Pindah kepemilikan roll" testId="transfer-ownership-modal"
        onSubmit={submitTransfer} submitLabel="Pindahkan" submitTestId="confirm-transfer-ownership-btn" submitDisabled={!xferDest}>
        {xferRoll && (
          <div className="space-y-3 text-fs-13">
            <p>
              Roll <b>{xferRoll.roll_no}</b> ({fmtNum(xferRoll.length_remaining ?? xferRoll.length)} m) tetap di {xferRoll.warehouse_name || xferRoll.warehouse_id}.
              Pemiliknya pindah dari {xferRoll.owner_entity_name || xferRoll.owner_entity_id} ke PT yang dipilih, dan jurnal antar-PT dibuat otomatis.
            </p>
            <div>
              <label className="field-label">PT tujuan</label>
              <KNSelect className="field w-full" data-testid="transfer-dest-entity" aria-label="PT tujuan"
                value={xferDest} placeholder="Pilih PT tujuan" onValueChange={setXferDest}
                options={entities.filter((e) => e.id !== xferRoll.owner_entity_id)
                  .map((e) => ({ value: e.id, label: e.short_name || e.legal_name || e.id }))} />
            </div>
          </div>
        )}
      </FormModal>

      {/* R4 — teruskan barang cacat ke supplier */}
      <FormModal open={showSupRet} onClose={() => { setShowSupRet(false); setErr(null); }} busy={supRetBusy} size="sm" icon={Store}
        title="Teruskan ke supplier" testId="supplier-return-modal"
        footer={({ tutup }) => (
          <>
            <ErrorNotice message={err} testId="supplier-return-error" />
            <div className="kn-modal-actions">
              <Button onClick={tutup} disabled={supRetBusy}>Batal</Button>
              <Button jenis="utama" testId="confirm-supplier-return-btn" sibuk={supRetBusy} onClick={submitSupplierReturn}>Buat retur beli</Button>
            </div>
          </>
        )}>
        <div className="space-y-3 text-fs-13">
          <p>
            Membuat retur beli dari {supplierCandidates.length} roll retur ini. Pengiriman ke supplier dan jawabannya diurus di menu Retur Beli.
            Barang impor yang tidak bisa diretur akan ditolak; ganti gradenya lalu jual lokal.
          </p>
          <div>
            <label className="field-label">Supplier untuk roll tanpa asal tercatat</label>
            <KNSelect className="field w-full" data-testid="supplier-return-supplier" aria-label="Supplier untuk roll tanpa asal tercatat"
              value={supRetSupplier} placeholder="Otomatis per roll (supplier dan PO asal roll)"
              onValueChange={setSupRetSupplier}
              options={[{ value: "", label: "Otomatis per roll (supplier dan PO asal roll)" },
                ...suppliers.map((s) => ({ value: s.id,
                  label: `${s.name}${s.origin_type === "import" ? " · Impor" : ""}` }))]} />
          </div>
        </div>
      </FormModal>

      {/* R5.4b — batalkan penghapusan nilai roll */}
      <FormModal open={!!unscrapRoll} onClose={() => { setUnscrapRoll(null); setUnscrapReason(""); setErr(null); }} busy={unscrapBusy}
        error={unscrapRoll ? err : ""} size="sm" icon={RotateCcw} title="Batalkan penghapusan nilai roll" testId="unscrap-modal"
        footer={({ tutup }) => (
          <div className="kn-modal-actions">
            <Button disabled={unscrapBusy} onClick={tutup}>Batal</Button>
            <Button jenis="utama" testId="unscrap-submit" disabled={!unscrapReason.trim()} sibuk={unscrapBusy} onClick={submitUnscrap}>Kembalikan ke stok</Button>
          </div>
        )}>
        {unscrapRoll && (
          <div className="space-y-3 text-fs-13">
            <p>
              Roll <b>{unscrapRoll.roll_no}</b> ({fmtNum(unscrapRoll.length_remaining ?? unscrapRoll.length)} m) kembali ke stok dengan status tersedia,
              dan jurnal penghapusan nilainya{unscrapRoll.writeoff_je_number ? ` (${unscrapRoll.writeoff_je_number})` : ""} dibalik.
            </p>
            <label className="block"><span className="field-label">Alasan pembatalan (wajib)</span>
              <textarea data-testid="unscrap-reason" className="textarea" rows={3} placeholder="Contoh: salah tandai rusak, roll masih layak jual"
                value={unscrapReason} onChange={(e) => setUnscrapReason(e.target.value)} />
            </label>
          </div>
        )}
      </FormModal>
    </Kotak>
  );
}
