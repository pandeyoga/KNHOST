/**
 * ImpactPicker — "DAFTAR DAMPAK" (blast-radius picker).
 *
 * Jawaban langsung untuk kekhawatiran pemilik:
 *   "kalau harga master saya koreksi, saya takut SEMUA invoice terpengaruh —
 *    padahal saya hanya ingin mengubah 1 dokumen itu."
 *
 * Alur di layar ini:
 *   1. pilih produk + harga baru → sistem menghitung dokumen terbuka yang terdampak
 *   2. DEFAULT: tidak ada yang tercentang (kecuali dokumen yang sedang dibuka)
 *   3. user mencentang sendiri mana yang ikut dikoreksi
 *   4. dokumen yang invoice-nya sudah terbit TIDAK PERNAH diubah → daftar terpisah
 *   5. setelah dijalankan, sistem MEMBUKTIKAN dokumen tak tercentang tidak berubah
 */
import { useState } from "react";
import Button from "../../../components/Button";
import ErrorNotice from "../../../components/ErrorNotice";
import { Bagian } from "../../../components/Kotak";
import useDaftarLokal from "../../../hooks/useDaftarLokal";
import SearchInput from "../../../components/SearchInput";
import MoneyInput from "../../../components/MoneyInput";
import ProductSelect from "../../../components/ProductSelect";
import PaginationBar from "../../../components/PaginationBar";
import ResponsiveTable from "../../../components/ResponsiveTable";
import StatusBadge from "../../../components/StatusBadge";
import { configApi, errMsg, idNum } from "./configApi";

const rp = (v) => `Rp ${idNum(v, 0)}`;
const beda = (v) => `${v >= 0 ? "+" : ""}${rp(v)}`;
const warna = (v) => (v >= 0 ? "text-kn-success-text" : "text-kn-danger-text");

/** Satu langkah bernomor. `syarat` terisi = langkahnya belum bisa dikerjakan; judulnya tetap terlihat beserta apa yang ditunggu
 *  (pemilik 26 Des, U-14 "sangat kosong"). */
function Langkah({ no, judul, children, testId, syarat = "" }) {
  return (
    <Bagian testId={testId} className={syarat ? "kn-langkah-tunggu" : ""} judul={<span className="inline-flex items-center gap-2"><span className="kn-langkah-no" aria-hidden="true">{no}</span>{judul}</span>}>
      {syarat ? <p className="kn-langkah-syarat" data-testid={`${testId}-syarat`}>{syarat}</p> : <div className="space-y-3">{children}</div>}
    </Bagian>
  );
}

const UNDUH = [{ key: "doc_number", header: "Dokumen" }, { key: "customer_name", header: "Pelanggan" }, { key: "status", header: "Status" }, { key: "total_now", header: "Total sekarang (Rp)", type: "num" },
  { key: "total_new", header: "Total setelah (Rp)", type: "num" }, { key: "delta", header: "Selisih (Rp)", type: "num" }];

