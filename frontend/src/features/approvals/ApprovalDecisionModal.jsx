/**
 * ApprovalDecisionModal — "KEPUTUSAN DI TEMPAT" untuk Pusat Persetujuan (2026-06).
 *
 * Sebelum ini setiap baris hanya punya "Tinjau & Putuskan" yang MEMINDAHKAN layar;
 * pemutus kehilangan konteks daftar dan harus mencari dokumennya lagi. Pop-up ini
 * membawa DETAIL dokumen (diambil dari endpoint detail per jenis) + tombol
 * Setujui / Tolak beserta catatan/alasan — tanpa pindah layar. "Buka layar penuh"
 * tetap tersedia untuk kasus yang butuh konteks lebih dalam (mis. inspeksi retur).
 *
 * Wewenang tetap milik SERVER: tombol hanya tampil bila matriks izin peran ini
 * memuat aksinya, dan endpoint tujuan tetap memeriksa sendiri (SoD, ambang, status).
 *
 * Meja gelombang 3 (Tugas 4) — cangkangnya `DetailModal` (Esc, klik latar, kunci gulir, `role="dialog"` di satu
 * tempat; dulu lapisan buatan sendiri). Dipakai juga dari Meja Saya & Meja Gudang (`desks/roleDeskActions.js`):
 * `onDecideFailed(e)` (opsional) dipanggil sesudah keputusan ditolak server — meja memuat ulang antreannya.
 */
import { useEffect, useState } from "react";
import DetailModal from "../../components/DetailModal";
import ErrorNotice from "../../components/ErrorNotice";
import Button, { IconButton } from "../../components/Button";
import ResponsiveTable from "../../components/ResponsiveTable";
import axios, { API } from "../../services/apiClient";
import { Check, Clock, ExternalLink, Loader2, X } from "lucide-react";
import { formatCurrency, formatDateTime, formatPct } from "../../utils/formatters";
import { teksTahan } from "../../utils/keepPending";
import { bisaDipesanUlang, memegangRoll } from "../orders/lepasRoll";
import { RETURN_TYPE_LABEL } from "../sales/ReturnShared";
import { docGrandTotal, docPpn } from "../../utils/taxBreakdown";
import { discountInfo } from "../sales/priceApprovals/priceApprovalText";
import { apiErrorText } from "../../utils/apiError";
import { dilihatRetur, nilaiRetur } from "../purchasing/hargaRetur";
import { can, roleLabel } from "../../config/roles";
import { actorLabel } from "../../utils/actorLabel";
import { docStatusLabel } from "../../utils/docStatus";
import { CAN_DECIDE } from "./approvalInboxData";
import { angkaBerubah, isiPutusan } from "../finance/amendments/amendmentApi";
import InfoPengajuan from "../sales/retur/InfoPengajuan";   // G6-C
import OpnamePerPt, { CatatanOpname, jumlahPt } from "../inventory/OpnamePerPt";   // G3-A — hasil opname per PT
import { setujuiOpname } from "../inventory/temuanOpname";
import Qc2ApprovalFields, { useQc2Approval } from "../sales/returns/Qc2ApprovalFields";   // RQC-T12

// Jenis → izin tombol keputusan: satu peta di `approvalInboxData.js`; diekspor ulang agar impor lama tetap berlaku.
export { CAN_DECIDE };

const fmtN = (v) => new Intl.NumberFormat("id-ID").format(Number(v || 0));

const kindOf = (it) => (it.isSO ? "so" : it.kind);

function detailUrl(it) {
  if (it.isSO) return `/sales-orders/${it.orderId}`;
  return {
    po: `/purchase-orders/${it.id}`,
    price: `/price-approvals/${it.id}`,
    sales_return: `/sales-returns/${it.id}`,
    purchase_return: `/purchase-returns/${it.id}`,
    cycle: `/cycle-count/sessions/${it.id}`,
    amendment: `/amendments/${it.id}`,
    credit: `/credit-overrides/${it.id}`,
  }[it.kind];
}

