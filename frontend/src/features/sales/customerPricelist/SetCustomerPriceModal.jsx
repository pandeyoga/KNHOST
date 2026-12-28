/**
 * SetCustomerPriceModal (F1b) — tetapkan harga pelanggan satu pelanggan × satu produk.
 * UAT 24 Okt (audit UI tahap 2) — G2-11: satu istilah "Harga Pelanggan" (dulu "Harga Langganan" di pop-up
 * sementara layar menulis "Harga per Pelanggan"/"HARGA PELANGGAN"; keputusan glosarium akhir K-13).
 *
 * Yang penting di layar ini: pengguna melihat **batas bawah** (harga PT / biaya pokok)
 * dan diberi tahu SEBELUM menyimpan bahwa harganya akan masuk antrean persetujuan.
 * Angka & alasannya diambil dari `/customer-prices/floor` — sumber yang SAMA dengan
 * keputusan server, jadi peringatan di layar tidak mungkin berbeda.
 */
import { useCallback, useEffect, useState } from "react";
import KNDatePicker from "@/components/KNDatePicker";
import MoneyInput from "@/components/MoneyInput";
import axios, { API } from "../../../services/apiClient";
import FormModal from "../../../components/FormModal";
import { apiErrorText } from "../../../utils/apiError";
import { Field, Hint } from "../../rnd/RndField";
import { formatCurrency, formatQty, todayWib } from "../../../utils/formatters";
import useSimpanUsang from "../../../hooks/useSimpanUsang";
import { teksBaku } from "../../../utils/decimalInput";
import { parseMoney } from "../../../utils/parseMoney";
import { ajukanHargaPelanggan, alasanKurang } from "../../pricing/ajukanHarga";

