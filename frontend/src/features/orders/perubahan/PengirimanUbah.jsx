/** Bagian pengiriman & pembayaran di "Permintaan perubahan" (alamat, cara kirim, tanggal, tempat ambil, termin, cara bayar). */
import KNDatePicker from "../../../components/KNDatePicker";
import KNSelect from "../../../components/KNSelect";
import { alamatAktif, kekuranganAlamat } from "../../../utils/alamatPelanggan";
import PilihAlamatKirim from "../../crm/alamat/PilihAlamatKirim";
import { accountText, PESAN_REKENING_KOSONG } from "../../pos/CheckoutPaymentDestination";
import { daftarKota } from "../../../components/KotaSelect";
import { useSites } from "../../../components/SiteSelect";
import TempatAmbil from "../../pos/TempatAmbil";
import { HURUF_ALASAN_PPN, jumlahHuruf } from "../../../hooks/useSyaratPesanan";
import { PERINGATAN_TERMIN_LONGGAR, PETUNJUK_TERMIN_MATI, terminLebihLonggar } from "./termin";

/** Semua lokasi boleh dipilih, lokasi di kota pesanan lebih dulu; kota pesanan yang hanya punya satu lokasi terisi sendiri. */
export function useTempatPesananUbah(order, pilih) {
  const kota = daftarKota(useSites());
  const punya = (k) => k.key === order.fulfillment_city;
  const urut = [...kota.filter(punya), ...kota.filter((k) => !punya(k))];
  const lokasi = urut.flatMap((k) => k.sites.map((s) => ({ id: s.id, name: kota.length > 1 ? `${s.name}, ${k.name}` : s.name })));
  const sekota = urut.find(punya)?.sites || [];
  const siteId = lokasi.find((s) => s.id === pilih)?.id || (sekota.length === 1 ? sekota[0].id : lokasi.length === 1 ? lokasi[0].id : "");
  return { lokasi, siteId };
}

/** Isian kepala yang benar-benar berubah → dikirim ke server. */
export function kepalaBerubah(order, isian, siteId, pelanggan) {
  const kini = (k) => isian[k] ?? order[k] ?? "";
  const ambil = kini("fulfillment_method") === "ambil";
  const out = {};
  Object.entries(isian).forEach(([k, v]) => {
    const lama = k === "fulfillment_method" ? order[k] || "kirim" : order[k] ?? "";
    if ((v ?? "") !== lama) out[k] = v ?? "";
  });
  if (out.tax_override === undefined) delete out.tax_override_reason;   // alasannya hanya berarti bersama perubahannya
  if (ambil) { delete out.shipping_address_id; delete out.delivery_date; } else { delete out.pickup_date; delete out.fulfillment_site_id; }
  if (ambil && siteId && siteId !== (order.fulfillment_site_id || "")) out.fulfillment_site_id = siteId;
  // alamat pesanan yang baru dilengkapi di sini ikut dikirim walau pilihannya sama
  const dipilih = alamatAktif(pelanggan).find((a) => a.id === kini("shipping_address_id"));
  if (!ambil && dipilih && kekuranganAlamat(order.shipping_address).length > 0 && kekuranganAlamat(dipilih, pelanggan).length === 0) out.shipping_address_id = dipilih.id;
  return out;
}

export function PengirimanUbah({ order, isian, setIsian, pelanggan, setPelanggan, tempat }) {
  const nilai = (k) => isian[k] ?? order[k] ?? "";
  const set = (k, v) => setIsian((kini) => ({ ...kini, [k]: v }));
  const ambil = nilai("fulfillment_method") === "ambil";
  return (
    <section data-testid="ubah-pengiriman" aria-labelledby="ubah-pengiriman-judul">
      <h4 id="ubah-pengiriman-judul" className="mb-2 text-fs-14 font-semibold text-kn-text">Pengiriman</h4>
      <div className="grid gap-3 sm:grid-cols-2">
        <label className="block"><span className="field-label">Cara kirim</span>
          <KNSelect className="field" data-testid="ubah-cara-kirim" value={ambil ? "ambil" : "kirim"} onValueChange={(v) => set("fulfillment_method", v)}
            options={[{ value: "kirim", label: "Dikirim" }, { value: "ambil", label: "Ambil sendiri" }]} /></label>
        <div><span className="field-label">{ambil ? "Tanggal ambil *" : "Tanggal kirim"}</span>
          {ambil ? <KNDatePicker data-testid="ubah-tanggal-ambil" value={nilai("pickup_date")} onChange={(v) => set("pickup_date", v)} />
            : <KNDatePicker data-testid="ubah-tanggal-kirim" value={nilai("delivery_date")} onChange={(v) => set("delivery_date", v)} />}</div>
        {ambil ? <TempatAmbil lokasi={tempat.lokasi} siteId={tempat.siteId} onChange={(v) => set("fulfillment_site_id", v)} testId="ubah-tempat-ambil" /> : (
          <div className="sm:col-span-2" data-testid="ubah-alamat"><span className="field-label">Alamat kirim</span>
            <PilihAlamatKirim customer={pelanggan} value={nilai("shipping_address_id")} otomatis={!order.shipping_address_id} testId="ubah-alamat-kirim"
              onChange={(v) => set("shipping_address_id", v)} onCustomer={setPelanggan} /></div>)}
        <label className="block sm:col-span-2"><span className="field-label">Catatan pesanan</span>
          <textarea className="textarea" rows={2} data-testid="ubah-catatan-pesanan" value={nilai("notes")} onChange={(e) => set("notes", e.target.value)} /></label>
      </div>
    </section>
  );
}