async function submitDecision(it, decision, notes, extra, doc) {
  const k = kindOf(it);
  if (k === "so")
    return axios.post(`${API}/sales-orders/${it.orderId}/approvals/${it.id}/decide`,
      { decision, notes });
  if (k === "po")
    return decision === "approve" ? axios.post(`${API}/purchase-orders/${it.id}/approve`)
      : axios.post(`${API}/purchase-orders/${it.id}/reject`, { reason: notes }).then((r) => ({ ...r, kabar: r.data?.pesan }));   // G1-H — alasannya tercatat di PO
  if (k === "cycle") {
    if (decision !== "approve") return axios.post(`${API}/cycle-count/sessions/${it.id}/${decision}`, { reason: notes });
    const data = await setujuiOpname(it.id, notes || "Disetujui sesuai hasil cycle count");
    return data && { data, kabar: data.recount?.length || data.status === "diproses" ? `${it.title} belum selesai. ${data.message}` : [`${it.title} disetujui.`, data.message].filter(Boolean).join(" ") };
  }
  if (k === "amendment")
    return axios.post(`${API}/amendments/${it.id}/decision`, isiPutusan(decision, notes || "", doc));
  if (k === "credit")
    return axios.post(`${API}/credit-overrides/${it.id}/decision`, { decision, reason: notes || "" });
  const base = { price: "price-approvals", sales_return: "sales-returns",
                 purchase_return: "purchase-returns" }[k];
  return axios.post(`${API}/${base}/${it.id}/${decision === "approve" ? "approve" : "reject"}`, {
    // Pengajuan harga menyimpan catatannya di `decision_notes`; `notes` di sana diabaikan sehingga alasan tolak dulu hilang.
    ...(k === "price" ? { decision_notes: notes } : { notes }), ...(k === "purchase_return" && decision === "approve" ? dilihatRetur(doc) : {}), ...(extra || {}) });
}

function Info({ label, children, testId }) {
  return (
    <div data-testid={testId} className="min-w-0">
      <p className="text-fs-12 text-kn-text-2">{label}</p>
      <div className="mt-0.5 text-fs-12 font-medium text-kn-text">{children ?? "—"}</div>
    </div>
  );
}

function MiniTable({ cols, rows, testId, max = 8 }) {
  if (!rows?.length) return null;
  return (
    <ResponsiveTable testId={testId} rows={rows.slice(0, max)} rowKey={(r, i) => i} cardFields={4}
      columns={cols.map((c, i) => ({ key: c.h, header: c.h, align: c.right ? "right" : undefined, mobile: i === 0 ? "title" : "field",
        lebar: c.right ? undefined : c.lebar || 280, wrap: c.wrap, render: (r) => c.render(r) }))}
      footer={rows.length > max && (
        <p className="pt-1.5 text-fs-12 text-kn-text-2">{rows.length - max} baris lagi ada di layar penuh.</p>
      )} />
  );
}

/** PP-28 — keadaan barang pesanan yang diputus: ditahan sampai kapan (dan sudah berapa kali disambung), atau rollnya sudah dilepas. */
function KeadaanBarang({ doc }) {
  const pegang = memegangRoll(doc), sampai = pegang && doc?.reservation_expires_at;
  const isi = bisaDipesanUlang(doc) && !pegang
    ? "Rollnya sudah dilepas, jadi tidak ada barang yang sedang ditahan. Keputusan Anda tetap berlaku; barangnya ditahan lagi begitu dipesan ulang."
    : [sampai && `Barang ditahan sampai ${formatDateTime(sampai)}.`, pegang && teksTahan(doc.tahan) && `Stoknya sudah ${teksTahan(doc.tahan)}.`].filter(Boolean).join(" ");
  return isi ? <p data-testid="decision-keadaan-barang" className="text-fs-12 text-kn-warning-text">{isi}</p> : null;
}

/** PP-27 (PG-742) — sales sudah meminta pesanan ini diubah, dan permintaannya masih menunggu: yang diputus sekarang isi sebelum perubahan itu. */
function PerubahanMenunggu({ m }) {
  if (!m) return null;
  const isi = (v) => (typeof v === "number" ? fmtN(v) : String(v ?? ""));
  return (
    <div data-testid="decision-perubahan-menunggu" className="rounded-lg bg-kn-warning-soft px-3 py-2 text-fs-12 text-kn-text">
      <p><b className="text-kn-warning-text">{m.proposed_by || "Sales"} sudah meminta pesanan ini diubah ({m.number}).</b> Yang Anda putuskan di sini isinya sebelum perubahan itu
        {Number(m.delta) ? `; nilainya akan ${m.delta > 0 ? "naik" : "turun"} ${formatCurrency(Math.abs(m.delta))}` : ""}.</p>
      <ul className="mt-0.5">{(m.changes || []).map((c, i) => <li key={i}>{c.product_name}: {c.label} {isi(c.from)} menjadi {isi(c.to)}</li>)}</ul>
    </div>
  );
}

