/** Jendela rincian RFQ: banding harga, isi penawaran tiap pemasok, pilih pemenang (satu pemasok atau per barang) → PO. */
import { useCallback, useEffect, useState } from "react";
import { Award, Pencil, Send } from "lucide-react";
import KNDatePicker from "@/components/KNDatePicker";
import MoneyInput from "@/components/MoneyInput";
import axios, { API } from "../../services/apiClient";
import { formatCurrency, formatDate, formatQty, isMasked, todayWib } from "../../utils/formatters";
import { adaNilai, angkaKirim } from "../../utils/isianTertutup";
import { apiErrorText } from "../../utils/apiError";
import { can } from "../../config/roles";
import { askConfirm, askReason } from "../../services/confirmService";
import Button from "../../components/Button";
import DetailPopup from "../../components/DetailPopup";
import EmptyState from "../../components/EmptyState";
import ErrorNotice from "../../components/ErrorNotice";
import FilterSelect from "../../components/FilterSelect";
import FormModal from "../../components/FormModal";
import KNSelect from "../../components/KNSelect";
import QtyDual from "../../components/QtyDual";      // FASE U — dua satuan
import ResponsiveTable from "../../components/ResponsiveTable";
import StatusBadge from "../../components/StatusBadge";
import { DaftarNilai, Isian, Samping } from "./daftarBagian";
import { AlasanLebih, useAlasanLebih } from "./AlasanLebih";
import useIntentKey from "../../hooks/useIntentKey";
import { tunjukIsian } from "../../hooks/useFocusDoc";
import { PILIHAN_PPN, teksPpn } from "../admin/po/hargaBeli";