export function PembayaranUbah({ order, isian, setIsian, konteks, termin }) {
  const nilai = (k) => isian[k] ?? order[k] ?? "";
  const kini = konteks.current_term || null;
  const boleh = Boolean(konteks.can?.loosen_term);
  const longgar = (t) => Boolean(kini) && t.code !== kini.code && terminLebihLonggar(kini, t);
  const pilihan = termin.map((t) => {
    const mati = longgar(t) && !boleh;
    return { value: t.code, label: mati ? `${t.name} (${PETUNJUK_TERMIN_MATI})` : t.name, disabled: mati };
  });
  const dipilih = termin.find((t) => t.code === isian.payment_term_code);
  const cara = nilai("payment_method_code");
  const barisCara = (konteks.payment_methods || []).find((m) => m.code === cara) || null;
  const rekening = (konteks.receiving_accounts || {})[cara] || [];
  const pilihCara = (v) => {
    const daftar = (konteks.receiving_accounts || {})[v] || [];
    const bawaan = daftar.find((a) => a.is_default) || (daftar.length === 1 ? daftar[0] : null);
    setIsian((x) => ({ ...x, payment_method_code: v, receiving_account_id: bawaan ? bawaan.id : "" }));
  };
  return (
    <section data-testid="ubah-pembayaran" aria-labelledby="ubah-pembayaran-judul">
      <h4 id="ubah-pembayaran-judul" className="mb-2 text-fs-14 font-semibold text-kn-text">Pembayaran</h4>
      <div className="grid gap-3 sm:grid-cols-3">
        <label className="block"><span className="field-label">Termin bayar</span>
          <KNSelect className="field" data-testid="ubah-termin" value={nilai("payment_term_code")} options={pilihan}
            onValueChange={(v) => setIsian((x) => ({ ...x, payment_term_code: v }))} />
          {dipilih && boleh && longgar(dipilih) && <span data-testid="ubah-termin-longgar" className="mt-1 block text-fs-12 text-kn-warning-text">{PERINGATAN_TERMIN_LONGGAR}</span>}</label>
        <label className="block"><span className="field-label">Cara bayar</span>
          <KNSelect className="field" data-testid="ubah-cara-bayar" value={cara} onValueChange={pilihCara}
            options={[{ value: "", label: "Belum ditentukan" }, ...(konteks.payment_methods || []).map((m) => ({ value: m.code, label: m.name }))]} /></label>
        <div><span className="field-label">Rekening tujuan</span>
          {barisCara?.needs_account !== "bank" ? <p className="text-fs-12 text-kn-text-2" data-testid="ubah-rekening-tidak-perlu">{cara ? "Cara bayar ini tidak memakai rekening bank." : "Pilih cara bayar dulu."}</p>
            : rekening.length === 0 ? <p className="text-fs-12 text-kn-warning-text" data-testid="ubah-rekening-kosong">{PESAN_REKENING_KOSONG}</p>
              : <KNSelect className="field" data-testid="ubah-rekening" value={nilai("receiving_account_id")} placeholder="Pilih rekening tujuan"
                onValueChange={(v) => setIsian((x) => ({ ...x, receiving_account_id: v }))} options={rekening.map((a) => ({ value: a.id, label: accountText(a) }))} />}</div>
      </div>
    </section>
  );
}

/** PP-10 — pesanan diganti menjadi tanpa PPN atau kembali memakai PPN; hanya pemegang izin `order.tax_override` di PT PKP. */
export function PajakUbah({ order, isian, setIsian, faktur }) {
  if (order.is_pkp === false && order.tax_override !== "non_ppn") return null;
  const kini = isian.tax_override ?? order.tax_override ?? "";
  const jadiTanpa = kini === "non_ppn" && order.tax_override !== "non_ppn";
  const alasan = isian.tax_override_reason ?? "";
  return (
    <section data-testid="ubah-pajak" aria-labelledby="ubah-pajak-judul">
      <h4 id="ubah-pajak-judul" className="mb-2 text-fs-14 font-semibold text-kn-text">PPN</h4>
      <div className="grid gap-3 sm:grid-cols-2">
        <label className="block"><span className="field-label">PPN pesanan ini</span>
          <KNSelect className="field" data-testid="ubah-ppn" value={kini || "ppn"} disabled={Boolean(faktur)} onValueChange={(v) => setIsian((x) => ({ ...x, tax_override: v === "ppn" ? "" : v }))}
            options={[{ value: "ppn", label: "Memakai PPN" }, { value: "non_ppn", label: "Tanpa PPN" }]} />
          {faktur && <span className="mt-1 block text-fs-12 text-kn-text-2" data-testid="ubah-ppn-terkunci">Faktur pajak {faktur} sudah terbit, jadi PPN-nya tidak bisa diubah.</span>}</label>
        {jadiTanpa && <label className="block"><span className="field-label">Alasan tanpa PPN *</span>
          <input className="field" data-testid="ubah-ppn-alasan" value={alasan} placeholder="Contoh: pelanggan kawasan berikat" onChange={(e) => setIsian((x) => ({ ...x, tax_override_reason: e.target.value }))} />
          <span className="mt-1 block text-fs-12 text-kn-text-2">Paling sedikit {HURUF_ALASAN_PPN} huruf (sekarang {jumlahHuruf(alasan)}).</span></label>}
      </div>
    </section>
  );
}