export default function ImpactPicker({ selectedEntity, canApply }) {
  const [product, setProduct] = useState(null);
  const productId = product?.id || "";
  const [newPrice, setNewPrice] = useState("");
  const [plan, setPlan] = useState(null);
  const [picked, setPicked] = useState([]);
  const [reason, setReason] = useState("");
  const [err, setErr] = useState("");
  const [busy, setBusy] = useState(false);
  const [result, setResult] = useState(null);

  const loadPlan = async () => {
    setErr(""); setResult(null); setBusy(true);
    try {
      const d = await configApi.impactPreview({
        product_id: productId, new_price: Number(newPrice),
        entity_id: selectedEntity && selectedEntity !== "all" ? selectedEntity : "",
      });
      setPlan(d);
      setPicked(d.default_selected || []);
    } catch (e) {
      setPlan(null);
      setErr(errMsg(e, "Gagal menghitung daftar dampak."));
    } finally { setBusy(false); }
  };

  const apply = async () => {
    setErr(""); setBusy(true);
    try {
      const d = await configApi.impactApply({
        product_id: productId, new_price: Number(newPrice), doc_ids: picked, reason,
        entity_id: selectedEntity && selectedEntity !== "all" ? selectedEntity : "",
      });
      setResult(d);
      await loadPlan();
    } catch (e) {
      setErr(errMsg(e, "Gagal menerapkan koreksi harga."));
    } finally { setBusy(false); }
  };

  const editable = plan?.editable_documents || [];
  const locked = plan?.locked_documents || [];
  const d0 = useDaftarLokal(editable, ["doc_number", "customer_name"]);
  const pickedRows = editable.filter((d) => picked.includes(d.doc_id));
  const pickedDelta = pickedRows.reduce((s, d) => s + Number(d.delta || 0), 0);
  const toggle = (id) =>
    setPicked((prev) => (prev.includes(id) ? prev.filter((x) => x !== id) : [...prev, id]));

  return (
    <div className="space-y-4 text-fs-14" data-testid="cfg-impact-tool">
      <ErrorNotice message={err} onRetry={plan ? loadPlan : undefined} onDismiss={() => setErr("")} />

      <Langkah no={1} judul="Pilih barang dan harga yang benar" testId="cfg-impact-langkah-1">
        <div className="grid grid-cols-1 items-end gap-3 sm:grid-cols-[minmax(0,2fr)_1fr_1fr_auto]">
          <label className="block">
            <span className="field-label">Barang</span>
            <ProductSelect value={productId} label="Pilih barang" triggerTestId="cfg-impact-product"
              onSelect={(p) => { setProduct(p); setPlan(null); setResult(null); }} />
          </label>
          <label className="block">
            <span className="field-label">Harga sekarang</span>
            <input className="field w-full" readOnly value={product ? rp(product.price) : "—"} data-testid="cfg-impact-current-price" />
          </label>
          <label className="block">
            <span className="field-label">Harga yang benar</span>
            <MoneyInput className="field w-full" value={newPrice} onChange={(v) => { setNewPrice(v); setPlan(null); setResult(null); }}
              placeholder="mis. 120.000" testId="cfg-impact-new-price" />
          </label>
          <Button jenis={plan ? "biasa" : "utama"} sibuk={busy && !plan} disabled={!productId || !Number(newPrice) || busy} testId="cfg-impact-check" onClick={loadPlan}>
            Lihat dokumen yang terdampak
          </Button>
        </div>
        {plan && (
          <p data-testid="cfg-impact-summary">
            Harga {rp(plan.price_now)} menjadi <b>{rp(plan.price_new)}</b>, <span className={warna(plan.price_delta)}>{beda(plan.price_delta)} ({idNum(plan.price_delta_pct)}%)</span>.
            {" "}Bisa dikoreksi {plan.summary.editable_count} dokumen, total dampak {rp(plan.summary.editable_delta_total)}. Perlu Nota Kredit atau Debit {plan.summary.note_count.toLocaleString("id-ID")} dokumen.
          </p>
        )}
      </Langkah>

      <Langkah no={2} judul="Pilih dokumen yang ikut dikoreksi" testId="cfg-impact-langkah-2"
        syarat={plan ? "" : "Pesanan dan tagihan yang memakai harga lama tampil di sini. Tidak ada yang tercentang dari awal; Anda memilih sendiri mana yang ikut berubah."}>
        {plan && <>
          <p className="text-kn-text-2" data-testid="cfg-impact-policy">{plan.policy}</p>
          {editable.length > 0 && (
            <div className="flex flex-wrap items-center gap-2">
              <span className="mr-auto">Dipilih <b data-testid="cfg-impact-picked-count">{picked.length}</b> dokumen, dampak {rp(pickedDelta)}</span>
              {editable.length > 20 && <SearchInput value={d0.q} onChange={d0.setQ} placeholder="Cari nomor pesanan atau pelanggan" testId="cfg-impact-cari" />}
              <Button kecil testId="cfg-impact-select-all" onClick={() => setPicked(editable.map((d) => d.doc_id))}>Pilih semua</Button>
              <Button kecil testId="cfg-impact-clear" onClick={() => setPicked([])}>Kosongkan</Button>
              <Button kecil testId="cfg-impact-default" onClick={() => setPicked(plan.default_selected || [])}>Kembali ke pilihan awal</Button>
            </div>
          )}
          <ResponsiveTable testId="cfg-impact-table" terpilih={(d) => picked.includes(d.doc_id)} rowKey="doc_id" what="dokumen" rows={d0.pageRows} filtered={Boolean(d0.q)} onReset={() => d0.setQ("")}
            footer={<PaginationBar {...d0.pager} label="dokumen" testId="cfg-impact-halaman" exportSpec={{ tabel: true }}
              exportConfig={{ columns: UNDUH, rows: d0.pageRows, fetchAll: async () => d0.shown, filename: "dampak-harga" }} />} rowTestId={(d) => `cfg-impact-row-${d.doc_id}`}
            empty={<p className="py-6 text-center text-kn-text-2" data-testid="cfg-impact-empty">Tidak ada dokumen terbuka yang memakai harga barang ini. Harga bisa dikoreksi tanpa mengubah dokumen apa pun.</p>}
            columns={[
              { key: "doc_number", header: "Dokumen", render: (d) => (
                <label className="flex min-h-11 items-center gap-2">
                  <input type="checkbox" className="h-5 w-5 shrink-0" checked={picked.includes(d.doc_id)} onChange={() => toggle(d.doc_id)}
                    data-testid={`cfg-impact-check-${d.doc_id}`} aria-label={`Ikut koreksi ${d.doc_number}`} />
                  <b>{d.doc_number}</b>
                </label>
              ) },
              { key: "customer_name", header: "Pelanggan", mobile: "subtitle", wrap: true, render: (d) => d.customer_name || "—" },
              { key: "lines", header: "Baris", mobileWrap: true, render: (d) => d.lines.map((l, i) => (
                <span key={i} className="block tabular-nums">{idNum(l.quantity)} {l.unit}, {rp(l.price_now)} menjadi {rp(l.price_new)}</span>
              )) },
              { key: "status", header: "Status", mobile: "badge", render: (d) => <StatusBadge status={d.status} domain="order" /> },
              { key: "total_now", header: "Total sekarang", align: "right", render: (d) => rp(d.total_now) },
              { key: "total_new", header: "Total setelah", align: "right", render: (d) => rp(d.total_new) },
              { key: "delta", header: "Selisih", align: "right", mobile: "amount", render: (d) => <span className={warna(d.delta)}>{beda(d.delta)}</span> },
            ]} />

          {locked.length > 0 && (
            <div data-testid="cfg-impact-locked">
              <h4 className="font-semibold">Tidak bisa dikoreksi di sini ({plan.summary.locked_count.toLocaleString("id-ID")})</h4>
              <p className="text-kn-text-2">Angka dokumen yang sudah terbit tidak diubah. Koreksinya lewat Nota Kredit atau Debit.
                {plan.summary.closed_count > plan.summary.closed_shown && ` Menampilkan ${plan.summary.closed_shown} terbaru dari ${plan.summary.closed_count.toLocaleString("id-ID")} pesanan yang sudah selesai atau batal.`}</p>
              <ul className="mt-1 list-disc space-y-0.5 pl-5">
                {locked.map((d) => <li key={d.doc_id} data-testid={`cfg-impact-locked-${d.doc_id}`}><b>{d.doc_number}</b>, {d.lock_reason} (dampak {rp(d.delta)})</li>)}
              </ul>
            </div>
          )}
        </>}
      </Langkah>

      <Langkah no={3} judul="Tulis alasan dan terapkan" testId="cfg-impact-langkah-3"
        syarat={plan ? "" : "Alasan wajib ditulis. Sesudah diterapkan, sistem memeriksa bahwa dokumen yang tidak dicentang tetap sama."}>
          {canApply ? (
            <div className="grid grid-cols-1 items-end gap-3 sm:grid-cols-[minmax(0,1fr)_auto]">
              <label className="block">
                <span className="field-label">Alasan koreksi, wajib diisi</span>
                <input className="field w-full" value={reason} onChange={(e) => setReason(e.target.value)} placeholder="mis. salah input harga barang" data-testid="cfg-impact-reason" />
              </label>
              <Button jenis="utama" sibuk={busy} disabled={!reason.trim()} testId="cfg-impact-apply" onClick={apply}>
                {picked.length ? `Terapkan harga dan koreksi ${picked.length} dokumen` : "Terapkan harga tanpa mengubah dokumen"}
              </Button>
            </div>
          ) : (
            <p className="text-kn-text-2" data-testid="cfg-impact-readonly">Menerapkan koreksi butuh izin mengubah produk. Anda hanya bisa melihat dokumen yang terdampak.</p>
          )}
      </Langkah>

      {result && (
        <div className={`notice-bar ${result.untouched_verified ? "success" : "warning"} !block space-y-1`} role="status" data-testid="cfg-impact-result">
          <h4 className="font-semibold">Hasil koreksi harga</h4>
          <p>Harga {rp(result.price_before)} menjadi <b>{rp(result.price_after)}</b></p>
          <p>Dokumen diubah <b>{result.changed_documents.length}</b></p>
          {result.changed_documents.map((c) => <p key={c.doc_id} className="pl-4">{c.doc_number}, {rp(c.total_before)} menjadi {rp(c.total_after)}</p>)}
          <p data-testid="cfg-impact-verified">
            Dokumen lain <b>{result.untouched_documents.length}</b>, {result.untouched_verified ? "sudah diperiksa dan tidak berubah." : `perhatian: ${result.violations.join(", ")} ternyata berubah.`}
          </p>
          {result.needs_credit_note.length > 0 && <p>Perlu Nota Kredit atau Debit <b>{result.needs_credit_note.length}</b> dokumen</p>}
          <Button kecil jenis="teks" testId="cfg-impact-refresh" onClick={loadPlan}>Muat ulang daftar</Button>
        </div>
      )}
    </div>
  );
}
