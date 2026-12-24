// CheckoutDrawer — Step 3 (Review) dipisah agar file utama di bawah batas guardrail.
// Murni presentational: render dari props (state & handler tetap di CheckoutDrawer).
import { useState } from "react";
import KNDatePicker from "@/components/KNDatePicker";
import { Truck, PackageCheck, Receipt, ShieldAlert, ShieldCheck, CreditCard } from "lucide-react";
import { formatCurrency, todayWib } from "../../utils/formatters";
import { Row } from "./CheckoutItemCard";
import TitikWarna from "../../components/TitikWarna";
import CreditOverrideRequest from "./CreditOverrideRequest";
import CreditGateBox from "./CreditGateBox";   // CR-T3 — hasil satu mesin gerbang kredit
import CheckoutNonPpn from "./CheckoutNonPpn";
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
  sampleMode = false, sampleBilling = "", termInfo = null, nonPpn = null, entityId = "", onRecheckCredit = null, barisKurang = [],
  kirim = null,   // G4-A — {kurir, setKurir, ongkir, setOngkir, ekspedisi, barang, kiriman, setKiriman, kurang, mulai, gabung, bisaPecah}
}) {
  const today = todayWib();   // batas bawah tanggal ambil/kirim = hari ini WIB (bukan zona perangkat)
  const [pickDate, setPickDate] = useState(!!deliveryDate);
  const freeSample = sampleMode && sampleBilling === "free";
  // Sample gratis: tampilkan "Free", bukan "Rp 0".
  const money = (v, isFreeLine = freeSample) => (isFreeLine && !(Number(v) > 0) ? "Free" : formatCurrency(v));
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
      {!kirim?.kiriman && <div className="rounded-md border border-[#EFF0F2] bg-white p-3">
        <p className="text-[11px] font-bold uppercase tracking-wide text-[#6B6B73]">Metode Pemenuhan</p>
        <div className="mt-2 grid grid-cols-2 gap-2">
          <button type="button" data-testid="fulfillment-kirim"
            onClick={() => { setFulfillmentMethod("kirim"); setPickupDate(""); }}
            className={`flex min-h-11 items-center justify-center gap-1.5 rounded-md border px-2 py-2 text-[12px] font-semibold sm:min-h-0 ${fulfillmentMethod === "kirim" ? "border-[#0058CC] bg-[#EFF4FF] text-[#0058CC]" : "border-[#EFF0F2] bg-white text-[#6B6B73]"}`}>
            <Truck size={14} /> Kirim
          </button>
          <button type="button" data-testid="fulfillment-ambil"
            onClick={() => setFulfillmentMethod("ambil")}
            className={`flex min-h-11 items-center justify-center gap-1.5 rounded-md border px-2 py-2 text-[12px] font-semibold sm:min-h-0 ${fulfillmentMethod === "ambil" ? "border-[#0058CC] bg-[#EFF4FF] text-[#0058CC]" : "border-[#EFF0F2] bg-white text-[#6B6B73]"}`}>
            <PackageCheck size={14} /> Ambil di Gudang
          </button>
        </div>
        {fulfillmentMethod === "ambil" && (
          <div className="mt-2 space-y-2">
            <TempatAmbil lokasi={tempatAmbil.lokasi} siteId={tempatAmbil.siteId} onChange={setPickupSite} />
            <label className="text-[10px] font-bold uppercase tracking-wide text-[#8E8E93]">Tanggal Pengambilan</label>
            {/* Cek UI UAT v3 — tanggal ambil di masa lalu dulu bisa dipilih (beda dengan tanggal kirim). */}
            <KNDatePicker data-testid="pickup-date-input" min={today} value={pickupDate} onChange={setPickupDate} />
            <p className="mt-1 text-[10px] text-[#9A5B00]">Daftar pengambilan ditahan sampai tanggal ini — gudang baru menyiapkan barang pada/ setelah tanggal pengambilan.</p>
          </div>
        )}
      </div>}
      {kirim?.kiriman ? null : fulfillmentMethod === "kirim" ? (
        <div className="rounded-md border border-[#EFF0F2] bg-white p-3">
          <p className="text-[11px] font-bold uppercase tracking-wide text-[#6B6B73]">Kirim ke</p>
          <p className="text-[13px] font-semibold">{selectedCustomer?.name}</p>
          {/* G2-A — alamat dipilih, ditambah, atau dilengkapi di sini; ambil sendiri tidak memintanya. */}
          <PilihAlamatKirim customer={selectedCustomer} value={selectedAddress} onChange={setSelectedAddress}
            onCustomer={setSelectedCustomer} testId="checkout-alamat" />
          <div className="mt-2.5 border-t border-[#F2F3F5] pt-2.5">
            <label className="text-[10px] font-bold uppercase tracking-wide text-[#8E8E93]">Tanggal Pengiriman (opsional)</label>
            {sampleMode && (
              <div className="mb-1.5 mt-1 grid grid-cols-2 gap-2" data-testid="sample-delivery-choice">
                <button type="button" data-testid="sample-delivery-admin"
                  onClick={() => { setPickDate(false); setDeliveryDate(""); }}
                  className={`rounded-md border px-2 py-1.5 text-[11.5px] font-semibold ${!pickDate ? "border-[#0058CC] bg-[#EFF4FF] text-[#0058CC]" : "border-[#EFF0F2] bg-white text-[#6B6B73]"}`}>
                  Disesuaikan Admin Sample
                </button>
                <button type="button" data-testid="sample-delivery-pick" onClick={() => setPickDate(true)}
                  className={`rounded-md border px-2 py-1.5 text-[11.5px] font-semibold ${pickDate ? "border-[#0058CC] bg-[#EFF4FF] text-[#0058CC]" : "border-[#EFF0F2] bg-white text-[#6B6B73]"}`}>
                  Pilih tanggal
                </button>
              </div>
            )}
            {(!sampleMode || pickDate) && (
              <KNDatePicker data-testid="delivery-date-input" min={today}
                value={deliveryDate || ""} onChange={setDeliveryDate} />
            )}
            <p className="mt-1 text-[10px] text-[#6B6B73]" data-testid="delivery-date-hint">{sampleMode && !pickDate
              ? "Tanggal kirim sample dijadwalkan oleh Admin Sample setelah sample dipotong."
              : "Kosongkan bila mengikuti jadwal gudang. Bila diisi: request tanggal kirim — tidak boleh tanggal yang sudah lewat."}</p>
          </div>
          {kirim && !sampleMode && (
            <div className="mt-2.5 border-t border-kn-divider pt-2.5">
              <KurirOngkir kurir={kirim.kurir} ongkir={kirim.ongkir} onKurir={kirim.setKurir} onOngkir={kirim.setOngkir} ekspedisi={kirim.ekspedisi} testId="checkout-kurir" />
            </div>
          )}
        </div>
      ) : (
        <div className="rounded-md border border-[#EFF0F2] bg-white p-3">
          <p className="text-[11px] font-bold uppercase tracking-wide text-[#6B6B73]">Diambil oleh</p>
          <p className="text-[13px] font-semibold">{selectedCustomer?.name}</p>
          <p className="text-[11.5px] text-[#6B6B73]">Ambil di {tempatAmbil.siteName || "gudang"}{pickupDate ? ` · ${pickupDate}` : " · pilih tanggal dahulu"}</p>
        </div>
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
                  <span className="block truncate font-medium">{it.product?.color ? <TitikWarna barang={it.product} ukuran={12} className="mr-1.5" /> : null}{it.product?.name}{it.is_sample ? <span data-testid={`checkout-review-sample-${it.product?.id}`} className="ml-1 text-fs-12 font-medium text-kn-warning-text">Sampel</span> : null}</span>
                  <span className="block text-fs-12 text-kn-text-2 tabular-nums">{it.quantity} {unit}{freeLine && !(price > 0) ? " · Free" : ` × ${formatCurrency(price)}`}{disc > 0 ? ` · disc ${disc}%` : ""}</span>
                </span>
                <span className="shrink-0 tabular-nums" data-testid={`checkout-review-line-total-${it.product?.id}`}>{money(price * Number(it.quantity || 0) * (1 - disc / 100), freeLine)}</span>
              </li>
            );
          })}
        </ul>
        <div className="mt-1.5 space-y-1 border-t border-kn-divider pt-1.5 text-fs-13">
          <Row label="Subtotal (bruto)" value={money(p.gross)} />
          {p.discountTotal > 0 && <Row label="Diskon" value={`- ${formatCurrency(p.discountTotal)}`} />}
          {p.ppn > 0 && <Row label={`PPN ${p.ppnRate}%${p.dppNilaiLain ? ` (DPP ${p.dppFactorLabel})` : ""}`} value={formatCurrency(p.ppn)} />}
          {p.isPkp === false && <Row label="PPN" value={nonPpn?.on ? "Tanpa PPN (0)" : "Non-PKP (0)"} muted />}
          <Row label="Termin" value={termInfo?.name || paymentTerm || "Default"} />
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
        <div data-testid="checkout-special-requests" className="rounded-md border border-[#FFE2B8] bg-[#FFFBF3] p-2.5 text-[11.5px]">
          <p className="mb-1 text-[10.5px] font-bold uppercase tracking-wide text-[#9A5B00]">Harga khusus diminta (pesanan ini)</p>
          {(pricedCart || cart).filter((it) => spReq[it.product?.id] && !it.is_sample).map((it) => (
            <p key={it.product.id} className="flex flex-wrap justify-between gap-1 tabular-nums" data-testid={`checkout-special-request-${it.product.id}`}>
              <span className="min-w-0 truncate">{it.product.name} · {it.quantity} {it.unit || it.product.base_unit}</span>
              <span>Normal {formatCurrency(it.product.price)} → diminta <b className="text-[#9A5B00]">{formatCurrency(spReq[it.product.id].price)}</b></span>
            </p>
          ))}
          <div className="mt-1.5 space-y-0.5 border-t border-[#F3E2C0] pt-1.5">
            <p className="flex justify-between"><span>Total harga normal</span><b className="tabular-nums" data-testid="checkout-total-normal">{formatCurrency(p.grand)}</b></p>
            {requestedGrand != null && <p className="flex justify-between"><span>Total bila disetujui</span><b className="tabular-nums text-[#9A5B00]" data-testid="checkout-total-requested">{formatCurrency(requestedGrand)}</b></p>}
          </div>
          <p className="mt-1.5 text-[10.5px] text-[#6B6B73]">Pesanan dibuat dan stok dibooking. <b>Belum masuk gudang dan belum dikabarkan ke pelanggan</b> sampai
            Manajer memutuskan harga. Bila ditolak, Anda bisa ajukan harga lain, lanjut harga normal, atau batalkan.</p>
        </div>
      )}

      {/* TX-T1 (K-33) — pesanan tanpa PPN: pemegang izin di PT PKP; ringkasan di atas langsung tanpa PPN. */}
      <CheckoutNonPpn value={nonPpn} />

      {/* F6 — Faktur Pajak per-order: hanya relevan bila entitas PKP (kena PPN) */}
      {p.isPkp !== false ? (
        <button type="button" data-testid="checkout-tax-invoice-toggle"
          onClick={() => setNeedsTaxInvoice((v) => !v)}
          className={`flex w-full items-center justify-between rounded-md border p-2.5 text-left ${needsTaxInvoice ? "border-[#0058CC] bg-[#EFF4FF]" : "border-[#EFF0F2] bg-white"}`}>
          <span className="flex items-center gap-2 text-[12px]">
            <Receipt size={14} className={needsTaxInvoice ? "text-[#0058CC]" : "text-[#8E8E93]"} />
            <span>
              <span className="block font-semibold text-[#1C1C1E]">Minta Faktur Pajak</span>
              <span className="block text-[10.5px] text-[#6B6B73]">Entitas PKP — PPN {p.ppnRate || 12}%{p.dppNilaiLain ? ` (DPP nilai lain ${p.dppFactorLabel}, efektif ${Number(p.effectiveRate || 0).toLocaleString("id-ID", { maximumFractionDigits: 2 })}%)` : ""} berlaku. Centang bila pelanggan minta Faktur Pajak.</span>
            </span>
          </span>
          <span className={`flex h-5 w-9 items-center rounded-full p-0.5 transition-colors ${needsTaxInvoice ? "bg-[#0058CC]" : "bg-[#D1D1D6]"}`}>
            <span className={`h-4 w-4 rounded-full bg-white shadow transition-transform ${needsTaxInvoice ? "translate-x-4" : ""}`} />
          </span>
        </button>
      ) : (
        <div data-testid="checkout-tax-nonpkp-note" className="rounded-md border border-[#EFF0F2] bg-[#FAFBFC] p-2.5 text-[11px] text-[#6B6B73]">
          {nonPpn?.on ? (
            <span className="flex items-center gap-1.5"><Receipt size={13} aria-hidden="true" /> Pesanan <b>tanpa PPN</b> — Faktur Pajak tidak diterbitkan.</span>
          ) : (
            <span className="flex items-center gap-1.5"><Receipt size={13} className="text-[#8E8E93]" /> Entitas <b>non-PKP</b> — transaksi tanpa PPN, Faktur Pajak tidak diterbitkan.</span>
          )}
        </div>
      )}

      {credit?.gate && <CreditGateBox credit={credit} customer={selectedCustomer} amount={p.grand} entityId={entityId} onRecheck={onRecheckCredit} />}
      {credit && !credit.gate && credit.level !== "ok" && (
        <div data-testid="credit-status-banner" className={`rounded-md border p-2.5 ${creditBlocked ? "border-[#F1B0AB] bg-[#FDECEA]" : credit.has_approved_override ? "border-[#A7D8B0] bg-[#EAF7EE]" : "border-[#F5C9A6] bg-[#FFF7EF]"}`}>
          <div className="flex items-start gap-2">
            {creditBlocked ? <ShieldAlert size={14} className="mt-0.5 shrink-0 text-[#C0392B]" /> : <ShieldCheck size={14} className="mt-0.5 shrink-0 text-[#9A5B00]" />}
            <div className="min-w-0 text-[11px]">
              <p className={`font-semibold ${creditBlocked ? "text-[#9B1C13]" : "text-[#8C4A00]"}`}>
                {creditBlocked ? "Kredit terblokir — order tidak bisa dibuat" : credit.has_approved_override ? "Kredit terblokir, tapi ada Override disetujui" : "Peringatan kredit (mendekati limit / ada tunggakan)"}
              </p>
              {(credit.reasons || []).map((r, i) => <p key={i} className="text-[10.5px] text-[#6B6B73]">• {r}</p>)}
              <p className="mt-0.5 text-[10px] text-[#9A9BA3] tabular-nums">AR {formatCurrency(credit.credit?.ar_outstanding)} / limit {credit.credit?.credit_limit > 0 ? formatCurrency(credit.credit.credit_limit) : "∞"} · proyeksi {formatCurrency(credit.projected_ar)}</p>
              {creditBlocked && !credit.has_approved_override && <CreditOverrideRequest customer={selectedCustomer} amount={p.grand} />}
            </div>
          </div>
        </div>
      )}
      {credit && !credit.gate && credit.level === "ok" && (
        <div className="flex items-center gap-2 rounded-md border border-[#A7D8B0] bg-[#EAF7EE] p-2.5 text-[11.5px] text-[#126E2C]"><ShieldCheck size={14} /> Kredit OK.</div>
      )}

      <div className="rounded-md border border-[#EFF0F2] bg-white p-3 text-[11.5px] text-[#6B6B73]">
        <div className="flex items-center gap-1.5 text-[#1C1C1E]"><CreditCard size={13} /><span className="font-semibold">Pemenuhan</span></div>
        {payFirstPct > 0 && (
          <p className="mt-1 rounded bg-[#FFF4F3] px-2 py-1 text-[#8E1F17]" data-testid="checkout-pay-before-dispatch">
            Termin <b>{termInfo.name || termInfo.code}</b> wajib dibayar {payFirstPct}% ({formatCurrency(Math.round(Number(p.grand || 0) * payFirstPct) / 100)}) sebelum kirim —
            gudang boleh menyiapkan barang, tetapi pengiriman tertahan sampai Finance mencatat pembayaran (atau memberi pengecualian berizin).
          </p>
        )}
        <p className="mt-1">{hasBackorderLine ? (allowBackorder ? "Sebagian Pending, diteruskan ke Admin Sales." : "Ada barang yang kurang. Centang \"Teruskan ke Admin Sales\" di langkah 2.") : "Semua baris dapat dipenuhi dari stok entitas."}</p>
        {sampleCount > 0 && <p data-testid="checkout-sample-fulfillment-note" className="mt-0.5 text-[#9A5B00]">{sampleCount} baris sample → permintaan potong ke admin gudang saat pesanan dikonfirmasi (pindai roll RFID, potong, catat panjang aktual), lalu ikut dikirim bersama pesanan.</p>}
        {requiresLotConfirmation && <p className="mt-0.5 text-[#6B219A]">{mixedLotLines.length} item beda lot — konfirmasi saat kirim.</p>}
      </div>
    </div>
  );
}