/** Isi detail per jenis — informasi yang dibutuhkan untuk MEMUTUSKAN, bukan seluruh dokumen. */
function DetailBody({ item, doc }) {
  const k = kindOf(item);
  const qty = (r) => `${fmtN(r.qty ?? r.qty_ordered ?? r.quantity ?? r.quantity_returned ?? 0)} ${r.unit || ""}`;

  if (k === "so") {
    const entry = (doc?.pending_approvals || []).find((p) => p.id === item.id) || {};
    return (
      <>
        <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
          <Info label="Pelanggan">{doc?.customer_name}</Info>
          <Info label="Total Pesanan">{formatCurrency(doc?.grand_total)}</Info>
          <Info label="Status SO">{docStatusLabel(doc?.status)}</Info>
          <Info label="Pembayaran">{doc?.payment_terms || docStatusLabel(doc?.payment_status) || "—"}</Info>
        </div>
        <KeadaanBarang doc={doc} />
        <PerubahanMenunggu m={doc?.perubahan_menunggu} />
        {entry.type === "special_price" && (() => {
          // Trial 22 Okt (E10) — kartu Manajer: qty, % dari normal, selisih total, batas booking, dan akibat keputusan.
          const line = (doc?.items || []).find((it) => it.product_id === entry.product_id) || {};
          const nq = Number(line.quantity || 0);
          const np = Number(entry.normal_price || 0); const rp = Number(entry.requested_price ?? entry.amount ?? 0);
          const pct = np > 0 ? Math.round(((rp - np) / np) * 1000) / 10 : null;
          return (
            <div data-testid="decision-special-price" className="rounded-lg border border-kn-warning-soft bg-kn-warning-soft px-3 py-2 text-fs-12">
              <b>{entry.product_name || "Item"}</b>{nq ? ` · ${fmtN(nq)} ${line.unit || ""}` : ""} · harga normal{" "}
              {formatCurrency(np)} → diminta <b className="text-kn-warning-text">{formatCurrency(rp)}</b>
              {pct != null && <> ({pct > 0 ? "+" : ""}{formatPct(pct, 2, { trim: true })})</>}
              {nq > 0 && <p className="mt-0.5">Selisih total: <b>{formatCurrency((rp - np) * nq)}</b> (sebelum PPN)</p>}
              <p className="mt-0.5 text-fs-12 text-kn-text-2">Setujui → harga baris berubah; bila Admin Sales sudah memeriksa, pesanan langsung dilepas ke gudang.
                Tolak → sales memilih ajukan harga lain, lanjut harga normal, atau batalkan.</p>
            </div>
          );
        })()}
        {entry.reason && (
          <p className="text-fs-12 text-kn-neutral"><b>Alasan pengajuan:</b> {entry.reason}</p>
        )}
        <MiniTable testId="decision-items" rows={doc?.items || []} cols={[
          { h: "Item", render: (r) => r.product_name || r.name || "—" },
          { h: "Jumlah", right: true, render: qty },
          { h: "Harga", right: true, render: (r) => formatCurrency(r.price ?? r.unit_price) },
          { h: "Subtotal", right: true,
            render: (r) => formatCurrency(r.line_total ?? r.subtotal ?? (Number(r.qty || r.quantity || 0) * Number(r.price ?? r.unit_price ?? 0))) },
        ]} />
      </>
    );
  }

  if (k === "po") {
    return (
      <>
        <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
          <Info label="Supplier">{doc?.supplier_name}</Info>
          <Info label="Gudang Tujuan">{doc?.warehouse_name}</Info>
          <Info label={docPpn(doc) > 0 ? "Total PO termasuk PPN" : "Total PO"}>{formatCurrency(docGrandTotal(doc))}</Info>
          <Info label="Termin">{doc?.payment_terms || "—"}</Info>
        </div>
        {doc?.notes && <p className="text-fs-12 text-kn-neutral"><b>Catatan:</b> {doc.notes}</p>}
        <MiniTable testId="decision-items" rows={doc?.items || []} cols={[
          { h: "Item", render: (r) => r.product_name || r.name || "—" },
          { h: "Jumlah", right: true, render: qty },
          { h: "Harga", right: true, render: (r) => formatCurrency(r.unit_price ?? r.price) },
          { h: "Subtotal", right: true,
            render: (r) => formatCurrency(r.subtotal ?? (Number(r.qty || 0) * Number(r.unit_price ?? r.price ?? 0))) },
        ]} />
      </>
    );
  }

  if (k === "price") {
    return (
      <div className="grid grid-cols-2 gap-3 sm:grid-cols-3">
        <Info label="Produk">{doc?.product_name || doc?.sku}</Info>
        <Info label="Pelanggan">{doc?.customer_name}</Info>
        <Info label={discountInfo(doc?.discount_percent)?.above ? "Selisih" : "Diskon"}>{discountInfo(doc?.discount_percent)?.long || "—"}</Info>
        <Info label="Harga Normal">{formatCurrency(doc?.normal_price)}</Info>
        <Info label="Harga Diminta">
          <span className="text-kn-warning-text">{formatCurrency(doc?.requested_price)}</span>
        </Info>
        <Info label="Alasan">{doc?.reason || doc?.notes || "—"}</Info>
      </div>
    );
  }

  if (k === "sales_return" || k === "purchase_return") {
    const isSell = k === "sales_return";
    return (
      <>
        <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
          <Info label={isSell ? "Pelanggan" : "Supplier"}>{doc?.customer_name || doc?.supplier_name}</Info>
          <Info label="Dokumen Sumber">{doc?.order_number || doc?.po_number || "—"}</Info>
          <Info label="Jenis retur">{RETURN_TYPE_LABEL[doc?.return_type] || doc?.return_type || "Retur"}</Info>
          <Info label={isSell ? "Estimasi Nilai" : "Total"}>
            {isSell ? formatCurrency(doc?.estimated_value ?? doc?.total_amount) : nilaiRetur(doc)}
            {isSell && <span className="ml-1 text-fs-12 font-normal text-kn-text-2">(dari harga SO)</span>}
          </Info>
        </div>
        {!isSell && doc?.harga_belum_diisi && <p className="text-fs-12 text-kn-warning-text" data-testid="decision-return-no-price">Harga belinya belum diisi, jadi belum bisa disetujui. Isi harganya di rincian returnya dulu.</p>}
        {doc?.notes && <p className="text-fs-12 text-kn-neutral"><b>Catatan:</b> {doc.notes}</p>}
        <MiniTable testId="decision-items" rows={doc?.items || []} cols={[
          { h: "Item", render: (r) => r.product_name || r.product_id || "—" },
          { h: "Jumlah", right: true, render: qty },
          { h: "Kondisi", render: (r) => (r.condition === "ok" ? "Baik" : (r.condition ? "Rusak" : "—")) },
          { h: "Alasan", lebar: 190, wrap: true, render: (r) => r.reason || "—" },
          ...(isSell ? [{ h: "Nilai", right: true, render: (r) => formatCurrency(r.line_total_est) }] : []),
        ]} />
      </>
    );
  }

  if (k === "cycle") {
    // G3-A — angka, kalimat, dan tabelnya dari satu hasil: `per_pt` + `tindak_lanjut` server.
    const disc = doc?.discrepancies || [];
    const pt = doc?.per_pt || []; const sisa = doc?.tindak_lanjut || {}; const satuan = doc?.roll_count ? "roll" : "barang";
    const [dihitung, selisih] = pt.length ? [jumlahPt(pt, "dihitung"), jumlahPt(pt, "selisih")] : [doc?.items?.length || 0, disc.length];
    const beres = !selisih && !disc.length && !["salah_tempat", "belum_ketemu", "tertahan"].some((x) => jumlahPt(pt, x)) && !sisa.kode && !sisa.belum_ketemu && !sisa.bukan_roll;
    return (
      <>
        <div className="grid grid-cols-2 gap-3 sm:grid-cols-3">
          <Info label="Gudang">{doc?.warehouse_name}</Info>
          <Info label="Sudah dihitung" testId="decision-cycle-dihitung">{fmtN(dihitung)} {satuan}</Info>
          <Info label="Selisih" testId="decision-cycle-selisih">{fmtN(selisih)} {satuan}</Info>
          {sisa.bukan_roll > 0 && <Info label="Ditutup, bukan roll" testId="decision-cycle-bukan-roll">
            <span className={(sisa.ditutup || []).some((x) => x.diukur > 0) ? "text-kn-warning-text" : ""}>{fmtN(sisa.bukan_roll)} kode</span></Info>}
        </div>
        <MiniTable testId="decision-items" rows={disc} cols={[
          { h: "Produk", render: (r) => r.product_name || r.product_id || "—" },
          // Sesi opname menyimpan `expected_qty` (sistem) & `actual_qty` (hitung fisik) — `routers/cycle_count.py`;
          // nama lama `system_qty`/`counted_qty` tetap dibaca sebagai cadangan.
          { h: "Sistem", right: true, render: (r) => fmtN(r.expected_qty ?? r.system_qty) },
          { h: "Fisik", right: true, render: (r) => fmtN(r.actual_qty ?? r.counted_qty) },
          { h: "Selisih", right: true,
            render: (r) => (
              <span className={Number(r.difference) < 0 ? "text-kn-danger-text" : "text-kn-success-text"}>
                {Number(r.difference) > 0 ? "+" : ""}{fmtN(r.difference)}
              </span>
            ) },
        ]} />
        <OpnamePerPt rows={pt} ditutup={sisa.ditutup} selalu={Boolean(doc?.roll_count)} testId="decision-per-pt" />
        <CatatanOpname session={doc} testId="decision-catatan" />
        {beres && dihitung > 0 && (
          <p className="text-fs-12 text-kn-success-text">Tidak ada selisih. Stok fisik cocok dengan sistem.</p>
        )}
      </>
    );
  }

  if (k === "amendment") {
    const imp = doc?.impact || {};
    return (
      <>
        <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
          <Info label="Dokumen">{doc?.doc_number}</Info>
          <Info label="Alasan">{doc?.reason_label || doc?.reason}</Info>
          <Info label="Metode">{doc?.method_label || doc?.method}</Info>
          <Info label="Dampak Nilai">
            <span className={Number(imp.delta) < 0 ? "text-kn-danger-text" : "text-kn-success-text"}>
              {Number(imp.delta) > 0 ? "+" : ""}{formatCurrency(imp.delta)}
            </span>
          </Info>
        </div>
        {(imp.before != null || imp.after != null) && (
          <p className="text-fs-12 text-kn-neutral">
            Nilai dokumen: <b>{formatCurrency(imp.before)}</b> → <b>{formatCurrency(imp.after)}</b>
          </p>
        )}
        {doc?.returned_notes?.length > 0 && <div data-testid="decision-retur" className="text-fs-12 text-kn-text">
          {doc.returned_notes.map((b) => <p key={b}>{b}</p>)}</div>}
        {doc?.note && <p className="text-fs-12 text-kn-neutral"><b>Catatan pengaju:</b> {doc.note}</p>}
      </>
    );
  }

  return null;
}

