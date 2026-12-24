/**
 * FASE G-6 — Wizard TERBITKAN TRANSAKSI ANTAR-PT.
 *
 * Bawaan: mode harga `fixed_price` (harga dari kontrak internal). Bila barangnya
 * belum berharga di kontrak aktif → backend MENOLAK dengan kalimat menuntun,
 * dan user bisa beralih ke mode manual (override unit_price) tanpa kontrak.
 *
 * Fase 3 · P4 (L-03) — overlay `fixed inset-0` buatan sendiri → `FormModal` baku; tombol hitam "Terbitkan" →
 * `primary-button` biru standar (satu gaya tombol di semua pop-up antar-PT). Isian tidak berubah.
 *
 * PK-30 (IC-10) — harga per baris, Mode harga, dan Mode PPN hanya bisa diubah pemegang izin
 * `interco.override_terms` (`canOverride`); bawaannya = pengaturan PT penjual (`GET /api/interco/meta`). Begitu salah
 * satunya berbeda dari bawaan, isian wajib **Alasan mengubah harga/PPN** muncul (server menolak tanpa izin/alasan).
 */
import { useEffect, useState } from "react";
import { ArrowLeftRight, Plus, Trash2 } from "lucide-react";
import axios, { API } from "../../../services/apiClient";
import FormModal from "../../../components/FormModal";
import { KNSelect } from "../../../components/KNSelect";
import ErrorNotice from "../../../components/ErrorNotice";
import { formatCurrency } from "../../../utils/formatters";
import { apiErrorText } from "../../../utils/apiError";
import { moneyPost } from "../../../utils/moneyRequest";
import useIntentKey from "../../../hooks/useIntentKey";
import { PRICING_MODES, PPN_MODES } from "./intercoApi";

