/**
 * SampleMasterDataPanel — barang yang lahir dari permintaan ini, urut alurnya: spesifikasi, pemenang (kontrak dan barang
 * pemasok), warna pemasok, kode barang, lalu boleh dijual. Tombolnya hanya muncul di langkah yang menunggu akun ini.
 *
 * KODE (22 Des, R-12) — kode barang selalu varian dari induknya: isian kodenya mengikuti `md.kode_sku` (induk berkode baru =
 * otomatis tanpa isian; induk format lama = wajib diketik; tanpa induk = arahan memilih induk).
 */
import { useState } from "react";
import { CheckCircle2, Circle } from "lucide-react";
import Button from "../../components/Button";
import { formatCurrency } from "../../utils/formatters";
import { askReason } from "../../services/confirmService";
import { approveSpec, releaseProduct } from "./rndApi";
import { specOverride } from "./requiredTests";
import { Bagian } from "../purchasing/daftarBagian";
import { lifecycleMeta, variantText } from "./rndMeta";
import KodeSkuAcc, { bolehAccSku, skuKirimAcc } from "./KodeSkuAcc";

// PR-T7 — `canApprove` (ACC spesifikasi: `rnd.assess` + `caps.approve_spec`) dan `canRelease` (rilis produk:
// `rnd.decide` + `caps.approve_spec`) dihitung pemanggil dari izin + bendera server.
export default function SampleMasterDataPanel({ sample, canApprove = false, canRelease = false, specApprovers = "", busy, onAct }) {
  const md = sample.master_data || {};
  const dec = sample.decision || {};
  const spec = md.spec;
  const prod = md.product;
  const [sku, setSku] = useState(spec?.sku_hint || "");
  const [showAcc, setShowAcc] = useState(false);
  const [warnaSama, setWarnaSama] = useState(false);
  const decided = !!dec.supplier_id;
  const specOpen = spec && ["draft", "review"].includes(spec.status);
  const myVariant = (md.color?.supplier_variants || []).find((v) => v.supplier_id === dec.supplier_id);

  const doApproveSpec = async () => {
    const ov = await specOverride(spec.id, "Setujui spesifikasi");
    if (ov === null) return;
    onAct(async () => { await approveSpec(spec.id, { sku: skuKirimAcc(md.kode_sku, sku), name: spec.title, price: 0, note: `ACC dari permintaan ${sample.number}`, override_reason: ov, warna_sama: warnaSama }); setShowAcc(false); }, "Spesifikasi disetujui dan kode barangnya dibuat. Barang belum boleh dijual sampai dirilis.");
  };
  const doRelease = async () => {
    const ov = await specOverride(spec.id, "Rilis barang");
    if (ov === null) return;
    const reason = await askReason({ title: `Rilis ${prod?.sku}?`, message: "Barang ini jadi boleh dipesan dan dijual.", confirmLabel: "Rilis" });
    if (!reason) return;
    onAct(() => releaseProduct(spec.id, reason, "", ov), "Barang sudah boleh dijual.");
  };

  const redup = (t) => <span className="text-kn-text-2">{t}</span>;
  const steps = [
    { key: "spec", title: "Spesifikasi", done: !!spec,
      body: !spec ? redup("Belum ada") : md.template ? <>{spec.number}, induk {md.template.name}</>
        : <span className="text-kn-warning-text" data-testid="sample-master-tanpa-induk">Induk barangnya belum dipilih. Pilih lewat Ubah di spesifikasi.</span> },
    { key: "acc", title: "Pemenang dan kontrak harga", done: decided,
      body: !decided ? redup("Menunggu pemenang dipilih") : <>{dec.supplier_name || "Sudah dipilih"}{dec.price != null ? `, ${formatCurrency(dec.price)}` : ""}{md.contract?.number
        ? `, kontrak ${md.contract.number}` : <span className="text-kn-warning-text" data-testid="sample-master-kontrak-tunggu">{dec.contract_error ? `, kontraknya gagal dibuat: ${dec.contract_error}`
          : md.contract_waiting ? ", kontraknya dibuat bersama barangnya" : ", kontraknya dibuat sendiri di Kontrak Harga"}</span>}</> },
    ...(md.color ? [{ key: "color", title: "Warna di pemasok", done: !!myVariant,
      body: myVariant ? <>{md.color.code} {md.color.name}, di {myVariant.supplier_name}: {[myVariant.supplier_color_name, myVariant.supplier_color_code].filter(Boolean).join(", ") || "belum bernama"}</>
        : redup(`${md.color.code} ${md.color.name}, nama di pemasok diisi saat pemenang dipilih`) }] : []),
    { key: "product", title: "Kode barang", done: !!prod,
      body: prod ? <>{prod.sku}, {prod.name}<span className="block text-kn-text-2">{lifecycleMeta(prod.lifecycle).label}{Object.keys(prod.variant_attrs || {}).length ? `. ${variantText(prod.variant_attrs)}` : ""}</span></>
        : !spec ? redup("Butuh spesifikasi")
          : dec.master_error && !/tidak berwenang/i.test(dec.master_error) ? <span className="text-kn-danger-text">Gagal dibuat: {dec.master_error} Lengkapi spesifikasinya, lalu setujui.</span>
            : decided && specOpen ? <span className="text-kn-warning-text" data-testid="sample-master-wait-spec">Menunggu spesifikasi disetujui {specApprovers || "Manajer"}</span>
              : redup("Dibuat saat spesifikasi disetujui") },
    { key: "release", title: "Boleh dijual", done: prod?.lifecycle === "produksi", body: prod?.lifecycle === "produksi" ? "Sudah ada di katalog" : redup("Sesudah kode barang ada") },
  ];
  const bisaAcc = canApprove && decided && specOpen;

  return (
    <Bagian judul="Barang yang lahir dari sample ini" testId="sample-master-data"
      kanan={canRelease && prod && prod.lifecycle !== "produksi" && spec && <Button kecil disabled={busy} testId="sample-master-release-button" onClick={doRelease}>Rilis supaya boleh dijual</Button>}>
      <ol className="divide-y divide-kn-row border-y border-kn-divider text-fs-14">
        {steps.map((s) => (
          <li key={s.key} className="flex gap-3 py-2" data-testid={`sample-master-${s.key}`}>
            {s.done ? <CheckCircle2 size={16} className="mt-0.5 shrink-0 text-kn-success-text" aria-label="Sudah" /> : <Circle size={16} className="mt-0.5 shrink-0 text-kn-text-2" aria-label="Belum" />}
            <div className="grid grid-cols-1 min-w-0 flex-1 gap-x-4 sm:grid-cols-[210px_minmax(0,1fr)]"><span className="text-kn-text-2">{s.title}</span><span className="min-w-0">{s.body}</span></div>
          </li>
        ))}
      </ol>
      {bisaAcc && (
        <div className="mt-3" data-testid="sample-master-acc-spec">
          {!showAcc ? (
            <Button disabled={busy} testId="sample-master-acc-spec-button" onClick={() => setShowAcc(true)}>Setujui spesifikasi dan buat kode barang</Button>
          ) : (
            <div className="flex flex-wrap items-end gap-3">
              <div className="min-w-0 flex-1 basis-60"><KodeSkuAcc kodeSku={md.kode_sku} warnaSama={warnaSama} onWarnaSama={setWarnaSama} sku={sku} onSku={setSku} inputTestId="sample-master-sku-input" testId="sample-master-kode-sku" /></div>
              <Button onClick={() => setShowAcc(false)}>Batal</Button>
              <Button jenis="utama" disabled={busy || !bolehAccSku(md.kode_sku, sku, warnaSama)} testId="sample-master-acc-spec-confirm" onClick={doApproveSpec}>Buat kode barang</Button>
            </div>
          )}
        </div>
      )}
    </Bagian>
  );
}
