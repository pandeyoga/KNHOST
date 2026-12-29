// CheckoutDrawer — Step 3 (Review) dipisah agar file utama di bawah batas guardrail.
// Murni presentational: render dari props (state & handler tetap di CheckoutDrawer).
import { useState } from "react";
import KNDatePicker from "@/components/KNDatePicker";
import { Receipt, Truck } from "lucide-react";
import FilterChips from "../../components/FilterChips";
import { Kotak } from "../../components/Kotak";
import { formatCurrency, formatDate, todayWib, formatQty, formatDecimal } from "../../utils/formatters";
import { labelVersi } from "../../utils/variants";
import { TandaVersi } from "../../components/VersiWarna";
import { Row } from "./CheckoutItemCard";
import TitikWarna from "../../components/TitikWarna";
import CreditOverrideRequest from "./CreditOverrideRequest";
import CreditGateBox from "./CreditGateBox";   // CR-T3 — hasil satu mesin gerbang kredit
import { PajakPesanan } from "./SyaratPesanan";
import TempatAmbil from "./TempatAmbil";
import PilihAlamatKirim from "../crm/alamat/PilihAlamatKirim";
import Button from "../../components/Button";
import KurirOngkir from "./kiriman/KurirOngkir";
import PecahKiriman from "./kiriman/PecahKiriman";