export default function ApprovalDecisionModal({ item, currentUser, onClose, onOpenFull, onDecided, onDecideFailed, meta, queuePos = null, queueTotal = 0 }) {
  const [doc, setDoc] = useState(null);
  const [loading, setLoading] = useState(true);
  const [notes, setNotes] = useState("");
  const [busy, setBusy] = useState("");
  const [err, setErr] = useState("");
  // Perbaikan akhir G3 (I2) — KEPUTUSAN BERUNTUN: Pusat Persetujuan mengganti `item` pada dialog yang sama sesudah
  // keputusan sukses. Dokumen berikutnya mulai bersih (tombol aktif, catatan kosong, rincian lama tidak tampil di bawah
  // judul baru). Disetel ulang SAAT render — tidak ada satu bingkai pun berisi keadaan dokumen sebelumnya.
  const itemKey = `${item.kind}:${item.id}`;
  const [shownKey, setShownKey] = useState(itemKey);
  if (shownKey !== itemKey) {
    setShownKey(itemKey);
    setDoc(null); setLoading(true); setNotes(""); setBusy(""); setErr("");
  }

  const k = kindOf(item);
  const qc2 = useQc2Approval(k === "sales_return" ? doc : null);   // RQC-T12 — retur qc2: tanda & perkiraan ikut ACC
  const allowed = can(currentUser?.permissions, ...(CAN_DECIDE[k] || ["", ""]));
  const Icon = meta?.icon || Check;
  const accent = meta?.fg || "var(--kn-action)";

  useEffect(() => {
    let on = true;
    (async () => {
      try {
        const res = await axios.get(`${API}${detailUrl(item)}`);
        if (on) setDoc(res.data);
      } catch (e) {
        if (on) setErr(apiErrorText(e, "Gagal memuat detail dokumen."));
      } finally { if (on) setLoading(false); }
    })();
    return () => { on = false; };
  }, [item]); // eslint-disable-line

  async function decide(decision) {
    if (decision === "reject" && !notes.trim() && k !== "po") return;
    setBusy(decision); setErr("");
    try {
      const hasil = await submitDecision(item, decision, notes.trim(), decision === "approve" && qc2.active ? qc2.payload() : undefined, doc);
      if (hasil === null) { setBusy(""); return; }   // dibatalkan di kotak alasannya
      onDecided(hasil.kabar || `${item.title} ${decision === "approve" ? "disetujui" : "ditolak"}.`);
    } catch (e) {
      setErr(apiErrorText(e, "Gagal menyimpan keputusan."));
      if (angkaBerubah(e)) await axios.get(`${API}${detailUrl(item)}`).then((r) => setDoc(r.data)).catch(() => {});
      setBusy("");
      onDecideFailed?.(e);
    }
  }

  return (
    <DetailModal size="md" testId="decision-modal" label={`Keputusan ${item.title}`} onClose={onClose}>
      <div className="flex max-h-[calc(100dvh-2rem)] flex-col rounded-xl bg-white shadow-2xl">

        {/* KEPALA */}
        <div className="kn-modal-head">
          <div className="flex min-w-0 items-center gap-2.5">
            <span className="hidden h-9 w-9 shrink-0 place-items-center rounded-full sm:grid"
              style={{ background: meta?.bg || "var(--kn-action-soft)", color: accent }}>
              <Icon size={16} />
            </span>
            <div className="min-w-0">
              <h3 className="kn-modal-title flex flex-wrap items-center gap-2"
                data-testid="decision-modal-title">
                <span className="truncate">{item.title}</span>
                <span className="rounded px-1.5 py-0.5 text-fs-12 font-medium"
                  style={{ background: meta?.bg || "var(--kn-action-soft)", color: accent }}>
                  {meta?.label || item.kind}
                </span>
              </h3>
              <p className="mt-0.5 flex flex-wrap items-center gap-x-2 text-fs-12 text-kn-text-2">
                <span className="truncate">{item.subtitle}</span>
                {/* Item dari baris meja tidak membawa pengaju & peran pemutus — jangan tulis "butuh Manajer" tebakan. */}
                {(item.requester || item.role) && (
                  <span className="inline-flex items-center gap-1" data-testid="decision-modal-requested"><Clock size={10} />
                    {item.requester ? `diajukan ${actorLabel(item.requester)} · ` : ""}butuh <b>{roleLabel(item.role || "manager")}</b></span>
                )}
              </p>
              {/* HP: nilainya di bawah judul supaya nama pihak tidak terjepit. */}
              {item.amount != null && <p className="mt-1 text-fs-16 font-semibold tabular-nums text-kn-text sm:hidden">{formatCurrency(item.amount)}</p>}
            </div>
          </div>
          <div className="flex shrink-0 items-center gap-2">
            {/* SISA ANTREAN (2026-06) — pemutus tahu posisinya: "3 dari 7". */}
            {queuePos != null && queueTotal > 0 && (
              <span data-testid="decision-queue-pos"
                className="rounded-full bg-kn-neutral-soft px-2 py-0.5 text-fs-12 font-medium tabular-nums text-kn-text-2"
                title="Posisi dokumen ini dalam antrean saringan aktif">
                {queuePos} dari {queueTotal}
              </span>
            )}
            {item.amount != null && (
              <span className="text-fs-14 font-semibold tabular-nums text-kn-text max-sm:hidden"
                data-testid="decision-modal-amount">{formatCurrency(item.amount)}</span>
            )}
            <IconButton icon={X} label="Tutup" testId="decision-modal-close" onClick={onClose} />
          </div>
        </div>

        {/* BADAN — detail dokumen */}
        <div className="min-h-0 flex-1 space-y-3 overflow-y-auto px-4 py-3" data-testid="decision-modal-body">
          {loading ? (
            <p className="flex items-center gap-2 py-6 text-fs-12 text-kn-text-2">
              <Loader2 size={14} className="animate-spin" /> Memuat detail dokumen…
            </p>
          ) : doc ? (
            <DetailBody item={item} doc={doc} />
          ) : !err ? null : (
            /* Detail tak terbaca (mis. 403 untuk peran peninjau) — jangan pamerkan
               kisi berisi "—" / "Rp 0" yang menyesatkan; info baris di kepala cukup. */
            <p className="text-fs-12 text-kn-text-2" data-testid="decision-modal-no-detail">
              Detail lengkap tidak dapat dimuat untuk peran Anda — gunakan informasi di
              kepala pop-up, atau buka layar penuh.
            </p>
          )}
          {/* INV-UI-03 — bilah error DI DALAM modal (bilah layar induk tertutup lapisan ini). */}
          <InfoPengajuan ret={doc} />
          {doc && allowed && qc2.active && <Qc2ApprovalFields ret={doc} value={qc2.value} onChange={qc2.setValue} />}
          {err && <ErrorNotice message={err} onDismiss={() => setErr("")} testId="decision-modal-error" />}
        </div>

        {/* KAKI — keputusan */}
        <div className="rounded-b-xl border-t border-kn-divider bg-kn-neutral-soft px-4 py-3">
          {allowed ? (
            <>
              <textarea data-testid="decision-modal-notes" rows={2}
                className="w-full rounded-lg border border-kn-field-border bg-white px-3 py-2 text-fs-12 outline-none focus:border-kn-action"
                placeholder={k === "po"
                  ? "Catatan (opsional — untuk PO alasan rinci dicatat di layar penuh)…"
                  : "Catatan keputusan — WAJIB diisi saat menolak…"}
                value={notes} onChange={(e) => setNotes(e.target.value)} />
              <div className="mt-2 flex flex-wrap items-center gap-2">
                <Button jenis="utama" icon={Check} sibuk={busy === "approve"} testId="decision-modal-approve"
                  disabled={!!busy || !!qc2.block || (k === "purchase_return" && !!doc?.harga_belum_diisi)} title={qc2.block} onClick={() => decide("approve")}>Setujui</Button>
                <Button jenis="bahaya" icon={X} sibuk={busy === "reject"} testId="decision-modal-reject"
                  disabled={!!busy || (k !== "po" && !notes.trim())}
                  title={k !== "po" && !notes.trim() ? "Isi alasan penolakan dulu" : ""}
                  onClick={() => decide("reject")}>Tolak</Button>
                {/* G2-C2 (DP-03) — tanpa `onOpenFull` (layar tujuan tak boleh dibuka) tombol tidak digambar. */}
                {onOpenFull && (
                  <Button jenis="teks" icon={ExternalLink} className="ml-auto" testId="decision-modal-open-full" onClick={onOpenFull}>Buka layar penuh</Button>
                )}
              </div>
            </>
          ) : (
            <div className="flex flex-wrap items-center justify-between gap-2">
              <p className="text-fs-12 text-kn-text-2" data-testid="decision-modal-readonly">
                Peran Anda hanya bisa <b>meninjau</b> — keputusan butuh peran{" "}
                <b>{roleLabel(item.role || "manager")}</b>.
              </p>
              {onOpenFull && (
                <Button jenis="teks" icon={ExternalLink} testId="decision-modal-open-full" onClick={onOpenFull}>Buka layar penuh</Button>
              )}
            </div>
          )}
        </div>
      </div>
    </DetailModal>
  );
}