export default function RFQDetailPanel({ rfqId, currentUser, onClose, onChanged }) {
  const [rfq, setRfq] = useState(null);
  const [compare, setCompare] = useState(null);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  const lebih = useAlasanLebih();
  const jalur = useAlasanLebih("ALASAN_JALUR");            // penawaran tanpa permintaan, untuk barang yang biasanya dimakloon
  const [lewatOk, setLewatOk] = useState(null);             // penawaran yang masa berlakunya lewat: kalimat servernya, menunggu dipastikan
  const [hargaPpn, setHargaPpn] = useState("");
  const niat = useIntentKey("pemenang");
  const [quoteFor, setQuoteFor] = useState(null);   // supplier_id being quoted
  const [quoteLines, setQuoteLines] = useState({}); // line_id -> price
  const [quoteMeta, setQuoteMeta] = useState({ lead_time_days: "", valid_until: "", ppn: "" });
  const [awardMode, setAwardMode] = useState("full");
  const [fullSupplier, setFullSupplier] = useState("");
  const [lineAwards, setLineAwards] = useState({}); // line_id -> supplier_id

  // Sisir gerbang peran (2026-10-20): kirim/batal/isi penawaran = rfq.update, award = rfq.award.
  const canAct = can(currentUser?.permissions, "rfq", "update");
  const canAward = can(currentUser?.permissions, "rfq", "award");
  const canQuote = canAct;

  const load = useCallback(async () => {
    try {
      const [d, c] = await Promise.all([
        axios.get(`${API}/rfqs/${rfqId}`),
        axios.get(`${API}/rfqs/${rfqId}/compare`).catch(() => ({ data: null })),
      ]);
      setRfq(d.data); setCompare(c.data); setErr("");
    } catch (e) { setErr(apiErrorText(e, "RFQ tidak bisa dimuat.")); }
  }, [rfqId]);

  useEffect(() => { load(); }, [load]);

  useEffect(() => {
    if (compare?.recommended_full_supplier_id) setFullSupplier((p) => p || compare.recommended_full_supplier_id);
    if (compare?.recommended_line_awards) {
      setLineAwards((prev) => Object.keys(prev).length ? prev :
        compare.recommended_line_awards.reduce((a, x) => ({ ...a, [x.line_id]: x.supplier_id }), {}));
    }
  }, [compare]);

  function openQuote(sup) {
    setQuoteFor(sup.supplier_id);
    setQuoteLines((sup.lines || []).reduce((a, l) => ({ ...a, [l.line_id]: l.price || "" }), {}));
    setQuoteMeta({ lead_time_days: sup.lead_time_days || "", valid_until: sup.valid_until || "", ppn: teksPpn(sup.price_includes_ppn) });
  }

  async function action(fn, okMsg) {
    setBusy(true); setErr("");
    try { await fn(); if (okMsg) onChanged?.(okMsg); await load(); onChanged?.(); }
    catch (e) {
      const d = e?.response?.data?.detail;
      if (d?.code === "PENAWARAN_LEWAT") { setLewatOk(d.message); return; }
      if (d?.code === "PENAWARAN_BERUBAH") await load();
      setErr((jalur.menangani(d?.code) ? jalur : lebih).galat(e, "Tindakan gagal."));
    }
    finally { setBusy(false); }
  }

  async function submitQuote() {
    if (!quoteMeta.ppn) { setErr("Pilih dulu harga penawarannya sudah termasuk PPN atau belum."); tunjukIsian("rfq-quote-price-incl"); return; }
    const lama = Object.fromEntries(((rfq.suppliers || []).find((s) => s.supplier_id === quoteFor)?.lines || []).map((l) => [l.line_id, l]));
    const lines = (rfq.items || []).map((it) => {
      const harga = quoteLines[it.line_id];
      return { line_id: it.line_id, price: angkaKirim(harga),
        available: isMasked(harga) ? lama[it.line_id]?.available !== false : adaNilai(harga) };
    });
    await action(async () => {
      await axios.post(`${API}/rfqs/${rfqId}/quote`, {
        supplier_id: quoteFor, lines,
        lead_time_days: Number(quoteMeta.lead_time_days || 0), valid_until: quoteMeta.valid_until || "", ...(quoteMeta.ppn ? { price_includes_ppn: quoteMeta.ppn === "yes" } : {}),
      });
      setQuoteFor(null);
    }, "Penawaran tersimpan.");
  }

  const batalkan = async () => {
    const reason = await askReason({ title: `Batalkan ${rfq.rfq_number}?`, message: "Penawaran yang sudah masuk tetap tersimpan, tetapi tidak bisa dipilih lagi.",
      reasonLabel: "Alasan pembatalan", confirmLabel: "Batalkan RFQ", danger: true });
    if (reason !== null) action(() => axios.post(`${API}/rfqs/${rfqId}/cancel`, { reason }), "RFQ dibatalkan.");
  };

  async function doAward(lewat = false) {
    const ok = lewat || await askConfirm({ title: "Pilih pemenang dan buat PO?", message: "RFQ ditutup dan PO dibuat dari harga pemenang.", confirmLabel: "Buat PO" });
    if (!ok) return;
    const body = awardMode === "full"
      ? { mode: "full", full_supplier_id: fullSupplier }
      : { mode: "line", line_awards: (rfq.items || []).map((it) => ({ line_id: it.line_id, supplier_id: lineAwards[it.line_id] })) };
    // `seen` = penawaran yang sedang tampil: diubah orang lain di selanya → ditolak dan dimuat ulang, bukan menjadi PO dengan harga lain.
    const isi = { ...body, over_reason: lebih.kirim, ...(jalur.kirim ? { route_reason: jalur.kirim } : {}), ...(hargaPpn ? { price_includes_ppn: hargaPpn === "yes" } : {}),
      ...(lewat === true ? { accept_expired: true } : {}), seen: Object.fromEntries((rfq.suppliers || []).filter((s) => s.quoted_at).map((s) => [s.supplier_id, s.quoted_at])) };
    setLewatOk(null);
    await action(async () => { await niat.send(isi, (kunci) => axios.post(`${API}/rfqs/${rfqId}/award`, isi, { headers: { "Idempotency-Key": kunci } })); [lebih, jalur].forEach((a) => a.kosongkan()); },
      "Pemenang dipilih, PO dibuat.");
  }

  if (!rfq) {
    return (
      <DetailPopup open onClose={onClose} title="RFQ" testId="rfq-detail-panel">
        <EmptyState kind={err ? "error" : "loading"} what="RFQ" error={err} onRetry={load} testId="rfq-detail-loading" />
      </DetailPopup>
    );
  }

  const pemasok = rfq.suppliers || [];
  const quotedSuppliers = pemasok.filter((s) => s.quote_status === "quoted");
  const belumDisebut = quotedSuppliers.filter((s) => typeof s.price_includes_ppn !== "boolean");   // penawaran lama yang tidak menyebut dasar PPN-nya
  const lowest = compare?.lowest_per_line || {};
  const priceMap = compare?.price_map || {};
  const totalDari = (id) => compare?.suppliers?.find((x) => x.supplier_id === id)?.total;
  const terbuka = ["draft", "open"].includes(rfq.status);
  const hargaTertutup = (s) => (s.lines || []).some((l) => isMasked(l.price));
  const memilih = rfq.status === "open" && canAward && quotedSuppliers.length > 0;

  const kolomHarga = [
    { key: "barang", header: "Barang", mobile: "title", lebar: 240, render: (it) => <><b>{it.sku}</b><Samping>{it.product_name}</Samping></> },
    { key: "qty", header: "Jumlah", align: "right", mobile: "subtitle",
      render: (it) => <QtyDual rolls={it.qty_rolls} measure={it.quantity} unit={it.unit} factor={it.unit_factor} factorTo={it.unit_factor_to} /> },
    ...pemasok.map((s) => ({
      key: s.supplier_id, header: s.supplier_name, align: "right",
      render: (it) => {
        const harga = priceMap[s.supplier_id]?.[it.line_id];
        if (harga == null) return "—";
        return lowest[it.line_id]?.supplier_id === s.supplier_id ? <><Samping>termurah </Samping><b>{formatCurrency(harga)}</b></> : formatCurrency(harga);
      },
    })),
  ];

  return (
    <>
      <DetailPopup open onClose={onClose} testId="rfq-detail-panel" maxWidth="max-w-5xl" title={rfq.rfq_number} subtitle={rfq.title}
        badges={<StatusBadge status={rfq.siap_diputuskan ? "siap" : rfq.status} domain="rfq" />}
        footer={canAct && terbuka && <>
          <Button testId="rfq-cancel" disabled={busy} onClick={batalkan}>Batalkan</Button>
          {rfq.status === "draft" && <Button jenis="utama" icon={Send} testId="rfq-send" sibuk={busy}
            onClick={() => action(() => axios.post(`${API}/rfqs/${rfqId}/send`), "RFQ dikirim.")}>Kirim ke pemasok</Button>}
        </>}>
        <div className="grid gap-4">
          <ErrorNotice message={quoteFor ? "" : err} onDismiss={() => setErr("")} testId="rfq-detail-error" />
          <DaftarNilai isi={[
            ["Asal", rfq.source === "pr" ? rfq.pr_number : "Manual"], ["Gudang", rfq.warehouse_name],
            ["Batas waktu penawaran", rfq.due_date ? formatDate(rfq.due_date) : ""], ["Dibutuhkan", rfq.needed_by_date ? formatDate(rfq.needed_by_date) : ""],
            rfq.status === "awarded" && ["PO", (rfq.award?.po_numbers || []).join(", "), "rfq-award-result"],
            rfq.status === "awarded" && ["Cara memilih", rfq.award?.mode === "full" ? "Satu pemasok" : "Per barang"],
          ]} />

          <section>
            <h3 className="mb-2 text-fs-14 font-bold">Banding harga</h3>
            <ResponsiveTable testId="rfq-compare-matrix" columns={kolomHarga} rows={rfq.items || []} rowKey="line_id" empty="Belum ada barang." />
          </section>

          <section>
            <h3 className="mb-2 text-fs-14 font-bold">Pemasok</h3>
            <ResponsiveTable testId="rfq-pemasok" rows={pemasok} rowKey="supplier_id" rowTestId={(s) => `rfq-supplier-card-${s.supplier_id}`} empty="Belum ada pemasok diundang."
              columns={[
                { key: "supplier_name", header: "Pemasok", mobile: "title", lebar: 260 },
                { key: "tawar", header: "Penawaran", mobile: "subtitle", render: (s) => (s.quote_status === "quoted" ? "Sudah masuk" : "Belum masuk") },
                { key: "ppn", header: "Harganya", mobile: "subtitle", render: (s) => (s.quote_status !== "quoted" ? "—" : <span data-testid={`rfq-ppn-${s.supplier_id}`}>{
                  PILIHAN_PPN.find((x) => x.value === teksPpn(s.price_includes_ppn))?.label || "Ikut pengaturan PPN"}</span>) },
                { key: "sampai", header: "Berlaku sampai", mobile: "subtitle", render: (s) => (s.valid_until ? <Samping perlu={s.valid_until.slice(0, 10) < todayWib()} testId={`rfq-valid-${s.supplier_id}`}>
                  {formatDate(s.valid_until)}{s.valid_until.slice(0, 10) < todayWib() ? ", sudah lewat" : ""}</Samping> : "—") },
                { key: "lead", header: "Lama kirim", align: "right", mobile: "subtitle", render: (s) => (s.quote_status === "quoted" ? `${s.lead_time_days || 0} hari` : "—") },
                { key: "total", header: "Total", align: "right", mobile: "amount",
                  render: (s) => { const t = totalDari(s.supplier_id); return (
                    <span data-testid={`rfq-total-${s.supplier_id}`}>{compare?.recommended_full_supplier_id === s.supplier_id && <Samping>termurah </Samping>}
                      <b>{t != null ? formatCurrency(t) : "—"}</b></span>); } },
              ]}
              actions={terbuka && canQuote ? (s) => !hargaTertutup(s) && (   // penawaran yang harganya tidak tampil hanya diubah pencatatnya
                <Button kecil icon={Pencil} testId={`rfq-quote-btn-${s.supplier_id}`} onClick={() => openQuote(s)}>
                  {s.quote_status === "quoted" ? "Ubah" : "Isi"} penawaran</Button>) : undefined} />
          </section>

          {memilih && (
            <section data-testid="rfq-award-section" className="grid gap-3">
              <div className="flex flex-wrap items-center gap-2">
                <h3 className="text-fs-14 font-bold">Pilih pemenang</h3>
                <FilterSelect testId="rfq-award-mode" ariaLabel="Cara memilih" value={awardMode} onChange={setAwardMode}
                  options={[{ key: "full", label: "Satu pemasok untuk semua" }, { key: "line", label: "Per barang" }]} />
              </div>
              {awardMode === "full" ? (
                <KNSelect value={fullSupplier} onValueChange={setFullSupplier} className="field" placeholder="Pilih pemasok pemenang" data-testid="rfq-award-full-select"
                  options={quotedSuppliers.map((s) => ({ value: s.supplier_id, label: `${s.supplier_name}, ${formatCurrency(s.total)}` }))} />
              ) : (rfq.items || []).map((it) => (
                <Isian key={it.line_id} label={`${it.sku}, ${formatQty(it.quantity)} ${it.unit || ""}`}>
                  <KNSelect value={lineAwards[it.line_id] || ""} onValueChange={(v) => setLineAwards((l) => ({ ...l, [it.line_id]: v }))}
                    className="field" placeholder="Pilih pemasok" data-testid={`rfq-award-line-${it.line_id}`}
                    options={quotedSuppliers.filter((s) => priceMap[s.supplier_id]?.[it.line_id] != null)
                      .map((s) => ({ value: s.supplier_id, label: `${s.supplier_name}, ${formatCurrency(priceMap[s.supplier_id][it.line_id])}` }))} />
                </Isian>
              ))}
              {belumDisebut.length > 0 && <Isian label={`Harga penawaran ${belumDisebut.map((s) => s.supplier_name).join(", ")}`}><KNSelect data-testid="rfq-award-price-incl" className="field" value={hargaPpn} onValueChange={setHargaPpn}
                options={[{ value: "", label: "Ikut pengaturan PPN" }, ...PILIHAN_PPN]} /></Isian>}
              <AlasanLebih lebih={lebih} testId="rfq-award-over-reason" />
              <AlasanLebih lebih={jalur} testId="rfq-award-route-reason" />
              {lewatOk && (
                <div className="notice-bar warning" data-testid="rfq-award-expired"><span className="min-w-0">{lewatOk}</span>
                  <Button kecil testId="rfq-award-expired-ok" sibuk={busy} onClick={() => doAward(true)}>Sudah dipastikan, buat PO</Button></div>
              )}
              <div className="flex justify-end">
                <Button jenis="utama" icon={Award} testId="rfq-award-submit" sibuk={busy} onClick={() => doAward()}>Pilih pemenang, buat PO</Button>
              </div>
            </section>
          )}
        </div>
      </DetailPopup>

      <FormModal open={!!quoteFor} onClose={() => { setQuoteFor(null); setErr(""); }} size="md" testId="rfq-quote-form"
        title={`Penawaran ${pemasok.find((s) => s.supplier_id === quoteFor)?.supplier_name || ""}`}
        subtitle={`${rfq.rfq_number}. Harga per satuan; kosong berarti tidak tersedia.`}
        onSubmit={submitQuote} submitLabel="Simpan penawaran" submitTestId="rfq-quote-save" busy={busy} error={quoteFor ? err : ""}>
        <div className="grid gap-3">
          {(rfq.items || []).map((it) => (
            <Isian key={it.line_id} label={`${it.sku} ${it.product_name || ""}, ${formatQty(it.quantity)} ${it.unit || ""}`}>
              <MoneyInput testId={`rfq-quote-price-${it.line_id}`} value={quoteLines[it.line_id] || ""} className="field text-right"
                onChange={(v) => setQuoteLines((q) => ({ ...q, [it.line_id]: v }))} placeholder={`Harga per ${it.unit || "satuan"}`} />
            </Isian>
          ))}
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
            <Isian label="Harga di atas *" className="sm:col-span-2"><KNSelect data-testid="rfq-quote-price-incl" className="field" value={quoteMeta.ppn} placeholder="Sudah atau belum termasuk PPN"
              onValueChange={(v) => setQuoteMeta((m) => ({ ...m, ppn: v }))} options={PILIHAN_PPN} /></Isian>
            <Isian label="Lama kirim (hari)">
              <input type="number" value={quoteMeta.lead_time_days} className="field text-right" data-testid="rfq-quote-lead"
                onChange={(e) => setQuoteMeta((m) => ({ ...m, lead_time_days: e.target.value }))} /></Isian>
            <Isian label="Berlaku sampai">
              <KNDatePicker data-testid="rfq-quote-valid-until" value={quoteMeta.valid_until} onChange={(v) => setQuoteMeta((m) => ({ ...m, valid_until: v }))} /></Isian>
          </div>
        </div>
      </FormModal>
    </>
  );
}