export default function CheckoutStep3({
  fulfillmentMethod, setFulfillmentMethod, pickupDate, setPickupDate,
  tempatAmbil = { lokasi: [], siteId: "", siteName: "" }, setPickupSite, deliveryDate, setDeliveryDate,
  selectedCustomer, selectedAddress, setSelectedAddress, setSelectedCustomer, p, cart, pricedCart, paymentTerm,
  needsTaxInvoice, setNeedsTaxInvoice, credit, creditBlocked, spReq = {}, requestedGrand = null,
  hasBackorderLine, allowBackorder, requiresLotConfirmation, mixedLotLines, sampleCount = 0,
  sampleMode = false, sampleBilling = "", termInfo = null, syarat = null, entityId = "", onRecheckCredit = null, barisKurang = [],
  kirim = null,   // G4-A — {kurir, setKurir, ongkir, setOngkir, ekspedisi, barang, kiriman, setKiriman, kurang, mulai, gabung, bisaPecah}
}) {
  const today = todayWib();   // batas bawah tanggal ambil/kirim = hari ini WIB (bukan zona perangkat)
  const [pickDate, setPickDate] = useState(!!deliveryDate);
  const freeSample = sampleMode && sampleBilling === "free";
  // Sample gratis: tampilkan "Gratis", bukan "Rp 0".
  const money = (v, isFreeLine = freeSample) => (isFreeLine && !(Number(v) > 0) ? "Gratis" : formatCurrency(v));
  // Cek UI UAT v3 (S2) — termin bayar-sebelum-kirim (F-10): Sales tahu sejak awal barang ditahan sampai dibayar.
  const payFirstPct = !sampleMode ? Number(termInfo?.dp_percent || 0) : 0;
  return (
    <div data-testid="checkout-step-3" className="space-y-3">
      {/* G4-A — pesanan dibagi ke beberapa kiriman: alamat, tanggal, dan kurir diisi per kiriman. */}
      {kirim?.kiriman && (
        <div data-testid="checkout-pecah" className="grid grid-cols-1 gap-2.5">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h3 className="text-fs-14 font-semibold text-kn-text">{kirim.kiriman.length} kiriman</h3>
            <Button kecil testId="checkout-gabung" onClick={kirim.gabung}>Jadikan satu kiriman</Button>
          </div>
          <PecahKiriman barang={kirim.barang} kiriman={kirim.kiriman} setKiriman={kirim.setKiriman} customer={selectedCustomer}
            onCustomer={setSelectedCustomer} lokasi={tempatAmbil.lokasi} ekspedisi={kirim.ekspedisi} kurang={kirim.kurang}
            dasar={{ address_id: selectedAddress }} testId="checkout-kiriman" />
        </div>
      )}
      {/* Order Pengambilan — metode pemenuhan (Kirim / Ambil di Gudang) */}
      {!kirim?.kiriman && <Kotak ikon={Truck} judul="Cara terima barang">
        <FilterChips className="chips-isian" ariaLabel="Cara terima barang" value={fulfillmentMethod} onChange={(v) => { setFulfillmentMethod(v); if (v === "kirim") setPickupDate(""); }} options={[
          { key: "kirim", label: "Kirim", testId: "fulfillment-kirim" }, { key: "ambil", label: "Ambil di gudang", testId: "fulfillment-ambil" }]} />
        {fulfillmentMethod === "ambil" && (
          <div className="mt-3 space-y-2">
            <TempatAmbil lokasi={tempatAmbil.lokasi} siteId={tempatAmbil.siteId} onChange={setPickupSite} />
            <span className="field-label">Tanggal ambil</span>
            {/* Cek UI UAT v3 — tanggal ambil di masa lalu dulu bisa dipilih (beda dengan tanggal kirim). */}
            <KNDatePicker data-testid="pickup-date-input" min={today} value={pickupDate} onChange={setPickupDate} />
            <p className="mt-1 text-fs-12 text-kn-text-2">Gudang baru menyiapkan barang pada tanggal ini.</p>
          </div>
        )}
      </Kotak>}
      {kirim?.kiriman ? null : fulfillmentMethod === "kirim" ? (
        <Kotak judul="Kirim ke">
          <p className="text-fs-13 font-semibold">{selectedCustomer?.name}</p>
          {/* G2-A — alamat dipilih, ditambah, atau dilengkapi di sini; ambil sendiri tidak memintanya. */}
          <PilihAlamatKirim customer={selectedCustomer} value={selectedAddress} onChange={setSelectedAddress}
            onCustomer={setSelectedCustomer} testId="checkout-alamat" />
          <div className="mt-2.5 border-t border-kn-divider pt-2.5">
            <span className="field-label">Tanggal kirim (boleh kosong)</span>
            {sampleMode && (
              <FilterChips testId="sample-delivery-choice" className="chips-isian mb-1.5" ariaLabel="Tanggal kirim sample" value={pickDate ? "pick" : "admin"}
                onChange={(v) => { setPickDate(v === "pick"); if (v === "admin") setDeliveryDate(""); }} options={[
                  { key: "admin", label: "Disesuaikan Admin Sample", testId: "sample-delivery-admin" }, { key: "pick", label: "Pilih tanggal", testId: "sample-delivery-pick" }]} />
            )}
            {(!sampleMode || pickDate) && (
              <KNDatePicker data-testid="delivery-date-input" min={today}
                value={deliveryDate || ""} onChange={setDeliveryDate} />
            )}
            <p className="mt-1 text-fs-12 text-kn-text-2" data-testid="delivery-date-hint">{sampleMode && !pickDate
              ? "Tanggal kirim sample dijadwalkan oleh Admin Sample setelah sample dipotong."
              : "Kosongkan bila mengikuti jadwal gudang."}</p>
          </div>
          {kirim && !sampleMode && (
            <div className="mt-2.5 border-t border-kn-divider pt-2.5">
              <KurirOngkir kurir={kirim.kurir} ongkir={kirim.ongkir} onKurir={kirim.setKurir} onOngkir={kirim.setOngkir} ekspedisi={kirim.ekspedisi} testId="checkout-kurir" />
            </div>
          )}
        </Kotak>
      ) : (
        <p className="px-1 text-fs-13">
          <b>{selectedCustomer?.name}</b> mengambil di {tempatAmbil.siteName || "gudang"}{pickupDate ? `, ${formatDate(pickupDate)}` : ", pilih tanggalnya dulu"}
        </p>
      )}
      {kirim?.bisaPecah && !kirim.kiriman && (
        <div className="flex flex-wrap items-center justify-between gap-2 rounded-md border border-kn-divider bg-white px-3 py-2" data-testid="checkout-satu-kiriman">
          <span className="text-fs-13 text-kn-text">Satu kiriman untuk semua barang</span>
          <Button kecil testId="checkout-pecah-buka" onClick={kirim.mulai}>Pecah kiriman</Button>
        </div>
      )}
      <div data-testid="checkout-ringkasan" className="rounded-lg border border-kn-divider p-3 text-kn-text">
        <h3 className="flex items-center gap-1.5 text-fs-14 font-semibold"><Receipt size={14} className="text-kn-text-2" aria-hidden="true" />Ringkasan ({cart.length} barang)</h3>
        <ul data-testid="checkout-review-lines" className="mt-1.5 divide-y divide-kn-divider text-fs-13">
          {(pricedCart || cart).map((it) => {
            const unit = it.unit || it.product?.base_unit || "";
            const price = Number(it.product?.price || 0);
            const disc = Number(it.discount_percent || 0);
            const freeLine = !!it.is_sample && freeSample;
            return (
              <li key={it.product?.id} data-testid={`checkout-review-line-${it.product?.id}`} className="flex items-start justify-between gap-2 py-1">
                <span className="min-w-0">
                  <span className="block break-words font-medium">{it.product?.color ? <TitikWarna barang={it.product} ukuran={12} className="mr-1.5" /> : null}{it.product?.name}<TandaVersi barang={it.product} testId={`checkout-review-versi-${it.product?.id}`} className="ml-1 text-fs-12 font-normal text-kn-text-2" />{it.is_sample ? <span data-testid={`checkout-review-sample-${it.product?.id}`} className="ml-1 text-fs-12 font-medium text-kn-warning-text">Sampel</span> : null}</span>
                  <span className="block text-fs-12 text-kn-text-2 tabular-nums">{formatQty(it.quantity)} {unit}{freeLine && !(price > 0) ? " · Gratis" : ` × ${formatCurrency(price)}`}{disc > 0 ? `, diskon ${formatDecimal(disc)}%` : ""}</span>
                </span>
                <span className="shrink-0 tabular-nums" data-testid={`checkout-review-line-total-${it.product?.id}`}>{money(price * Number(it.quantity || 0) * (1 - disc / 100), freeLine)}</span>
              </li>
            );
          })}
        </ul>
        <div className="mt-1.5 space-y-1 border-t border-kn-divider pt-1.5 text-fs-13">
          <Row label="Subtotal (bruto)" value={money(p.gross)} />
          {p.discountTotal > 0 && <Row label="Diskon" value={`- ${formatCurrency(p.discountTotal)}`} />}
          {p.ppn > 0 && <Row label={`PPN ${formatDecimal(p.ppnRate)}%${p.dppNilaiLain ? ` (DPP ${p.dppFactorLabel})` : ""}`} value={formatCurrency(p.ppn)} />}
          {p.isPkp === false && <Row label="PPN" value={syarat?.tanpaPpn ? "Tanpa PPN (0)" : "Non-PKP (0)"} muted />}
          <Row label="Termin" value={termInfo?.name || paymentTerm || "Bawaan"} />
        </div>
        {/* G5-B — yang dipesan melebihi stok: dari kedatangan berapa, dan berapa yang belum ada pasokannya. */}
        {barisKurang.some((b) => b.kalimat) && (
          <div data-testid="checkout-pasokan" className="mt-1.5 rounded-md bg-kn-warning-soft px-2 py-1.5 text-fs-12 text-kn-warning-text">
            <p className="font-semibold">Pending, menunggu barang</p>
            {barisKurang.filter((b) => b.kalimat).map((b) => <p key={b.id} data-testid={`checkout-pasokan-${b.id}`}><b>{b.nama}</b>: {b.kalimat}</p>)}
          </div>
        )}
        <div className="mt-2 flex items-baseline justify-between border-t border-kn-divider pt-2">
          <p className="text-fs-14 font-semibold">Total</p>
          <p data-testid="cart-grand-total" className="text-fs-20 font-semibold tabular-nums">{money(p.grand)}</p>
        </div>
      </div>

      {/* Trial 22 Okt (E10) — harga khusus untuk pesanan ini: pasangan normal → diminta + dua total berlabel. */}
      {Object.keys(spReq).length > 0 && (
        <div data-testid="checkout-special-requests" className="rounded-md bg-kn-warning-soft p-2.5 text-fs-13">
          <p className="mb-1 font-semibold text-kn-warning-text">Harga khusus diminta (pesanan ini)</p>
          {(pricedCart || cart).filter((it) => spReq[it.product?.id] && !it.is_sample).map((it) => (
            <p key={it.product.id} className="flex flex-wrap justify-between gap-1 tabular-nums" data-testid={`checkout-special-request-${it.product.id}`}>
              <span className="min-w-0 break-words">{it.product.name}{labelVersi(it.product) && `, ${labelVersi(it.product).toLowerCase()}`} · {formatQty(it.quantity)} {it.unit || it.product.base_unit}</span>
              <span>Normal {formatCurrency(it.product.price)} → diminta <b className="text-kn-warning-text">{formatCurrency(spReq[it.product.id].price)}</b></span>
            </p>
          ))}
          <div className="mt-1.5 space-y-0.5 border-t border-kn-divider pt-1.5">
            <p className="flex justify-between"><span>Total harga normal</span><b className="tabular-nums" data-testid="checkout-total-normal">{formatCurrency(p.grand)}</b></p>
            {requestedGrand != null && <p className="flex justify-between"><span>Total bila disetujui</span><b className="tabular-nums text-kn-warning-text" data-testid="checkout-total-requested">{formatCurrency(requestedGrand)}</b></p>}
          </div>
          <p className="mt-1.5 text-kn-text-2">Pesanan dibuat dan stok ditahan. <b>Belum masuk gudang dan belum dikabarkan ke pelanggan</b> sampai
            Manajer memutuskan harga. Bila ditolak, Anda bisa ajukan harga lain, lanjut harga normal, atau batalkan.</p>
        </div>
      )}

      {/* TX-T1 (K-33), PP-10 — tanpa PPN: dari kartu toko, atau diputus pemegang izin; ringkasan di atas langsung tanpa PPN. */}
      {syarat && (syarat.bolehPpn || syarat.tanpaPpn) && !(sampleMode && sampleBilling === "free") && <Kotak><PajakPesanan s={syarat} /></Kotak>}

      {/* F6 — Faktur Pajak per-order: hanya relevan bila entitas PKP (kena PPN) */}
      {p.isPkp !== false ? (
        <label className="flex cursor-pointer items-start gap-2 rounded-lg border border-kn-divider bg-white p-3 text-fs-13">
          <input type="checkbox" className="mt-0.5" data-testid="checkout-tax-invoice-toggle" checked={!!needsTaxInvoice} onChange={(e) => setNeedsTaxInvoice(e.target.checked)} />
          <span>
            <span className="block font-semibold text-kn-text">Minta faktur pajak</span>
            <span className="block text-fs-12 text-kn-text-2">PPN {formatDecimal(p.ppnRate || 12)}%{p.dppNilaiLain ? ` (DPP nilai lain ${p.dppFactorLabel}, efektif ${Number(p.effectiveRate || 0).toLocaleString("id-ID", { maximumFractionDigits: 2 })}%)` : ""} berlaku. Centang bila pelanggan memintanya.</span>
          </span>
        </label>
      ) : (
        <p data-testid="checkout-tax-nonpkp-note" className="px-1 text-fs-13 text-kn-text-2">
          {syarat?.tanpaPpn ? <>Pesanan <b>tanpa PPN</b>, jadi faktur pajak tidak diterbitkan.</> : <>PT ini <b>non-PKP</b>: tanpa PPN dan tanpa faktur pajak.</>}
        </p>
      )}

      {credit?.gate && <CreditGateBox credit={credit} customer={selectedCustomer} amount={p.grand} entityId={entityId} onRecheck={onRecheckCredit} />}
      {credit && !credit.gate && credit.level !== "ok" && (
        <div data-testid="credit-status-banner" className={`rounded-md p-2.5 text-fs-13 ${creditBlocked ? "bg-kn-danger-soft" : credit.has_approved_override ? "bg-kn-success-soft" : "bg-kn-warning-soft"}`}>
          <p className={`font-semibold ${creditBlocked ? "text-kn-danger-text" : "text-kn-warning-text"}`}>
            {creditBlocked ? "Kredit tertahan, pesanan tidak bisa dibuat" : credit.has_approved_override ? "Kredit tertahan, tetapi pengecualian sudah disetujui" : "Peringatan kredit: mendekati batas atau ada tunggakan"}
          </p>
          {(credit.reasons || []).map((r, i) => <p key={i} className="text-kn-text-2">{r}</p>)}
          <p className="mt-0.5 text-kn-text-2 tabular-nums">Piutang {formatCurrency(credit.credit?.ar_outstanding)} dari batas {credit.credit?.credit_limit > 0 ? formatCurrency(credit.credit.credit_limit) : "tanpa batas"}, menjadi {formatCurrency(credit.projected_ar)} dengan pesanan ini</p>
          {creditBlocked && !credit.has_approved_override && <CreditOverrideRequest customer={selectedCustomer} amount={p.grand} />}
        </div>
      )}
      {credit && !credit.gate && credit.level === "ok" && <p className="rounded-md bg-kn-success-soft p-2.5 text-fs-13 text-kn-success-text">Kredit aman.</p>}

      <Kotak judul="Pemenuhan" kelasIsi="text-fs-13 text-kn-text-2 space-y-1.5">
        {payFirstPct > 0 && (
          <p className="rounded-md bg-kn-danger-soft px-2.5 py-1.5 text-kn-danger-text" data-testid="checkout-pay-before-dispatch">
            Termin <b>{termInfo.name || termInfo.code}</b> wajib dibayar {formatDecimal(payFirstPct)}% ({formatCurrency(Math.round(Number(p.grand || 0) * payFirstPct) / 100)}) sebelum kirim.
            Gudang boleh menyiapkan barang, tetapi pengiriman tertahan sampai Finance mencatat pembayaran atau memberi pengecualian.
          </p>
        )}
        <p>{hasBackorderLine ? (allowBackorder ? "Sebagian Pending, diteruskan ke Admin Sales." : "Ada barang yang kurang. Centang \"Teruskan ke Admin Sales\" di langkah 2.") : "Semua barang dipenuhi dari stok PT ini."}</p>
        {sampleCount > 0 && <p data-testid="checkout-sample-fulfillment-note" className="text-kn-warning-text">{sampleCount} barang sample dipotong gudang sesudah pesanan dikonfirmasi, lalu ikut dikirim bersama pesanan.</p>}
        {requiresLotConfirmation && <p className="text-kn-special-text">{mixedLotLines.length} barang berbeda lot, dikonfirmasi saat kirim.</p>}
      </Kotak>
    </div>
  );
}