export default function SetCustomerPriceModal({
  row, customer, entityId, onClose, onSaved, pengaju = false,   // A14 — hanya boleh mengajukan: alasan & bukti wajib, manajer memutus
}) {
  const today = todayWib();
  const [price, setPrice] = useState(row.customer_price != null ? teksBaku(row.customer_price) : "");
  const [validFrom, setValidFrom] = useState(today);
  const [validUntil, setValidUntil] = useState("");
  const [note, setNote] = useState("");
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState("");
  const [floor, setFloor] = useState(null);
  const [checking, setChecking] = useState(false);
  const [bukti, setBukti] = useState(null);
  const [alasan, setAlasan] = useState("");   // C16 — hanya diminta bila penjagaan persetujuannya dimatikan

  // P1-C — harga pelanggan yang tampil saat layar ini dibuka ikut dikirim: sudah diganti orang lain → diberi tahu dulu.
  const [dilihat] = useState({ sell_price: row.customer_price ?? null });
  const usang = useSimpanUsang(dilihat, { terapkan: (p) => setPrice(p.sell_price != null ? teksBaku(p.sell_price) : "") });
  const numPrice = parseMoney(price);

  const checkFloor = useCallback(async (value) => {
    setChecking(true);
    try {
      const params = { product_id: row.product_id, entity_id: entityId };
      if (value > 0) params.price = value;
      const res = await axios.get(`${API}/customer-prices/floor`, { params });
      setFloor(res.data || null);
    } catch {
      setFloor(null);
    } finally {
      setChecking(false);
    }
  }, [row.product_id, entityId]);

  useEffect(() => { checkFloor(0); }, [checkFloor]);
  useEffect(() => {
    if (!(numPrice > 0)) return undefined;
    const t = setTimeout(() => checkFloor(numPrice), 400);
    return () => clearTimeout(t);
  }, [numPrice, checkFloor]);

  const willNeedApproval = !!(floor && numPrice > 0 && floor.needs_approval);
  const belowNoGuard = !!(floor && numPrice > 0 && floor.below_floor && !floor.needs_approval);

  const save = async () => {
    if (!(numPrice > 0)) { setError("Harga jual harus lebih dari 0."); return; }
    if (pengaju && alasanKurang(note)) { setError("Alasan pengajuan wajib diisi."); return; }
    if (pengaju && !bukti) { setError("Bukti (tangkapan chat atau penawaran) wajib dilampirkan."); return; }
    setSaving(true); setError(""); usang.lupakan();
    try {
      onSaved(await ajukanHargaPelanggan({
        customer_id: customer.id, product_id: row.product_id, sell_price: numPrice,
        entity_id: entityId, valid_from: validFrom, valid_until: validUntil, note, alasan, dilihat: usang.acuan(),
      }, bukti));
    } catch (e) {
      if (!usang.tangkap(e)) setError(apiErrorText(e, "Gagal menyimpan harga pelanggan."));
      setSaving(false);
    }
  };

  return (
    <FormModal open onClose={onClose} title={`Harga pelanggan ${customer.name}`} subtitle={`${row.product_name} (${row.sku})`} testId="cpl-setprice-modal"
      onSubmit={save} submitTestId="cpl-setprice-save" busy={saving} error={error} usang={usang} submitLabel={pengaju ? "Ajukan" : willNeedApproval ? "Simpan dan ajukan" : "Simpan harga"}>
      <div className="space-y-3">
        <p className="text-fs-14 text-kn-text-2">
          Harga umum {formatCurrency(row.global_price)} per {row.base_unit}{row.entity_price != null && `, harga PT ${formatCurrency(row.entity_price)}`}
        </p>
        {floor && (
          <dl data-testid="cpl-floor-info" className="grid grid-cols-1 gap-2 text-fs-14 sm:grid-cols-3">
            {/* G1-E — tanpa izin lihat harga pokok server tidak mengirim HPP dan batas yang berasal darinya. */}
            <Fact label="Batas bawah" testId="cpl-floor-value" value={floor.floor > 0 ? formatCurrency(floor.floor)
              : floor.floor === undefined ? "Diperiksa saat harga diisi" : "—"} />
            {floor.hpp !== undefined && <Fact label="Harga pokok" value={floor.hpp > 0 ? formatCurrency(floor.hpp) : "Belum ada"} />}
            <Fact label="Dasar batas" value={floor.basis_label} />
          </dl>
        )}
        <Field label={`Harga pelanggan per ${row.base_unit}`}>
          <MoneyInput testId="cpl-input-price" placeholder="Contoh: 165.000" value={price} onChange={(v) => setPrice(v)} autoFocus />
          {checking && <span className="mt-1 block text-fs-12 text-kn-text-2">Memeriksa batas bawah…</span>}
        </Field>
        {pengaju && <Hint testId="cpl-pengaju">Harga ini diputus manajer. Selama menunggu, toko tetap memakai harga sekarang ({formatCurrency(row.effective_price)}).</Hint>}
        {row.special_price != null && (
          <Hint tone="warn" testId="cpl-ganti-khusus">Harga khusus {formatCurrency(row.special_price)} toko ini{row.min_quantity > 0 ? ` (paling sedikit ${formatQty(row.min_quantity)} ${row.base_unit})` : ""} digantikan harga baru ini begitu berlaku.</Hint>
        )}
        {!pengaju && willNeedApproval && (
          <Hint tone="warn" testId="cpl-approval-warning">
            <b>Harga ini perlu persetujuan manajer.</b> {(floor.reasons || []).join(" ")} Sesudah disimpan harganya belum berlaku; pengajuannya
            muncul di Persetujuan Harga dan diputuskan manajer atau admin selain Anda.
          </Hint>
        )}
        {belowNoGuard && <>
          <Hint tone="warn" testId="cpl-below-noguard"><b>Di bawah batas, tetapi penjagaan harga sedang dimatikan.</b> Harga langsung berlaku. {floor.summary}</Hint>
          <Field label="Alasan (wajib bila di bawah harga pokok)"><input data-testid="cpl-input-alasan" className="field" value={alasan} onChange={(e) => setAlasan(e.target.value)} /></Field>
        </>}
        {!pengaju && floor && numPrice > 0 && !floor.below_floor && (
          <p data-testid="cpl-price-ok" className="text-fs-14 text-kn-success-text">
            Aman, langsung berlaku.{floor.margin_pct != null && ` Margin terhadap harga pokok ${formatQty(floor.margin_pct)}%.`}
          </p>
        )}
        <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
          <div><span className="field-label">Berlaku mulai</span><KNDatePicker data-testid="cpl-input-from" value={validFrom} onChange={setValidFrom} /></div>
          <div><span className="field-label">Berlaku sampai (boleh kosong)</span><KNDatePicker data-testid="cpl-input-until" value={validUntil} onChange={setValidUntil} /></div>
        </div>
        <Field label={pengaju ? "Alasan *" : "Catatan (boleh kosong)"}>
          <input data-testid="cpl-input-note" className="field" placeholder="Contoh: kesepakatan kontrak 2026" value={note} onChange={(e) => setNote(e.target.value)} />
        </Field>
        {(pengaju || willNeedApproval) && (
          <Field label={pengaju ? "Bukti chat atau penawaran *" : "Bukti (boleh kosong)"}>
            <input type="file" accept="image/*,.pdf" data-testid="cpl-input-bukti" className="field" onChange={(e) => setBukti(e.target.files?.[0] || null)} />
          </Field>
        )}
      </div>
    </FormModal>
  );
}

const Fact = ({ label, value, testId }) => <div data-testid={testId}><dt className="text-fs-12 text-kn-text-2">{label}</dt><dd className="font-semibold">{value}</dd></div>;
