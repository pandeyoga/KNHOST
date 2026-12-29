/**
 * DecideModal — pilih PEMASOK PEMENANG sample (ACC sampling).
 * Nama & kode versi pemasok diisi di sini; daftar "Yang akan dibuat" menyebut data yang lahir: kontrak harga, barang pemasok,
 * warna pemasok di Pustaka Warna, dan (bila spesifikasinya ikut disetujui) barang baru.
 */
import { useEffect, useState } from "react";
import MoneyInput from "@/components/MoneyInput";
import FormModal from "../../components/FormModal";
import { colorText, sampleColors } from "../../components/OrderBrief";   // G1-A
import KNSelect from "../../components/KNSelect";
import { formatCurrency } from "../../utils/formatters";
import { Bagian, DaftarNilai } from "../purchasing/daftarBagian";
import { Field, Footer, Hint } from "./RndField";
import { sampleTypesOf } from "./sampleTypeMeta";
import { sampleRequiredTests } from "./rndApi";
import KodeSkuAcc, { TEGAS_KOSONG, belumTegas, modeSkuAcc, perluSkuAcc, skuKirimAcc } from "./KodeSkuAcc";
import DecimalInput from "../../components/DecimalInput";
import { tampilAngka } from "../../utils/decimalInput";
import useDomainEnums from "../../hooks/useDomainEnums";
import useUomConversions from "../../hooks/useUomConversions";
import { uomSelectOptions } from "../../utils/uomCatalog";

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
  // Satuan dari master satuan, sebatas yang diterima kontrak sebagai dasar harga (`tariff_basis`, aturan yang sama di server); satuan barangnya sendiri selalu ada.
  useUomConversions();
  const { items: enumDomain } = useDomainEnums();
  const dasarHarga = new Set([sample.unit, ...enumDomain("tariff_basis").map((v) => v.value)].filter(Boolean).map((v) => v.toLowerCase()));
  const satuanHarga = uomSelectOptions({ extra: [sample.unit] }).filter((o) => dasarHarga.has(o.value));
  const [moq, setMoq] = useState("");
  const [lead, setLead] = useState("");
  const [note, setNote] = useState("");
  const [tariffMode, setTariffMode] = useState("per_proses");   // MP-T3 (K-68) — pemenang mitra makloon
  const [colorName, setColorName] = useState("");
  const [supplierItemName, setSupplierItemName] = useState("");
  const [colorCode, setColorCode] = useState("");
  // 23 Okt — peran di luar kebijakan ACC spesifikasi (mis. MD) tidak ditawari centang ini: dulu tercentang bawaan →
  // server menolak sebagian → "SKU gagal lahir" merah padahal itu memang menunggu Manajer.
  const [approveSpec, setApproveSpec] = useState(specOpen && canApproveSpec && !kodeSku?.warna_beda);
  const [tegas, setTegas] = useState(TEGAS_KOSONG);   // T-31 — jawaban yang diminta saat ACC (warna yang sama, tanggal berlaku)
  const [productSku, setProductSku] = useState(spec?.sku_hint || "");
  const [productName, setProductName] = useState(spec?.title || "");
  const skuLahir = { otomatis: "kode otomatis dari induk", konsep: kodeSku?.sku || "kode konsep",
    tanpa_induk: "belum bisa, pilih induk artikel dulu" }[modeSkuAcc(kodeSku)] || productSku || "isi kode barang";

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

  const missing = [!supplierId && "pemasok pemenang", !reasonCode && "alasan keputusan", !price && "harga kesepakatan",
    !colorOk && "nama atau kode warna di pemasok", !overrideOk && "alasan karena uji wajib belum ACC",
    spec && specOpen && approveSpec && kodeSku?.warna_beda && "varian yang warnanya sama dengan labdip",
    ...(spec && specOpen && approveSpec ? belumTegas(kodeSku, tegas) : []),
    spec && specOpen && approveSpec && perluSkuAcc(kodeSku) && productSku.trim().length < 3 && "kode barang (induk berkode format lama)"].filter(Boolean);
  const body = {
    supplier_id: supplierId, reason_code: reasonCode, note,
    price: price || 0, supplier_sku: supplierSku, supplier_uom: supplierUom, supplier_item_name: supplierItemName,
    moq: moq || 0, lead_time_days: lead || 0,
    supplier_color_name: colorName, supplier_color_code: colorCode,
    approve_spec: !!(spec && specOpen && approveSpec), product_sku: skuKirimAcc(kodeSku, productSku), product_name: productName, ...tegas,
    override_reason: missingTests.length ? override : "",
    tariff_mode: isMakloon ? tariffMode : "",
  };
  const wajibWarna = isLabdip && hasColor ? " *" : "";
  const akanDibuat = [
    ["Kontrak harga", `${specOpen && !approveSpec ? "dibuat bersama barangnya nanti: " : ""}${supplier?.supplier_name || "—"}, ${price ? formatCurrency(Number(price) || 0) : "harga belum diisi"} per ${supplierUom || sample.unit || "satuan"}`],
    ["Barang pemasok", [supplierSku || "kode ikut barang kita", moq && `pesan paling sedikit ${tampilAngka(moq)}`, lead && `${lead} hari`].filter(Boolean).join(", ")],
    ["Warna pemasok", hasColor ? (colorName || colorCode ? `${sample.color_target.code}: ${[colorName, colorCode].filter(Boolean).join(", ")}` : "isi nama atau kode warnanya")
      : isLabdip && sampleColors(sample).length ? `${colorText(sampleColors(sample)[0])} masuk Pustaka Warna` : "tidak ada warna target"],
    ["Barang baru", isRevalidation ? <span data-testid="decide-revalidation-sku">tidak ada, {sample.product_sku || "barang"} tetap</span>
      : !spec ? "tidak ada spesifikasi" : specOpen ? (approveSpec ? `${skuLahir}, ${productName || spec.title}` : "tidak dibuat sekarang") : `sudah ada, ${spec.product_sku || spec.status}`],
  ];
  return (
    <FormModal open onClose={onClose} size="lg" testId="decide-modal" error={error}
      title="Pilih pemasok pemenang" subtitle={[sample.number, sample.title].filter(Boolean).join(", ")}
      footer={<>
        {/* Cek UI UAT v3 (S13) — tombol nonaktif selalu menyebut apa yang kurang. */}
        {missing.length > 0 && <p className="mb-2 text-right text-fs-12 text-kn-text-2" data-testid="decide-missing">Belum diisi: {missing.join(", ")}</p>}
        <Footer onClose={onClose} onConfirm={() => onConfirm(body)} busy={busy} testId="decide-confirm" confirmLabel="Simpan pemenang" disabled={missing.length > 0} />
      </>}>
      {candidates.length === 0 ? (
        <Hint tone="warn" testId="decide-no-candidate">Belum ada pemasok yang hasilnya ACC. Nilai dulu hasil sample-nya.</Hint>
      ) : (
        <div className="grid gap-5">
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
            <Field label="Pemasok *">
              <KNSelect data-testid="decide-supplier" className="field" value={supplierId}
                options={candidates.map((p) => ({ value: p.supplier_id, label: `${p.supplier_name}, nilai ${accBySupplier[p.supplier_id]?.score ?? "belum ada"}` }))}
                onValueChange={setSupplierId} />
            </Field>
            <Field label="Alasan *">
              <KNSelect data-testid="decide-reason" className="field" value={reasonCode} placeholder="Pilih alasan"
                options={(reasons || []).map((r) => ({ value: r.value, label: r.label }))} onValueChange={setReasonCode} />
            </Field>
            {missingTests.length > 0 && (
              <div className="grid gap-3 sm:col-span-2" data-testid="decide-required-tests-warning">
                <Hint tone="warn">Uji wajib yang belum ACC untuk pemasok ini: {missingTests.join(", ")}. Tulis alasannya bila tetap dilanjutkan.</Hint>
                <Field label="Alasan melanjutkan *">
                  <textarea className="field" rows={2} data-testid="decide-override-reason" value={override} onChange={(e) => setOverride(e.target.value)} placeholder="Contoh: handfeel sudah disetujui pelanggan saat kunjungan" />
                </Field>
              </div>
            )}
            <Field label="Catatan" wide>
              <input className="field" data-testid="decide-note" value={note} onChange={(e) => setNote(e.target.value)} placeholder="Boleh kosong" />
            </Field>
          </div>

          <Bagian judul="Harga dan nama di pemasok">
            {hasColor && <p className="mb-2 text-fs-12 text-kn-text-2">Warna target: {[sample.color_target.code, sample.color_target.name].filter(Boolean).join(", ")}</p>}
            <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
              {isMakloon && (
                <Field label="Cara hitung ongkos">
                  <KNSelect className="field" data-testid="decide-tariff-mode" value={tariffMode} onValueChange={setTariffMode}
                    options={[{ value: "per_proses", label: "Per satuan kain" }, { value: "borongan", label: "Borongan per lot" }]} />
                </Field>
              )}
              <Field label={isMakloon && tariffMode === "borongan" ? "Harga per lot *" : "Harga per satuan *"}>
                <MoneyInput className="field" testId="decide-price" value={price} onChange={(v) => setPrice(v)} placeholder="0" />
              </Field>
              <Field label="Satuan pemasok"><KNSelect className="field" data-testid="decide-supplier-uom" value={supplierUom} onValueChange={setSupplierUom} placeholder="Satuan barangnya"
                options={satuanHarga} /></Field>
              <Field label="Kode barang di pemasok">
                <input className="field" data-testid="decide-supplier-sku" value={supplierSku} onChange={(e) => setSupplierSku(e.target.value)} placeholder="Boleh kosong" />
              </Field>
              <Field label="Nama barang di pemasok">
                <input className="field" data-testid="decide-supplier-item-name" value={supplierItemName} onChange={(e) => setSupplierItemName(e.target.value)} placeholder="Boleh kosong" />
              </Field>
              <Field label={`Nama warna di pemasok${wajibWarna}`}>
                <input className="field" data-testid="decide-supplier-color-name" value={colorName} onChange={(e) => setColorName(e.target.value)} placeholder="Contoh: Navy 07" />
              </Field>
              <Field label={`Kode warna di pemasok${wajibWarna}`}>
                <input className="field" data-testid="decide-supplier-color-code" value={colorCode} onChange={(e) => setColorCode(e.target.value)} placeholder="Contoh: NV-07" />
              </Field>
              <Field label="Pesan paling sedikit"><DecimalInput className="field" data-testid="decide-moq" value={moq} onChange={setMoq} placeholder="Boleh kosong" /></Field>
              <Field label="Lama kirim, hari"><input className="field" inputMode="numeric" data-testid="decide-lead" value={lead} onChange={(e) => setLead(e.target.value)} placeholder="Boleh kosong" /></Field>
            </div>
          </Bagian>

          {spec && (
            <Bagian judul="Barang baru">
              {specOpen && !canApproveSpec ? (
                <p className="text-fs-14 text-kn-text-2" data-testid="decide-spec-by-other">Barangnya dibuat sesudah {specApprovers || "Manajer"} menyetujui spesifikasi {spec.number}. Pemenang dan harganya tetap tersimpan sekarang.</p>
              ) : specOpen ? (
                <>
                  <label className="flex min-h-touch cursor-pointer items-center gap-2 text-fs-14 sm:min-h-0">
                    <input type="checkbox" className="h-4 w-4 accent-kn-action" checked={approveSpec} onChange={(e) => setApproveSpec(e.target.checked)} data-testid="decide-approve-spec" />
                    Setujui juga spesifikasi {spec.number} dan buat barangnya
                  </label>
                  {approveSpec && (
                    <div className="mt-3 grid grid-cols-1 gap-3 sm:grid-cols-2">
                      {/* KODE (R-12) — induk berkode baru: otomatis; induk format lama: wajib diketik; tanpa induk: arahan */}
                      <div className="sm:col-span-2"><KodeSkuAcc kodeSku={kodeSku} tegas={tegas} onTegas={setTegas} sku={productSku} onSku={setProductSku} inputTestId="decide-product-sku" testId="decide-kode-sku" /></div>
                      <Field label="Nama barang">
                        <input className="field" data-testid="decide-product-name" value={productName} onChange={(e) => setProductName(e.target.value)} />
                      </Field>
                    </div>
                  )}
                </>
              ) : <p className="text-fs-14 text-kn-text-2">Spesifikasi {spec.number} {spec.status === "approved" ? `sudah disetujui, barangnya ${spec.product_sku || "sudah ada"}` : spec.status}.</p>}
            </Bagian>
          )}

          <Bagian judul="Yang akan dibuat" testId="decide-impact"><DaftarNilai kolom={1} isi={akanDibuat} /></Bagian>
        </div>
      )}
    </FormModal>
  );
}
