/**
 * DecideModal — pilih SUPPLIER PEMENANG sample (ACC sampling).
 * DI SINI (bukan di awal) nama & kode warna versi supplier diisi, lalu master data yang
 * terbentuk ditampilkan terang-terangan: kontrak harga · barang supplier · warna supplier di pustaka
 * warna · (opsional) ACC spesifikasi → SKU produk lahir sebagai varian induk.
 */
import { useEffect, useState } from "react";
import MoneyInput from "@/components/MoneyInput";
import { Boxes, FileSignature, Package, Palette, Trophy } from "lucide-react";
import FormModal from "../../components/FormModal";
import { colorText, sampleColors } from "../../components/OrderBrief";   // G1-A
import KNSelect from "../../components/KNSelect";
import { formatCurrency } from "../../utils/formatters";
import { Field, Footer, Hint } from "./RndField";
import { sampleTypesOf } from "./sampleTypeMeta";
import { sampleRequiredTests } from "./rndApi";
import KodeSkuAcc, { modeSkuAcc, perluSkuAcc, skuKirimAcc } from "./KodeSkuAcc";

export default function DecideModal({ sample, reasons, onClose, onConfirm, busy, error = "", canApproveSpec = true, specApprovers = "" }) {
  const accBySupplier = {};
  (sample.rounds || []).forEach((r) => { if (r.result === "acc") accBySupplier[r.supplier_id] = r; });
  const candidates = (sample.participants || []).filter((p) => accBySupplier[p.supplier_id]);
  const isRevalidation = sample.purpose === "revalidation";
  const spec = isRevalidation ? null : (sample.spec || null);
  const specOpen = !!spec && ["draft", "review"].includes(spec.status);
  const kodeSku = sample.master_data?.kode_sku || null;   // KODE (R-12) — cara SKU lahir saat ACC spesifikasi
  const hasColor = !!sample.color_target?.color_id;
  const isLabdip = sampleTypesOf(sample).includes("labdip");

  const [supplierId, setSupplierId] = useState(candidates[0]?.supplier_id || "");
  const [reasonCode, setReasonCode] = useState(reasons?.[0]?.value || "");
  const [price, setPrice] = useState("");
  const [supplierSku, setSupplierSku] = useState("");
  const [supplierUom, setSupplierUom] = useState(sample.unit || "");
  const [moq, setMoq] = useState("");
  const [lead, setLead] = useState("");
  const [note, setNote] = useState("");
  const [tariffMode, setTariffMode] = useState("per_proses");   // MP-T3 (K-68) — pemenang mitra makloon
  const [colorName, setColorName] = useState("");
  const [supplierItemName, setSupplierItemName] = useState("");
  const [colorCode, setColorCode] = useState("");
  // 23 Okt — peran di luar kebijakan ACC spesifikasi (mis. MD) tidak ditawari centang ini: dulu tercentang bawaan →
  // server menolak sebagian → "SKU gagal lahir" merah padahal itu memang menunggu Manajer.
  const [approveSpec, setApproveSpec] = useState(specOpen && canApproveSpec);
  const [productSku, setProductSku] = useState(spec?.sku_hint || "");
  const [productName, setProductName] = useState(spec?.title || "");
  const skuLahir = { otomatis: "kode otomatis dari induk", konsep: kodeSku?.sku || "SKU konsep",
    tanpa_induk: "belum bisa — pilih induk artikel dulu" }[modeSkuAcc(kodeSku)] || productSku || "isi kode SKU";

  const [gap, setGap] = useState(null);
  const [override, setOverride] = useState("");
  useEffect(() => {
    if (!supplierId) { setGap(null); return; }
    sampleRequiredTests(sample.id, { supplier_id: supplierId }).then(setGap).catch(() => setGap(null));
  }, [sample.id, supplierId]);
  const missingTests = gap?.missing || [];
  const overrideOk = !missingTests.length || override.trim().length >= 5;

  const supplier = candidates.find((p) => p.supplier_id === supplierId);
  const isMakloon = supplier?.partner_kind === "makloon";   // MP-T3 — kontrak makloon + rute makloon, tanpa barang supplier
  const colorOk = !hasColor || !isLabdip || colorName.trim() || colorCode.trim();

  const missing = [!supplierId && "supplier pemenang", !reasonCode && "alasan keputusan", !price && "harga kesepakatan",
    !colorOk && "nama/kode warna versi supplier (labdip)", !overrideOk && "alasan karena uji wajib belum ACC",
    spec && specOpen && approveSpec && perluSkuAcc(kodeSku) && productSku.trim().length < 3 && "kode SKU produk (induk berkode format lama)"].filter(Boolean);
  const body = {
    supplier_id: supplierId, reason_code: reasonCode, note,
    price: price || 0, supplier_sku: supplierSku, supplier_uom: supplierUom, supplier_item_name: supplierItemName,
    moq: moq || 0, lead_time_days: lead || 0,
    supplier_color_name: colorName, supplier_color_code: colorCode,
    approve_spec: !!(spec && specOpen && approveSpec), product_sku: skuKirimAcc(kodeSku, productSku), product_name: productName,
    override_reason: missingTests.length ? override : "",
    tariff_mode: isMakloon ? tariffMode : "",
  };
  return (
    <FormModal open onClose={onClose} size="lg" testId="decide-modal" icon={Trophy} error={error}
      title="ACC Sampling · Pilih Supplier Pemenang" subtitle={`${sample.number} · ${sample.title}`}
      footer={<div className="flex flex-wrap items-center justify-end gap-2">
        {/* Cek UI UAT v3 (S13) — tombol nonaktif dulu tanpa keterangan apa yang kurang (mis. alasan keputusan). */}
        {missing.length > 0 && <p className="text-[11px] text-[#B42318]" data-testid="decide-missing">Lengkapi: {missing.join(", ")}</p>}
        <Footer onClose={onClose} onConfirm={() => onConfirm(body)} busy={busy} icon={Trophy} testId="decide-confirm"
          confirmLabel="ACC & bentuk master data" disabled={missing.length > 0}
          title={missing.length ? `Lengkapi: ${missing.join(", ")}` : ""} /></div>}>
      <div className="grid gap-3">
          {candidates.length === 0 ? (
            <Hint tone="warn" testId="decide-no-candidate">Belum ada supplier yang hasilnya <b>ACC</b>. Nilai dulu hasil sample-nya — pemenang hanya boleh dipilih dari supplier yang sudah ACC.</Hint>
          ) : (
            <div className="grid grid-cols-1 gap-3 lg:grid-cols-[minmax(0,1.1fr)_minmax(260px,0.9fr)]">
              <div className="space-y-3">
                <Block step={1} title="Keputusan">
                  <Field label="Supplier pemenang *">
                    <KNSelect data-testid="decide-supplier" className="field" value={supplierId}
                      options={candidates.map((p) => ({ value: p.supplier_id, label: `${p.supplier_name} · skor ${accBySupplier[p.supplier_id]?.score ?? "—"}` }))}
                      onValueChange={setSupplierId} />
                  </Field>
                  <Field label="Alasan keputusan *">
                    <KNSelect data-testid="decide-reason" className="field" value={reasonCode}
                      options={(reasons || []).map((r) => ({ value: r.value, label: r.label }))} onValueChange={setReasonCode} />
                  </Field>
                  {missingTests.length > 0 && (
                    <div data-testid="decide-required-tests-warning">
                      <Hint tone="warn">Uji wajib belum ACC untuk supplier ini: <b>{missingTests.join(", ")}</b>. Keputusan tetap boleh, tetapi alasan wajib diisi dan tercatat di riwayat.</Hint>
                      <Field label="Alasan melanjutkan tanpa uji lengkap *">
                        <textarea className="field" rows={2} data-testid="decide-override-reason" value={override} onChange={(e) => setOverride(e.target.value)}
                          placeholder="mis. Handfeel disetujui pelanggan langsung saat kunjungan" />
                      </Field>
                    </div>
                  )}
                  <Field label="Catatan">
                    <input className="field" data-testid="decide-note" value={note} onChange={(e) => setNote(e.target.value)} placeholder="mis. ΔE 0.9 paling dekat" />
                  </Field>
                </Block>

                <Block step={2} title="Data supplier (diisi saat ACC — bukan di awal)">
                  <div className="grid grid-cols-1 gap-2.5 sm:grid-cols-2">
                    {isMakloon && (
                      <Field label="Cara tarif mitra makloon">
                        <select className="field" data-testid="decide-tariff-mode" value={tariffMode} onChange={(e) => setTariffMode(e.target.value)}>
                          <option value="per_proses">Per proses (harga per satuan kain)</option>
                          <option value="borongan">Borongan (satu harga per lot)</option>
                        </select>
                      </Field>
                    )}
                    <Field label={isMakloon && tariffMode === "borongan" ? "Harga borongan per lot (Rp) *" : "Harga kesepakatan per satuan (Rp) *"}>
                      <MoneyInput className="field" testId="decide-price" value={price} onChange={(v) => setPrice(v)} placeholder="42500" />
                    </Field>
                    <Field label="Kode barang versi supplier">
                      <input className="field" data-testid="decide-supplier-sku" value={supplierSku} onChange={(e) => setSupplierSku(e.target.value)} placeholder="SUP-KTN-135" />
                    </Field>
                    <Field label="Nama barang versi supplier">
                      <input className="field" data-testid="decide-supplier-item-name" value={supplierItemName} onChange={(e) => setSupplierItemName(e.target.value)} placeholder="mis. Rayon Milano 3876" />
                    </Field>
                    {(
                      <>
                        <Field label={`Nama warna versi supplier${isLabdip && hasColor ? " *" : ""}`}>
                          <input className="field" data-testid="decide-supplier-color-name" value={colorName} onChange={(e) => setColorName(e.target.value)} placeholder="mis. Navy 07" />
                        </Field>
                        <Field label={`Kode warna versi supplier${isLabdip && hasColor ? " *" : ""}`}>
                          <input className="field" data-testid="decide-supplier-color-code" value={colorCode} onChange={(e) => setColorCode(e.target.value)} placeholder="mis. NV-07" />
                        </Field>
                      </>
                    )}
                    <Field label="Satuan supplier"><input className="field" data-testid="decide-supplier-uom" value={supplierUom} onChange={(e) => setSupplierUom(e.target.value)} placeholder="meter" /></Field>
                    <Field label="MOQ"><input className="field" data-testid="decide-moq" value={moq} onChange={(e) => setMoq(e.target.value)} placeholder="100" /></Field>
                    <Field label="Lead time (hari)"><input className="field" data-testid="decide-lead" value={lead} onChange={(e) => setLead(e.target.value)} placeholder="14" /></Field>
                  </div>
                  {hasColor && (
                    <p className="mt-1.5 text-[10.5px] text-[#6B6B73]">
                      Warna target <b>{sample.color_target.code} · {sample.color_target.name}</b> — nama/kode versi supplier disimpan ke <b>Pustaka Warna</b> sebagai versi supplier ini.
                    </p>
                  )}
                </Block>

                {spec && (
                  <Block step={3} title="Master produk">
                    {specOpen && !canApproveSpec ? (
                      <p className="text-[11.5px] text-[#3C3C43]" data-testid="decide-spec-by-other">
                        SKU produk lahir setelah <b>{specApprovers || "Manajer"}</b> meng-ACC spesifikasi {spec.number} (tombol <i>ACC spesifikasi → lahirkan SKU</i> di panel Master data). Keputusan pemenang & kontrak harga tetap tersimpan sekarang.
                      </p>
                    ) : specOpen ? (
                      <>
                        <label className="flex items-start gap-2 text-[11.5px]">
                          <input type="checkbox" className="mt-0.5" checked={approveSpec} onChange={(e) => setApproveSpec(e.target.checked)} data-testid="decide-approve-spec" />
                          <span>Sekaligus <b>ACC spesifikasi {spec.number}</b> → SKU produk lahir (status <i>disetujui</i>, belum dijual). Rilis ke produksi dilakukan terpisah.</span>
                        </label>
                        {approveSpec && (
                          <div className="mt-2 grid grid-cols-1 gap-2.5 sm:grid-cols-2">
                            {/* KODE (R-12) — induk berkode baru: otomatis; induk format lama: wajib diketik; tanpa induk: arahan */}
                            <div className="sm:col-span-2">
                              <KodeSkuAcc kodeSku={kodeSku} sku={productSku} onSku={setProductSku} inputTestId="decide-product-sku" testId="decide-kode-sku" />
                            </div>
                            <Field label="Nama produk">
                              <input className="field" data-testid="decide-product-name" value={productName} onChange={(e) => setProductName(e.target.value)} />
                            </Field>
                          </div>
                        )}
                      </>
                    ) : (
                      <p className="text-[11.5px] text-[#3C3C43]">Spesifikasi {spec.number} sudah <b>{spec.status === "approved" ? `disetujui — produk ${spec.product_sku || ""}` : spec.status}</b>.</p>
                    )}
                  </Block>
                )}
              </div>

              <aside className="rounded-xl border border-[#BFD7FF] bg-[#F6F9FF] p-3" data-testid="decide-impact">
                <p className="mb-2 text-[10.5px] font-bold uppercase tracking-wide text-[#0058CC]">Master data yang akan terbentuk</p>
                <ul className="space-y-2 text-[11.5px] text-[#1C1C1E]">
                  <Impact icon={FileSignature} title="Kontrak harga pembelian" on>
                    {supplier?.supplier_name || "—"} · {price ? formatCurrency(Number(price) || 0) : "harga belum diisi"} / {supplierUom || sample.unit || "satuan"}
                    <span className="block text-[10px] text-[#6B6B73]">Asal harga: {sample.number} → dipakai PO. Cek di Pembelian → Master Pembelian.</span>
                  </Impact>
                  <Impact icon={Boxes} title="Barang supplier" on>
                    {supplierSku || "kode otomatis dari SKU produk"}{moq ? ` · MOQ ${moq}` : ""}{lead ? ` · ${lead} hari` : ""}
                  </Impact>
                  <Impact icon={Palette} title="Warna versi supplier → Pustaka Warna" on={hasColor && (colorName || colorCode)}>
                    {hasColor ? (colorName || colorCode ? `${sample.color_target.code}: ${colorName}${colorCode ? ` (${colorCode})` : ""}` : "isi nama/kode warna supplier") : sampleColors(sample).length && sampleTypesOf(sample).includes("labdip") ? `warna "${colorText(sampleColors(sample)[0])}" masuk Pustaka Warna saat labdip di-ACC` : "permintaan tanpa warna target"}
                  </Impact>
                  <Impact icon={Package} title="Produk (SKU) di master" on={spec && specOpen && approveSpec}>
                    {isRevalidation ? <span data-testid="decide-revalidation-sku">uji ulang SKU existing {sample.product_sku || ""} — SKU & spesifikasi tidak berubah, hasil dicatat ke riwayat uji</span> : !spec ? "tidak ada spesifikasi — buat lewat form permintaan" : specOpen ? (approveSpec ? `${skuLahir} — ${productName || spec.title}` : "tidak di-ACC sekarang") : `sudah ada: ${spec.product_sku || spec.status}`}
                    {spec && modeSkuAcc(kodeSku) !== "tanpa_induk" && (spec.template_id || kodeSku) && <span className="block text-[10px] text-[#6B6B73]">Menjadi VARIAN dari induk yang dipilih di spesifikasi.</span>}
                    {spec && modeSkuAcc(kodeSku) === "tanpa_induk" && <span className="block text-[10px] text-[#8C4A00]" data-testid="decide-tanpa-induk">Belum ada induk artikel — ACC spesifikasi ditolak sampai induk dipilih (pemenang & kontrak harga tetap tersimpan).</span>}
                  </Impact>
                </ul>
              </aside>
            </div>
          )}
      </div>
    </FormModal>
  );
}

function Block({ step, title, children }) {
  return (
    <section className="rounded-xl border border-[#EFF0F2] bg-[#FAFBFC] p-3">
      <p className="mb-2 flex items-center gap-2 text-[12px] font-bold text-[#1C1C1E]">
        <span className="flex h-5 w-5 items-center justify-center rounded-full bg-[#0058CC] text-[10px] text-white">{step}</span>{title}
      </p>
      <div className="space-y-2.5">{children}</div>
    </section>
  );
}
function Impact({ icon: Icon, title, on, children }) {
  return (
    <li className={`flex gap-2 rounded-lg border bg-white px-2.5 py-2 ${on ? "border-[#CDE9D6]" : "border-[#EFF0F2] opacity-70"}`}>
      <Icon size={14} className={`mt-0.5 shrink-0 ${on ? "text-[#1A7A3A]" : "text-[#9A9BA3]"}`} />
      <div className="min-w-0"><p className="font-bold">{title}</p><p className="text-[11px] text-[#3C3C43]">{children}</p></div>
    </li>
  );
}