export default function IntercoCreateModal({
  entities = [], currentEntityId = "", onClose, onCreated, canOverride = false, onOpenContract,
}) {
  const [seller, setSeller] = useState(currentEntityId || (entities[0]?.id || ""));
  const [buyer, setBuyer] = useState("");
  // PK-30 — "" = ikuti pengaturan PT penjual (nilai bawaan dibaca server); isian lain = menyimpang dari bawaan.
  const [pricingMode, setPricingMode] = useState("");
  const [ppnMode, setPpnMode] = useState("");
  const [defaults, setDefaults] = useState({});
  const [overrideReason, setOverrideReason] = useState("");
  const [items, setItems] = useState([{ product_id: "", quantity: 1, unit_price: "" }]);
  const [products, setProducts] = useState([]);
  // Keputusan pemilik K-10 (26 Okt) — bawaan TIDAK tercentang: transaksi baru lahir sebagai draf (tanpa jurnal);
  // langsung konfirmasi (post jurnal) harus dipilih sadar. Sama dengan bawaan server (`submit_now=False`).
  const [submitNow, setSubmitNow] = useState(false);
  const [notes, setNotes] = useState("");
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  // PK-12 — satu niat terbit = satu Idempotency-Key: klik ganda / kirim ulang sesudah koneksi putus tidak menerbitkan
  // dokumen kembar dua kali.
  const intent = useIntentKey("ic-trx");

  useEffect(() => {
    axios.get(`${API}/products`, { params: { limit: 500 } })
      .then((r) => {
        const list = Array.isArray(r.data) ? r.data : (r.data.items || []);
        setProducts(list);
      })
      .catch(() => setProducts([]));
  }, []);

  useEffect(() => {
    let batal = false;
    axios.get(`${API}/interco/meta`, { params: { seller_entity_id: seller || undefined } })
      .then((r) => { if (!batal) setDefaults((r.data && r.data.defaults) || {}); })
      .catch(() => { if (!batal) setDefaults({}); });
    return () => { batal = true; };
  }, [seller]);

  const entOptions = entities
    .filter((e) => e.status !== "inactive")
    .map((e) => ({
      value: e.id,
      label: e.short_name || e.legal_name || e.name || e.id,
    }));

  const prodOptions = products.map((p) => ({
    value: p.id,
    label: `${p.sku || ""} · ${p.name || ""}`,
  }));

  const setItem = (i, patch) =>
    setItems((prev) => prev.map((it, idx) => (idx === i ? { ...it, ...patch } : it)));
  const addLine = () =>
    setItems((prev) => [...prev, { product_id: "", quantity: 1, unit_price: "" }]);
  const removeLine = (i) =>
    setItems((prev) => prev.length > 1 ? prev.filter((_, idx) => idx !== i) : prev);

  // UAT 24 Okt (audit UI tahap 2) — G1-30: PT sendiri tidak muncul sebagai lawan; tombol utama nonaktif
  // sampai isian wajib lengkap (PT penjual, PT pembeli berbeda, ≥1 baris produk ber-qty).
  const buyerOptions = entOptions.filter((o) => o.value !== seller);
  const sellerOptions = entOptions.filter((o) => o.value !== buyer);
  const validLines = items.filter((it) => it.product_id && (parseFloat(it.quantity) || 0) > 0).length;
  // PK-30 — menyimpang dari bawaan: mode dipilih & berbeda dari pengaturan PT penjual, atau harga diketik.
  const pricingChanged = !!pricingMode && pricingMode !== defaults.pricing_mode;
  const ppnChanged = !!ppnMode && ppnMode !== defaults.ppn_mode;
  const priceChanged = items.some((it) => it.product_id && String(it.unit_price ?? "").trim() !== "");
  const termsChanged = canOverride && (pricingChanged || ppnChanged || priceChanged);
  const reasonOk = !termsChanged || overrideReason.trim().length >= 5;
  const canSubmit = !!seller && !!buyer && seller !== buyer && validLines > 0 && reasonOk;
  const labelOf = (list, v) => (list.find((o) => o.value === v) || {}).label;
  const pricingOptions = [{ value: "", label: `Ikuti pengaturan PT penjual${defaults.pricing_mode
    ? ` (${labelOf(PRICING_MODES, defaults.pricing_mode) || defaults.pricing_mode})` : ""}` }, ...PRICING_MODES];
  const ppnOptions = [{ value: "", label: `Ikuti pengaturan PT penjual${defaults.ppn_mode
    ? ` (${labelOf(PPN_MODES, defaults.ppn_mode) || defaults.ppn_mode})` : ""}` }, ...PPN_MODES];

  const subtotalPreview = items.reduce(
    (s, it) => s + (parseFloat(it.quantity) || 0) * (parseFloat(it.unit_price) || 0), 0);

  const submit = async () => {
    setErr("");
    if (!seller || !buyer) { setErr("PT penjual dan pembeli wajib dipilih."); return; }
    if (seller === buyer) { setErr("PT penjual dan pembeli harus berbeda."); return; }
    const cleanItems = items
      .filter((it) => it.product_id && (parseFloat(it.quantity) || 0) > 0)
      .map((it) => ({
        product_id: it.product_id,
        quantity: parseFloat(it.quantity),
        unit_price: !canOverride || it.unit_price === "" ? null : parseFloat(it.unit_price),
      }));
    if (cleanItems.length === 0) {
      setErr("Minimal satu baris produk dengan jumlah > 0."); return;
    }
    setBusy(true);
    try {
      const body = {
        seller_entity_id: seller,
        buyer_entity_id: buyer,
        pricing_mode: canOverride && pricingChanged ? pricingMode : "",
        ppn_mode: canOverride && ppnChanged ? ppnMode : "",
        ...(termsChanged ? { override_reason: overrideReason.trim() } : {}),
        items: cleanItems,
        submit_now: submitNow,
        notes,
      };
      await intent.send(body, (k) => moneyPost(`${API}/interco/transactions`, body, k));
      onCreated?.();
    } catch (e) { setErr(apiErrorText(e)); }
    finally { setBusy(false); }
  };

  return (
    <FormModal open onClose={onClose} size="lg" icon={ArrowLeftRight} testId="interco-create-modal" busy={busy}
      title="Transaksi Antar-PT Baru" subtitle="Dokumen kembar akan terbit di kedua PT."
      footer={(
        <div className="flex flex-wrap items-center justify-end gap-2">
          {!reasonOk ? (
            <span className="text-fs-12 text-kn-warning-text" data-testid="interco-create-reason-needed">
              Isi alasan mengubah harga/PPN (minimal 5 huruf) untuk menerbitkan.
            </span>
          ) : !canSubmit && (
            <span className="text-fs-12 text-kn-text-2" data-testid="interco-create-incomplete">
              Lengkapi PT penjual, PT pembeli, dan minimal satu baris produk.
            </span>
          )}
          <button type="button" onClick={onClose} data-testid="interco-create-cancel" className="secondary-button"
            disabled={busy}>
            Batal
          </button>
          <button
            type="button"
            onClick={submit}
            disabled={busy || !canSubmit}
            title={canSubmit ? undefined : (reasonOk ? "Lengkapi PT penjual, PT pembeli, dan minimal satu baris produk"
              : "Isi alasan mengubah harga/PPN (minimal 5 huruf)")}
            data-testid="interco-create-submit"
            className="primary-button"
          >
            {busy ? "Menerbitkan..." : "Terbitkan Transaksi"}
          </button>
        </div>
      )}>
      <div className="space-y-5">
        {err && <ErrorNotice message={err} onDismiss={() => setErr("")} />}
        <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
          <Field label="PT Penjual" required hint="menerbitkan Pesanan Jual + Surat Jalan + Faktur internal">
            <KNSelect value={seller} onValueChange={setSeller} options={sellerOptions} placeholder="Pilih PT penjual" data-testid="interco-create-seller" />
          </Field>
          <Field label="PT Pembeli" required hint="menerbitkan Pesanan Beli internal + Tagihan internal">
            <KNSelect value={buyer} onValueChange={setBuyer} options={buyerOptions} placeholder="Pilih PT pembeli" data-testid="interco-create-buyer" />
          </Field>
          {/* Pola UI 16 Nov (M35) — "Kontrak Internal" bukan lagi tombol buat kedua di kepala layar: harga tetap dibutuhkan
              tepat saat menerbitkan transaksi, jadi pintunya di sini (pop-up ini ditutup, wizard kontrak dibuka). */}
          <Field label="Mode Harga" hint={(
            <>
              {canOverride ? "Harga tetap: diambil dari kontrak internal yang aktif"
                : "Mengikuti pengaturan PT penjual. Mengubahnya butuh akses 'Ubah harga/PPN di luar kontrak'."}
              {onOpenContract && (
                <>
                  {" · "}
                  <button type="button" className="link-button" data-testid="interco-open-contract-btn"
                    onClick={() => onOpenContract({ seller, buyer })}>Buat kontrak internal</button>
                </>
              )}
            </>
          )}>
            <KNSelect value={pricingMode} onValueChange={setPricingMode} options={pricingOptions}
              disabled={!canOverride} data-testid="interco-create-pricing" />
          </Field>
          <Field label="Mode PPN" hint="Ikut PKP: mengikuti status PKP PT penjual; PT penjual bukan PKP tidak boleh memungut PPN">
            <KNSelect value={ppnMode} onValueChange={setPpnMode} options={ppnOptions}
              disabled={!canOverride} data-testid="interco-create-ppn" />
          </Field>
        </div>

        <div>
          <div className="flex items-center justify-between mb-2">
            <h3 className="text-fs-13 font-medium text-kn-text">Barang <span className="text-kn-danger-text">*</span></h3>
            <button
              type="button"
              onClick={addLine}
              data-testid="interco-create-add-line"
              className="inline-flex items-center gap-1 px-2.5 py-1 text-fs-12 rounded-md border border-kn-divider hover:bg-kn-neutral-soft"
            >
              <Plus size={12} /> Tambah baris
            </button>
          </div>
          <div className="space-y-2">
            <div className="grid grid-cols-12 gap-2 text-fs-12 font-semibold text-kn-text-2" data-testid="interco-create-line-head">
              <span className="col-span-6">Produk</span><span className="col-span-2">Qty</span>
              <span className="col-span-3">Harga satuan</span><span className="col-span-1" />
            </div>
            {items.map((it, i) => (
              <div key={i} className="grid grid-cols-12 gap-2 items-start" data-testid={`interco-create-line-${i}`}>
                <div className="col-span-6">
                  <KNSelect
                    value={it.product_id}
                    onValueChange={(v) => setItem(i, { product_id: v })}
                    options={prodOptions}
                    placeholder="Pilih produk"
                  />
                </div>
                <input
                  type="number"
                  min="0"
                  step="0.01"
                  value={it.quantity}
                  onChange={(e) => setItem(i, { quantity: e.target.value })}
                  placeholder="Qty"
                  data-testid={`interco-create-qty-${i}`}
                  className="col-span-2 px-3 py-2 text-fs-13 border border-kn-divider rounded-lg focus:outline-none focus:border-kn-action"
                />
                <input
                  type="number"
                  min="0"
                  step="0.01"
                  value={canOverride ? it.unit_price : ""}
                  onChange={(e) => setItem(i, { unit_price: e.target.value })}
                  placeholder={canOverride ? "Kosong = dari kontrak" : "Dari kontrak"}
                  disabled={!canOverride}
                  title={canOverride ? undefined : "Harga mengikuti kontrak internal"}
                  data-testid={`interco-create-price-${i}`}
                  className="col-span-3 px-3 py-2 text-fs-13 border border-kn-divider rounded-lg focus:outline-none focus:border-kn-action"
                />
                <button
                  type="button"
                  onClick={() => removeLine(i)}
                  disabled={items.length <= 1}
                  className="col-span-1 p-2 text-kn-text-2 hover:text-kn-danger-text disabled:opacity-30"
                  data-testid={`interco-create-remove-${i}`}
                >
                  <Trash2 size={15} />
                </button>
              </div>
            ))}
          </div>
          {!canOverride && (
            <p className="mt-2 text-fs-12 text-kn-text-2" data-testid="interco-create-price-locked">
              Harga dan mode PPN mengikuti kontrak internal dan pengaturan PT penjual. Mengubahnya butuh akses
              {" "}&lsquo;Ubah harga/PPN di luar kontrak&rsquo;.
            </p>
          )}
          <div className="mt-3 text-right text-fs-13 text-kn-text-2">
            Perkiraan subtotal: <span className="font-medium text-kn-text tabular-nums">{formatCurrency(subtotalPreview)}</span>
            <span className="text-fs-12 ml-1">(final dihitung sistem)</span>
          </div>
        </div>

        {termsChanged && (
          <Field label="Alasan mengubah harga/PPN" required
            hint="Harga atau PPN berbeda dari kontrak/pengaturan PT penjual. Alasan tercatat di dokumen dan jejak audit.">
            <textarea
              value={overrideReason}
              onChange={(e) => setOverrideReason(e.target.value)}
              rows={2}
              data-testid="interco-create-override-reason"
              className="field w-full"
            />
          </Field>
        )}

        <Field label="Catatan (opsional)">
          <textarea
            value={notes}
            onChange={(e) => setNotes(e.target.value)}
            rows={2}
            data-testid="interco-create-notes"
            className="w-full px-3 py-2 text-fs-13 border border-kn-divider rounded-lg focus:outline-none focus:border-kn-action"
          />
        </Field>

        <label className="flex items-center gap-2 text-fs-13 text-kn-neutral cursor-pointer">
          <input
            type="checkbox"
            checked={submitNow}
            onChange={(e) => setSubmitNow(e.target.checked)}
            data-testid="interco-create-submit-now"
          />
          Langsung dikonfirmasi (post jurnal & saldo antar-PT segera bergerak)
        </label>
        <p className="-mt-4 pl-6 text-fs-12 text-kn-text-2" data-testid="interco-create-submit-now-hint">
          {submitNow
            ? "Jurnal diposting saat diterbitkan."
            : "Tidak dicentang: disimpan sebagai draf tanpa jurnal — konfirmasi nanti dari daftar transaksi."}
        </p>
      </div>
    </FormModal>
  );
}

function Field({ label, hint, required = false, children }) {
  return (
    <div>
      <label className="block text-fs-12 font-medium text-kn-neutral mb-1">{label}{required && <span className="text-kn-danger-text"> *</span>}</label>
      {children}
      {hint && <div className="text-fs-12 text-kn-text-2 mt-1">{hint}</div>}
    </div>
  );
}
